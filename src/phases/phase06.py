"""Phase 6 - Structured layer revision loop (development set only) and the pre-registered analysis plan.

Each iteration k (at most K, from the budget decision) revises the current layer version v_k into v_{k+1}:

1. error analysis on dev-A: the reviewer's errors for A-6L at v_k (and F-6L at v1 in the first iteration)
   are clustered (error category x situation, then tag and query type) and attributed to a cause
   (classification, layer, generation or a documentation gap) with the applicability labels;
2. the reviser agent (utility model, prompt `reviser_vN`) proposes at most 15 changes, each linked to an
   error cluster;
3. the changes are applied one by one; a change that breaks a rule (count, token budget, values outside
   the fact catalogue, an 8-word sequence of a dev email or of the reviewer's rubric) is rejected, then the
   changed items pass the traceability and consistency checks of Phase 2 and the applicability labeller
   (each new or changed item must apply to at least 3 dev-A emails); a change that fails is dropped on its
   own. When no change survives, the reviser is asked once more with the rejection reasons;
4. A-6L answers every dev email with v_{k+1} (Phase 4 pipeline; a request whose prompt equals the previous
   version's is served from the cache) and the Phase 5 reviewer and checks score the replies;
5. the stopping rule accepts or rejects v_{k+1}; the loop stops at the first rejected version.

The final version is the accepted version with the best dev-B primary endpoint (v1 if none is accepted).
The phase then checks whether classification-caused errors call for a routing adjustment, collects the
evolution data, writes `knowledge/final.json`, the changelog and `configs/analysis_plan.yaml`
(pre-registration, before any test access), and ends with the tests, the memoria and the gate.

The technical document never changes, the reviewer never sees the layer, and the test pool is never read.
"""
from __future__ import annotations

import io
import json
import time
from collections import Counter
from functools import lru_cache

import numpy as np
import pandas as pd

from src import config
from src.data import prepare
from src.evaluate import reviewer as rv
from src.evaluate import rule_checks as rc
from src.generate import generator as gen
from src.io_safe import overwrite_in_place, read_json, read_jsonl, write_json
from src.knowledge import document as tdoc
from src.knowledge import layer as lay
from src.knowledge import revision as rev
from src.llm import (BadRequest, BudgetExceeded, FlexUnavailable, ModelUnavailable, ReplayMiss, StopError,
                     make_request)
from src.phases import phase02 as p2
from src.phases import phase04 as p4
from src.phases import phase05 as p5
from src.phases.batching import _make_step, _stop, batch_task, load_results, work_dir
from src.phases.common import memoria_step, record_decisions, results_dir, run_pytest, tests_step, write_manifest
from src.prompts import render
from src.runner import Context, Step, StepPartial, utc_now

PHASE = 6
REVISER = "reviser_v1"
SITS = ["urgent", "other_department", "aggressive_tone"]


def R(name: str):
    return results_dir(PHASE) / name


def W(name: str):
    return work_dir(PHASE) / name


def IT(k: int, name: str):
    d = R(f"iteration_{k}")
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def K(name: str):
    return config.path("knowledge", name)


@lru_cache(maxsize=1)
def RV() -> dict:
    return config.experiments_cfg()["revision"]


@lru_cache(maxsize=1)
def LC() -> dict:
    return config.experiments_cfg()["knowledge"]["layer"]


def CFG() -> str:
    return RV()["config"]


def REF() -> str:
    return RV()["reference_config"]


def write_parquet(df: pd.DataFrame, p) -> None:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    overwrite_in_place(p, buf.getvalue())


def seed(name: str) -> int:
    return prepare.derived_seed(f"phase06_{name}")


# ------------------------------------------------------------------------------------------
# Knowledge
# ------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def taxonomy() -> list[dict]:
    return read_json(config.path("data", "processed", "taxonomy.json"))["themes"]


@lru_cache(maxsize=1)
def sit_codes() -> dict:
    sc = config.load_yaml("situations.yaml")["situations"]
    return {s: sc[s]["code"] for s in SITS}


def keys() -> list[str]:
    return lay.section_keys(taxonomy(), SITS)


def codes() -> dict:
    out = {f"tag:{t['tag_id']}": t["code"] for t in taxonomy()}
    out.update({f"situation:{s}": c for s, c in sit_codes().items()})
    return out


def qtype() -> dict:
    return {t["tag_id"]: t["query_type"] for t in taxonomy()}


def budget() -> dict:
    return lay.budget_limits(LC(), len(taxonomy()), len(SITS))


@lru_cache(maxsize=1)
def td_text() -> str:
    return K("technical_doc.md").read_text(encoding="utf-8")


def td_ids() -> list[str]:
    return list(tdoc.split_sections(td_text()))


def catalogue() -> tuple[list[str], set[str]]:
    vals = [tdoc.norm_value(f["value"]) for f in read_json(K("technical_facts.json"))["facts"]]
    return vals, set(vals)


def layer(version: str) -> dict:
    return read_json(K(f"response_layer_{version}.json"))


def index_file(version: str) -> str:
    return "layer_index.json" if version == "v1" else f"layer_index_{version}.json"


def index(version: str) -> dict:
    return read_json(K(index_file(version)))


def appl_file(version: str) -> str:
    return f"applicability_dev_{version}.parquet"


def appl_frame(version: str) -> pd.DataFrame:
    return pd.read_parquet(K(appl_file(version)))


def appl_map(version: str) -> dict:
    df = appl_frame(version)
    return {k: list(v) for k, v in zip(df["key"], df["applicable_item_ids"])}


def layer_tokens(items: list[dict]) -> dict:
    return lay.section_tokens(items, taxonomy(), sit_codes(), keys())


def layer_text(doc: dict) -> str:
    return lay.render_layer(doc, taxonomy(), sit_codes(), keys())


@lru_cache(maxsize=1)
def dev_ngrams() -> set:
    out: set = set()
    for r in p4.dev_df().to_dict("records"):
        out |= rev.ngrams(f"{r['subject']}\n{r['body']}")
    return out


@lru_cache(maxsize=1)
def rubric_ngrams() -> set:
    sel = read_json(config.path("results", "phase05", "reviewer_selection.json"))
    out: set = set()
    for v in sorted({sel["rubric"], rv.BASE_RUBRIC, *[m["rubric"] for m in sel["studies"]]}):
        out |= rev.ngrams(rv.rubric_text(v).split("# Company documentation", 1)[0])
    return out


def change_env(cluster_ids: list[str]) -> dict:
    return {"keys": keys(), "codes": codes(), "taxonomy": taxonomy(), "sit_codes": sit_codes(), "lc": LC(),
            "budget": budget(), "catalogue": catalogue(), "td_ids": td_ids(), "cluster_ids": cluster_ids,
            "changes_max": int(RV()["changes_max"]), "email_ngrams": dev_ngrams(), "rubric_ngrams": rubric_ngrams()}


# ------------------------------------------------------------------------------------------
# Iterations and versions
# ------------------------------------------------------------------------------------------


def iterations() -> int:
    exp = config.experiments_cfg()
    n = int(exp["iterations"]["layer_revision_max"])
    if "layer_iterations_3_to_2" in ((exp.get("test") or {}).get("reductions_openai") or []):
        n = min(n, 2)
    return n


def base(k: int) -> str:
    return f"v{k}"


def new(k: int) -> str:
    return f"v{k + 1}"


def decision(k: int) -> dict | None:
    return read_json(IT(k, "decision.json"), None)


def active(k: int) -> bool:
    if k > iterations():
        return False
    if k == 1:
        return True
    d = decision(k - 1)
    return bool(d and d.get("accepted"))


def changes_rec(k: int) -> dict | None:
    return read_json(IT(k, "changes.json"), None)


def has_version(k: int) -> bool:
    c = changes_rec(k)
    return bool(active(k) and c and c.get("version"))


def evaluated_versions() -> list[str]:
    return [new(k) for k in range(1, iterations() + 1) if has_version(k)]


def path_of(cfg: str, version: str, kind: str) -> str:
    if kind == "responses":
        return f"results/phase04/dev/{cfg}/{version}/responses.parquet" if version == "v1" else \
            f"results/phase06/dev/{cfg}/{version}/responses.parquet"
    return f"results/phase05/dev/{cfg}/{version}/{kind}.parquet" if version == "v1" else \
        f"results/phase06/dev/{cfg}/{version}/{kind}.parquet"


def read(cfg: str, version: str, kind: str) -> pd.DataFrame:
    return pd.read_parquet(config.path(path_of(cfg, version, kind)))


@lru_cache(maxsize=1)
def emails() -> dict:
    return {r["key"]: r for r in p4.dev_df().to_dict("records")}


def email_full(key: str) -> str:
    r = emails()[key]
    return f"Subject: {r['subject']}\n\n{r['body']}".strip()


def tags() -> dict:
    return {t["tag_id"]: t for t in taxonomy()}


# ------------------------------------------------------------------------------------------
# 1. Error analysis
# ------------------------------------------------------------------------------------------


def units_for(cfg: str, version: str) -> list[dict]:
    revw = read(cfg, version, "reviews")
    resp = read(cfg, version, "responses").set_index("key")
    whole = gen.kind_of(p4.cfgs()[cfg]) == "full"
    rows = []
    for r in revw[(revw["dev_part"] == "A") & (~revw["system_error"])].to_dict("records"):
        e = emails()[r["key"]]
        rows.append({"key": r["key"], "config_id": cfg, "layer_version": version, "errors": json.loads(r["errors"]),
                     "situations": list(e["situations"]), "tags_gold": list(e["tags_gold"]),
                     "delivered": list(resp.loc[r["key"], "routed_items"]), "whole_layer": whole})
    return rev.error_units(rows, appl_map(version), qtype())


