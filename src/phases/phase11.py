"""Phase 11 - Whole-layer comparison across the four models.

Steps: entry checks and frozen hashes -> pilot on the 20 natural dev-A pilot emails of Phase 4 for F-4.1m, F-5.4m,
F-6S, D-6S-min and F-6S-min (technical validation, tokens and generation cost, reviews by the frozen reviewer) ->
budget projection and the decision on the secondary configurations -> the pre-registered addendum
(`configs/analysis_plan_addendum.yaml`) -> test access through the guard (block 1 and the test stress set) ->
generation: GPT-4.1 mini first, then GPT-5.4 mini and GPT-6 Sol (paced Flex rounds, batch passes, completion pass),
with the F-6S consistency study -> responses tables -> reviews by the frozen reviewer, corrections for a 25% sample,
self-consistency and secondary reviews -> deterministic checks and JIS -> metrics of every configuration of the
whole-layer comparison (the Phase 7 configurations read from their run files) -> consistency -> reliability ->
the addendum family (Holm over 16 tests) and the secondary analyses -> `p11_*` tables in results.sqlite ->
deliverables (exploratory analysis, dashboard, report, memoria, presentation, package) -> gate.

Every new configuration receives exactly the F-6L prompt (`generator_base_v1` with `generator_full_v1`, the
technical document and the final layer); only the model and its reasoning effort differ. `analysis_plan.yaml`, the
verdicts H1-H7 and the outputs of Phases 0-9 are only read.
"""
from __future__ import annotations

import copy
import datetime as _dt
import io
import json
import time
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from src import config
from src.data import prepare
from src.evaluate import reliability as rel
from src.evaluate import reviewer as rv
from src.evaluate import rule_checks as rc
from src.generate import generator as gen
from src.io_safe import copy_in, overwrite_in_place, read_json, read_jsonl, scratch_dir, write_json
from src.knowledge import layer as lay
from src.llm import (BadRequest, BudgetExceeded, FlexUnavailable, LLMRequest, ModelUnavailable, ReplayMiss, StopError,
                     Usage, compute_cost)
from src.phases import phase04 as p4
from src.phases import phase05 as p5
from src.phases import phase07 as p7
from src.phases.batching import _make_step, _stop, batch_task, work_dir
from src.phases.common import results_dir
from src.runner import Context, PhaseStop, Step, StepPartial

PHASE = 11
TD = "results/phase11/test"
PD = "results/phase11/pilot"
MODEL_ORDER = ["4.1m", "5.4m", "6S", "6L"]          # GPT-4.1 mini first (shutdown on 14 Jan 2027)
SQLITE = "results/results.sqlite"


def R(name: str):
    return results_dir(PHASE) / name


def W(name: str):
    return work_dir(PHASE) / name


def write_parquet(df: pd.DataFrame, p) -> None:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    overwrite_in_place(p, buf.getvalue())


def seed(name: str) -> int:
    return prepare.derived_seed(f"phase11_{name}")


# ------------------------------------------------------------------------------------------
# Settings
# ------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def EXP() -> dict:
    return config.experiments_cfg()


def XC() -> dict:
    return EXP()["extension"]


def gc() -> dict:
    return EXP()["generation"]


def RVC() -> dict:
    return EXP()["revision"]


def new_cfgs() -> dict:
    return {k: dict(v) for k, v in XC()["configurations"].items()}


def cfg_of(cfg_id: str) -> dict:
    nc = new_cfgs()
    return nc[cfg_id] if cfg_id in nc else p4.cfgs()[cfg_id]


def mkey(cfg_id: str) -> str:
    return p4.ROLE_KEY[cfg_of(cfg_id)["role"]]


def final_version() -> str:
    return p7.final_version()


def layer_for(cfg_id: str) -> str:
    return final_version() if gen.kind_of(cfg_of(cfg_id)) == "full" else "none"


def run_name(cfg_id: str) -> str:
    return f"{cfg_id}/{layer_for(cfg_id)}"


def budget() -> dict:
    return read_json(R("budget.json"), None) or {}


def secondary_on() -> bool:
    return bool(budget().get("secondary"))


def main_new() -> list[str]:
    return [c for c, v in new_cfgs().items() if not v.get("secondary")]


def secondary_new() -> list[str]:
    return [c for c, v in new_cfgs().items() if v.get("secondary")]


def test_cfgs() -> list[str]:
    """The new configurations run on the test emails (the secondary ones only after a positive budget decision)."""
    out = main_new() + (secondary_new() if secondary_on() else [])
    return sorted(out, key=lambda c: (MODEL_ORDER.index(mkey(c)), c))


def phase7_runs() -> list[str]:
    return [p7.final_run(c) for c in XC()["phase7_configs"]]


def comparison_runs() -> list[str]:
    """Every configuration of the whole-layer comparison (Phase 7 and Phase 11), as run names."""
    return phase7_runs() + [run_name(c) for c in test_cfgs()]


def model_pairs() -> dict:
    """{model: (D run, F run)} of the model x knowledge design."""
    return {m: (run_name(d) if d in new_cfgs() else p7.final_run(d), run_name(f) if f in new_cfgs() else p7.final_run(f))
            for m, (d, f) in XC()["models"].items()}


def proc(m: str) -> str:
    return "flex" if p4.is_flex(m) else "batch"


def gen_models(cfgs: list[str]) -> list[str]:
    ms = {mkey(c) for c in cfgs}
    return [m for m in MODEL_ORDER if m in ms]


@lru_cache(maxsize=None)
def kn(layer: str) -> gen.Knowledge:
    return gen.load_knowledge("v1" if layer == "none" else layer)


@lru_cache(maxsize=1)
def prices() -> dict:
    return config.prices_cfg()


def gen_cost(model: str, usages: list[dict], processing: str) -> float:
    tin = sum(int(u.get("input", 0)) for u in usages)
    tc = sum(int(u.get("cached", 0)) for u in usages)
    tout = sum(int(u.get("output", 0)) for u in usages)
    return compute_cost(prices(), model, Usage(input=tin, cached=tc, output=tout), processing)


# ------------------------------------------------------------------------------------------
# 1. Entry checks and frozen inputs
# ------------------------------------------------------------------------------------------

FROZEN = ["prompts/generator_base_v1.md", "prompts/generator_full_v1.md", "prompts/generator_doc_v1.md",
          "knowledge/technical_doc.md", "knowledge/technical_facts.json", "knowledge/final.json",
          "prompts/reviewer_v1.md", "prompts/reviewer_correct_v1.md", "results/phase05/reviewer_selection.json",
          "results/phase05/checks_validation.json", "configs/analysis_plan.yaml", "report/analysis/verdicts.json"]


def frozen_hashes() -> dict:
    out = {}
    for f in FROZEN + [f"knowledge/response_layer_{final_version()}.json"]:
        p = config.path(f)
        out[f] = config.sha256_file(p) if p.exists() else "missing"
    return out


def step_entry(ctx: Context) -> dict:
    from src.guards import require_gates

    require_gates(list(range(0, 11)))
    cap = float(EXP()["budget"]["openai_cap_usd"])
    ev = [e for e in read_jsonl(config.path("results", "logs", "runner.jsonl"))
          if e.get("event") == "author_decision" and e.get("key") == "budget.openai_cap_usd"]
    if cap != 30 or not ev:
        raise PhaseStop("the OpenAI cap of Phase 11 is not set", "Set budget.openai_cap_usd to 30 in configs/experiments.yaml.")
    sel = p5.selection()
    fr = frozen_hashes()
    if "missing" in fr.values():
        raise RuntimeError(f"frozen inputs missing: {[k for k, v in fr.items() if v == 'missing']}")
    out = {"openai_cap_usd": cap, "author_decision": ev[-1]["ts"], "reviewer": sel["primary"], "secondary_reviewer": sel["secondary"],
           "rubric": sel["rubric"], "rule_version": p5.rules()["version"], "final_layer": final_version(), "frozen": fr,
           "base_prompt": p4.frozen_base()}
    write_json(R("entry.json"), out)
    return {"cap": cap, "reviewer": sel["primary"], "final_layer": final_version()}


# ------------------------------------------------------------------------------------------
# Generation items, attempt chains and the refusal registry
# ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Item:
    split: str            # pilot | test
    cfg_id: str
    key: str
    sample_index: int
    processing: str


def row_of(item: Item) -> dict:
    return p4.rows()[item.key] if item.split == "pilot" else test_rows()[item.key]


def email_text(item: Item) -> str:
    r = row_of(item)
    return f"{r['subject']}\n{r['body']}"


def make(item: Item, attempt: int, reason: str) -> LLMRequest:
    cfg = cfg_of(item.cfg_id)
    return gen.request(item.cfg_id, cfg, row_of(item), kn(layer_for(item.cfg_id)), p4.frozen_base(), None, attempt, reason,
                       item.processing, p4.MODELS(), p4.EXP(), sample_index=item.sample_index)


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


