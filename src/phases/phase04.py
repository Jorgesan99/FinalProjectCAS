"""Phase 4 - Response generation.

Steps: routed layer sections for every architecture configuration and dev email, from the Phase 3
predictions and routers -> plan (pilot emails, dev runs, cost projection) -> pilot: 20 natural dev-A
emails x the 11 configurations (the first 5 emails per configuration in standard processing, which are
also the latency measurements; Flex calls where the model supports Flex, the Batch API otherwise) ->
technical validation of the prompts on the pilot (at most two re-runs after a generic fix of the shared
base prompt) -> freeze of the generator prompts -> dev runs with layer v1 (D-6L, A-6L and F-6L on every
dev email and the dev stress set; D-6S, D-4.1m and A-4.1m on the natural dev-B emails) -> responses
tables -> pilot report -> summary -> validation tests -> memoria -> gate.

Every response is followed through the response cache by its attempt chain (first answer, then at
most one regeneration with a technical message), so Flex, standard and batch calls give the same chain
and a replay reproduces every table. After the batch passes of a run, a completion pass sends the
requests still without a provider result (a cancelled or expired batch, or a provider error) once more,
through Flex where the model supports it and otherwise as a smaller batch; a pair that still has no
result is recorded as a system error. The test pool is never read.
"""
from __future__ import annotations

import io
import json
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from src import config
from src.classify import llm_classifier as lc
from src.classify import router as rt
from src.data import prepare
from src.generate import generator as gen
from src.io_safe import overwrite_in_place, read_json, read_jsonl, write_json, write_new
from src.llm import (BadRequest, BudgetExceeded, FlexUnavailable, ModelUnavailable, ReplayMiss, StopError, Usage,
                     compute_cost, estimate_tokens)
from src.phases.batching import _make_step, _stop
from src.phases.common import memoria_step, record_decisions, results_dir, run_pytest, tests_step, write_manifest
from src.prompts import load as load_prompt
from src.runner import Context, PhaseStop, Step, StepPartial

PHASE = 4
P = "data/processed"
MODEL_ORDER = ["4.1m", "5.4m", "6L", "6S"]
ROLE_KEY = {v: k for k, v in lc.ROLES.items()}
SPLIT_DIR = {"pilot": "pilot", "dev": "dev", "dev_b": "dev_b"}


def R(name: str):
    return results_dir(PHASE) / name


def safe(m: str) -> str:
    return m.replace(".", "")


@lru_cache(maxsize=1)
def MODELS() -> dict:
    return config.models_cfg()


@lru_cache(maxsize=1)
def EXP() -> dict:
    return config.experiments_cfg()


def gc() -> dict:
    return EXP()["generation"]


def cfgs() -> dict:
    return MODELS()["configurations"]


def mkey(cfg_id: str) -> str:
    return ROLE_KEY[cfgs()[cfg_id]["role"]]


def snapshot(m: str) -> str:
    return MODELS()["resolved"][lc.ROLES[m]]["snapshot"]


def is_flex(m: str) -> bool:
    return bool((MODELS().get("flex_supported") or {}).get(snapshot(m)))


def kn() -> gen.Knowledge:
    return gen.load_knowledge("v1")


def write_parquet(df: pd.DataFrame, p) -> None:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    overwrite_in_place(p, buf.getvalue())


def _lists(df: pd.DataFrame) -> pd.DataFrame:
    for c in ("tags_gold", "situations"):
        if c in df.columns:
            df[c] = [sorted(list(v)) if v is not None else [] for v in df[c]]
    return df


@lru_cache(maxsize=1)
def dev_df() -> pd.DataFrame:
    """The dev emails (split `dev`) followed by the dev stress rewrites (split `dev_stress`)."""
    cols = ["key", "ticket_id", "split", "dev_part", "subject", "body", "queue", "tags_gold", "situations"]
    dev = _lists(pd.read_parquet(config.path(P, "dev.parquet"),
                                 columns=["ticket_id", "subject", "body", "queue", "tags_gold", "situations", "dev_part"]))
    dev["key"] = dev["ticket_id"]
    dev["split"] = "dev"
    st = _lists(pd.read_parquet(config.path(P, "dev_stress.parquet"),
                                columns=["stress_id", "source_ticket_id", "subject", "body", "queue", "tags_gold",
                                         "situations", "dev_part"]))
    st = st.rename(columns={"stress_id": "key", "source_ticket_id": "ticket_id"})
    st["split"] = "dev_stress"
    df = pd.concat([dev[cols], st[cols]], ignore_index=True)
    df["subject"] = df["subject"].fillna("")
    df["body"] = df["body"].fillna("")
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


@lru_cache(maxsize=1)
def rows() -> dict:
    return {r["key"]: r for r in dev_df()[["key", "ticket_id", "split", "dev_part", "subject", "body"]].to_dict("records")}


def email_of(key: str) -> str:
    r = rows()[key]
    return f"{r['subject']}\n{r['body']}"


def _read(name: str):
    return read_json(R(name), None)


def plan() -> dict:
    return _read("plan.json")


def routing() -> dict:
    return _read("routing.json")


def routed_for(cfg_id: str, key: str) -> dict | None:
    if gen.kind_of(cfgs()[cfg_id]) != "arch":
        return None
    e = routing()["configs"][cfg_id]["emails"][key]
    return {"tags": list(e["tags"]), "situations": list(e["situations"])}


# A request refused by the provider's usage-policy filter has no response: it is recorded here (by cache key)
# and its pair is a system error. Refusals are terminal, because the refused input is the customer's email.
POLICY_MARKERS = ("usage policy", "flagged as potentially", "invalid_prompt")
_REFUSALS: dict = {"mtime": None, "data": {}}


def refusals_path():
    return R("work") / "refusals.json"