def error_configs(k: int) -> list[tuple[str, str]]:
    return [(CFG(), base(k))] + ([(REF(), "v1")] if k == 1 else [])


def step_errors(k: int):
    def run(ctx: Context) -> dict:
        if not active(k):
            write_json(IT(k, "errors.json"), {"iteration": k, "active": False})
            return {"active": False}
        units = []
        for cfg, v in error_configs(k):
            units += units_for(cfg, v)
        cl = rev.clusters(units, qtype(), int(RV()["cluster_min_emails"]))
        top = [c["cluster_id"] for c in cl[:int(RV()["top_clusters"])]]
        gaps = [{"key": u["key"], "config_id": u["config_id"], "category": u["category"], "evidence": u["evidence"]}
                for u in units if u["cause"] == "document"]
        out = {"iteration": k, "active": True, "base_version": base(k), "configs": [list(x) for x in error_configs(k)],
               "dev_a_emails": int(sum(1 for e in emails().values() if e["dev_part"] == "A")),
               "n_units": len(units), "categories": dict(sorted(Counter(u["category"] for u in units).items())),
               "attribution": rev.attribution_table(units), "clusters": cl, "top": top, "document_gaps": gaps,
               "rule": {"min_emails": int(RV()["cluster_min_emails"]), "top_clusters": int(RV()["top_clusters"])}}
        write_json(IT(k, "errors.json"), out)
        write_json(IT(k, "error_units.json"), {"units": units})
        return {"units": len(units), "clusters": len(cl), "top": len(top),
                "shares": {c: round(v, 3) for c, v in out["attribution"]["shares"].items()}}
    return run


# ------------------------------------------------------------------------------------------
# 2. Reviser agent
# ------------------------------------------------------------------------------------------


def attempt_active(k: int, a: int) -> bool:
    if not active(k):
        return False
    if a == 0:
        return True
    prev = read_json(W(f"it{k}_a{a - 1}_final.json"), None)
    return bool(prev and prev.get("active") and not prev.get("surviving"))


def cluster_title(c: dict) -> str:
    sit = lay.SITUATION_NAMES.get(c["situation"], "no special situation") if c["situation"] != "none" \
        else "no special situation"
    t = f"{c['category']} errors, situation: {sit}"
    if c["tag"]:
        x = tags()[c["tag"]]
        t += f", topic: {x['name']} ({x['code']}, {x['query_type']})"
    elif c["query_type"]:
        t += f", mostly {c['query_type']} emails"
    return t


def cut(s: str, n: int) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[:n].rstrip() + " [...]"


@lru_cache(maxsize=8)
def _frames(cfg: str, version: str) -> tuple[dict, dict]:
    resp = read(cfg, version, "responses").set_index("key")
    revw = read(cfg, version, "reviews").set_index("key")
    return resp["response"].to_dict(), revw["corrected_response"].to_dict()


def cluster_examples(k: int, c: dict, units: list[dict]) -> list[dict]:
    ch = RV()["example_chars"]
    mine = [u for u in units if u["key"] in set(c["emails"]) and u["category"] == c["category"]
            and u["situation"] == c["situation"] and (c["tag"] is None or c["tag"] in u["tags"])]
    order = {cfg: i for i, (cfg, _) in enumerate(error_configs(k))}
    best: dict[str, tuple] = {}
    for u in mine:
        w = rev.SEVERITY_WEIGHT.get(u["severity"], 1)
        cur = best.get(u["key"])
        cand = (-w, order[u["config_id"]], u["config_id"], u["layer_version"])
        if cur is None or cand < cur:
            best[u["key"]] = cand
    picked = sorted(best, key=lambda key: (best[key][0], best[key][1], key))[:int(RV()["examples_per_cluster"])]
    out = []
    for key in picked:
        _, _, cfg, ver = best[key]
        resp, corr = _frames(cfg, ver)
        errs = [f"{u['category']} ({u['severity']}): {u['evidence']}" for u in mine
                if u["key"] == key and u["config_id"] == cfg]
        out.append({"key": key, "config_id": cfg, "email": cut(email_full(key), int(ch["email"])),
                    "response": cut(resp[key], int(ch["response"])), "errors": errs,
                    "corrected": cut(corr.get(key) or "", int(ch["corrected"])) or "(none)"})
    return out


def reviser_schema(cluster_ids: list[str]) -> dict:
    S, B = {"type": "string"}, {"type": "boolean"}
    change = p2.obj({"action": {"type": "string", "enum": rev.ACTIONS}, "item_id": S,
                     "section": {"type": "string", "enum": keys()},
                     "type": {"type": "string", "enum": ["qa", "guideline", "form"]},
                     "question": S, "text": S, "info_to_request": p2.arr(S), "escalate": B,
                     "kind": {"type": "string", "enum": ["good_practice", "company_convention"]},
                     "severity": {"type": "string", "enum": ["critical", "major", "minor"]},
                     "sources": p2.arr({"type": "string", "enum": td_ids()}),
                     "cluster_ids": p2.arr({"type": "string", "enum": cluster_ids}), "justification": S})
    gap = p2.obj({"cluster_id": {"type": "string", "enum": cluster_ids}, "missing_information": S})
    return p2.obj({"changes": p2.arr(change), "document_gaps": p2.arr(gap)})


def feedback(k: int, a: int) -> list[str]:
    if a == 0:
        return []
    fin = read_json(W(f"it{k}_a{a - 1}_final.json"), {}) or {}
    out = []
    for r in fin.get("rejected", []):
        target = r.get("item_id") or r.get("section") or "?"
        out.append(f"change {r['n']} ({r.get('action')} {target}): {r['reason']}")
    if fin.get("reviser_failed"):
        out.append("the previous answer was not a valid change list")
    return out


def reviser_request(k: int, a: int):
    err = read_json(IT(k, "errors.json"))
    units = read_json(IT(k, "error_units.json"))["units"]
    by_id = {c["cluster_id"]: c for c in err["clusters"]}
    cl = []
    for cid in err["top"]:
        c = by_id[cid]
        causes = ", ".join(f"{n} {x}" for x, n in sorted(c["causes"].items(), key=lambda kv: (-kv[1], kv[0])))
        cl.append({**c, "title": cluster_title(c), "causes": causes, "examples": cluster_examples(k, c, units)})
    doc = layer(base(k))
    toks = layer_tokens(doc["items"])
    b = budget()
    bud = [{"key": key, "title": lay.section_title(key, taxonomy(), sit_codes()), "used": toks[key],
            "limit": lay.limit_of(key, b["limits"]), "left": lay.limit_of(key, b["limits"]) - toks[key]} for key in keys()]
    system, user = render(REVISER, company_name=doc["company"], document=td_text(), changes_max=int(RV()["changes_max"]),
                          qa_min=LC()["qa_per_tag"][0], qa_max=LC()["qa_per_tag"][1], sit_min=LC()["situation_guidelines_min"],
                          global_min=LC()["global_guidelines"][0], forms_min=LC()["forms"][0], layer_version=base(k),
                          layer=layer_text(doc).strip(), budget=bud, total_used=sum(toks.values()), total_limit=b["total"],
                          clusters=cl, feedback=feedback(k, a))
    return make_request("utility", REVISER, system, user, schema=reviser_schema(err["top"]), schema_name="change_list",
                        max_output_tokens=int(RV()["reviser_cap"]), sample_index=a, processing="batch",
                        template_ref={"phase": PHASE, "iteration": k, "attempt": a, "base": base(k)}, models=p4.MODELS())


def build_reviser(k: int, a: int):
    def build(ctx: Context, attempt: int):
        if not attempt_active(k, a):
            return []
        err = read_json(IT(k, "errors.json"))
        if not err.get("top"):
            return []
        return [("reviser", reviser_request(k, a))]
    return build


# ------------------------------------------------------------------------------------------
# 3. Applying and checking the changes
# ------------------------------------------------------------------------------------------


def cand_path(k: int, a: int, stage: str):
    return W(f"it{k}_a{a}_{stage}.json")


def step_apply(k: int, a: int):
    def run(ctx: Context) -> dict:
        if not attempt_active(k, a):
            write_json(cand_path(k, a, "candidate"), {"active": False})
            return {"active": False}
        err = read_json(IT(k, "errors.json"))
        p = p2.ok_parsed(load_results(PHASE, f"it{k}_a{a}_reviser"), "reviser")
        items = layer(base(k))["items"]
        if p is None:
            out = {"active": True, "reviser_failed": True, "proposed": [], "document_gaps": [], "accepted": [],
                   "rejected": [], "items": items}
        else:
            new_items, acc, rej = rev.apply_changes(items, p["changes"], change_env(err["top"]))
            out = {"active": True, "reviser_failed": False, "proposed": p["changes"], "document_gaps": p["document_gaps"],
                   "accepted": acc, "rejected": rej, "items": new_items}
        write_json(cand_path(k, a, "candidate"), out)
        return {"proposed": len(out["proposed"]), "accepted": len(out["accepted"]), "rejected": len(out["rejected"])}
    return run


def changed_items(rec: dict) -> list[dict]:
    """The active items written by the accepted changes (added or modified)."""
    ids = {c["item_id"] for c in rec["accepted"] if c["action"] != "deprecate"}
    return [x for x in rec["items"] if x["item_id"] in ids and x["status"] == "active"]


