"""Phase 2 - Simulated company: technical document, structured layer and applicability labels.

Steps: topic profiles from pool emails (batch) -> company profile -> outline of the technical
document with its shared facts table -> sections, one call each, with style checks and at most two
regenerations -> coverage check on 50 dev-A emails, with one regeneration of the sections that lack a
topic -> technical document -> fact catalogue (model extraction + typed values found by pattern) ->
structured response layer v1 (one call per tag + one call for the global items, situations and
forms) -> traceability and consistency reviews with at most two fix loops -> final layer, rendered
layer and index -> applicability labels on the dev set and the dev stress set, with a repeat on 50
emails and at most one refinement of the labelling prompt -> freeze -> summary -> validation tests ->
memoria -> gate.

Only pool emails inform the company documents; dev emails are read for the coverage check and the
applicability labels; the test pool is never read.
"""
from __future__ import annotations

import io
import json
import re
from collections import Counter
from functools import lru_cache

import numpy as np
import pandas as pd

from src import config
from src.data import prepare
from src.io_safe import overwrite_in_place, read_json, write_json
from src.knowledge import applicability as appl
from src.knowledge import document as tdoc
from src.knowledge import layer as lay
from src.llm import make_request
from src.phases.batching import batch_task, load_results, work_dir
from src.phases.common import memoria_step, record_decisions, results_dir, run_pytest, tests_step, write_manifest
from src.prompts import load as load_prompt
from src.prompts import render
from src.runner import Context, Step

PHASE = 2
P = "data/processed"
SITS = ["urgent", "other_department", "aggressive_tone"]
KINDS = ["good_practice", "company_convention"]
SEVERITIES = ["critical", "major", "minor"]
FACT_TYPES = ["email", "phone", "url", "opening_hours", "duration", "deadline", "amount", "percentage", "number",
              "channel", "contact", "named_procedure", "product", "other"]


def W(name: str):
    return work_dir(PHASE) / name


def R(name: str):
    return results_dir(PHASE) / name


def K(name: str):
    p = config.path("knowledge", name)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


@lru_cache(maxsize=1)
def MODELS() -> dict:
    return config.models_cfg()


def kc() -> dict:
    return config.experiments_cfg()["knowledge"]


def lc() -> dict:
    return kc()["layer"]


def sit_cfg() -> dict:
    return config.load_yaml("situations.yaml")


def sit_codes() -> dict[str, str]:
    return {s: sit_cfg()["situations"][s]["code"] for s in SITS}


def write_parquet(df: pd.DataFrame, p) -> None:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    overwrite_in_place(p, buf.getvalue())


def read_parquet(name: str, columns: list[str] | None = None) -> pd.DataFrame:
    df = pd.read_parquet(config.path(P, name), columns=columns)
    for c in ("raw_tags", "tags_gold", "situations"):
        if c in df.columns:
            df[c] = [list(v) if v is not None else [] for v in df[c]]
    return df


@lru_cache(maxsize=1)
def taxonomy() -> list[dict]:
    return read_json(config.path(P, "taxonomy.json"))["themes"]


def tags() -> dict[str, dict]:
    return {t["tag_id"]: t for t in taxonomy()}


@lru_cache(maxsize=1)
def pool_texts() -> dict[str, str]:
    df = read_parquet("pool.parquet", ["ticket_id", "text"])
    return dict(zip(df["ticket_id"], df["text"]))


def utility(prompt: str, system: str, user: str, schema: dict, cap: int, attempt: int, ref: dict):
    return make_request("utility", prompt, system, user, schema=schema, max_output_tokens=cap, sample_index=attempt,
                        processing="batch", models=MODELS(), template_ref=ref)


def ok_parsed(results: dict, key: str):
    v = results.get(key) or {}
    return v.get("parsed") if v.get("ok") else None


def arr(items: dict) -> dict:
    return {"type": "array", "items": items}


def obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


S = {"type": "string"}
B = {"type": "boolean"}


def _sample(ids: list[str], n: int, seed_name: str) -> list[str]:
    ids = sorted(ids)
    if len(ids) <= n:
        return ids
    rng = np.random.default_rng(prepare.derived_seed(seed_name))
    return sorted(rng.choice(ids, size=n, replace=False).tolist())


# ------------------------------------------------------------------------------------------
# 1. Topic profiles
# ------------------------------------------------------------------------------------------

PROFILE_SCHEMA = obj({"summary": S, "typical_requests": arr(S), "products_mentioned": arr(S),
                      "missing_information": arr(S)})


def topic_keys() -> list[str]:
    return [f"tag:{t['tag_id']}" for t in taxonomy()] + [f"situation:{s}" for s in SITS]


def topic_meta(key: str) -> tuple[str, str]:
    kind, k = key.split(":", 1)
    if kind == "tag":
        return tags()[k]["name"], tags()[k]["definition"]
    return lay.SITUATION_NAMES[k], " ".join(sit_cfg()["situations"][k]["definition"].split())


def step_profiles_sample(ctx: Context) -> dict:
    pool = read_parquet("pool.parquet", ["ticket_id", "tags_gold", "situations"])
    n = kc()["profile_emails"]
    out = {}
    for t in taxonomy():
        ids = pool.loc[pool["tags_gold"].map(lambda v, i=t["tag_id"]: i in v), "ticket_id"].tolist()
        out[f"tag:{t['tag_id']}"] = _sample(ids, n, f"profile_{t['tag_id']}")
    for s in SITS:
        ids = pool.loc[pool["situations"].map(lambda v, i=s: i in v), "ticket_id"].tolist()
        out[f"situation:{s}"] = _sample(ids, n, f"profile_{s}")
    write_json(W("profile_samples.json"), out)
    return {"topics": len(out), "without_pool_emails": [k for k, v in out.items() if not v]}


def build_profiles(ctx: Context, attempt: int):
    samples = read_json(W("profile_samples.json"))
    texts = pool_texts()
    chars = kc()["profile_email_chars"]
    out = []
    for key in topic_keys():
        ids = samples.get(key) or []
        if not ids:
            continue
        name, definition = topic_meta(key)
        system, user = render("topic_profile_v1", name=name, definition=definition,
                              emails=[texts[i][:chars] for i in ids])
        out.append((key, utility("topic_profile_v1", system, user, PROFILE_SCHEMA, 2000, attempt, {"topic": key})))
    return out


def profiles() -> dict[str, dict]:
    res = load_results(PHASE, "topic_profiles")
    samples = read_json(W("profile_samples.json"))
    out = {}
    for key in topic_keys():
        name, definition = topic_meta(key)
        p = ok_parsed(res, key)
        if p is None:
            p = {"summary": definition, "typical_requests": [], "products_mentioned": [], "missing_information": [],
                 "from_definition_only": True}
        out[key] = {"key": key, "name": name, "definition": definition, "emails": len(samples.get(key) or []), **p}
    return out


def step_profiles_write(ctx: Context) -> dict:
    pr = profiles()
    write_json(R("topic_profiles.json"), {"profiles": list(pr.values())})
    missing = [k for k, v in pr.items() if v.get("from_definition_only")]
    return {"profiles": len(pr), "from_definition_only": missing}


def topic_view(key: str) -> dict:
    p = profiles()[key]
    t = tags().get(key[4:]) if key.startswith("tag:") else None
    return {"tag_id": key.split(":", 1)[1], "name": p["name"], "definition": p["definition"],
            "query_type": t["query_type"] if t else "situation", "code": t["code"] if t else sit_codes()[key[10:]],
            "requests": p["typical_requests"], "missing": p["missing_information"], "products": p["products_mentioned"],
            "summary": p["summary"]}


# ------------------------------------------------------------------------------------------
# Generic attempt chain: generate -> (check) -> evaluate, regenerating items with problems
# ------------------------------------------------------------------------------------------


def chain_steps(name: str, n: int, after: list[str], build_attempt, eval_attempt, build_check=None) -> list[Step]:
    out: list[Step] = []
    prev = list(after)
    for k in range(n):
        out += batch_task(PHASE, f"{name}_{k}", build_attempt(k), after=prev)
        last = f"{name}_{k}_retry"
        if build_check is not None:
            out += batch_task(PHASE, f"{name}_check_{k}", build_check(k), after=[last])
            last = f"{name}_check_{k}_retry"
        out.append(Step(f"{name}_eval_{k}", run=eval_attempt(k), after=[last]))
        prev = [f"{name}_eval_{k}"]
    return out


def eval_path(name: str, k: int):
    return W(f"{name}_eval_{k}.json")


def needing(name: str, k: int) -> dict[str, list[str]]:
    """Items whose best version after attempt k-1 still has problems (with the problems)."""
    if k == 0:
        return {}
    prev = read_json(eval_path(name, k - 1), {}) or {}
    return {key: v["problems"] for key, v in prev.items() if v.get("problems")}


def merge_best(name: str, k: int, keys: list[str], problems_of) -> dict:
    """Best version per item after attempt k: a regenerated version replaces the previous one when
    it is valid and has no more problems."""
    prev = read_json(eval_path(name, k - 1), {}) or {} if k > 0 else {}
    res = load_results(PHASE, f"{name}_{k}")
    best = {}
    for key in keys:
        old = prev.get(key)
        p = ok_parsed(res, key)
        if p is not None:
            probs = problems_of(key, p, k)
            if old is None or len(probs) <= len(old.get("problems") or []):
                best[key] = {"attempt": k, "parsed": p, "problems": probs}
                continue
        if old is not None:
            best[key] = old
        else:
            best[key] = {"attempt": k, "parsed": None, "problems": ["no valid output"]}
    return best


def feedback_text(problems: list[str]) -> str:
    return "\n".join(f"- {p}" for p in problems)


# ------------------------------------------------------------------------------------------
# 2. Company profile
# ------------------------------------------------------------------------------------------


def departments() -> list[str]:
    return ["Customer Support"] + list(sit_cfg()["other_department_queues"])


def desks() -> list[str]:
    q = read_parquet("pool.parquet", ["queue"])["queue"]
    other = set(sit_cfg()["other_department_queues"])
    return sorted(x for x in q.unique() if x not in other)


def company_schema() -> dict:
    return obj({"name": S, "sector": S, "one_line_profile": S,
                "product_lines": arr(obj({"name": S, "description": S})),
                "departments": arr(obj({"name": {"type": "string", "enum": departments()}, "scope": S})),
                "channels": arr(S), "opening_hours": S, "profile_markdown": S})


def build_company(k: int):
    def build(ctx: Context, attempt: int):
        need = needing("company", k)
        if k > 0 and "company" not in need:
            return []
        prof = [topic_view(key) for key in topic_keys() if key.startswith("tag:")]
        system, user = render("company_profile_v1", departments=departments(), desks=desks(), profiles=prof,
                              feedback=feedback_text(need.get("company", [])))
        return [("company", utility("company_profile_v1", system, user, company_schema(), 4000, attempt + 2 * k,
                                    {"attempt": k}))]
    return build