def refusals() -> dict:
    p = refusals_path()
    mt = p.stat().st_mtime_ns if p.exists() else None
    if mt != _REFUSALS["mtime"]:
        _REFUSALS.update(mtime=mt, data=read_json(p, {}) or {})
    return _REFUSALS["data"]


def is_refusal(error) -> bool:
    msg = str(error).lower()
    return any(m in msg for m in POLICY_MARKERS)


def record_refusal(key: str, ref: dict, error) -> None:
    d = dict(refusals())
    if key in d:
        return
    d[key] = {"config": ref.get("config"), "key": ref.get("key"), "attempt": ref.get("attempt"),
              "base": ref.get("base"), "error": str(error)[:300]}
    (R("work")).mkdir(parents=True, exist_ok=True)
    write_json(refusals_path(), dict(sorted(d.items())))


# A request that still has no provider result after the batch passes and the completion pass (cancelled,
# expired or a provider error) is recorded here (by cache key) when the responses tables are written; its
# pair is a system error.
_NO_RESULT: dict = {"mtime": None, "data": {}}


def no_result_path():
    return R("work") / "no_result.json"


def no_results() -> dict:
    p = no_result_path()
    mt = p.stat().st_mtime_ns if p.exists() else None
    if mt != _NO_RESULT["mtime"]:
        _NO_RESULT.update(mtime=mt, data=read_json(p, {}) or {})
    return _NO_RESULT["data"]


def record_no_results(entries: dict) -> None:
    d = dict(no_results())
    d.update({k: v for k, v in entries.items() if k not in d})
    (R("work")).mkdir(parents=True, exist_ok=True)
    write_json(no_result_path(), dict(sorted(d.items())))


# ------------------------------------------------------------------------------------------
# 1. Routing and plan
# ------------------------------------------------------------------------------------------


def view_from_frame(fr: pd.DataFrame) -> dict:
    return {r.key: {"tags": list(r.tags_pred), "tag_conf": json.loads(r.tag_conf_json),
                    "situations": list(r.situations_pred), "primary": r.primary_tag} for r in fr.itertuples()}


def compute_routing() -> dict:
    k = kn()
    p3 = config.path("results", "phase03")
    routers = read_json(p3 / "routers.json")["routers"]
    bl = view_from_frame(pd.read_parquet(p3 / "dev_pred_baseline.parquet"))
    out = {"layer_version": k.layer_version, "configs": {}}
    for cfg_id, r in routers.items():
        fr = pd.read_parquet(p3 / f"dev_pred_{safe(r['model_key'])}.parquet")
        llm = view_from_frame(fr)
        cost = {a: float(b) for a, b in zip(fr["key"], fr["cost_usd"])}
        emails = {}
        for key in dev_df()["key"]:
            routed = rt.route(r["router"], llm[key], bl[key], int(r["max_tag_sections"]))
            emails[key] = {"tags": routed["tags"], "situations": routed["situations"],
                           "sections": gen.static_sections() + gen.routed_sections(k, routed),
                           "items": gen.delivered_items(k, routed),
                           "classification_cost_usd": round(cost[key], 8) if r["uses_llm"] else 0.0}
        out["configs"][cfg_id] = {"router": r["router"], "model_key": r["model_key"],
                                  "classifier_prompt": r["classifier_prompt"], "uses_llm": bool(r["uses_llm"]),
                                  "emails": emails}
    return out


def step_routing(ctx: Context) -> dict:
    out = compute_routing()
    write_json(R("routing.json"), out)
    return {c: round(float(np.mean([len(e["sections"]) for e in v["emails"].values()])), 2)
            for c, v in out["configs"].items()}


def run_path(split: str, cfg_id: str) -> str:
    layer = gen.layer_of(cfgs()[cfg_id], kn().layer_version)
    return f"results/phase04/{SPLIT_DIR[split]}/{cfg_id}/{layer}/responses.parquet"


def expected_out(cfg: dict) -> int:
    eo = gc()["expected_output_tokens"]
    return int(eo["default"] if cfg.get("effort") == "default" else eo["minimum"])


def projection(runs: dict) -> dict:
    """Expected cost of every planned call (measured cached shares, expected output tokens)."""
    prices = config.prices_cfg()
    shares = prices.get("cached_share") or {}
    k = kn()
    base = f"{gen.BASE}_v1"
    by_run, sys_tok = {}, {}
    for name, run in runs.items():
        cfg_id = run["config"]
        cfg = cfgs()[cfg_id]
        m = mkey(cfg_id)
        proc = "flex" if is_flex(m) else "batch"
        share = float(shares.get(f"openai_{proc}", 0.0))
        total = 0.0
        for key in run["keys"]:
            system, user = gen.render_prompt(gen.kind_of(cfg), base, k, rows()[key], routed_for(cfg_id, key))
            if system not in sys_tok:
                sys_tok[system] = estimate_tokens(system)
            st = sys_tok[system]
            u = Usage(input=st + estimate_tokens(user), cached=int(share * st), output=expected_out(cfg))
            total += compute_cost(prices, snapshot(m), u, proc)
        by_run[name] = round(total, 4)
    return {"by_run": by_run, "total_usd": round(sum(by_run.values()), 4)}


