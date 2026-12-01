"""Phase 7 - Final evaluation on the test set (run once).

Steps: unlock the test block and the test stress set through the guard (logged) -> baseline predictions
-> applicability labels for layer v1 and the final layer (utility model, Message Batches) -> GPT-4.1 mini
first: its classifier, the routing of A-4.1m and the generation of D-4.1m and A-4.1m (v1 and final) ->
the classifiers and routing of the other architecture configurations -> the generation of every other
configuration and layer version of the analysis plan, with the consistency study (50 emails x 2 extra
generations for D-6L, A-6L, F-6L and D-6S) -> responses tables -> reviews by the frozen reviewer, with a
correction call for a 25% sample of the non-acceptable responses whose review has no corrected response ->
reliability on test (self-consistency on 5% of the responses, the secondary reviewer on 50 responses per
configuration) -> deterministic checks and JIS -> metrics -> classification metrics -> consistency ->
pre-registered statistics -> results.sqlite -> summary -> validation tests -> memoria -> gate.

Generation follows the Phase 4 attempt chains through the response cache (first answer, then at most one
regeneration with a technical message). Flex passes pause after "resource unavailable" responses and
continue at a lower concurrency; batch passes take what is still missing; a request still without a
provider result after the last pass, or refused by the provider's usage policy, is a system error of its
pair (counted as not acceptable). The test emails are read only through the guard of `src/guards.py`.
"""
from __future__ import annotations

import copy
import io
import json
import time
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np
import pandas as pd

from src import config
from src.classify import baseline as base
from src.classify import metrics as mt
from src.classify import router as rt
from src.data import prepare
from src.evaluate import reliability as rel
from src.evaluate import reviewer as rv
from src.evaluate import rule_checks as rc
from src.generate import generator as gen
from src.io_safe import copy_in, overwrite_in_place, read_json, read_jsonl, scratch_dir, sqlite_connect, write_json
from src.knowledge import applicability as appl
from src.knowledge import layer as lay
from src.llm import (BadRequest, BudgetExceeded, FlexUnavailable, LLMRequest, ModelUnavailable, ReplayMiss, StopError,
                     Usage, compute_cost)
from src.phases import phase02 as p2
from src.phases import phase03 as p3
from src.phases import phase04 as p4
from src.phases import phase05 as p5
from src.phases.batching import _make_step, _stop, batch_task, load_results, work_dir
from src.phases.common import memoria_step, record_decisions, results_dir, run_pytest, tests_step, write_manifest
from src.prompts import render
from src.runner import Context, Step, StepPartial

PHASE = 7
TD = "results/phase07/test"
SITS = ["urgent", "other_department", "aggressive_tone"]
SIT_ORDER = ["aggressive_tone", "other_department", "urgent"]
MODEL_ORDER = ["4.1m", "6L", "5.4m", "6S"]          # GPT-4.1 mini first (shutdown on 14 Jan 2027)
QTYPES = ["procedure_policy", "technical", "general_info"]
LOCKED = ("test_pool.parquet", "test_stress.parquet")
EMAILS = f"{TD}/emails.parquet"


def R(name: str):
    return results_dir(PHASE) / name


def W(name: str):
    return work_dir(PHASE) / name