def build_trace(k: int, a: int):
    def build(ctx: Context, attempt: int):
        cand = read_json(cand_path(k, a, "candidate"))
        if not cand.get("active"):
            return []
        items = changed_items(cand)
        out = []
        for key in keys():
            sec = [x for x in items if x["section"] == key]
            if not sec:
                continue
            system, user = render("layer_trace_v1", document=td_text(), items=[p2.trace_card(x) for x in sec])
            out.append((key, p2.utility("layer_trace_v1", system, user, p2.trace_schema([x["item_id"] for x in sec]),
                                        6000, attempt, {"phase": PHASE, "section": key, "iteration": k, "attempt": a})))
        return out
    return build


def candidate_doc(items: list[dict], version: str) -> dict:
    return {"version": version, "company": layer("v1")["company"], "technical_doc_sha256": config.sha256_text(td_text()),
            "sections": [], "items": items}


def build_consistency(k: int, a: int):
    def build(ctx: Context, attempt: int):
        cand = read_json(cand_path(k, a, "candidate"))
        if not cand.get("active") or not cand["accepted"]:
            return []
        doc = candidate_doc(cand["items"], new(k))
        system, user = render("layer_consistency_v1", document=td_text(), layer=layer_text(doc))
        return [("layer", p2.utility("layer_consistency_v1", system, user,
                                     p2.consistency_schema([x["item_id"] for x in lay.active(cand["items"])]), 6000,
                                     attempt, {"phase": PHASE, "iteration": k, "attempt": a}))]
    return build


def drop(rec: dict, change: dict, reason: str, base_items: list[dict]) -> None:
    rec["items"] = rev.revert(rec["items"], base_items, change)
    rec["accepted"] = [c for c in rec["accepted"] if c["item_id"] != change["item_id"]]
    rec["rejected"].append({k2: change.get(k2) for k2 in ("n", "action", "item_id", "section", "type", "cluster_ids",
                                                         "justification")} | {"reason": reason})


def section_violations(items: list[dict]) -> list[str]:
    lc, b = LC(), budget()
    toks = layer_tokens(items)
    bad = [key for key in keys() if rev.count_problem(key, items, lc) or toks[key] > lay.limit_of(key, b["limits"])]
    if not bad and sum(toks.values()) > b["total"]:
        bad = ["layer"]
    return bad


def enforce_limits(rec: dict, base_items: list[dict]) -> None:
    """Dropping a change can leave a section outside its count or token limits (for example an added entry
    that made room for a deprecation): the last accepted change of such a section is dropped too, until every
    section is within its limits."""
    while True:
        bad = section_violations(rec["items"])
        if not bad:
            return
        key = bad[0]
        cands = [c for c in rec["accepted"] if key == "layer" or c["section"] == key]
        if not cands:
            raise RuntimeError(f"section {key} is outside its limits without any change")
        last = max(cands, key=lambda c: c["n"])
        drop(rec, last, f"dropping another change left {key} outside its count or token limits", base_items)


def step_check(k: int, a: int):
    def run(ctx: Context) -> dict:
        cand = read_json(cand_path(k, a, "candidate"))
        if not cand.get("active"):
            write_json(cand_path(k, a, "checked"), {"active": False})
            return {"active": False}
        rec = {**cand, "accepted": list(cand["accepted"]), "rejected": list(cand["rejected"]), "trace": {}, "issues": []}
        base_items = layer(base(k))["items"]
        trace = load_results(PHASE, f"it{k}_a{a}_trace")
        ids_ok = set(td_ids())
        for ch in list(rec["accepted"]):
            if ch["action"] == "deprecate":
                continue
            p = p2.ok_parsed(trace, ch["section"])
            if p is None:
                drop(rec, ch, "no traceability check result", base_items)
                continue
            claims = [c for c in p["claims"] if c["item_id"] == ch["item_id"]]
            bad = [c for c in claims if not c["supported"] or c["td_section"].strip() not in ids_ok]
            if bad:
                drop(rec, ch, f"unsupported claim: \"{bad[0]['claim']}\" ({bad[0]['evidence']})", base_items)
                continue
            rec["trace"][ch["item_id"]] = claims
        if rec["accepted"]:
            cons = p2.ok_parsed(load_results(PHASE, f"it{k}_a{a}_consistency"), "layer")
            if cons is None:
                for ch in list(rec["accepted"]):
                    drop(rec, ch, "no consistency check result", base_items)
            else:
                rec["issues"] = cons["issues"]
                for iss in cons["issues"]:
                    if iss["confidence"] != "high":
                        continue
                    changed = {c["item_id"]: c for c in rec["accepted"]}
                    hit = [i for i in iss["item_ids"] if i in changed]
                    if not hit or (iss["type"] == "duplicate" and len(iss["item_ids"]) < 2):
                        continue
                    target = hit[-1] if iss["type"] == "duplicate" else None
                    for i in ([target] if target else hit):
                        if i in changed:
                            drop(rec, changed[i], f"high-confidence {iss['type']}: {iss['description']}", base_items)
                            changed.pop(i)
        enforce_limits(rec, base_items)
        write_json(cand_path(k, a, "checked"), rec)
        return {"accepted": len(rec["accepted"]), "rejected": len(rec["rejected"])}
    return run


def appl_prompt() -> str:
    return read_json(config.path("results", "phase02", "applicability_reliability.json"))["selected"]


def appl_request(row: dict, items: list[dict], k: int, a: int, sample_index: int):
    sc = config.load_yaml("situations.yaml")["situations"]
    topics = [f"{tags()[t]['name']} ({tags()[t]['definition']})" for t in row["tags_gold"]]
    sits = [f"{lay.SITUATION_NAMES[s]} ({' '.join(sc[s]['definition'].split())})" for s in row["situations"]]
    pv = appl_prompt()
    system, user = render(pv, email=row["text"], topics=topics, situations=sits, items=[lay.render_item(x) for x in items])
    schema = p2.obj({"applicable_item_ids": p2.arr({"type": "string", "enum": [x["item_id"] for x in items]}),
                     "has_applicable_qa": {"type": "boolean"}, "reason": {"type": "string"}})
    return p2.utility(pv, system, user, schema, 1500, sample_index,
                      {"phase": PHASE, "key": row["key"], "layer": new(k), "attempt": a, "prompt": pv})


def candidates_in(row: dict, items: list[dict]) -> list[dict]:
    want = {"global", "forms"} | {f"tag:{t}" for t in row["tags_gold"]} | {f"situation:{s}" for s in row["situations"]}
    return [x for x in items if x["section"] in want]


def build_appl(k: int, a: int):
    def build(ctx: Context, attempt: int):
        chk = read_json(cand_path(k, a, "checked"))
        if not chk.get("active") or not chk["accepted"]:
            return []
        items = changed_items(chk)
        out = []
        for row in p2.appl_rows():
            c = candidates_in(row, items)
            if c:
                out.append((row["key"], appl_request(row, c, k, a, attempt)))
        return out
    return build


def step_generality(k: int, a: int):
    def run(ctx: Context) -> dict:
        chk = read_json(cand_path(k, a, "checked"))
        if not chk.get("active"):
            write_json(cand_path(k, a, "final"), {"active": False})
            return {"active": False}
        rec = {**chk, "accepted": list(chk["accepted"]), "rejected": list(chk["rejected"])}
        base_items = layer(base(k))["items"]
        res = load_results(PHASE, f"it{k}_a{a}_appl")
        rows = {r["key"]: r for r in p2.appl_rows()}
        labels: dict[str, dict] = {}
        for key, v in res.items():
            if v.get("ok"):
                labels[key] = {"applicable_item_ids": list(v["parsed"]["applicable_item_ids"]),
                               "reason": v["parsed"]["reason"]}
        counts = {}
        for ch in list(rec["accepted"]):
            if ch["action"] == "deprecate":
                continue
            n = sum(1 for key, lab in labels.items() if rows[key]["dev_part"] == "A"
                    and ch["item_id"] in lab["applicable_item_ids"])
            counts[ch["item_id"]] = n
            if n < int(RV()["min_applicable_dev_a"]):
                drop(rec, ch, f"the item applies to {n} dev-A emails (at least {RV()['min_applicable_dev_a']} needed)",
                     base_items)
        enforce_limits(rec, base_items)
        rec["labels"] = labels
        rec["applicable_dev_a"] = counts
        rec["missing_labels"] = sorted(k2 for k2, v in res.items() if not v.get("ok"))
        rec["surviving"] = len(rec["accepted"])
        write_json(cand_path(k, a, "final"), rec)
        return {"surviving": rec["surviving"], "rejected": len(rec["rejected"])}
    return run


# ------------------------------------------------------------------------------------------
# 4. The new version
# ------------------------------------------------------------------------------------------


def used_attempt(k: int) -> int | None:
    for a in range(int(RV()["reviser_attempts"])):
        fin = read_json(cand_path(k, a, "final"), None)
        if fin and fin.get("active") and fin.get("surviving"):
            return a
    return None


def version_doc(items: list[dict], k: int) -> dict:
    toks = layer_tokens(items)
    b = budget()
    doc = candidate_doc(items, new(k))
    doc["parent"] = base(k)
    doc["iteration"] = k
    doc["budget"] = b
    doc["sections"] = [{"key": key, "title": lay.section_title(key, taxonomy(), sit_codes()),
                        "kind": lay.section_kind(key), "tokens": toks[key], "limit": lay.limit_of(key, b["limits"])}
                       for key in keys()]
    return doc