def walk(cache, item: Item):
    """(state, attempt, request, parsed, hits) with state ok | missing | failed (the Phase 4 attempt chain)."""
    reason = ""
    hits: list[dict] = []
    kind = gen.kind_of(cfg_of(item.cfg_id))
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
        parsed, cat, reason = gen.outcome(hit, req, kind, email_text(item), gc())
        hits.append({"key": ck, "hit": hit, "category": cat, "reason": reason})
        if parsed is not None:
            return "ok", k, req, parsed, hits
    return "failed", int(gc()["attempts"]), None, None, hits


def pending_for(items_fn):
    def for_j(j):
        def f(ctx: Context) -> list[LLMRequest]:
            out, seen = [], set()
            for it in items_fn():
                w = walk(ctx.client.cache, it)
                if w[0] == "missing" and (j is None or w[1] <= j) and w[2].cache_key() not in seen:
                    seen.add(w[2].cache_key())
                    out.append(w[2])
            return out
        return f
    return for_j


def unstarted_cancel(step_state: dict | None) -> bool:
    chunks = (step_state or {}).get("chunks") or []
    return bool(chunks) and all(c.get("cancel_requested") and c.get("finished_at_cancel") == 0 for c in chunks)


def flex_step(name: str, m: str, pending_fn, once: bool, after: list[str]) -> Step:
    """Flex calls for every missing request (`once`: each request at most once, the completion pass), with the
    paced rounds of the plan: "resource unavailable" responses pause the pass and the requests still without a
    provider result are sent again at a lower concurrency, for at most `flex_retry_rounds` rounds, before the next
    batch pass takes what is still missing. A model without Flex support skips the step."""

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
                    elif isinstance(x, (StopError, BudgetExceeded)):
                        raise _stop(x)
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


def chain(tag: str, m: str, pend, attempts: int, after: list[str]) -> tuple[list[Step], str]:
    """flex -> batch passes b0..b{n-1} -> completion pass in Flex -> last batch pass."""
    out = [flex_step(f"{tag}_flex", m, pend(None), False, after)]
    prev = out[-1].name
    for j in range(attempts):
        out.append(batch_pass(f"{tag}_b{j}", m, pend(j), [prev], f"{tag}_b0" if j > 0 else None, tag))
        prev = out[-1].name
    out.append(flex_step(f"{tag}_complete", m, pend(None), True, [prev]))
    out.append(batch_pass(f"{tag}_b{attempts}", m, pend(None), [out[-1].name], None, tag))
    return out, out[-1].name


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
    r = row_of(it)
    cfg = cfg_of(it.cfg_id)
    kind = gen.kind_of(cfg)
    layer = layer_for(it.cfg_id)
    applied = [str(x) for x in (parsed.get("items_applied") or [])] if kind in gen.WITH_ITEMS else []
    r_items = sorted(x["item_id"] for x in lay.active(p7.layer_doc(layer)["items"])) if kind == "full" else []
    m = mkey(it.cfg_id)
    model = p4.snapshot(m)
    return {
        "key": it.key, "ticket_id": r["ticket_id"], "split": r["split"], "run": it.split, "config_id": it.cfg_id,
        "model": model, "effort": cfg.get("effort") or "", "layer_version": layer,
        "prompt_version": gen.TEMPLATES[kind], "base_prompt_version": p4.frozen_base(), "sample_index": int(it.sample_index),
        "response": str(parsed.get("response") or ""), "needs_escalation": bool(parsed.get("needs_escalation", False)),
        "info_requested": [str(x) for x in (parsed.get("info_requested") or [])], "items_applied": applied,
        "items_applied_not_routed": [], "routed_tags": [], "routed_situations": [], "routed_sections": [],
        "routed_items": r_items, "valid": st == "ok", "system_error": st == "failed",
        "attempts": len(hits), "first_attempt_problem": hits[0]["category"],
        "final_problem": "" if st == "ok" else hits[-1]["category"],
        "tokens_in": int(sum(int(u.get("input", 0)) for u in usage)),
        "tokens_cached": int(sum(int(u.get("cached", 0)) for u in usage)),
        "tokens_out": int(sum(int(u.get("output", 0)) for u in usage)),
        "tokens_reasoning": int(sum(int(u.get("reasoning", 0)) for u in usage)),
        "cost_usd": round(float(sum(float((h["hit"] or {}).get("cost_usd") or 0) for h in hits)), 8),
        "cost_common_usd": round(p7.common_cost(model, usage), 8) if usage else 0.0,
        "cost_test_mode_usd": round(gen_cost(model, usage, proc(m)), 8) if usage else 0.0,
        "classification_cost_usd": 0.0, "classification_cost_common_usd": 0.0,
        "latency_ms": int(last.get("latency_ms") or 0), "processing_mode": last.get("processing") or "",
        "run_id": last.get("run_id") or "", "cache_key": hits[-1]["key"], "chain_keys": [h["key"] for h in hits],
    }


# ------------------------------------------------------------------------------------------
# 2. Pilot on dev (no test access)
# ------------------------------------------------------------------------------------------


def pilot_cfgs() -> list[str]:
    return list(XC()["pilot_configs"])


def pilot_keys() -> list[str]:
    return list(p4.plan()["pilot_keys"])


def pilot_items(m: str):
    def f() -> list[Item]:
        return [Item("pilot", c, k, 0, proc(m)) for c in pilot_cfgs() if mkey(c) == m for k in pilot_keys()]
    return f


def step_pilot_responses(ctx: Context) -> dict:
    for m in gen_models(pilot_cfgs()):
        absorb_batch_refusals(f"pilot_{p4.safe(m)}")
    cache = ctx.client.cache
    recs = []
    for m in gen_models(pilot_cfgs()):
        for it in pilot_items(m)():
            st, a, req, _, _ = walk(cache, it)
            if st == "missing":
                if ctx.mode != "live":
                    raise RuntimeError(f"pilot request without a cached result in {ctx.mode} mode")
                record("no_result", req.cache_key(), {"kind": "pilot", "config": it.cfg_id, "key": it.key, "attempt": a,
                                                      "reason": "no provider result after the batch passes and the completion pass"})
            recs.append(response_row(it, cache))
    df = pd.DataFrame(recs)
    write_parquet(df, config.path(PD, "responses.parquet"))
    thr = float(gc()["pilot_defect_share"])
    val = {}
    for c, d in df.groupby("config_id", sort=True):
        first = d["first_attempt_problem"].astype(str)
        defects = {k: int((first == k).sum()) for k in gen.TEMPLATE_DEFECTS}
        share = float(sum(defects.values()) / len(d))
        val[c] = {"n": int(len(d)), "valid": int(d["valid"].sum()), "system_errors": int(d["system_error"].sum()),
                  "first_answer_defects": defects, "defect_share": share, "template_defect": share > thr,
                  "regenerations": int((d["attempts"] > 1).sum())}
    out = {"threshold": thr, "configs": val, "template_defect": any(v["template_defect"] for v in val.values())}
    write_json(R("pilot_validation.json"), out)
    if out["template_defect"]:
        raise RuntimeError(f"pilot template defect above {thr:.0%}: "
                           f"{[c for c, v in val.items() if v['template_defect']]} (frozen templates are not edited)")
    return {"responses": len(df), "valid": int(df["valid"].sum())}


def pilot_df() -> pd.DataFrame:
    return pd.read_parquet(config.path(PD, "responses.parquet"))


def pilot_review_req(row: dict) -> LLMRequest:
    s = p5.selection()
    r = p4.rows()[row["key"]]
    return rv.review_request(s["primary"], s["rubric"], r["subject"], r["body"], str(row["response"]), sample_index=0,
                             role="reviewer", ref={"key": row["key"]})


def pilot_valid() -> list[dict]:
    d = pilot_df()
    return d[d["valid"] & ~d["system_error"]].sort_values(["config_id", "key"]).to_dict("records")


def build_pilot_reviews(ctx: Context, _a: int):
    return p5.unique([pilot_review_req(r) for r in pilot_valid()])