def T(*parts: str):
    p = config.path(TD, *parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def write_parquet(df: pd.DataFrame, p) -> None:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    overwrite_in_place(p, buf.getvalue())


def seed(name: str) -> int:
    return prepare.derived_seed(f"phase07_{name}")


# ------------------------------------------------------------------------------------------
# Plan and configuration
# ------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def AP() -> dict:
    return config.load_yaml("analysis_plan.yaml")


@lru_cache(maxsize=1)
def EXP() -> dict:
    return config.experiments_cfg()


def RVC() -> dict:
    return EXP()["revision"]


def gc() -> dict:
    return EXP()["generation"]


def primary() -> str:
    return AP()["endpoints"]["primary"]


def margin() -> float:
    return float(AP()["endpoints"]["margin"])


def alpha() -> float:
    return float(AP()["confirmatory_family"]["alpha"])


def final_version() -> str:
    return AP()["layer"]["final_version"]


def block() -> int:
    return int(AP()["test_set"]["block"])


def runs() -> list[dict]:
    """Every (configuration, layer version) pair of the analysis plan, GPT-4.1 mini first."""
    out = []
    for c in AP()["configurations"]:
        for v in c["layer_versions"]:
            out.append({"config": c["config"], "layer": v, "name": f"{c['config']}/{v}"})
    return sorted(out, key=lambda r: (MODEL_ORDER.index(p4.mkey(r["config"])), r["config"], r["layer"]))


def run_names() -> list[str]:
    return [r["name"] for r in runs()]


def layers_of(cfg_id: str) -> list[str]:
    return next(list(c["layer_versions"]) for c in AP()["configurations"] if c["config"] == cfg_id)


def final_layer_of(cfg_id: str) -> str:
    ls = layers_of(cfg_id)
    if ls == ["none"]:
        return "none"
    return final_version() if final_version() in ls else ls[-1]


def final_run(cfg_id: str) -> str:
    return f"{cfg_id}/{final_layer_of(cfg_id)}"


def cons() -> dict:
    return AP()["consistency_study"]


def cons_runs() -> list[tuple[str, str]]:
    return [(c, final_layer_of(c)) for c in cons()["configs"]]


def run_path(cfg_id: str, layer: str, kind: str) -> str:
    return f"{TD}/{cfg_id}/{layer}/{kind}.parquet"


def cons_path(kind: str) -> str:
    return f"{TD}/consistency/{kind}.parquet"


def is_arch(cfg_id: str) -> bool:
    return gen.kind_of(p4.cfgs()[cfg_id]) == "arch"


def a_configs() -> list[str]:
    return [c["config"] for c in AP()["configurations"] if is_arch(c["config"])]


@lru_cache(maxsize=1)
def routers() -> dict:
    return read_json(config.path("results", "phase03", "routers.json"))["routers"]


def cls_models() -> list[str]:
    ms = {routers()[c]["model_key"] for c in a_configs() if routers()[c]["uses_llm"]}
    return [m for m in MODEL_ORDER if m in ms]


def gen_models() -> list[str]:
    ms = {p4.mkey(r["config"]) for r in runs()}
    return [m for m in MODEL_ORDER if m in ms]


def proc(m: str) -> str:
    return "flex" if p4.is_flex(m) else "batch"


@lru_cache(maxsize=None)
def kn(layer: str) -> gen.Knowledge:
    return gen.load_knowledge("v1" if layer == "none" else layer)


@lru_cache(maxsize=1)
def taxonomy() -> list[dict]:
    return read_json(config.path("data", "processed", "taxonomy.json"))["themes"]


@lru_cache(maxsize=1)
def tag_info() -> dict:
    return {t["tag_id"]: t for t in taxonomy()}


@lru_cache(maxsize=None)
def layer_doc(v: str) -> dict:
    return read_json(config.path("knowledge", f"response_layer_{v}.json"))


@lru_cache(maxsize=None)
def index_of(v: str) -> dict:
    f = "layer_index.json" if v == "v1" else f"layer_index_{v}.json"
    return read_json(config.path("knowledge", f))


def layer_versions() -> list[str]:
    vs = {v for c in AP()["configurations"] for v in c["layer_versions"] if v != "none"}
    return sorted(vs)


@lru_cache(maxsize=1)
def prices() -> dict:
    return config.prices_cfg()


def common_share() -> float:
    return float((prices().get("cached_share") or {}).get("openai_flex", 0.0))


def common_cost(model: str, usages: list[dict]) -> float:
    """API cost at the common price basis: standard list prices, with the same cached share of the input
    tokens (the measured Flex share of Phase 0) for every configuration."""
    tin = sum(int(u.get("input", 0)) for u in usages)
    tout = sum(int(u.get("output", 0)) for u in usages)
    return compute_cost(prices(), model, Usage(input=tin, cached=int(round(common_share() * tin)), output=tout), "standard")


# ------------------------------------------------------------------------------------------
# 1. Unlock: the test block and the test stress set through the guard
# ------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def qmap() -> dict:
    return {t: q for q, ts in AP()["definitions"]["query_types"].items() for t in ts}


def query_type(tags) -> str:
    q = {qmap().get(t) for t in tags}
    return next((x for x in QTYPES if x in q), "general_info")


def first_situation(sits) -> str:
    return next((s for s in SIT_ORDER if s in set(sits)), "none")


def locked_hashes() -> dict:
    return {f: config.sha256_file(config.path("data", "processed", f)) for f in LOCKED}


def _lst(x) -> list[str]:
    return sorted(str(v) for v in x) if x is not None else []


def step_unlock(ctx: Context) -> dict:
    from src.guards import load_test_block, require_gates

    require_gates(list(range(0, 7)))
    before = locked_hashes()
    pool = load_test_block(PHASE, "test_pool")
    st = load_test_block(PHASE, "test_stress")
    wcol = f"sample_weight_b{block()}"
    nat = pd.DataFrame({
        "key": pool["ticket_id"].astype(str), "ticket_id": pool["ticket_id"].astype(str), "split": "test",
        "subject": pool["subject"].fillna("").astype(str), "body": pool["body"].fillna("").astype(str),
        "text": pool["text"].fillna("").astype(str), "queue": pool["queue"].astype(str),
        "priority": pool["priority"].astype(str), "tags_gold": [_lst(x) for x in pool["tags_gold"]],
        "situations": [_lst(x) for x in pool["situations"]], "block": pool["block"].astype(int),
        "order": pool["order"].astype(int) if "order" in pool else -1, "weight": pool[wcol].astype(float)})
    sdf = pd.DataFrame({
        "key": st["stress_id"].astype(str), "ticket_id": st["source_ticket_id"].astype(str), "split": "test_stress",
        "subject": st["subject"].fillna("").astype(str), "body": st["body"].fillna("").astype(str),
        "text": st["text"].fillna("").astype(str), "queue": st["queue"].astype(str), "priority": st["priority"].astype(str),
        "tags_gold": [_lst(x) for x in st["tags_gold"]], "situations": [_lst(x) for x in st["situations"]],
        "block": 0, "order": -1, "weight": 1.0})
    df = pd.concat([nat.sort_values("key"), sdf.sort_values("key")], ignore_index=True)
    df["query_type"] = [query_type(t) for t in df["tags_gold"]]
    df["situation"] = [first_situation(s) for s in df["situations"]]
    write_parquet(df, T("emails.parquet"))
    out = {"block": block(), "emails": int((df["split"] == "test").sum()),
           "stress_emails": int((df["split"] == "test_stress").sum()), "locked_sha256_before": before,
           "pool_rows_read": int(len(pool)), "stress_rows_read": int(len(st))}
    write_json(R("unlock.json"), out)
    return {"emails": out["emails"], "stress_emails": out["stress_emails"]}


_EM: dict = {}


def emails_df() -> pd.DataFrame:
    p = T("emails.parquet")
    k = p.stat().st_mtime_ns
    if _EM.get("k") != k:
        df = pd.read_parquet(p)
        for c in ("tags_gold", "situations"):
            df[c] = [list(x) for x in df[c]]
        df["subject"] = df["subject"].fillna("")
        df["body"] = df["body"].fillna("")
        _EM.update(k=k, df=df, rows={r["key"]: r for r in df.to_dict("records")})
    return _EM["df"]


def rows() -> dict:
    emails_df()
    return _EM["rows"]


def keys() -> list[str]:
    return list(emails_df()["key"])


def natural_keys() -> list[str]:
    df = emails_df()
    return list(df.loc[df["split"] == "test", "key"])


def email_of(key: str) -> str:
    r = rows()[key]
    return f"{r['subject']}\n{r['body']}"


def pred_input() -> pd.DataFrame:
    df = emails_df()[["key", "ticket_id", "split"]].copy()
    df["dev_part"] = ""
    return df


# ------------------------------------------------------------------------------------------
# 2. Classical baseline
# ------------------------------------------------------------------------------------------


def baseline_thresholds() -> dict:
    return read_json(config.path("results", "phase03", "baseline_cv.json"))["thresholds"]


def step_baseline(ctx: Context) -> dict:
    import joblib  # type: ignore

    m = joblib.load(config.path("models", "baseline_tfidf.joblib"))
    df = emails_df()
    X = base.transform(m["vectorizers"], df["text"].tolist())
    probs = base.predict(m["models"], X)
    buf = io.BytesIO()
    np.save(buf, probs)
    overwrite_in_place(W("baseline_test_probs.npy"), buf.getvalue())
    tids = p3.tag_ids()
    thr = baseline_thresholds()
    Cb, Sb = probs[:, :len(tids)], probs[:, len(tids):]
    primb = np.argmax(Cb, axis=1)
    Ptb = mt.apply_tags(Cb, 1.0, {t: thr[t] for t in tids}, tids, primb)
    Psb = (Sb >= np.array([thr[s] for s in SITS]) - 1e-12).astype(np.int8)
    fr = p3.pred_frame(pred_input(), "baseline", "baseline_tfidf", Cb, Sb, primb, np.zeros(len(df), bool), Ptb, Psb, None)
    write_parquet(fr, T("predictions", "baseline.parquet"))
    return {"rows": len(fr)}


def baseline_full() -> dict:
    """Baseline confidences per test row (the fallback of an LLM classifier without a valid answer)."""
    probs = np.load(W("baseline_test_probs.npy"))
    thr = baseline_thresholds()
    tids = p3.tag_ids()
    out = {}
    for i, key in enumerate(keys()):
        tc = {t: float(probs[i, j]) for j, t in enumerate(tids)}
        sc = {s: float(probs[i, len(tids) + j]) for j, s in enumerate(SITS)}
        out[key] = {"tag_conf": tc, "sit_conf": sc, "primary": tids[int(np.argmax(probs[i, :len(tids)]))],
                    "tags": [t for t in tids if tc[t] >= thr[t] - 1e-12],
                    "situations": [s for s in SITS if sc[s] >= thr[s] - 1e-12]}
    return out


# ------------------------------------------------------------------------------------------
# 3. Applicability labels (layer v1 and the final layer; gold tags and situations)
# ------------------------------------------------------------------------------------------


def appl_prompt() -> str:
    return read_json(config.path("results", "phase02", "applicability_reliability.json"))["selected"]


def appl_candidates(row: dict, v: str) -> list[str]:
    return appl.candidates(row["tags_gold"], row["situations"], index_of(v))


def appl_request(row: dict, v: str, attempt: int) -> LLMRequest:
    by_id = {x["item_id"]: x for x in lay.active(layer_doc(v)["items"])}
    cand = appl_candidates(row, v)
    sc = config.load_yaml("situations.yaml")["situations"]
    ti = tag_info()
    topics = [f"{ti[t]['name']} ({ti[t]['definition']})" for t in row["tags_gold"]]
    sits = [f"{lay.SITUATION_NAMES[s]} ({' '.join(sc[s]['definition'].split())})" for s in row["situations"]]
    pv = appl_prompt()
    system, user = render(pv, email=row["text"], topics=topics, situations=sits, items=[lay.render_item(by_id[i]) for i in cand])
    schema = p2.obj({"applicable_item_ids": p2.arr({"type": "string", "enum": cand}), "has_applicable_qa": p2.B,
                     "reason": p2.S})
    return p2.utility(pv, system, user, schema, 1500, attempt, {"phase": PHASE, "key": row["key"], "layer": v, "prompt": pv})


def build_appl(v: str):
    def build(ctx: Context, attempt: int):
        return [(r["key"], appl_request(r, v, attempt)) for r in emails_df().to_dict("records") if appl_candidates(r, v)]
    return build


def appl_path(v: str) -> str:
    return f"{TD}/applicability_{v}.parquet"


def step_appl_write(ctx: Context) -> dict:
    out = {}
    for v in layer_versions():
        res = load_results(PHASE, f"appl_{v}")
        by_id = {x["item_id"]: x for x in lay.active(layer_doc(v)["items"])}
        recs = []
        for r in emails_df().to_dict("records"):
            cand = appl_candidates(r, v)
            x = res.get(r["key"]) or {}
            ok = bool(x.get("ok")) or not cand
            par = x.get("parsed") or {}
            ids = [i for i in cand if i in set(par.get("applicable_item_ids") or [])] if cand else []
            recs.append({"key": r["key"], "ticket_id": r["ticket_id"], "split": r["split"], "layer_version": v,
                         "prompt_version": appl_prompt(), "candidate_item_ids": cand, "applicable_item_ids": ids,
                         "has_applicable_qa": any(by_id[i]["type"] == "qa" for i in ids), "reason": par.get("reason") or "",
                         "ok": ok})
        df = pd.DataFrame(recs)
        write_parquet(df, config.path(appl_path(v)))
        out[v] = {"rows": len(df), "ok": int(df["ok"].sum()), "covered": int(df["has_applicable_qa"].sum())}
    return out


def appl_map(v: str) -> dict:
    df = pd.read_parquet(config.path(appl_path(v)))
    return {r.key: {"ok": bool(r.ok), "items": list(r.applicable_item_ids), "covered": bool(r.has_applicable_qa)}
            for r in df.itertuples()}


# ------------------------------------------------------------------------------------------
# Provider-side outcomes: usage-policy refusals and requests without a result
# ------------------------------------------------------------------------------------------

_REG: dict = {}


def _registry(name: str) -> dict:
    if name not in _REG:
        _REG[name] = dict(read_json(W(f"{name}.json"), {}) or {})
    return _REG[name]


def refusals() -> dict:
    return _registry("refusals")


def no_results() -> dict:
    return _registry("no_result")


def record(name: str, key: str, info: dict) -> None:
    d = _registry(name)
    if key in d:
        return
    d[key] = info
    write_json(W(f"{name}.json"), dict(sorted(d.items())))


def record_refusal(key: str, ref: dict, error) -> None:
    record("refusals", key, {"ref": dict(ref or {}), "error": str(error)[:300]})


def absorb_batch_refusals(prefix: str) -> None:
    for f in sorted(work_dir(PHASE).glob(f"{prefix}_b*.json")):
        for iid, v in (read_json(f, {}) or {}).items():
            if not v.get("ok") and p4.is_refusal(v.get("error", "")):
                record_refusal(iid, {"step": f.stem}, v.get("error", ""))


# ------------------------------------------------------------------------------------------
# Shared passes: paced Flex and batch passes over the missing requests
# ------------------------------------------------------------------------------------------


def unstarted_cancel(step_state: dict | None) -> bool:
    """True when every chunk of a batch pass was cancelled by the stall rule before any request finished."""
    chunks = (step_state or {}).get("chunks") or []
    return bool(chunks) and all(c.get("cancel_requested") and c.get("finished_at_cancel") == 0 for c in chunks)


def flex_step(name: str, m: str, pending_fn, once: bool, after: list[str]) -> Step:
    """Flex calls for every missing request (`once`: each request at most once, the completion pass).

    "Resource unavailable" responses pause the pass for `flex_retry_pause_seconds`; the requests still
    without a provider result are then sent again at `flex_retry_concurrency` concurrent calls, for at most
    `flex_retry_rounds` such rounds, before the next batch pass takes what is still missing. Three rounds
    in a row without any new result also hand the rest to the batch pass. A model without Flex support
    skips the step."""

    def run(ctx: Context) -> dict:
        if not p4.is_flex(m):
            return {"processing": "batch"}
        cp = dict(ctx.get_checkpoint({}) or {})
        if cp.get("flex_unavailable"):
            return {"switched_to_batch": True}
        sent = set(cp.get("sent", []))
        slow = int(RVC()["flex_retry_concurrency"])
        conc = slow if (once or cp.get("flex_rounds")) else int(gc()["concurrency"])
        need = float(gc()["round_seconds"][m])
        pause = float(RVC()["flex_retry_pause_seconds"])
        max_rounds = int(RVC()["flex_retry_rounds"])
        calls = 0
        wait = float(cp.get("retry_after", 0)) - time.time()
        if wait > 0:
            if ctx.time_left() < wait + need:
                raise StepPartial()
            time.sleep(wait)
        while True:
            pending = [r for r in pending_fn(ctx) if not (once and r.cache_key() in sent)]
            if not pending:
                break
            for i in range(0, len(pending), 2 * conc):
                if ctx.time_left() < need:
                    raise StepPartial()
                chunk = pending[i:i + 2 * conc]
                try:
                    res = ctx.client.call_many(chunk, concurrency=conc)
                except FlexUnavailable:
                    rounds = int(cp.get("flex_rounds", 0)) + 1
                    cp = {**cp, "sent": sorted(sent), "flex_rounds": rounds}
                    if rounds > max_rounds:
                        ctx.checkpoint({**cp, "flex_unavailable": True})
                        return {"switched_to_batch": True, "calls": calls, "flex_rounds": rounds}
                    if ctx.time_left() < pause + need:
                        ctx.checkpoint({**cp, "retry_after": time.time() + pause})
                        raise StepPartial()
                    ctx.checkpoint(cp)
                    time.sleep(pause)
                    ctx.client.flex_unavailable_streak = 0
                    conc = slow
                    break
                except (StopError, BudgetExceeded) as exc:
                    raise _stop(exc) from exc
                calls += len(chunk)
                fatal, got = None, 0
                for req, x in zip(chunk, res):
                    sent.add(req.cache_key())
                    if isinstance(x, BadRequest) and p4.is_refusal(x):
                        record_refusal(req.cache_key(), req.template_ref, x)
                        got += 1
                    elif isinstance(x, (ReplayMiss, BadRequest, ModelUnavailable)):
                        fatal = fatal or x
                    elif not isinstance(x, Exception):
                        got += 1
                stuck = 0 if got else int(cp.get("stuck", 0)) + 1
                cp = {**cp, "sent": sorted(sent), "stuck": stuck}
                ctx.checkpoint(cp)
                if fatal is not None:
                    raise fatal
                if stuck >= 3:
                    ctx.checkpoint({**cp, "flex_unavailable": True})
                    return {"switched_to_batch": True, "calls": calls, "stuck": stuck}
        return {"calls": calls}

    return Step(name, kind="sync_llm", run=run, after=after, max_attempts=4)


def batch_pass(name: str, m: str, pending_fn, after: list[str], skip_if_unstarted: str | None = None,
               prefix: str = "") -> Step:
    """A batch pass over the missing requests. With `skip_if_unstarted`, the pass submits nothing when that
    earlier batch pass was cancelled before any request finished and the model supports Flex: its requests
    go to the completion pass in Flex, and the last batch pass takes whatever is still missing."""

    def build(ctx: Context, _attempt: int):
        if skip_if_unstarted and p4.is_flex(m) and unstarted_cancel(ctx.state["steps"].get(skip_if_unstarted)):
            return []
        if prefix:
            absorb_batch_refusals(prefix)
        out = []
        for r in pending_fn(ctx):
            b = copy.copy(r)
            b.processing = "batch"
            out.append((b.cache_key(), b))
        return out

    return _make_step(PHASE, name, name, build, 0, after, None)


def chain(tag: str, m: str, pending_for, attempts: int, after: list[str]) -> tuple[list[Step], str]:
    """flex -> batch passes b0..b{n-1} -> completion pass in Flex -> last batch pass."""
    out = [flex_step(f"{tag}_flex", m, pending_for(None), False, after)]
    prev = out[-1].name
    for j in range(attempts):
        out.append(batch_pass(f"{tag}_b{j}", m, pending_for(j), [prev], f"{tag}_b0" if j > 0 else None, tag))
        prev = out[-1].name
    out.append(flex_step(f"{tag}_complete", m, pending_for(None), True, [prev]))
    out.append(batch_pass(f"{tag}_b{attempts}", m, pending_for(None), [out[-1].name], None, tag))
    return out, out[-1].name


# ------------------------------------------------------------------------------------------
# 4. LLM classifiers and routing of the architecture configurations
# ------------------------------------------------------------------------------------------


def cls_rows() -> list[dict]:
    return emails_df()[["key", "subject", "body"]].to_dict("records")


def cls_walk(client, m: str, row: dict):
    st, k, req, parsed, hits = p3.walk(client, m, p3.best_version(m), row, 0)
    if st == "missing" and (req.cache_key() in refusals() or req.cache_key() in no_results()):
        return "failed", k + 1, None, None, hits
    return st, k, req, parsed, hits


def cls_pending(m: str):
    def for_j(j):
        def f(ctx: Context) -> list[LLMRequest]:
            out, seen = [], set()
            for r in cls_rows():
                w = cls_walk(ctx.client, m, r)
                if w[0] == "missing" and (j is None or w[1] <= j) and w[2].cache_key() not in seen:
                    seen.add(w[2].cache_key())
                    out.append(w[2])
            return out
        return f
    return for_j


def pred_path(m: str) -> str:
    return f"{TD}/predictions/{p3.safe(m)}.parquet"


def routing_path(cfg_id: str) -> str:
    return f"{TD}/routing_{cfg_id}.json"


def step_cls_write(m: str):
    def run(ctx: Context) -> dict:
        absorb_batch_refusals(f"cls_{p3.safe(m)}")
        bl = baseline_full()
        preds, usage = [], {}
        for r in cls_rows():
            st, k, req, parsed, hits = cls_walk(ctx.client, m, r)
            if st == "missing":
                if ctx.mode != "live":
                    raise RuntimeError(f"no classification for {m} {r['key']} in {ctx.mode} mode")
                record("no_result", req.cache_key(), {"kind": "classification", "model": m, "key": r["key"],
                                                      "reason": "no provider result after the batch passes and the completion pass"})
                st, parsed = "failed", None
            rec = {"key": r["key"], "state": st, "attempts": len(hits),
                   "cost_usd": float(sum(float(h.get("cost_usd") or 0) for h in hits)),
                   "latency_ms": int(sum(int(h.get("latency_ms") or 0) for h in hits)),
                   "processing": (hits[-1].get("processing") if hits else "")}
            if st == "ok":
                tc, sc, prim = p3.lc.confidences(parsed, p3.tag_ids())
                rec.update({"tag_conf": tc, "sit_conf": sc, "primary": prim})
            usage[r["key"]] = common_cost(p3.model_spec(m)["snapshot"], [h.get("usage") or {} for h in hits])
            preds.append(rec)
        C, S, prim, fb = p3.conf_matrix(preds, bl)
        thr = read_json(config.path("results", "phase03", f"thresholds_{p3.safe(m)}.json"))
        Pt, Ps = p3.apply(thr, C, S, prim)
        fr = p3.pred_frame(pred_input(), m, p3.best_version(m), C, S, prim, fb, Pt, Ps, preds)
        fr["cost_common_usd"] = [round(float(usage[k]), 8) for k in fr["key"]]
        write_parquet(fr, config.path(pred_path(m)))
        out = {"rows": len(fr), "fallback_baseline": int(fb.sum())}
        bl_view = p4.view_from_frame(pd.read_parquet(T("predictions", "baseline.parquet")))
        llm_view = p4.view_from_frame(fr)
        cost = dict(zip(fr["key"], fr["cost_usd"]))
        ccost = dict(zip(fr["key"], fr["cost_common_usd"]))
        for cfg_id in a_configs():
            r_ = routers()[cfg_id]
            if r_["model_key"] != m:
                continue
            emails = {}
            for key in keys():
                routed = rt.route(r_["router"], llm_view.get(key), bl_view[key], int(r_["max_tag_sections"]))
                e = {"tags": routed["tags"], "situations": routed["situations"],
                     "classification_cost_usd": round(float(cost[key]), 8) if r_["uses_llm"] else 0.0,
                     "classification_cost_common_usd": round(float(ccost[key]), 8) if r_["uses_llm"] else 0.0,
                     "tag_conf": {t: float(llm_view[key]["tag_conf"].get(t, 0.0)) for t in routed["tags"]}}
                for v in layers_of(cfg_id):
                    e[f"items_{v}"] = gen.delivered_items(kn(v), routed)
                    e[f"sections_{v}"] = gen.static_sections() + gen.routed_sections(kn(v), routed)
                emails[key] = e
            write_json(config.path(routing_path(cfg_id)), {"config": cfg_id, "router": r_["router"], "model_key": m,
                                                           "classifier_prompt": r_["classifier_prompt"],
                                                           "uses_llm": bool(r_["uses_llm"]), "emails": emails})
            out[cfg_id] = round(float(np.mean([len(e["tags"]) for e in emails.values()])), 2)
        return out
    return run


_ROUT: dict = {}


def routing(cfg_id: str) -> dict:
    p = config.path(routing_path(cfg_id))
    k = (cfg_id, p.stat().st_mtime_ns)
    if _ROUT.get(cfg_id, (None,))[0] != k:
        _ROUT[cfg_id] = (k, read_json(p))
    return _ROUT[cfg_id][1]


def routed_for(cfg_id: str, key: str) -> dict | None:
    if not is_arch(cfg_id):
        return None
    e = routing(cfg_id)["emails"][key]
    return {"tags": list(e["tags"]), "situations": list(e["situations"])}


# ------------------------------------------------------------------------------------------
# 5. Generation (Phase 4 attempt chains) and the consistency study
# ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Item:
    cfg_id: str
    layer: str
    key: str
    sample_index: int
    processing: str


def make(item: Item, attempt: int, reason: str) -> LLMRequest:
    cfg = p4.cfgs()[item.cfg_id]
    return gen.request(item.cfg_id, cfg, rows()[item.key], kn(item.layer), p4.frozen_base(),
                       routed_for(item.cfg_id, item.key), attempt, reason, item.processing, p4.MODELS(), p4.EXP(),
                       sample_index=item.sample_index)


def walk(cache, item: Item):
    """(state, attempt, request, parsed, hits) with state ok | missing | failed (Phase 4 attempt chain)."""
    reason = ""
    hits: list[dict] = []
    kind = gen.kind_of(p4.cfgs()[item.cfg_id])
    ref, nores = refusals(), no_results()
    for k in range(int(gc()["attempts"])):
        req = make(item, k, reason)
        ck = req.cache_key()
        if ck in ref:
            hits.append({"key": ck, "hit": None, "category": "refused", "reason": ref[ck]["error"]})
            return "failed", k + 1, None, None, hits
        if ck in nores:
            hits.append({"key": ck, "hit": None, "category": "no_result", "reason": nores[ck]["reason"]})
            return "failed", k + 1, None, None, hits
        hit = cache.get(ck)
        if hit is None:
            return "missing", k, req, None, hits
        parsed, cat, reason = gen.outcome(hit, req, kind, email_of(item.key), gc())
        hits.append({"key": ck, "hit": hit, "category": cat, "reason": reason})
        if parsed is not None:
            return "ok", k, req, parsed, hits
    return "failed", int(gc()["attempts"]), None, None, hits


def cons_keys() -> list[str]:
    """The consistency emails: natural test emails stratified by query type x situation (proportional
    allocation, largest remainders, at least one email per stratum while the total allows)."""
    p = W("consistency_keys.json")
    stored = read_json(p, None)
    if stored:
        return stored["keys"]
    df = emails_df()
    nat = df[df["split"] == "test"].copy()
    n = int(cons()["emails"])
    nat["stratum"] = nat["query_type"] + "|" + nat["situation"]
    sizes = nat["stratum"].value_counts().sort_index()
    raw = sizes / sizes.sum() * n
    alloc = np.floor(raw).astype(int)
    alloc[(alloc == 0) & (sizes > 0)] = 1
    while alloc.sum() > n:
        alloc[alloc.idxmax()] -= 1
    rem = (raw - np.floor(raw)).sort_values(ascending=False)
    for s in rem.index:
        if alloc.sum() >= n:
            break
        if alloc[s] < sizes[s]:
            alloc[s] += 1
    rng = np.random.default_rng(seed("consistency"))
    out = []
    for s in sizes.index:
        ks = sorted(nat.loc[nat["stratum"] == s, "key"])
        out += [ks[i] for i in sorted(rng.permutation(len(ks))[:int(alloc[s])])]
    out = sorted(out)
    write_json(p, {"keys": out, "allocation": {s: int(alloc[s]) for s in sizes.index}})
    return out


def gen_items(m: str) -> list[Item]:
    out = []
    for r in runs():
        if p4.mkey(r["config"]) == m:
            out += [Item(r["config"], r["layer"], k, 0, proc(m)) for k in keys()]
    for cfg_id, layer in cons_runs():
        if p4.mkey(cfg_id) == m:
            out += [Item(cfg_id, layer, k, int(si), proc(m)) for k in cons_keys() for si in cons()["extra_generations"]]
    return out


def gen_pending(m: str):
    def for_j(j):
        def f(ctx: Context) -> list[LLMRequest]:
            out, seen = [], set()
            for it in gen_items(m):
                w = walk(ctx.client.cache, it)
                if w[0] == "missing" and (j is None or w[1] <= j) and w[2].cache_key() not in seen:
                    seen.add(w[2].cache_key())
                    out.append(w[2])
            return out
        return f
    return for_j


def response_row(it: Item, cache) -> dict:
    st, _, _, parsed, hits = walk(cache, it)
    if st == "missing":
        raise RuntimeError(f"no response for {it}")
    last = hits[-1]["hit"] or {}
    if parsed is None:
        try:
            parsed = json.loads(last.get("text") or "")
        except (json.JSONDecodeError, TypeError):
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
    usage = [(h["hit"] or {}).get("usage") or {} for h in hits]
    r = rows()[it.key]
    cfg = p4.cfgs()[it.cfg_id]
    kind = gen.kind_of(cfg)
    applied = [str(x) for x in (parsed.get("items_applied") or [])] if kind in gen.WITH_ITEMS else []
    routed = routed_for(it.cfg_id, it.key)
    if routed is not None:
        e = routing(it.cfg_id)["emails"][it.key]
        r_items, r_secs = list(e[f"items_{it.layer}"]), list(e[f"sections_{it.layer}"])
        cls_cost, cls_common = float(e["classification_cost_usd"]), float(e["classification_cost_common_usd"])
    else:
        r_items, r_secs, cls_cost, cls_common = [], [], 0.0, 0.0
        if kind == "full":
            r_items = sorted(x["item_id"] for x in lay.active(layer_doc(it.layer)["items"]))
    model = p4.snapshot(p4.mkey(it.cfg_id))
    return {
        "key": it.key, "ticket_id": r["ticket_id"], "split": r["split"], "run": "test", "config_id": it.cfg_id,
        "model": model, "effort": cfg.get("effort") or "", "layer_version": it.layer,
        "prompt_version": gen.TEMPLATES[kind], "base_prompt_version": p4.frozen_base(), "sample_index": int(it.sample_index),
        "response": str(parsed.get("response") or ""), "needs_escalation": bool(parsed.get("needs_escalation", False)),
        "info_requested": [str(x) for x in (parsed.get("info_requested") or [])], "items_applied": applied,
        "items_applied_not_routed": sorted(set(applied) - set(r_items)) if routed is not None else [],
        "routed_tags": list(routed["tags"]) if routed else [], "routed_situations": list(routed["situations"]) if routed else [],
        "routed_sections": r_secs, "routed_items": r_items, "valid": st == "ok", "system_error": st == "failed",
        "attempts": len(hits), "first_attempt_problem": hits[0]["category"],
        "final_problem": "" if st == "ok" else hits[-1]["category"],
        "tokens_in": int(sum(int(u.get("input", 0)) for u in usage)),
        "tokens_cached": int(sum(int(u.get("cached", 0)) for u in usage)),
        "tokens_out": int(sum(int(u.get("output", 0)) for u in usage)),
        "tokens_reasoning": int(sum(int(u.get("reasoning", 0)) for u in usage)),
        "cost_usd": round(float(sum(float((h["hit"] or {}).get("cost_usd") or 0) for h in hits)), 8),
        "cost_common_usd": round(common_cost(model, usage), 8) if usage else 0.0,
        "classification_cost_usd": cls_cost, "classification_cost_common_usd": cls_common,
        "latency_ms": int(last.get("latency_ms") or 0), "processing_mode": last.get("processing") or "",
        "run_id": last.get("run_id") or "", "cache_key": hits[-1]["key"], "chain_keys": [h["key"] for h in hits],
    }


def step_responses(ctx: Context) -> dict:
    for m in gen_models():
        absorb_batch_refusals(f"gen_{p3.safe(m)}")
    cache = ctx.client.cache
    missing = {}
    every = [it for m in gen_models() for it in gen_items(m)]
    for it in every:
        st, a, req, _, _ = walk(cache, it)
        if st == "missing":
            missing[req.cache_key()] = {"kind": "generation", "config": it.cfg_id, "layer": it.layer, "key": it.key,
                                        "sample_index": it.sample_index, "attempt": a,
                                        "reason": "no provider result after the batch passes and the completion pass"}
    if missing:
        if ctx.mode != "live":
            raise RuntimeError(f"{len(missing)} requests have no cached result in {ctx.mode} mode")
        for k, v in missing.items():
            record("no_result", k, v)
    out = {}
    for r in runs():
        df = pd.DataFrame([response_row(Item(r["config"], r["layer"], k, 0, "flex"), cache) for k in keys()])
        write_parquet(df, config.path(run_path(r["config"], r["layer"], "responses")))
        out[r["name"]] = {"n": len(df), "valid": int(df["valid"].sum()), "system_errors": int(df["system_error"].sum())}
    recs = [response_row(Item(c, l, k, int(si), "flex"), cache)
            for c, l in cons_runs() for k in cons_keys() for si in cons()["extra_generations"]]
    cdf = pd.DataFrame(recs)
    write_parquet(cdf, config.path(cons_path("responses")))
    out["consistency"] = {"n": len(cdf), "valid": int(cdf["valid"].sum())}
    write_json(R("responses_written.json"), out)
    return {"runs": len(runs()), "system_errors": int(sum(v.get("system_errors", 0) for v in out.values()))}


# ------------------------------------------------------------------------------------------
# 6. Reviews, corrected responses and the reliability requests
# ------------------------------------------------------------------------------------------

_RESP: dict = {}


def responses_all() -> pd.DataFrame:
    """Every response row (the test runs and the consistency generations), with its review id `rid`."""
    files = [config.path(run_path(r["config"], r["layer"], "responses")) for r in runs()] + [config.path(cons_path("responses"))]
    k = tuple(f.stat().st_mtime_ns if f.exists() else 0 for f in files)
    if _RESP.get("k") != k:
        frames = [pd.read_parquet(f) for f in files if f.exists()]
        df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        if len(df):
            df["response"] = df["response"].fillna("")
            df["run_name"] = df["config_id"] + "/" + df["layer_version"]
            df["rid"] = df["run_name"] + "/" + df["key"] + "#" + df["sample_index"].astype(str)
        _RESP.update(k=k, df=df)
    return _RESP["df"]


def valid_rows(main_only: bool = False) -> list[dict]:
    df = responses_all()
    if not len(df):
        return []
    m = df["valid"] & ~df["system_error"]
    if main_only:
        m &= df["sample_index"] == 0
    return df[m].sort_values("rid").to_dict("records")


def selection() -> dict:
    return p5.selection()


def rreq(model: str, rubric: str, key: str, response: str, si: int = 0, role: str = "reviewer") -> LLMRequest:
    r = rows()[key]
    return rv.review_request(model, rubric, r["subject"], r["body"], response, sample_index=si, role=role, ref={"key": key})


def main_req(row: dict) -> LLMRequest:
    s = selection()
    return rreq(s["primary"], s["rubric"], row["key"], row["response"], 0)


def creq(row: dict, review: dict) -> LLMRequest:
    r = rows()[row["key"]]
    return rv.correction_request(selection()["primary"], r["subject"], r["body"], row["response"], review, ref={"key": row["key"]})


def build_reviews(ctx: Context, _a: int):
    return p5.unique([main_req(r) for r in valid_rows()])


def correction_sample(cache) -> list[tuple[dict, dict]]:
    """The non-acceptable main responses whose review carries no corrected response, and of them the 25%
    random sample that gets a correction call."""
    need = []
    for row in valid_rows(main_only=True):
        r_, _ = p5.review_of(cache, main_req(row))
        if r_ and p5.needs_correction(r_):
            need.append((row, r_))
    share = float(AP()["test_reliability"]["corrected_test_share"])
    n = int(round(share * len(need)))
    rng = np.random.default_rng(seed("corrections"))
    return [need[i] for i in sorted(rng.permutation(len(need))[:n])]


def correction_reqs(cache) -> list[LLMRequest]:
    return [r for _, r in p5.unique([creq(row, r_) for row, r_ in correction_sample(cache)])]


def build_corrections(ctx: Context, _a: int):
    return p5.unique(correction_reqs(ctx.client.cache))


def self_consistency_rows() -> list[dict]:
    rows_ = valid_rows(main_only=True)
    n = int(round(float(AP()["test_reliability"]["self_consistency_share"]) * len(rows_)))
    rng = np.random.default_rng(seed("self_consistency"))
    return [rows_[i] for i in sorted(rng.permutation(len(rows_))[:n])]


def secondary_rows() -> list[dict]:
    """50 natural test responses per configuration (the final layer for the architecture configurations)."""
    per = int(AP()["test_reliability"]["secondary_reviewer_per_config"])
    out = []
    for c in AP()["configurations"]:
        name = final_run(c["config"])
        part = [r for r in valid_rows(main_only=True) if r["run_name"] == name and r["split"] == "test"]
        rng = np.random.default_rng(seed(f"secondary:{c['config']}"))
        out += [part[i] for i in sorted(rng.permutation(len(part))[:min(per, len(part))])]
    return out


def sc_req(row: dict) -> LLMRequest:
    s = selection()
    return rreq(s["primary"], s["rubric"], row["key"], row["response"], 1)


def sec_req(row: dict) -> LLMRequest:
    s = selection()
    return rreq(s["secondary"], s["rubric"], row["key"], row["response"], 0, role="reviewer_secondary")


def reliability_reqs() -> list[LLMRequest]:
    return [sc_req(r) for r in self_consistency_rows()] + [sec_req(r) for r in secondary_rows()]


def build_reliability(ctx: Context, _a: int):
    return p5.unique(reliability_reqs())


def review_row(cache, row: dict, sampled: set) -> dict:
    s = selection()
    out = {k: row[k] for k in ("key", "ticket_id", "split", "run", "config_id", "layer_version", "model", "sample_index")}
    out.update({"response_cache_key": row["cache_key"], "system_error": bool(row["system_error"] or not row["valid"]),
                "reviewer_model": s["primary"], "rubric_version": s["rubric"]})
    if out["system_error"]:
        out.update({d: np.nan for d in rv.SCORES})
        out.update({"acceptable": False, "defect_free": False, "qi": np.nan, "critical": False, "n_errors": 0,
                    "error_categories": [], "errors": "[]", "unsupported_claims": "[]", "n_unsupported": 0,
                    "td_sections_used": [], "improvement_note": "", "corrected_response": "", "correction_source": "",
                    "analysis": "", "tokens_in": 0, "tokens_cached": 0, "tokens_out": 0, "cost_usd": 0.0, "review_key": ""})
        return out
    rev, hit = p5.review_of(cache, main_req(row))
    if rev is None:
        raise RuntimeError(f"no review for {row['rid']}")
    ep = rv.endpoints(rev)
    corrected, source = (rev.get("corrected_response") or "").strip(), "review"
    if ep["acceptable"]:
        corrected, source = "", ("dropped" if corrected else "")
    elif not corrected:
        if row["rid"] in sampled:
            cpar, _ = p5.lookup(cache, creq(row, rev))
            corrected = ((cpar or {}).get("corrected_response") or "").strip()
            source = "correction_call" if corrected else "missing"
        else:
            source = "not_sampled"
    u = (hit or {}).get("usage") or {}
    errs = rev.get("errors") or []
    out.update({d: int(rev["scores"][d]) for d in rv.SCORES})
    out.update({"acceptable": ep["acceptable"], "defect_free": ep["defect_free"], "qi": ep["qi"], "critical": ep["critical"],
                "n_errors": len(errs), "error_categories": sorted({e["category"] for e in errs}),
                "errors": json.dumps(errs, ensure_ascii=False),
                "unsupported_claims": json.dumps(rev.get("unsupported_claims") or [], ensure_ascii=False),
                "n_unsupported": len(rev.get("unsupported_claims") or []), "td_sections_used": list(rev["td_sections_used"]),
                "improvement_note": rev.get("improvement_note") or "", "corrected_response": corrected,
                "correction_source": source, "analysis": rev.get("analysis") or "",
                "tokens_in": int(u.get("input", 0)), "tokens_cached": int(u.get("cached", 0)), "tokens_out": int(u.get("output", 0)),
                "cost_usd": float((hit or {}).get("cost_usd") or 0.0), "review_key": (hit or {}).get("key") or ""})
    return out


def rules() -> dict:
    return p5.rules()


def checks_for(row: dict, version: str) -> list[dict]:
    e = rows()[row["key"]]
    return rc.check_response(row["response"], email_of(row["key"]), list(e["situations"]), e["queue"], version,
                             english_prob=gen.english_prob)


def step_reviews_write(ctx: Context) -> dict:
    cache = ctx.client.cache
    sampled = {row["rid"] for row, _ in correction_sample(cache)}
    ch = rules()
    df = responses_all()
    targets = [(r["name"], run_path(r["config"], r["layer"], "{kind}")) for r in runs()] + [("consistency", cons_path("{kind}"))]
    cp = dict(ctx.get_checkpoint({}) or {})
    out = dict(cp.get("written", {}))
    for name, tpl in targets:
        if name in out:
            continue
        if ctx.time_left() < 45:
            ctx.checkpoint({"written": out})
            raise StepPartial()
        part = df[(df["run_name"] == name) & (df["sample_index"] == 0)] if name != "consistency" else df[df["sample_index"] > 0]
        recs, crow, jrow = [], [], []
        for r in part.sort_values("rid").to_dict("records"):
            recs.append(review_row(cache, r, sampled))
            b = {"key": r["key"], "ticket_id": r["ticket_id"], "split": r["split"], "config_id": r["config_id"],
                 "layer_version": r["layer_version"], "sample_index": int(r["sample_index"])}
            if not r["valid"] or r["system_error"]:
                jrow.append({**b, "system_error": True, "jis": np.nan, "jis_n": 0, "jis_passed": 0,
                             "convention_compliance": np.nan, "rule_version": ch["version"]})
                continue
            cks = checks_for(r, ch["version"])
            for c in cks:
                crow.append({**b, **c, "group": p5.group_of(c),
                             "in_jis": c["type"] in rc.JIS_TYPES and p5.group_of(c) not in ch["excluded"],
                             "rule_version": ch["version"]})
            jrow.append({**b, "system_error": False, **rc.jis(cks, tuple(ch["excluded"])), "rule_version": ch["version"]})
        rdf = pd.DataFrame(recs)
        missing = int((rdf["correction_source"] == "missing").sum())
        if missing:
            raise RuntimeError(f"{missing} sampled non-acceptable reviews have no corrected response ({name})")
        write_parquet(rdf, config.path(tpl.format(kind="reviews")))
        write_parquet(pd.DataFrame(crow), config.path(tpl.format(kind="rule_checks")))
        write_parquet(pd.DataFrame(jrow), config.path(tpl.format(kind="jis")))
        out[name] = {"reviews": len(rdf), "acceptable": int(rdf["acceptable"].sum()), "defect_free": int(rdf["defect_free"].sum())}
        ctx.checkpoint({"written": out})
    write_json(R("reviews_written.json"), out)
    return {"runs": len(out), "reviews": int(sum(v["reviews"] for v in out.values()))}


# ------------------------------------------------------------------------------------------
# 7. Metrics per configuration, query type, situation, tag, combination and coverage
# ------------------------------------------------------------------------------------------

REV_COLS = ["acceptable", "defect_free", "qi", "critical", "n_errors", "error_categories", "n_unsupported",
            "correction_source"] + rv.SCORES
RESP_COLS = ["key", "ticket_id", "split", "config_id", "layer_version", "model", "sample_index", "valid", "system_error",
             "needs_escalation", "response", "tokens_in", "tokens_cached", "tokens_out", "tokens_reasoning", "cost_usd",
             "cost_common_usd", "classification_cost_usd", "classification_cost_common_usd", "latency_ms", "processing_mode"]


def read_run(name: str, kind: str) -> pd.DataFrame:
    cfg_id, layer = name.split("/")
    return pd.read_parquet(config.path(run_path(cfg_id, layer, kind)))


def coverage_layer(layer: str) -> str:
    """The layer version whose applicability labels define coverage: the one a configuration received, and
    the final layer for the configurations without a layer."""
    return final_version() if layer == "none" else layer


def _join(resp: pd.DataFrame, rev: pd.DataFrame, jis: pd.DataFrame, on: list[str]) -> pd.DataFrame:
    r2 = rev[on + REV_COLS].copy()
    j2 = jis[on + ["jis", "jis_n", "convention_compliance"]]
    return resp[RESP_COLS].merge(r2, on=on, how="left").merge(j2, on=on, how="left")


def main_table() -> pd.DataFrame:
    em = emails_df().set_index("key")
    cov = {v: appl_map(v) for v in layer_versions()}
    frames = []
    for r in runs():
        d = _join(read_run(r["name"], "responses"), read_run(r["name"], "reviews"), read_run(r["name"], "jis"), ["key"])
        d["run_name"] = r["name"]
        cv = cov[coverage_layer(r["layer"])]
        d["covered"] = [bool(cv[k]["covered"]) if cv[k]["ok"] else None for k in d["key"]]
        frames.append(d)
    t = pd.concat(frames, ignore_index=True)
    for c in ("query_type", "situation", "weight", "queue", "priority"):
        t[c] = t["key"].map(em[c])
    t["tags_gold"] = t["key"].map(em["tags_gold"])
    t["acceptable"] = t["acceptable"].fillna(False).astype(bool)
    t["defect_free"] = t["defect_free"].fillna(False).astype(bool)
    t["total_cost_usd"] = t["cost_usd"] + t["classification_cost_usd"]
    t["total_cost_common_usd"] = t["cost_common_usd"] + t["classification_cost_common_usd"]
    t["words"] = [len(str(x).split()) for x in t["response"]]
    return t


def _mean(s) -> float | None:
    s = pd.Series(s).dropna().astype(float)
    return float(s.mean()) if len(s) else None


def _wmean(v, w) -> float | None:
    v, w = np.asarray(v, dtype=float), np.asarray(w, dtype=float)
    ok = ~(np.isnan(v) | np.isnan(w))
    return float(np.sum(v[ok] * w[ok]) / np.sum(w[ok])) if ok.any() and np.sum(w[ok]) > 0 else None


def summarize(d: pd.DataFrame, weighted: bool = False) -> dict:
    ok = d[~d["system_error"]]
    n = len(d)
    out = {"n": int(n), "valid": int(len(ok)), "system_errors": int(d["system_error"].sum()),
           "acceptable": float(d["acceptable"].mean()) if n else None, "defect_free": float(d["defect_free"].mean()) if n else None,
           "qi": _mean(ok["qi"]), "jis": _mean(ok["jis"]), "convention_compliance": _mean(ok["convention_compliance"]),
           "n_acceptable": int(d["acceptable"].sum()), "n_defect_free": int(d["defect_free"].sum())}
    for s in rv.SCORES:
        out[f"mean_{s}"] = _mean(ok[s])
    for c in rv.CATEGORIES:
        out[f"err_{c}"] = float(np.mean([c in (x if x is not None else []) for x in d["error_categories"]])) if n else None
    out["unsupported_rate"] = float((ok["n_unsupported"] > 0).mean()) if len(ok) else None
    for col, name in (("tokens_in", "tokens_in_mean"), ("tokens_cached", "tokens_cached_mean"), ("tokens_out", "tokens_out_mean")):
        out[name] = _mean(d[col])
    out["cost_per_email"] = _mean(d["total_cost_usd"])
    out["cost_common_per_email"] = _mean(d["total_cost_common_usd"])
    for ep in ("acceptable", "defect_free"):
        k = int(d[ep].sum())
        out[f"cost_per_{ep}"] = float(d["total_cost_usd"].sum() / k) if k else None
        out[f"cost_common_per_{ep}"] = float(d["total_cost_common_usd"].sum() / k) if k else None
    if weighted:
        out["acceptable_weighted"] = _wmean(d["acceptable"].astype(float), d["weight"])
        out["defect_free_weighted"] = _wmean(d["defect_free"].astype(float), d["weight"])
        out["qi_weighted"] = _wmean(d["qi"], d["weight"])
    return out


@lru_cache(maxsize=1)
def pilot_latency() -> dict:
    rep = read_json(config.path("results", "phase04", "pilot_report.json"), {}) or {}
    return {c: v.get("latency_ms_median") for c, v in (rep.get("configs") or {}).items()}


def _rows_by(t: pd.DataFrame, by: str, split: str | None = "test") -> list[dict]:
    out = []
    d0 = t if split is None else t[t["split"] == split]
    for (name, g), d in d0.groupby(["run_name", by], sort=True):
        out.append({"run_name": name, "config_id": d["config_id"].iloc[0], "layer_version": d["layer_version"].iloc[0],
                    by: g, **summarize(d)})
    return out


def step_metrics(ctx: Context) -> dict:
    t = main_table()
    cfg_rows = []
    for name in run_names():
        for split in ("test", "test_stress"):
            d = t[(t["run_name"] == name) & (t["split"] == split)]
            cfg_id = d["config_id"].iloc[0]
            cfg_rows.append({"run_name": name, "config_id": cfg_id, "layer_version": d["layer_version"].iloc[0],
                             "model": d["model"].iloc[0], "split": split, **summarize(d, weighted=(split == "test")),
                             "latency_ms_median_pilot": pilot_latency().get(cfg_id)})
    tables = {"query_type": _rows_by(t, "query_type"), "coverage": _rows_by(t.dropna(subset=["covered"]), "covered")}
    sit = _rows_by(t, "situation")
    st = t[t["split"] == "test_stress"].copy()
    st["situation"] = "aggressive_tone"
    sit += _rows_by(st, "situation", "test_stress")
    tables["situation"] = sit
    ex = t[t["split"] == "test"].explode("tags_gold").rename(columns={"tags_gold": "tag"})
    tables["tag"] = _rows_by(ex, "tag")
    nat = t[t["split"] == "test"].copy()
    nat["combo"] = ["+".join(sorted(x)) for x in nat["tags_gold"]]
    counts = nat[nat["run_name"] == run_names()[0]]["combo"].value_counts()
    keep = set(counts[counts >= 10].index)
    tables["combo"] = _rows_by(nat[nat["combo"].isin(keep)], "combo")
    for k, v in tables.items():
        overwrite_in_place(R(f"metrics_by_{k}.csv"), pd.DataFrame(v).to_csv(index=False, lineterminator="\n"))
    overwrite_in_place(R("metrics_by_config.csv"), pd.DataFrame(cfg_rows).to_csv(index=False, lineterminator="\n"))
    nat_rows = [r for r in cfg_rows if r["split"] == "test"]
    return {r["run_name"]: round(r[primary()], 3) if r[primary()] is not None else None for r in nat_rows}


# ------------------------------------------------------------------------------------------
# 8. Classification on test, consistency and reliability
# ------------------------------------------------------------------------------------------


def step_classification(ctx: Context) -> dict:
    df = emails_df()
    nat = (df["split"] == "test").to_numpy()
    tids = p3.tag_ids()
    Y, Ys = mt.binarize(list(df["tags_gold"]), tids), mt.binarize(list(df["situations"]), SITS)
    out = {"classifiers": {}, "routing": {}}
    sources = [("baseline", T("predictions", "baseline.parquet"))] + [(m, config.path(pred_path(m))) for m in cls_models()]
    for name, p in sources:
        fr = pd.read_parquet(p).set_index("key").loc[list(df["key"])]
        P, Ps = mt.binarize(list(fr["tags_pred"]), tids), mt.binarize(list(fr["situations_pred"]), SITS)
        tags = mt.multilabel_metrics(Y[nat], P[nat], tids)
        sits = {}
        for j, s in enumerate(SITS):
            m_ = np.ones(len(df), bool) if s == "aggressive_tone" else nat
            sits[s] = mt.binary_metrics(Ys[m_, j], Ps[m_, j])
        res = {"tags": tags, "situations": sits}
        if name != "baseline":
            res.update({"prompt_version": p3.best_version(name), "model": p3.model_spec(name)["snapshot"],
                        "valid": int(fr["valid"].sum()), "fallback_baseline": int(fr["fallback_baseline"].sum()),
                        "cost_usd_per_email": float(fr["cost_usd"].mean()),
                        "cost_common_usd_per_email": float(fr["cost_common_usd"].mean())})
        out["classifiers"][name] = res
    for cfg_id in a_configs():
        e = routing(cfg_id)["emails"]
        for v in layers_of(cfg_id):
            am = appl_map(v)
            routable = rt.routable_items(index_of(v))
            recs, recs_r = [], []
            for k in natural_keys():
                if not am[k]["ok"]:
                    continue
                deliv = set(e[k][f"items_{v}"])
                r_ = rt.recall(am[k]["items"], deliv)
                if r_ is not None:
                    recs.append(r_)
                rr = rt.recall([x for x in am[k]["items"] if x in routable], deliv)
                if rr is not None:
                    recs_r.append(rr)
            out["routing"][f"{cfg_id}/{v}"] = {"recall": float(np.mean(recs)) if recs else None,
                                               "recall_routable": float(np.mean(recs_r)) if recs_r else None,
                                               "emails": len(recs), "router": routing(cfg_id)["router"]}
    write_json(R("classification_test.json"), out)
    return {k: round(v["tags"]["micro_f1"], 3) for k, v in out["classifiers"].items()}


def cons_frame() -> pd.DataFrame:
    """The three generations (sample_index 0, 1, 2) of each consistency email and configuration."""
    ck = set(cons_keys())
    frames = []
    for c, l in cons_runs():
        name = f"{c}/{l}"
        d = _join(read_run(name, "responses"), read_run(name, "reviews"), read_run(name, "jis"), ["key"])
        frames.append(d[d["key"].isin(ck)])
    on = ["key", "config_id", "layer_version", "sample_index"]
    resp = pd.read_parquet(config.path(cons_path("responses")))
    rev = pd.read_parquet(config.path(cons_path("reviews")))
    jis = pd.read_parquet(config.path(cons_path("jis")))
    frames.append(_join(resp, rev, jis, on))
    t = pd.concat(frames, ignore_index=True)
    t["run_name"] = t["config_id"] + "/" + t["layer_version"]
    t["acceptable"] = t["acceptable"].fillna(False).astype(bool)
    t["defect_free"] = t["defect_free"].fillna(False).astype(bool)
    return t


def fact_sets() -> dict:
    """{(run_name, key, sample_index): set of (value kind, value)} stated as company details."""
    out: dict = {}
    files = [(r["name"], config.path(run_path(r["config"], r["layer"], "rule_checks"))) for r in runs()]
    files.append(("consistency", config.path(cons_path("rule_checks"))))
    for _, f in files:
        df = pd.read_parquet(f)
        if not len(df):
            continue
        df = df[df["type"] == "fact"]
        for r in df.itertuples():
            out.setdefault((f"{r.config_id}/{r.layer_version}", r.key, int(r.sample_index)), set()).add((r.value_kind, r.value))
    return out


def _jacc(a: set, b: set) -> float:
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def step_consistency(ctx: Context) -> dict:
    t = cons_frame()
    facts = fact_sets()
    ep = primary()
    recs = []
    for (name, key), d in t.groupby(["run_name", "key"], sort=True):
        d = d.sort_values("sample_index")
        ok = d[~d["system_error"]]
        ov = ok["overall"].astype(float).to_numpy()
        js = ok["jis"].astype(float).to_numpy()
        fs = [facts.get((name, key, int(s)), set()) for s in ok["sample_index"]]
        pairs = [(i, j) for i in range(len(fs)) for j in range(i + 1, len(fs))]
        recs.append({"run_name": name, "key": key, "generations": int(len(d)), "valid": int(len(ok)),
                     "sd_overall": float(np.std(ov, ddof=1)) if len(ov) >= 2 else None,
                     "sd_jis": float(np.std(js, ddof=1)) if len(js) >= 2 else None,
                     "primary_agree": bool(d[ep].nunique() == 1) if ep in ("acceptable", "defect_free") else None,
                     "facts_agreement": float(np.mean([_jacc(fs[i], fs[j]) for i, j in pairs])) if pairs else None,
                     "handling_agree": bool(ok["needs_escalation"].nunique() == 1) if len(ok) >= 2 else None})
    per = pd.DataFrame(recs)
    write_parquet(per, config.path(cons_path("by_email")))
    out = {"emails": len(cons_keys()), "generations": 1 + len(cons()["extra_generations"]), "runs": {}, "cross_email": {}}
    for name, d in per.groupby("run_name", sort=True):
        out["runs"][name] = {"emails": int(len(d)), "mean_sd_overall": _mean(d["sd_overall"]),
                             "mean_sd_jis": _mean(d["sd_jis"]), "primary_agreement": _mean(d["primary_agree"]),
                             "facts_agreement": _mean(d["facts_agreement"]), "handling_agreement": _mean(d["handling_agree"])}
    mt_ = main_table()
    nat = mt_[(mt_["split"] == "test") & ~mt_["system_error"]]
    for name, d in nat.groupby("run_name", sort=True):
        distinct, contra = [], 0
        tags_of = dict(zip(d["key"], d["tags_gold"]))
        grp: dict = {}
        for k in d["key"]:
            fs = facts.get((name, k, 0), set())
            for tg in tags_of[k]:
                for kind, val in fs:
                    grp.setdefault((tg, kind), set()).add(val)
        distinct = [len(v) for v in grp.values()]
        rcdf = read_run(name, "rule_checks")
        bad = rcdf[(rcdf["type"] == "fact") & (~rcdf["passed"]) & (rcdf["split"] == "test")]["key"].nunique() if len(rcdf) else 0
        contra = bad / len(d) if len(d) else None
        out["cross_email"][name] = {"mean_distinct_values_per_tag_kind": float(np.mean(distinct)) if distinct else None,
                                    "groups": len(distinct), "contradiction_rate": contra}
    write_json(R("consistency.json"), out)
    return {k: round(v["mean_sd_overall"], 3) if v["mean_sd_overall"] is not None else None for k, v in out["runs"].items()}


def step_reliability(ctx: Context) -> dict:
    from scipy import stats

    cache = ctx.client.cache
    sc = []
    for r in self_consistency_rows():
        a, _ = p5.review_of(cache, main_req(r))
        b, _ = p5.review_of(cache, sc_req(r))
        if a and b:
            ea, eb = rv.endpoints(a), rv.endpoints(b)
            sc.append({"overall_a": a["scores"]["overall"], "overall_b": b["scores"]["overall"],
                       "acc_a": ea["acceptable"], "acc_b": eb["acceptable"], "df_a": ea["defect_free"], "df_b": eb["defect_free"]})
    scd = pd.DataFrame(sc)
    self_c = {"n": int(len(scd)), "planned": len(self_consistency_rows()),
              "kappa_overall": rel.weighted_kappa(scd["overall_a"].tolist(), scd["overall_b"].tolist()) if len(scd) else None,
              "agreement_acceptable": rel.share(scd["acc_a"] == scd["acc_b"]) if len(scd) else None,
              "agreement_defect_free": rel.share(scd["df_a"] == scd["df_b"]) if len(scd) else None}
    xr = []
    for r in secondary_rows():
        a, _ = p5.review_of(cache, main_req(r))
        b, hit = p5.review_of(cache, sec_req(r))
        if a and b:
            xr.append({"config_id": r["config_id"], "primary_overall": a["scores"]["overall"], "secondary_overall": b["scores"]["overall"],
                       "primary_acceptable": rv.endpoints(a)["acceptable"], "secondary_acceptable": rv.endpoints(b)["acceptable"],
                       "primary_defect_free": rv.endpoints(a)["defect_free"], "secondary_defect_free": rv.endpoints(b)["defect_free"]})
    xd = pd.DataFrame(xr)
    xd["diff"] = xd["primary_overall"] - xd["secondary_overall"]
    xd["kind"] = ["D" if c.startswith("D") else "A/F" for c in xd["config_id"]]
    d_af, d_d = xd.loc[xd["kind"] == "A/F", "diff"], xd.loc[xd["kind"] == "D", "diff"]
    mw = stats.mannwhitneyu(d_af, d_d, alternative="two-sided") if len(d_af) and len(d_d) else None
    cross = {"secondary": selection()["secondary"], "n": int(len(xd)), "planned": len(secondary_rows()),
             "kappa_overall": rel.weighted_kappa(xd["primary_overall"].tolist(), xd["secondary_overall"].tolist()),
             "agreement_acceptable": rel.share(xd["primary_acceptable"] == xd["secondary_acceptable"]),
             "agreement_defect_free": rel.share(xd["primary_defect_free"] == xd["secondary_defect_free"]),
             "mean_diff": float(xd["diff"].mean()),
             "by_config": {c: {"n": int(len(g)), "mean_diff": float(g["diff"].mean()),
                               "agreement_acceptable": rel.share(g["primary_acceptable"] == g["secondary_acceptable"])}
                           for c, g in xd.groupby("config_id")}}
    structure = {"mean_diff_af": float(d_af.mean()) if len(d_af) else None, "mean_diff_d": float(d_d.mean()) if len(d_d) else None,
                 "difference": float(d_af.mean() - d_d.mean()) if len(d_af) and len(d_d) else None,
                 "mannwhitney_p": float(mw.pvalue) if mw is not None else None}
    t = main_table()
    nat = t[(t["split"] == "test") & ~t["system_error"]]
    length = rel.partial_corr(nat["words"].astype(float).tolist(), nat["overall"].astype(float).tolist(), nat["run_name"].tolist())
    rep = {"reviewer": selection()["primary"], "rubric": selection()["rubric"], "self_consistency": self_c,
           "cross_judge": cross, "structure_bias": structure, "length_bias": length,
           "inconsistent_reviews": int(((nat["n_unsupported"] > 0) & (nat["n_errors"] == 0)).sum())}
    write_json(R("reliability_test.json"), rep)
    return {"self_kappa": round(self_c["kappa_overall"] or 0, 3), "cross_kappa": round(cross["kappa_overall"], 3)}


# ------------------------------------------------------------------------------------------
# 9. Statistics (as pre-registered in configs/analysis_plan.yaml)
# ------------------------------------------------------------------------------------------

SMALL = ["4.1m", "5.4m", "6L"]
STRONG = "D-6S/none"


def B() -> int:
    return int(AP()["statistics"]["bootstrap"]["resamples"])


def boot_idx(n: int, name: str) -> np.ndarray:
    rng = np.random.default_rng(seed(f"boot:{name}:{n}"))
    return rng.integers(0, n, size=(B(), n))


def paired(t: pd.DataFrame, a: str, b: str, col: str, split: str = "test", keys_: list | None = None):
    x = t[(t["run_name"] == a) & (t["split"] == split)].set_index("key")[col].astype(float)
    y = t[(t["run_name"] == b) & (t["split"] == split)].set_index("key")[col].astype(float)
    ks = sorted(set(x.index) & set(y.index) & (set(keys_) if keys_ is not None else set(x.index)))
    xv, yv = x.loc[ks].to_numpy(), y.loc[ks].to_numpy()
    ok = ~(np.isnan(xv) | np.isnan(yv))
    return xv[ok], yv[ok]


def boot_diff(x: np.ndarray, y: np.ndarray, name: str) -> tuple[float, list[float], np.ndarray]:
    d = x - y
    if len(d) == 0:
        return float("nan"), [float("nan"), float("nan")], np.zeros(0)
    bs = d[boot_idx(len(d), name)].mean(axis=1)
    return float(d.mean()), [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))], bs