def appl_version(k: int, fin: dict, doc: dict) -> pd.DataFrame:
    """Applicability labels of v_{k+1}: unchanged items keep the labels of v_k, new and changed items get
    the labels of this iteration. `has_applicable_qa` = at least one applicable question-and-answer entry."""
    prev = appl_frame(base(k)).set_index("key")
    idx = lay.build_index(doc, keys())
    changed = {c["item_id"] for c in fin["accepted"]}
    act = {x["item_id"]: x for x in lay.active(doc["items"])}
    rows = []
    for r in p2.appl_rows():
        cand = p2.candidates(r, idx)
        old = [i for i in prev.loc[r["key"], "applicable_item_ids"] if i in act and i not in changed]
        lab = (fin["labels"].get(r["key"]) or {})
        newl = [i for i in lab.get("applicable_item_ids", []) if i in act and i in changed]
        appl = [i for i in cand if i in set(old) | set(newl)]
        rows.append({"key": r["key"], "ticket_id": r["ticket_id"], "split": r["split"], "dev_part": r["dev_part"],
                     "layer_version": new(k), "prompt_version": appl_prompt(), "candidate_item_ids": cand,
                     "applicable_item_ids": appl, "has_applicable_qa": any(act[i]["type"] == "qa" for i in appl),
                     "reason": lab.get("reason") or str(prev.loc[r["key"], "reason"]), "ok": True})
    return pd.DataFrame(rows)


def step_version(k: int):
    def run(ctx: Context) -> dict:
        if not active(k):
            return {"active": False}
        a = used_attempt(k)
        attempts = []
        for j in range(int(RV()["reviser_attempts"])):
            fin = read_json(cand_path(k, j, "final"), None) or {}
            cand = read_json(cand_path(k, j, "candidate"), None) or {}
            if not fin.get("active"):
                continue
            attempts.append({"attempt": j, "reviser_failed": cand.get("reviser_failed", False),
                             "proposed": cand.get("proposed", []), "document_gaps": cand.get("document_gaps", []),
                             "accepted": [{**c, "trace": fin.get("trace", {}).get(c["item_id"], []),
                                           "applicable_dev_a": fin.get("applicable_dev_a", {}).get(c["item_id"])}
                                          for c in fin["accepted"]],
                             "rejected": fin["rejected"], "missing_labels": fin.get("missing_labels", [])})
        rec = {"iteration": k, "base": base(k), "version": new(k) if a is not None else None, "attempt_used": a,
               "attempts": attempts}
        if a is None:
            write_json(IT(k, "changes.json"), rec)
            write_json(IT(k, "decision.json"), {"iteration": k, "version": None, "accepted": False,
                                                "reason": "no change survived the validation of the change lists"})
            return {"version": None}
        fin = read_json(cand_path(k, a, "final"))
        doc = version_doc(fin["items"], k)
        write_json(K(f"response_layer_{new(k)}.json"), doc)
        overwrite_in_place(K(f"response_layer_{new(k)}.md"), layer_text(doc))
        write_json(K(index_file(new(k))), lay.build_index(doc, keys()))
        write_parquet(appl_version(k, fin, doc), K(appl_file(new(k))))
        rec["diff"] = rev.diff(layer(base(k))["items"], doc["items"])
        rec["tokens"] = sum(s["tokens"] for s in doc["sections"])
        write_json(IT(k, "changes.json"), rec)
        gen.load_knowledge.cache_clear()
        return {"version": new(k), "changes": len(fin["accepted"]), "tokens": rec["tokens"]}
    return run


# ------------------------------------------------------------------------------------------
# 5. Generation with the new version (Phase 4 pipeline)
# ------------------------------------------------------------------------------------------


def refusals() -> dict:
    return read_json(W("refusals.json"), {}) or {}


def record_refusal(key: str, ref: dict, error) -> None:
    d = refusals()
    if key in d:
        return
    d[key] = {"config": ref.get("config"), "key": ref.get("key"), "attempt": ref.get("attempt"),
              "layer": ref.get("layer"), "error": str(error)[:300]}
    write_json(W("refusals.json"), dict(sorted(d.items())))


def no_results() -> dict:
    return read_json(W("no_result.json"), {}) or {}


@lru_cache(maxsize=1)
def routing_emails() -> dict:
    return p4.routing()["configs"][CFG()]["emails"]


def routed(key: str) -> dict:
    e = routing_emails()[key]
    return {"tags": list(e["tags"]), "situations": list(e["situations"])}


def gen_request(version: str, key: str, attempt: int, reason: str, processing: str):
    return gen.request(CFG(), p4.cfgs()[CFG()], p4.rows()[key], gen.load_knowledge(version), p4.frozen_base(),
                       routed(key), attempt, reason, processing, p4.MODELS(), p4.EXP())


def walk(cache, version: str, key: str, processing: str):
    """(state, attempt, request, parsed, hits) with state ok | missing | failed (Phase 4 attempt chain)."""
    reason = ""
    hits: list[dict] = []
    ref, nores = refusals(), no_results()
    for k in range(int(p4.gc()["attempts"])):
        req = gen_request(version, key, k, reason, processing)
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
        parsed, cat, reason = gen.outcome(hit, req, "arch", p4.email_of(key), p4.gc())
        hits.append({"key": ck, "hit": hit, "category": cat, "reason": reason})
        if parsed is not None:
            return "ok", k, req, parsed, hits
    return "failed", int(p4.gc()["attempts"]), None, None, hits


def model_key() -> str:
    return p4.mkey(CFG())


def dev_keys() -> list[str]:
    return list(p4.dev_df()["key"])


def gen_sync(k: int, name: str, once: bool):
    """Flex calls for every missing attempt (`once`: each request at most once, the completion pass).

    "Resource unavailable" responses in Flex pause the pass: after `flex_retry_pause_seconds` it sends the
    requests still without a provider result again, at `flex_retry_concurrency` concurrent calls, for at most
    `flex_retry_rounds` such rounds; then the step hands the remaining requests to the next batch pass (the
    Batch API after the main pass, the last, smaller batch after the completion pass). A request with a
    provider result is never sent again."""
    def run(ctx: Context) -> dict:
        if not has_version(k) or not p4.is_flex(model_key()):
            return {"skipped": True}
        cp = dict(ctx.get_checkpoint({}) or {})
        if cp.get("flex_unavailable"):
            return {"switched_to_batch": True}
        sent = set(cp.get("sent", []))
        v = new(k)
        slow = int(RV()["flex_retry_concurrency"])
        conc = slow if (once or cp.get("flex_rounds")) else int(p4.gc()["concurrency"])
        need = float(p4.gc()["round_seconds"][model_key()])
        pause = float(RV()["flex_retry_pause_seconds"])
        max_rounds = int(RV()["flex_retry_rounds"])
        calls = 0
        wait = float(cp.get("retry_after", 0)) - time.time()
        if wait > 0:
            if ctx.time_left() < wait + need:
                raise StepPartial()
            time.sleep(wait)
        while True:
            pending, seen = [], set()
            for key in dev_keys():
                w = walk(ctx.client.cache, v, key, "flex")
                if w[0] == "missing":
                    ck = w[2].cache_key()
                    if ck not in seen and not (once and ck in sent):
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
                fatal = None
                for req, x in zip(chunk, res):
                    sent.add(req.cache_key())
                    if isinstance(x, BadRequest) and p4.is_refusal(x):
                        record_refusal(req.cache_key(), req.template_ref, x)
                    elif isinstance(x, (ReplayMiss, BadRequest, ModelUnavailable)) and fatal is None:
                        fatal = x
                if once:
                    cp = {**cp, "sent": sorted(sent)}
                    ctx.checkpoint(cp)
                if fatal is not None:
                    raise fatal
            if once:
                continue
        return {"calls": calls}
    return Step(name, kind="sync_llm", run=run, after=None, max_attempts=4)


def absorb_batch_refusals(k: int) -> None:
    for f in sorted(work_dir(PHASE).glob(f"it{k}_gen_b*.json")):
        for iid, v in (read_json(f, {}) or {}).items():
            if not v.get("ok") and p4.is_refusal(v.get("error", "")) and iid not in refusals():
                record_refusal(iid, {}, v.get("error", ""))


def unstarted_cancel(step_state: dict | None) -> bool:
    """True when every chunk of a batch pass was cancelled by the stall rule before any of its requests had
    finished: the model's batch queue is not processing."""
    chunks = (step_state or {}).get("chunks") or []
    return bool(chunks) and all(c.get("cancel_requested") and c.get("finished_at_cancel") == 0 for c in chunks)


def gen_batch(k: int, name: str, j: int, flex_after_unstarted: str | None = None) -> Step:
    """A batch pass over the missing attempts. With `flex_after_unstarted`, the pass submits nothing when that
    earlier batch pass was cancelled before any request finished and the model supports Flex: its requests
    go to the completion pass in Flex, and the last batch pass takes whatever is still missing."""
    def build(ctx: Context, _attempt: int):
        if not has_version(k):
            return []
        if (flex_after_unstarted and p4.is_flex(model_key())
                and unstarted_cancel(ctx.state["steps"].get(flex_after_unstarted))):
            return []
        absorb_batch_refusals(k)
        out, seen = [], set()
        for key in dev_keys():
            w = walk(ctx.client.cache, new(k), key, "batch")
            if w[0] == "missing" and w[1] <= j and w[2].cache_key() not in seen:
                seen.add(w[2].cache_key())
                out.append((w[2].cache_key(), w[2]))
        return out
    return _make_step(PHASE, name, name, build, 0, None, None)