def step_pilot_report(ctx: Context) -> dict:
    cache = ctx.client.cache
    d = pilot_df()
    recs = []
    for r in d.to_dict("records"):
        rec = {k: r[k] for k in ("key", "config_id", "model", "effort", "layer_version", "valid", "system_error", "tokens_in",
                                 "tokens_cached", "tokens_out", "tokens_reasoning", "cost_usd", "cost_common_usd",
                                 "cost_test_mode_usd", "processing_mode")}
        rec.update({"acceptable": False, "defect_free": False, "qi": np.nan, "overall": np.nan})
        if r["valid"] and not r["system_error"]:
            rev, _ = p5.review_of(cache, pilot_review_req(r))
            if rev is None:
                raise RuntimeError(f"no pilot review for {r['config_id']} {r['key']}")
            ep = rv.endpoints(rev)
            rec.update({"acceptable": ep["acceptable"], "defect_free": ep["defect_free"], "qi": ep["qi"],
                        "overall": int(rev["scores"]["overall"])})
        recs.append(rec)
    rdf = pd.DataFrame(recs)
    write_parquet(rdf, config.path(PD, "reviews.parquet"))
    per = {}
    for c, g in rdf.groupby("config_id", sort=True):
        per[c] = {"n": int(len(g)), "valid": int(g["valid"].sum()), "acceptable": float(g["acceptable"].mean()),
                  "defect_free": float(g["defect_free"].mean()), "qi": p7._mean(g["qi"]),
                  "tokens_in": float(g["tokens_in"].mean()), "tokens_cached": float(g["tokens_cached"].mean()),
                  "tokens_out": float(g["tokens_out"].mean()), "tokens_reasoning": float(g["tokens_reasoning"].mean()),
                  "generation_cost_per_reply_test_mode": float(g["cost_test_mode_usd"].mean()),
                  "generation_cost_per_reply_common": float(g["cost_common_usd"].mean()),
                  "generation_cost_per_reply_spent": float(g["cost_usd"].mean()),
                  "processing": proc(mkey(c)), "descriptive": True}
    write_json(R("pilot_report.json"), {"emails": len(pilot_keys()), "configs": per,
                                        "note": "reviews of the pilot replies are descriptive only"})
    return {c: round(v["acceptable"], 2) for c, v in per.items()}


# ------------------------------------------------------------------------------------------
# 3. Budget projection and the decision on the secondary configurations
# ------------------------------------------------------------------------------------------


def openai_spent() -> float:
    tot = 0.0
    for r in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if r.get("cache_hit") or r.get("status") in ("refused",) or r.get("provider") != "openai":
            continue
        tot += float(r.get("cost_usd") or 0)
    return round(tot, 4)


def step_budget(ctx: Context) -> dict:
    stored = read_json(R("budget.json"), None)
    if stored and ctx.mode != "live":
        return {"secondary": stored["secondary"], "stored": True}
    rep = read_json(R("pilot_report.json"))["configs"]
    u7 = read_json(config.path("results", "phase07", "unlock.json"))
    n_test = int(u7["emails"]) + int(u7["stress_emails"])
    n_cons = len(p7.cons_keys()) * len(XC()["consistency"]["extra_generations"])
    retry = float(XC()["retry_share"])
    cap = float(EXP()["budget"]["openai_cap_usd"])
    head = float(XC()["secondary_headroom"])
    per = {}
    for c in new_cfgs():
        unit = float(rep[c]["generation_cost_per_reply_test_mode"])
        n = n_test + (n_cons if c == XC()["consistency"]["config"] else 0)
        per[c] = {"unit_usd": unit, "replies": n, "projected_usd": round(unit * n * (1 + retry), 4)}
    spent = openai_spent()
    main = round(sum(per[c]["projected_usd"] for c in main_new()), 4)
    sec = round(sum(per[c]["projected_usd"] for c in secondary_new()), 4)
    out = {"spent_openai_usd": spent, "cap_usd": cap, "headroom": head, "test_emails": n_test, "consistency_generations": n_cons,
           "retry_share": retry, "by_config": per, "main_usd": main, "secondary_usd": sec,
           "projection_main_usd": round(spent + main, 4), "projection_all_usd": round(spent + main + sec, 4),
           "secondary_limit_usd": round(head * cap, 4)}
    out["secondary"] = bool(out["projection_all_usd"] <= out["secondary_limit_usd"])
    out["rule"] = ("the secondary configurations run if the projection after the pilot, including them, stays within "
                   f"{head:.0%} of the OpenAI cap")
    if out["projection_main_usd"] > cap:
        out["stop"] = True
        write_json(R("budget.json"), out)
        need = round(out["projection_main_usd"] - cap, 2)
        raise PhaseStop(f"projected OpenAI spend {out['projection_main_usd']:.2f} USD exceeds the cap {cap:.2f} USD",
                        f"Top up the OpenAI credit by at least USD {need} and raise openai_cap_usd accordingly.")
    write_json(R("budget.json"), out)
    return {"projection_all": out["projection_all_usd"], "secondary": out["secondary"]}


# ------------------------------------------------------------------------------------------
# 4. Pre-registered addendum (written before any test generation of the new configurations)
# ------------------------------------------------------------------------------------------

ADDENDUM = "configs/analysis_plan_addendum.yaml"

E_TESTS = (
    [{"id": f"E1-{m}-{ep}", "group": "E1", "question": "the layer's effect on each model", "model": m, "endpoint": ep,
      "contrast": f"F-{m} vs D-{m}", "test": "superiority, two-sided", "method": "exact McNemar"}
     for m in ("4.1m", "5.4m", "6L", "6S") for ep in ("acceptable", "defect_free")]
    + [{"id": f"E2-{ep}", "group": "E2", "question": "whether the stronger model is worth it with the layer", "endpoint": ep,
        "contrast": "F-6L vs F-6S", "test": "non-inferiority, one-sided, margin -5 pp",
        "method": "paired bootstrap (10,000 resamples by ticket)"} for ep in ("acceptable", "defect_free")]
    + [{"id": f"E3-{o}-{ep}", "group": "E3", "question": "model generation with the layer", "endpoint": ep, "model": o,
        "contrast": f"F-6L vs F-{o}", "test": "superiority, two-sided", "method": "exact McNemar"}
       for o in ("4.1m", "5.4m") for ep in ("acceptable", "defect_free")]
    + [{"id": f"E4-{ep}", "group": "E4", "question": "whether the layer's effect depends on the model", "endpoint": ep,
        "contrast": "model x layer interaction across the four models",
        "test": "Wald test, 3 df", "method": "GEE logistic, exchangeable correlation, clustered by ticket",
        "fallback": "bootstrap Wald test on the risk-difference scale (3 df) when a model x layer cell is empty"}
       for ep in ("acceptable", "defect_free")])


def addendum_content(secondary: bool) -> dict:
    ap = p7.AP()
    u7 = read_json(config.path("results", "phase07", "unlock.json"))
    return {
        "title": "Pre-registered addendum: whole-layer comparison across the four models (Phase 11)",
        "status": ("Written after the Phase 7 results were known and before any test generation of the new configurations. "
                   "configs/analysis_plan.yaml, its confirmatory family (H1-H7) and the verdicts are unchanged."),
        "analysis_plan_sha256": config.sha256_file(config.path("configs", "analysis_plan.yaml")),
        "test_set": {"block": int(ap["test_set"]["block"]), "natural_emails": int(u7["emails"]),
                     "stress_emails": int(u7["stress_emails"]),
                     "same_as": "test block 1 and the test stress set of Phase 7"},
        "layer": {"version": final_version(), "file": "knowledge/final.json"},
        "configurations": {
            "phase7": list(XC()["phase7_configs"]), "new": main_new(), "secondary": secondary_new(),
            "secondary_run": bool(secondary),
            "design": "four models x {document only (D), document plus the whole final layer (F)}; D0-6L remains the reference",
            "prompt": "every new configuration receives exactly the F-6L prompt (generator_base_v1 with generator_full_v1, "
                      "the technical document and the final layer); only the model and its reasoning effort differ",
            "efforts": {c: v["effort"] for c, v in new_cfgs().items()}},
        "endpoints": {"co_primary": ["acceptable", "defect_free"], "secondary": ["qi", "jis"],
                      "definitions": "as in configs/analysis_plan.yaml",
                      "generation_cost": ("the OpenAI API cost of the calls that produce a configuration's replies, per reply and "
                                          "per acceptable reply, at the common price basis (standard list prices with the measured "
                                          "cached share) and as actually spent, with the tokens per reply (input, cached, output, "
                                          "reasoning)")},
        "family": {"correction": "Holm", "alpha": float(XC()["alpha"]), "n_tests": len(E_TESTS), "tests": E_TESTS,
                   "margin": float(XC()["ni_margin"]),
                   "bootstrap": {"resamples": int(XC()["resamples"]), "paired_by": "ticket_id", "ci": 0.95}},
        "secondary_analyses": [
            "QI and JIS for the E1-E3 contrasts (Wilcoxon signed-rank, bootstrap CIs)",
            "generation cost per reply and per acceptable reply with bootstrap CIs; the ratios F-6S / F-6L and F-6S / D-6S",
            "tokens and reasoning tokens per reply",
            "consistency of F-6S (sample_index 1 and 2 on the 50 consistency emails of Phase 7) against D-6S and F-6L",
            "results by query type and situation",
            "the stress set, reported separately",
            "reasoning effort of GPT-6 Sol: D-6S vs D-6S-min and F-6S vs F-6S-min, when the secondary configurations run"],
        "robustness": "the same E1-E3 contrasts on JIS; a result is judge-dependent if the JIS difference is significant in the opposite direction",
        "statements": "the rule-based wording of Phase 10, step 1 (better, worse, not worse, not significantly different)",
        "limitations": ["the addendum was written after the main test results were known",
                        "the layer was revised on GPT-6 Luna's errors only",
                        "reasoning effort differs between the low-cost models (minimum) and GPT-6 Sol (default)"],
    }