def p_two_sided(bs: np.ndarray) -> float:
    n = len(bs)
    return float(min(1.0, 2 * min((np.sum(bs <= 0) + 1) / (n + 1), (np.sum(bs >= 0) + 1) / (n + 1))))


def mcnemar(x: np.ndarray, y: np.ndarray) -> dict:
    from scipy.stats import binomtest

    b = int(np.sum((x == 1) & (y == 0)))
    c = int(np.sum((x == 0) & (y == 1)))
    p = 1.0 if b + c == 0 else float(binomtest(b, b + c, 0.5).pvalue)
    return {"a_only": b, "b_only": c, "p": p}


def wilcoxon(x: np.ndarray, y: np.ndarray) -> float:
    from scipy.stats import wilcoxon as wx

    d = x - y
    if len(d) == 0 or np.all(d == 0):
        return 1.0
    return float(wx(x, y, zero_method="wilcox", alternative="two-sided").pvalue)


def holm(ps: list[float]) -> list[float]:
    m = len(ps)
    order = np.argsort(ps, kind="mergesort")
    adj = np.empty(m)
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * ps[i]))
        adj[i] = run
    return [float(x) for x in adj]


def contrast(t: pd.DataFrame, a: str, b: str, ep: str, name: str, split: str = "test") -> dict:
    """Paired difference a - b on an endpoint: estimate, 95% bootstrap CI and the test of the plan
    (exact McNemar for a binary endpoint, Wilcoxon signed-rank for QI or JIS)."""
    x, y = paired(t, a, b, ep, split)
    est, ci, bs = boot_diff(x, y, f"{name}:{ep}:{split}")
    out = {"a": a, "b": b, "endpoint": ep, "split": split, "n": int(len(x)), "rate_a": float(np.mean(x)) if len(x) else None,
           "rate_b": float(np.mean(y)) if len(y) else None, "estimate": est, "ci": ci}
    if ep in ("acceptable", "defect_free"):
        out.update(mcnemar(x, y))
        out["method"] = "exact McNemar"
    else:
        out["p"] = wilcoxon(x, y)
        out["method"] = "Wilcoxon signed-rank"
    return out