def response_row(k: int, key: str, cache) -> dict:
    v = new(k)
    st, _, _, parsed, hits = walk(cache, v, key, "flex")
    if st == "missing":
        raise RuntimeError(f"no response for {CFG()} {v} {key}")
    last = hits[-1]["hit"] or {}
    if parsed is None:
        try:
            parsed = json.loads(last.get("text") or "")
        except (json.JSONDecodeError, TypeError):
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
    usage = [(h["hit"] or {}).get("usage") or {} for h in hits]
    r = p4.rows()[key]
    kn = gen.load_knowledge(v)
    rt_ = routed(key)
    r_items = gen.delivered_items(kn, rt_)
    r_secs = gen.static_sections() + gen.routed_sections(kn, rt_)
    applied = [str(x) for x in (parsed.get("items_applied") or [])]
    cfg = p4.cfgs()[CFG()]
    cls_cost = float(routing_emails()[key]["classification_cost_usd"])
    return {
        "key": key, "ticket_id": r["ticket_id"], "split": r["split"], "dev_part": r["dev_part"], "run": "dev",
        "config_id": CFG(), "model": p4.snapshot(model_key()), "effort": cfg.get("effort") or "", "layer_version": v,
        "prompt_version": gen.TEMPLATES["arch"], "base_prompt_version": p4.frozen_base(), "sample_index": 0,
        "response": str(parsed.get("response") or ""), "needs_escalation": bool(parsed.get("needs_escalation", False)),
        "info_requested": [str(x) for x in (parsed.get("info_requested") or [])], "items_applied": applied,
        "items_applied_not_routed": sorted(set(applied) - set(r_items)),
        "routed_tags": rt_["tags"], "routed_situations": rt_["situations"], "routed_sections": r_secs,
        "routed_items": r_items, "valid": st == "ok", "system_error": st == "failed", "attempts": len(hits),
        "first_attempt_problem": hits[0]["category"], "final_problem": "" if st == "ok" else hits[-1]["category"],
        "tokens_in": int(sum(int(u.get("input", 0)) for u in usage)),
        "tokens_cached": int(sum(int(u.get("cached", 0)) for u in usage)),
        "tokens_out": int(sum(int(u.get("output", 0)) for u in usage)),
        "tokens_reasoning": int(sum(int(u.get("reasoning", 0)) for u in usage)),
        "cost_usd": round(float(sum(float((h["hit"] or {}).get("cost_usd") or 0) for h in hits)), 8),
        "classification_cost_usd": cls_cost, "latency_ms": int(last.get("latency_ms") or 0),
        "processing_mode": last.get("processing") or "", "run_id": last.get("run_id") or "",
        "cache_key": hits[-1]["key"], "chain_keys": [h["key"] for h in hits],
    }


def step_responses(k: int):
    def run(ctx: Context) -> dict:
        if not has_version(k):
            return {"skipped": True}
        absorb_batch_refusals(k)
        missing = {}
        for key in dev_keys():
            st, a, req, _, _ = walk(ctx.client.cache, new(k), key, "flex")
            if st == "missing":
                missing[req.cache_key()] = {"config": CFG(), "key": key, "attempt": a, "layer": new(k),
                                            "reason": "no provider result after the batch passes and the completion pass"}
        if missing:
            if ctx.mode != "live":
                raise RuntimeError(f"{len(missing)} requests have no cached result in {ctx.mode} mode")
            d = no_results()
            d.update({x: y for x, y in missing.items() if x not in d})
            write_json(W("no_result.json"), dict(sorted(d.items())))
        df = pd.DataFrame([response_row(k, key, ctx.client.cache) for key in dev_keys()])
        df["rid"] = df["run"] + "/" + df["config_id"] + "/" + df["layer_version"] + "/" + df["key"]
        write_parquet(df.drop(columns=["rid"]), config.path(path_of(CFG(), new(k), "responses")))
        return {"n": len(df), "valid": int(df["valid"].sum()), "system_errors": int(df["system_error"].sum()),
                "new_calls": int(sum(1 for x in df["run_id"] if str(x).startswith("p6-")))}
    return run


# ------------------------------------------------------------------------------------------
# 6. Reviews, checks and the stopping rule
# ------------------------------------------------------------------------------------------


def version_rows(k: int) -> list[dict]:
    df = read(CFG(), new(k), "responses")
    df["response"] = df["response"].fillna("")
    df["rid"] = df["run"] + "/" + df["config_id"] + "/" + df["layer_version"] + "/" + df["key"]
    return df.to_dict("records")


def valid_version_rows(k: int) -> list[dict]:
    if not has_version(k) or not config.path(path_of(CFG(), new(k), "responses")).exists():
        return []
    return [r for r in version_rows(k) if r["valid"] and not r["system_error"]]


def build_reviews(k: int):
    def build(ctx: Context, _a: int):
        return p5.unique([p5.main_req(r) for r in valid_version_rows(k)])
    return build


def correction_reqs(k: int, cache) -> list:
    s = p5.selection()
    out = []
    for row in valid_version_rows(k):
        r_, _ = p5.review_of(cache, p5.main_req(row))
        if r_ and p5.needs_correction(r_):
            out.append(p5.creq(s["primary"], row["key"], row["response"], r_))
    return [r for _, r in p5.unique(out)]


def build_corrections(k: int):
    def build(ctx: Context, _a: int):
        return p5.unique(correction_reqs(k, ctx.client.cache))
    return build


def step_reviews_write(k: int):
    def run(ctx: Context) -> dict:
        if not has_version(k):
            return {"skipped": True}
        ch = p5.rules()
        recs, crow, jrow = [], [], []
        for r in version_rows(k):
            recs.append(p5.review_row(ctx.client.cache, r))
            b = {"key": r["key"], "ticket_id": r["ticket_id"], "split": r["split"], "run": r["run"],
                 "config_id": r["config_id"], "layer_version": r["layer_version"]}
            if not r["valid"] or r["system_error"]:
                jrow.append({**b, "system_error": True, "jis": np.nan, "jis_n": 0, "jis_passed": 0,
                             "convention_compliance": np.nan, "rule_version": ch["version"]})
                continue
            cks = p5.checks_for(r, ch["version"], english=True)
            for c in cks:
                crow.append({**b, **c, "group": p5.group_of(c),
                             "in_jis": c["type"] in rc.JIS_TYPES and p5.group_of(c) not in ch["excluded"],
                             "rule_version": ch["version"]})
            jrow.append({**b, "system_error": False, **rc.jis(cks, tuple(ch["excluded"])), "rule_version": ch["version"]})
        rdf = pd.DataFrame(recs)
        missing = int((rdf["correction_source"] == "missing").sum())
        if missing:
            raise RuntimeError(f"{missing} non-acceptable reviews have no corrected response")
        write_parquet(rdf, config.path(path_of(CFG(), new(k), "reviews")))
        write_parquet(pd.DataFrame(crow), config.path(path_of(CFG(), new(k), "rule_checks")))
        write_parquet(pd.DataFrame(jrow), config.path(path_of(CFG(), new(k), "jis")))
        return {"reviews": len(rdf), "acceptable": int(rdf["acceptable"].sum()), "defect_free": int(rdf["defect_free"].sum())}
    return run


def primary() -> str:
    return read_json(config.path("results", "phase05", "endpoint_decision.json"))["primary"]


def metric_rows(version: str, part: str) -> dict:
    """key -> row on the natural dev emails of one half (system errors count as not acceptable)."""
    df = read(CFG(), version, "reviews")
    df = df[(df["split"] == "dev") & (df["dev_part"] == part)]
    out = {}
    for r in df.to_dict("records"):
        out[r["key"]] = {"acceptable": bool(r["acceptable"]), "defect_free": bool(r["defect_free"]),
                         "qi": float(r["qi"]) if r["qi"] == r["qi"] else 0.0,
                         "overall": float(r["overall"]) if r["overall"] == r["overall"] else 0.0,
                         "n_unsupported": int(r["n_unsupported"]), "system_error": bool(r["system_error"])}
    return out


def decide(cur: str, nxt: str, k: int) -> dict:
    ep = primary()
    field = ep if ep in ("acceptable", "defect_free") else "qi"
    d = rev.stopping_decision(metric_rows(cur, "A"), metric_rows(nxt, "A"), metric_rows(cur, "B"), metric_rows(nxt, "B"),
                              field, RV()["accept"], seed(f"stopping_{k}"))
    return {"iteration": k, "base": cur, "version": nxt, "primary": ep, **d, "rule": RV()["accept"]}


def step_decide(k: int):
    def run(ctx: Context) -> dict:
        if not has_version(k):
            if active(k) and decision(k) is None:
                raise RuntimeError(f"iteration {k} has neither a version nor a decision")
            return {"skipped": True}
        d = decide(base(k), new(k), k)
        write_json(IT(k, "decision.json"), d)
        write_json(IT(k, "metrics.json"), {"iteration": k, "versions": {v: version_metrics(v) for v in (base(k), new(k))}})
        return {"accepted": d["accepted"], "dev_a_gain": round(d["dev_a"]["primary_gain"], 4),
                "dev_b_lb": round(d["dev_b"]["primary_lb"], 4)}
    return run


def version_metrics(version: str) -> dict:
    revw = read(CFG(), version, "reviews")
    jis = read(CFG(), version, "jis")
    out = {}
    for name, m in (("dev_a", (revw["split"] == "dev") & (revw["dev_part"] == "A")),
                    ("dev_b", (revw["split"] == "dev") & (revw["dev_part"] == "B")),
                    ("stress", revw["split"] == "dev_stress")):
        g = revw[m]
        ok = g[~g["system_error"]]
        j = jis[jis["key"].isin(set(g["key"]))]
        out[name] = {"n": int(len(g)), "system_errors": int(g["system_error"].sum()),
                     "acceptable": float(g["acceptable"].mean()), "defect_free": float(g["defect_free"].mean()),
                     "qi": float(ok["qi"].mean()), "overall": float(ok["overall"].mean()),
                     "unsupported_rate": float((ok["n_unsupported"] > 0).mean()),
                     "errors_per_response": float(ok["n_errors"].mean()),
                     "jis": float(j["jis"].mean()), "convention_compliance": float(j["convention_compliance"].mean())}
    return out


