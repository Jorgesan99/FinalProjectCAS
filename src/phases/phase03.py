"""Phase 3 - Multi-label classification and router selection.

Steps: classical baseline (TF-IDF features of the pool, 5-fold cross-validation on the pool for its
per-label thresholds, fit on the whole pool, predictions on the dev set and the dev stress set) ->
eight fixed few-shot examples from the pool -> LLM classifier v1 on every dev email and dev stress
email with GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna and GPT-6 Sol (Flex calls where supported, the
Batch API otherwise; at most two re-asks with the validation problem) -> dev-A evaluation and at most
two prompt refinements for the models that meet the refinement rule (clarified definitions written
by the utility model, contrastive pool examples), each refined version run on dev-A -> best prompt
version per model on dev-A, completed on the rest of the dev set -> 20 repeated emails per model with
sample_index 1 (determinism) -> thresholds on dev-A -> dev predictions, metrics and calibration ->
router selection per architecture configuration on dev-A -> measurement on dev-B -> freeze ->
summary -> validation tests -> memoria -> gate.

Only pool emails are used for training, few-shot and contrastive examples; dev-A decides every
tuning choice; dev-B is measured only; the test pool is never read.
"""
from __future__ import annotations

import io
import json
import os
from collections import Counter
from functools import lru_cache

import numpy as np
import pandas as pd

from src import config
from src.classify import baseline as base
from src.classify import llm_classifier as lc
from src.classify import metrics as mt
from src.classify import router as rt
from src.data import prepare
from src.io_safe import overwrite_in_place, read_json, scratch_dir, write_json
from src.llm import BadRequest, BudgetExceeded, FlexUnavailable, ModelUnavailable, ReplayMiss, StopError, make_request
from src.phases.batching import _make_step, _stop, batch_task, load_results, work_dir
from src.phases.common import memoria_step, record_decisions, results_dir, run_pytest, tests_step, write_manifest
from src.prompts import load as load_prompt
from src.prompts import render
from src.runner import Context, Step, StepPartial

PHASE = 3
P = "data/processed"
MODEL_KEYS = ["4.1m", "5.4m", "6L", "6S"]
SITS = lc.SITS
A_CONFIGS = {"A-4.1m": "4.1m", "A-5.4m": "5.4m", "A-6L": "6L", "A-6S": "6S"}
V1 = "classifier_v1"
REFINE_ROUNDS = [2, 3]


def W(name: str):
    return work_dir(PHASE) / name


def R(name: str):
    return results_dir(PHASE) / name


def safe(m: str) -> str:
    return m.replace(".", "")


@lru_cache(maxsize=1)
def cc() -> dict:
    return config.experiments_cfg()["classification"]


@lru_cache(maxsize=1)
def MODELS() -> dict:
    return config.models_cfg()


@lru_cache(maxsize=1)
def taxonomy() -> list[dict]:
    return read_json(config.path(P, "taxonomy.json"))["themes"]


def tag_ids() -> list[str]:
    return [t["tag_id"] for t in taxonomy()]


def labels() -> list[str]:
    return tag_ids() + SITS


def grid() -> list[float]:
    return mt.grid(cc()["threshold_grid"])


def write_parquet(df: pd.DataFrame, p) -> None:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    overwrite_in_place(p, buf.getvalue())


def write_npy(p, arr: np.ndarray) -> None:
    buf = io.BytesIO()
    np.save(buf, arr)
    overwrite_in_place(p, buf.getvalue())


def _lists(df: pd.DataFrame) -> pd.DataFrame:
    for c in ("tags_gold", "situations"):
        if c in df.columns:
            df[c] = [sorted(list(v)) if v is not None else [] for v in df[c]]
    return df


@lru_cache(maxsize=1)
def pool_df() -> pd.DataFrame:
    cols = ["ticket_id", "subject", "body", "text", "queue", "tags_gold", "situations", "urgent", "other_department",
            "aggressive_tone"]
    return _lists(pd.read_parquet(config.path(P, "pool.parquet"), columns=cols))


@lru_cache(maxsize=1)
def dev_df() -> pd.DataFrame:
    """The dev emails (split `dev`) followed by the dev stress rewrites (split `dev_stress`)."""
    cols = ["key", "ticket_id", "split", "dev_part", "subject", "body", "text", "queue", "tags_gold", "situations"]
    dev = _lists(pd.read_parquet(config.path(P, "dev.parquet"),
                                 columns=["ticket_id", "subject", "body", "text", "queue", "tags_gold", "situations",
                                          "dev_part"]))
    dev["key"] = dev["ticket_id"]
    dev["split"] = "dev"
    st = _lists(pd.read_parquet(config.path(P, "dev_stress.parquet"),
                                columns=["stress_id", "source_ticket_id", "subject", "body", "text", "queue",
                                         "tags_gold", "situations", "dev_part"]))
    st = st.rename(columns={"stress_id": "key", "source_ticket_id": "ticket_id"})
    st["split"] = "dev_stress"
    df = pd.concat([dev[cols], st[cols]], ignore_index=True)
    df["subject"] = df["subject"].fillna("")
    return df


def mask(df: pd.DataFrame, part: str | None = None, natural: bool | None = None) -> np.ndarray:
    m = np.ones(len(df), dtype=bool)
    if part:
        m &= (df["dev_part"] == part).to_numpy()
    if natural is True:
        m &= (df["split"] == "dev").to_numpy()
    elif natural is False:
        m &= (df["split"] == "dev_stress").to_numpy()
    return m


def rows_of(df: pd.DataFrame) -> list[dict]:
    return df[["key", "subject", "body"]].to_dict("records")