def company_problems(key: str, p: dict, k: int) -> list[str]:
    probs = []
    t = tdoc.tokens(p["profile_markdown"])
    if t > kc()["company_profile_max_tokens"]:
        probs.append(f"profile_markdown has {t} tokens; it must have at most {kc()['company_profile_max_tokens']}")
    names = sorted(d["name"] for d in p["departments"])
    if names != sorted(departments()):
        probs.append(f"departments must be exactly: {', '.join(departments())}")
    if not 4 <= len(p["product_lines"]) <= 6:
        probs.append("there must be 4 to 6 product lines")
    vals = [v for v in tdoc.extract_values(p["profile_markdown"]) if v["type"] in ("email", "url", "phone")]
    if vals:
        probs.append("profile_markdown must not contain e-mail addresses, URLs or phone numbers")
    if not p["name"].strip() or p["name"].strip() not in p["profile_markdown"]:
        probs.append("profile_markdown must name the company")
    return probs


def eval_company(k: int):
    def run(ctx: Context) -> dict:
        best = merge_best("company", k, ["company"], company_problems)
        write_json(eval_path("company", k), best)
        return {"attempt": best["company"]["attempt"], "problems": len(best["company"]["problems"])}
    return run


def company() -> dict:
    return read_json(K("company.json"))


def step_company_write(ctx: Context) -> dict:
    n = kc()["generation_attempts"]
    best = read_json(eval_path("company", n - 1))["company"]
    p = best["parsed"]
    if p is None:
        raise RuntimeError("no valid company profile")
    md = p["profile_markdown"].strip() + "\n"
    overwrite_in_place(K("company_profile.md"), md)
    write_json(K("company.json"), {**{k: v for k, v in p.items() if k != "profile_markdown"},
                                   "profile_tokens": tdoc.tokens(md), "attempt": best["attempt"],
                                   "problems": best["problems"]})
    return {"name": p["name"], "tokens": tdoc.tokens(md), "problems": best["problems"]}


def company_profile_md() -> str:
    return K("company_profile.md").read_text(encoding="utf-8").strip()


# ------------------------------------------------------------------------------------------
# 3a. Outline and shared facts table
# ------------------------------------------------------------------------------------------


def outline_schema() -> dict:
    ids = [t["tag_id"] for t in taxonomy()]
    return obj({"sections": arr(obj({"title": S, "purpose": S, "covers_tags": arr({"type": "string", "enum": ids}),
                                     "target_tokens": {"type": "integer"}})),
                "facts": arr(obj({"key": S, "value": S, "type": {"type": "string", "enum": FACT_TYPES},
                                  "description": S}))})


def build_outline(k: int):
    def build(ctx: Context, attempt: int):
        need = needing("outline", k)
        if k > 0 and "outline" not in need:
            return []
        c = kc()
        topics = [topic_view(key) for key in topic_keys() if key.startswith("tag:")]
        system, user = render("td_outline_v1", company_profile=company_profile_md(), n_min=c["td_sections"][0],
                              n_max=c["td_sections"][1], t_min=c["td_section_tokens"][0], t_max=c["td_section_tokens"][1],
                              t_total=c["td_target_total"], departments=departments(), topics=topics,
                              feedback=feedback_text(need.get("outline", [])))
        return [("outline", utility("td_outline_v1", system, user, outline_schema(), 8000, attempt + 2 * k,
                                    {"attempt": k}))]
    return build


def outline_problems(key: str, p: dict, k: int) -> list[str]:
    c = kc()
    probs = []
    n = len(p["sections"])
    if not c["td_sections"][0] <= n <= c["td_sections"][1]:
        probs.append(f"the outline has {n} sections; it needs {c['td_sections'][0]} to {c['td_sections'][1]}")
    covered = {t for s in p["sections"] for t in s["covers_tags"]}
    missing = [t["tag_id"] for t in taxonomy() if t["tag_id"] not in covered]
    if missing:
        probs.append("these topics are not covered by any section: " + ", ".join(missing))
    if len(p["facts"]) < 15:
        probs.append("the facts table needs at least 25 facts")
    titles = [s["title"].strip().lower() for s in p["sections"]]
    if len(set(titles)) != len(titles):
        probs.append("section titles must be unique")
    return probs


def eval_outline(k: int):
    def run(ctx: Context) -> dict:
        best = merge_best("outline", k, ["outline"], outline_problems)
        write_json(eval_path("outline", k), best)
        return {"attempt": best["outline"]["attempt"], "problems": len(best["outline"]["problems"])}
    return run


def step_outline_write(ctx: Context) -> dict:
    """Section identifiers TD-01.., targets scaled to the planned total within the section limits."""
    c = kc()
    best = read_json(eval_path("outline", c["generation_attempts"] - 1))["outline"]
    p = best["parsed"]
    if p is None:
        raise RuntimeError("no valid outline")
    lo, hi = c["td_section_tokens"]
    raw = [max(1, int(s["target_tokens"])) for s in p["sections"]]
    scale = c["td_target_total"] / sum(raw)
    targets = [int(min(hi, max(lo, round(r * scale / 10) * 10))) for r in raw]
    secs = [{"td_section": tdoc.td_id(i), "title": s["title"].strip(), "purpose": s["purpose"].strip(),
             "covers_tags": sorted(dict.fromkeys(s["covers_tags"])), "target_tokens": t}
            for i, (s, t) in enumerate(zip(p["sections"], targets), 1)]
    facts, seen = [], set()
    for f in p["facts"]:
        v = f["value"].strip()
        if v and v not in seen:
            seen.add(v)
            facts.append({"key": f["key"].strip(), "value": v, "type": f["type"], "description": f["description"].strip()})
    write_json(W("outline.json"), {"sections": secs, "facts": facts, "attempt": best["attempt"],
                                   "problems": best["problems"]})
    return {"sections": len(secs), "facts": len(facts), "targets_total": sum(targets)}


def outline() -> dict:
    return read_json(W("outline.json"))


# ------------------------------------------------------------------------------------------
# 3b. Sections of the technical document, style checks and regenerations
# ------------------------------------------------------------------------------------------

SECTION_SCHEMA = obj({"markdown": S, "new_facts": arr(obj({"key": S, "value": S,
                                                           "type": {"type": "string", "enum": FACT_TYPES},
                                                           "description": S}))})
STYLE_SCHEMA = obj({"qa_format": B, "response_instructions": B, "evidence": S})
LENGTH_MARK = "[document length]"


def words_for(n_tokens: int) -> int:
    return int(round(n_tokens * kc()["words_per_token"] / 10) * 10)


def section_ids() -> list[str]:
    return [s["td_section"] for s in outline()["sections"]]


def sec_meta(sid: str) -> dict:
    return next(s for s in outline()["sections"] if s["td_section"] == sid)


def section_request(sec: dict, sample_index: int, feedback: str, round_tag: str):
    o = outline()
    topics = [topic_view(f"tag:{t}") for t in sec["covers_tags"]]
    system, user = render("td_section_v1", company_profile=company_profile_md(), outline=o["sections"], facts=o["facts"],
                          section=sec, words=words_for(sec["target_tokens"]), topics=topics, feedback=feedback)
    return utility("td_section_v1", system, user, SECTION_SCHEMA, 6000, sample_index,
                   {"td_section": sec["td_section"], "round": round_tag})


def build_sections(k: int):
    def build(ctx: Context, attempt: int):
        need = needing("td_sections", k)
        out = []
        for sec in outline()["sections"]:
            sid = sec["td_section"]
            if k > 0 and sid not in need:
                continue
            out.append((sid, section_request(sec, attempt + 2 * k, feedback_text(need.get(sid, [])), f"attempt{k}")))
        return out
    return build


def style_requests(gen_name: str, attempt: int):
    res = load_results(PHASE, gen_name)
    out = []
    for sid in section_ids():
        p = ok_parsed(res, sid)
        if p is None:
            continue
        system, user = render("td_style_check_v1", text=tdoc.clean_body(p["markdown"], sec_meta(sid)["title"]))
        out.append((sid, utility("td_style_check_v1", system, user, STYLE_SCHEMA, 1000, attempt, {"td_section": sid})))
    return out


def build_style(k: int):
    def build(ctx: Context, attempt: int):
        return style_requests(f"td_sections_{k}", attempt)
    return build


def section_problems_with(sid: str, p: dict, style: dict | None) -> list[str]:
    sec = sec_meta(sid)
    body = tdoc.clean_body(p["markdown"], sec["title"])
    probs = []
    t = tdoc.tokens(tdoc.section_block(sid, sec["title"], body))
    lo, hi = kc()["td_section_tolerance"]
    target = sec["target_tokens"]
    if t < lo * target:
        probs.append(f"the section is too short (about {words_for(t)} words); it should have about {words_for(target)} words")
    if t > hi * target:
        probs.append(f"the section is too long (about {words_for(t)} words); it should have about {words_for(target)} words")
    probs += [f"the section must not be written this way: {f}" for f in tdoc.style_flags(body)]
    if style:
        if style.get("qa_format"):
            probs.append(f"the section is written as questions and answers ({style.get('evidence', '')}); write it as ordinary documentation")
        if style.get("response_instructions"):
            probs.append("the section tells employees how to word responses to customers "
                         f"({style.get('evidence', '')}); describe only what employees do")
    return probs


def bodies_of(best: dict) -> dict[str, str]:
    return {sid: tdoc.clean_body(v["parsed"]["markdown"], sec_meta(sid)["title"]) for sid, v in best.items()
            if v.get("parsed")}


def doc_from_bodies(bodies: dict[str, str]) -> str:
    secs = [{"td_section": s["td_section"], "title": s["title"], "markdown": bodies[s["td_section"]]}
            for s in outline()["sections"] if s["td_section"] in bodies]
    return tdoc.assemble(company()["name"], secs)


def eval_sections(k: int):
    def run(ctx: Context) -> dict:
        style = load_results(PHASE, f"td_sections_check_{k}")
        best = merge_best("td_sections", k, section_ids(),
                          lambda sid, p, kk: section_problems_with(sid, p, ok_parsed(style, sid)))
        for v in best.values():
            v["problems"] = [x for x in v["problems"] if not x.startswith(LENGTH_MARK)]
        bodies = bodies_of(best)
        total = tdoc.tokens(doc_from_bodies(bodies))
        lo, hi = kc()["td_total_tokens"]
        prev = read_json(eval_path("td_sections", k - 1), {}) or {} if k > 0 else {}
        if (total < lo or total > hi) and len(bodies) == len(best):
            for sid, v in best.items():
                sec = sec_meta(sid)
                t = tdoc.tokens(tdoc.section_block(sid, sec["title"], bodies[sid]))
                ratio = t / sec["target_tokens"]
                if not ((total < lo and ratio < 1.0) or (total > hi and ratio > 1.0)):
                    continue
                again = any(x.startswith(LENGTH_MARK) for x in (prev.get(sid) or {}).get("problems", []))
                if again:
                    # a second length request states the current and the required length as a hard limit
                    v["problems"].append(f"{LENGTH_MARK} the whole document has {total} tokens and must have {lo} to {hi}; "
                                         f"this section is still too {'short' if total < lo else 'long'}: it has about "
                                         f"{words_for(t)} words and must have {'at least' if total < lo else 'at most'} "
                                         f"{words_for(sec['target_tokens'])} words")
                else:
                    v["problems"].append(f"{LENGTH_MARK} the whole document has {total} tokens and must have {lo} to {hi}; "
                                         f"make this section {'longer' if total < lo else 'shorter'}: about "
                                         f"{words_for(sec['target_tokens'])} words")
        write_json(eval_path("td_sections", k), best)
        return {"total_tokens": total, "with_problems": sorted(s for s, v in best.items() if v["problems"])}
    return run