def step_plan(ctx: Context) -> dict:
    from src.guards import require_gates

    require_gates([0, 1, 2, 3])
    df = dev_df()
    nat_a = sorted(df.loc[mask(df, "A", True), "key"])
    rng = np.random.default_rng(prepare.derived_seed("phase04_pilot"))
    pilot = [str(x) for x in rng.choice(nat_a, size=int(gc()["pilot_emails"]), replace=False)]
    standard = pilot[:int(EXP()["llm"]["standard_pilot_emails"])]
    runs = {}
    for cfg_id in cfgs():
        runs[f"pilot/{cfg_id}"] = {"split": "pilot", "config": cfg_id, "keys": pilot, "path": run_path("pilot", cfg_id)}
    for cfg_id in gc()["dev_runs"]["dev"]:
        runs[f"dev/{cfg_id}"] = {"split": "dev", "config": cfg_id, "keys": list(df["key"]), "path": run_path("dev", cfg_id)}
    nat_b = list(df.loc[mask(df, "B", True), "key"])
    for cfg_id in gc()["dev_runs"]["dev_b"]:
        runs[f"dev_b/{cfg_id}"] = {"split": "dev_b", "config": cfg_id, "keys": nat_b, "path": run_path("dev_b", cfg_id)}
    proj = projection(runs)
    spent, cap = ctx.client.spent("openai"), ctx.client.cap("openai")
    pilot_rerun = sum(v for k, v in proj["by_run"].items() if k.startswith("pilot/")) * (int(gc()["pilot_rounds_max"]) - 1)
    out = {"pilot_keys": pilot, "standard_keys": standard, "runs": runs,
           "pairs": sum(len(r["keys"]) for r in runs.values()),
           "projection": {**proj, "pilot_reruns_usd": round(pilot_rerun, 4), "openai_spent_usd": round(spent, 4),
                          "openai_cap_usd": cap}}
    write_json(R("plan.json"), out)
    if ctx.mode == "live" and spent + proj["total_usd"] > cap:
        raise PhaseStop(f"budget: Phase 4 is projected at {proj['total_usd']:.2f} USD with {spent:.2f} USD already spent "
                        f"(OpenAI cap {cap:.2f} USD)",
                        f"Top up the OpenAI credit and raise openai_cap_usd in configs/experiments.yaml to at least "
                        f"{spent + proj['total_usd']:.2f} USD.")
    return {"pairs": out["pairs"], "projected_usd": proj["total_usd"]}


# ------------------------------------------------------------------------------------------
# 2. Attempt chains
# ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Item:
    cfg_id: str
    key: str
    base: str
    processing: str


def make(item: Item, attempt: int, reason: str):
    cfg = cfgs()[item.cfg_id]
    return gen.request(item.cfg_id, cfg, rows()[item.key], kn(), item.base, routed_for(item.cfg_id, item.key), attempt,
                       reason, item.processing, MODELS(), EXP())


def walk(cache, item: Item):
    """(state, attempt, request, parsed, hits) with state ok | missing | failed; hits = the cached attempts."""
    reason = ""
    hits: list[dict] = []
    kind = gen.kind_of(cfgs()[item.cfg_id])
    ref = refusals()
    nores = no_results()
    for k in range(int(gc()["attempts"])):
        req = make(item, k, reason)
        if req.cache_key() in ref:
            hits.append({"key": req.cache_key(), "hit": None, "category": "refused", "reason": ref[req.cache_key()]["error"]})
            return "failed", k + 1, None, None, hits
        if req.cache_key() in nores:
            hits.append({"key": req.cache_key(), "hit": None, "category": "no_result", "reason": nores[req.cache_key()]["reason"]})
            return "failed", k + 1, None, None, hits
        hit = cache.get(req.cache_key())
        if hit is None:
            return "missing", k, req, None, hits
        parsed, cat, reason = gen.outcome(hit, req, kind, email_of(item.key), gc())
        hits.append({"key": req.cache_key(), "hit": hit, "category": cat, "reason": reason})
        if parsed is not None:
            return "ok", k, req, parsed, hits
    return "failed", int(gc()["attempts"]), None, None, hits


def processing_of(m: str, key: str, split: str) -> str:
    if split == "pilot" and key in plan()["standard_keys"]:
        return "standard"
    return "flex" if is_flex(m) else "batch"


def round_base(r: int) -> str | None:
    if r == 1:
        return f"{gen.BASE}_v1"
    prev = _read(f"pilot_validation_r{r - 1}.json")
    if not prev or not prev.get("rerun"):
        return None
    return prev["next_base"]


def frozen_base() -> str:
    return _read("frozen.json")["base"]


def pilot_items(r: int, m: str, standard: bool | None):
    def f() -> list[Item]:
        b = round_base(r)
        if b is None:
            return []
        p = plan()
        out = []
        for cfg_id in cfgs():
            if mkey(cfg_id) != m:
                continue
            for key in p["pilot_keys"]:
                is_std = key in p["standard_keys"]
                if standard is not None and is_std != standard:
                    continue
                out.append(Item(cfg_id, key, b, processing_of(m, key, "pilot")))
        return out
    return f


def dev_items(m: str):
    def f() -> list[Item]:
        b = frozen_base()
        out = []
        for run in plan()["runs"].values():
            if run["split"] == "pilot" or mkey(run["config"]) != m:
                continue
            out += [Item(run["config"], key, b, processing_of(m, key, run["split"])) for key in run["keys"]]
        return out
    return f


def sync_step(name: str, m: str, items_fn, processing: str) -> Step:
    """Flex (or standard) calls: every missing attempt of every item, in rounds of 2 x concurrency, until each
    chain is valid or has used its attempts. A Flex step of a model without Flex support does nothing."""

    def run(ctx: Context) -> dict:
        if processing == "flex" and not is_flex(m):
            return {"processing": "batch"}
        if (ctx.get_checkpoint({}) or {}).get("flex_unavailable"):
            return {"switched_to_batch": True}
        items = [it for it in items_fn() if it.processing == processing]
        conc = int(gc()["concurrency"])
        need = float(gc()["round_seconds"][m])
        calls = 0
        while True:
            pending, seen = [], set()
            for it in items:
                w = walk(ctx.client.cache, it)
                if w[0] == "missing" and w[2].cache_key() not in seen:
                    seen.add(w[2].cache_key())
                    pending.append(w[2])
            if not pending:
                break
            for i in range(0, len(pending), 2 * conc):
                if ctx.time_left() < need:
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
                for req, x in zip(chunk, res):
                    if isinstance(x, BadRequest) and is_refusal(x):
                        record_refusal(req.cache_key(), req.template_ref, x)
                    elif isinstance(x, (ReplayMiss, BadRequest, ModelUnavailable)):
                        raise x
        return {"items": len(items), "calls": calls}

    return Step(name, kind="sync_llm", run=run, after=None, max_attempts=4)