def addendum_hash() -> str:
    return config.sha256_file(config.path(ADDENDUM))


def step_addendum(ctx: Context) -> dict:
    p = config.path(ADDENDUM)
    rec = read_json(R("addendum.json"), None)
    if p.exists() and rec:
        if addendum_hash() != rec["sha256"]:
            raise RuntimeError("the addendum differs from its recorded hash")
        return {"written": rec["written"], "stored": True}
    if [e for e in read_jsonl(config.path("results", "logs", "test_access.jsonl")) if int(e.get("phase", -1)) == PHASE]:
        raise RuntimeError("test access by Phase 11 before the addendum")
    import yaml  # type: ignore

    written = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = {"written": written, **addendum_content(secondary_on())}
    text = ("# Pre-registered addendum of Phase 11, written by src/phases/phase11.py before any test generation of the new\n"
            "# configurations. configs/analysis_plan.yaml is unchanged.\n"
            + yaml.safe_dump(body, sort_keys=False, allow_unicode=True, width=110))
    overwrite_in_place(p, text)
    out = {"written": written, "sha256": addendum_hash(), "file": ADDENDUM, "tests": len(E_TESTS)}
    write_json(R("addendum.json"), out)
    return {"written": written, "tests": len(E_TESTS)}


# ------------------------------------------------------------------------------------------
# 5. Test access through the guard
# ------------------------------------------------------------------------------------------

_EM: dict = {}


def step_unlock(ctx: Context) -> dict:
    from src.guards import load_test_block, require_gates

    require_gates(list(range(0, 11)))
    pool = load_test_block(PHASE, "test_pool")
    st = load_test_block(PHASE, "test_stress")
    keys = sorted(pool["ticket_id"].astype(str)) + sorted(st["stress_id"].astype(str))
    p7df = p7.emails_df()
    if keys != sorted(p7df.loc[p7df["split"] == "test", "key"]) + sorted(p7df.loc[p7df["split"] == "test_stress", "key"]):
        raise RuntimeError("the guard returned emails that differ from the Phase 7 block")
    df = p7df[p7df["key"].isin(set(keys))].copy()
    write_parquet(df, config.path(TD, "emails.parquet"))
    out = {"block": int(p7.block()), "emails": int((df["split"] == "test").sum()), "stress_emails": int((df["split"] == "test_stress").sum()),
           "pool_rows_read": int(len(pool)), "stress_rows_read": int(len(st)), "same_as_phase7": True,
           "locked_sha256": p7.locked_hashes()}
    write_json(R("unlock.json"), out)
    return {"emails": out["emails"], "stress_emails": out["stress_emails"]}


def emails_df() -> pd.DataFrame:
    p = config.path(TD, "emails.parquet")
    k = p.stat().st_mtime_ns
    if _EM.get("k") != k:
        df = pd.read_parquet(p)
        for c in ("tags_gold", "situations"):
            df[c] = [list(x) for x in df[c]]
        df["subject"] = df["subject"].fillna("")
        df["body"] = df["body"].fillna("")
        _EM.update(k=k, df=df, rows={r["key"]: r for r in df.to_dict("records")})
    return _EM["df"]


def test_rows() -> dict:
    emails_df()
    return _EM["rows"]


def test_keys() -> list[str]:
    return list(emails_df()["key"])


def natural_keys() -> list[str]:
    df = emails_df()
    return list(df.loc[df["split"] == "test", "key"])


# ------------------------------------------------------------------------------------------
# 6-7. Generation (GPT-4.1 mini first) and the consistency study
# ------------------------------------------------------------------------------------------


def cons_cfg() -> str:
    return XC()["consistency"]["config"]


def cons_keys() -> list[str]:
    return list(p7.cons_keys())


def gen_items(m: str):
    def f() -> list[Item]:
        out = []
        for c in test_cfgs():
            if mkey(c) == m:
                out += [Item("test", c, k, 0, proc(m)) for k in test_keys()]
        if mkey(cons_cfg()) == m:
            out += [Item("test", cons_cfg(), k, int(si), proc(m)) for k in cons_keys() for si in XC()["consistency"]["extra_generations"]]
        return out
    return f


def run_path(cfg_id: str, kind: str) -> str:
    return f"{TD}/{cfg_id}/{layer_for(cfg_id)}/{kind}.parquet"


def cons_path(kind: str) -> str:
    return f"{TD}/consistency/{kind}.parquet"


def step_responses(ctx: Context) -> dict:
    for m in gen_models(test_cfgs()):
        absorb_batch_refusals(f"gen_{p4.safe(m)}")
    cache = ctx.client.cache
    missing = {}
    for m in gen_models(test_cfgs()):
        for it in gen_items(m)():
            st, a, req, _, _ = walk(cache, it)
            if st == "missing":
                missing[req.cache_key()] = {"kind": "generation", "config": it.cfg_id, "key": it.key,
                                            "sample_index": it.sample_index, "attempt": a,
                                            "reason": "no provider result after the batch passes and the completion pass"}
    if missing:
        if ctx.mode != "live":
            raise RuntimeError(f"{len(missing)} requests have no cached result in {ctx.mode} mode")
        for k, v in missing.items():
            record("no_result", k, v)
    out = {}
    for c in test_cfgs():
        df = pd.DataFrame([response_row(Item("test", c, k, 0, proc(mkey(c))), cache) for k in test_keys()])
        write_parquet(df, config.path(run_path(c, "responses")))
        out[run_name(c)] = {"n": len(df), "valid": int(df["valid"].sum()), "system_errors": int(df["system_error"].sum())}
    m = mkey(cons_cfg())
    cdf = pd.DataFrame([response_row(Item("test", cons_cfg(), k, int(si), proc(m)), cache)
                        for k in cons_keys() for si in XC()["consistency"]["extra_generations"]])
    write_parquet(cdf, config.path(cons_path("responses")))
    out["consistency"] = {"n": len(cdf), "valid": int(cdf["valid"].sum())}
    write_json(R("responses_written.json"), out)
    return {"runs": len(test_cfgs()), "system_errors": int(sum(v.get("system_errors", 0) for v in out.values()))}


# ------------------------------------------------------------------------------------------
# 8. Reviews, corrections, reliability requests, deterministic checks and JIS
# ------------------------------------------------------------------------------------------

_RESP: dict = {}


def responses_all() -> pd.DataFrame:
    files = [config.path(run_path(c, "responses")) for c in test_cfgs()] + [config.path(cons_path("responses"))]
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


def build_reviews(ctx: Context, _a: int):
    return p5.unique([p7.main_req(r) for r in valid_rows()])


def correction_sample(cache) -> list[tuple[dict, dict]]:
    need = []
    for row in valid_rows(main_only=True):
        r_, _ = p5.review_of(cache, p7.main_req(row))
        if r_ and p5.needs_correction(r_):
            need.append((row, r_))
    share = float(p7.AP()["test_reliability"]["corrected_test_share"])
    n = int(round(share * len(need)))
    rng = np.random.default_rng(seed("corrections"))
    return [need[i] for i in sorted(rng.permutation(len(need))[:n])]


def correction_reqs(cache) -> list[LLMRequest]:
    return [r for _, r in p5.unique([p7.creq(row, r_) for row, r_ in correction_sample(cache)])]


def build_corrections(ctx: Context, _a: int):
    return p5.unique(correction_reqs(ctx.client.cache))


def self_consistency_rows() -> list[dict]:
    rows_ = valid_rows(main_only=True)
    n = int(round(float(p7.AP()["test_reliability"]["self_consistency_share"]) * len(rows_)))
    rng = np.random.default_rng(seed("self_consistency"))
    return [rows_[i] for i in sorted(rng.permutation(len(rows_))[:n])]


def secondary_rows() -> list[dict]:
    per = int(p7.AP()["test_reliability"]["secondary_reviewer_per_config"])
    out = []
    for c in test_cfgs():
        part = [r for r in valid_rows(main_only=True) if r["run_name"] == run_name(c) and r["split"] == "test"]
        rng = np.random.default_rng(seed(f"secondary:{c}"))
        out += [part[i] for i in sorted(rng.permutation(len(part))[:min(per, len(part))])]
    return out


def reliability_reqs() -> list[LLMRequest]:
    return [p7.sc_req(r) for r in self_consistency_rows()] + [p7.sec_req(r) for r in secondary_rows()]