def step_td_select(ctx: Context) -> dict:
    """The best version of each section; if the document is still outside its length range, each
    section takes its shortest (or longest) version without problems among all attempts."""
    n = kc()["generation_attempts"]
    best = read_json(eval_path("td_sections", n - 1))
    bad = [s for s, v in best.items() if not v.get("parsed")]
    if bad:
        raise RuntimeError(f"sections without a valid version: {bad}")
    bodies = bodies_of(best)
    lo, hi = kc()["td_total_tokens"]
    total = tdoc.tokens(doc_from_bodies(bodies))
    length_rule = None
    if not lo <= total <= hi:
        clean: dict[str, list[tuple[int, int, str]]] = {}
        for k in range(n):
            res, style = load_results(PHASE, f"td_sections_{k}"), load_results(PHASE, f"td_sections_check_{k}")
            for sid in section_ids():
                p = ok_parsed(res, sid)
                if p is not None and not section_problems_with(sid, p, ok_parsed(style, sid)):
                    b = tdoc.clean_body(p["markdown"], sec_meta(sid)["title"])
                    clean.setdefault(sid, []).append((tdoc.tokens(b), k, b))
        for sid, vs in clean.items():
            pick = min(vs) if total > hi else max(vs)
            bodies[sid] = pick[2]
            best[sid] = {**best[sid], "attempt": pick[1]}
        length_rule = "shortest" if total > hi else "longest"
    write_json(W("td_draft.json"), {"bodies": bodies, "attempts": {s: v["attempt"] for s, v in best.items()},
                                    "problems": {s: v["problems"] for s, v in best.items() if v["problems"]},
                                    "length_rule": length_rule})
    doc = doc_from_bodies(bodies)
    overwrite_in_place(W("td_draft.md"), doc)
    return {"tokens": tdoc.tokens(doc), "length_rule": length_rule,
            "sections_with_problems": sum(1 for v in best.values() if v["problems"])}


# ------------------------------------------------------------------------------------------
# Coverage check on dev-A emails (the document must support the email's main request)
# ------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def dev_frame() -> pd.DataFrame:
    return read_parquet("dev.parquet", ["ticket_id", "text", "tags_gold", "situations", "dev_part"])


def coverage_ids() -> list[str]:
    d = dev_frame()
    return _sample(d.loc[d["dev_part"] == "A", "ticket_id"].tolist(), kc()["coverage_emails"], "td_coverage")


def coverage_schema(td_ids: list[str]) -> dict:
    return obj({"relevant_sections": arr({"type": "string", "enum": td_ids}), "has_relevant_section": B, "missing_topic": S})


def build_coverage(doc_file: str):
    def build(ctx: Context, attempt: int):
        doc = W(doc_file).read_text(encoding="utf-8")
        td_ids = list(tdoc.split_sections(doc))
        texts = dict(zip(dev_frame()["ticket_id"], dev_frame()["text"]))
        out = []
        for tid in coverage_ids():
            system, user = render("td_coverage_v1", document=doc, email=texts[tid])
            out.append((tid, utility("td_coverage_v1", system, user, coverage_schema(td_ids), 1000, attempt,
                                     {"ticket_id": tid, "document": doc_file})))
        return out
    return build


def coverage_result(name: str) -> dict:
    res = load_results(PHASE, name)
    rows = []
    for tid in coverage_ids():
        p = ok_parsed(res, tid)
        rows.append({"ticket_id": tid, "ok": p is not None, "covered": bool(p and p["has_relevant_section"]),
                     "relevant_sections": (p or {}).get("relevant_sections", []),
                     "missing_topic": (p or {}).get("missing_topic", "")})
    rate = sum(r["covered"] for r in rows) / max(1, len(rows))
    return {"n": len(rows), "covered": sum(r["covered"] for r in rows), "rate": rate, "rows": rows}


def step_coverage_eval(ctx: Context) -> dict:
    """If coverage misses its target, the section that covers most gold tags of each uncovered email is
    regenerated once with the missing topics."""
    cov = coverage_result("td_coverage_0")
    regen: dict[str, list[str]] = {}
    if cov["rate"] < kc()["coverage_target"]:
        gold = dict(zip(dev_frame()["ticket_id"], dev_frame()["tags_gold"]))
        for r in cov["rows"]:
            if r["covered"] or not r["ok"]:
                continue
            tg = set(gold[r["ticket_id"]])
            cands = [(len(tg & set(s["covers_tags"])), -i, s["td_section"]) for i, s in enumerate(outline()["sections"])]
            n, _, sid = max(cands)
            if n > 0 and r["missing_topic"].strip():
                regen.setdefault(sid, []).append(r["missing_topic"].strip())
    write_json(W("coverage_regen.json"), {"rate_before": cov["rate"], "regenerate": regen})
    return {"rate": round(cov["rate"], 4), "regenerate": sorted(regen)}


def build_sections_cov(ctx: Context, attempt: int):
    regen = read_json(W("coverage_regen.json"))["regenerate"]
    out = []
    for sid, topics in sorted(regen.items()):
        fb = ("- the documentation lacks information employees need for these customer topics; this section must "
              "also document them: " + "; ".join(sorted(set(topics))))
        out.append((sid, section_request(sec_meta(sid), attempt + 6, fb, "coverage")))
    return out


def build_style_cov(ctx: Context, attempt: int):
    return style_requests("td_sections_cov", attempt)


def step_cov_select(ctx: Context) -> dict:
    draft = read_json(W("td_draft.json"))
    bodies = dict(draft["bodies"])
    res = load_results(PHASE, "td_sections_cov")
    style = load_results(PHASE, "td_style_cov")
    accepted, rejected = [], []
    for sid in sorted(read_json(W("coverage_regen.json"))["regenerate"]):
        p = ok_parsed(res, sid)
        if p is not None and not section_problems_with(sid, p, ok_parsed(style, sid)):
            bodies[sid] = tdoc.clean_body(p["markdown"], sec_meta(sid)["title"])
            accepted.append(sid)
        else:
            rejected.append(sid)
    doc = doc_from_bodies(bodies)
    lo, hi = kc()["td_total_tokens"]
    if accepted and not lo <= tdoc.tokens(doc) <= hi:
        bodies, rejected, accepted = dict(draft["bodies"]), rejected + accepted, []
        doc = doc_from_bodies(bodies)
    write_json(W("td_final.json"), {"bodies": bodies, "coverage_accepted": accepted, "coverage_rejected": rejected})
    overwrite_in_place(W("td_final_draft.md"), doc)
    return {"accepted": accepted, "rejected": rejected, "tokens": tdoc.tokens(doc)}


def step_td_final(ctx: Context) -> dict:
    doc = W("td_final_draft.md").read_text(encoding="utf-8")
    overwrite_in_place(K("technical_doc.md"), doc)
    cov = coverage_result("td_coverage_1")
    cov["rate_before_regeneration"] = read_json(W("coverage_regen.json"))["rate_before"]
    write_json(R("td_coverage.json"), cov)
    secs = tdoc.split_sections(doc)
    rows = [{"td_section": sid, "title": s["title"], "tokens": tdoc.tokens(s["text"]),
             "target_tokens": sec_meta(sid)["target_tokens"], "covers_tags": sec_meta(sid)["covers_tags"]}
            for sid, s in secs.items()]
    write_json(R("td_sections.json"), {"sections": rows, "tokens": tdoc.tokens(doc)})
    return {"tokens": tdoc.tokens(doc), "sections": len(rows), "coverage": round(cov["rate"], 4)}


def td_text() -> str:
    return K("technical_doc.md").read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def td_ids() -> list[str]:
    return list(tdoc.split_sections(td_text()))


# ------------------------------------------------------------------------------------------
# 4. Fact catalogue
# ------------------------------------------------------------------------------------------

FACTS_SCHEMA = obj({"facts": arr(obj({"type": {"type": "string", "enum": FACT_TYPES}, "value": S, "description": S}))})


def build_facts(ctx: Context, attempt: int):
    out = []
    for sid, s in tdoc.split_sections(td_text()).items():
        system, user = render("td_facts_v1", td_section=sid, text=s["text"])
        out.append((sid, utility("td_facts_v1", system, user, FACTS_SCHEMA, 6000, attempt, {"td_section": sid})))
    return out


def step_catalogue(ctx: Context) -> dict:
    res = load_results(PHASE, "td_facts")
    facts: list[dict] = []
    seen: set = set()
    dropped = 0
    for sid, s in tdoc.split_sections(td_text()).items():
        text = s["text"]
        for f in (ok_parsed(res, sid) or {"facts": []})["facts"]:
            v = f["value"].strip()
            if not v or v not in text:
                dropped += 1
                continue
            if (sid, v) in seen:
                continue
            seen.add((sid, v))
            facts.append({"td_section": sid, "type": f["type"], "value": v, "description": f["description"].strip(),
                          "source": "model"})
        norm = [tdoc.norm_value(x["value"]) for x in facts if x["td_section"] == sid]
        for m in tdoc.extract_values(text):
            if (sid, m["value"]) in seen or tdoc.value_covered(m["value"], norm):
                continue
            seen.add((sid, m["value"]))
            facts.append({"td_section": sid, "type": m["type"], "value": m["value"],
                          "description": tdoc.context_of(text, m["start"], m["end"]), "source": "pattern"})
            norm.append(tdoc.norm_value(m["value"]))
    for i, f in enumerate(facts, 1):
        f["fact_id"] = f"F-{i:04d}"
    facts = [{"fact_id": f["fact_id"], **{k: v for k, v in f.items() if k != "fact_id"}} for f in facts]
    out = {"facts": facts, "counts": {"model": sum(f["source"] == "model" for f in facts),
                                      "pattern": sum(f["source"] == "pattern" for f in facts),
                                      "model_values_not_verbatim": dropped},
           "types": dict(sorted(Counter(f["type"] for f in facts).items()))}
    write_json(K("technical_facts.json"), out)
    return out["counts"]


def catalogue_norm() -> tuple[list[str], set[str]]:
    vals = [tdoc.norm_value(f["value"]) for f in read_json(K("technical_facts.json"))["facts"]]
    return vals, set(vals)


# ------------------------------------------------------------------------------------------
# 5. Structured response layer v1
# ------------------------------------------------------------------------------------------