def batch_step(name: str, m: str, items_fn, j: int, after: list[str]) -> Step:
    """Batch API pass j: the non-standard items whose next missing attempt is at most j."""

    def build(ctx: Context, _attempt: int):
        absorb_batch_refusals()
        out, seen = [], set()
        for it in items_fn():
            if it.processing == "standard":
                continue
            bit = Item(it.cfg_id, it.key, it.base, "batch")
            w = walk(ctx.client.cache, bit)
            if w[0] == "missing" and w[1] <= j and w[2].cache_key() not in seen:
                seen.add(w[2].cache_key())
                out.append((w[2].cache_key(), w[2]))
        return out

    return _make_step(PHASE, name, name, build, 0, after, None)


def completion_step(name: str, m: str, items_fn) -> Step:
    """Completion pass after the batch passes: every request still without a provider result (a cancelled or
    expired batch, or a provider error) is sent once more through Flex, for models with Flex support. A
    regeneration that a completed first answer calls for is part of its chain and is sent too. Each request
    is sent at most once by this step; Flex unavailable leaves the rest to the smaller batch pass that follows."""

    def run(ctx: Context) -> dict:
        if not is_flex(m):
            return {"processing": "batch"}
        absorb_batch_refusals()
        cp = dict(ctx.get_checkpoint({}) or {})
        if cp.get("flex_unavailable"):
            return {"switched_to_batch": True, "sent": len(cp.get("sent", []))}
        sent = set(cp.get("sent", []))
        items = [Item(it.cfg_id, it.key, it.base, "flex") for it in items_fn() if it.processing != "standard"]
        conc = int(gc()["concurrency"])
        need = float(gc()["round_seconds"][m])
        while True:
            pending, seen = [], set()
            for it in items:
                w = walk(ctx.client.cache, it)
                ck = w[2].cache_key() if w[0] == "missing" else None
                if ck and ck not in seen and ck not in sent:
                    seen.add(ck)
                    pending.append(w[2])
            if not pending:
                break
            for i in range(0, len(pending), 2 * conc):
                if ctx.time_left() < need:
                    raise StepPartial()
                chunk = pending[i:i + 2 * conc]
                try:
                    res = ctx.client.call_many(chunk, concurrency=conc)
                except FlexUnavailable:
                    ctx.checkpoint({**cp, "sent": sorted(sent), "flex_unavailable": True})
                    return {"switched_to_batch": True, "sent": len(sent)}
                except (StopError, BudgetExceeded) as exc:
                    raise _stop(exc) from exc
                fatal = None
                for req, x in zip(chunk, res):
                    sent.add(req.cache_key())
                    if isinstance(x, BadRequest) and is_refusal(x):
                        record_refusal(req.cache_key(), req.template_ref, x)
                    elif isinstance(x, (ReplayMiss, BadRequest, ModelUnavailable)) and fatal is None:
                        fatal = x
                cp = {**cp, "sent": sorted(sent)}
                ctx.checkpoint(cp)
                if fatal is not None:
                    raise fatal
        return {"items": len(items), "sent": len(sent)}

    return Step(name, kind="sync_llm", run=run, after=None, max_attempts=4)


def absorb_batch_refusals() -> None:
    """Record the usage-policy refusals returned by earlier batch passes (their item ids are cache keys)."""
    work = R("work")
    if not work.exists():
        return
    for f in sorted(work.glob("*_b[0-9]_*.json")):
        for iid, v in (read_json(f, {}) or {}).items():
            if not v.get("ok") and is_refusal(v.get("error", "")) and iid not in refusals():
                record_refusal(iid, {}, v.get("error", ""))


def model_steps(tag: str, m: str, items_fn, after: list[str], with_standard: bool) -> tuple[list[Step], str]:
    out: list[Step] = []
    prev = after
    if with_standard:
        s = sync_step(f"{tag}_std_{safe(m)}", m, items_fn, "standard")
        s.after = list(prev)
        out.append(s)
        prev = [s.name]
    s = sync_step(f"{tag}_flex_{safe(m)}", m, items_fn, "flex")
    s.after = list(prev)
    out.append(s)
    prev = [s.name]
    n = int(gc()["attempts"])
    for j in range(n):
        b = batch_step(f"{tag}_b{j}_{safe(m)}", m, items_fn, j, prev)
        out.append(b)
        prev = [b.name]
    c = completion_step(f"{tag}_complete_{safe(m)}", m, items_fn)
    c.after = list(prev)
    out.append(c)
    b = batch_step(f"{tag}_b{n}_{safe(m)}", m, items_fn, n - 1, [c.name])
    out.append(b)
    return out, b.name


# ------------------------------------------------------------------------------------------
# 3. Technical validation of the prompts on the pilot, freeze
# ------------------------------------------------------------------------------------------