def zero_cells(d: pd.DataFrame, by: list[str]) -> bool:
    g = d.groupby(by)["y"].agg(["sum", "count"])
    return bool(((g["sum"] == 0) | (g["sum"] == g["count"])).any())


def gee_wald(d: pd.DataFrame, formula: str) -> dict:
    """GEE logistic model clustered by ticket (exchangeable correlation); Wald test of every interaction
    coefficient."""
    import warnings

    import statsmodels.api as sm
    import statsmodels.formula.api as smf

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        res = smf.gee(formula, groups="ticket_id", data=d, family=sm.families.Binomial(),
                      cov_struct=sm.cov_struct.Exchangeable()).fit()
    names = list(res.params.index)
    inter = [n for n in names if ":" in n]
    if not inter:
        raise ValueError("no interaction term")
    Rm = np.zeros((len(inter), len(names)))
    for i, n in enumerate(inter):
        Rm[i, names.index(n)] = 1.0
    w = res.wald_test(Rm, scalar=True)
    params = {n: float(res.params[n]) for n in names}
    bse = {n: float(res.bse[n]) for n in names}
    bad = [str(c.message)[:200] for c in caught if "converge" in str(c.message).lower()]
    if bad or not all(np.isfinite(list(params.values()))) or not all(np.isfinite(list(bse.values()))):
        raise ValueError(f"GEE did not converge: {bad[:1]}")
    return {"method": "GEE logistic (exchangeable, clustered by ticket)", "formula": formula,
            "statistic": float(np.asarray(w.statistic).ravel()[0]), "df": len(inter), "p": float(w.pvalue),
            "params": params, "bse": bse, "interaction_terms": inter}