def build_reliability(ctx: Context, _a: int):
    return p5.unique(reliability_reqs())


def step_reviews_write(ctx: Context) -> dict:
    cache = ctx.client.cache
    sampled = {row["rid"] for row, _ in correction_sample(cache)}
    ch = p5.rules()
    df = responses_all()
    targets = [(run_name(c), run_path(c, "{kind}")) for c in test_cfgs()] + [("consistency", cons_path("{kind}"))]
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
            recs.append(p7.review_row(cache, r, sampled))
            b = {"key": r["key"], "ticket_id": r["ticket_id"], "split": r["split"], "config_id": r["config_id"],
                 "layer_version": r["layer_version"], "sample_index": int(r["sample_index"])}
            if not r["valid"] or r["system_error"]:
                jrow.append({**b, "system_error": True, "jis": np.nan, "jis_n": 0, "jis_passed": 0,
                             "convention_compliance": np.nan, "rule_version": ch["version"]})
                continue
            cks = p7.checks_for(r, ch["version"])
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
# 9. Metrics of every configuration of the whole-layer comparison
# ------------------------------------------------------------------------------------------


def read_new(cfg_id: str, kind: str) -> pd.DataFrame:
    return pd.read_parquet(config.path(run_path(cfg_id, kind)))


_TAB: dict = {}


def main_table() -> pd.DataFrame:
    """Every reply of the comparison: the Phase 7 configurations from their run files, the new ones from Phase 11."""
    files = [config.path(run_path(c, k)) for c in test_cfgs() for k in ("responses", "reviews", "jis")]
    key = tuple(f.stat().st_mtime_ns if f.exists() else 0 for f in files)
    if _TAB.get("k") == key:
        return _TAB["t"]
    t7 = p7.main_table()
    t7 = t7[t7["run_name"].isin(phase7_runs())].copy()
    em = emails_df().set_index("key")
    cov = p7.appl_map(final_version())
    frames = [t7]
    for c in test_cfgs():
        d = p7._join(read_new(c, "responses"), read_new(c, "reviews"), read_new(c, "jis"), ["key"])
        d["run_name"] = run_name(c)
        d["covered"] = [bool(cov[k]["covered"]) if cov[k]["ok"] else None for k in d["key"]]
        for col in ("query_type", "situation", "weight", "queue", "priority"):
            d[col] = d["key"].map(em[col])
        d["tags_gold"] = d["key"].map(em["tags_gold"])
        d["acceptable"] = d["acceptable"].fillna(False).astype(bool)
        d["defect_free"] = d["defect_free"].fillna(False).astype(bool)
        d["total_cost_usd"] = d["cost_usd"] + d["classification_cost_usd"]
        d["total_cost_common_usd"] = d["cost_common_usd"] + d["classification_cost_common_usd"]
        d["words"] = [len(str(x).split()) for x in d["response"]]
        frames.append(d)
    t = pd.concat(frames, ignore_index=True)
    t["phase"] = [11 if n in {run_name(c) for c in test_cfgs()} else 7 for n in t["run_name"]]
    t["model_key"] = [mkey(c) if c in new_cfgs() else p4.mkey(c) for c in t["config_id"]]
    t["knowledge"] = ["layer" if str(c).startswith("F-") else "document" for c in t["config_id"]]
    t["gen_cost_usd"] = t["cost_usd"]
    t["gen_cost_common_usd"] = t["cost_common_usd"]
    _TAB.update(k=key, t=t)
    return t


def gen_summary(d: pd.DataFrame) -> dict:
    out = p7.summarize(d)
    n = len(d)
    out["tokens_reasoning_mean"] = p7._mean(d["tokens_reasoning"])
    out["gen_cost_per_reply"] = p7._mean(d["gen_cost_usd"])
    out["gen_cost_common_per_reply"] = p7._mean(d["gen_cost_common_usd"])
    for ep in ("acceptable", "defect_free"):
        k = int(d[ep].sum())
        out[f"gen_cost_per_{ep}"] = float(d["gen_cost_usd"].sum() / k) if k else None
        out[f"gen_cost_common_per_{ep}"] = float(d["gen_cost_common_usd"].sum() / k) if k else None
    out["n"] = int(n)
    return out


def _rows_by(t: pd.DataFrame, by: str, split: str = "test") -> list[dict]:
    out = []
    for (name, g), d in t[t["split"] == split].groupby(["run_name", by], sort=True):
        out.append({"run_name": name, "config_id": d["config_id"].iloc[0], by: g, **gen_summary(d)})
    return out


def step_metrics(ctx: Context) -> dict:
    t = main_table()
    rows = []
    for name in comparison_runs():
        for split in ("test", "test_stress"):
            d = t[(t["run_name"] == name) & (t["split"] == split)]
            rows.append({"run_name": name, "config_id": d["config_id"].iloc[0], "layer_version": d["layer_version"].iloc[0],
                         "model": d["model"].iloc[0], "model_key": d["model_key"].iloc[0], "knowledge": d["knowledge"].iloc[0],
                         "phase": int(d["phase"].iloc[0]), "split": split, **gen_summary(d)})
    overwrite_in_place(R("metrics_by_config.csv"), pd.DataFrame(rows).to_csv(index=False, lineterminator="\n"))
    for by in ("query_type", "situation"):
        tab = _rows_by(t, by)
        if by == "situation":
            st = t[t["split"] == "test_stress"].copy()
            st["situation"] = "aggressive_tone"
            tab += _rows_by(st, "situation", "test_stress")
        overwrite_in_place(R(f"metrics_by_{by}.csv"), pd.DataFrame(tab).to_csv(index=False, lineterminator="\n"))
    nat = [r for r in rows if r["split"] == "test"]
    return {r["run_name"]: [round(r["acceptable"], 3), round(r["defect_free"], 3)] for r in nat}


# ------------------------------------------------------------------------------------------
# Consistency of F-6S against D-6S and F-6L, and reliability on the new replies
# ------------------------------------------------------------------------------------------


def fact_sets_new() -> dict:
    out: dict = {}
    files = [config.path(run_path(c, "rule_checks")) for c in test_cfgs()] + [config.path(cons_path("rule_checks"))]
    for f in files:
        df = pd.read_parquet(f)
        if not len(df):
            continue
        df = df[df["type"] == "fact"]
        for r in df.itertuples():
            out.setdefault((f"{r.config_id}/{r.layer_version}", r.key, int(r.sample_index)), set()).add((r.value_kind, r.value))
    return out


def step_consistency(ctx: Context) -> dict:
    c = cons_cfg()
    name = run_name(c)
    ck = set(cons_keys())
    d0 = p7._join(read_new(c, "responses"), read_new(c, "reviews"), read_new(c, "jis"), ["key"])
    d0 = d0[d0["key"].isin(ck)]
    on = ["key", "config_id", "layer_version", "sample_index"]
    d1 = p7._join(pd.read_parquet(config.path(cons_path("responses"))), pd.read_parquet(config.path(cons_path("reviews"))),
                  pd.read_parquet(config.path(cons_path("jis"))), on)
    t = pd.concat([d0, d1], ignore_index=True)
    t["acceptable"] = t["acceptable"].fillna(False).astype(bool)
    t["defect_free"] = t["defect_free"].fillna(False).astype(bool)
    facts = fact_sets_new()
    recs = []
    for key, d in t.groupby("key", sort=True):
        d = d.sort_values("sample_index")
        ok = d[~d["system_error"]]
        ov = ok["overall"].astype(float).to_numpy()
        js = ok["jis"].astype(float).to_numpy()
        fs = [facts.get((name, key, int(s)), set()) for s in ok["sample_index"]]
        pairs = [(i, j) for i in range(len(fs)) for j in range(i + 1, len(fs))]
        recs.append({"run_name": name, "key": key, "generations": int(len(d)), "valid": int(len(ok)),
                     "sd_overall": float(np.std(ov, ddof=1)) if len(ov) >= 2 else None,
                     "sd_jis": float(np.std(js, ddof=1)) if len(js) >= 2 else None,
                     "acceptable_agree": bool(d["acceptable"].nunique() == 1),
                     "defect_free_agree": bool(d["defect_free"].nunique() == 1),
                     "facts_agreement": float(np.mean([p7._jacc(fs[i], fs[j]) for i, j in pairs])) if pairs else None,
                     "handling_agree": bool(ok["needs_escalation"].nunique() == 1) if len(ok) >= 2 else None})
    per = pd.DataFrame(recs)
    write_parquet(per, config.path(cons_path("by_email")))
    p7e = pd.read_parquet(config.path(p7.cons_path("by_email")))
    out = {"emails": len(cons_keys()), "generations": 1 + len(XC()["consistency"]["extra_generations"]), "runs": {},
           "contrasts": []}
    out["runs"][name] = {"emails": int(len(per)), "mean_sd_overall": p7._mean(per["sd_overall"]), "mean_sd_jis": p7._mean(per["sd_jis"]),
                         "acceptable_agreement": p7._mean(per["acceptable_agree"]), "defect_free_agreement": p7._mean(per["defect_free_agree"]),
                         "facts_agreement": p7._mean(per["facts_agreement"]), "handling_agreement": p7._mean(per["handling_agree"])}
    for other in XC()["consistency"]["compare"]:
        on_ = p7.final_run(other)
        q = p7e[p7e["run_name"] == on_]
        out["runs"][on_] = {"emails": int(len(q)), "mean_sd_overall": p7._mean(q["sd_overall"]), "mean_sd_jis": p7._mean(q["sd_jis"]),
                            "facts_agreement": p7._mean(q["facts_agreement"]), "handling_agreement": p7._mean(q["handling_agree"])}
        a = per.set_index("key")
        b = q.set_index("key")
        ks = sorted(set(a.index) & set(b.index))
        x, y = a.loc[ks, "sd_overall"].astype(float).to_numpy(), b.loc[ks, "sd_overall"].astype(float).to_numpy()
        okm = ~(np.isnan(x) | np.isnan(y))
        est, ci, _ = boot_diff(x[okm], y[okm], f"consistency:{name}:{on_}")
        out["contrasts"].append({"a": name, "b": on_, "n": int(okm.sum()), "estimate": est, "ci": ci,
                                 "p": p7.wilcoxon(x[okm], y[okm]), "method": "Wilcoxon signed-rank on the per-email SD of overall"})
    write_json(R("consistency.json"), out)
    return {k: (round(v["mean_sd_overall"], 3) if v["mean_sd_overall"] is not None else None) for k, v in out["runs"].items()}