def step_validate(r: int):
    def run(ctx: Context) -> dict:
        b = round_base(r)
        if b is None:
            write_json(R(f"pilot_validation_r{r}.json"), {"round": r, "active": False})
            return {"active": False}
        p = plan()
        thr = float(gc()["pilot_defect_share"])
        per = {}
        for cfg_id in cfgs():
            m = mkey(cfg_id)
            first: Counter = Counter()
            persist = 0
            for key in p["pilot_keys"]:
                st, _, _, _, hits = walk(ctx.client.cache, Item(cfg_id, key, b, processing_of(m, key, "pilot")))
                if st == "missing":
                    raise RuntimeError(f"pilot round {r} incomplete: {cfg_id} {key}")
                if hits[0]["category"]:
                    first[hits[0]["category"]] += 1
                persist += int(st == "failed")
            n = len(p["pilot_keys"])
            share = sum(first[c] for c in gen.TEMPLATE_DEFECTS) / n
            per[cfg_id] = {"n": n, "first_attempt_problems": dict(sorted(first.items())),
                           "template_defect_share": round(share, 4), "persistent_failures": persist,
                           "defect": share > thr}
        cats = sorted({c for v in per.values() if v["defect"] for c in v["first_attempt_problems"]
                       if c in gen.TEMPLATE_DEFECTS})
        defect = any(v["defect"] for v in per.values())
        sys_t, user_t = load_prompt(b)
        text = gen.fixed_base(sys_t, user_t, cats)
        adds = text != f"<!-- system -->\n{sys_t.rstrip(chr(10))}\n<!-- user -->\n{user_t}\n"
        rerun = bool(defect and adds and r < int(gc()["pilot_rounds_max"]))
        next_base = None
        if rerun:
            next_base = f"{gen.BASE}_v{int(b.rsplit('_v', 1)[1]) + 1}"
            pth = config.path("prompts", f"{next_base}.md")
            if pth.exists():
                if pth.read_text(encoding="utf-8") != text:
                    raise RuntimeError(f"prompt {next_base} exists with other content")
            else:
                write_new(pth, text)
        out = {"round": r, "active": True, "base": b, "configs": per, "defect": defect, "defect_categories": cats,
               "rerun": rerun, "next_base": next_base,
               "rule": {"defect_share": thr, "categories": list(gen.TEMPLATE_DEFECTS),
                        "rounds_max": int(gc()["pilot_rounds_max"])}}
        write_json(R(f"pilot_validation_r{r}.json"), out)
        return {"defect": defect, "rerun": rerun}

    return run


def rounds_info() -> list[dict]:
    out = []
    for r in range(1, int(gc()["pilot_rounds_max"]) + 1):
        v = _read(f"pilot_validation_r{r}.json")
        if v and v.get("active"):
            out.append(v)
    return out


def used_prompts() -> list[str]:
    bases = sorted({v["base"] for v in rounds_info()} | {f"{gen.BASE}_v1"})
    return bases + sorted(gen.TEMPLATES.values())


def step_freeze(ctx: Context) -> dict:
    final = rounds_info()[-1]["base"]
    fz = {"base": final, "templates": dict(gen.TEMPLATES),
          "prompts": {v: config.sha256_file(config.path("prompts", f"{v}.md")) for v in used_prompts()},
          "rounds": len(rounds_info()), "layer_version": kn().layer_version,
          "technical_doc_sha256": config.sha256_file(config.path("knowledge", "technical_doc.md"))}
    write_json(R("frozen.json"), fz)
    return {"base": final, "rounds": fz["rounds"]}


# ------------------------------------------------------------------------------------------
# 4. Responses tables
# ------------------------------------------------------------------------------------------


def response_row(run: dict, key: str, b: str, cache) -> dict:
    cfg_id = run["config"]
    cfg = cfgs()[cfg_id]
    m = mkey(cfg_id)
    item = Item(cfg_id, key, b, processing_of(m, key, run["split"]))
    st, k, req, parsed, hits = walk(cache, item)
    if st == "missing":
        raise RuntimeError(f"no response for {run['split']} {cfg_id} {key}")
    last = hits[-1]["hit"] or {}
    if parsed is None:
        try:
            parsed = json.loads(last.get("text") or "")
        except (json.JSONDecodeError, TypeError):
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
    usage = [(h["hit"] or {}).get("usage") or {} for h in hits]
    r = rows()[key]
    kind = gen.kind_of(cfg)
    routed = routing()["configs"][cfg_id]["emails"][key] if kind == "arch" else None
    if kind == "full":
        r_items, r_secs = sorted(kn().active_ids()), list(kn().keys)
    elif kind == "arch":
        r_items, r_secs = list(routed["items"]), list(routed["sections"])
    else:
        r_items, r_secs = [], []
    applied = [str(x) for x in (parsed.get("items_applied") or [])] if kind in gen.WITH_ITEMS else []
    return {
        "key": key, "ticket_id": r["ticket_id"], "split": r["split"], "dev_part": r["dev_part"], "run": run["split"],
        "config_id": cfg_id, "model": snapshot(m), "effort": cfg.get("effort") or "", "layer_version": gen.layer_of(cfg, kn().layer_version),
        "prompt_version": gen.TEMPLATES[kind], "base_prompt_version": b, "sample_index": 0,
        "response": str(parsed.get("response") or ""), "needs_escalation": bool(parsed.get("needs_escalation", False)),
        "info_requested": [str(x) for x in (parsed.get("info_requested") or [])], "items_applied": applied,
        "items_applied_not_routed": sorted(set(applied) - set(r_items)),
        "routed_tags": list(routed["tags"]) if routed else [], "routed_situations": list(routed["situations"]) if routed else [],
        "routed_sections": r_secs, "routed_items": r_items,
        "valid": st == "ok", "system_error": st == "failed", "attempts": len(hits),
        "first_attempt_problem": hits[0]["category"], "final_problem": "" if st == "ok" else hits[-1]["category"],
        "tokens_in": int(sum(int(u.get("input", 0)) for u in usage)),
        "tokens_cached": int(sum(int(u.get("cached", 0)) for u in usage)),
        "tokens_out": int(sum(int(u.get("output", 0)) for u in usage)),
        "tokens_reasoning": int(sum(int(u.get("reasoning", 0)) for u in usage)),
        "cost_usd": round(float(sum(float((h["hit"] or {}).get("cost_usd") or 0) for h in hits)), 8),
        "classification_cost_usd": float(routed["classification_cost_usd"]) if routed else 0.0,
        "latency_ms": int(last.get("latency_ms") or 0), "processing_mode": last.get("processing") or "",
        "run_id": last.get("run_id") or "", "cache_key": hits[-1]["key"], "chain_keys": [h["key"] for h in hits],
    }