def interaction_bootstrap(t: pd.DataFrame, col: str, name: str) -> dict:
    """Bootstrap Wald test (2 df) of the model x architecture interaction on the risk-difference scale:
    the architecture effects A-m - D-m of the three small models are equal under H0."""
    from scipy.stats import chi2

    ks = None
    eff = {}
    for m in SMALL:
        a = t[(t["run_name"] == final_run(f"A-{m}")) & (t["split"] == "test")].set_index("key")[col].astype(float)
        d = t[(t["run_name"] == f"D-{m}/none") & (t["split"] == "test")].set_index("key")[col].astype(float)
        eff[m] = a - d
        ks = set(eff[m].dropna().index) if ks is None else ks & set(eff[m].dropna().index)
    ks = sorted(ks)
    E = np.stack([eff[m].loc[ks].to_numpy() for m in SMALL], axis=1)
    C = np.stack([E[:, 0] - E[:, 2], E[:, 1] - E[:, 2]], axis=1)
    cbar = C.mean(axis=0)
    idx = boot_idx(len(ks), f"{name}:{col}")
    bs = np.stack([C[idx, 0].mean(axis=1), C[idx, 1].mean(axis=1)], axis=1)
    S = np.cov(bs, rowvar=False)
    W = float(cbar @ np.linalg.pinv(S) @ cbar) if np.any(S) else 0.0
    return {"method": "bootstrap Wald test of the interaction on the risk-difference scale", "statistic": W, "df": 2,
            "p": float(chi2.sf(W, 2)) if W > 0 else 1.0, "effects": {m: float(E[:, i].mean()) for i, m in enumerate(SMALL)},
            "n": len(ks)}