# ------------------------------------------------------------------------------------------
# 7. After the loop: routing check, evolution data, final version, changelog
# ------------------------------------------------------------------------------------------


def versions_table() -> list[dict]:
    out = []
    for k in range(1, iterations() + 1):
        if not has_version(k):
            continue
        d = decision(k) or {}
        c = changes_rec(k)
        out.append({"version": new(k), "iteration": k, "parent": base(k), "accepted": bool(d.get("accepted")),
                    "devb_primary": float(d.get("dev_b", {}).get("primary_new", float("nan"))), "tokens": c["tokens"]})
    return out


def final_version() -> str:
    return rev.final_version(versions_table())


def step_routing_check(ctx: Context) -> dict:
    """Routing adjustment rule: re-tune the routing when classification-caused errors exceed the share in
    `revision.routing_adjustment_share` of the dev-A errors of the final version."""
    fv = final_version()
    units = units_for(CFG(), fv)
    att = rev.attribution_table(units)
    share = att["shares"]["classification"]
    thr = float(RV()["routing_adjustment_share"])
    out = {"final_version": fv, "classification_share": share, "threshold": thr, "triggered": share > thr,
           "attribution": att}
    write_json(R("routing_check.json"), out)
    if share > thr:
        raise RuntimeError(f"routing adjustment triggered: classification-caused share {share:.3f} > {thr}")
    return {"classification_share": round(share, 4), "triggered": False}


EVOL_COLS = ["key", "ticket_id", "split", "dev_part", "config_id", "layer_version", "system_error", "acceptable",
             "defect_free", "qi"] + rv.SCORES + ["n_errors", "n_unsupported"]


def step_evolution(ctx: Context) -> dict:
    frames = []
    for v in ["v1"] + evaluated_versions():
        r = read(CFG(), v, "reviews")[EVOL_COLS]
        j = read(CFG(), v, "jis")[["key", "jis", "convention_compliance"]]
        frames.append(r.merge(j, on="key", how="left"))
    df = pd.concat(frames, ignore_index=True)
    write_parquet(df, R("evolution_dev.parquet"))
    evolution_figure(df)
    return {"versions": int(df["layer_version"].nunique()), "rows": len(df)}


FIGURE = "report/figures/phase06_evolution.png"


def evolution_figure(df: pd.DataFrame) -> str:
    """Primary endpoint and acceptable rate per layer version on the natural dev-A and dev-B emails."""
    import matplotlib  # type: ignore

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore

    ep = primary()
    nat = df[df["split"] == "dev"]
    vs = sorted(nat["layer_version"].unique(), key=lambda v: int(v[1:]))
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    for part, ls in (("A", "-"), ("B", "--")):
        g = nat[nat["dev_part"] == part]
        for field, mk in ((ep, "o"), ("acceptable", "s")):
            y = [100 * float(g.loc[g["layer_version"] == v, field].mean()) for v in vs]
            ax.plot(vs, y, ls, marker=mk, label=f"dev-{part} {field}")
    ax.set_xlabel("layer version")
    ax.set_ylabel("% of replies")
    ax.set_ylim(0, 100)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8, loc="center right")
    ax.set_title("A-6L on the development emails")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130, bbox_inches="tight", metadata={"Software": None})
    plt.close(fig)
    overwrite_in_place(config.path(FIGURE), buf.getvalue())
    return FIGURE


def changelog_text() -> str:
    cur = K("CHANGELOG.md").read_text(encoding="utf-8")
    head = cur.split("\n## v2\n", 1)[0].rstrip("\n") + "\n"
    parts = [head]
    fv = final_version()
    ep = primary()
    for row in versions_table():
        k = row["iteration"]
        c = changes_rec(k)
        d = decision(k)
        att = next(x for x in c["attempts"] if x["attempt"] == c["attempt_used"])
        status = "accepted" if d["accepted"] else "rejected"
        lines = [f"\n## {row['version']}\n",
                 f"- Iteration {k} of the revision loop, from {row['parent']}: {len(att['accepted'])} changes accepted of "
                 f"{len(att['proposed'])} proposed (reviser attempt {c['attempt_used'] + 1}).",
                 f"- Stopping rule: {status} (dev-A {ep} {d['dev_a']['primary_cur']:.3f} -> {d['dev_a']['primary_new']:.3f}, "
                 f"mean overall {d['dev_a']['overall_gain']:+.2f}; dev-B lower bound {d['dev_b']['primary_lb']:+.3f}).",
                 f"- {len(lay.active(layer(row['version'])['items']))} active items, {row['tokens']} tokens of a budget of "
                 f"{budget()['total']}." + (" Final version." if row["version"] == fv else "")]
        verb = {"add": "Added", "modify": "Modified", "deprecate": "Deprecated"}
        for ch in sorted(att["accepted"], key=lambda x: (["add", "modify", "deprecate"].index(x["action"]), x["item_id"])):
            lines.append(f"- {verb[ch['action']]} `{ch['item_id']}` (clusters {', '.join(ch['cluster_ids'])}): "
                         f"{' '.join(str(ch.get('justification') or '').split())}")
        parts.append("\n".join(lines) + "\n")
    return "".join(parts)


def step_final(ctx: Context) -> dict:
    fv = final_version()
    p = K(f"response_layer_{fv}.json")
    out = {"final_version": fv, "file": f"knowledge/response_layer_{fv}.json", "sha256": config.sha256_file(p),
           "index": f"knowledge/{index_file(fv)}", "applicability_dev": f"knowledge/{appl_file(fv)}",
           "routing": {"version": "phase03", "routers": "results/phase03/routers.json", "adjusted": False},
           "frozen": "knowledge/frozen.json",
           "technical_doc_sha256": read_json(K("frozen.json"))["technical_doc.md"]["sha256"],
           "versions": [{k2: v for k2, v in r.items() if k2 != "devb_primary"} for r in versions_table()],
           "h3_testable": fv != "v1",
           "rule": "the accepted version with the best dev-B primary endpoint (ties: the shorter layer); v1 if no "
                   "version is accepted"}
    write_json(K("final.json"), out)
    overwrite_in_place(K("CHANGELOG.md"), changelog_text())
    return {"final_version": fv}


# ------------------------------------------------------------------------------------------
# 8. Pre-registration
# ------------------------------------------------------------------------------------------