def gold_matrix(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    return mt.binarize(list(df["tags_gold"]), tag_ids()), mt.binarize(list(df["situations"]), SITS)


def sit_cfg() -> dict:
    return config.load_yaml("situations.yaml")


def urgent_rule() -> str:
    return read_json(config.path(P, "splits_manifest.json"))["urgent_rule"]["rule"]


# ------------------------------------------------------------------------------------------
# 1. Classical baseline
# ------------------------------------------------------------------------------------------


def _fingerprint() -> str:
    files = [config.path(P, f) for f in ("pool.parquet", "dev.parquet", "dev_stress.parquet")]
    return config.sha256_text(config.canonical_json({"cfg": cc()["baseline"], "files": [config.sha256_file(f) for f in files]}))


def features() -> dict:
    """TF-IDF features of the pool and the dev rows, kept in the scratch directory and rebuilt when
    missing (the vectorizers are deterministic)."""
    import joblib  # type: ignore

    p = scratch_dir("phase03") / "features.joblib"
    fp = _fingerprint()
    if p.exists():
        try:
            d = joblib.load(p)
            if d.get("fp") == fp:
                return d
        except Exception:  # noqa: BLE001
            pass
    vecs, Xp = base.fit_features(pool_df()["text"].tolist(), cc()["baseline"])
    Xd = base.transform(vecs, dev_df()["text"].tolist())
    d = {"fp": fp, "vecs": vecs, "X_pool": Xp, "X_dev": Xd}
    joblib.dump(d, p)
    return d


def pool_targets() -> np.ndarray:
    pool = pool_df()
    Yt = mt.binarize(list(pool["tags_gold"]), tag_ids())
    Ys = np.stack([pool[s].astype(int).to_numpy() for s in SITS], axis=1).astype(np.int8)
    return np.concatenate([Yt, Ys], axis=1)


def step_baseline_features(ctx: Context) -> dict:
    d = features()
    return {"pool": int(d["X_pool"].shape[0]), "features": int(d["X_pool"].shape[1])}


def cv_folds() -> list[tuple[np.ndarray, np.ndarray]]:
    from sklearn.model_selection import KFold  # type: ignore

    n = len(pool_df())
    kf = KFold(n_splits=int(cc()["baseline"]["cv_folds"]), shuffle=True,
               random_state=prepare.derived_seed("phase03_baseline_cv") % (2 ** 31))
    return [(tr, te) for tr, te in kf.split(np.arange(n))]


def step_baseline_cv(ctx: Context) -> dict:
    ck = ctx.get_checkpoint({"done": []}) or {"done": []}
    done = list(ck.get("done", []))
    Y = pool_targets()
    seed = prepare.derived_seed("phase03_baseline_lr") % (2 ** 31)
    d = None
    for k, (tr, te) in enumerate(cv_folds()):
        if k in done:
            continue
        if done and ctx.time_left() < 60:
            raise StepPartial()
        d = d or features()
        X = d["X_pool"]
        models = base.fit_labels(X[tr], Y[tr], seed)
        write_npy(W(f"baseline_oof_{k}.npy"), base.predict(models, X[te]))
        done.append(k)
        ctx.checkpoint({"done": done})
    return {"folds": len(done)}


def step_baseline_fit(ctx: Context) -> dict:
    import joblib  # type: ignore

    Y = pool_targets()
    oof = np.zeros(Y.shape, dtype=float)
    for k, (tr, te) in enumerate(cv_folds()):
        oof[te] = np.load(W(f"baseline_oof_{k}.npy"))
    g = grid()
    thr = {}
    for j, lab in enumerate(labels()):
        thr[lab] = mt.search_binary(Y[:, j], oof[:, j], g)[0]
    d = features()
    seed = prepare.derived_seed("phase03_baseline_lr") % (2 ** 31)
    models = base.fit_labels(d["X_pool"], Y, seed)
    probs = base.predict(models, d["X_dev"])
    buf = io.BytesIO()
    joblib.dump({"vectorizers": d["vecs"], "labels": labels(), "models": models, "thresholds": thr,
                 "config": cc()["baseline"]}, buf)
    overwrite_in_place(config.path("models", "baseline_tfidf.joblib"), buf.getvalue())
    write_npy(W("baseline_dev_probs.npy"), probs)
    cv_metrics = mt.multilabel_metrics(Y[:, :len(tag_ids())],
                                       (oof[:, :len(tag_ids())] >= np.array([thr[t] for t in tag_ids()])).astype(np.int8),
                                       tag_ids())
    write_json(R("baseline_cv.json"), {"thresholds": thr, "folds": int(cc()["baseline"]["cv_folds"]),
                                       "pool": int(len(Y)), "features": int(d["X_pool"].shape[1]),
                                       "cv_micro_f1": cv_metrics["micro_f1"], "cv_macro_f1": cv_metrics["macro_f1"],
                                       "constant_labels": [lab for lab, m in zip(labels(), models) if isinstance(m, float)]})
    return {"features": int(d["X_pool"].shape[1]), "cv_macro_f1": round(cv_metrics["macro_f1"], 4)}


def baseline_view() -> dict:
    """Baseline predictions per dev row: thresholded tags and situations with their probabilities."""
    probs = np.load(W("baseline_dev_probs.npy"))
    thr = read_json(R("baseline_cv.json"))["thresholds"]
    df = dev_df()
    tids = tag_ids()
    out = {}
    for i, key in enumerate(df["key"]):
        tc = {t: float(probs[i, j]) for j, t in enumerate(tids)}
        sc = {s: float(probs[i, len(tids) + j]) for j, s in enumerate(SITS)}
        primary = tids[int(np.argmax(probs[i, :len(tids)]))]
        out[key] = {"tag_conf": tc, "sit_conf": sc, "primary": primary,
                    "tags": [t for t in tids if tc[t] >= thr[t] - 1e-12],
                    "situations": [s for s in SITS if sc[s] >= thr[s] - 1e-12]}
    return out


# ------------------------------------------------------------------------------------------
# 2. Few-shot examples and prompt versions
# ------------------------------------------------------------------------------------------


def _short(body: str, n: int) -> str:
    body = " ".join(str(body).split())
    return body if len(body) <= n else body[:n].rsplit(" ", 1)[0] + " ..."


def step_fewshot(ctx: Context) -> dict:
    """Eight pool examples chosen greedily (seeded order) to cover as many tags as possible, with at
    least two urgent, two other-department and two emails without a situation."""
    pool = pool_df()
    lo, hi = cc()["fewshot_body_chars"]
    cand = pool[pool["body"].str.len().between(lo, hi) & (pool["subject"].fillna("").str.len() > 0)]
    rng = np.random.default_rng(prepare.derived_seed("phase03_fewshot"))
    cand = cand.iloc[rng.permutation(len(cand))].reset_index(drop=True)
    recs = cand[["ticket_id", "subject", "body", "tags_gold", "situations"]].to_dict("records")
    need = dict(cc()["fewshot_situations"])
    chosen: list[dict] = []
    covered: set[str] = set()
    for _ in range(int(cc()["fewshot"])):
        best, best_s = None, -1.0
        ids = {c["ticket_id"] for c in chosen}
        for r in recs:
            if r["ticket_id"] in ids:
                continue
            sits = set(r["situations"])
            s = float(len(set(r["tags_gold"]) - covered))
            for k in ("urgent", "other_department"):
                if k in sits and need.get(k, 0) > 0:
                    s += 2.0
            if not sits and need.get("none", 0) > 0:
                s += 1.0
            if s > best_s:
                best, best_s = r, s
        chosen.append(best)
        covered |= set(best["tags_gold"])
        sits = set(best["situations"])
        for k in ("urgent", "other_department"):
            if k in sits:
                need[k] = need.get(k, 0) - 1
        if not sits:
            need["none"] = need.get("none", 0) - 1
    ex = [{"ticket_id": r["ticket_id"], "subject": r["subject"], "body": r["body"].strip(),
           "tags": sorted(r["tags_gold"]), "situations": sorted(r["situations"])} for r in chosen]
    write_json(R("fewshot.json"), {"examples": ex, "tags_covered": sorted(covered),
                                   "situation_counts": dict(Counter(s for e in ex for s in e["situations"]))})
    return {"examples": len(ex), "tags_covered": len(covered)}


def versions_info() -> dict:
    return read_json(R("classifier_versions.json"), {}) or {}


@lru_cache(maxsize=None)
def _variables(version: str) -> dict:
    ex = read_json(R("fewshot.json"))["examples"]
    info = versions_info().get(version) or {}
    return lc.prompt_vars(taxonomy(), sit_cfg(), urgent_rule(), ex, definitions=info.get("definitions"),
                          contrastive=info.get("contrastive"))


def prompt_exists(version: str) -> bool:
    return config.path("prompts", f"{version}.md").exists()


# ------------------------------------------------------------------------------------------
# 3. LLM classification tasks
# ------------------------------------------------------------------------------------------


@lru_cache(maxsize=None)
def model_spec(m: str) -> dict:
    role = lc.ROLES[m]
    snap = MODELS()["resolved"][role]["snapshot"]
    flex = bool((MODELS().get("flex_supported") or {}).get(snap))
    effort = (cc().get("effort") or {}).get(m, MODELS()["roles"][role].get("effort"))
    cap = int(cc()["reasoning_cap"]) if effort == "default" else int(config.experiments_cfg()["llm"]["output_caps"]["classifier"])
    return {"role": role, "snapshot": snap, "flex": flex, "effort": effort, "cap": cap}


def make_req(m: str, version: str, row: dict, attempt: int, reason: str, sample_index: int = 0):
    sp = model_spec(m)
    return lc.request(version, row, attempt, reason, _variables(version), tag_ids(), snapshot=sp["snapshot"],
                      effort=sp["effort"], cap=sp["cap"], processing="flex" if sp["flex"] else "batch",
                      sample_index=sample_index, models=MODELS())


def walk(client, m: str, version: str, row: dict, sample_index: int = 0):
    """Follow the attempt chain of one item through the cache: (state, attempt, request, parsed, hits)
    with state ok | missing | failed."""
    reason = ""
    hits: list[dict] = []
    for k in range(int(cc()["attempts"])):
        req = make_req(m, version, row, k, reason, sample_index)
        hit = client.cache.get(req.cache_key())
        if hit is None:
            return "missing", k, req, None, hits
        hits.append(hit)
        parsed, reason = lc.outcome(hit, tag_ids())
        if parsed is not None:
            return "ok", k, req, parsed, hits
    return "failed", int(cc()["attempts"]), None, None, hits


def selection() -> dict:
    return read_json(R("prompt_selection.json"), {}) or {}


def refine_set(k: int) -> list[str]:
    ev = read_json(R(f"refine_eval_v{k - 1}.json"), None)
    if not ev:
        return []
    return [m for m in MODEL_KEYS if (ev["models"].get(m) or {}).get("trigger")]


def items_v1(m: str):
    return lambda: [(r, 0) for r in rows_of(dev_df())]


def items_refine(m: str, k: int):
    def f():
        if not prompt_exists(f"classifier_v{k}") or m not in refine_set(k):
            return []
        df = dev_df()
        return [(r, 0) for r in rows_of(df[mask(df, "A", True)])]
    return f


def items_final(m: str):
    def f():
        best = (selection().get(m) or {}).get("version", V1)
        if best == V1:
            return []
        df = dev_df()
        return [(r, 0) for r in rows_of(df[~mask(df, "A", True)])]
    return f


def repeat_keys() -> list[str]:
    df = dev_df()
    keys = sorted(df.loc[mask(df, None, True), "key"])
    rng = np.random.default_rng(prepare.derived_seed("phase03_determinism"))
    return sorted(rng.choice(keys, size=int(cc()["repeat_emails"]), replace=False).tolist())


def items_repeat(m: str):
    def f():
        if not selection():
            return []
        df = dev_df()
        sub = df[df["key"].isin(set(repeat_keys()))]
        return [(r, 1) for r in rows_of(sub)]
    return f


def best_version(m: str) -> str:
    return (selection().get(m) or {}).get("version", V1)


def sync_step(name: str, m: str, version_fn, items_fn, after: list[str]) -> Step:
    """Flex calls for a model that supports Flex (no-op otherwise): every missing attempt of every item,
    in rounds of 2 x concurrency, until each chain is valid or has used its attempts."""

    def run(ctx: Context) -> dict:
        sp = model_spec(m)
        if not sp["flex"]:
            return {"processing": "batch"}
        if (ctx.get_checkpoint({}) or {}).get("flex_unavailable"):
            return {"switched_to_batch": True}
        items = items_fn()
        version = version_fn()
        conc = int(cc()["concurrency"])
        calls = 0
        while True:
            pending = []
            for r, si in items:
                w = walk(ctx.client, m, version, r, si)
                if w[0] == "missing":
                    pending.append(w[2])
            if not pending:
                break
            for i in range(0, len(pending), 2 * conc):
                if ctx.time_left() < float(cc()["min_seconds_per_round"]):
                    raise StepPartial()
                chunk = pending[i:i + 2 * conc]
                try:
                    res = ctx.client.call_many(chunk, concurrency=conc)
                except FlexUnavailable:
                    ctx.checkpoint({"flex_unavailable": True})
                    return {"switched_to_batch": True, "calls": calls}
                except (StopError, BudgetExceeded) as exc:
                    raise _stop(exc) from exc
                calls += len(chunk)
                for x in res:
                    if isinstance(x, (ReplayMiss, BadRequest, ModelUnavailable)):
                        raise x
        return {"items": len(items), "calls": calls}

    return Step(name, kind="sync_llm", run=run, after=after, max_attempts=4)


def batch_step(name: str, m: str, version_fn, items_fn, j: int, after: list[str]) -> Step:
    """Batch API pass j: the items whose next missing attempt is at most j."""

    def build(ctx: Context, _attempt: int):
        version = version_fn()
        out = []
        for r, si in items_fn():
            w = walk(ctx.client, m, version, r, si)
            if w[0] == "missing" and w[1] <= j:
                out.append((f"{r['key']}#{si}", w[2]))
        return out

    return _make_step(PHASE, name, name, build, 0, after, None)


def task_steps(tag: str, m: str, version_fn, items_fn, after: list[str]) -> tuple[list[Step], str]:
    base_name = f"cls_{tag}_{safe(m)}"
    out = [sync_step(f"{base_name}_flex", m, version_fn, items_fn, after)]
    prev = f"{base_name}_flex"
    for j in range(int(cc()["attempts"])):
        out.append(batch_step(f"{base_name}_b{j}", m, version_fn, items_fn, j, [prev]))
        prev = f"{base_name}_b{j}"
    return out, prev


# ------------------------------------------------------------------------------------------
# 4. Predictions, refinement and selection
# ------------------------------------------------------------------------------------------


def llm_predictions(client, m: str, version: str, df: pd.DataFrame, sample_index: int = 0) -> list[dict]:
    out = []
    tids = tag_ids()
    for r in rows_of(df):
        st, k, req, parsed, hits = walk(client, m, version, r, sample_index)
        rec = {"key": r["key"], "state": st, "attempts": len(hits),
               "cost_usd": float(sum(float(h.get("cost_usd") or 0) for h in hits)),
               "latency_ms": int(sum(int(h.get("latency_ms") or 0) for h in hits)),
               "processing": (hits[-1].get("processing") if hits else "")}
        if st == "ok":
            tc, sc, primary = lc.confidences(parsed, tids)
            rec.update({"tag_conf": tc, "sit_conf": sc, "primary": primary})
        out.append(rec)
    return out


def conf_matrix(preds: list[dict], bl: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Tag and situation confidences, primary index and fallback flag (failed rows use the baseline)."""
    tids = tag_ids()
    C = np.zeros((len(preds), len(tids)))
    S = np.zeros((len(preds), len(SITS)))
    prim = np.zeros(len(preds), dtype=int)
    fb = np.zeros(len(preds), dtype=bool)
    for i, p in enumerate(preds):
        src = p if p["state"] == "ok" else bl[p["key"]]
        fb[i] = p["state"] != "ok"
        for j, t in enumerate(tids):
            C[i, j] = float(src["tag_conf"].get(t, 0.0))
        for j, s in enumerate(SITS):
            S[i, j] = float(src["sit_conf"].get(s, 0.0))
        prim[i] = tids.index(src["primary"])
    return np.round(C, 6), np.round(S, 6), prim, fb


def eval_version(ctx: Context, m: str, version: str, bl: dict) -> dict:
    df = dev_df()
    sub = df[mask(df, "A", True)]
    preds = llm_predictions(ctx.client, m, version, sub)
    C, _, prim, fb = conf_matrix(preds, bl)
    Y, _ = gold_matrix(sub)
    keep = ~fb
    thr, _ = mt.search_global(Y[keep], C[keep], tag_ids(), prim[keep], grid())
    met = mt.multilabel_metrics(Y, mt.apply_tags(C, thr, {}, tag_ids(), prim), tag_ids())
    per = {t: v["f1"] for t, v in met["per_label"].items() if v["support"] > 0}
    pred_sets = [[t for t, x in zip(tag_ids(), row) if x] for row in mt.apply_tags(C, thr, {}, tag_ids(), prim)]
    return {"version": version, "threshold": thr, "macro_f1": met["macro_f1"], "micro_f1": met["micro_f1"],
            "per_tag_f1": per, "min_tag_f1": min(per.values()) if per else 0.0,
            "confusion": mt.confusion_pairs(list(sub["tags_gold"]), pred_sets, top=15),
            "failed": int(fb.sum()), "n": int(len(sub))}


def baseline_dev_a() -> dict:
    df = dev_df()
    sub = df[mask(df, "A", True)]
    bl = baseline_view()
    Y, _ = gold_matrix(sub)
    P = mt.binarize([bl[k]["tags"] or [bl[k]["primary"]] for k in sub["key"]], tag_ids())
    met = mt.multilabel_metrics(Y, P, tag_ids())
    return {"macro_f1": met["macro_f1"], "micro_f1": met["micro_f1"]}


def step_eval(k: int):
    version = f"classifier_v{k}"

    def run(ctx: Context) -> dict:
        bl = baseline_view()
        bdev = baseline_dev_a()
        rc = cc()["refine"]
        models = MODEL_KEYS if k == 1 else refine_set(k)
        out = {"version": version, "baseline": bdev, "models": {}}
        if k > 1 and not prompt_exists(version):
            models = []
        for m in models:
            ev = eval_version(ctx, m, version, bl)
            reasons = []
            if ev["macro_f1"] < bdev["macro_f1"] - float(rc["macro_margin"]):
                reasons.append(f"macro F1 {ev['macro_f1']:.3f} < baseline {bdev['macro_f1']:.3f} - {rc['macro_margin']}")
            low = sorted(t for t, f in ev["per_tag_f1"].items() if f < float(rc["tag_f1_min"]))
            if low:
                reasons.append(f"tags with F1 < {rc['tag_f1_min']}: {', '.join(low)}")
            ev["trigger"] = bool(reasons) and k < 1 + len(REFINE_ROUNDS)
            ev["reasons"] = reasons
            ev["low_tags"] = low
            out["models"][m] = ev
        write_json(R(f"refine_eval_v{k}.json"), out)
        return {"models": len(out["models"]), "trigger": [m for m, v in out["models"].items() if v["trigger"]]}

    return run


def weak_tags(k: int) -> list[str]:
    """Tags to clarify in round k: every tag with F1 below the floor for a triggering model, then the
    tags with the lowest mean F1 for the models that trigger on macro F1, at most `max_tags`."""
    ev = read_json(R(f"refine_eval_v{k - 1}.json"))
    ms = refine_set(k)
    rc = cc()["refine"]
    mean_f1 = {t: float(np.mean([ev["models"][m]["per_tag_f1"].get(t, 0.0) for m in ms])) for t in tag_ids()
               if any(t in ev["models"][m]["per_tag_f1"] for m in ms)}
    low_set = {t for m in ms for t in ev["models"][m]["low_tags"]}
    low = sorted(low_set, key=lambda t: (mean_f1.get(t, 0.0), t))           # weakest first
    order = low + [t for t, _ in sorted(mean_f1.items(), key=lambda x: (x[1], x[0])) if t not in low_set]
    macro = any(any(r.startswith("macro") for r in ev["models"][m]["reasons"]) for m in ms)
    count = max(len(low), int(rc["macro_tags"])) if macro else len(low)
    return order[:min(count, int(rc["max_tags"]))]


def partners(k: int, t: str) -> list[str]:
    ev = read_json(R(f"refine_eval_v{k - 1}.json"))
    c: Counter = Counter()
    for m in refine_set(k):
        for pr in ev["models"][m]["confusion"]:
            if pr["gold"] == t:
                c[pr["predicted"]] += pr["count"]
            elif pr["predicted"] == t:
                c[pr["gold"]] += pr["count"]
    return [x for x, _ in sorted(c.items(), key=lambda x: (-x[1], x[0]))[:2]]


def pool_examples(with_tag: str, without_tag: str | None, n: int, seed_name: str) -> list[dict]:
    pool = pool_df()
    lo, hi = cc()["fewshot_body_chars"]
    used = {e["ticket_id"] for e in read_json(R("fewshot.json"))["examples"]}
    m = pool["body"].str.len().between(lo, hi) & ~pool["ticket_id"].isin(used)
    m &= pool["tags_gold"].map(lambda g: with_tag in g and (without_tag is None or without_tag not in g))
    sub = pool[m]
    if sub.empty:
        return []
    rng = np.random.default_rng(prepare.derived_seed(seed_name))
    pick = sub.iloc[rng.permutation(len(sub))[:n]]
    return [{"ticket_id": r.ticket_id, "subject": r.subject or "", "body": _short(r.body, int(cc()["refine"]["example_chars"])),
             "tags": sorted(r.tags_gold)} for r in pick.itertuples()]


def refine_plan(k: int) -> dict:
    tags = {t["tag_id"]: t for t in taxonomy()}
    prev = _variables(f"classifier_v{k - 1}")
    defs = {t["tag_id"]: t["definition"] for t in prev["tags"]}
    weak = []
    contrastive = []
    for t in weak_tags(k):
        ps = partners(k, t)
        ex = [dict(e, role=f"has {t}") for e in pool_examples(t, ps[0] if ps else None, 2, f"phase03_refine{k}_{t}")]
        if ps:
            ex += [dict(e, role=f"has {ps[0]}, not {t}") for e in pool_examples(ps[0], t, 1, f"phase03_refine{k}_{t}_c")]
        weak.append({"tag_id": t, "name": tags[t]["name"], "definition": defs[t],
                     "member_raw_tags": tags[t]["member_raw_tags"][:25],
                     "confused_with": [f"{p} ({tags[p]['name']})" for p in ps], "examples": ex})
        contrastive += [{k2: e[k2] for k2 in ("ticket_id", "subject", "body", "tags")} for e in ex]
    seen, uniq = set(), []
    for e in contrastive:
        if e["ticket_id"] not in seen:
            seen.add(e["ticket_id"])
            uniq.append(e)
    return {"weak": weak, "contrastive": uniq[:int(cc()["refine"]["contrastive_examples"])], "definitions": defs}


def refine_schema(ids: list[str]) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["definitions"],
            "properties": {"definitions": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["tag_id", "definition"],
                "properties": {"tag_id": {"type": "string", "enum": ids}, "definition": {"type": "string"}}}}}}


def build_refine(k: int):
    def build(ctx: Context, attempt: int):
        if not refine_set(k):
            return []
        plan = refine_plan(k)
        if not plan["weak"]:
            return []
        prev = _variables(f"classifier_v{k - 1}")
        system, user = render("classifier_refine_v1", tags=prev["tags"], weak=plan["weak"])
        req = make_request("utility", "classifier_refine_v1", system, user,
                           schema=refine_schema([w["tag_id"] for w in plan["weak"]]), schema_name="definitions",
                           max_output_tokens=int(cc()["refine"]["output_cap"]), sample_index=attempt,
                           processing="batch", models=MODELS(), template_ref={"prompt": "classifier_refine_v1", "round": k})
        return [(f"refine_v{k}", req)]
    return build


def step_write_prompt(k: int):
    def run(ctx: Context) -> dict:
        res = load_results(PHASE, f"refine_v{k}").get(f"refine_v{k}") or {}
        if not refine_set(k) or not res.get("ok"):
            return {"written": False}
        plan = refine_plan(k)
        defs = dict(plan["definitions"])
        changed = {}
        for d in res["parsed"]["definitions"]:
            txt = " ".join(str(d["definition"]).split())
            if txt:
                defs[d["tag_id"]] = txt
                changed[d["tag_id"]] = txt
        prev_info = versions_info().get(f"classifier_v{k - 1}") or {}
        contrastive = (prev_info.get("contrastive") or []) + [e for e in plan["contrastive"]
                                                              if e["ticket_id"] not in {x["ticket_id"] for x in prev_info.get("contrastive") or []}]
        info = versions_info()
        info[f"classifier_v{k}"] = {"base": f"classifier_v{k - 1}", "models": refine_set(k), "weak_tags": [w["tag_id"] for w in plan["weak"]],
                                    "definitions": {t: defs[t] for t in tag_ids()}, "changed": changed,
                                    "contrastive": contrastive[:int(cc()["refine"]["contrastive_examples"]) * 2]}
        write_json(R("classifier_versions.json"), info)
        _variables.cache_clear()
        system = render(V1, **_variables(f"classifier_v{k}"), subject="", body="")[0]
        user = load_prompt(V1)[1]
        text = f"<!-- system -->\n{{% raw %}}{system}{{% endraw %}}\n<!-- user -->\n{user}\n"
        overwrite_in_place(config.path("prompts", f"classifier_v{k}.md"), text)
        return {"written": True, "changed": sorted(changed), "contrastive": len(info[f"classifier_v{k}"]["contrastive"])}
    return run


def step_select(ctx: Context) -> dict:
    """Best prompt version per model by dev-A macro F1 (ties: the earlier version)."""
    out = {}
    for m in MODEL_KEYS:
        cands = []
        for k in [1] + REFINE_ROUNDS:
            ev = read_json(R(f"refine_eval_v{k}.json"), None)
            if ev and m in ev["models"]:
                cands.append((ev["models"][m]["macro_f1"], -k, f"classifier_v{k}"))
        best = max(cands)
        out[m] = {"version": best[2], "dev_a_macro_f1": best[0],
                  "candidates": {c[2]: c[0] for c in cands}}
    write_json(R("prompt_selection.json"), out)
    return {m: v["version"] for m, v in out.items()}


# ------------------------------------------------------------------------------------------
# 5. Thresholds, predictions, metrics and calibration
# ------------------------------------------------------------------------------------------


def final_predictions(client, m: str) -> list[dict]:
    return llm_predictions(client, m, best_version(m), dev_df())


def thresholds_for(m: str, C, S, prim, fb, df) -> dict:
    tids = tag_ids()
    a = mask(df, "A", True) & ~fb
    Y, Ys = gold_matrix(df)
    g = grid()
    t_glob, f_glob = mt.search_global(Y[a], C[a], tids, prim[a], g)
    per = {}
    min_pos = int(cc()["per_tag_threshold_min_positives"])
    for j, t in enumerate(tids):
        if int(Y[a, j].sum()) >= min_pos:
            per[t] = mt.search_binary(Y[a, j], C[a, j], g)[0]
    sit = {}
    for j, s in enumerate(SITS):
        sa = mask(df, "A", None if s == "aggressive_tone" else True) & ~fb
        sit[s] = mt.search_binary(Ys[sa, j], S[sa, j], g)[0]
    return {"model": m, "prompt_version": best_version(m), "tags_global": t_glob, "tags_global_micro_f1_dev_a": f_glob,
            "tags_per_tag": per, "situations": sit, "grid": cc()["threshold_grid"], "dev_a_rows": int(a.sum()),
            "dev_a_rows_situations": {"urgent": int(a.sum()), "other_department": int(a.sum()),
                                      "aggressive_tone": int((mask(df, "A", None) & ~fb).sum())},
            "per_tag_min_positives": min_pos}


def apply(thr: dict, C, S, prim) -> tuple[np.ndarray, np.ndarray]:
    Pt = mt.apply_tags(C, thr["tags_global"], thr["tags_per_tag"], tag_ids(), prim)
    Ps = (S >= np.array([thr["situations"][s] for s in SITS]) - 1e-12).astype(np.int8)
    return Pt, Ps


def eval_block(df, sub_mask, Pt, Ps) -> dict:
    sub = df[sub_mask]
    Y, Ys = gold_matrix(sub)
    nat = (sub["split"] == "dev").to_numpy()
    tags = mt.multilabel_metrics(Y[nat], Pt[sub_mask][nat], tag_ids())
    sits = {}
    for j, s in enumerate(SITS):
        rows = np.ones(len(sub), dtype=bool) if s == "aggressive_tone" else nat
        sits[s] = mt.binary_metrics(Ys[rows, j], Ps[sub_mask][rows, j])
    return {"tags": tags, "situations": sits}


def majority_queue() -> dict:
    pool = pool_df()
    out = {}
    for t in tag_ids():
        q = pool.loc[pool["tags_gold"].map(lambda g: t in g), "queue"]
        out[t] = q.value_counts().sort_index().idxmax() if len(q) else ""
    return out


def plot_calibration(curves: dict) -> str:
    os.environ.setdefault("MPLCONFIGDIR", str(scratch_dir("mpl")))
    import matplotlib  # type: ignore

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore

    fig, ax = plt.subplots(figsize=(6, 5))
    ax.plot([0, 1], [0, 1], linestyle="--", color="grey", linewidth=1)
    for name, cur in curves.items():
        xs = [c["confidence"] for c in cur["curve"]]
        ys = [c["accuracy"] for c in cur["curve"]]
        ax.plot(xs, ys, marker="o", linewidth=1.5, label=f"{name} (ECE {cur['ece']:.3f})")
    ax.set_xlabel("Mean confidence in bin")
    ax.set_ylabel("Share of gold positives")
    ax.set_title("Tag confidence calibration on the dev set")
    ax.legend(fontsize=8)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    rel = "report/figures/phase03_calibration.png"
    overwrite_in_place(config.path(rel), buf.getvalue())
    return rel


def pred_frame(df, model: str, version: str, C, S, prim, fb, Pt, Ps, preds: list[dict] | None) -> pd.DataFrame:
    tids = tag_ids()
    recs = []
    for i, r in enumerate(df.itertuples()):
        p = preds[i] if preds else {}
        recs.append({"key": r.key, "ticket_id": r.ticket_id, "split": r.split, "dev_part": r.dev_part, "model": model,
                     "prompt_version": version,
                     "tag_conf_json": json.dumps({t: round(float(C[i, j]), 6) for j, t in enumerate(tids) if C[i, j] > 0},
                                                 sort_keys=True),
                     "sit_conf_json": json.dumps({s: round(float(S[i, j]), 6) for j, s in enumerate(SITS)}, sort_keys=True),
                     "primary_tag": tids[int(prim[i])],
                     "tags_pred": [t for j, t in enumerate(tids) if Pt[i, j]],
                     "situations_pred": [s for j, s in enumerate(SITS) if Ps[i, j]],
                     "valid": bool(not fb[i]), "fallback_baseline": bool(fb[i]),
                     "attempts": int(p.get("attempts", 0)), "cost_usd": float(p.get("cost_usd", 0.0)),
                     "latency_ms": int(p.get("latency_ms", 0)), "processing": p.get("processing", "local")})
    return pd.DataFrame(recs)


def step_evaluate(ctx: Context) -> dict:
    df = dev_df()
    bl = baseline_view()
    tids = tag_ids()
    out = {"classifiers": {}, "queue_map": majority_queue()}
    curves = {}
    # baseline
    probs = np.load(W("baseline_dev_probs.npy"))
    Cb, Sb = probs[:, :len(tids)], probs[:, len(tids):]
    primb = np.argmax(Cb, axis=1)
    thr_b = read_json(R("baseline_cv.json"))["thresholds"]
    Ptb = mt.apply_tags(Cb, 1.0, {t: thr_b[t] for t in tids}, tids, primb)
    Psb = (Sb >= np.array([thr_b[s] for s in SITS]) - 1e-12).astype(np.int8)
    write_parquet(pred_frame(df, "baseline", "baseline_tfidf", Cb, Sb, primb, np.zeros(len(df), bool), Ptb, Psb, None),
                  R("dev_pred_baseline.parquet"))
    entries = [("baseline", Cb, Sb, primb, np.zeros(len(df), bool), Ptb, Psb, None)]
    for m in MODEL_KEYS:
        preds = final_predictions(ctx.client, m)
        C, S, prim, fb = conf_matrix(preds, bl)
        thr = thresholds_for(m, C, S, prim, fb, df)
        write_json(R(f"thresholds_{safe(m)}.json"), thr)
        Pt, Ps = apply(thr, C, S, prim)
        write_parquet(pred_frame(df, m, best_version(m), C, S, prim, fb, Pt, Ps, preds), R(f"dev_pred_{safe(m)}.parquet"))
        entries.append((m, C, S, prim, fb, Pt, Ps, preds))
    qmap = out["queue_map"]
    nat = mask(df, None, True)
    for name, C, S, prim, fb, Pt, Ps, preds in entries:
        res = {"dev_a": eval_block(df, mask(df, "A"), Pt, Ps), "dev_b": eval_block(df, mask(df, "B"), Pt, Ps),
               "dev": eval_block(df, np.ones(len(df), bool), Pt, Ps)}
        pred_sets = [[t for j, t in enumerate(tids) if Pt[i, j]] for i in np.where(nat)[0]]
        res["confusion"] = mt.confusion_pairs(list(df.loc[nat, "tags_gold"]), pred_sets, top=10)
        prim_nat = [tids[int(prim[i])] for i in np.where(nat)[0]]
        res["queue_agreement"] = float(np.mean([qmap[p] == q for p, q in zip(prim_nat, df.loc[nat, "queue"])]))
        Y, _ = gold_matrix(df[nat])
        cal = mt.calibration(Y, C[nat])
        res["calibration"] = cal
        curves["baseline (TF-IDF)" if name == "baseline" else lc.LABELS[name]] = cal
        if preds is not None:
            res["validity"] = {"rows": len(preds), "valid_first": sum(1 for p in preds if p["state"] == "ok" and p["attempts"] == 1),
                               "valid_after_reask": sum(1 for p in preds if p["state"] == "ok" and p["attempts"] > 1),
                               "fallback_baseline": int(fb.sum())}
            res["cost_usd_per_email"] = float(np.mean([p["cost_usd"] for p in preds]))
            lat = [p["latency_ms"] for p in preds if p["latency_ms"] > 0]
            res["latency_ms_median"] = float(np.median(lat)) if lat else 0.0
            res["prompt_version"] = best_version(name)
            res["model"] = model_spec(name)["snapshot"]
            res["effort"] = model_spec(name)["effort"]
            res["processing"] = "flex" if model_spec(name)["flex"] else "batch"
        out["classifiers"][name] = res
    out["figure"] = plot_calibration(curves)
    write_json(R("metrics_dev.json"), out)
    return {m: round(out["classifiers"][m]["dev"]["tags"]["micro_f1"], 3) for m in out["classifiers"]}


# ------------------------------------------------------------------------------------------
# 6. Determinism
# ------------------------------------------------------------------------------------------


def step_determinism(ctx: Context) -> dict:
    df = dev_df()
    sub = df[df["key"].isin(set(repeat_keys()))].reset_index(drop=True)
    bl = baseline_view()
    g = config.experiments_cfg()["gates"]["classifier_determinism"]
    out = {"keys": list(sub["key"]), "models": {}, "target": g["target"], "floor": g["floor"]}
    for m in MODEL_KEYS:
        thr = read_json(R(f"thresholds_{safe(m)}.json"))
        sets = []
        for si in (0, 1):
            preds = llm_predictions(ctx.client, m, best_version(m), sub, sample_index=si)
            C, S, prim, fb = conf_matrix(preds, bl)
            Pt, _ = apply(thr, C, S, prim)
            sets.append(([[t for j, t in enumerate(tag_ids()) if Pt[i, j]] for i in range(len(sub))], fb))
        pairs = [[a, b] for a, b, fa, fb_ in zip(sets[0][0], sets[1][0], sets[0][1], sets[1][1]) if not fa and not fb_]
        same = sum(1 for a, b in pairs if a == b)
        out["models"][m] = {"version": best_version(m), "pairs": len(pairs), "identical": same,
                            "rate": same / len(pairs) if pairs else 0.0, "pairs_list": pairs}
    worst = min(v["rate"] for v in out["models"].values())
    out["min_rate"] = worst
    out["status"] = "pass" if worst >= g["target"] else ("degraded" if worst >= g["floor"] else "fail")
    write_json(R("determinism.json"), out)
    return {"min_rate": round(worst, 3), "status": out["status"]}


# ------------------------------------------------------------------------------------------
# 7. Router selection (dev-A) and measurement (dev-B)
# ------------------------------------------------------------------------------------------


def layer_info() -> tuple[dict, dict]:
    layer = read_json(config.path("knowledge", "response_layer_v1.json"))
    index = read_json(config.path("knowledge", "layer_index.json"))
    tokens = {s["key"]: int(s["tokens"]) for s in layer["sections"]}
    return index, tokens


def appl_labels() -> dict:
    ap = pd.read_parquet(config.path("knowledge", "applicability_dev_v1.parquet"))
    ap = ap[ap["ok"]]
    return {k: list(v) for k, v in zip(ap["key"], ap["applicable_item_ids"])}


def view_from_frame(fr: pd.DataFrame) -> dict:
    out = {}
    for r in fr.itertuples():
        out[r.key] = {"tags": list(r.tags_pred), "tag_conf": json.loads(r.tag_conf_json), "situations": list(r.situations_pred),
                      "primary": r.primary_tag}
    return out


def router_stats(m: str, part: str) -> dict:
    df = dev_df()
    index, tokens = layer_info()
    appl = appl_labels()
    routable = rt.routable_items(index)
    llm = view_from_frame(pd.read_parquet(R(f"dev_pred_{safe(m)}.parquet")))
    bl = view_from_frame(pd.read_parquet(R("dev_pred_baseline.parquet")))
    keys = [k for k in df.loc[mask(df, part), "key"] if k in appl]
    cost = pd.read_parquet(R(f"dev_pred_{safe(m)}.parquet")).set_index("key")["cost_usd"]
    maxt = int(cc()["router"]["max_tag_sections"])
    stats = {}
    for cand in rt.CANDIDATES:
        recs, recs_r, toks = [], [], []
        for k in keys:
            routed = rt.route(cand, llm[k], bl[k], maxt)
            deliv = rt.delivered_items(routed, index)
            r = rt.recall(appl[k], deliv)
            if r is None:
                continue
            recs.append(r)
            ar = [x for x in appl[k] if x in routable]
            rr = rt.recall(ar, deliv)
            if rr is not None:
                recs_r.append(rr)
            toks.append(rt.routed_tokens(routed, tokens))
        stats[cand] = {"recall": float(np.mean(recs)), "recall_routable": float(np.mean(recs_r)) if recs_r else 0.0,
                       "tokens": float(np.mean(toks)), "emails": len(recs),
                       "classification_cost_usd": 0.0 if cand == "baseline" else float(cost.loc[keys].mean())}
    return stats


def step_routers(ctx: Context) -> dict:
    margin = float(cc()["router"]["recall_margin"])
    out = {"rule": {"recall_margin": margin, "max_tag_sections": int(cc()["router"]["max_tag_sections"]),
                    "candidates": rt.CANDIDATES}, "configs": {}}
    routers = {}
    for cfg, m in A_CONFIGS.items():
        stats = router_stats(m, "A")
        chosen = rt.choose(stats, margin)
        out["configs"][cfg] = {"model": m, "stats": stats, "chosen": chosen}
        routers[cfg] = {"model_key": m, "model": model_spec(m)["snapshot"], "router": chosen,
                        "classifier_prompt": best_version(m), "thresholds": f"results/phase03/thresholds_{safe(m)}.json",
                        "baseline": "models/baseline_tfidf.joblib", "max_tag_sections": out["rule"]["max_tag_sections"],
                        "uses_llm": chosen != "baseline"}
    write_json(R("router_selection.json"), out)
    write_json(R("routers.json"), {"routers": routers, "layer_version": "v1"})
    return {c: v["chosen"] for c, v in out["configs"].items()}


def step_devb(ctx: Context) -> dict:
    df = dev_df()
    routers = read_json(R("routers.json"))["routers"]
    out = {}
    nat_b = df[mask(df, "B", True)]
    maxt = int(cc()["router"]["max_tag_sections"])
    for cfg, r in routers.items():
        stats = router_stats(r["model_key"], "B")
        llm = view_from_frame(pd.read_parquet(R(f"dev_pred_{safe(r['model_key'])}.parquet")))
        bl = view_from_frame(pd.read_parquet(R("dev_pred_baseline.parquet")))
        routed = [rt.route(r["router"], llm[k], bl[k], maxt)["tags"] for k in nat_b["key"]]
        met = mt.multilabel_metrics(mt.binarize(list(nat_b["tags_gold"]), tag_ids()), mt.binarize(routed, tag_ids()), tag_ids())
        out[cfg] = {"router": r["router"], "recall": stats[r["router"]]["recall"],
                    "recall_routable": stats[r["router"]]["recall_routable"], "tokens": stats[r["router"]]["tokens"],
                    "emails": stats[r["router"]]["emails"], "routed_tags_micro_f1": met["micro_f1"],
                    "routed_tags_macro_f1": met["macro_f1"], "all_candidates": stats}
    write_json(R("devb_measurement.json"), out)
    return {c: round(v["recall"], 3) for c, v in out.items()}


# ------------------------------------------------------------------------------------------
# 8. Freeze, summary, gate
# ------------------------------------------------------------------------------------------


def used_prompts() -> list[str]:
    vs = {V1, "classifier_refine_v1"} | {f"classifier_v{k}" for k in REFINE_ROUNDS if prompt_exists(f"classifier_v{k}")}
    return sorted(vs)


def step_freeze(ctx: Context) -> dict:
    fz = {"prompts": {v: config.sha256_file(config.path("prompts", f"{v}.md")) for v in used_prompts()},
          "selected": {m: best_version(m) for m in MODEL_KEYS},
          "fewshot_sha256": config.sha256_text(config.canonical_json(read_json(R("fewshot.json"))["examples"])),
          "versions_sha256": config.sha256_text(config.canonical_json(versions_info())),
          "baseline_model_sha256": config.sha256_file(config.path("models", "baseline_tfidf.joblib")),
          "thresholds": {m: config.sha256_text(config.canonical_json(read_json(R(f"thresholds_{safe(m)}.json"))))
                         for m in MODEL_KEYS},
          "routers_sha256": config.sha256_text(config.canonical_json(read_json(R("routers.json"))))}
    write_json(R("frozen.json"), fz)
    return {"prompts": len(fz["prompts"])}


def step_summary(ctx: Context) -> dict:
    from src.report.memoria import spend_by_provider

    met = read_json(R("metrics_dev.json"))
    tax = {t["tag_id"]: t for t in taxonomy()}
    evals = {k: read_json(R(f"refine_eval_v{k}.json"), None) for k in [1] + REFINE_ROUNDS}
    per_tag = []
    for t in tag_ids():
        row = {"tag_id": t, "code": tax[t]["code"], "name": tax[t]["name"],
               "support_dev": met["classifiers"]["baseline"]["dev"]["tags"]["per_label"][t]["support"]}
        for name in ["baseline"] + MODEL_KEYS:
            row[name] = met["classifiers"][name]["dev"]["tags"]["per_label"][t]["f1"]
        per_tag.append(row)
    ms = {}
    for name in ["baseline"] + MODEL_KEYS:
        c = met["classifiers"][name]
        ms[name] = {"label": "Baseline (TF-IDF + LR)" if name == "baseline" else lc.LABELS[name],
                    "dev_a": {k: c["dev_a"]["tags"][k] for k in ("micro_f1", "macro_f1", "micro_precision", "micro_recall",
                                                                 "hamming_loss", "subset_accuracy", "cardinality_pred")},
                    "dev_b": {k: c["dev_b"]["tags"][k] for k in ("micro_f1", "macro_f1", "micro_precision", "micro_recall",
                                                                 "hamming_loss", "subset_accuracy", "cardinality_pred")},
                    "dev": {k: c["dev"]["tags"][k] for k in ("micro_f1", "macro_f1", "micro_precision", "micro_recall",
                                                             "hamming_loss", "subset_accuracy", "cardinality_gold",
                                                             "cardinality_pred", "n")},
                    "situations": c["dev"]["situations"], "queue_agreement": c["queue_agreement"],
                    "ece": c["calibration"]["ece"], "confusion": c["confusion"][:5]}
        for k in ("validity", "cost_usd_per_email", "latency_ms_median", "prompt_version", "model", "effort", "processing"):
            if k in c:
                ms[name][k] = c[k]
        if name != "baseline":
            ms[name]["thresholds"] = read_json(R(f"thresholds_{safe(name)}.json"))
    summ = {"fewshot": read_json(R("fewshot.json")), "baseline_cv": read_json(R("baseline_cv.json")),
            "refinement": {f"v{k}": ev for k, ev in evals.items() if ev}, "versions": versions_info(),
            "selection": selection(), "classifiers": ms, "per_tag": per_tag, "figure": met["figure"],
            "determinism": {k: v for k, v in read_json(R("determinism.json")).items() if k != "keys"},
            "routers": read_json(R("router_selection.json")), "dev_b": read_json(R("devb_measurement.json")),
            "dev_rows": {"dev": int(mask(dev_df(), None, True).sum()), "dev_stress": int(mask(dev_df(), None, False).sum()),
                         "dev_a": int(mask(dev_df(), "A", True).sum()), "dev_b": int(mask(dev_df(), "B", True).sum())},
            "config": cc(), "spend_usd": spend_by_provider()}
    for m in MODEL_KEYS:
        d = summ["determinism"]["models"][m]
        d.pop("pairs_list", None)
    write_json(R("summary.json"), summ)
    return {"classifiers": len(ms)}


OUTPUTS = ["results/phase03/dev_pred_baseline.parquet", "results/phase03/dev_pred_41m.parquet",
           "results/phase03/dev_pred_54m.parquet", "results/phase03/dev_pred_6L.parquet", "results/phase03/dev_pred_6S.parquet",
           "results/phase03/thresholds_41m.json", "results/phase03/thresholds_54m.json", "results/phase03/thresholds_6L.json",
           "results/phase03/thresholds_6S.json", "results/phase03/routers.json", "results/phase03/router_selection.json",
           "results/phase03/metrics_dev.json", "results/phase03/devb_measurement.json", "results/phase03/determinism.json",
           "results/phase03/fewshot.json", "results/phase03/baseline_cv.json", "results/phase03/prompt_selection.json",
           "results/phase03/frozen.json", "results/phase03/summary.json", "report/figures/phase03_calibration.png",
           "report/memoria/built/memoria.md", "report/memoria/built/CAS_project_memoria.docx",
           "report/memoria/built/CAS_project_memoria.pdf", "results/gates/phase03.json"]
INPUTS = ["data/processed/taxonomy.json", "data/processed/pool.parquet", "data/processed/dev.parquet",
          "data/processed/dev_stress.parquet", "knowledge/applicability_dev_v1.parquet", "knowledge/layer_index.json",
          "knowledge/response_layer_v1.json", "configs/experiments.yaml", "configs/situations.yaml",
          "configs/models.yaml", "prompts/classifier_v1.md", "prompts/classifier_refine_v1.md"]


def _determinism_status() -> str:
    """The gate status implied by classifier determinism (`pass`, or `degraded` between floor and target)."""
    return read_json(R("summary.json"))["determinism"]["status"]


def step_gate(ctx: Context) -> dict:
    from src.guards import write_gate

    base_t = read_json(R("tests.json"), {}) or {}
    mem = run_pytest(PHASE, "memoria", ctx.mode)
    tests = {**(base_t.get("tests") or {}), **mem}
    ok = bool(tests) and all(t["outcome"] == "passed" for t in tests.values())
    s = read_json(R("summary.json"))
    det = s["determinism"]
    status = "fail" if not ok else ("degraded" if det["status"] == "degraded" else "pass")
    notes = []
    if status == "degraded":
        notes.append(f"classifier determinism below its target: lowest identical-tag-set rate {det['min_rate']:.3f}")
    measured = {"micro_f1_dev": {m: s["classifiers"][m]["dev"]["micro_f1"] for m in ["baseline"] + MODEL_KEYS},
                "macro_f1_dev": {m: s["classifiers"][m]["dev"]["macro_f1"] for m in ["baseline"] + MODEL_KEYS},
                "determinism": {m: v["rate"] for m, v in det["models"].items()},
                "prompt_versions": {m: v["version"] for m, v in s["selection"].items()},
                "routers": {c: v["chosen"] for c, v in s["routers"]["configs"].items()},
                "routing_recall_dev_a": {c: v["stats"][v["chosen"]]["recall"] for c, v in s["routers"]["configs"].items()},
                "routing_recall_dev_b": {c: v["recall"] for c, v in s["dev_b"].items()},
                "spend_usd": s["spend_usd"]}
    g = config.experiments_cfg()["gates"]
    thresholds = {"classifier_determinism": g["classifier_determinism"],
                  "classifier_micro_f1_floor": g["classifier_micro_f1_floor"], "refine": cc()["refine"],
                  "router": cc()["router"]}
    gate = write_gate(PHASE, status, tests, measured=measured, thresholds=thresholds, notes=notes, run_id=ctx.run_id)
    lines = [f"few-shot examples: {len(s['fewshot']['examples'])} pool emails covering {len(s['fewshot']['tags_covered'])} tags"]
    for k in [2, 3]:
        ev = s["refinement"].get(f"v{k - 1}")
        if ev:
            trig = [m for m, v in ev["models"].items() if v.get("trigger")]
            lines.append(f"prompt refinement round {k - 1}: " + (f"models {', '.join(trig)} -> classifier_v{k}" if trig and f"classifier_v{k}" in s["versions"]
                                                             else "not needed"))
    lines.append("selected prompt versions: " + ", ".join(f"{m} {v['version']}" for m, v in s["selection"].items()))
    lines.append("routers: " + ", ".join(f"{c} {v['chosen']}" for c, v in s["routers"]["configs"].items()))
    lines.append(f"determinism: lowest rate {det['min_rate']:.3f} ({det['status']})")
    record_decisions(PHASE, lines)
    extra = [f"prompts/classifier_v{k}.md" for k in REFINE_ROUNDS if prompt_exists(f"classifier_v{k}")]
    write_manifest(ctx, INPUTS + extra, OUTPUTS + ["models/baseline_tfidf.joblib"])
    if not ok:
        raise RuntimeError(f"gate failed: {[k for k, v in tests.items() if v['outcome'] != 'passed']}")
    return {"status": gate["status"], "tests": len(tests)}


# ------------------------------------------------------------------------------------------
# Steps
# ------------------------------------------------------------------------------------------


def steps() -> list[Step]:
    out = [Step("fewshot", run=step_fewshot, after=[])]
    v1 = lambda: V1  # noqa: E731
    ends = []
    order = sorted(MODEL_KEYS, key=lambda m: model_spec(m)["flex"])   # batch-only models first
    for m in order:
        s, end = task_steps("v1", m, v1, items_v1(m), ["fewshot"])
        out += s
        ends.append(end)
    out += [Step("baseline_features", run=step_baseline_features, after=[], min_seconds=100),
            Step("baseline_cv", run=step_baseline_cv, after=["baseline_features"], min_seconds=70),
            Step("baseline_fit", run=step_baseline_fit, after=["baseline_cv"], min_seconds=100)]
    out.append(Step("eval_v1", run=step_eval(1), after=ends + ["baseline_fit"]))
    prev = "eval_v1"
    for k in REFINE_ROUNDS:
        out += batch_task(PHASE, f"refine_v{k}", build_refine(k), after=[prev])
        out.append(Step(f"write_prompt_v{k}", run=step_write_prompt(k), after=[f"refine_v{k}_retry"]))
        ends = []
        for m in order:
            s, end = task_steps(f"v{k}", m, (lambda k=k: f"classifier_v{k}"), items_refine(m, k), [f"write_prompt_v{k}"])
            out += s
            ends.append(end)
        out.append(Step(f"eval_v{k}", run=step_eval(k), after=ends))
        prev = f"eval_v{k}"
    out.append(Step("select", run=step_select, after=[prev]))
    ends = []
    for m in order:
        s, end = task_steps("final", m, (lambda m=m: best_version(m)), items_final(m), ["select"])
        out += s
        ends.append(end)
        s, end = task_steps("repeat", m, (lambda m=m: best_version(m)), items_repeat(m), ["select"])
        out += s
        ends.append(end)
    out.append(Step("evaluate", run=step_evaluate, after=ends, min_seconds=60))
    out.append(Step("determinism", run=step_determinism, after=["evaluate"]))
    out.append(Step("routers", run=step_routers, after=["evaluate"]))
    out.append(Step("devb", run=step_devb, after=["routers"]))
    out.append(Step("freeze", run=step_freeze, after=["devb", "determinism"]))
    out.append(Step("summary", run=step_summary, after=["freeze"]))
    out.append(Step("tests", run=tests_step(PHASE, gate_status=_determinism_status), after=["summary"], min_seconds=120))
    out.append(Step("memoria", run=memoria_step(PHASE), after=["tests"], min_seconds=90))
    out.append(Step("gate", run=step_gate, after=["memoria"], min_seconds=90))
    return out