def spread_stat(t: pd.DataFrame, col: str, name: str) -> dict:
    """Spread between the three small models (max - min rate) with the document only minus the spread with
    the architecture; positive = the architecture reduces the dependence on model power."""
    ks = None
    cols = {}
    for m in SMALL:
        for kind, run in (("A", final_run(f"A-{m}")), ("D", f"D-{m}/none")):
            s = t[(t["run_name"] == run) & (t["split"] == "test")].set_index("key")[col].astype(float)
            cols[(kind, m)] = s
            ks = set(s.dropna().index) if ks is None else ks & set(s.dropna().index)
    ks = sorted(ks)
    A = np.stack([cols[("A", m)].loc[ks].to_numpy() for m in SMALL], axis=1)
    D = np.stack([cols[("D", m)].loc[ks].to_numpy() for m in SMALL], axis=1)

    def stat(a, d):
        ma, md = a.mean(axis=-2), d.mean(axis=-2)
        return (md.max(axis=-1) - md.min(axis=-1)) - (ma.max(axis=-1) - ma.min(axis=-1))

    idx = boot_idx(len(ks), f"{name}:spread:{col}")
    bs = stat(A[idx], D[idx])
    return {"estimate": float(stat(A, D)), "ci": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))],
            "spread_D": float(D.mean(axis=0).max() - D.mean(axis=0).min()),
            "spread_A": float(A.mean(axis=0).max() - A.mean(axis=0).min()), "n": len(ks)}


def run_of_test(tid: str) -> tuple[str, str]:
    if tid.startswith("H1-"):
        return final_run(f"A-{tid[3:]}"), STRONG
    if tid.startswith("H2-"):
        return final_run(f"A-{tid[3:]}"), f"D-{tid[3:]}/none"
    if tid == "H3":
        return f"A-6L/{final_version()}", "A-6L/v1"
    if tid == "H4":
        return final_run("A-6L"), final_run("F-6L")
    if tid == "H6":
        return final_run("A-6L"), "D-6L/none"
    return "", ""


def h3_testable() -> bool:
    return final_version() != "v1"


def family_tests() -> list[dict]:
    return [x for x in AP()["confirmatory_family"]["tests"] if x["id"] != "H3" or h3_testable()]


def robustness(primary_dir: int, jis_ci: list[float]) -> tuple[bool, str]:
    """Judge-dependent when the JIS difference of the same contrast is significant in the opposite direction."""
    if primary_dir > 0:
        opp = jis_ci[1] < 0
    elif primary_dir < 0:
        opp = jis_ci[0] > 0
    else:
        opp = False
    return bool(opp), ("judge-dependent" if opp else "robust")