def step_collect(ctx: Context) -> dict:
    b = frozen_base()
    absorb_batch_refusals()
    missing = {}
    for name, run in plan()["runs"].items():
        m = mkey(run["config"])
        for key in run["keys"]:
            st, k, req, _, _ = walk(ctx.client.cache, Item(run["config"], key, b, processing_of(m, key, run["split"])))
            if st == "missing":
                missing[req.cache_key()] = {"config": run["config"], "key": key, "attempt": k,
                                            "reason": "no provider result after the batch passes and the completion pass"}
    if missing:
        if ctx.mode != "live":
            raise RuntimeError(f"{len(missing)} requests have no cached result in {ctx.mode} mode")
        record_no_results(missing)
    out = {}
    for name, run in plan()["runs"].items():
        recs = [response_row(run, key, b, ctx.client.cache) for key in run["keys"]]
        df = pd.DataFrame(recs)
        write_parquet(df, config.path(run["path"]))
        out[name] = {"n": len(df), "valid": int(df["valid"].sum()), "system_errors": int(df["system_error"].sum())}
    write_json(R("collect.json"), out)
    return {"runs": len(out), "pairs": sum(v["n"] for v in out.values())}


def load_run(name: str) -> pd.DataFrame:
    return pd.read_parquet(config.path(plan()["runs"][name]["path"]))


# ------------------------------------------------------------------------------------------
# 5. Pilot report and summary
# ------------------------------------------------------------------------------------------


def _q(x, q) -> float:
    return float(np.quantile(np.asarray(x, dtype=float), q)) if len(x) else 0.0


def run_stats(df: pd.DataFrame) -> dict:
    tin = float(df["tokens_in"].sum())
    return {"n": int(len(df)), "valid": int(df["valid"].sum()), "system_errors": int(df["system_error"].sum()),
            "first_attempt_problems": {k: int(v) for k, v in Counter(c for c in df["first_attempt_problem"] if c).items()},
            "regenerated": int((df["attempts"] > 1).sum()),
            "tokens_in_mean": round(float(df["tokens_in"].mean()), 1), "tokens_cached_mean": round(float(df["tokens_cached"].mean()), 1),
            "tokens_out_mean": round(float(df["tokens_out"].mean()), 1),
            "tokens_reasoning_mean": round(float(df["tokens_reasoning"].mean()), 1),
            "cached_share": round(float(df["tokens_cached"].sum()) / tin, 4) if tin else 0.0,
            "cost_usd_total": round(float(df["cost_usd"].sum()), 6),
            "cost_usd_per_email": round(float(df["cost_usd"].mean()), 6),
            "classification_cost_usd_per_email": round(float(df["classification_cost_usd"].mean()), 6),
            "total_cost_usd_per_email": round(float((df["cost_usd"] + df["classification_cost_usd"]).mean()), 6),
            "processing_modes": {k: int(v) for k, v in Counter(df["processing_mode"]).items()},
            "response_words_mean": round(float(np.mean([len(x.split()) for x in df["response"]])), 1),
            "needs_escalation_share": round(float(df["needs_escalation"].mean()), 4),
            "items_applied_mean": round(float(np.mean([len(x) for x in df["items_applied"]])), 2)}


def mode_shares(frames: list[pd.DataFrame]) -> dict:
    df = pd.concat(frames, ignore_index=True)
    out = {}
    for mode, g in df.groupby("processing_mode"):
        tin = float(g["tokens_in"].sum())
        out[str(mode)] = {"calls": int(g["attempts"].sum()), "cached_share": round(float(g["tokens_cached"].sum()) / tin, 4) if tin else 0.0}
    return out


def step_pilot_report(ctx: Context) -> dict:
    p = plan()
    per, frames = {}, []
    for cfg_id in cfgs():
        df = load_run(f"pilot/{cfg_id}")
        frames.append(df)
        s = run_stats(df)
        std = df[df["key"].isin(p["standard_keys"]) & (df["processing_mode"] == "standard")]
        s["latency_ms_median"] = round(_q(std["latency_ms"], 0.5), 1)
        s["latency_ms_p90"] = round(_q(std["latency_ms"], 0.9), 1)
        s["latency_calls"] = int(len(std))
        s["model"] = snapshot(mkey(cfg_id))
        s["effort"] = cfgs()[cfg_id].get("effort") or ""
        s["kind"] = gen.kind_of(cfgs()[cfg_id])
        per[cfg_id] = s
    rep = {"emails": len(p["pilot_keys"]), "standard_emails": len(p["standard_keys"]), "configs": per,
           "cached_share_by_mode": mode_shares(frames), "rounds": len(rounds_info()), "base": frozen_base()}
    write_json(R("pilot_report.json"), rep)
    return {"configs": len(per)}


def prompt_sizes() -> dict:
    k = kn()
    key = plan()["pilot_keys"][0]
    out = {}
    for cfg_id in cfgs():
        system, user = gen.render_prompt(gen.kind_of(cfgs()[cfg_id]), frozen_base(), k, rows()[key], routed_for(cfg_id, key))
        out[cfg_id] = {"system_tokens": estimate_tokens(system), "user_tokens": estimate_tokens(user)}
    return out


def example_routed() -> dict:
    key = plan()["pilot_keys"][0]
    e = routing()["configs"]["A-6L"]["emails"][key]
    k = kn()
    r = rows()[key]
    return {"key": key, "subject": r["subject"], "topics": [gen.tag_name(k, t) for t in e["tags"]],
            "situations": [gen.situation_name(k, s) for s in e["situations"]], "sections": e["sections"],
            "item_count": len(e["items"]), "section_tokens": {s: estimate_tokens(k.section(s)) for s in e["sections"]}}