def analysis_plan() -> dict:
    exp = config.experiments_cfg()
    bd = read_json(config.path("results", "phase05", "budget_decision.json"))["decision"]
    epd = read_json(config.path("results", "phase05", "endpoint_decision.json"))
    s5 = read_json(config.path("results", "phase05", "summary.json"))
    sel = s5["selection"]
    fin = read_json(K("final.json"))
    fv = fin["final_version"]
    cfgs = p4.cfgs()
    a_versions = ["v1"] if fv == "v1" else ["v1", fv]
    runs = []
    for c in bd["configs"]:
        kind = gen.kind_of(cfgs[c])
        runs.append({"config": c, "layer_versions": a_versions if kind == "arch" else ([fv] if kind == "full" else ["none"])})
    ep = epd["primary"]
    margin = epd["margin"]
    small = ["4.1m", "5.4m", "6L"]
    fam = []
    for m in small:
        fam.append({"id": f"H1-{m}", "hypothesis": "H1", "contrast": f"A-{m} ({fv}) vs D-6S", "test": "non-inferiority",
                    "method": "paired bootstrap p-value (10,000 resamples by ticket)", "sided": "one-sided",
                    "margin": margin})
    for m in small:
        fam.append({"id": f"H2-{m}", "hypothesis": "H2", "contrast": f"A-{m} ({fv}) vs D-{m}", "test": "superiority",
                    "method": "exact McNemar" if ep != "qi" else "Wilcoxon signed-rank", "sided": "two-sided",
                    "direction": "A better"})
    if fv != "v1":
        fam.append({"id": "H3", "hypothesis": "H3", "contrast": f"A-6L {fv} vs A-6L v1", "test": "superiority",
                    "method": "exact McNemar" if ep != "qi" else "Wilcoxon signed-rank", "sided": "two-sided",
                    "direction": "final better"})
    fam.append({"id": "H4", "hypothesis": "H4", "contrast": f"A-6L ({fv}) vs F-6L ({fv})", "test": "difference",
                "method": "exact McNemar" if ep != "qi" else "Wilcoxon signed-rank", "sided": "two-sided"})
    fam.append({"id": "H5", "hypothesis": "H5", "contrast": "model x configuration interaction (D-m and A-m, m in the "
                "three small models)", "test": "Wald test (2 df)", "method": "GEE logistic model clustered by ticket",
                "sided": "two-sided"})
    fam.append({"id": "H6", "hypothesis": "H6", "contrast": f"A-6L ({fv}) vs D-6L", "test": "consistency",
                "method": "Wilcoxon signed-rank on the per-email standard deviation of overall over three generations",
                "sided": "two-sided", "direction": "A lower"})
    sc = config.load_yaml("situations.yaml")["situations"]
    qts: dict[str, list] = {}
    for t in taxonomy():
        qts.setdefault(t["query_type"], []).append(t["tag_id"])
    samples = exp["samples"]
    consistency_n = 30 if "consistency_50_to_30" in bd["reductions"]["openai"] else int(samples["consistency_emails"])
    return {
        "version": 1,
        "written": utc_now(),
        "status": "pre-registered before any access to the test set (results/logs/test_access.jsonl is empty)",
        "test_set": {"block": bd["block"], "emails": bd["test_emails"], "stress_emails": bd["stress_emails"],
                     "n_star": bd["n_star"], "n_star_met": bd["n_star_met"],
                     "expected_half_width": bd["expected_half_width"], "expansion": bd["expansion"],
                     "reductions": bd["reductions"],
                     "note": "the largest affordable block is used when n* exceeds it; stress-set results are reported "
                             "separately"},
        "configurations": runs,
        "layer": {"v1": "knowledge/response_layer_v1.json", "final": fin["file"], "final_version": fv,
                  "final_sha256": fin["sha256"], "routing": fin["routing"]},
        "endpoints": {"primary": ep, "margin": margin, "margin_unit": epd["margin_unit"], "secondary": epd["secondary"],
                      "definitions": {"acceptable": "overall >= 4 and factual_accuracy >= 4 and no critical error",
                                      "defect_free": "acceptable and no error of any category or severity (company "
                                                     "conventions excluded)",
                                      "qi": "mean of the six dimension scores (1-5)",
                                      "jis": "share of applicable deterministic checks passed (facts, handling, privacy)"},
                      "system_errors": "a planned pair without a valid response counts as not acceptable and not "
                                       "defect-free"},
        "confirmatory_family": {"tests": fam, "n_tests": len(fam), "alpha": 0.05, "correction": "Holm",
                                "note": "H3 is in the family only when a layer revision was accepted"},
        "statistics": {"bootstrap": {"resamples": 10000, "paired_by": "ticket_id", "seed": int(exp["seeds"]["global"]),
                                     "ci": 0.95},
                       "gee": {"library": "statsmodels", "family": "binomial (logit)", "groups": "ticket_id",
                               "cov_struct": "exchangeable",
                               "H5": {"data": ["D-4.1m", "D-5.4m", "D-6L", "A-4.1m", "A-5.4m", "A-6L"],
                                      "formula": "y ~ C(model) * C(architecture)",
                                      "test": "Wald test of the two model x architecture coefficients"},
                               "H7": {"data": ["D-4.1m", "D-5.4m", "D-6L", "A-4.1m", "A-5.4m", "A-6L"],
                                      "formula": "y ~ C(architecture) * C(query_type) + C(situation)"}},
                       "effect_sizes": "risk differences with 95% bootstrap CIs; mean differences for QI",
                       "jis_contrasts": "the same contrasts on JIS give the robustness labels"},
        "verdicts": {
            "H1": {"supported": "the non-inferiority test passes after Holm, and a model-power gap exists without the "
                                "architecture (the lower 95% bound of D-m - D-6S is <= -margin), and the cost per "
                                "acceptable response of A-m is lower than that of D-6S under the base cost model",
                   "not_informative": "the test passes, but D-m alone is also non-inferior (no model-power gap)",
                   "not_supported": "the test fails"},
            "gap_closure": "G_m = (A-m - D-m) / (D-6S - D-m) with a bootstrap CI, reported where the gap's lower bound "
                           "is above 0",
            "overall": {"supported": "H1 supported for at least one small model and (H5 or H6 significant)",
                        "partly_supported": "otherwise, if H1 is supported for at least one model, or H2 is significant "
                                            "for at least one model, or H6 is significant",
                        "not_supported": "otherwise"},
            "robustness": "robust if the JIS difference for the same contrast is not significantly in the opposite "
                          "direction; judge-dependent otherwise"},
        "definitions": {
            "query_types": qts,
            "email_query_type": "procedure_policy if any gold tag is procedure_policy, else technical if any gold tag "
                                "is technical, else general_info",
            "situations": {s: " ".join(sc[s]["definition"].split()) for s in SITS},
            "email_situation": "the first of aggressive_tone, other_department, urgent that the email has, else none",
            "covered": "an email is covered for a configuration when the applicability labels of the layer version it "
                       "received have at least one applicable question-and-answer entry (has_applicable_qa)"},
        "consistency_study": {"emails": consistency_n, "stratified_by": ["query_type", "situation"],
                              "extra_generations": [1, 2], "configs": ["D-6L", "A-6L", "F-6L", "D-6S"]},
        "secondary_analyses": ["H7 (effect by query type and situation)", "H1 for F-6L", "H3 for A-4.1m and A-5.4m "
                               "(transfer of the revisions)", "cross-email consistency", "the D0-6L anchor",
                               "the stress sets", "every secondary endpoint"],
        "value_classes": {"order": ["harmful", "benefits", "not_worth_its_cost", "limited"],
                          "harmful": "the upper CI bound of the effect is below 0",
                          "benefits": "effect >= 10 pp and lower CI bound above 0",
                          "not_worth_its_cost": "effect < 5 pp and a higher cost per acceptable response",
                          "limited": "every other case"},
        "cost_model": config.load_yaml("cost_model.yaml"),
        "automatic_sending": {"scope": "A-6L", "signal": "routing confidence >= threshold and needs_escalation = false "
                                                         "and every deterministic check passed",
                              "threshold": "per query type, chosen on dev data as the lowest at which the Wilson lower "
                                           "bound of the primary-endpoint rate is >= 90%; a query type without such a "
                                           "threshold is never sent automatically"},
        "reviewer": {"model": sel["primary"], "rubric": sel["rubric"], "status": sel["status"],
                     "secondary": s5.get("secondary_reviewer") or sel.get("secondary"),
                     "checks_rule_version": s5["checks_validation"]["chosen"]["version"],
                     "jis_excluded": s5["checks_validation"]["chosen"]["excluded"]},
        "test_reliability": {"self_consistency_share": samples["test_self_consistency_share"],
                             "secondary_reviewer_per_config": samples["secondary_reviewer_per_config"],
                             "corrected_test_share": samples["corrected_test_share"]},
    }


def step_analysis_plan(ctx: Context) -> dict:
    import yaml  # type: ignore

    from src.guards import assert_no_test_access

    assert_no_test_access()
    plan = analysis_plan()
    head = ("# Pre-registered analysis plan, written at the end of Phase 6 before any access to the test set.\n"
            "# Generated by src/phases/phase06.py from the Phase 5 decisions and the final layer version.\n")
    overwrite_in_place(config.path("configs", "analysis_plan.yaml"),
                       head + yaml.safe_dump(plan, sort_keys=False, allow_unicode=True, width=110))
    return {"tests": plan["confirmatory_family"]["n_tests"], "configs": len(plan["configurations"])}


# ------------------------------------------------------------------------------------------
# 9. Summary, gate and step list
# ------------------------------------------------------------------------------------------


def phase_spend() -> dict:
    out = {"openai": 0.0, "anthropic": 0.0}
    for r in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if r.get("cache_hit") or not str(r.get("run_id", "")).startswith(f"p{PHASE}-"):
            continue
        out[r.get("provider")] = out.get(r.get("provider"), 0.0) + float(r.get("cost_usd") or 0)
    return {k: round(v, 4) for k, v in out.items()}


def iteration_summary(k: int) -> dict:
    err = read_json(IT(k, "errors.json"), {}) or {}
    if not err.get("active"):
        return {"iteration": k, "active": False}
    c = changes_rec(k) or {}
    d = decision(k) or {}
    by_id = {x["cluster_id"]: x for x in err["clusters"]}
    top = [{**{k2: by_id[i][k2] for k2 in ("cluster_id", "category", "situation", "tag", "query_type", "n_emails",
                                          "n_errors", "weight", "causes")}, "title": cluster_title(by_id[i])}
           for i in err["top"]]
    atts = []
    for a in c.get("attempts", []):
        reasons = Counter(r["reason"].split(":")[0].split(" (")[0] for r in a["rejected"])
        atts.append({"attempt": a["attempt"], "proposed": len(a["proposed"]), "accepted": len(a["accepted"]),
                     "rejected": len(a["rejected"]), "reviser_failed": a["reviser_failed"],
                     "rejection_reasons": dict(sorted(reasons.items())),
                     "document_gaps": len(a["document_gaps"]),
                     "actions": dict(sorted(Counter(x["action"] for x in a["accepted"]).items()))})
    used = next((a for a in c.get("attempts", []) if a["attempt"] == c.get("attempt_used")), None)
    return {"iteration": k, "active": True, "base": base(k), "version": c.get("version"),
            "units": err["n_units"], "categories": err["categories"], "attribution": err["attribution"],
            "clusters": len(err["clusters"]), "top": top, "document_gap_errors": len(err["document_gaps"]),
            "attempts": atts, "attempt_used": c.get("attempt_used"), "diff": c.get("diff"), "tokens": c.get("tokens"),
            "changes": [{"action": x["action"], "item_id": x["item_id"], "section": x["section"],
                         "clusters": x["cluster_ids"], "justification": x.get("justification") or "",
                         "applicable_dev_a": x.get("applicable_dev_a")} for x in (used or {}).get("accepted", [])],
            "decision": {k2: d.get(k2) for k2 in ("accepted", "dev_a", "dev_b", "unsupported", "reason")}}