def step_reliability(ctx: Context) -> dict:
    from scipy import stats

    cache = ctx.client.cache
    sc = []
    for r in self_consistency_rows():
        a, _ = p5.review_of(cache, p7.main_req(r))
        b, _ = p5.review_of(cache, p7.sc_req(r))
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
    rows7 = [r for r in p7.secondary_rows() if r["run_name"] in phase7_runs()]
    for src, r in [("phase11", r) for r in secondary_rows()] + [("phase7", r) for r in rows7]:
        a, _ = p5.review_of(cache, p7.main_req(r))
        b, _ = p5.review_of(cache, p7.sec_req(r))
        if a and b:
            xr.append({"source": src, "config_id": r["config_id"], "primary_overall": a["scores"]["overall"],
                       "secondary_overall": b["scores"]["overall"],
                       "primary_acceptable": rv.endpoints(a)["acceptable"], "secondary_acceptable": rv.endpoints(b)["acceptable"],
                       "primary_defect_free": rv.endpoints(a)["defect_free"], "secondary_defect_free": rv.endpoints(b)["defect_free"]})
    xd = pd.DataFrame(xr)
    xd["diff"] = xd["primary_overall"] - xd["secondary_overall"]
    new = xd[xd["source"] == "phase11"]
    cross = {"secondary": p5.selection()["secondary"], "n": int(len(new)), "planned": len(secondary_rows()),
             "kappa_overall": rel.weighted_kappa(new["primary_overall"].tolist(), new["secondary_overall"].tolist()) if len(new) else None,
             "agreement_acceptable": rel.share(new["primary_acceptable"] == new["secondary_acceptable"]) if len(new) else None,
             "agreement_defect_free": rel.share(new["primary_defect_free"] == new["secondary_defect_free"]) if len(new) else None,
             "mean_diff": float(new["diff"].mean()) if len(new) else None,
             "by_config": {c: {"n": int(len(g)), "mean_diff": float(g["diff"].mean()),
                               "agreement_acceptable": rel.share(g["primary_acceptable"] == g["secondary_acceptable"])}
                           for c, g in new.groupby("config_id")}}
    xd["kind"] = ["F" if str(c).startswith("F-") else "D" for c in xd["config_id"]]
    d_f, d_d = xd.loc[xd["kind"] == "F", "diff"], xd.loc[xd["kind"] == "D", "diff"]
    mw = stats.mannwhitneyu(d_f, d_d, alternative="two-sided") if len(d_f) and len(d_d) else None
    structure = {"mean_diff_f": float(d_f.mean()) if len(d_f) else None, "mean_diff_d": float(d_d.mean()) if len(d_d) else None,
                 "difference": float(d_f.mean() - d_d.mean()) if len(d_f) and len(d_d) else None,
                 "mannwhitney_p": float(mw.pvalue) if mw is not None else None, "n_f": int(len(d_f)), "n_d": int(len(d_d))}
    t = main_table()
    nat = t[(t["split"] == "test") & ~t["system_error"] & t["run_name"].isin(comparison_runs())]
    length = rel.partial_corr(nat["words"].astype(float).tolist(), nat["overall"].astype(float).tolist(), nat["run_name"].tolist())
    rep = {"reviewer": p5.selection()["primary"], "rubric": p5.selection()["rubric"], "self_consistency": self_c,
           "cross_judge": cross, "structure_bias": structure, "length_bias": length}
    write_json(R("reliability_test.json"), rep)
    return {"self_kappa": round(self_c["kappa_overall"] or 0, 3), "cross_kappa": round(cross["kappa_overall"] or 0, 3)}


# ------------------------------------------------------------------------------------------
# 10. Statistics: the addendum family (Holm over 16 tests) and the secondary analyses
# ------------------------------------------------------------------------------------------


def B() -> int:
    return int(XC()["resamples"])


def boot_idx(n: int, name: str) -> np.ndarray:
    rng = np.random.default_rng(seed(f"boot:{name}:{n}"))
    return rng.integers(0, n, size=(B(), n))


def boot_diff(x: np.ndarray, y: np.ndarray, name: str) -> tuple[float, list[float], np.ndarray]:
    d = np.asarray(x, dtype=float) - np.asarray(y, dtype=float)
    if len(d) == 0:
        return float("nan"), [float("nan"), float("nan")], np.zeros(0)
    bs = d[boot_idx(len(d), name)].mean(axis=1)
    return float(d.mean()), [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))], bs


def paired(t: pd.DataFrame, a: str, b: str, col: str, split: str = "test", keys_=None):
    return p7.paired(t, a, b, col, split, keys_)


def contrast(t: pd.DataFrame, a: str, b: str, ep: str, name: str, split: str = "test") -> dict:
    x, y = paired(t, a, b, ep, split)
    est, ci, bs = boot_diff(x, y, f"{name}:{ep}:{split}")
    out = {"a": a, "b": b, "endpoint": ep, "split": split, "n": int(len(x)), "rate_a": float(np.mean(x)) if len(x) else None,
           "rate_b": float(np.mean(y)) if len(y) else None, "estimate": est, "ci": ci}
    if ep in ("acceptable", "defect_free"):
        out.update(p7.mcnemar(x, y))
        out["method"] = "exact McNemar"
    else:
        out["p"] = p7.wilcoxon(x, y)
        out["method"] = "Wilcoxon signed-rank"
    return out


def interaction_data(t: pd.DataFrame, ep: str) -> pd.DataFrame:
    rows_ = []
    for m, (d, f) in model_pairs().items():
        for run, lay_ in ((d, "D"), (f, "F")):
            q = t[(t["run_name"] == run) & (t["split"] == "test")][["key", "ticket_id", ep]].copy()
            q["model"] = m
            q["layer"] = lay_
            rows_.append(q)
    d = pd.concat(rows_, ignore_index=True)
    d["y"] = d[ep].astype(int)
    return d


def interaction_bootstrap4(t: pd.DataFrame, ep: str, name: str) -> dict:
    """Bootstrap Wald test (3 df) of the model x layer interaction on the risk-difference scale: the layer effects
    F-m - D-m of the four models are equal under H0."""
    from scipy.stats import chi2

    ms = list(model_pairs())
    eff, ks = {}, None
    for m in ms:
        d, f = model_pairs()[m]
        a = t[(t["run_name"] == f) & (t["split"] == "test")].set_index("key")[ep].astype(float)
        b = t[(t["run_name"] == d) & (t["split"] == "test")].set_index("key")[ep].astype(float)
        eff[m] = a - b
        ks = set(eff[m].dropna().index) if ks is None else ks & set(eff[m].dropna().index)
    ks = sorted(ks)
    E = np.stack([eff[m].loc[ks].to_numpy() for m in ms], axis=1)
    C = E[:, :-1] - E[:, [-1]]
    cbar = C.mean(axis=0)
    idx = boot_idx(len(ks), f"{name}:{ep}")
    bs = np.stack([C[idx, j].mean(axis=1) for j in range(C.shape[1])], axis=1)
    S = np.cov(bs, rowvar=False)
    W = float(cbar @ np.linalg.pinv(S) @ cbar) if np.any(S) else 0.0
    return {"method": "bootstrap Wald test of the interaction on the risk-difference scale", "statistic": W, "df": C.shape[1],
            "p": float(chi2.sf(W, C.shape[1])) if W > 0 else 1.0, "effects": {m: float(E[:, i].mean()) for i, m in enumerate(ms)},
            "n": len(ks)}