def effort_label(cfg_id: str) -> str:
    from src.llm import effort_params

    cfg = cfgs()[cfg_id]
    prm = effort_params(snapshot(mkey(cfg_id)), cfg.get("effort"), MODELS())
    if "temperature" in prm:
        return "no reasoning (temperature 0)"
    if "reasoning_effort" in prm:
        return f"{cfg.get('effort')} ({prm['reasoning_effort']})"
    spec = next((v for a, v in (MODELS().get("models") or {}).items() if snapshot(mkey(cfg_id)).startswith(a)), {})
    return f"default ({spec['default_effort']})" if spec.get("default_effort") else "model default"


def phase_spend() -> dict:
    out: dict = {}
    for r in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if r.get("cache_hit") or not str(r.get("prompt_version", "")).startswith("generator_"):
            continue
        k = r.get("model", "")
        a = out.setdefault(k, {"calls": 0, "cost_usd": 0.0})
        a["calls"] += 1
        a["cost_usd"] = round(a["cost_usd"] + float(r.get("cost_usd") or 0), 8)
    return out


def system_error_status(share: float) -> str:
    se = gc()["system_errors"]
    if share <= float(se["target"]) + 1e-12:
        return "pass"
    return "degraded" if share <= float(se["floor"]) + 1e-12 else "fail"


def refusal_list(p: dict) -> list[dict]:
    """The refused requests with their configuration and email, resolved from the attempt chains of
    the responses tables (a refusal returned inside a batch is recorded by cache key only)."""
    where: dict[str, tuple[str, str]] = {}
    for name in p["runs"]:
        df = load_run(name)
        for cfg_id, key, chain in zip(df["config_id"], df["key"], df["chain_keys"]):
            for ck in chain:
                where[str(ck)] = (str(cfg_id), str(key))
    out = []
    for ck, v in sorted(refusals().items()):
        cfg_id, key = where.get(ck, (v.get("config"), v.get("key")))
        out.append({"config": cfg_id, "key": key, "attempt": v.get("attempt")})
    return out


def step_summary(ctx: Context) -> dict:
    from src.report.memoria import spend_by_provider

    p = plan()
    runs = {}
    total_pairs = total_err = 0
    for name in p["runs"]:
        df = load_run(name)
        s = run_stats(df)
        s.update({"split": p["runs"][name]["split"], "config": p["runs"][name]["config"], "path": p["runs"][name]["path"]})
        if p["runs"][name]["split"] == "dev":
            s["natural"] = run_stats(df[df["split"] == "dev"])
            s["stress"] = run_stats(df[df["split"] == "dev_stress"])
        runs[name] = s
        total_pairs += s["n"]
        total_err += s["system_errors"]
    share = total_err / total_pairs if total_pairs else 0.0
    rt_stats = {}
    for cfg_id, v in routing()["configs"].items():
        em = v["emails"].values()
        rt_stats[cfg_id] = {"router": v["router"], "sections_mean": round(float(np.mean([len(e["sections"]) for e in em])), 2),
                            "tag_sections_mean": round(float(np.mean([len(e["tags"]) for e in em])), 2),
                            "situation_sections_mean": round(float(np.mean([len(e["situations"]) for e in em])), 2),
                            "items_mean": round(float(np.mean([len(e["items"]) for e in em])), 2),
                            "classification_cost_usd_per_email": round(float(np.mean([e["classification_cost_usd"] for e in em])), 6)}
    summ = {"plan": {"pilot_emails": len(p["pilot_keys"]), "standard_emails": len(p["standard_keys"]),
                     "pairs": p["pairs"], "projection": p["projection"]},
            "configs": {c: {**v, "kind": gen.kind_of(v), "model": snapshot(mkey(c)), "template": gen.TEMPLATES[gen.kind_of(v)],
                            "effort_label": effort_label(c)}
                        for c, v in cfgs().items()},
            "routing": rt_stats, "rounds": rounds_info(), "frozen": _read("frozen.json"),
            "pilot": _read("pilot_report.json"), "runs": runs, "prompt_sizes": prompt_sizes(),
            "example_routed": example_routed(), "dev_mode_shares": mode_shares([load_run(n) for n in p["runs"] if not n.startswith("pilot/")]),
            "system_errors": {"pairs": total_pairs, "errors": total_err, "share": round(share, 6),
                              "status": system_error_status(share), "rule": gc()["system_errors"]},
            "config": {k: v for k, v in gc().items()}, "phase_spend": phase_spend(), "spend_usd": spend_by_provider(),
            "base_text": gen.base_text(kn(), frozen_base()),
            "refusals": refusal_list(p),
            "no_result": [{"config": v.get("config"), "key": v.get("key"), "attempt": v.get("attempt")}
                          for _, v in sorted(no_results().items())],
            "decisions": [d for d in read_jsonl(config.path("results", "logs", "decisions.jsonl")) if d.get("phase") == PHASE]}
    pc = summ["pilot"]["configs"]
    summ["cost_rank"] = sorted(pc, key=lambda c: (pc[c]["total_cost_usd_per_email"], c))
    strong = pc["D-6S"]["total_cost_usd_per_email"]
    summ["strong_cost_ratio"] = {c: round(strong / pc[c]["total_cost_usd_per_email"], 1)
                                 for c in ("A-4.1m", "A-5.4m", "A-6L") if pc[c]["total_cost_usd_per_email"] > 0}
    summ["phase_spend_total_usd"] = round(sum(v["cost_usd"] for v in summ["phase_spend"].values()), 4)
    write_json(R("summary.json"), summ)
    return {"pairs": total_pairs, "system_errors": total_err}


def _status() -> str:
    return read_json(R("summary.json"))["system_errors"]["status"]


# ------------------------------------------------------------------------------------------
# 6. Gate
# ------------------------------------------------------------------------------------------


INPUTS = ["data/processed/dev.parquet", "data/processed/dev_stress.parquet", "data/processed/placeholders.json",
          "knowledge/company.json", "knowledge/company_profile.md", "knowledge/technical_doc.md",
          "knowledge/response_layer_v1.json", "knowledge/layer_index.json", "results/phase03/routers.json",
          "results/phase03/dev_pred_baseline.parquet", "results/phase03/dev_pred_41m.parquet",
          "results/phase03/dev_pred_54m.parquet", "results/phase03/dev_pred_6L.parquet",
          "results/phase03/dev_pred_6S.parquet", "configs/experiments.yaml", "configs/models.yaml", "configs/prices.yaml"]