def step_summary(ctx: Context) -> dict:
    fin = read_json(K("final.json"))
    plan = config.load_yaml("analysis_plan.yaml")
    mets = {v: version_metrics(v) for v in ["v1"] + evaluated_versions()}
    toks = {v: sum(layer_tokens(layer(v)["items"]).values()) for v in mets}
    items = {v: dict(sorted(Counter(x["type"] for x in lay.active(layer(v)["items"])).items())) for v in mets}
    iters = [iteration_summary(k) for k in range(1, iterations() + 1)]
    run = [x for x in iters if x["active"]]
    stop = "no version was accepted" if fin["final_version"] == "v1" and run else ""
    last = run[-1] if run else None
    if last and last.get("version") and last["decision"].get("accepted") and len(run) == iterations():
        reason = f"the maximum of {iterations()} iterations was reached"
    elif last:
        reason = f"iteration {last['iteration']} was rejected" + (" (no change survived the validation)"
                                                                  if not last.get("version") else " by the stopping rule")
    else:
        reason = "no iteration ran"
    out = {"iterations_max": iterations(), "iterations_run": len(run), "stop_reason": reason, "note": stop,
           "primary": primary(), "final_version": fin["final_version"], "h3_testable": fin["h3_testable"],
           "versions": [{"version": v, "tokens": toks[v], "items": items[v], "metrics": mets[v]} for v in mets],
           "budget": budget(), "iterations": iters, "routing_check": read_json(R("routing_check.json")),
           "analysis_plan": {"tests": plan["confirmatory_family"]["n_tests"],
                             "ids": [t["id"] for t in plan["confirmatory_family"]["tests"]],
                             "configurations": plan["configurations"], "test_block": plan["test_set"]["block"],
                             "test_emails": plan["test_set"]["emails"]},
           "rule": RV()["accept"], "revision_config": {k2: RV()[k2] for k2 in ("cluster_min_emails", "top_clusters",
                                                                              "changes_max", "min_applicable_dev_a")},
           "refusals": len(refusals()), "no_result": len(no_results()), "spend_usd": phase_spend(),
           "decisions": [d for d in read_jsonl(config.path("results", "logs", "decisions.jsonl")) if d.get("phase") == PHASE]}
    write_json(R("summary.json"), out)
    return {"final_version": out["final_version"], "iterations_run": out["iterations_run"]}


INPUTS = ["data/processed/dev.parquet", "data/processed/dev_stress.parquet", "data/processed/taxonomy.json",
          "knowledge/technical_doc.md", "knowledge/technical_facts.json", "knowledge/frozen.json",
          "knowledge/response_layer_v1.json", "knowledge/layer_index.json", "knowledge/applicability_dev_v1.parquet",
          "results/phase03/routers.json", "results/phase04/routing.json", "results/phase04/plan.json",
          "results/phase05/endpoint_decision.json", "results/phase05/budget_decision.json",
          "results/phase05/reviewer_selection.json", "configs/experiments.yaml", "configs/models.yaml",
          "configs/situations.yaml", "configs/cost_model.yaml"]
PROMPTS = [REVISER, "layer_trace_v1", "layer_consistency_v1", "reviewer_v1", "reviewer_correct_v1", "generator_arch_v1"]


def outputs() -> list[str]:
    outs = []
    for v in evaluated_versions():
        outs += [f"knowledge/response_layer_{v}.json", f"knowledge/response_layer_{v}.md", f"knowledge/{index_file(v)}",
                 f"knowledge/{appl_file(v)}"]
        outs += [path_of(CFG(), v, kind) for kind in ("responses", "reviews", "rule_checks", "jis")]
    for k in range(1, iterations() + 1):
        for n in ("errors.json", "changes.json", "decision.json", "metrics.json"):
            if IT(k, n).exists():
                outs.append(f"results/phase06/iteration_{k}/{n}")
    outs += ["knowledge/final.json", "knowledge/CHANGELOG.md", "configs/analysis_plan.yaml",
             "results/phase06/evolution_dev.parquet", FIGURE, "results/phase06/routing_check.json",
             "results/phase06/summary.json",
             "report/memoria/built/memoria.md", "report/memoria/built/CAS_project_memoria.docx",
             "report/memoria/built/CAS_project_memoria.pdf", "results/gates/phase06.json"]
    return outs


def step_gate(ctx: Context) -> dict:
    from src.guards import write_gate

    base_t = read_json(R("tests.json"), {}) or {}
    mem = run_pytest(PHASE, "memoria", ctx.mode)
    tests = {**(base_t.get("tests") or {}), **mem}
    ok = bool(tests) and all(t["outcome"] == "passed" for t in tests.values())
    s = read_json(R("summary.json"))
    measured = {"iterations_run": s["iterations_run"], "final_version": s["final_version"],
                "h3_testable": s["h3_testable"], "primary": s["primary"],
                "versions": {v["version"]: {"dev_a_" + s["primary"]: v["metrics"]["dev_a"][s["primary"]],
                                            "dev_b_" + s["primary"]: v["metrics"]["dev_b"][s["primary"]],
                                            "tokens": v["tokens"]} for v in s["versions"]},
                "classification_share": s["routing_check"]["classification_share"],
                "preregistered_tests": s["analysis_plan"]["tests"], "spend_usd": s["spend_usd"]}
    notes = [f"stop: {s['stop_reason']}"]
    if not s["h3_testable"]:
        notes.append("no layer revision met the stopping rule: H3 is not testable and Phase 7 runs each A "
                     "configuration once with v1")
    gate = write_gate(PHASE, "pass" if ok else "fail", tests, measured=measured, thresholds={"accept": RV()["accept"]},
                      notes=notes, run_id=ctx.run_id)
    lines = [f"revision loop: {s['iterations_run']} of at most {s['iterations_max']} iterations; stop: {s['stop_reason']}"]
    for it in s["iterations"]:
        if not it["active"]:
            continue
        d = it["decision"]
        if it.get("version"):
            lines.append(f"iteration {it['iteration']}: {it['version']} from {it['base']} with {len(it['changes'])} changes; "
                         f"{'accepted' if d['accepted'] else 'rejected'} by the stopping rule (dev-A {s['primary']} gain "
                         f"{d['dev_a']['primary_gain']:+.3f}, mean overall gain {d['dev_a']['overall_gain']:+.3f}; dev-B "
                         f"lower bound {d['dev_b']['primary_lb']:+.3f}; unsupported-claim rate {d['unsupported']['cur']:.3f} "
                         f"-> {d['unsupported']['new']:.3f})")
        else:
            lines.append(f"iteration {it['iteration']}: no change survived the validation; the iteration counts as rejected")
    lines.append(f"final layer version: {s['final_version']} (H3 {'testable' if s['h3_testable'] else 'not testable'})")
    lines.append(f"routing adjustment: not needed (classification-caused share of dev-A errors "
                 f"{s['routing_check']['classification_share']:.3f} <= {s['routing_check']['threshold']})")
    lines.append(f"analysis plan: {s['analysis_plan']['tests']} confirmatory tests, test block {s['analysis_plan']['test_block']}")
    lines += [f"{d['id']} (taken by the run, {d['step']}): {d['reason']}" for d in s.get("decisions", [])]
    record_decisions(PHASE, lines)
    used = [k for k in range(1, iterations() + 1) if active(k)]
    write_manifest(ctx, INPUTS + [f"prompts/{p}.md" for p in PROMPTS] + [f"prompts/{appl_prompt()}.md"]
                   + [f"results/phase06/iteration_{k}/error_units.json" for k in used], outputs())
    if not ok:
        raise RuntimeError(f"gate failed: {[k2 for k2, v in tests.items() if v['outcome'] != 'passed']}")
    return {"status": gate["status"], "tests": len(tests)}


def iteration_steps(k: int) -> list[Step]:
    out = [Step(f"it{k}_errors", run=step_errors(k), min_seconds=30)]
    for a in range(int(RV()["reviser_attempts"])):
        p = f"it{k}_a{a}"
        out += batch_task(PHASE, f"{p}_reviser", build_reviser(k, a), after=None)
        out.append(Step(f"{p}_apply", run=step_apply(k, a), min_seconds=30))
        out += batch_task(PHASE, f"{p}_trace", build_trace(k, a), after=None)
        out += batch_task(PHASE, f"{p}_consistency", build_consistency(k, a), after=None)
        out.append(Step(f"{p}_check", run=step_check(k, a)))
        out += batch_task(PHASE, f"{p}_appl", build_appl(k, a), after=None)
        out.append(Step(f"{p}_generality", run=step_generality(k, a)))
    out.append(Step(f"it{k}_version", run=step_version(k), min_seconds=30))
    out.append(gen_sync(k, f"it{k}_gen_flex", once=False))
    out.append(gen_batch(k, f"it{k}_gen_b0", 0))
    out.append(gen_batch(k, f"it{k}_gen_b1", 1, flex_after_unstarted=f"it{k}_gen_b0"))
    out.append(gen_sync(k, f"it{k}_gen_complete", once=True))
    out.append(gen_batch(k, f"it{k}_gen_b2", 1))
    out.append(Step(f"it{k}_responses", run=step_responses(k), min_seconds=60))
    chunk = int(RV()["review_chunk"])
    out += batch_task(PHASE, f"it{k}_reviews", build_reviews(k), after=None, chunk_size=chunk)
    out.append(p5.completion_step(f"it{k}_reviews_complete",
                                  lambda ctx, k=k: [p5.main_req(r) for r in valid_version_rows(k)]))
    out += batch_task(PHASE, f"it{k}_corrections", build_corrections(k), after=None)
    out.append(p5.completion_step(f"it{k}_corrections_complete", lambda ctx, k=k: correction_reqs(k, ctx.client.cache)))
    out.append(Step(f"it{k}_reviews_write", run=step_reviews_write(k), min_seconds=60))
    out.append(Step(f"it{k}_decide", run=step_decide(k), min_seconds=30))
    return out


def steps() -> list[Step]:
    out = []
    for k in range(1, int(config.experiments_cfg()["iterations"]["layer_revision_max"]) + 1):
        out += iteration_steps(k)
    out.append(Step("routing_check", run=step_routing_check, min_seconds=30))
    out.append(Step("evolution", run=step_evolution, min_seconds=30))
    out.append(Step("final", run=step_final))
    out.append(Step("analysis_plan", run=step_analysis_plan))
    out.append(Step("summary", run=step_summary, min_seconds=60))
    out.append(Step("tests", run=tests_step(PHASE), min_seconds=120))
    out.append(Step("memoria", run=memoria_step(PHASE), min_seconds=90))
    out.append(Step("gate", run=step_gate, min_seconds=90))
    return out