GLOBAL_TOPICS = ("addressing every request, asking for missing information, no promises beyond the documented "
                 "policies, privacy and verification of the account owner, the conditions for escalation, never "
                 "asking for passwords or full card numbers; urgent requests, requests for another department and "
                 "aggressive customers; and the forms and language of every response (structure, register, "
                 "greeting, closing, vocabulary)")
SITUATION_FOCUS = {
    "urgent": "Acknowledge the urgency and state the service-level time of the priority as the documentation gives it.",
    "other_department": "Redirect the customer to the responsible department and give its contact from the "
                        "department directory of the documentation.",
    "aggressive_tone": "De-escalate: stay calm, courteous and factual, acknowledge the frustration without "
                       "accepting abuse, and still answer every request.",
}


def keys() -> list[str]:
    return lay.section_keys(taxonomy(), SITS)


def budget() -> dict:
    return lay.budget_limits(lc(), len(taxonomy()), len(SITS))


def v1_limit(key: str) -> int:
    return lay.limit_of(key, budget()["v1_limits"])


def src_schema() -> dict:
    return arr({"type": "string", "enum": td_ids()})


def gl_schema() -> dict:
    return obj({"text": S, "kind": {"type": "string", "enum": KINDS}, "severity": {"type": "string", "enum": SEVERITIES},
                "pattern": S, "pattern_example": S, "sources": src_schema()})


def tag_schema() -> dict:
    qa = obj({"question": S, "answer": S, "info_to_request": arr(S), "escalate": B,
              "kind": {"type": "string", "enum": KINDS}, "severity": {"type": "string", "enum": SEVERITIES},
              "sources": src_schema()})
    return obj({"qa": arr(qa), "guidelines": arr(gl_schema())})


def global_schema() -> dict:
    return obj({"global": arr(gl_schema()), **{s: arr(gl_schema()) for s in SITS}, "forms": arr(gl_schema())})


def layer_vars() -> dict:
    return {"company_profile": company_profile_md(), "document": td_text()}


def build_layer_write(ctx: Context, attempt: int):
    c = lc()
    lim = budget()["v1_limits"]
    out = []
    for t in taxonomy():
        tv = topic_view(f"tag:{t['tag_id']}")
        system, user = render("layer_v1", task="write_tag", tag=t, requests=tv["requests"], missing=tv["missing"],
                              qa_min=c["qa_per_tag"][0], qa_max=min(c["qa_per_tag"][1], 5), global_topics=GLOBAL_TOPICS,
                              limit=lim["tag"], words=words_for(lim["tag"]), **layer_vars())
        out.append((f"tag:{t['tag_id']}", utility("layer_v1", system, user, tag_schema(), 4000, attempt,
                                                 {"section": f"tag:{t['tag_id']}", "task": "write_tag"})))
    sc = sit_cfg()["situations"]
    situations = [{"id": s, "code": sit_codes()[s], "definition": " ".join(sc[s]["definition"].split()),
                   "focus": SITUATION_FOCUS[s]} for s in SITS]
    system, user = render("layer_v1", task="write_global", g_min=c["global_guidelines"][0], g_max=c["global_guidelines"][1],
                          s_min=c["situation_guidelines_min"], f_min=c["forms"][0], f_max=c["forms"][1], limits=lim,
                          situations=situations, **layer_vars())
    out.append(("global", utility("layer_v1", system, user, global_schema(), 6000, attempt,
                                  {"section": "global", "task": "write_global"})))
    return out


def draft_path(k: int):
    return W(f"layer_draft_{k}.json")


def draft(k: int) -> list[dict]:
    return read_json(draft_path(k))["items"]


def step_layer_draft0(ctx: Context) -> dict:
    res = load_results(PHASE, "layer_write")
    items: list[dict] = []
    for t in taxonomy():
        p = ok_parsed(res, f"tag:{t['tag_id']}")
        if p is None:
            raise RuntimeError(f"no valid layer section for {t['tag_id']}")
        items += lay.items_from_tag(t, p)
    p = ok_parsed(res, "global")
    if p is None:
        raise RuntimeError("no valid global layer section")
    items += lay.items_from_global(p, sit_codes())
    write_json(draft_path(0), {"items": items, "log": []})
    return {"items": len(items), "by_type": dict(Counter(x["type"] for x in items))}


def section_items(items: list[dict], key: str) -> list[dict]:
    return [x for x in lay.active(items) if x["section"] == key]


def count_problem(key: str, sec: list[dict]) -> str | None:
    c = lc()
    kind = lay.section_kind(key)
    if kind == "tag":
        n = sum(x["type"] == "qa" for x in sec)
        lo, hi = c["qa_per_tag"]
        if n < lo or n > hi:
            return f"the section has {n} question-and-answer entries; it needs {lo} to {hi}"
    elif kind == "situation":
        if len(sec) < c["situation_guidelines_min"]:
            return f"the section has {len(sec)} guidelines; it needs at least {c['situation_guidelines_min']}"
    elif kind == "global":
        if len(sec) < c["global_guidelines"][0]:
            return f"the section has {len(sec)} global guidelines; it needs at least {c['global_guidelines'][0]}"
    elif len(sec) < c["forms"][0]:
        return f"the section has {len(sec)} form items; it needs at least {c['forms'][0]}"
    return None


def value_failures(it: dict, cat: tuple[list[str], set[str]]) -> list[str]:
    return [v["value"] for v in tdoc.extract_values(lay.item_text(it))
            if not tdoc.value_covered(v["value"], cat[0], cat[1])]


def det_problems(items: list[dict]) -> dict[str, list[dict]]:
    """Deterministic problems per section: counts, token limit, patterns and values not in the catalogue."""
    cat = catalogue_norm()
    toks = lay.section_tokens(items, taxonomy(), sit_codes(), keys())
    out: dict[str, list[dict]] = {}
    for key in keys():
        sec = section_items(items, key)
        probs = []
        cp = count_problem(key, sec)
        if cp:
            probs.append({"item_id": None, "kind": "count", "message": cp})
        if toks[key] > v1_limit(key):
            probs.append({"item_id": None, "kind": "budget",
                          "message": f"the section has {toks[key]} tokens; it must stay within {v1_limit(key)} tokens "
                                     f"(about {words_for(v1_limit(key))} words): shorten every item to its essentials "
                                     "(one short sentence per answer or guideline, at most three pieces of information "
                                     "to ask for) and remove the least important items above the minimum"})
        for it in sec:
            rp = lay.regex_problem(it)
            if rp:
                probs.append({"item_id": it["item_id"], "kind": "regex", "message": rp})
            for v in value_failures(it, cat):
                probs.append({"item_id": it["item_id"], "kind": "value",
                              "message": f"{it['item_id']}: the value \"{v}\" is not written this way in the technical "
                                         "documentation"})
        out[key] = probs
    return out


def trace_card(it: dict) -> str:
    return lay.render_item(it) + f"\n  Sources: {', '.join(it['sources']) or 'none'}."


def fix_card(it: dict) -> str:
    s = trace_card(it) + f" Kind: {it['kind']}. Severity: {it['severity']}."
    if it.get("pattern"):
        s += f" Pattern: {it['pattern']} (example: {it['pattern_example']})."
    return s


def trace_schema(ids: list[str]) -> dict:
    return obj({"claims": arr(obj({"item_id": {"type": "string", "enum": ids}, "claim": S, "supported": B,
                                   "td_section": S, "evidence": S}))})


def build_trace(k: int):
    def build(ctx: Context, attempt: int):
        items = draft(k)
        out = []
        for key in keys():
            sec = section_items(items, key)
            if not sec:
                continue
            system, user = render("layer_trace_v1", document=td_text(), items=[trace_card(x) for x in sec])
            out.append((key, utility("layer_trace_v1", system, user, trace_schema([x["item_id"] for x in sec]), 6000,
                                     attempt, {"section": key, "draft": k})))
        return out
    return build