def outputs() -> list[str]:
    p = plan()
    outs = [r["path"] for r in p["runs"].values()]
    outs += [f"results/phase04/{n}" for n in ("routing.json", "plan.json", "frozen.json", "collect.json",
                                               "pilot_report.json", "summary.json")]
    outs += [f"results/phase04/pilot_validation_r{r}.json" for r in range(1, int(gc()["pilot_rounds_max"]) + 1)]
    if refusals_path().exists():
        outs.append("results/phase04/work/refusals.json")
    if no_result_path().exists():
        outs.append("results/phase04/work/no_result.json")
    outs += ["report/memoria/built/memoria.md", "report/memoria/built/CAS_project_memoria.docx",
             "report/memoria/built/CAS_project_memoria.pdf", "results/gates/phase04.json"]
    return outs


def step_gate(ctx: Context) -> dict:
    from src.guards import write_gate

    base_t = read_json(R("tests.json"), {}) or {}
    mem = run_pytest(PHASE, "memoria", ctx.mode)
    tests = {**(base_t.get("tests") or {}), **mem}
    ok = bool(tests) and all(t["outcome"] == "passed" for t in tests.values())
    s = read_json(R("summary.json"))
    se = s["system_errors"]
    status = "fail" if not ok else se["status"]
    notes = []
    if status == "degraded":
        notes.append(f"{se['errors']} of {se['pairs']} planned pairs have no valid response after regeneration "
                     f"(share {se['share']:.4f}); they are kept and flagged as system errors")
    measured = {"pairs": se["pairs"], "system_errors": se["errors"], "system_error_share": se["share"],
                "pilot_rounds": len(s["rounds"]), "base_prompt": s["frozen"]["base"],
                "pilot_cost_usd_per_email": {c: v["total_cost_usd_per_email"] for c, v in s["pilot"]["configs"].items()},
                "pilot_latency_ms_median": {c: v["latency_ms_median"] for c, v in s["pilot"]["configs"].items()},
                "cached_share_by_mode": s["pilot"]["cached_share_by_mode"],
                "dev_runs": {n: {"n": v["n"], "cost_usd_per_email": v["cost_usd_per_email"]} for n, v in s["runs"].items()
                             if not n.startswith("pilot/")},
                "phase_spend_usd": round(sum(v["cost_usd"] for v in s["phase_spend"].values()), 4),
                "spend_usd": s["spend_usd"]}
    thresholds = {"system_errors": gc()["system_errors"], "pilot_defect_share": gc()["pilot_defect_share"],
                  "attempts": gc()["attempts"]}
    gate = write_gate(PHASE, status, tests, measured=measured, thresholds=thresholds, notes=notes, run_id=ctx.run_id)
    lines = [f"pilot: {s['plan']['pilot_emails']} natural dev-A emails x {len(cfgs())} configurations "
             f"({s['plan']['standard_emails']} per configuration in standard processing)"]
    for v in s["rounds"]:
        lines.append(f"pilot round {v['round']} with {v['base']}: "
                     + (f"template defect ({', '.join(v['defect_categories'])})" if v["defect"] else "no template defect")
                     + (f" -> {v['next_base']}" if v.get("rerun") else ""))
    lines.append(f"frozen generator prompts: {s['frozen']['base']} + " + ", ".join(sorted(gen.TEMPLATES.values())))
    lines.append(f"system errors: {se['errors']} of {se['pairs']} planned pairs ({se['status']})")
    lines += [f"{d['id']} (taken by the run, {d['step']}): {d['reason']}" for d in s["decisions"]]
    record_decisions(PHASE, lines)
    write_manifest(ctx, INPUTS + [f"prompts/{v}.md" for v in used_prompts()], outputs())
    if not ok:
        raise RuntimeError(f"gate failed: {[k for k, v in tests.items() if v['outcome'] != 'passed']}")
    return {"status": gate["status"], "tests": len(tests)}


# ------------------------------------------------------------------------------------------
# Steps
# ------------------------------------------------------------------------------------------


def steps() -> list[Step]:
    out = [Step("routing", run=step_routing, after=[]), Step("plan", run=step_plan, after=["routing"])]
    prev = ["plan"]
    rounds = int(gc()["pilot_rounds_max"])
    for r in range(1, rounds + 1):
        ends = []
        for m in MODEL_ORDER:
            s, end = model_steps(f"pilot_r{r}", m, pilot_items(r, m, None), prev, with_standard=True)
            out += s
            ends.append(end)
        out.append(Step(f"pilot_r{r}_validate", run=step_validate(r), after=ends))
        prev = [f"pilot_r{r}_validate"]
    out.append(Step("freeze", run=step_freeze, after=prev))
    ends = []
    dev_models = sorted({mkey(c) for split in ("dev", "dev_b") for c in gc()["dev_runs"][split]},
                        key=lambda m: (is_flex(m), -MODEL_ORDER.index(m)))
    for m in dev_models:
        s, end = model_steps("dev", m, dev_items(m), ["freeze"], with_standard=False)
        out += s
        ends.append(end)
    out.append(Step("collect", run=step_collect, after=ends, min_seconds=60))
    out.append(Step("pilot_report", run=step_pilot_report, after=["collect"]))
    out.append(Step("summary", run=step_summary, after=["pilot_report"]))
    out.append(Step("tests", run=tests_step(PHASE, gate_status=_status), after=["summary"], min_seconds=120))
    out.append(Step("memoria", run=memoria_step(PHASE), after=["tests"], min_seconds=90))
    out.append(Step("gate", run=step_gate, after=["memoria"], min_seconds=90))
    return out