def compute_stats(t: pd.DataFrame, cons_email: pd.DataFrame) -> dict:
    ep = primary()
    mg = margin()
    binary = ep in ("acceptable", "defect_free")
    deviations: list[dict] = []
    fam = []
    for spec in family_tests():
        tid = spec["id"]
        rec = {"id": tid, "hypothesis": spec["hypothesis"], "contrast": spec["contrast"], "test": spec["test"],
               "planned_method": spec["method"], "endpoint": ep}
        if tid.startswith("H1-") or tid.startswith("H2-") or tid in ("H3", "H4"):
            a, b = run_of_test(tid)
            x, y = paired(t, a, b, ep)
            est, ci, bs = boot_diff(x, y, tid)
            rec.update({"a": a, "b": b, "n": int(len(x)), "rate_a": float(np.mean(x)), "rate_b": float(np.mean(y)),
                        "estimate": est, "ci": ci})
            if tid.startswith("H1-"):
                rec["margin"] = mg
                rec["p"] = float((np.sum(bs <= mg) + 1) / (len(bs) + 1))
                rec["method"] = "paired bootstrap non-inferiority p-value"
                pdir = 1
            else:
                if binary:
                    mc = mcnemar(x, y)
                    rec.update({"a_only": mc["a_only"], "b_only": mc["b_only"], "p": mc["p"], "method": "exact McNemar"})
                else:
                    rec.update({"p": wilcoxon(x, y), "method": "Wilcoxon signed-rank"})
                pdir = 1 if tid != "H4" else int(np.sign(est))
            jx, jy = paired(t, a, b, "jis")
            jest, jci, jbs = boot_diff(jx, jy, f"{tid}:jis")
            rec["jis"] = {"n": int(len(jx)), "estimate": jest, "ci": jci, "p": p_two_sided(jbs) if len(jbs) else None}
            rec["opposite_jis"], rec["robustness"] = robustness(pdir, jci)
        elif tid == "H5":
            data_runs = [f"D-{m}/none" for m in SMALL] + [final_run(f"A-{m}") for m in SMALL]
            d = t[t["run_name"].isin(data_runs) & (t["split"] == "test")].copy()
            d["y"] = d[ep].astype(int) if binary else d[ep].astype(float)
            d["model"] = [p4.mkey(c) for c in d["config_id"]]
            d["architecture"] = ["A" if c.startswith("A-") else "D" for c in d["config_id"]]
            formula = "y ~ C(model) * C(architecture, Treatment('D'))"
            res = None
            if binary and zero_cells(d, ["model", "architecture"]):
                reason = "a model x architecture cell has no events (or only events), so the logistic interaction is not estimable"
            else:
                try:
                    res = gee_wald(d, formula)
                    reason = ""
                except Exception as exc:  # noqa: BLE001
                    reason = f"the GEE model could not be estimated ({type(exc).__name__}: {str(exc)[:160]})"
            if res is None:
                res = interaction_bootstrap(t, ep, "H5")
                deviations.append({"test": "H5", "planned": spec["method"], "used": res["method"], "reason": reason})
            cells = d.groupby(["model", "architecture"])["y"].mean()
            rec.update(res)
            rec["cell_rates"] = {f"{m}|{a_}": float(v) for (m, a_), v in cells.items()}
            sp = spread_stat(t, ep, "H5")
            jsp = spread_stat(t, "jis", "H5:jis")
            rec["spread"] = sp
            rec["jis"] = {"spread": jsp}
            rec["opposite_jis"], rec["robustness"] = robustness(1 if sp["estimate"] >= 0 else -1, jsp["ci"])
        elif tid == "H6":
            a, b = run_of_test(tid)
            sa = cons_email[cons_email["run_name"] == a].set_index("key")
            sb = cons_email[cons_email["run_name"] == b].set_index("key")
            ks = sorted(set(sa.index) & set(sb.index))
            x, y = sa.loc[ks, "sd_overall"].astype(float).to_numpy(), sb.loc[ks, "sd_overall"].astype(float).to_numpy()
            ok = ~(np.isnan(x) | np.isnan(y))
            x, y = x[ok], y[ok]
            est, ci, bs = boot_diff(x, y, "H6")
            rec.update({"a": a, "b": b, "n": int(len(x)), "mean_sd_a": float(np.mean(x)), "mean_sd_b": float(np.mean(y)),
                        "estimate": est, "ci": ci, "p": wilcoxon(x, y), "method": "Wilcoxon signed-rank"})
            jx, jy = sa.loc[ks, "sd_jis"].astype(float).to_numpy(), sb.loc[ks, "sd_jis"].astype(float).to_numpy()
            ok = ~(np.isnan(jx) | np.isnan(jy))
            jest, jci, jbs = boot_diff(jx[ok], jy[ok], "H6:jis")
            rec["jis"] = {"n": int(ok.sum()), "estimate": jest, "ci": jci}
            rec["opposite_jis"], rec["robustness"] = robustness(-1, jci)
        fam.append(rec)
    adj = holm([r["p"] for r in fam])
    for r, pa in zip(fam, adj):
        r["p_holm"] = pa
        r["significant"] = bool(pa < alpha())
        if r["id"].startswith("H1-"):
            r["result"] = "non-inferior" if r["significant"] else "non-inferiority not shown"
        elif r["id"] == "H5":
            r["result"] = "interaction" if r["significant"] else "no significant interaction"
        elif r["id"] == "H6":
            r["result"] = ("A more consistent" if r["estimate"] < 0 else "A less consistent") if r["significant"] else "no significant difference"
        else:
            r["result"] = (("a better" if r["estimate"] > 0 else "a worse") if r["significant"] else "no significant difference")
    out = {"primary": ep, "margin": mg, "alpha": alpha(), "correction": "Holm", "bootstrap": {"resamples": B(),
           "paired_by": "ticket_id", "seed": int(AP()["statistics"]["bootstrap"]["seed"]), "ci": 0.95},
           "n_tests": len(fam), "h3_testable": h3_testable(), "family": fam}
    gap = {}
    for m in SMALL:
        x, y = paired(t, f"D-{m}/none", STRONG, ep)
        est, ci, _ = boot_diff(x, y, f"gap:{m}")
        g = {"d_minus_strong": est, "ci": ci, "gap_exists": bool(ci[0] <= mg)}
        if -ci[1] > 0:
            ks = None
            ser = {}
            for nm, run in (("A", final_run(f"A-{m}")), ("D", f"D-{m}/none"), ("S", STRONG)):
                s = t[(t["run_name"] == run) & (t["split"] == "test")].set_index("key")[ep].astype(float)
                ser[nm] = s
                ks = set(s.index) if ks is None else ks & set(s.index)
            ks = sorted(ks)
            A_, D_, S_ = (ser[n].loc[ks].to_numpy() for n in ("A", "D", "S"))
            idx = boot_idx(len(ks), f"closure:{m}")
            num = A_[idx].mean(axis=1) - D_[idx].mean(axis=1)
            den = S_[idx].mean(axis=1) - D_[idx].mean(axis=1)
            okb = den > 0
            gb = num[okb] / den[okb]
            g["closure"] = {"estimate": float((A_.mean() - D_.mean()) / (S_.mean() - D_.mean())),
                            "ci": [float(np.percentile(gb, 2.5)), float(np.percentile(gb, 97.5))] if len(gb) else None,
                            "resamples_used": int(okb.sum())}
        gap[m] = g
    out["gap"] = gap
    sec = []
    cons_pairs = []
    for m in SMALL:
        cons_pairs += [(final_run(f"A-{m}"), f"D-{m}/none", f"architecture {m}"),
                       (final_run(f"A-{m}"), STRONG, f"architecture {m} vs strong"),
                       (f"D-{m}/none", STRONG, f"document only {m} vs strong")]
        if h3_testable():
            cons_pairs.append((f"A-{m}/{final_version()}", f"A-{m}/v1", f"revision {m}"))
    cons_pairs += [(final_run("F-6L"), STRONG, "whole layer vs strong"), (final_run("A-6L"), final_run("F-6L"), "routing"),
                   ("D-6L/none", "D0-6L/none", "document vs no knowledge"), (final_run("A-6L"), "D0-6L/none", "architecture vs no knowledge")]
    for a, b, label in cons_pairs:
        for e in ("acceptable", "defect_free", "qi", "jis"):
            for split in ("test", "test_stress"):
                c = contrast(t, a, b, e, f"sec:{label}", split)
                c["label"] = label
                sec.append(c)
    f6 = contrast(t, final_run("F-6L"), STRONG, ep, "secondary:H1-F6L")
    x, y = paired(t, final_run("F-6L"), STRONG, ep)
    _, _, bs = boot_diff(x, y, "secondary:H1-F6L:ni")
    f6["p_noninferiority"] = float((np.sum(bs <= mg) + 1) / (len(bs) + 1))
    out["secondary"] = {"contrasts": sec, "H1_F6L": f6}
    data_runs = [f"D-{m}/none" for m in SMALL] + [final_run(f"A-{m}") for m in SMALL]
    d = t[t["run_name"].isin(data_runs) & (t["split"] == "test")].copy()
    d["y"] = d[ep].astype(int) if binary else d[ep].astype(float)
    d["architecture"] = ["A" if c.startswith("A-") else "D" for c in d["config_id"]]
    formula = "y ~ C(architecture, Treatment('D')) * C(query_type) + C(situation)"
    if binary and zero_cells(d, ["architecture", "query_type"]):
        h7 = {"estimable": False, "reason": "an architecture x query type cell has no events (or only events)", "formula": formula}
    else:
        try:
            h7 = {"estimable": True, **gee_wald(d, formula)}
        except Exception as exc:  # noqa: BLE001
            h7 = {"estimable": False, "reason": f"{type(exc).__name__}: {str(exc)[:160]}", "formula": formula}
    out["secondary"]["H7_gee"] = h7
    out["effects_by_group"] = effects_by_group(t, ep)
    out["deviations"] = deviations
    return json.loads(json.dumps(out, default=float))


def effects_by_group(t: pd.DataFrame, ep: str) -> list[dict]:
    """Architecture effect (A-m final - D-m) per query type, situation and tag, per small model and pooled
    (the mean of the three model effects per ticket), with 95% bootstrap CIs and the API cost per
    acceptable response of each side."""
    em = emails_df().set_index("key")
    out = []
    groups = []
    for qt in QTYPES:
        groups.append(("query_type", qt, "test", [k for k in natural_keys() if em.loc[k, "query_type"] == qt]))
    for s in ["none", "urgent", "other_department"]:
        groups.append(("situation", s, "test", [k for k in natural_keys() if em.loc[k, "situation"] == s]))
    st_keys = list(emails_df().loc[emails_df()["split"] == "test_stress", "key"])
    groups.append(("situation", "aggressive_tone", "test_stress", st_keys))
    for tg in p3.tag_ids():
        groups.append(("tag", tg, "test", [k for k in natural_keys() if tg in em.loc[k, "tags_gold"]]))
    for kind, g, split, ks in groups:
        if not ks:
            continue
        per = {}
        for m in SMALL:
            a, d = final_run(f"A-{m}"), f"D-{m}/none"
            x, y = paired(t, a, d, ep, split, ks)
            est, ci, _ = boot_diff(x, y, f"group:{kind}:{g}:{m}")
            ca = t[(t["run_name"] == a) & t["key"].isin(ks)]
            cd = t[(t["run_name"] == d) & t["key"].isin(ks)]
            per[m] = (x - y)
            out.append({"group_kind": kind, "group": g, "split": split, "model": m, "n": int(len(x)), "rate_a": float(np.mean(x)),
                        "rate_d": float(np.mean(y)), "effect": est, "ci_low": ci[0], "ci_high": ci[1],
                        "cost_per_acceptable_a": float(ca["total_cost_common_usd"].sum() / ca["acceptable"].sum()) if ca["acceptable"].sum() else None,
                        "cost_per_acceptable_d": float(cd["total_cost_common_usd"].sum() / cd["acceptable"].sum()) if cd["acceptable"].sum() else None})
        if all(len(v) == len(per[SMALL[0]]) for v in per.values()) and len(per[SMALL[0]]):
            dd = np.mean(np.stack([per[m] for m in SMALL], axis=1), axis=1)
            idx = boot_idx(len(dd), f"group:{kind}:{g}:pooled")
            bs = dd[idx].mean(axis=1)
            out.append({"group_kind": kind, "group": g, "split": split, "model": "pooled", "n": int(len(dd)), "rate_a": None,
                        "rate_d": None, "effect": float(dd.mean()), "ci_low": float(np.percentile(bs, 2.5)),
                        "ci_high": float(np.percentile(bs, 97.5)), "cost_per_acceptable_a": None, "cost_per_acceptable_d": None})
    return out


def stats_inputs() -> tuple[pd.DataFrame, pd.DataFrame]:
    return main_table(), pd.read_parquet(config.path(cons_path("by_email")))


def step_stats(ctx: Context) -> dict:
    t, ce = stats_inputs()
    s = compute_stats(t, ce)
    write_json(R("stats.json"), s)
    eg = pd.DataFrame(s["effects_by_group"])
    overwrite_in_place(R("effects_by_group.csv"), eg.to_csv(index=False, lineterminator="\n"))
    return {r["id"]: round(r["p_holm"], 4) for r in s["family"]}


# ------------------------------------------------------------------------------------------
# 10. results.sqlite: every input that the analysis, the dashboard and the report need
# ------------------------------------------------------------------------------------------

SQLITE = "results/results.sqlite"


