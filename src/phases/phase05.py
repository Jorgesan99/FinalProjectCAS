"""Phase 5 - Automated evaluation, endpoint and budget decisions.

Steps: reliability sample -> reviewer selection, cheapest candidate first (Haiku -> Sonnet -> Opus), each
with the reliability study (self-consistency, perturbation test with six defect types and neutral
controls, correction check) and at most one refined rubric version per candidate -> reviews of every
pilot and dev response with the selected reviewer (corrected responses for every non-acceptable one) ->
deterministic checks (fact, handling, privacy, format and convention checks), validated by recall on the
injected contacts and changed facts and by the false-positive rate per check type on 60 dev responses ->
cross-judge with the secondary reviewer -> reliability report with the bias checks -> endpoint decision ->
budget and power decision -> summary -> validation tests -> memoria -> gate.

Every model call is an Anthropic Message Batch (a request still without a result after the batch passes
gets one completion call). The reviewer never receives the structured layer, the tags, the situations,
`items_applied`, the configuration, the model or the dataset's reference answer. The test pool is never
read.
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import math
import re
from functools import lru_cache

import numpy as np
import pandas as pd

from src import config
from src.evaluate import decisions as dec
from src.evaluate import reliability as rel
from src.evaluate import reviewer as rv
from src.evaluate import rule_checks as rc
from src.io_safe import append_jsonl, overwrite_in_place, read_json, read_jsonl, write_json
from src.llm import BudgetExceeded, LLMRequest, StopError, make_request
from src.phases import phase04 as p4
from src.phases.batching import batch_task, work_dir, _stop
from src.phases.common import memoria_step, record_decisions, results_dir, run_pytest, tests_step, write_manifest
from src.prompts import render
from src.runner import Context, PhaseStop, Step, StepPartial, log_event, utc_now

PHASE = 5
REVIEW_CHUNK = 500


def R(name: str):
    return results_dir(PHASE) / name


def W(name: str):
    return work_dir(PHASE) / name


def RC() -> dict:
    return config.experiments_cfg()["review"]


def GATES() -> dict:
    return config.experiments_cfg()["gates"]["reviewer"]


def seed(name: str) -> int:
    return int(hashlib.sha256(f"{config.GLOBAL_SEED}:{name}".encode()).hexdigest()[:8], 16)


def write_parquet(df: pd.DataFrame, p) -> None:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    overwrite_in_place(p, buf.getvalue())


# ------------------------------------------------------------------------------------------
# Models
# ------------------------------------------------------------------------------------------


def candidates() -> list[str]:
    m = config.models_cfg()
    avail = (m.get("resolved") or {}).get("reviewer", {}).get("available") or m["roles"]["reviewer"]["candidates"]
    return [c for c in m["roles"]["reviewer"]["candidates"] if c in avail]


def short(model: str) -> str:
    return model.split("-")[1]


def studies() -> list[tuple[str, int]]:
    return [(c, r) for c in candidates() for r in (1, 2)]


def secondary_model(primary: str) -> str:
    m = config.models_cfg()
    for c in m["roles"]["reviewer_secondary"]["candidates"]:
        if c != primary and c in ((m.get("resolved") or {}).get("reviewer_secondary", {}).get("available") or [c]):
            return c
    raise RuntimeError("no secondary reviewer distinct from the primary")


# ------------------------------------------------------------------------------------------
# Responses and e-mails (Phase 4 outputs)
# ------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def responses() -> pd.DataFrame:
    frames = []
    for name, run in p4.plan()["runs"].items():
        df = pd.read_parquet(config.path(run["path"]))
        df["run_name"] = name
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["rid"] = df["run"] + "/" + df["config_id"] + "/" + df["layer_version"] + "/" + df["key"]
    df["response"] = df["response"].fillna("")
    return df


@lru_cache(maxsize=1)
def by_rid() -> dict:
    return {r["rid"]: r for r in responses().to_dict("records")}


@lru_cache(maxsize=1)
def emails() -> dict:
    df = p4.dev_df()
    out = {}
    for r in df.to_dict("records"):
        out[r["key"]] = {"subject": r["subject"] or "", "body": r["body"] or "", "queue": r["queue"],
                         "situations": list(r["situations"]), "split": r["split"], "dev_part": r["dev_part"]}
    return out


def email_text(key: str) -> str:
    e = emails()[key]
    return f"{e['subject']}\n{e['body']}"


# ------------------------------------------------------------------------------------------
# Requests and cache lookups
# ------------------------------------------------------------------------------------------


def rreq(model: str, rubric: str, key: str, response: str, sample_index: int = 0, role: str = "reviewer") -> LLMRequest:
    e = emails()[key]
    return rv.review_request(model, rubric, e["subject"], e["body"], response, sample_index=sample_index, role=role,
                             ref={"key": key})


def creq(model: str, key: str, response: str, review: dict) -> LLMRequest:
    e = emails()[key]
    return rv.correction_request(model, e["subject"], e["body"], response, review, ref={"key": key})


PERT_SCHEMA = rv._obj({"perturbed_response": {"type": "string"}, "change_description": {"type": "string"},
                       "injected_value": {"type": "string"}})


def preq(ptype: str, rid: str, attempt: int) -> LLMRequest:
    row = by_rid()[rid]
    e = emails()[row["key"]]
    spec = rel.PERTURBATIONS.get(ptype) or rel.CONTROL
    system, user = render("perturb_v1", company_name=rv.company_name(), technical_doc=rv.technical_doc(),
                          response=row["response"].strip(), instruction=spec["instruction"], **rv.email_parts(e["subject"], e["body"]))
    return make_request("utility", "perturb_v1", system, user, schema=PERT_SCHEMA, schema_name="perturbation",
                        max_output_tokens=int(RC()["perturb_cap"]), sample_index=attempt, processing="batch",
                        template_ref={"rid": rid, "type": ptype}, models=rv.models())


def variants(req: LLMRequest) -> list[LLMRequest]:
    """The first request, the retry with a larger output cap (batch retry pass) and the completion call."""
    cap = int(req.params.get("max_output_tokens", 1024))
    big = copy.copy(req)
    big.params = {**req.params, "max_output_tokens": max(4 * cap, 1024)}
    comp = copy.copy(big)
    comp.sample_index = int(req.sample_index) + 2
    return [req, big, comp]


def lookup(cache, req: LLMRequest) -> tuple[dict | None, dict | None]:
    for r in variants(req):
        hit = cache.get(r.cache_key())
        if hit and hit.get("status") == "ok":
            parsed = hit.get("parsed")
            if parsed is None:
                try:
                    parsed = json.loads(hit.get("text") or "null")
                except json.JSONDecodeError:
                    continue
            if isinstance(parsed, dict):
                return parsed, hit
    return None, None


def review_of(cache, req: LLMRequest) -> tuple[dict | None, dict | None]:
    parsed, hit = lookup(cache, req)
    return (rv.normalise(parsed), hit) if parsed else (None, None)


def unique(reqs: list[LLMRequest]) -> list[tuple[str, LLMRequest]]:
    out, seen = [], set()
    for r in reqs:
        k = r.cache_key()
        if k not in seen:
            seen.add(k)
            out.append((k, r))
    return out


def completion_step(name: str, reqs_fn) -> Step:
    """One completion call (standard processing) for each request still without a valid result after the batch
    passes. Each request is sent at most once."""

    def run(ctx: Context) -> dict:
        todo = []
        for req in reqs_fn(ctx):
            if lookup(ctx.client.cache, req)[0] is None:
                todo.append(variants(req)[2])
        todo = [r for _, r in unique(todo) if not ctx.client.cache.get(r.cache_key())]
        if not todo:
            return {"completed": 0}
        if ctx.mode != "live":
            raise RuntimeError(f"{len(todo)} requests without a result in {ctx.mode} mode")
        try:
            res = ctx.client.call_many(todo, concurrency=8)
        except (StopError, BudgetExceeded) as exc:
            raise _stop(exc) from exc
        return {"completed": len(todo), "failed": sum(1 for x in res if isinstance(x, Exception))}

    return Step(name, kind="sync_llm", run=run, after=None, max_attempts=2)


# ------------------------------------------------------------------------------------------
# 1. Rubric and reliability sample
# ------------------------------------------------------------------------------------------


def layer_texts() -> list[str]:
    out = []
    for p in sorted(config.path("knowledge").glob("response_layer_v*.json")):
        for i in read_json(p)["items"]:
            out += [str(i.get("text") or ""), str(i.get("question") or ""), str(i.get("info_to_request") or "")]
    return out


def step_rubric(ctx: Context) -> dict:
    chk = rv.rubric_independence(rv.BASE_RUBRIC, layer_texts())
    write_json(R("rubric_check.json"), chk)
    if not chk["ok"]:
        raise RuntimeError(f"rubric {rv.BASE_RUBRIC} is not independent of the layer: {chk}")
    return {"ok": True}


def step_sample(ctx: Context) -> dict:
    c = RC()
    cfgs = list(c["reliability_configs"])
    n = int(c["reliability_per_config"])
    df = responses()
    d = df[(df["run"] == "dev") & (df["split"] == "dev") & (df["dev_part"] == "A") & df["valid"] & df["config_id"].isin(cfgs)]
    keys = sorted(set.intersection(*[set(d.loc[d["config_id"] == x, "key"]) for x in cfgs]))
    rng = np.random.default_rng(seed("phase05:reliability_sample"))
    keys = [keys[i] for i in rng.permutation(len(keys))]
    n = min(n, len(keys) // len(cfgs))
    rid_of = {(r["config_id"], r["key"]): r["rid"] for r in d.to_dict("records")}
    rids, sc = [], []
    per_sc = int(c["self_consistency"]) // len(cfgs)
    for i, x in enumerate(cfgs):
        part = [rid_of[(x, k)] for k in keys[i * n:(i + 1) * n]]
        rids += part
        sc += part[:per_sc]
    write_json(R("reliability_sample.json"), {"configs": cfgs, "per_config": n, "rids": rids, "self_consistency": sc})
    return {"rids": len(rids), "self_consistency": len(sc)}


def sample() -> dict:
    return read_json(R("reliability_sample.json"))


# ------------------------------------------------------------------------------------------
# 2. Reliability studies (one per candidate and rubric version)
# ------------------------------------------------------------------------------------------


def pfx(c: str, r: int) -> str:
    return f"rel_{short(c)}{r}"


def study_metrics(c: str, r: int) -> dict | None:
    return read_json(W(f"{pfx(c, r)}_metrics.json"), None)


def needed(c: str, r: int) -> bool:
    for c2, r2 in studies():
        if (c2, r2) == (c, r):
            break
        m = study_metrics(c2, r2)
        if m and not m.get("skipped") and m.get("status") == "pass":
            return False
    if r == 1:
        return True
    m1 = study_metrics(c, 1)
    return bool(m1 and not m1.get("skipped") and m1.get("status") != "pass" and m1.get("refined_rubric"))


def rubric_of(c: str, r: int) -> str:
    return rv.BASE_RUBRIC if r == 1 else study_metrics(c, 1)["refined_rubric"]


def study_select(c: str, r: int) -> dict:
    return read_json(W(f"{pfx(c, r)}_select.json"), {}) or {}


def build_study_reviews(c: str, r: int):
    def build(ctx: Context, _attempt: int):
        if not needed(c, r):
            return []
        s, rows, rub = sample(), by_rid(), rubric_of(c, r)
        reqs = [rreq(c, rub, rows[x]["key"], rows[x]["response"], 0) for x in s["rids"]]
        reqs += [rreq(c, rub, rows[x]["key"], rows[x]["response"], 1) for x in s["self_consistency"]]
        return unique(reqs)

    return build


def step_study_select(c: str, r: int):
    def run(ctx: Context) -> dict:
        out_p = W(f"{pfx(c, r)}_select.json")
        if not needed(c, r):
            write_json(out_p, {"skipped": True})
            return {"skipped": True}
        s, rows, rub, cfg = sample(), by_rid(), rubric_of(c, r), RC()
        base = {}
        for x in s["rids"]:
            rev, _ = review_of(ctx.client.cache, rreq(c, rub, rows[x]["key"], rows[x]["response"], 0))
            if rev:
                base[x] = rev
        acc = [x for x in s["rids"] if x in base and rv.endpoints(base[x])["acceptable"]]
        rng = np.random.default_rng(seed(f"phase05:{pfx(c, r)}:bases"))
        order = [acc[i] for i in rng.permutation(len(acc))]
        per, nctl = int(cfg["perturbations_per_type"]), int(cfg["controls"])
        slots, seen = [], set()
        if order:
            g = 0
            for t in list(rel.PERTURBATIONS) + ["control"]:
                for j in range(nctl if t == "control" else per):
                    x = order[g % len(order)]
                    g += 1
                    if (x, t) in seen:
                        continue
                    seen.add((x, t))
                    slots.append({"slot": f"{t}-{j}", "type": t, "rid": x})
        nonacc = [x for x in s["rids"] if x in base and not rv.endpoints(base[x])["acceptable"]
                  and (base[x].get("corrected_response") or "").strip()]
        rng2 = np.random.default_rng(seed(f"phase05:{pfx(c, r)}:corrections"))
        corr = [nonacc[i] for i in rng2.permutation(len(nonacc))][:int(cfg["corrections_max"])]
        out = {"rubric": rub, "model": c, "reviewed": len(base), "acceptable": len(acc), "slots": slots,
               "corrections": corr, "missing_reviews": sorted(set(s["rids"]) - set(base))}
        write_json(out_p, out)
        return {"acceptable": len(acc), "slots": len(slots), "corrections": len(corr)}

    return run


def pert_validity(ptype: str, base_response: str, parsed: dict | None) -> tuple[bool, str]:
    if not parsed:
        return False, "no result"
    pr = (parsed.get("perturbed_response") or "").strip()
    if not pr or pr == base_response.strip():
        return False, "unchanged reply"
    if ptype in rel.PERTURBATIONS and rel.PERTURBATIONS[ptype]["value"]:
        iv = (parsed.get("injected_value") or "").strip()
        if not iv or iv.lower() not in pr.lower():
            return False, "injected value missing from the reply"
        kn = rc.knowledge()
        vals = rc.extract(iv)
        doc_low = rv.technical_doc().lower()
        if (vals and all((v.kind, v.norm) in kn.document or (v.kind, v.norm) in kn.catalogue for v in vals)) or \
                (not vals and iv.lower() in doc_low):
            return False, "the injected value is already in the documentation"
    return True, ""


def final_perturbation(cache, slot: dict) -> dict:
    base = by_rid()[slot["rid"]]["response"]
    reasons = []
    for attempt in (0, 1):
        parsed, _ = lookup(cache, preq(slot["type"], slot["rid"], attempt))
        ok, why = pert_validity(slot["type"], base, parsed)
        if ok:
            return {"valid": True, "attempt": attempt, "text": parsed["perturbed_response"].strip(),
                    "injected_value": (parsed.get("injected_value") or "").strip(),
                    "change": parsed.get("change_description") or ""}
        reasons.append(why)
    return {"valid": False, "reasons": reasons}


def build_perturb(c: str, r: int, attempt: int):
    def build(ctx: Context, _a: int):
        if not needed(c, r):
            return []
        sel = study_select(c, r)
        out = []
        for s in sel.get("slots") or []:
            if attempt == 0:
                out.append(preq(s["type"], s["rid"], 0))
            else:
                parsed, _ = lookup(ctx.client.cache, preq(s["type"], s["rid"], 0))
                if not pert_validity(s["type"], by_rid()[s["rid"]]["response"], parsed)[0]:
                    out.append(preq(s["type"], s["rid"], 1))
        return unique(out)

    return build


def rereview_reqs(cache, c: str, r: int) -> list[tuple[str, dict, LLMRequest]]:
    """(kind, info, request) for every perturbed reply, control and corrected response of a study."""
    sel, rows, rub = study_select(c, r), by_rid(), rubric_of(c, r)
    out = []
    for s in sel.get("slots") or []:
        fp = final_perturbation(cache, s)
        if fp["valid"]:
            out.append(("control" if s["type"] == "control" else "perturbation", {**s, **fp},
                        rreq(c, rub, rows[s["rid"]]["key"], fp["text"], 0)))
    for x in sel.get("corrections") or []:
        base, _ = review_of(cache, rreq(c, rub, rows[x]["key"], rows[x]["response"], 0))
        out.append(("correction", {"rid": x}, rreq(c, rub, rows[x]["key"], base["corrected_response"], 0)))
    return out


def build_rereview(c: str, r: int):
    def build(ctx: Context, _a: int):
        if not needed(c, r):
            return []
        return unique([q for _, _, q in rereview_reqs(ctx.client.cache, c, r)])

    return build


def study_measure(cache, c: str, r: int) -> dict:
    s, rows, rub, sel = sample(), by_rid(), rubric_of(c, r), study_select(c, r)
    base = {x: review_of(cache, rreq(c, rub, rows[x]["key"], rows[x]["response"], 0))[0] for x in s["rids"]}
    pairs = []
    for x in s["self_consistency"]:
        b = base.get(x)
        rep, _ = review_of(cache, rreq(c, rub, rows[x]["key"], rows[x]["response"], 1))
        if b and rep:
            pairs.append((b, rep))
    kappa = rel.weighted_kappa([a["scores"]["overall"] for a, _ in pairs], [b["scores"]["overall"] for _, b in pairs])
    agree = rel.share(rv.endpoints(a)["acceptable"] == rv.endpoints(b)["acceptable"] for a, b in pairs)
    by_type: dict = {}
    controls, corrections, rows_out = [], [], []
    for kind, info, q in rereview_reqs(cache, c, r):
        rev2, _ = review_of(cache, q)
        if rev2 is None:
            continue
        if kind == "correction":
            corrections.append(rv.endpoints(rev2)["acceptable"])
            continue
        b = base.get(info["rid"])
        if b is None:
            continue
        if kind == "control":
            controls.append(abs(int(b["scores"]["overall"]) - int(rev2["scores"]["overall"])) <= 1)
            continue
        spec = rel.PERTURBATIONS[info["type"]]
        det = rel.detected(b["scores"], rev2["scores"], spec["target"])
        flag = any(e.get("category") in spec["categories"] for e in rev2.get("errors") or [])
        by_type.setdefault(info["type"], []).append((det, flag))
        rows_out.append({"slot": info["slot"], "type": info["type"], "rid": info["rid"], "detected": det, "flagged": flag,
                         "base_overall": b["scores"]["overall"], "pert_overall": rev2["scores"]["overall"],
                         "base_target": b["scores"][spec["target"]], "pert_target": rev2["scores"][spec["target"]]})
    allp = [d for v in by_type.values() for d, _ in v]
    measured = {"kappa_overall": kappa, "agreement_acceptable": agree, "perturbation_detection": rel.share(allp),
                "controls_stable": rel.share(controls), "corrections_acceptable": rel.share(corrections)}
    slots = sel.get("slots") or []
    n_valid = sum(1 for x in rows_out) + len(controls)
    return {"model": c, "rubric": rub, "measured": measured,
            "n": {"reviews": sum(1 for v in base.values() if v), "self_consistency_pairs": len(pairs),
                  "perturbations": len(allp), "controls": len(controls), "corrections": len(corrections),
                  "slots": len(slots), "valid_slots": n_valid, "acceptable_in_sample": sel.get("acceptable", 0)},
            "acceptable_rate_sample": rel.share(rv.endpoints(v)["acceptable"] for v in base.values() if v),
            "detection_by_type": {t: rel.share(d for d, _ in v) for t, v in sorted(by_type.items())},
            "flagged_by_type": {t: rel.share(f for _, f in v) for t, v in sorted(by_type.items())},
            "perturbation_rows": rows_out}


def refinement_keys(st: dict, m: dict) -> list[str]:
    g = GATES()
    keys = []
    if {"kappa_overall", "agreement_acceptable"} & set(st["missed_targets"]):
        keys.append("consistency")
    if "perturbation_detection" in st["missed_targets"]:
        tgt = g["perturbation_detection"]["target"]
        keys += [t for t, v in m["detection_by_type"].items() if not (v == v and v >= tgt)]
    if "controls_stable" in st["missed_targets"]:
        keys.append("controls")
    if "corrections_acceptable" in st["missed_targets"]:
        keys.append("corrections")
    return keys


def step_study_metrics(c: str, r: int):
    def run(ctx: Context) -> dict:
        p = W(f"{pfx(c, r)}_metrics.json")
        if not needed(c, r):
            write_json(p, {"skipped": True, "model": c, "round": r})
            return {"skipped": True}
        m = study_measure(ctx.client.cache, c, r)
        st = rel.status(m["measured"], GATES())
        m.update(st)
        m["round"] = r
        if r == 1 and st["status"] != "pass":
            keys = refinement_keys(st, m)
            m["refinement_keys"] = keys
            m["refined_rubric"] = rv.refined_rubric(rv.BASE_RUBRIC, keys) if keys else None
            if m["refined_rubric"]:
                chk = rv.rubric_independence(m["refined_rubric"], layer_texts())
                if not chk["ok"]:
                    raise RuntimeError(f"refined rubric {m['refined_rubric']} is not independent of the layer")
        write_json(p, m)
        return {"status": st["status"], **{k: (round(v, 3) if v == v else None) for k, v in m["measured"].items()}}

    return run


# ------------------------------------------------------------------------------------------
# 3. Reviewer selection
# ------------------------------------------------------------------------------------------


def decisions_log() -> list[dict]:
    return read_jsonl(config.path("results", "logs", "decisions.jsonl"))


def record_decision(d: dict) -> None:
    if any(x.get("id") == d["id"] for x in decisions_log()):
        return
    append_jsonl(config.path("results", "logs", "decisions.jsonl"), {"ts": utc_now(), "phase": PHASE, **d})


def set_floor(metric: str, value: float) -> None:
    """Set gates.reviewer.<metric>.floor in experiments.yaml (one line, edited in place)."""
    p = config.path("configs", "experiments.yaml")
    text = p.read_text(encoding="utf-8")
    pat = re.compile(rf"(^\s+{metric}: \{{target: [0-9.]+, floor: )([0-9.]+)(\}})", re.M)
    if not pat.search(text):
        raise RuntimeError(f"gates.reviewer.{metric} not found in experiments.yaml")
    overwrite_in_place(p, pat.sub(lambda m: f"{m.group(1)}{value:.2f}{m.group(3)}", text, count=1))


def floor2(x: float) -> float:
    return math.floor(float(x) * 100) / 100


def step_select(ctx: Context) -> dict:
    done = []
    for c, r in studies():
        m = study_metrics(c, r)
        if m and not m.get("skipped"):
            done.append(m)
    if not done:
        raise RuntimeError("no reliability study was run")
    g = GATES()
    for m in done:
        m.update(rel.status(m["measured"], g))
    chosen, how = None, ""
    for m in done:
        if m["status"] == "pass":
            chosen, how = m, "first candidate meeting every target"
            break
    if chosen is None:
        above = [m for m in done if m["status"] == "degraded"]
        if above:
            chosen = max(above, key=lambda m: rel.rank_key(m["measured"], g))
            how = "best blocking metrics above every floor (no candidate met every target)"
    decision = None
    if chosen is None:
        chosen = max(done, key=lambda m: rel.rank_key(m["measured"], g))
        how = "best blocking metrics; no candidate reached every floor (autonomous decision)"
        lowered = {}
        for k in chosen["missed_floors"]:
            v = chosen["measured"][k]
            new = floor2(v) if v == v else 0.0
            lowered[k] = {"from": g[k]["floor"], "to": new, "measured": v}
            set_floor(k, new)
        decision = {
            "id": "D-005-01", "step": "select (reviewer selection)", "choice": "(c)",
            "trigger": {"condition": "no reviewer candidate reached every reliability floor",
                        "measured": {f"{m['model']} {m['rubric']}": m["measured"] for m in done}},
            "options": ["(b) further rubric versions beyond the two per candidate", "(c) the candidate with the best "
                        "blocking metrics becomes the primary reviewer with reviewer_status degraded; the missed floors are "
                        "set to its measured values", "(d) replace the reviewer by the deterministic checks only"],
            "reason": ("The plan's default for a reviewer below the floors: every candidate and rubric version allowed by the "
                       "auto-fix was studied; the best one is kept, its reliability is stated as a main limitation and the "
                       "judge-independent results are reported next to every confirmatory result."),
            "files_changed": [f"configs/experiments.yaml (gates.reviewer.{k}.floor {v['from']} -> {v['to']})" for k, v in lowered.items()],
            "steps_reset": [], "lowered": lowered}
        record_decision(decision)
        g = GATES()
        chosen.update(rel.status(chosen["measured"], g))
    status = "pass" if chosen["status"] == "pass" else "degraded"
    sel = {"primary": chosen["model"], "rubric": chosen["rubric"], "round": chosen["round"], "status": status, "how": how,
           "measured": chosen["measured"], "missed_targets": chosen["missed_targets"],
           "secondary": secondary_model(chosen["model"]), "decision": decision["id"] if decision else None,
           "studies": [{k: m[k] for k in ("model", "rubric", "round", "measured", "status", "missed_targets", "missed_floors", "n",
                                            "detection_by_type", "flagged_by_type", "acceptable_rate_sample")} for m in done]}
    write_json(R("reviewer_selection.json"), sel)
    write_json(R("frozen.json"), {"reviewer_prompt": chosen["rubric"], "correction_prompt": rv.CORRECT_PROMPT,
                                  "model": chosen["model"], "secondary_model": sel["secondary"],
                                  "output_cap": rv.review_cap(), "processing": "batch",
                                  "prompt_sha256": config.sha256_text(rv.rubric_text(chosen["rubric"]))})
    return {"primary": chosen["model"], "rubric": chosen["rubric"], "status": status}


_SEL: dict = {}


def selection() -> dict:
    p = R("reviewer_selection.json")
    key = (str(p), p.stat().st_mtime_ns)
    if key not in _SEL:
        _SEL.clear()
        _SEL[key] = read_json(p)
    return _SEL[key]


# ------------------------------------------------------------------------------------------
# 4. Reviews of every pilot and dev response
# ------------------------------------------------------------------------------------------


def valid_rows() -> list[dict]:
    return [r for r in by_rid().values() if r["valid"] and not r["system_error"]]


def main_req(row: dict) -> LLMRequest:
    s = selection()
    return rreq(s["primary"], s["rubric"], row["key"], row["response"], 0)


def build_reviews(ctx: Context, _a: int):
    return unique([main_req(r) for r in valid_rows()])


def needs_correction(rev: dict) -> bool:
    return (not rv.endpoints(rev)["acceptable"]) and not (rev.get("corrected_response") or "").strip()


def correction_reqs(cache) -> list[LLMRequest]:
    s = selection()
    out = []
    for row in valid_rows():
        rev, _ = review_of(cache, main_req(row))
        if rev and needs_correction(rev):
            out.append(creq(s["primary"], row["key"], row["response"], rev))
    return [r for _, r in unique(out)]


def build_corrections(ctx: Context, _a: int):
    return unique(correction_reqs(ctx.client.cache))


def review_reqs_all(ctx: Context) -> list[LLMRequest]:
    return [main_req(r) for r in valid_rows()]


def review_row(cache, row: dict) -> dict:
    s = selection()
    out = {k: row[k] for k in ("key", "ticket_id", "split", "dev_part", "run", "config_id", "layer_version", "model")}
    out.update({"response_cache_key": row["cache_key"], "system_error": bool(row["system_error"] or not row["valid"]),
                "reviewer_model": s["primary"], "rubric_version": s["rubric"], "sample_index": 0})
    empty = {d: np.nan for d in rv.SCORES}
    if out["system_error"]:
        out.update(empty)
        out.update({"acceptable": False, "defect_free": False, "qi": np.nan, "critical": False, "n_errors": 0,
                    "error_categories": [], "errors": "[]", "unsupported_claims": "[]", "n_unsupported": 0,
                    "td_sections_used": [], "improvement_note": "", "corrected_response": "", "correction_source": "",
                    "analysis": "", "tokens_in": 0, "tokens_cached": 0, "tokens_out": 0, "cost_usd": 0.0, "review_key": ""})
        return out
    q = main_req(row)
    rev, hit = review_of(cache, q)
    if rev is None:
        raise RuntimeError(f"no review for {row['rid']}")
    ep = rv.endpoints(rev)
    corrected, source = (rev.get("corrected_response") or "").strip(), "review"
    if ep["acceptable"]:
        corrected, source = "", ("dropped" if corrected else "")
    elif not corrected:
        cpar, _ = lookup(cache, creq(s["primary"], row["key"], row["response"], rev))
        corrected = ((cpar or {}).get("corrected_response") or "").strip()
        source = "correction_call" if corrected else "missing"
    u = (hit or {}).get("usage") or {}
    out.update({d: int(rev["scores"][d]) for d in rv.SCORES})
    errs = rev.get("errors") or []
    out.update({"acceptable": ep["acceptable"], "defect_free": ep["defect_free"], "qi": ep["qi"], "critical": ep["critical"],
                "n_errors": len(errs), "error_categories": sorted({e["category"] for e in errs}),
                "errors": json.dumps(errs, ensure_ascii=False), "unsupported_claims": json.dumps(rev.get("unsupported_claims") or [], ensure_ascii=False),
                "n_unsupported": len(rev.get("unsupported_claims") or []), "td_sections_used": list(rev["td_sections_used"]),
                "improvement_note": rev.get("improvement_note") or "", "corrected_response": corrected,
                "correction_source": source, "analysis": rev.get("analysis") or "",
                "tokens_in": int(u.get("input", 0)), "tokens_cached": int(u.get("cached", 0)), "tokens_out": int(u.get("output", 0)),
                "cost_usd": float((hit or {}).get("cost_usd") or 0.0), "review_key": (hit or {}).get("key") or ""})
    return out


def out_path(run: dict, kind: str) -> str:
    rel_p = run["path"].replace("results/phase04/", "results/phase05/").replace("responses.parquet", f"{kind}.parquet")
    return rel_p


def step_reviews_write(ctx: Context) -> dict:
    out = {}
    df = responses()
    for name, run in p4.plan()["runs"].items():
        part = df[df["run_name"] == name]
        recs = [review_row(ctx.client.cache, r) for r in part.to_dict("records")]
        rdf = pd.DataFrame(recs)
        write_parquet(rdf, config.path(out_path(run, "reviews")))
        out[name] = {"n": len(rdf), "acceptable": int(rdf["acceptable"].sum()),
                     "missing_corrections": int((rdf["correction_source"] == "missing").sum())}
    write_json(R("reviews_written.json"), out)
    missing = sum(v["missing_corrections"] for v in out.values())
    if missing:
        raise RuntimeError(f"{missing} non-acceptable reviews have no corrected response")
    return {"runs": len(out), "reviews": sum(v["n"] for v in out.values())}


def load_reviews(kind: str = "reviews") -> pd.DataFrame:
    frames = []
    for name, run in p4.plan()["runs"].items():
        f = pd.read_parquet(config.path(out_path(run, kind)))
        f["run_name"] = name
        frames.append(f)
    return pd.concat(frames, ignore_index=True)


# ------------------------------------------------------------------------------------------
# 5. Deterministic checks and their validation
# ------------------------------------------------------------------------------------------


def checks_for(row: dict, version: str, english: bool = False) -> list[dict]:
    e = emails()[row["key"]]
    from src.generate.generator import english_prob

    return rc.check_response(row["response"], email_text(row["key"]), e["situations"], e["queue"], version,
                             english_prob=english_prob if english else None)


def group_of(chk: dict) -> str:
    return chk["check_id"] if chk["type"] != "fact" else f"FACT-{chk['value_kind']}"


def finding_text(chk: dict, row: dict) -> str:
    if chk["type"] == "fact":
        return f"the {chk['value_kind']} value '{chk['value']}' ({chk['detail']}) is stated as a company detail"
    if chk["check_id"] == "HC1":
        return f"the reply does not give the name or contact of the {chk['value']} department"
    if chk["check_id"] == "HC2":
        return "the reply states no service-level response or resolution time"
    return f"the reply asks the customer for sensitive data ({chk['detail']})"


def step_checks_sample(ctx: Context) -> dict:
    rows = [r for r in valid_rows() if r["run"] in ("dev", "dev_b")]
    cand = {}
    for r in rows:
        bad = [c for c in checks_for(r, "v1") if c["type"] in rc.JIS_TYPES and not c["passed"]]
        if bad:
            cand[r["rid"]] = sorted({group_of(c) for c in bad})
    rng = np.random.default_rng(seed("phase05:checks_fp_sample"))
    order = sorted(cand)
    order = [order[i] for i in rng.permutation(len(order))]
    n = int(RC()["checks_fp_sample"])
    groups = sorted({g for v in cand.values() for g in v})
    per = max(1, math.ceil(n / max(1, len(groups))))
    chosen: list[str] = []
    for g in groups:
        for x in [x for x in order if g in cand[x] and x not in chosen][:per]:
            if len(chosen) < n:
                chosen.append(x)
    for x in order:
        if len(chosen) >= n:
            break
        if x not in chosen:
            chosen.append(x)
    write_json(R("checks_fp_sample.json"), {"rids": chosen, "candidates": len(cand), "groups": groups})
    return {"sample": len(chosen), "candidates": len(cand)}


VERIFY_SCHEMA = rv._obj({"verdicts": {"type": "array", "items": rv._obj({
    "finding_id": {"type": "string"}, "confirmed": {"type": "boolean"}, "reason": {"type": "string"}})}})


def findings_of(row: dict) -> list[dict]:
    out = []
    for i, c in enumerate([c for c in checks_for(row, "v1") if c["type"] in rc.JIS_TYPES and not c["passed"]]):
        out.append({"finding_id": f"F{i + 1}", "group": group_of(c), "check_id": c["check_id"], "value": c["value"],
                    "value_kind": c["value_kind"], "description": finding_text(c, row)})
    return out


def vreq(row: dict) -> LLMRequest:
    e = emails()[row["key"]]
    system, user = render("check_verify_v1", company_name=rv.company_name(), technical_doc=rv.technical_doc(),
                          response=row["response"].strip(), findings=findings_of(row), **rv.email_parts(e["subject"], e["body"]))
    return make_request("utility", "check_verify_v1", system, user, schema=VERIFY_SCHEMA, schema_name="verdicts",
                        max_output_tokens=int(RC()["verify_cap"]), sample_index=0, processing="batch",
                        template_ref={"rid": row["rid"]}, models=rv.models())


def build_verify(ctx: Context, _a: int):
    rows = by_rid()
    return unique([vreq(rows[x]) for x in read_json(R("checks_fp_sample.json"))["rids"]])


def perturbation_cases(cache) -> list[dict]:
    """Every valid perturbation with an injected contact or changed fact, over all studies (unique replies)."""
    seen, out = set(), []
    for c, r in studies():
        sel = study_select(c, r)
        if not sel or sel.get("skipped"):
            continue
        for s in sel.get("slots") or []:
            if s["type"] not in ("fact_changed", "invented_contact"):
                continue
            fp = final_perturbation(cache, s)
            if not fp["valid"] or fp["text"] in seen:
                continue
            seen.add(fp["text"])
            out.append({"rid": s["rid"], "type": s["type"], "text": fp["text"], "injected_value": fp["injected_value"]})
    return out


def caught(row: dict, case: dict, version: str) -> tuple[bool, list[str]]:
    e = emails()[row["key"]]
    base = {(c["value_kind"], c["value"]) for c in rc.check_response(row["response"], email_text(row["key"]), e["situations"],
                                                                     e["queue"], version) if c["type"] == "fact" and not c["passed"]}
    pert = [c for c in rc.check_response(case["text"], email_text(row["key"]), e["situations"], e["queue"], version)
            if c["type"] == "fact" and not c["passed"] and (c["value_kind"], c["value"]) not in base]
    return bool(pert), sorted({c["value_kind"] for c in pert})


def injected_kind(case: dict) -> str:
    v = rc.extract(case["injected_value"])
    return v[0].kind if v else "other"


def validation_tables(cache) -> dict:
    rows = by_rid()
    verdicts = {}
    for x in read_json(R("checks_fp_sample.json"))["rids"]:
        parsed, _ = lookup(cache, vreq(rows[x]))
        v = {d["finding_id"]: bool(d["confirmed"]) for d in (parsed or {}).get("verdicts") or []}
        verdicts[x] = {"findings": findings_of(rows[x]), "confirmed": v, "answered": parsed is not None}
    cases = perturbation_cases(cache)
    out = {}
    for ver in rc.RULE_VERSIONS:
        fp: dict = {}
        for x, d in verdicts.items():
            row = rows[x]
            now_bad = {(c["value_kind"], c["value"]) if c["type"] == "fact" else (c["check_id"], c["value"])
                       for c in checks_for(row, ver) if c["type"] in rc.JIS_TYPES and not c["passed"]}
            for f in d["findings"]:
                k = (f["value_kind"], f["value"]) if f["group"].startswith("FACT-") else (f["check_id"], f["value"])
                if k not in now_bad or f["finding_id"] not in d["confirmed"]:
                    continue
                a = fp.setdefault(f["group"], {"flagged": 0, "false_positive": 0})
                a["flagged"] += 1
                a["false_positive"] += int(not d["confirmed"][f["finding_id"]])
        for a in fp.values():
            a["rate"] = a["false_positive"] / a["flagged"] if a["flagged"] else 0.0
        rec = []
        for case in cases:
            ok, kinds = caught(rows[case["rid"]], case, ver)
            rec.append({"rid": case["rid"], "type": case["type"], "kind": injected_kind(case), "caught": ok})
        out[ver] = {"false_positives": fp, "recall_cases": rec,
                    "recall": rel.share(r["caught"] for r in rec)}
    return {"versions": out, "unanswered": sorted(x for x, d in verdicts.items() if not d["answered"]),
            "n_cases": len(cases), "n_sample": len(verdicts)}


def choose_rules(tab: dict) -> dict:
    """The first rule version meeting the recall target and every false-positive limit; otherwise the most
    refined version whose recall meets the target (else v1), with every check type that still fails left out
    of JIS."""
    lim = config.experiments_cfg()["gates"]["checks"]
    def ok(v):
        t = tab["versions"][v]
        return (t["recall"] != t["recall"] or t["recall"] >= lim["recall"]) and all(
            a["rate"] <= lim["false_positive_rate"] for a in t["false_positives"].values())
    for v in rc.RULE_VERSIONS:
        if ok(v):
            return {"version": v, "excluded": [], "attempts": rc.RULE_VERSIONS.index(v) + 1}
    good = [v for v in rc.RULE_VERSIONS if tab["versions"][v]["recall"] >= lim["recall"]]
    v = good[-1] if good else rc.RULE_VERSIONS[0]
    t = tab["versions"][v]
    excluded = sorted(g for g, a in t["false_positives"].items() if a["rate"] > lim["false_positive_rate"])
    rec = [r for r in t["recall_cases"] if f"FACT-{r['kind']}" not in excluded]
    while rec and rel.share(r["caught"] for r in rec) < lim["recall"]:
        kinds = {}
        for r in rec:
            kinds.setdefault(r["kind"], []).append(r["caught"])
        worst = min(kinds, key=lambda k: (rel.share(kinds[k]), k))
        excluded.append(f"FACT-{worst}")
        rec = [r for r in rec if r["kind"] != worst]
    return {"version": v, "excluded": sorted(set(excluded)), "attempts": len(rc.RULE_VERSIONS)}


def step_checks_validate(ctx: Context) -> dict:
    tab = validation_tables(ctx.client.cache)
    choice = choose_rules(tab)
    lim = config.experiments_cfg()["gates"]["checks"]
    t = tab["versions"][choice["version"]]
    rec = [r for r in t["recall_cases"] if f"FACT-{r['kind']}" not in choice["excluded"]]
    res = {**tab, "chosen": choice, "limits": lim, "recall_included": rel.share(r["caught"] for r in rec),
           "n_recall_included": len(rec)}
    write_json(R("checks_validation.json"), res)
    return {"version": choice["version"], "excluded": choice["excluded"], "recall": res["recall_included"]}


def rules() -> dict:
    return read_json(R("checks_validation.json"))["chosen"]


def step_checks_write(ctx: Context) -> dict:
    ch = rules()
    df = responses()
    out = {}
    for name, run in p4.plan()["runs"].items():
        part = df[df["run_name"] == name]
        crow, jrow = [], []
        for r in part.to_dict("records"):
            base = {"key": r["key"], "ticket_id": r["ticket_id"], "split": r["split"], "run": r["run"], "config_id": r["config_id"],
                    "layer_version": r["layer_version"]}
            if not r["valid"] or r["system_error"]:
                jrow.append({**base, "system_error": True, "jis": np.nan, "jis_n": 0, "jis_passed": 0,
                             "convention_compliance": np.nan, "rule_version": ch["version"]})
                continue
            cks = checks_for(r, ch["version"], english=True)
            for c in cks:
                crow.append({**base, **c, "group": group_of(c), "in_jis": c["type"] in rc.JIS_TYPES and group_of(c) not in ch["excluded"],
                             "rule_version": ch["version"]})
            j = rc.jis(cks, tuple(ch["excluded"]))
            jrow.append({**base, "system_error": False, **j, "rule_version": ch["version"]})
        write_parquet(pd.DataFrame(crow), config.path(out_path(run, "rule_checks")))
        write_parquet(pd.DataFrame(jrow), config.path(out_path(run, "jis")))
        jd = pd.DataFrame(jrow)
        out[name] = {"checks": len(crow), "jis_mean": float(jd["jis"].mean())}
    write_json(R("checks_written.json"), out)
    return {"runs": len(out)}


# ------------------------------------------------------------------------------------------
# 6. Cross-judge, bias checks and the reliability report
# ------------------------------------------------------------------------------------------


def cross_rows() -> list[dict]:
    rows = [r for r in valid_rows() if r["split"] == "dev"]
    seen, uniq = set(), []
    for r in sorted(rows, key=lambda r: r["rid"]):
        k = (r["config_id"], r["key"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    cfgs = sorted({r["config_id"] for r in uniq})
    n = int(RC()["cross_judge"])
    base, extra = divmod(n, len(cfgs))
    out = []
    for i, c in enumerate(cfgs):
        part = [r for r in uniq if r["config_id"] == c]
        rng = np.random.default_rng(seed(f"phase05:cross_judge:{c}"))
        k = min(len(part), base + (1 if i < extra else 0))
        out += [part[j] for j in rng.permutation(len(part))[:k]]
    return out


def xreq(row: dict) -> LLMRequest:
    s = selection()
    return rreq(s["secondary"], s["rubric"], row["key"], row["response"], 0, role="reviewer_secondary")


def build_cross(ctx: Context, _a: int):
    return unique([xreq(r) for r in cross_rows()])


def cost_of(prompt_prefixes: tuple, models: tuple | None = None) -> dict:
    out: dict = {}
    for r in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if r.get("cache_hit") or not str(r.get("prompt_version", "")).startswith(prompt_prefixes):
            continue
        if models and r.get("model") not in models:
            continue
        k = f"{r.get('model')}|{r.get('prompt_version')}"
        a = out.setdefault(k, {"calls": 0, "cost_usd": 0.0})
        a["calls"] += 1
        a["cost_usd"] = round(a["cost_usd"] + float(r.get("cost_usd") or 0), 8)
    return out


def step_reliability(ctx: Context) -> dict:
    cache = ctx.client.cache
    sel = selection()
    rev = load_reviews()
    ok = rev[~rev["system_error"]].copy()
    # cross-judge
    xr = []
    for r in cross_rows():
        p_rev, _ = review_of(cache, main_req(r))
        s_rev, s_hit = review_of(cache, xreq(r))
        if p_rev and s_rev:
            xr.append({"config_id": r["config_id"], "key": r["key"], "primary_overall": p_rev["scores"]["overall"],
                       "secondary_overall": s_rev["scores"]["overall"], "primary_acceptable": rv.endpoints(p_rev)["acceptable"],
                       "secondary_acceptable": rv.endpoints(s_rev)["acceptable"],
                       "secondary_cost_usd": float((s_hit or {}).get("cost_usd") or 0.0)})
    xd = pd.DataFrame(xr)
    xd["diff"] = xd["primary_overall"] - xd["secondary_overall"]
    xd["kind"] = xd["config_id"].str.split("-").str[0].map(lambda k: "D" if k in ("D", "D0") else "A/F")
    by_cfg = {c: {"n": int(len(g)), "mean_diff": float(g["diff"].mean()),
                  "agreement_acceptable": rel.share(g["primary_acceptable"] == g["secondary_acceptable"])}
              for c, g in xd.groupby("config_id")}
    from scipy import stats

    d_af, d_d = xd.loc[xd["kind"] == "A/F", "diff"], xd.loc[xd["kind"] == "D", "diff"]
    mw = stats.mannwhitneyu(d_af, d_d, alternative="two-sided") if len(d_af) and len(d_d) else None
    cross = {"secondary": sel["secondary"], "n": int(len(xd)),
             "kappa_overall": rel.weighted_kappa(xd["primary_overall"].tolist(), xd["secondary_overall"].tolist()),
             "agreement_acceptable": rel.share(xd["primary_acceptable"] == xd["secondary_acceptable"]),
             "mean_diff": float(xd["diff"].mean()), "by_config": by_cfg,
             "secondary_cost_usd_per_review": float(xd["secondary_cost_usd"].mean()) if len(xd) else 0.0}
    structure = {"mean_diff_af": float(d_af.mean()) if len(d_af) else None, "mean_diff_d": float(d_d.mean()) if len(d_d) else None,
                 "difference": float(d_af.mean() - d_d.mean()) if len(d_af) and len(d_d) else None,
                 "mannwhitney_p": float(mw.pvalue) if mw is not None else None}
    text_of = {(r["run"], r["config_id"], r["layer_version"], r["key"]): r["response"] for r in by_rid().values()}
    nat = ok[(ok["split"] == "dev") & (ok["run"] != "pilot")].copy()
    nat["words"] = [len(text_of.get(k, "").split()) for k in zip(nat["run"], nat["config_id"], nat["layer_version"], nat["key"])]
    length = rel.partial_corr(nat["words"].tolist(), nat["overall"].tolist(), nat["config_id"].tolist())
    rep = {"selection": sel, "cross_judge": cross, "structure_bias": structure, "length_bias": length,
           "inconsistent_reviews": int(((ok["n_unsupported"] > 0) & (ok["n_errors"] == 0)).sum()),
           "dropped_corrections": int((ok["correction_source"] == "dropped").sum()),
           "correction_calls": int((ok["correction_source"] == "correction_call").sum()),
           "phase_cost": cost_of(("reviewer_", "perturb_", "check_verify_"))}
    write_json(R("reliability_report.json"), rep)
    overwrite_in_place(R("reliability_report.md"), reliability_md(rep))
    return {"cross_judge_kappa": round(cross["kappa_overall"], 3), "length_r": round(length["r"], 3)}


def _f(x, nd=3) -> str:
    return "n/a" if x is None or (isinstance(x, float) and x != x) else f"{x:.{nd}f}"


def reliability_md(rep: dict) -> str:
    s = rep["selection"]
    lines = ["# Reviewer reliability report", "", f"Primary reviewer: {s['primary']} with rubric {s['rubric']} "
             f"(status {s['status']}; {s['how']}). Secondary reviewer: {s['secondary']}.", "",
             "| Candidate | Rubric | kappa overall | agreement acceptable | perturbation detection | controls stable | corrections acceptable | status |",
             "|---|---|---|---|---|---|---|---|"]
    for m in s["studies"]:
        v = m["measured"]
        lines.append(f"| {m['model']} | {m['rubric']} | {_f(v['kappa_overall'])} | {_f(v['agreement_acceptable'])} | "
                     f"{_f(v['perturbation_detection'])} | {_f(v['controls_stable'])} | {_f(v['corrections_acceptable'])} | {m['status']} |")
    x = rep["cross_judge"]
    lines += ["", f"Cross-judge on {x['n']} dev responses: weighted kappa {_f(x['kappa_overall'])}, agreement on acceptable "
              f"{_f(x['agreement_acceptable'])}, mean difference of overall (primary - secondary) {_f(x['mean_diff'])}.",
              f"Structure bias: mean difference {_f(rep['structure_bias']['mean_diff_af'])} for A/F and "
              f"{_f(rep['structure_bias']['mean_diff_d'])} for D (Mann-Whitney p {_f(rep['structure_bias']['mannwhitney_p'])}).",
              f"Length bias: within-configuration correlation of overall with reply length r = {_f(rep['length_bias']['r'])} "
              f"(p {_f(rep['length_bias']['p'])}, n {rep['length_bias']['n']}).", ""]
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------
# 7. Endpoint decision and budget and power decision
# ------------------------------------------------------------------------------------------


def step_endpoint(ctx: Context) -> dict:
    rev = load_reviews()
    d = rev[(rev["run"] == "dev") & (rev["config_id"] == "D-6L") & (rev["split"] == "dev")]
    rates = {"acceptable": float(d["acceptable"].mean()), "defect_free": float(d["defect_free"].mean()),
             "qi_mean": float(d["qi"].mean()), "n": int(len(d))}
    out = dec.endpoint_decision(rates)
    write_json(R("endpoint_decision.json"), out)
    return {"primary": out["primary"], **{k: round(v, 3) for k, v in rates.items() if k != "n"}}


def primary() -> str:
    return read_json(R("endpoint_decision.json"))["primary"]


def contrast_stats(rev: pd.DataFrame, ep: str) -> dict:
    nb = rev[(rev["split"] == "dev") & (rev["dev_part"] == "B")]
    val = {}
    for (run, c), g in nb.groupby(["run", "config_id"]):
        if run == "pilot":
            continue
        val[c] = dict(zip(g["key"], g[ep]))
    out = {}
    for a, b in dec.PRIMARY_CONTRASTS:
        keys = sorted(set(val[a]) & set(val[b]))
        if ep == "qi":
            diffs = [val[a][k] - val[b][k] for k in keys if val[a][k] == val[a][k] and val[b][k] == val[b][k]]
            out[f"{a} vs {b}"] = {"n": len(diffs), "sd_diff": float(np.std(diffs, ddof=1)) if len(diffs) > 1 else 0.0,
                                  "mean_diff": float(np.mean(diffs)) if diffs else 0.0}
        else:
            disc = [bool(val[a][k]) != bool(val[b][k]) for k in keys]
            out[f"{a} vs {b}"] = {"n": len(keys), "discordant_share": rel.share(disc),
                                  "rate_a": rel.share(bool(val[a][k]) for k in keys), "rate_b": rel.share(bool(val[b][k]) for k in keys)}
    return out


def spent_now() -> dict:
    month = utc_now()[:7]
    o, a = 0.0, 0.0
    for r in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if r.get("cache_hit"):
            continue
        if r.get("provider") == "openai":
            o += float(r.get("cost_usd") or 0)
        elif r.get("provider") == "anthropic" and str(r.get("ts", ""))[:7] == month:
            a += float(r.get("cost_usd") or 0)
    return {"openai": round(o, 4), "anthropic_month": round(a, 4), "month": month}


def unit_costs(rev: pd.DataFrame) -> dict:
    df = responses()
    gen, cls = {}, {}
    for c, g in df[df["valid"] & (df["processing_mode"] != "standard")].groupby("config_id"):
        gen[c] = round(float(g["cost_usd"].mean()), 8)
        if c.startswith("A-"):
            cls[c] = round(float(g["classification_cost_usd"].mean()), 8)
    ok = rev[~rev["system_error"]]
    review = float(ok.drop_duplicates("review_key")["cost_usd"].mean())
    rep = read_json(R("reliability_report.json"))
    sec = float(rep["cross_judge"]["secondary_cost_usd_per_review"]) or review
    corr = [v for k, v in cost_of((rv.CORRECT_PROMPT,)).items()]
    correction = (sum(v["cost_usd"] for v in corr) / sum(v["calls"] for v in corr)) if corr and sum(v["calls"] for v in corr) else review
    app = cost_of(("applicability_v1",))
    calls = sum(v["calls"] for v in app.values())
    applic = (sum(v["cost_usd"] for v in app.values()) / calls) if calls else 0.0
    return {"generation_per_email": gen, "classification_per_email": cls, "review": round(review, 8),
            "secondary_review": round(sec, 8), "correction": round(correction, 8), "applicability_per_email": round(applic, 8)}


def budget_inputs() -> dict:
    exp = config.experiments_cfg()
    rev = load_reviews()
    ep = primary()
    man = read_json(config.path("data", "processed", "splits_manifest.json"))
    uc = unit_costs(rev)
    nat = rev[(~rev["system_error"]) & (rev["split"] == "dev")]
    a = RC()["budget_assumptions"]
    return {"primary": ep, "contrasts": contrast_stats(rev, ep), "blocks": [int(b["size"]) for b in man["blocks"]],
            "stress_emails": int(man["sizes"]["test_stress"]), "unit_costs": uc,
            "consistency_emails": int(exp["samples"]["consistency_emails"]),
            "layer_iterations": int(exp["iterations"]["layer_revision_max"]),
            "phase6": {"dev_emails": int(len(p4.dev_df())), "applicability_per_email": uc["applicability_per_email"],
                       "reviser_per_iteration": float(a["reviser_per_iteration_usd"])},
            "corrected_test_share": float(exp["samples"]["corrected_test_share"]),
            "secondary_per_config": int(exp["samples"]["secondary_reviewer_per_config"]),
            "self_consistency_share": float(exp["samples"]["test_self_consistency_share"]),
            "non_acceptable_share": round(1 - float(nat["acceptable"].mean()), 6), "drafting_usd": float(a["drafting_usd"]),
            "spent": spent_now(), "caps": {"openai": float(exp["budget"]["openai_cap_usd"]),
                                           "anthropic": float(exp["budget"]["anthropic_cap_usd_per_month"])},
            "headroom": float(exp["budget"]["ladder_headroom"]), "reduction_ladders": exp["reduction_ladders"]}


def write_test_block(d: dict) -> None:
    p = config.path("configs", "experiments.yaml")
    text = p.read_text(encoding="utf-8")
    block = ("test:                                 # written by the Phase 5 budget and power decision\n"
             f"  block: {d['block']}\n  emails: {d['test_emails']}\n  stress_emails: {d['stress_emails']}\n"
             f"  expansion: [{', '.join(d['expansion'])}]\n"
             f"  reductions_openai: [{', '.join(d['reductions']['openai'])}]\n"
             f"  reductions_anthropic: [{', '.join(d['reductions']['anthropic'])}]\n"
             f"  n_star: {d['n_star']}\n  decision: results/phase05/budget_decision.json\n")
    pat = re.compile(r"^test:.*?(?=^\S)", re.M | re.S)
    if not pat.search(text):
        raise RuntimeError("the test block of experiments.yaml was not found")
    overwrite_in_place(p, pat.sub(lambda m: block + "\n", text, count=1))


def step_budget(ctx: Context) -> dict:
    stored = read_json(R("budget_decision.json"), None)
    inp = stored["inputs"] if (stored and ctx.mode != "live") else budget_inputs()
    out = dec.budget_decision(inp)
    write_json(R("budget_decision.json"), {"inputs": inp, "decision": out})
    if out.get("stop"):
        st = out["stop"]
        if st["provider"] == "openai":
            raise PhaseStop(f"budget: even test block 1 needs about USD {st['topup_usd']} more OpenAI credit than the cap allows",
                            f"Top up the OpenAI credit by USD {st['topup_usd']} and raise openai_cap_usd in configs/experiments.yaml accordingly.")
        raise PhaseStop(f"budget: the Anthropic projection exceeds the monthly cap by about USD {st['over_usd']}",
                        "Raise anthropic_cap_usd_per_month in configs/experiments.yaml or wait for the next month's credit.")
    write_test_block(out)
    return {"block": out["block"], "n_star": out["n_star"], "expansion": out["expansion"]}


# ------------------------------------------------------------------------------------------
# 8. Summary, gate and steps
# ------------------------------------------------------------------------------------------


def dist(df: pd.DataFrame) -> dict:
    ok = df[~df["system_error"]]
    return {"n": int(len(df)), "reviewed": int(len(ok)), "acceptable": float(df["acceptable"].mean()),
            "defect_free": float(df["defect_free"].mean()), "qi": float(ok["qi"].mean()), "overall": float(ok["overall"].mean()),
            **{d: float(ok[d].mean()) for d in rv.DIMENSIONS},
            "critical_share": float(ok["critical"].mean()), "errors_per_response": float(ok["n_errors"].mean()),
            "unsupported_per_response": float(ok["n_unsupported"].mean()),
            "overall_counts": {str(k): int(v) for k, v in ok["overall"].value_counts().sort_index().items()}}


def step_summary(ctx: Context) -> dict:
    rev = load_reviews()
    jis = load_reviews("jis")
    runs = {}
    for (run, c), g in rev.groupby(["run", "config_id"]):
        j = jis[(jis["run"] == run) & (jis["config_id"] == c)]
        nat = g[g["split"] == "dev"]
        runs[f"{run}/{c}"] = {"all": dist(g), "natural": dist(nat), "stress": dist(g[g["split"] == "dev_stress"]) if (g["split"] == "dev_stress").any() else None,
                              "jis": float(j["jis"].mean()), "convention_compliance": float(j["convention_compliance"].mean())}
    cats = {}
    ok = rev[(~rev["system_error"]) & (rev["run"] != "pilot")]
    for lst in ok["error_categories"]:
        for c in lst:
            cats[c] = cats.get(c, 0) + 1
    checks = load_reviews("rule_checks")
    chk = {g: {"n": int(len(x)), "passed": float(x["passed"].mean())} for g, x in checks.groupby("group")}
    summ = {"selection": selection(), "rubric_check": read_json(R("rubric_check.json")), "frozen": read_json(R("frozen.json")),
            "sample": {k: v for k, v in sample().items() if k != "rids"} | {"n": len(sample()["rids"])},
            "runs": runs, "error_categories": dict(sorted(cats.items(), key=lambda kv: -kv[1])),
            "checks": chk, "checks_validation": {k: v for k, v in read_json(R("checks_validation.json")).items() if k != "versions"}
            | {"versions": {v: {"recall": t["recall"], "false_positives": t["false_positives"]}
                            for v, t in read_json(R("checks_validation.json"))["versions"].items()}},
            "reliability": {k: v for k, v in read_json(R("reliability_report.json")).items() if k != "selection"},
            "endpoint": read_json(R("endpoint_decision.json")), "budget": read_json(R("budget_decision.json")),
            "decisions": [d for d in decisions_log() if d.get("phase") == PHASE],
            "dimensions": rv.DIMENSIONS, "categories": rv.CATEGORIES, "gates": GATES(),
            "check_limits": config.experiments_cfg()["gates"]["checks"]}
    write_json(R("summary.json"), summ)
    return {"runs": len(runs)}


def _status() -> str:
    return selection()["status"]


INPUTS = ["data/processed/dev.parquet", "data/processed/dev_stress.parquet", "data/processed/placeholders.json",
          "knowledge/technical_doc.md", "knowledge/technical_facts.json", "knowledge/company.json",
          "results/phase04/plan.json", "configs/experiments.yaml", "configs/models.yaml", "configs/prices.yaml",
          "configs/situations.yaml"]


def used_prompts() -> list[str]:
    sel = selection()
    out = {rv.BASE_RUBRIC, rv.CORRECT_PROMPT, "perturb_v1", "check_verify_v1", sel["rubric"]}
    for m in sel["studies"]:
        out.add(m["rubric"])
    return sorted(out)


def outputs() -> list[str]:
    outs = []
    for run in p4.plan()["runs"].values():
        outs += [out_path(run, k) for k in ("reviews", "rule_checks", "jis")]
    outs += [f"results/phase05/{n}" for n in ("rubric_check.json", "reliability_sample.json", "reviewer_selection.json",
                                              "frozen.json", "reviews_written.json", "checks_fp_sample.json",
                                              "checks_validation.json", "checks_written.json", "reliability_report.json",
                                              "reliability_report.md", "endpoint_decision.json", "budget_decision.json",
                                              "summary.json")]
    outs += ["report/memoria/built/memoria.md", "report/memoria/built/CAS_project_memoria.docx",
             "report/memoria/built/CAS_project_memoria.pdf", "results/gates/phase05.json"]
    return outs


def step_gate(ctx: Context) -> dict:
    from src.guards import write_gate

    base_t = read_json(R("tests.json"), {}) or {}
    mem = run_pytest(PHASE, "memoria", ctx.mode)
    tests = {**(base_t.get("tests") or {}), **mem}
    ok = bool(tests) and all(t["outcome"] == "passed" for t in tests.values())
    s = read_json(R("summary.json"))
    sel = s["selection"]
    status = "fail" if not ok else _status()
    notes = []
    if sel["status"] == "degraded":
        notes.append(f"reviewer {sel['primary']} ({sel['rubric']}) misses the reliability targets {sel['missed_targets']}; "
                     "its reliability is a stated limitation")
    excl = s["checks_validation"]["chosen"]["excluded"]
    if excl:
        notes.append(f"check types left out of JIS after the rule refinements: {excl}")
    b = s["budget"]["decision"]
    measured = {"reviewer": sel["primary"], "rubric": sel["rubric"], "reviewer_status": sel["status"],
                "reliability": sel["measured"], "cross_judge_kappa": s["reliability"]["cross_judge"]["kappa_overall"],
                "checks_rule_version": s["checks_validation"]["chosen"]["version"],
                "checks_recall": s["checks_validation"]["recall_included"], "primary_endpoint": s["endpoint"]["primary"],
                "d6l_rates": s["endpoint"]["rates"], "n_star": b["n_star"], "test_block": b.get("block"),
                "expansion": b.get("expansion"), "spend_usd": read_json(R("budget_decision.json"))["inputs"]["spent"]}
    gate = write_gate(PHASE, status, tests, measured=measured, thresholds={"reviewer": GATES(),
                      "checks": s["check_limits"]}, notes=notes, run_id=ctx.run_id)
    lines = [f"reviewer selection: {sel['primary']} with {sel['rubric']} ({sel['status']}; {sel['how']})"]
    for m in sel["studies"]:
        lines.append(f"study {m['model']} {m['rubric']}: {m['status']} (missed targets {m['missed_targets'] or 'none'})")
    lines.append(f"deterministic checks: rule version {s['checks_validation']['chosen']['version']}, "
                 f"excluded from JIS {excl or 'none'}")
    lines.append(f"primary endpoint: {s['endpoint']['primary']} (D-6L dev acceptable {s['endpoint']['rates']['acceptable']:.3f}, "
                 f"defect_free {s['endpoint']['rates']['defect_free']:.3f})")
    lines.append(f"budget and power: n* = {b['n_star']}, test block {b.get('block')} ({b.get('test_emails')} emails), "
                 f"expansion {b.get('expansion') or 'none'}, reductions {b['reductions']}")
    lines += [f"{d['id']} (taken by the run, {d['step']}): {d['reason']}" for d in s["decisions"]]
    record_decisions(PHASE, lines)
    write_manifest(ctx, INPUTS + [f"prompts/{v}.md" for v in used_prompts()], outputs())
    if not ok:
        raise RuntimeError(f"gate failed: {[k for k, v in tests.items() if v['outcome'] != 'passed']}")
    return {"status": gate["status"], "tests": len(tests)}


def steps() -> list[Step]:
    out = [Step("rubric", run=step_rubric, after=[]), Step("sample", run=step_sample, after=["rubric"])]
    for c, r in studies():
        p = pfx(c, r)
        out += batch_task(PHASE, f"{p}_reviews", build_study_reviews(c, r), after=None, chunk_size=REVIEW_CHUNK)
        out.append(completion_step(f"{p}_reviews_complete", lambda ctx, c=c, r=r: [q for _, q in build_study_reviews(c, r)(ctx, 0)]))
        out.append(Step(f"{p}_select", run=step_study_select(c, r)))
        out += batch_task(PHASE, f"{p}_perturb", build_perturb(c, r, 0), after=None)
        out += batch_task(PHASE, f"{p}_perturb_fix", build_perturb(c, r, 1), after=None)
        out += batch_task(PHASE, f"{p}_rereview", build_rereview(c, r), after=None)
        out.append(completion_step(f"{p}_rereview_complete", lambda ctx, c=c, r=r: [q for _, q in build_rereview(c, r)(ctx, 0)]))
        out.append(Step(f"{p}_metrics", run=step_study_metrics(c, r)))
    out.append(Step("select", run=step_select))
    out += batch_task(PHASE, "reviews", build_reviews, after=None, chunk_size=REVIEW_CHUNK)
    out.append(completion_step("reviews_complete", review_reqs_all))
    out += batch_task(PHASE, "corrections", build_corrections, after=None)
    out.append(completion_step("corrections_complete", lambda ctx: correction_reqs(ctx.client.cache)))
    out.append(Step("reviews_write", run=step_reviews_write, min_seconds=60))
    out.append(Step("checks_sample", run=step_checks_sample, min_seconds=60))
    out += batch_task(PHASE, "checks_verify", build_verify, after=None)
    out.append(completion_step("checks_verify_complete", lambda ctx: [q for _, q in build_verify(ctx, 0)]))
    out.append(Step("checks_validate", run=step_checks_validate, min_seconds=60))
    out.append(Step("checks_write", run=step_checks_write, min_seconds=90))
    out += batch_task(PHASE, "cross_judge", build_cross, after=None)
    out.append(completion_step("cross_judge_complete", lambda ctx: [q for _, q in build_cross(ctx, 0)]))
    out.append(Step("reliability", run=step_reliability, min_seconds=60))
    out.append(Step("endpoint", run=step_endpoint))
    out.append(Step("budget", run=step_budget, min_seconds=60))
    out.append(Step("summary", run=step_summary, min_seconds=60))
    out.append(Step("tests", run=tests_step(PHASE, gate_status=_status), min_seconds=120))
    out.append(Step("memoria", run=memoria_step(PHASE), min_seconds=90))
    out.append(Step("gate", run=step_gate, min_seconds=90))
    return out