def robustness(direction: int, jis_ci: list[float]) -> tuple[bool, str]:
    return p7.robustness(direction, jis_ci)


def _mean_diff(t: pd.DataFrame, a: str, b: str, col: str) -> float | None:
    x, y = paired(t, a, b, col)
    return float(np.mean(x - y)) if len(x) else None


def jis_part(t: pd.DataFrame, a: str, b: str, name: str) -> dict:
    jx, jy = paired(t, a, b, "jis")
    jest, jci, jbs = boot_diff(jx, jy, f"{name}:jis")
    return {"n": int(len(jx)), "estimate": jest, "ci": jci, "p": p7.wilcoxon(jx, jy) if len(jx) else None}


def compute_stats(t: pd.DataFrame) -> dict:
    mg = float(XC()["ni_margin"])
    pairs = model_pairs()
    f6l, f6s = pairs["6L"][1], pairs["6S"][1]
    fam, deviations = [], []
    for spec in E_TESTS:
        ep, gid = spec["endpoint"], spec["group"]
        rec = {k: spec[k] for k in ("id", "group", "question", "contrast", "test", "method", "endpoint")}
        if gid in ("E1", "E3", "E2"):
            if gid == "E1":
                b, a = pairs[spec["model"]]
            elif gid == "E3":
                a, b = f6l, pairs[spec["model"]][1]
            else:
                a, b = f6l, f6s
            x, y = paired(t, a, b, ep)
            est, ci, bs = boot_diff(x, y, spec["id"])
            rec.update({"a": a, "b": b, "n": int(len(x)), "rate_a": float(np.mean(x)), "rate_b": float(np.mean(y)),
                        "estimate": est, "ci": ci})
            if gid == "E2":
                rec.update({"margin": mg, "p": float((np.sum(bs <= mg) + 1) / (len(bs) + 1)),
                            "method": "paired bootstrap non-inferiority p-value"})
                direction = 1
            else:
                mc = p7.mcnemar(x, y)
                rec.update({"a_only": mc["a_only"], "b_only": mc["b_only"], "p": mc["p"], "method": "exact McNemar"})
                direction = int(np.sign(est))
            rec["jis"] = jis_part(t, a, b, spec["id"])
            rec["opposite_jis"], rec["robustness"] = robustness(direction, rec["jis"]["ci"])
        else:
            d = interaction_data(t, ep)
            formula = "y ~ C(model) * C(layer, Treatment('D'))"
            res = None
            if p7.zero_cells(d, ["model", "layer"]):
                reason = "a model x layer cell has no events (or only events), so the logistic interaction is not estimable"
            else:
                try:
                    res = p7.gee_wald(d, formula)
                    reason = ""
                except Exception as exc:  # noqa: BLE001
                    reason = f"the GEE model could not be estimated ({type(exc).__name__}: {str(exc)[:160]})"
            if res is None:
                res = interaction_bootstrap4(t, ep, spec["id"])
                deviations.append({"test": spec["id"], "planned": spec["method"], "used": res["method"], "reason": reason})
            rec.update(res)
            rec["cell_rates"] = {f"{m}|{l_}": float(v) for (m, l_), v in d.groupby(["model", "layer"])["y"].mean().items()}
            rec["jis"] = {"layer_effects": {m: _mean_diff(t, f, d, "jis") for m, (d, f) in pairs.items()}}
            rec["opposite_jis"], rec["robustness"] = False, "not applicable (interaction)"
        fam.append(rec)
    adj = p7.holm([r["p"] for r in fam])
    alpha = float(XC()["alpha"])
    for r, pa in zip(fam, adj):
        r["p_holm"] = pa
        r["significant"] = bool(pa < alpha)
        if r["group"] == "E2":
            r["result"] = "non-inferior" if r["significant"] else "non-inferiority not shown"
        elif r["group"] == "E4":
            r["result"] = "interaction" if r["significant"] else "no significant interaction"
        else:
            r["result"] = ("a better" if r["estimate"] > 0 else "a worse") if r["significant"] else "no significant difference"
    out = {"family": fam, "n_tests": len(fam), "alpha": alpha, "correction": "Holm", "margin": mg,
           "bootstrap": {"resamples": B(), "paired_by": "ticket_id", "ci": 0.95}, "deviations": deviations}
    sec = []
    labels = []
    for m, (d, f) in pairs.items():
        labels.append((f, d, f"layer {m}"))
    labels += [(f6l, f6s, "F-6L vs F-6S"), (f6l, pairs["4.1m"][1], "F-6L vs F-4.1m"), (f6l, pairs["5.4m"][1], "F-6L vs F-5.4m"),
               (f6s, pairs["6S"][0], "F-6S vs D-6S")]
    if secondary_on():
        for a_, b_ in XC()["effort_pairs"]:
            ra = run_name(a_) if a_ in new_cfgs() else p7.final_run(a_)
            labels.append((ra, run_name(b_), f"effort {a_} vs {b_}"))
    for a, b, label in labels:
        for e in ("acceptable", "defect_free", "qi", "jis"):
            for split in ("test", "test_stress"):
                c = contrast(t, a, b, e, f"sec:{label}", split)
                c["label"] = label
                sec.append(c)
    out["secondary"] = {"contrasts": sec, "cost": cost_stats(t), "tokens": tokens_table(t), "by_group": by_group(t)}
    return json.loads(json.dumps(out, default=float))


def cost_stats(t: pd.DataFrame) -> dict:
    """Generation cost per reply and per acceptable reply (common price basis and as spent) with bootstrap CIs by
    ticket, and the ratios F-6S / F-6L and F-6S / D-6S."""
    nat = t[t["split"] == "test"]
    out = {"configs": {}, "ratios": []}
    runs_ = comparison_runs()
    data = {r: nat[nat["run_name"] == r].set_index("key") for r in runs_}
    for r in runs_:
        d = data[r]
        rec = {}
        for basis, col in (("common", "gen_cost_common_usd"), ("spent", "gen_cost_usd")):
            v = d[col].astype(float).to_numpy()
            acc = d["acceptable"].astype(float).to_numpy()
            idx = boot_idx(len(v), f"cost:{r}:{basis}")
            per_reply = v[idx].mean(axis=1)
            per_acc = v[idx].sum(axis=1) / np.maximum(acc[idx].sum(axis=1), 1)
            rec[basis] = {"per_reply": float(v.mean()), "per_reply_ci": [float(np.percentile(per_reply, 2.5)), float(np.percentile(per_reply, 97.5))],
                          "per_acceptable": float(v.sum() / acc.sum()) if acc.sum() else None,
                          "per_acceptable_ci": [float(np.percentile(per_acc, 2.5)), float(np.percentile(per_acc, 97.5))],
                          "total_usd": float(v.sum())}
        out["configs"][r] = rec
    pairs = model_pairs()
    for a, b in ((pairs["6S"][1], pairs["6L"][1]), (pairs["6S"][1], pairs["6S"][0])):
        ks = sorted(set(data[a].index) & set(data[b].index))
        va = data[a].loc[ks, "gen_cost_common_usd"].astype(float).to_numpy()
        vb = data[b].loc[ks, "gen_cost_common_usd"].astype(float).to_numpy()
        aa = data[a].loc[ks, "acceptable"].astype(float).to_numpy()
        ab = data[b].loc[ks, "acceptable"].astype(float).to_numpy()
        idx = boot_idx(len(ks), f"ratio:{a}:{b}")
        rr = va[idx].mean(axis=1) / vb[idx].mean(axis=1)
        ra = (va[idx].sum(axis=1) / np.maximum(aa[idx].sum(axis=1), 1)) / (vb[idx].sum(axis=1) / np.maximum(ab[idx].sum(axis=1), 1))
        out["ratios"].append({"a": a, "b": b, "basis": "common",
                              "per_reply": float(va.mean() / vb.mean()),
                              "per_reply_ci": [float(np.percentile(rr, 2.5)), float(np.percentile(rr, 97.5))],
                              "per_acceptable": float((va.sum() / aa.sum()) / (vb.sum() / ab.sum())) if aa.sum() and ab.sum() else None,
                              "per_acceptable_ci": [float(np.percentile(ra, 2.5)), float(np.percentile(ra, 97.5))]})
    return out