def consistency_schema(ids: list[str]) -> dict:
    return obj({"issues": arr(obj({"item_ids": arr({"type": "string", "enum": ids}),
                                   "type": {"type": "string", "enum": ["contradiction", "duplicate", "impossible"]},
                                   "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                                   "description": S}))})


def layer_doc(items: list[dict], version: str = "draft") -> dict:
    return {"version": version, "company": company()["name"], "technical_doc_sha256": config.sha256_text(td_text()),
            "sections": [], "items": items}


def build_consistency(k: int):
    def build(ctx: Context, attempt: int):
        items = draft(k)
        text = lay.render_layer(layer_doc(items), taxonomy(), sit_codes(), keys())
        system, user = render("layer_consistency_v1", document=td_text(), layer=text)
        return [("layer", utility("layer_consistency_v1", system, user,
                                  consistency_schema([x["item_id"] for x in lay.active(items)]), 6000, attempt,
                                  {"draft": k}))]
    return build


def review_path(k: int):
    return W(f"layer_review_{k}.json")


def step_review(k: int):
    def run(ctx: Context) -> dict:
        items = draft(k)
        sec_of = {x["item_id"]: x["section"] for x in lay.active(items)}
        problems: dict[str, list[str]] = {key: [] for key in keys()}
        trace = load_results(PHASE, f"layer_trace_{k}")
        before = set((read_json(review_path(k - 1), {}) or {}).get("unsupported", {})) if k > 0 else set()
        unsupported: dict[str, list[dict]] = {}
        claims: dict[str, list[dict]] = {}
        missing = []
        for key in keys():
            if not section_items(items, key):
                continue
            p = ok_parsed(trace, key)
            if p is None:
                missing.append(key)
                continue
            for c in p["claims"]:
                claims.setdefault(c["item_id"], []).append(c)
                if not c["supported"] or c["td_section"].strip() not in td_ids():
                    unsupported.setdefault(c["item_id"], []).append(c)
                    msg = (f"{c['item_id']}: the claim \"{c['claim']}\" is not stated in the technical documentation "
                           f"({c['evidence']})")
                    if c["item_id"] in before:
                        # an item flagged again gets an explicit way to fix it
                        msg += ("; the item was already flagged: state only what the documentation says, or, if this is "
                                "general support practice rather than a fact about the company, word it as general "
                                "guidance and do not present it as a company rule, policy or procedure")
                    problems[sec_of[c["item_id"]]].append(msg)
        det = det_problems(items)
        for key, ps in det.items():
            problems[key] += [p["message"] for p in ps]
        cons = ok_parsed(load_results(PHASE, f"layer_consistency_{k}"), "layer")
        issues = []
        for iss in (cons or {"issues": []})["issues"]:
            ids = [i for i in iss["item_ids"] if i in sec_of]
            if not ids:
                continue
            issues.append({**iss, "item_ids": ids})
            if iss["confidence"] == "low":
                continue
            if iss["type"] == "duplicate" and len(ids) > 1:
                problems[sec_of[ids[-1]]].append(f"{ids[-1]}: it duplicates {', '.join(ids[:-1])} ({iss['description']}); "
                                                  "remove it or make it say something distinct")
            else:
                for i in ids:
                    problems[sec_of[i]].append(f"{i}: {iss['type']} ({iss['description']})")
        out = {"draft": k, "problems": {kk: v for kk, v in problems.items() if v}, "unsupported": unsupported,
               "claims": claims, "issues": issues, "det": det, "trace_missing": missing,
               "consistency_missing": cons is None}
        write_json(review_path(k), out)
        return {"sections_with_problems": len(out["problems"]), "unsupported_items": len(unsupported),
                "issues": len(issues), "high": sum(1 for i in issues if i["confidence"] == "high")}
    return run


def fix_schema(ids: list[str]) -> dict:
    return obj({"items": arr(obj({"item_id": {"type": "string", "enum": ids},
                                  "action": {"type": "string", "enum": ["keep", "revise", "remove"]},
                                  "question": S, "text": S, "info_to_request": arr(S), "escalate": B,
                                  "kind": {"type": "string", "enum": KINDS},
                                  "severity": {"type": "string", "enum": SEVERITIES},
                                  "pattern": S, "pattern_example": S, "sources": src_schema()}))})


def min_note(key: str) -> str:
    c = lc()
    kind = lay.section_kind(key)
    return {"tag": f"at least {c['qa_per_tag'][0]} question-and-answer entries",
            "situation": f"at least {c['situation_guidelines_min']} guidelines",
            "global": f"at least {c['global_guidelines'][0]} guidelines",
            "forms": f"at least {c['forms'][0]} items"}[kind]


def build_fix(k: int):
    """Fix loop k (1, 2): revise the sections with problems in review k-1."""
    def build(ctx: Context, attempt: int):
        rev = read_json(review_path(k - 1))
        items = draft(k - 1)
        out = []
        for key, probs in sorted(rev["problems"].items()):
            sec = section_items(items, key)
            if not sec:
                continue
            system, user = render("layer_v1", task="fix", section_title=lay.section_title(key, taxonomy(), sit_codes()),
                                  items=[fix_card(x) for x in sec], problems=probs, min_note=min_note(key),
                                  limit=v1_limit(key), words=words_for(v1_limit(key)), **layer_vars())
            out.append((key, utility("layer_v1", system, user, fix_schema([x["item_id"] for x in sec]), 6000, attempt,
                                     {"section": key, "task": "fix", "loop": k})))
        return out
    return build


def step_apply(k: int):
    def run(ctx: Context) -> dict:
        items = draft(k - 1)
        res = load_results(PHASE, f"layer_fix_{k}")
        log = []
        for key in keys():
            p = ok_parsed(res, key)
            if p is None:
                continue
            p = {"items": [x for x in p["items"] if not (x["action"] == "revise" and not x["text"].strip())]}
            sec = section_items(items, key)
            new, lg = lay.apply_fix(sec, p)
            ids = {x["item_id"] for x in sec}
            pos = next(i for i, x in enumerate(items) if x["item_id"] in ids)
            items = [x for x in items if x["item_id"] not in ids]
            items[pos:pos] = new
            log += [{**x, "section": key, "loop": k} for x in lg]
        write_json(draft_path(k), {"items": items, "log": log})
        return {"changes": len(log), "removed": sum(1 for x in log if x["action"] == "remove")}
    return run


def section_minimum(key: str, it: dict) -> int | None:
    """The minimum count of a section that an item counts towards (None: the item is not counted)."""
    c = lc()
    kind = lay.section_kind(key)
    if kind == "tag":
        return c["qa_per_tag"][0] if it["type"] == "qa" else None
    return {"situation": c["situation_guidelines_min"], "global": c["global_guidelines"][0], "forms": c["forms"][0]}[kind]


def spare(items: list[dict], removed: dict, item_id: str) -> bool:
    it = next(x for x in items if x["item_id"] == item_id)
    floor = section_minimum(it["section"], it)
    if floor is None:
        return True
    same = [x for x in lay.active(items) if x["section"] == it["section"] and x["item_id"] not in removed
            and section_minimum(it["section"], x) is not None]
    return len(same) - 1 >= floor


def trim_to_budget(items: list[dict], key: str, log: list[dict]) -> list[dict]:
    """A section over its v1 limit loses, in this order, its last minor guidelines, its last tag guidelines,
    its last question-and-answer entries above the minimum, and information to request beyond two entries."""
    c = lc()
    while True:
        toks = lay.section_tokens(items, taxonomy(), sit_codes(), [key])[key]
        if toks <= v1_limit(key):
            return items
        sec = section_items(items, key)
        n_qa = sum(x["type"] == "qa" for x in sec)
        cand = [x for x in sec if x["type"] != "qa" and x["severity"] == "minor"]
        if not cand and lay.section_kind(key) == "tag":
            cand = [x for x in sec if x["type"] != "qa"]
        if not cand and n_qa > c["qa_per_tag"][0]:
            cand = [x for x in sec if x["type"] == "qa"]
        if not cand and lay.section_kind(key) != "tag":
            floor = {"global": c["global_guidelines"][0], "forms": c["forms"][0],
                     "situation": c["situation_guidelines_min"]}[lay.section_kind(key)]
            cand = [x for x in sec if len(sec) > floor]
        if not cand:
            long_info = [x for x in sec if x["type"] == "qa" and len(x["info_to_request"]) > 2]
            if not long_info:
                return items
            x = long_info[-1]
            idx = next(i for i, y in enumerate(items) if y["item_id"] == x["item_id"])
            items = items[:idx] + [{**x, "info_to_request": x["info_to_request"][:2]}] + items[idx + 1:]
            log.append({"item_id": x["item_id"], "action": "shorten", "reason": f"section over its v1 limit ({toks} tokens): "
                        "information to request cut to two entries"})
            continue
        drop = cand[-1]["item_id"]
        items = [x for x in items if x["item_id"] != drop]
        log.append({"item_id": drop, "action": "remove", "reason": f"section over its v1 limit ({toks} tokens)"})


def compose_final() -> tuple[list[dict], list[dict], dict]:
    """Layer v1: items that still have an unsupported claim or a value outside the catalogue, and the
    last item of each remaining high-confidence problem, are removed; invalid patterns are dropped;
    a section still over its limit loses its last minor items; sources include the supporting sections."""
    n = lc()["fix_loops_max"]
    items = [dict(x) for x in draft(n)]
    rev = read_json(review_path(n))
    cat = catalogue_norm()
    remove: dict[str, str] = {}
    for i in rev["unsupported"]:
        remove[i] = "unsupported claim after the fix loops"
    for it in lay.active(items):
        if value_failures(it, cat):
            remove.setdefault(it["item_id"], "value not in the catalogue after the fix loops")
    for iss in rev["issues"]:
        if iss["confidence"] != "high" or iss["type"] == "duplicate":
            continue
        remove.setdefault(iss["item_ids"][-1], f"high-confidence {iss['type']} after the fix loops")
    for iss in rev["issues"]:
        # a remaining high-confidence duplicate loses its last copy that its section can spare
        if iss["confidence"] != "high" or iss["type"] != "duplicate":
            continue
        left = [i for i in iss["item_ids"] if i not in remove]
        if len(left) < 2:
            continue
        for cand in reversed(left):
            if spare(items, remove, cand):
                remove[cand] = "high-confidence duplicate after the fix loops"
                break
    log = [{"item_id": i, "action": "remove", "reason": r} for i, r in sorted(remove.items())]
    items = [x for x in items if x["item_id"] not in remove]
    for it in items:
        if lay.regex_problem(it):
            log.append({"item_id": it["item_id"], "action": "drop_pattern", "reason": lay.regex_problem(it)})
            it["pattern"], it["pattern_example"] = None, None
        sup = {c["td_section"].strip() for c in rev["claims"].get(it["item_id"], [])
               if c["supported"] and c["td_section"].strip() in td_ids()}
        it["sources"] = sorted(set(it["sources"]) | sup)
    for key in keys():
        items = trim_to_budget(items, key, log)
    return items, log, rev


PREFINAL = "layer_prefinal.json"
REPAIRED = "layer_repaired.json"


def deterministic_failures(items: list[dict], key: str) -> list[str]:
    sec = section_items(items, key)
    out = []
    cp = count_problem(key, sec)
    if cp:
        out.append(cp)
    t = lay.section_tokens(items, taxonomy(), sit_codes(), [key])[key]
    if t > v1_limit(key):
        out.append(f"the section has {t} tokens; it must stay within {v1_limit(key)} tokens (about "
                   f"{words_for(v1_limit(key))} words)")
    cat = catalogue_norm()
    for it in sec:
        if lay.regex_problem(it):
            out.append(lay.regex_problem(it))
        out += [f"{it['item_id']}: the value \"{v}\" is not written this way in the technical documentation"
                for v in value_failures(it, cat)]
    return out


def step_layer_prefinal(ctx: Context) -> dict:
    """The layer after the fix loops and the final removals; tag sections that still miss their count or
    their token limit are repaired once (`layer_repair_v1`) and re-checked."""
    items, log, _ = compose_final()
    failing = {key: deterministic_failures(items, key) for key in keys()}
    failing = {k: v for k, v in failing.items() if v and lay.section_kind(k) == "tag"}
    write_json(W(PREFINAL), {"items": items, "log": log, "failing": failing})
    return {"items": len(items), "failing": sorted(failing)}


def repair_schema(qa_ids: list[str], gl_ids: list[str]) -> dict:
    qa = obj({"item_id": {"type": "string", "enum": qa_ids + [""]}, "question": S, "answer": S,
              "info_to_request": arr(S), "escalate": B, "kind": {"type": "string", "enum": KINDS},
              "severity": {"type": "string", "enum": SEVERITIES}, "sources": src_schema()})
    gl = obj({"item_id": {"type": "string", "enum": gl_ids + [""]}, "text": S, "kind": {"type": "string", "enum": KINDS},
              "severity": {"type": "string", "enum": SEVERITIES}, "pattern": S, "pattern_example": S,
              "sources": src_schema()})
    return obj({"qa": arr(qa), "guidelines": arr(gl)})


def build_repair(ctx: Context, attempt: int):
    pre = read_json(W(PREFINAL))
    c = lc()
    lim = v1_limit("tag:x")
    out = []
    for key, probs in sorted(pre["failing"].items()):
        sec = section_items(pre["items"], key)
        tag = tags()[key[4:]]
        system, user = render("layer_repair_v1", section_title=lay.section_title(key, taxonomy(), sit_codes()), tag=tag,
                              items=[fix_card(x) for x in sec], problems=probs, qa_min=c["qa_per_tag"][0],
                              qa_max=min(c["qa_per_tag"][1], 4), limit=lim, words=words_for(lim),
                              requests=topic_view(key)["requests"], **layer_vars())
        out.append((key, utility("layer_repair_v1", system, user,
                                 repair_schema([x["item_id"] for x in sec if x["type"] == "qa"],
                                               [x["item_id"] for x in sec if x["type"] != "qa"]),
                                 4000, attempt, {"section": key, "task": "repair"})))
    return out


def _next_number(prefix: str, seen: set[str]) -> int:
    nums = [int(i.rsplit("-", 1)[1]) for i in seen if i.startswith(prefix + "-") and i[len(prefix) + 1:].isdigit()]
    return max(nums, default=0) + 1


def step_repair_apply(ctx: Context) -> dict:
    pre = read_json(W(PREFINAL))
    items = [dict(x) for x in pre["items"]]
    res = load_results(PHASE, "layer_repair")
    seen = {x["item_id"] for k in range(lc()["fix_loops_max"] + 1) for x in draft(k)}
    repaired = []
    for key in sorted(pre["failing"]):
        p = ok_parsed(res, key)
        if p is None:
            continue
        tag = tags()[key[4:]]
        old = {x["item_id"]: x for x in section_items(items, key)}
        new = []
        for typ, rows, prefix in (("qa", p["qa"], f"QA-{tag['code']}"), ("guideline", p["guidelines"], f"GL-{tag['code']}")):
            for r in rows:
                iid = r["item_id"] if r["item_id"] in old else ""
                if not iid:
                    iid = f"{prefix}-{_next_number(prefix, seen):02d}"
                    seen.add(iid)
                it = lay._item(iid, key, typ, "tag", r, tag_id=tag["tag_id"])
                new.append(it)
        ids = set(old)
        pos = next(i for i, x in enumerate(items) if x["item_id"] in ids)
        items = [x for x in items if x["item_id"] not in ids]
        items[pos:pos] = new
        repaired.append(key)
    write_json(W(REPAIRED), {"items": items, "repaired": repaired})
    return {"repaired": repaired}


def build_repair_trace(ctx: Context, attempt: int):
    rep = read_json(W(REPAIRED))
    out = []
    for key in rep["repaired"]:
        sec = section_items(rep["items"], key)
        system, user = render("layer_trace_v1", document=td_text(), items=[trace_card(x) for x in sec])
        out.append((key, utility("layer_trace_v1", system, user, trace_schema([x["item_id"] for x in sec]), 6000,
                                 attempt, {"section": key, "draft": "repair"})))
    return out


def build_repair_consistency(ctx: Context, attempt: int):
    rep = read_json(W(REPAIRED))
    if not rep["repaired"]:
        return []
    text = lay.render_layer(layer_doc(rep["items"]), taxonomy(), sit_codes(), keys())
    system, user = render("layer_consistency_v1", document=td_text(), layer=text)
    return [("layer", utility("layer_consistency_v1", system, user,
                              consistency_schema([x["item_id"] for x in lay.active(rep["items"])]), 6000, attempt,
                              {"draft": "repair"}))]


def step_layer_final(ctx: Context) -> dict:
    """Layer v1 = the layer after the fix loops and the final removals, with each repaired section that
    passes every check (count, token limit, values, patterns, traceability, no high-confidence
    contradiction)."""
    n = lc()["fix_loops_max"]
    pre = read_json(W(PREFINAL))
    items = [dict(x) for x in pre["items"]]
    log = list(pre["log"])
    rev = read_json(review_path(n))
    claims = {i: v for i, v in rev["claims"].items()}
    rep = read_json(W(REPAIRED))
    rtrace = load_results(PHASE, "layer_repair_trace")
    rcons = ok_parsed(load_results(PHASE, "layer_repair_consistency"), "layer") or {"issues": []}
    accepted, rejected = [], {}
    for key in rep["repaired"]:
        new = section_items(rep["items"], key)
        cand = [x for x in items if x["section"] != key]
        pos = next((i for i, x in enumerate(items) if x["section"] == key), len(items))
        cand = items[:pos] + new + [x for x in items[pos:] if x["section"] != key]
        cand = [x for x in cand if x["section"] != key or x in new]
        trim_log: list[dict] = []
        cand = trim_to_budget(cand, key, trim_log)
        new = section_items(cand, key)
        probs = deterministic_failures(cand, key)
        tr = ok_parsed(rtrace, key)
        if tr is None:
            probs.append("no traceability check")
        else:
            probs += [f"{c['item_id']}: unsupported claim" for c in tr["claims"]
                      if not c["supported"] or c["td_section"].strip() not in td_ids()]
        ids = {x["item_id"] for x in new}
        probs += [f"high-confidence {i['type']}" for i in rcons["issues"] if i["confidence"] == "high"
                  and i["type"] != "duplicate" and set(i["item_ids"]) & ids]
        if probs:
            rejected[key] = probs
            continue
        items = cand
        log += trim_log
        for i in [x["item_id"] for x in new]:
            claims[i] = [c for c in tr["claims"] if c["item_id"] == i]
        accepted.append(key)
        log.append({"item_id": key, "action": "repair", "reason": "; ".join(pre["failing"][key])})
    for it in items:
        sup = {c["td_section"].strip() for c in claims.get(it["item_id"], [])
               if c["supported"] and c["td_section"].strip() in td_ids()}
        it["sources"] = sorted(set(it["sources"]) | sup)
    cat = catalogue_norm()
    toks = lay.section_tokens(items, taxonomy(), sit_codes(), keys())
    layer = layer_doc(items, "v1")
    layer["budget"] = budget()
    layer["sections"] = [{"key": key, "title": lay.section_title(key, taxonomy(), sit_codes()),
                          "kind": lay.section_kind(key), "tokens": toks[key], "v1_limit": v1_limit(key),
                          "limit": lay.limit_of(key, budget()["limits"])} for key in keys()]
    write_json(K("response_layer_v1.json"), layer)
    overwrite_in_place(K("response_layer_v1.md"), lay.render_layer(layer, taxonomy(), sit_codes(), keys()))
    write_json(K("layer_index.json"), lay.build_index(layer, keys()))
    kept = {x["item_id"] for x in items}
    hist = []
    for k in range(0, n + 1):
        r = read_json(review_path(k))
        hist.append({"draft": k, "items": len(draft(k)), "sections_with_problems": len(r["problems"]),
                     "unsupported_items": len(r["unsupported"]),
                     "unsupported_claims": sum(len(v) for v in r["unsupported"].values()),
                     "claims": sum(len(v) for v in r["claims"].values()),
                     "issues": len(r["issues"]), "high_issues": sum(1 for i in r["issues"] if i["confidence"] == "high"),
                     "value_failures": sum(1 for ps in r["det"].values() for p in ps if p["kind"] == "value"),
                     "budget_overruns": sum(1 for ps in r["det"].values() for p in ps if p["kind"] == "budget"),
                     "changes_in": len(read_json(draft_path(k)).get("log") or [])})
    final_claims = {i: v for i, v in claims.items() if i in kept}
    all_issues = rev["issues"] + ([{**i, "review": "repair"} for i in rcons["issues"]] if accepted else [])
    open_issues = [i for i in all_issues if all(j in kept for j in i["item_ids"])]
    val = {"loops": hist, "final_removals": log, "repairs": {"accepted": accepted, "rejected": rejected},
           "final": {"items": len(items), "claims": sum(len(v) for v in final_claims.values()),
                     "unsupported_claims": sum(1 for v in final_claims.values() for c in v
                                               if not c["supported"] or c["td_section"].strip() not in td_ids()),
                     "value_failures": sum(len(value_failures(x, cat)) for x in items),
                     "high_issues": sum(1 for i in open_issues if i["confidence"] == "high" and i["type"] != "duplicate"),
                     "high_duplicates": sum(1 for i in all_issues if i["confidence"] == "high"
                                            and i["type"] == "duplicate"
                                            and sum(j in kept for j in i["item_ids"]) > 1),
                     "open_issues": open_issues},
           "claims": final_claims}
    write_json(R("layer_validation.json"), val)
    return {"items": len(items), "removed_final": len(log), "total_tokens": sum(toks.values())}


def layer_v1() -> dict:
    return read_json(K("response_layer_v1.json"))


# ------------------------------------------------------------------------------------------
# 6. Applicability labels (dev set and dev stress set, layer v1)
# ------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def appl_rows() -> list[dict]:
    d = dev_frame()
    rows = [{"key": r.ticket_id, "ticket_id": r.ticket_id, "split": "dev", "dev_part": r.dev_part, "text": r.text,
             "tags_gold": list(r.tags_gold), "situations": list(r.situations)} for r in d.itertuples()]
    st = read_parquet("dev_stress.parquet", ["stress_id", "source_ticket_id", "text", "tags_gold", "situations",
                                             "dev_part"])
    rows += [{"key": r.stress_id, "ticket_id": r.source_ticket_id, "split": "dev_stress", "dev_part": r.dev_part,
              "text": r.text, "tags_gold": list(r.tags_gold), "situations": list(r.situations)} for r in st.itertuples()]
    return rows


def repeat_keys() -> list[str]:
    return _sample(dev_frame()["ticket_id"].tolist(), kc()["applicability_repeat"], "applicability_repeat")


def candidates(row: dict, idx: dict) -> list[str]:
    return appl.candidates(row["tags_gold"], row["situations"], idx)


def appl_request(row: dict, prompt_version: str, sample_index: int):
    layer = layer_v1()
    idx = read_json(K("layer_index.json"))
    by_id = {x["item_id"]: x for x in lay.active(layer["items"])}
    cand = candidates(row, idx)
    sc = sit_cfg()["situations"]
    topics = [f"{tags()[t]['name']} ({tags()[t]['definition']})" for t in row["tags_gold"]]
    sits = [f"{lay.SITUATION_NAMES[s]} ({' '.join(sc[s]['definition'].split())})" for s in row["situations"]]
    system, user = render(prompt_version, email=row["text"], topics=topics, situations=sits,
                          items=[lay.render_item(by_id[i]) for i in cand])
    schema = obj({"applicable_item_ids": arr({"type": "string", "enum": cand}), "has_applicable_qa": B, "reason": S})
    return utility(prompt_version, system, user, schema, 1500, sample_index,
                   {"key": row["key"], "layer": "v1", "prompt": prompt_version})


def prompt_exists(version: str) -> bool:
    return config.path("prompts", f"{version}.md").exists()


def refined_ready() -> bool:
    return bool(ok_parsed(load_results(PHASE, "applicability_refine"), "refine")) and prompt_exists("applicability_v2")


def build_appl(version: str):
    def build(ctx: Context, attempt: int):
        if version != "applicability_v1" and not refined_ready():
            return []
        return [(r["key"], appl_request(r, version, attempt)) for r in appl_rows()]
    return build


def build_appl_repeat(version: str):
    def build(ctx: Context, attempt: int):
        if version != "applicability_v1" and not refined_ready():
            return []
        rows = {r["key"]: r for r in appl_rows()}
        return [(k, appl_request(rows[k], version, 1 + attempt)) for k in repeat_keys()]
    return build


def reliability(version: str) -> dict:
    first = load_results(PHASE, version)
    second = load_results(PHASE, f"{version}_repeat")
    pairs = []
    for k in repeat_keys():
        a, b = ok_parsed(first, k), ok_parsed(second, k)
        if a is None or b is None:
            continue
        pairs.append({"key": k, "agree_qa": a["has_applicable_qa"] == b["has_applicable_qa"],
                      "jaccard": appl.jaccard(a["applicable_item_ids"], b["applicable_item_ids"]),
                      "a": a["applicable_item_ids"], "b": b["applicable_item_ids"],
                      "a_qa": a["has_applicable_qa"], "b_qa": b["has_applicable_qa"]})
    g = config.experiments_cfg()["gates"]["applicability"]
    agree = sum(p["agree_qa"] for p in pairs) / max(1, len(pairs))
    jac = float(np.mean([p["jaccard"] for p in pairs])) if pairs else 0.0
    labelled = sum(1 for r in appl_rows() if ok_parsed(first, r["key"]) is not None)
    status = appl.status(agree, jac, g)
    return {"prompt_version": version, "pairs": len(pairs), "repeat_agreement": agree, "mean_jaccard": jac,
            "labelled": labelled, "rows": len(appl_rows()), "status": status, "targets": g, "detail": pairs}


def step_appl_eval_v1(ctx: Context) -> dict:
    rel = reliability("applicability_v1")
    write_json(W("applicability_eval_v1.json"), rel)
    return {k: rel[k] for k in ("pairs", "repeat_agreement", "mean_jaccard", "labelled", "status")}


REFINE_SCHEMA = obj({"rules": arr(S)})


def build_refine(ctx: Context, attempt: int):
    rel = read_json(W("applicability_eval_v1.json"))
    if rel["status"] == "pass" or kc()["applicability_versions_max"] < 2:
        return []
    rows = {r["key"]: r for r in appl_rows()}
    layer = layer_v1()
    by_id = {x["item_id"]: x for x in lay.active(layer["items"])}
    idx = read_json(K("layer_index.json"))
    bad = sorted([p for p in rel["detail"] if not p["agree_qa"] or p["jaccard"] < 1.0],
                 key=lambda p: (p["agree_qa"], p["jaccard"], p["key"]))[:10]
    cases = []
    for p in bad:
        r = rows[p["key"]]
        cand = candidates(r, idx)
        cases.append({"email": r["text"][:600], "items": "\n".join(lay.render_item(by_id[i]) for i in cand),
                      "a": f"{', '.join(p['a']) or 'none'} (question-and-answer entry applies: {p['a_qa']})",
                      "b": f"{', '.join(p['b']) or 'none'} (question-and-answer entry applies: {p['b_qa']})"})
    system, user = render("applicability_refine_v1", instructions=load_prompt("applicability_v1")[0], cases=cases)
    return [("refine", utility("applicability_refine_v1", system, user, REFINE_SCHEMA, 2000, attempt, {"cases": len(cases)}))]


def step_appl_prompt_v2(ctx: Context) -> dict:
    p = ok_parsed(load_results(PHASE, "applicability_refine"), "refine")
    if not p:
        return {"written": False}
    system, user = load_prompt("applicability_v1")
    rules = "\n".join(f"- {r.strip()}" for r in p["rules"] if r.strip())
    text = (f"<!-- system -->\n{system}\n\nDecision rules for unclear cases:\n{rules}\n<!-- user -->\n{user}\n")
    overwrite_in_place(config.path("prompts", "applicability_v2.md"), text)
    return {"written": True, "rules": len(p["rules"])}


def step_appl_final(ctx: Context) -> dict:
    rels = [reliability("applicability_v1")]
    if refined_ready():
        rels.append(reliability("applicability_v2"))
    rank = {"pass": 2, "degraded": 1, "fail": 0}
    best = max(rels, key=lambda r: (rank[r["status"]], r["repeat_agreement"] + r["mean_jaccard"],
                                    r["prompt_version"] == "applicability_v1"))
    res = load_results(PHASE, best["prompt_version"])
    idx = read_json(K("layer_index.json"))
    rows = []
    for r in appl_rows():
        p = ok_parsed(res, r["key"])
        rows.append({"key": r["key"], "ticket_id": r["ticket_id"], "split": r["split"], "dev_part": r["dev_part"],
                     "layer_version": "v1", "prompt_version": best["prompt_version"],
                     "candidate_item_ids": candidates(r, idx),
                     "applicable_item_ids": list(p["applicable_item_ids"]) if p else [],
                     "has_applicable_qa": bool(p["has_applicable_qa"]) if p else False,
                     "reason": p["reason"] if p else "", "ok": p is not None})
    write_parquet(pd.DataFrame(rows), K("applicability_dev_v1.parquet"))
    out = {"selected": best["prompt_version"], "versions": [{k: v for k, v in r.items() if k != "detail"} for r in rels],
           "repeat_keys": repeat_keys()}
    write_json(R("applicability_reliability.json"), out)
    return {"selected": best["prompt_version"], "status": best["status"],
            "repeat_agreement": round(best["repeat_agreement"], 4), "mean_jaccard": round(best["mean_jaccard"], 4)}


# ------------------------------------------------------------------------------------------
# 7. Freeze, summary, gate
# ------------------------------------------------------------------------------------------


def step_freeze(ctx: Context) -> dict:
    layer_p = K("response_layer_v1.json")
    frozen = {"technical_doc.md": {"sha256": config.sha256_file(K("technical_doc.md")), "tokens": tdoc.tokens(td_text()),
                                   "sections": td_ids()},
              "technical_facts.json": {"sha256": config.sha256_file(K("technical_facts.json"))},
              "company_profile.md": {"sha256": config.sha256_file(K("company_profile.md"))},
              "layers": {"v1": {"sha256": config.sha256_file(layer_p), "file": "response_layer_v1.json"}},
              "rule": "the technical document, its fact catalogue and the company profile are frozen for the whole "
                      "project; only the structured layer gets new versions (Phase 6)"}
    write_json(K("frozen.json"), frozen)
    layer = layer_v1()
    items = lay.active(layer["items"])
    cnt = Counter(x["type"] for x in items)
    log = (f"# Structured response layer: changelog\n\nItem identifiers are stable: a changed item keeps its "
           f"identifier, a new item gets a new number and a removed item is marked `deprecated`.\n\n"
           f"## v1\n\n- Created in Phase 2 from the frozen technical document "
           f"(SHA-256 `{frozen['technical_doc.md']['sha256'][:12]}`).\n"
           f"- {len(items)} items: {cnt.get('qa', 0)} question-and-answer entries, {cnt.get('guideline', 0)} guidelines, "
           f"{cnt.get('form', 0)} forms and language items.\n"
           f"- {sum(x['tokens'] for x in layer['sections'])} tokens of a total budget of {layer['budget']['total']} "
           f"(v1 limit {layer['budget']['v1_total']}).\n")
    overwrite_in_place(K("CHANGELOG.md"), log)
    return {"frozen": list(frozen)}


def step_validation(ctx: Context) -> dict:
    """`results/phase02/knowledge_validation_v1.json`: every check of the knowledge artifacts."""
    doc = td_text()
    secs = tdoc.split_sections(doc)
    cat = read_json(K("technical_facts.json"))["facts"]
    recall_total = recall_hit = 0
    for sid, s in secs.items():
        norm = [tdoc.norm_value(f["value"]) for f in cat if f["td_section"] == sid]
        for m in tdoc.extract_values(s["text"]):
            recall_total += 1
            recall_hit += tdoc.value_covered(m["value"], norm)
    style = {}
    final_bodies = read_json(W("td_final.json"))
    cov_acc = set(final_bodies["coverage_accepted"])
    attempts = read_json(W("td_draft.json"))["attempts"]
    for sid in secs:
        if sid in cov_acc:
            st = ok_parsed(load_results(PHASE, "td_style_cov"), sid)
        else:
            st = ok_parsed(load_results(PHASE, f"td_sections_check_{attempts[sid]}"), sid)
        style[sid] = {"qa_format": bool(st and st["qa_format"]), "response_instructions": bool(st and st["response_instructions"]),
                      "checked": st is not None, "heuristic_flags": tdoc.style_flags(secs[sid]["text"])}
    layer = layer_v1()
    lv = read_json(R("layer_validation.json"))
    out = {"technical_doc": {"tokens": tdoc.tokens(doc), "sections": len(secs), "style": style},
           "catalogue": {"facts": len(cat), "recall": recall_hit / max(1, recall_total), "pattern_values": recall_total},
           "coverage": {k: v for k, v in read_json(R("td_coverage.json")).items() if k != "rows"},
           "layer": {"items": len(lay.active(layer["items"])), "sections": layer["sections"], "budget": layer["budget"],
                     "traceability": lv["final"], "loops": lv["loops"]},
           "applicability": read_json(R("applicability_reliability.json"))}
    write_json(R("knowledge_validation_v1.json"), out)
    return {"recall": round(out["catalogue"]["recall"], 4)}


OUTPUTS = ["knowledge/company_profile.md", "knowledge/company.json", "knowledge/technical_doc.md",
           "knowledge/technical_facts.json", "knowledge/frozen.json", "knowledge/response_layer_v1.json",
           "knowledge/response_layer_v1.md", "knowledge/layer_index.json", "knowledge/applicability_dev_v1.parquet",
           "knowledge/CHANGELOG.md", "results/phase02/knowledge_validation_v1.json", "results/phase02/summary.json",
           "report/memoria/built/memoria.md", "report/memoria/built/CAS_project_memoria.docx",
           "report/memoria/built/CAS_project_memoria.pdf", "results/gates/phase02.json"]
INPUTS = ["data/processed/taxonomy.json", "data/processed/pool.parquet", "data/processed/dev.parquet",
          "data/processed/dev_stress.parquet", "configs/experiments.yaml", "configs/situations.yaml",
          "prompts/topic_profile_v1.md", "prompts/company_profile_v1.md", "prompts/td_outline_v1.md",
          "prompts/td_section_v1.md", "prompts/td_style_check_v1.md", "prompts/td_coverage_v1.md",
          "prompts/td_facts_v1.md", "prompts/layer_v1.md", "prompts/layer_trace_v1.md",
          "prompts/layer_consistency_v1.md", "prompts/layer_repair_v1.md", "prompts/applicability_v1.md",
          "prompts/applicability_refine_v1.md"]


def step_summary(ctx: Context) -> dict:
    from src.report.memoria import spend_by_provider

    co = company()
    val = read_json(R("knowledge_validation_v1.json"))
    layer = layer_v1()
    items = lay.active(layer["items"])
    td_rows = read_json(R("td_sections.json"))["sections"]
    ex_key = f"tag:{taxonomy()[0]['tag_id']}" if not any(x["section"] == "tag:billing_invoices" for x in items) \
        else "tag:billing_invoices"
    per_section = []
    for s in layer["sections"]:
        sec = [x for x in items if x["section"] == s["key"]]
        per_section.append({**s, "items": len(sec), "qa": sum(x["type"] == "qa" for x in sec),
                            "conventions": sum(x["kind"] == "company_convention" for x in sec)})
    facts = read_json(K("technical_facts.json"))
    rel = read_json(R("applicability_reliability.json"))
    sel = next(v for v in rel["versions"] if v["prompt_version"] == rel["selected"])
    ap = pd.read_parquet(K("applicability_dev_v1.parquet"))
    summ = {"company": {"name": co["name"], "sector": co["sector"], "one_line_profile": co["one_line_profile"],
                        "product_lines": co["product_lines"], "departments": co["departments"], "channels": co["channels"],
                        "opening_hours": co["opening_hours"], "profile_tokens": co["profile_tokens"]},
            "profiles": read_json(W("profile_samples.json")) and {k: len(v) for k, v in read_json(W("profile_samples.json")).items()},
            "td": {"tokens": val["technical_doc"]["tokens"], "sections": td_rows,
                   "facts_table": len(outline()["facts"]),
                   "regenerated": sorted(s for s, a in read_json(W("td_draft.json"))["attempts"].items() if a > 0),
                   "length_rule": read_json(W("td_draft.json")).get("length_rule"),
                   "coverage_regenerated": read_json(W("td_final.json"))["coverage_accepted"]},
            "coverage": val["coverage"], "catalogue": {"facts": len(facts["facts"]), "counts": facts["counts"],
                                                      "types": facts["types"], "recall": val["catalogue"]["recall"]},
            "layer": {"items": len(items), "by_type": dict(Counter(x["type"] for x in items)),
                      "by_kind": dict(Counter(x["kind"] for x in items)),
                      "by_severity": dict(Counter(x["severity"] for x in items)),
                      "patterns": sum(1 for x in items if x["pattern"]),
                      "tokens": sum(s["tokens"] for s in layer["sections"]), "budget": layer["budget"],
                      "per_section": per_section, "traceability": val["layer"]["traceability"],
                      "loops": val["layer"]["loops"],
                      "final_removals": [x for x in read_json(R("layer_validation.json"))["final_removals"]
                                         if x["action"] != "repair"],
                      "repairs": read_json(R("layer_validation.json"))["repairs"],
                      "example_key": ex_key,
                      "example_markdown": lay.render_section(ex_key, items, taxonomy(), sit_codes())},
            "applicability": {"selected": rel["selected"], "repeat_agreement": sel["repeat_agreement"],
                              "mean_jaccard": sel["mean_jaccard"], "pairs": sel["pairs"], "status": sel["status"],
                              "labelled": int(ap["ok"].sum()), "rows": int(len(ap)),
                              "dev": int((ap["split"] == "dev").sum()), "dev_stress": int((ap["split"] == "dev_stress").sum()),
                              "has_applicable_qa": float(ap.loc[ap["ok"], "has_applicable_qa"].mean()),
                              "mean_applicable": float(ap.loc[ap["ok"], "applicable_item_ids"].map(len).mean()),
                              "mean_candidates": float(ap["candidate_item_ids"].map(len).mean()),
                              "versions": rel["versions"]},
            "spend_usd": spend_by_provider()}
    write_json(R("summary.json"), summ)
    return {"company": co["name"]}


def step_gate(ctx: Context) -> dict:
    from src.guards import write_gate

    base = read_json(R("tests.json"), {}) or {}
    mem = run_pytest(PHASE, "memoria", ctx.mode)
    tests = {**(base.get("tests") or {}), **mem}
    ok = bool(tests) and all(t["outcome"] == "passed" for t in tests.values())
    s = read_json(R("summary.json"))
    ap = s["applicability"]
    status = "fail" if not ok else ("degraded" if ap["status"] == "degraded" else "pass")
    notes = []
    if status == "degraded":
        notes.append(f"applicability labeller below its reliability targets: repeat agreement {ap['repeat_agreement']:.3f}, "
                     f"mean Jaccard {ap['mean_jaccard']:.3f}")
    measured = {"company": s["company"]["name"], "td_tokens": s["td"]["tokens"], "td_sections": len(s["td"]["sections"]),
                "catalogue_facts": s["catalogue"]["facts"], "catalogue_recall": s["catalogue"]["recall"],
                "coverage": s["coverage"]["rate"], "layer_items": s["layer"]["items"], "layer_tokens": s["layer"]["tokens"],
                "unsupported_claims": s["layer"]["traceability"]["unsupported_claims"],
                "high_issues": s["layer"]["traceability"]["high_issues"],
                "applicability_agreement": ap["repeat_agreement"], "applicability_jaccard": ap["mean_jaccard"],
                "spend_usd": s["spend_usd"]}
    g = config.experiments_cfg()["gates"]["applicability"]
    thresholds = {"td_tokens": kc()["td_total_tokens"], "catalogue_recall": kc()["catalogue_recall_min"],
                  "coverage": kc()["coverage_target"], "layer_v1_share": lc()["v1_share"],
                  "applicability": g}
    gate = write_gate(PHASE, status, tests, measured=measured, thresholds=thresholds, notes=notes, run_id=ctx.run_id)
    lines = [f"company: {s['company']['name']}",
             f"technical document: {len(s['td']['sections'])} sections, {s['td']['tokens']} tokens"
             + (f"; regenerated sections: {', '.join(s['td']['regenerated'])}" if s["td"]["regenerated"] else ""),
             f"coverage of {s['coverage']['n']} dev-A emails: {s['coverage']['rate']:.3f}"
             + (f" (sections regenerated for coverage: {', '.join(s['td']['coverage_regenerated'])})"
                if s["td"]["coverage_regenerated"] else ""),
             f"layer v1: {s['layer']['items']} items, {s['layer']['tokens']} tokens "
             f"(v1 limit {s['layer']['budget']['v1_total']})",
             f"items removed after the fix loops: {len(s['layer']['final_removals'])}",
             f"applicability prompt selected: {ap['selected']} ({ap['status']})"]
    record_decisions(PHASE, lines)
    write_manifest(ctx, INPUTS + (["prompts/applicability_v2.md"] if prompt_exists("applicability_v2") else []), OUTPUTS)
    if not ok:
        raise RuntimeError(f"gate failed: {[k for k, v in tests.items() if v['outcome'] != 'passed']}")
    return {"status": gate["status"], "tests": len(tests)}


def steps() -> list[Step]:
    n = kc()["generation_attempts"]
    loops = lc()["fix_loops_max"]
    out = [Step("profiles_sample", run=step_profiles_sample)]
    out += batch_task(PHASE, "topic_profiles", build_profiles, after=["profiles_sample"])
    out.append(Step("profiles_write", run=step_profiles_write, after=["topic_profiles_retry"]))
    out += chain_steps("company", n, ["profiles_write"], build_company, eval_company)
    out.append(Step("company_write", run=step_company_write, after=[f"company_eval_{n - 1}"]))
    out += chain_steps("outline", n, ["company_write"], build_outline, eval_outline)
    out.append(Step("outline_write", run=step_outline_write, after=[f"outline_eval_{n - 1}"]))
    out += chain_steps("td_sections", n, ["outline_write"], build_sections, eval_sections, build_check=build_style)
    out.append(Step("td_select", run=step_td_select, after=[f"td_sections_eval_{n - 1}"]))
    out += batch_task(PHASE, "td_coverage_0", build_coverage("td_draft.md"), after=["td_select"])
    out.append(Step("coverage_eval", run=step_coverage_eval, after=["td_coverage_0_retry"]))
    out += batch_task(PHASE, "td_sections_cov", build_sections_cov, after=["coverage_eval"])
    out += batch_task(PHASE, "td_style_cov", build_style_cov, after=["td_sections_cov_retry"])
    out.append(Step("cov_select", run=step_cov_select, after=["td_style_cov_retry"]))
    out += batch_task(PHASE, "td_coverage_1", build_coverage("td_final_draft.md"), after=["cov_select"])
    out.append(Step("td_final", run=step_td_final, after=["td_coverage_1_retry"]))
    out += batch_task(PHASE, "td_facts", build_facts, after=["td_final"])
    out.append(Step("catalogue", run=step_catalogue, after=["td_facts_retry"]))
    out += batch_task(PHASE, "layer_write", build_layer_write, after=["catalogue"])
    out.append(Step("layer_draft_0", run=step_layer_draft0, after=["layer_write_retry"]))
    prev = "layer_draft_0"
    for k in range(loops + 1):
        out += batch_task(PHASE, f"layer_trace_{k}", build_trace(k), after=[prev])
        out += batch_task(PHASE, f"layer_consistency_{k}", build_consistency(k), after=[prev])
        out.append(Step(f"layer_review_{k}", run=step_review(k),
                        after=[f"layer_trace_{k}_retry", f"layer_consistency_{k}_retry"]))
        if k < loops:
            out += batch_task(PHASE, f"layer_fix_{k + 1}", build_fix(k + 1), after=[f"layer_review_{k}"])
            out.append(Step(f"layer_apply_{k + 1}", run=step_apply(k + 1), after=[f"layer_fix_{k + 1}_retry"]))
            prev = f"layer_apply_{k + 1}"
    out.append(Step("layer_prefinal", run=step_layer_prefinal, after=[f"layer_review_{loops}"]))
    out += batch_task(PHASE, "layer_repair", build_repair, after=["layer_prefinal"])
    out.append(Step("layer_repair_apply", run=step_repair_apply, after=["layer_repair_retry"]))
    out += batch_task(PHASE, "layer_repair_trace", build_repair_trace, after=["layer_repair_apply"])
    out += batch_task(PHASE, "layer_repair_consistency", build_repair_consistency, after=["layer_repair_apply"])
    out.append(Step("layer_final", run=step_layer_final,
                    after=["layer_repair_trace_retry", "layer_repair_consistency_retry"]))
    out += batch_task(PHASE, "applicability_v1", build_appl("applicability_v1"), after=["layer_final"])
    out += batch_task(PHASE, "applicability_v1_repeat", build_appl_repeat("applicability_v1"), after=["layer_final"])
    out.append(Step("applicability_eval_v1", run=step_appl_eval_v1,
                    after=["applicability_v1_retry", "applicability_v1_repeat_retry"]))
    out += batch_task(PHASE, "applicability_refine", build_refine, after=["applicability_eval_v1"])
    out.append(Step("applicability_prompt_v2", run=step_appl_prompt_v2, after=["applicability_refine_retry"]))
    out += batch_task(PHASE, "applicability_v2", build_appl("applicability_v2"), after=["applicability_prompt_v2"])
    out += batch_task(PHASE, "applicability_v2_repeat", build_appl_repeat("applicability_v2"),
                      after=["applicability_prompt_v2"])
    out.append(Step("applicability_final", run=step_appl_final,
                    after=["applicability_v2_retry", "applicability_v2_repeat_retry"]))
    out.append(Step("freeze", run=step_freeze, after=["applicability_final"]))
    out.append(Step("validation", run=step_validation, after=["freeze"]))
    out.append(Step("summary", run=step_summary, after=["validation"]))
    out.append(Step("tests", run=tests_step(PHASE), after=["summary"], min_seconds=120))
    out.append(Step("memoria", run=memoria_step(PHASE), after=["tests"], min_seconds=90))
    out.append(Step("gate", run=step_gate, after=["memoria"], min_seconds=90))
    return out