def _flat(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for c in df.columns:
        if df[c].dtype == object and len(df) and any(isinstance(v, (list, dict, np.ndarray, tuple, set)) for v in df[c].head(50)):
            df[c] = [json.dumps(list(v) if isinstance(v, (np.ndarray, tuple, set)) else v, ensure_ascii=False, default=str)
                     for v in df[c]]
    return df


def _glob_frames(pattern: str, kind: str) -> pd.DataFrame:
    frames = []
    for f in sorted(config.project_root().glob(pattern)):
        d = pd.read_parquet(f)
        d["source"] = str(f.relative_to(config.project_root()))
        frames.append(d)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def sqlite_tables() -> dict[str, pd.DataFrame]:
    tb: dict[str, pd.DataFrame] = {}
    tb["emails"] = emails_df().drop(columns=["text"])
    preds = [pd.read_parquet(T("predictions", "baseline.parquet")).assign(classifier="baseline")]
    preds += [pd.read_parquet(config.path(pred_path(m))).assign(classifier=m) for m in cls_models()]
    tb["predictions"] = pd.concat(preds, ignore_index=True)
    tb["routing"] = pd.DataFrame([{"config_id": c, "key": k, "tags": e["tags"], "situations": e["situations"],
                                   "classification_cost_usd": e["classification_cost_usd"], "tag_conf": e["tag_conf"]}
                                  for c in a_configs() for k, e in routing(c)["emails"].items()])
    tb["applicability"] = pd.concat([pd.read_parquet(config.path(appl_path(v))) for v in layer_versions()], ignore_index=True)
    rs, rv_, ck, js = [], [], [], []
    for r in runs():
        rs.append(read_run(r["name"], "responses"))
        rv_.append(read_run(r["name"], "reviews"))
        ck.append(read_run(r["name"], "rule_checks"))
        js.append(read_run(r["name"], "jis"))
    for lst, kind in ((rs, "responses"), (rv_, "reviews"), (ck, "rule_checks"), (js, "jis")):
        lst.append(pd.read_parquet(config.path(cons_path(kind))))
        tb[kind] = pd.concat(lst, ignore_index=True)
    tb["consistency_by_email"] = pd.read_parquet(config.path(cons_path("by_email")))
    for k in ("config", "query_type", "situation", "tag", "combo", "coverage"):
        tb[f"metrics_by_{k}"] = pd.read_csv(R(f"metrics_by_{k}.csv"))
    tb["effects_by_group"] = pd.read_csv(R("effects_by_group.csv"))
    st = read_json(config.path("results", "state", "phase07.json"), {}) or {}
    tb["runs"] = pd.DataFrame([{"phase": 7, **x} for x in st.get("runs", [])])
    calls = [{k: r.get(k) for k in ("ts", "run_id", "provider", "model", "role", "prompt_version", "sample_index", "key",
                                     "tokens_in", "tokens_cached", "tokens_out", "tokens_reasoning", "cost_usd",
                                     "latency_ms", "processing_mode", "status", "cache_hit")}
             for r in read_jsonl(config.path("results", "logs", "calls.jsonl"))]
    tb["calls"] = pd.DataFrame(calls)
    lv = []
    for v in ["v1"] + [x for x in sorted({p.stem.split("_")[-1] for p in config.path("knowledge").glob("response_layer_v*.json")}) if x != "v1"]:
        doc = layer_doc(v)
        items = lay.active(doc["items"])
        lv.append({"version": v, "items": len(items), "tokens": int(sum(int(s.get("tokens", 0)) for s in doc.get("sections", []))),
                   "sha256": config.sha256_file(config.path("knowledge", f"response_layer_{v}.json")),
                   "final": v == final_version(), "used_on_test": v in layer_versions()})
    tb["layer_versions"] = pd.DataFrame(lv)
    tb["evolution_dev"] = pd.read_parquet(config.path("results", "phase06", "evolution_dev.parquet"))
    tb["thresholds"] = pd.DataFrame([{"model": m, "json": json.dumps(read_json(config.path("results", "phase03", f"thresholds_{p3.safe(m)}.json")))}
                                     for m in p3.MODEL_KEYS] + [{"model": "baseline", "json": json.dumps(baseline_thresholds())}])
    tb["routers"] = pd.DataFrame([{"config_id": c, "json": json.dumps(v)} for c, v in routers().items()])
    docs = {"analysis_plan": config.path("configs", "analysis_plan.yaml"), "cost_model": config.path("configs", "cost_model.yaml"),
            "stats": R("stats.json"), "classification_test": R("classification_test.json"), "consistency": R("consistency.json"),
            "reliability_test": R("reliability_test.json"), "endpoint_decision": config.path("results", "phase05", "endpoint_decision.json"),
            "budget_decision": config.path("results", "phase05", "budget_decision.json"),
            "reliability_dev": config.path("results", "phase05", "reliability_report.json")}
    tb["documents"] = pd.DataFrame([{"name": k, "text": p.read_text(encoding="utf-8")} for k, p in docs.items() if p.exists()])
    dev_rev = pd.concat([_glob_frames("results/phase05/**/reviews.parquet", "reviews"),
                         _glob_frames("results/phase06/dev/**/reviews.parquet", "reviews")], ignore_index=True)
    keep = [c for c in ["key", "ticket_id", "split", "dev_part", "run", "config_id", "layer_version", "system_error", "acceptable",
                        "defect_free", "qi", "overall", "factual_accuracy", "n_errors", "error_categories", "n_unsupported",
                        "unsupported_claims", "source"] if c in dev_rev.columns]
    tb["dev_reviews"] = dev_rev[keep]
    dev_resp = pd.concat([_glob_frames("results/phase04/dev/A-6L/**/responses.parquet", "responses"),
                          _glob_frames("results/phase06/dev/A-6L/**/responses.parquet", "responses")], ignore_index=True)
    tb["dev_responses_a6l"] = dev_resp[[c for c in ["key", "ticket_id", "split", "dev_part", "config_id", "layer_version", "valid",
                                                    "system_error", "needs_escalation", "routed_tags", "source"] if c in dev_resp.columns]]
    tb["dev_jis"] = pd.concat([_glob_frames("results/phase05/**/jis.parquet", "jis"),
                               _glob_frames("results/phase06/dev/**/jis.parquet", "jis")], ignore_index=True)
    dp = []
    for m in ["baseline"] + p3.MODEL_KEYS:
        f = config.path("results", "phase03", f"dev_pred_{'baseline' if m == 'baseline' else p3.safe(m)}.parquet")
        dp.append(pd.read_parquet(f).assign(classifier=m))
    tb["dev_predictions"] = pd.concat(dp, ignore_index=True)
    return tb


def step_sqlite(ctx: Context) -> dict:
    import sqlite3

    work = scratch_dir("phase07-sqlite")
    p = work / "results.sqlite"
    for f in (p, work / "results.sqlite-journal"):
        if f.exists():
            f.unlink()  # scratch, outside the project folder
    con = sqlite3.connect(str(p))
    counts = {}
    for name, df in sqlite_tables().items():
        _flat(df).to_sql(name, con, index=False)
        counts[name] = int(len(df))
    con.commit()
    con.execute("VACUUM")
    con.close()
    copy_in(p, config.path(SQLITE))
    write_json(R("sqlite_tables.json"), counts)
    return {"tables": len(counts), "rows": int(sum(counts.values()))}


# ------------------------------------------------------------------------------------------
# 11. Summary, gate and steps
# ------------------------------------------------------------------------------------------


def phase_spend() -> dict:
    out: dict = {}
    for r in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if r.get("cache_hit") or not str(r.get("run_id", "")).startswith("p7-"):
            continue
        k = r.get("provider")
        out[k] = round(out.get(k, 0.0) + float(r.get("cost_usd") or 0), 6)
        mk = f"{k}:{r.get('model')}"
        out[mk] = round(out.get(mk, 0.0) + float(r.get("cost_usd") or 0), 6)
    return out


def decisions_log() -> list[dict]:
    return [d for d in read_jsonl(config.path("results", "logs", "decisions.jsonl")) if int(d.get("phase", -1)) == PHASE]


def step_summary(ctx: Context) -> dict:
    mc = pd.read_csv(R("metrics_by_config.csv"))
    st = read_json(R("stats.json"))
    cons_ = read_json(R("consistency.json"))
    relt = read_json(R("reliability_test.json"))
    cls = read_json(R("classification_test.json"))
    unlock = read_json(R("unlock.json"))
    ep = primary()

    def clean(v):
        return None if (isinstance(v, float) and np.isnan(v)) else v

    configs = []
    for r in mc.to_dict("records"):
        configs.append({k: clean(v) for k, v in r.items()})
    sys_err = [{"key": v.get("key"), "config": v.get("config") or (v.get("ref") or {}).get("config"),
                "kind": "refused" if k in refusals() else "no_result"}
               for k, v in list(refusals().items()) + list(no_results().items())]
    out = {"primary": ep, "margin": margin(), "block": unlock["block"], "emails": unlock["emails"],
           "stress_emails": unlock["stress_emails"], "runs": run_names(), "final_layer": final_version(),
           "configs": configs, "family": [{k: r.get(k) for k in ("id", "hypothesis", "contrast", "estimate", "ci", "p", "p_holm",
                                                                  "significant", "result", "robustness", "method", "n")}
                                           for r in st["family"]],
           "gap": st["gap"], "deviations": st["deviations"], "h7": st["secondary"]["H7_gee"],
           "consistency": cons_["runs"], "cross_email": cons_["cross_email"], "reliability": relt,
           "classification": {k: {"micro_f1": v["tags"]["micro_f1"], "macro_f1": v["tags"]["macro_f1"],
                                   "situations": {s: v["situations"][s].get("f1") for s in SITS}}
                              for k, v in cls["classifiers"].items()},
           "routing": cls["routing"], "consistency_keys": len(cons_keys()),
           "refusals": len(refusals()), "no_results": len(no_results()), "system_error_pairs": sys_err,
           "spend_usd": phase_spend(), "decisions": [{"id": d.get("id"), "step": d.get("step"), "reason": d.get("reason")}
                                                      for d in decisions_log()],
           "gpt41_shutdown": "2027-01-14"}
    t = main_table()
    cov_rows = []
    for name in run_names():
        d = t[(t["run_name"] == name) & (t["split"] == "test")]
        c1, c0 = d[d["covered"] == True], d[d["covered"] == False]  # noqa: E712
        cov_rows.append({"run_name": name, "covered_n": int(len(c1)), "covered_rate": float(c1[ep].mean()) if len(c1) else None,
                         "not_covered_n": int(len(c0)), "not_covered_rate": float(c0[ep].mean()) if len(c0) else None})
    out["coverage"] = cov_rows
    write_json(R("summary.json"), out)
    return {"configs": len(configs), "family": len(out["family"])}


INPUTS = ["configs/analysis_plan.yaml", "configs/models.yaml", "configs/experiments.yaml", "knowledge/technical_doc.md",
          "knowledge/response_layer_v1.json", "knowledge/final.json", "results/phase03/routers.json",
          "results/phase04/frozen.json", "results/phase05/reviewer_selection.json", "data/processed/splits_manifest.json"]


def outputs() -> list[str]:
    outs = [EMAILS, f"{TD}/predictions/baseline.parquet"] + [pred_path(m) for m in cls_models()]
    outs += [routing_path(c) for c in a_configs()] + [appl_path(v) for v in layer_versions()]
    for r in runs():
        outs += [run_path(r["config"], r["layer"], k) for k in ("responses", "reviews", "rule_checks", "jis")]
    outs += [cons_path(k) for k in ("responses", "reviews", "rule_checks", "jis", "by_email")]
    outs += [f"results/phase07/metrics_by_{k}.csv" for k in ("config", "query_type", "situation", "tag", "combo", "coverage")]
    outs += ["results/phase07/effects_by_group.csv", "results/phase07/classification_test.json", "results/phase07/consistency.json",
             "results/phase07/stats.json", "results/phase07/reliability_test.json", "results/phase07/summary.json",
             "report/memoria/built/memoria.md", "report/memoria/built/CAS_project_memoria.docx",
             "report/memoria/built/CAS_project_memoria.pdf", "results/gates/phase07.json"]
    return outs


def _status() -> str:
    return "pass"


def step_gate(ctx: Context) -> dict:
    from src.guards import write_gate

    base_t = read_json(R("tests.json"), {}) or {}
    mem = run_pytest(PHASE, "memoria", ctx.mode)
    tests = {**(base_t.get("tests") or {}), **mem}
    ok = bool(tests) and all(t["outcome"] == "passed" for t in tests.values())
    s = read_json(R("summary.json"))
    nat = {c["run_name"]: c for c in s["configs"] if c["split"] == "test"}
    measured = {"primary": s["primary"], "emails": s["emails"], "stress_emails": s["stress_emails"],
                "rates": {k: {"acceptable": v["acceptable"], "defect_free": v["defect_free"], "qi": v["qi"]} for k, v in nat.items()},
                "family": {r["id"]: {"p_holm": r["p_holm"], "result": r["result"], "robustness": r["robustness"]} for r in s["family"]},
                "system_error_pairs": len(s["system_error_pairs"]), "spend_usd": s["spend_usd"]}
    notes = [f"deviation from the analysis plan: {d['test']}: {d['used']} ({d['reason']})" for d in s["deviations"]]
    notes.append("GPT-4.1 mini runs cannot be repeated after 14 Jan 2027")
    gate = write_gate(PHASE, "pass" if ok else "fail", tests, measured=measured, thresholds={"alpha": alpha(), "margin": margin()},
                      notes=notes, run_id=ctx.run_id)
    lines = [f"test block {s['block']}: {s['emails']} emails and {s['stress_emails']} stress emails; {len(s['runs'])} "
             f"configuration-layer runs; final layer {s['final_layer']}"]
    lines += [f"{r['id']}: {r['result']} (Holm-adjusted p {r['p_holm']:.4f}; {r['robustness']})" for r in s["family"]]
    lines += [f"deviation from the analysis plan ({d['test']}): {d['used']}, because {d['reason']}" for d in s["deviations"]]
    lines += [f"{d['id']} (taken by the run, {d['step']}): {d['reason']}" for d in s.get("decisions", [])]
    record_decisions(PHASE, lines)
    write_manifest(ctx, INPUTS + [f"prompts/{appl_prompt()}.md", "prompts/reviewer_v1.md"], outputs())
    if not ok:
        raise RuntimeError(f"gate failed: {[k for k, v in tests.items() if v['outcome'] != 'passed']}")
    return {"status": gate["status"], "tests": len(tests)}


def steps() -> list[Step]:
    attempts_c = int(config.experiments_cfg()["classification"]["attempts"])
    attempts_g = int(gc()["attempts"])
    out = [Step("unlock", run=step_unlock, after=[]), Step("baseline", run=step_baseline, after=["unlock"])]
    appl_steps = []
    for v in layer_versions():
        s = batch_task(PHASE, f"appl_{v}", build_appl(v), after=["unlock"], chunk_size=500)
        out += s
        appl_steps.append(s[-1].name)
    out.append(Step("appl_write", run=step_appl_write, after=appl_steps))
    first_gen = None            # the GPT-4.1 mini generation chain: every other model starts after it
    done_cls: dict = {}
    gen_last: list[str] = []
    for m in gen_models():
        deps = ["baseline"] + ([first_gen] if first_gen else [])
        if m in cls_models():
            tag = f"cls_{p3.safe(m)}"
            st, last = chain(tag, m, cls_pending(m), attempts_c, deps)
            out += st
            out.append(Step(f"{tag}_write", run=step_cls_write(m), after=[last]))
            done_cls[m] = f"{tag}_write"
        gdeps = ["unlock"] + ([first_gen] if first_gen else []) + ([done_cls[m]] if m in done_cls else [])
        st, last = chain(f"gen_{p3.safe(m)}", m, gen_pending(m), attempts_g, gdeps)
        out += st
        gen_last.append(last)
        first_gen = first_gen or last
    out.append(Step("responses", run=step_responses, after=gen_last + list(done_cls.values()), min_seconds=90))
    out += batch_task(PHASE, "reviews", build_reviews, after=["responses"], chunk_size=500)
    out.append(p5.completion_step("reviews_complete", lambda ctx: [main_req(r) for r in valid_rows()]))
    out[-1].after = ["reviews_retry"]
    out += batch_task(PHASE, "corrections", build_corrections, after=["reviews_complete"])
    out.append(p5.completion_step("corrections_complete", lambda ctx: correction_reqs(ctx.client.cache)))
    out[-1].after = ["corrections_retry"]
    out += batch_task(PHASE, "reliability", build_reliability, after=["responses"], chunk_size=500)
    out.append(p5.completion_step("reliability_complete", lambda ctx: reliability_reqs()))
    out[-1].after = ["reliability_retry"]
    out.append(Step("reviews_write", run=step_reviews_write, after=["corrections_complete", "appl_write"], min_seconds=120))
    out.append(Step("metrics", run=step_metrics, after=["reviews_write"], min_seconds=60))
    out.append(Step("classification", run=step_classification, after=["metrics"], min_seconds=30))
    out.append(Step("consistency", run=step_consistency, after=["classification"], min_seconds=60))
    out.append(Step("reliability_test", run=step_reliability, after=["consistency", "reliability_complete"], min_seconds=60))
    out.append(Step("stats", run=step_stats, after=["reliability_test"], min_seconds=120))
    out.append(Step("sqlite", run=step_sqlite, after=["stats"], min_seconds=120))
    out.append(Step("summary", run=step_summary, after=["sqlite"], min_seconds=60))
    out.append(Step("tests", run=tests_step(PHASE, gate_status=_status), after=["summary"], min_seconds=150))
    out.append(Step("memoria", run=memoria_step(PHASE), after=["tests"], min_seconds=90))
    out.append(Step("gate", run=step_gate, after=["memoria"], min_seconds=90))
    return out