def tokens_table(t: pd.DataFrame) -> list[dict]:
    nat = t[(t["split"] == "test") & ~t["system_error"]]
    out = []
    for r in comparison_runs():
        d = nat[nat["run_name"] == r]
        out.append({"run_name": r, "n": int(len(d)), "input": float(d["tokens_in"].mean()), "cached": float(d["tokens_cached"].mean()),
                    "output": float(d["tokens_out"].mean()), "reasoning": float(d["tokens_reasoning"].mean()),
                    "reasoning_max": int(d["tokens_reasoning"].max()) if len(d) else 0,
                    "gen_cost_per_reply": float(d["gen_cost_usd"].mean()), "gen_cost_common_per_reply": float(d["gen_cost_common_usd"].mean())})
    return out


def by_group(t: pd.DataFrame) -> list[dict]:
    """The layer effect F-m - D-m per query type and situation (stress set separately), per model."""
    em = emails_df().set_index("key")
    groups = [("query_type", q, "test", [k for k in natural_keys() if em.loc[k, "query_type"] == q]) for q in p7.QTYPES]
    groups += [("situation", s, "test", [k for k in natural_keys() if em.loc[k, "situation"] == s])
               for s in ("none", "urgent", "other_department")]
    groups.append(("situation", "aggressive_tone", "test_stress", list(emails_df().loc[emails_df()["split"] == "test_stress", "key"])))
    out = []
    for kind, g, split, ks in groups:
        if not ks:
            continue
        for ep in ("acceptable", "defect_free"):
            for m, (d, f) in model_pairs().items():
                x, y = paired(t, f, d, ep, split, ks)
                est, ci, _ = boot_diff(x, y, f"group:{kind}:{g}:{m}:{ep}")
                out.append({"group_kind": kind, "group": g, "split": split, "model": m, "endpoint": ep, "n": int(len(x)),
                            "rate_f": float(np.mean(x)) if len(x) else None, "rate_d": float(np.mean(y)) if len(y) else None,
                            "effect": est, "ci_low": ci[0], "ci_high": ci[1]})
    return out


def step_stats(ctx: Context) -> dict:
    s = compute_stats(main_table())
    write_json(R("stats.json"), s)
    return {r["id"]: round(r["p_holm"], 4) for r in s["family"]}


# ------------------------------------------------------------------------------------------
# 11. results.sqlite: the p11_* tables (the Phase 7-10 tables are unchanged)
# ------------------------------------------------------------------------------------------


def sqlite_tables() -> dict[str, pd.DataFrame]:
    tb: dict[str, pd.DataFrame] = {}
    rs, rv_, ck, js = [], [], [], []
    for c in test_cfgs():
        rs.append(read_new(c, "responses"))
        rv_.append(read_new(c, "reviews"))
        ck.append(read_new(c, "rule_checks"))
        js.append(read_new(c, "jis"))
    for lst, kind in ((rs, "responses"), (rv_, "reviews"), (ck, "rule_checks"), (js, "jis")):
        lst.append(pd.read_parquet(config.path(cons_path(kind))))
        tb[f"p11_{kind}"] = pd.concat(lst, ignore_index=True)
    tb["p11_consistency_by_email"] = pd.read_parquet(config.path(cons_path("by_email")))
    tb["p11_pilot"] = pd.read_parquet(config.path(PD, "reviews.parquet"))
    for k in ("config", "query_type", "situation"):
        tb[f"p11_metrics_by_{k}"] = pd.read_csv(R(f"metrics_by_{k}.csv"))
    st = read_json(R("stats.json"))
    tb["p11_statistics"] = pd.DataFrame([{k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in r.items()}
                                         for r in st["family"]])
    tb["p11_secondary_contrasts"] = pd.DataFrame(st["secondary"]["contrasts"])
    tb["p11_effects_by_group"] = pd.DataFrame(st["secondary"]["by_group"])
    tb["p11_tokens"] = pd.DataFrame(st["secondary"]["tokens"])
    cost_rows = []
    for r, v in st["secondary"]["cost"]["configs"].items():
        for basis, x in v.items():
            cost_rows.append({"run_name": r, "basis": basis, "per_reply": x["per_reply"], "per_reply_ci_low": x["per_reply_ci"][0],
                              "per_reply_ci_high": x["per_reply_ci"][1], "per_acceptable": x["per_acceptable"],
                              "per_acceptable_ci_low": x["per_acceptable_ci"][0], "per_acceptable_ci_high": x["per_acceptable_ci"][1],
                              "total_usd": x["total_usd"]})
    tb["p11_generation_cost"] = pd.DataFrame(cost_rows)
    tb["p11_cost_ratios"] = pd.DataFrame(st["secondary"]["cost"]["ratios"])
    docs = {"addendum": config.path(ADDENDUM), "stats": R("stats.json"), "consistency": R("consistency.json"),
            "reliability_test": R("reliability_test.json"), "budget": R("budget.json"), "pilot_report": R("pilot_report.json")}
    tb["p11_documents"] = pd.DataFrame([{"name": k, "text": p.read_text(encoding="utf-8")} for k, p in docs.items() if p.exists()])
    return tb


def step_sqlite(ctx: Context) -> dict:
    import shutil
    import sqlite3

    work = scratch_dir("phase11-sqlite")
    p = work / "results.sqlite"
    for f in (p, work / "results.sqlite-journal"):
        if f.exists():
            f.unlink()  # scratch, outside the project folder
    shutil.copyfile(config.path(SQLITE), p)
    con = sqlite3.connect(str(p))
    counts = {}
    for name, df in sqlite_tables().items():
        con.execute(f'DROP TABLE IF EXISTS "{name}"')
        p7._flat(df).to_sql(name, con, index=False)
        counts[name] = int(len(df))
    con.commit()
    con.execute("VACUUM")
    con.close()
    copy_in(p, config.path(SQLITE))
    write_json(R("sqlite_tables.json"), counts)
    return {"tables": len(counts), "rows": int(sum(counts.values()))}


# ------------------------------------------------------------------------------------------
# Steps
# ------------------------------------------------------------------------------------------


def experiment_steps() -> list[Step]:
    attempts = int(gc()["attempts"])
    out = [Step("entry", run=step_entry, after=[])]
    last = []
    for m in gen_models(pilot_cfgs()):
        st, end = chain(f"pilot_{p4.safe(m)}", m, pending_for(pilot_items(m)), attempts, ["entry"])
        out += st
        last.append(end)
    out.append(Step("pilot_responses", run=step_pilot_responses, after=last, min_seconds=30))
    out += batch_task(PHASE, "pilot_reviews", build_pilot_reviews, after=["pilot_responses"])
    out.append(p5.completion_step("pilot_reviews_complete", lambda ctx: [pilot_review_req(r) for r in pilot_valid()]))
    out[-1].after = ["pilot_reviews_retry"]
    out.append(Step("pilot_report", run=step_pilot_report, after=["pilot_reviews_complete"], min_seconds=20))
    out.append(Step("budget", run=step_budget, after=["pilot_report"]))
    out.append(Step("addendum", run=step_addendum, after=["budget"]))
    out.append(Step("unlock", run=step_unlock, after=["addendum"], min_seconds=20))
    first, gen_last = None, []
    for m in [x for x in MODEL_ORDER if x in {p4.ROLE_KEY[v["role"]] for v in new_cfgs().values()}]:
        deps = ["unlock"] + ([first] if first else [])
        st, end = chain(f"gen_{p4.safe(m)}", m, pending_for(gen_items(m)), attempts, deps)
        out += st
        gen_last.append(end)
        first = first or end
    out.append(Step("responses", run=step_responses, after=gen_last, min_seconds=60))
    out += batch_task(PHASE, "reviews", build_reviews, after=["responses"], chunk_size=500)
    out.append(p5.completion_step("reviews_complete", lambda ctx: [p7.main_req(r) for r in valid_rows()]))
    out[-1].after = ["reviews_retry"]
    out += batch_task(PHASE, "corrections", build_corrections, after=["reviews_complete"])
    out.append(p5.completion_step("corrections_complete", lambda ctx: correction_reqs(ctx.client.cache)))
    out[-1].after = ["corrections_retry"]
    out += batch_task(PHASE, "reliability", build_reliability, after=["responses"], chunk_size=500)
    out.append(p5.completion_step("reliability_complete", lambda ctx: reliability_reqs()))
    out[-1].after = ["reliability_retry"]
    out.append(Step("reviews_write", run=step_reviews_write, after=["corrections_complete"], min_seconds=90))
    out.append(Step("metrics", run=step_metrics, after=["reviews_write"], min_seconds=60))
    out.append(Step("consistency", run=step_consistency, after=["metrics"], min_seconds=30))
    out.append(Step("reliability_test", run=step_reliability, after=["consistency", "reliability_complete"], min_seconds=60))
    out.append(Step("stats", run=step_stats, after=["reliability_test"], min_seconds=120))
    out.append(Step("sqlite", run=step_sqlite, after=["stats"], min_seconds=90))
    return out


def steps() -> list[Step]:
    from src.phases import phase11_deliverables as DL

    return experiment_steps() + DL.steps(after="sqlite")
