"""Phase 1 - Data preparation.

Steps: load and clean -> language filter -> deduplication -> hold-out (30% test candidate pool) ->
raw tag statistics -> situation silver labels (batch, every clean email) -> tag taxonomy (grouping,
long-tail mapping and merge rules, at most three attempts) -> gold tags and situations -> dev split
and stress-set candidates -> query types and codes (batch) and stress rewrites (batch) -> taxonomy
freeze -> nested test blocks -> stress checks (batch), regeneration of failed rewrites -> stress
sets -> split files -> exploratory analysis -> freeze manifest -> validation tests -> memoria -> gate.
"""
from __future__ import annotations

import json
from collections import Counter
from functools import lru_cache

import numpy as np
import pandas as pd

from src import config
from src.data import prepare, splits, taxonomy as tx
from src.io_safe import overwrite_in_place, read_json, write_json
from src.llm import make_request
from src.phases.batching import batch_task, load_results, results_path, work_dir
from src.phases.common import memoria_step, record_decisions, results_dir, run_pytest, tests_step, write_manifest
from src.prompts import render
from src.runner import Context, Step, StepPartial

PHASE = 1
MAX_ATTEMPTS = 3
P = "data/processed"


def W(name: str):
    return work_dir(PHASE) / name


def R(name: str):
    return results_dir(PHASE) / name


@lru_cache(maxsize=1)
def MODELS() -> dict:
    return config.models_cfg()


def exp() -> dict:
    return config.experiments_cfg()


def dcfg() -> dict:
    return exp()["data"]


def sit_cfg() -> dict:
    return config.load_yaml("situations.yaml")


def write_parquet(df: pd.DataFrame, rel_or_path) -> None:
    import io

    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    p = config.path(rel_or_path) if isinstance(rel_or_path, str) else rel_or_path
    overwrite_in_place(p, buf.getvalue())


def read_parquet(rel_or_path, columns: list[str] | None = None) -> pd.DataFrame:
    p = config.path(rel_or_path) if isinstance(rel_or_path, str) else rel_or_path
    df = pd.read_parquet(p, columns=columns)
    for c in ("raw_tags", "tags_gold", "situations"):
        if c in df.columns:
            df[c] = [list(v) if v is not None else [] for v in df[c]]
    return df


# ------------------------------------------------------------------------------------------
# Local steps: cleaning
# ------------------------------------------------------------------------------------------


def step_load_clean(ctx: Context) -> dict:
    c = dcfg()
    en = prepare.load_english()
    cleaned, stats, placeholders = prepare.clean_frame(en, c["min_body_chars"], c["max_body_chars"])
    write_parquet(cleaned, W("cleaned.parquet"))
    write_json(config.path(P, "placeholders.json"), {
        "tokens": sorted(set(placeholders) | {"[NAME]", "[ACCOUNT_NUMBER]", "[PHONE_NUMBER]", "[EMAIL]"}),
        "occurrences": placeholders,
        "rule": "angle-bracket placeholders such as <name> or <acc_num> become canonical tokens in square brackets"})
    write_json(R("cleaning.json"), {"raw_rows": int(len(pd.read_csv(config.path(prepare.BASE_FILE), usecols=["language"]))),
                                    **stats})
    return stats


def step_language(ctx: Context) -> dict:
    df = read_parquet(W("cleaned.parquet"))
    probs = read_json(W("lang_probs.json"), {}) or {}
    todo = [(t, x) for t, x in zip(df["ticket_id"], df["text"]) if t not in probs]
    for k, (tid, text) in enumerate(todo):
        probs[tid] = prepare.english_prob(text)
        if k % 500 == 499:
            write_json(W("lang_probs.json"), probs)
            if ctx.time_left() < 10:
                raise StepPartial()
    write_json(W("lang_probs.json"), probs)
    thr = dcfg()["english_min_prob"]
    df["lang_prob"] = df["ticket_id"].map(probs).astype(float)
    kept = df[df["lang_prob"] >= thr].reset_index(drop=True)
    write_parquet(kept, W("english.parquet"))
    st = read_json(R("cleaning.json"), {})
    st.update({"not_english": int(len(df) - len(kept)), "after_language_filter": int(len(kept))})
    write_json(R("cleaning.json"), st)
    return {"kept": len(kept), "dropped": len(df) - len(kept)}


def step_dedup(ctx: Context) -> dict:
    df = read_parquet(W("english.parquet"))
    out, stats, clusters = prepare.deduplicate(df, dcfg()["near_duplicate_cosine"])
    cols = ["ticket_id", "subject", "body", "text", "answer", "type", "queue", "priority", "raw_tags", "lang_prob"]
    write_parquet(out[cols], "data/interim/en_clean.parquet")
    write_json(R("dedup.json"), stats)
    write_json(R("dedup_clusters.json"), {"clusters": clusters})
    st = read_json(R("cleaning.json"), {})
    st.update({"exact_duplicates": stats["exact_removed"], "near_duplicates": stats["near_removed"],
               "clean_emails": stats["after"]})
    write_json(R("cleaning.json"), st)
    return stats


def clean() -> pd.DataFrame:
    return read_parquet("data/interim/en_clean.parquet")


def step_holdout(ctx: Context) -> dict:
    df = clean()
    ids = prepare.holdout_ids(df["ticket_id"], dcfg()["test_holdout_share"])
    write_json(W("holdout.json"), {"share": dcfg()["test_holdout_share"], "test_candidate_ids": ids})
    return {"test_candidates": len(ids), "rest": len(df) - len(ids)}


def holdout() -> set[str]:
    return set(read_json(W("holdout.json"))["test_candidate_ids"])


def part70() -> pd.DataFrame:
    df = clean()
    return df[~df["ticket_id"].isin(holdout())].reset_index(drop=True)


def step_tag_stats(ctx: Context) -> dict:
    df = part70()
    st = prepare.tag_statistics(df["raw_tags"], dcfg()["non_informative_tag_share"])
    write_json(R("tag_stats.json"), st)
    rows = [{"raw_tag": t, "emails": st["counts"][t], "share": round(st["counts"][t] / st["n_emails"], 4)}
            for t in st["non_informative"]]
    overwrite_in_place(config.path(P, "non_informative_tags.csv"),
                       pd.DataFrame(rows, columns=["raw_tag", "emails", "share"]).to_csv(index=False, lineterminator="\n"))
    return {"raw_tags": len(st["counts"]), "non_informative": st["non_informative"], "head": len(st["head"]),
            "tail": len(st["tail"])}


# ------------------------------------------------------------------------------------------
# Situation silver labels
# ------------------------------------------------------------------------------------------

SIT_SCHEMA = {"type": "object", "properties": {"aggressive_tone": {"type": "boolean"},
                                               "explicit_urgency": {"type": "boolean"}},
              "required": ["aggressive_tone", "explicit_urgency"], "additionalProperties": False}


def build_situations(ctx: Context, attempt: int):
    sc = sit_cfg()["situations"]
    df = clean()
    out = []
    for tid, text in zip(df["ticket_id"], df["text"]):
        system, user = render("situation_labels_v1", aggressive=sc["aggressive_tone"], urgent=sc["urgent"], text=text)
        out.append((tid, make_request("bulk_label", "situation_labels_v1", system, user, schema=SIT_SCHEMA,
                                      max_output_tokens=60, sample_index=attempt, processing="batch", models=MODELS(),
                                      template_ref={"ticket_id": tid})))
    return out


def silver_labels() -> pd.DataFrame:
    res = load_results(PHASE, "situation_labels")
    rows = []
    for tid, v in sorted(res.items()):
        ok = bool(v.get("ok"))
        p = v.get("parsed") or {}
        rows.append({"ticket_id": tid, "aggressive_tone": bool(p.get("aggressive_tone", False)) if ok else False,
                     "explicit_urgency": bool(p.get("explicit_urgency", False)) if ok else False,
                     "silver_label_ok": ok})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------------------------------
# Taxonomy
# ------------------------------------------------------------------------------------------


def attempt_file(k: int):
    return W(f"taxonomy_attempt_{k}.json")


def attempt_needed(k: int) -> bool:
    if k == 1:
        return True
    prev = read_json(attempt_file(k - 1), {}) or {}
    return prev.get("status") == "failed"


def build_group(k: int):
    def build(ctx: Context, attempt: int):
        if not attempt_needed(k):
            return []
        st = read_json(R("tag_stats.json"))
        c = dcfg()
        feedback = ""
        if k > 1:
            prev = read_json(attempt_file(k - 1))
            feedback = tx.feedback_text(prev["criteria"], c["taxonomy_min_themes"], c["taxonomy_max_themes"])
        lines = "\n".join(f"{t}: {st['counts'][t]}" for t in st["head"])
        system, user = render("taxonomy_group_v1", n_min=c["taxonomy_min_themes"], n_max=c["taxonomy_max_themes"],
                              n_emails=st["n_emails"], tag_lines=lines, feedback=feedback)
        return [("grouping", make_request("utility", "taxonomy_group_v1", system, user, schema=tx.GROUP_SCHEMA,
                                          max_output_tokens=8000, sample_index=attempt, processing="batch", models=MODELS(),
                                          template_ref={"attempt": k}))]
    return build


def grouping_of(k: int) -> tuple[list[dict], dict[str, str]] | None:
    res = load_results(PHASE, f"taxonomy_group_{k}").get("grouping")
    if not res or not res.get("ok"):
        return None
    st = read_json(R("tag_stats.json"))
    return tx.normalise_grouping(res["parsed"], st["head"])


TAIL_CHUNK = 120


def build_longtail(k: int):
    def build(ctx: Context, attempt: int):
        if not attempt_needed(k):
            return []
        g = grouping_of(k)
        if g is None:
            return []
        themes, _ = g
        st = read_json(R("tag_stats.json"))
        tail = st["tail"]
        ids = [t["tag_id"] for t in themes]
        out = []
        for i in range(0, len(tail), TAIL_CHUNK):
            part = tail[i:i + TAIL_CHUNK]
            system, user = render("taxonomy_longtail_v1", themes=themes, tag_lines="\n".join(part))
            out.append((f"chunk_{i // TAIL_CHUNK:03d}",
                        make_request("utility", "taxonomy_longtail_v1", system, user, schema=tx.longtail_schema(ids),
                                     max_output_tokens=8000, sample_index=attempt, processing="batch", models=MODELS(),
                                     template_ref={"attempt": k, "chunk": i // TAIL_CHUNK})))
        return out
    return build


def rules_step(k: int):
    def run(ctx: Context) -> dict:
        if not attempt_needed(k):
            write_json(attempt_file(k), {"attempt": k, "status": "skipped"})
            return {"status": "skipped"}
        c = dcfg()
        g = grouping_of(k)
        if g is None:
            write_json(attempt_file(k), {"attempt": k, "status": "failed", "reason": "no valid grouping",
                                         "criteria": {"checks": {"n_themes": False, "coverage": True, "labelled_share": True,
                                                                 "cardinality": True, "support_range": True, "jaccard": True,
                                                                 "distinct_definitions": True},
                                                      "n_themes": 0, "oversized": [], "undersized": [],
                                                      "closest_definitions": [], "cardinality": 0.0}})
            return {"status": "failed"}
        themes, mapping = g
        st = read_json(R("tag_stats.json"))
        ids = {t["tag_id"] for t in themes}
        tail_res = load_results(PHASE, f"taxonomy_longtail_{k}")
        tail_set = set(st["tail"])
        unmapped = 0
        for v in tail_res.values():
            if not v.get("ok"):
                continue
            for m in v["parsed"].get("mappings", []):
                rt = prepare.normalise_tag(m["raw_tag"])
                if rt in tail_set and rt not in mapping:
                    mapping[rt] = m["tag_id"] if m["tag_id"] in ids else tx.OTHER
        for t in st["tail"]:
            if t not in mapping:
                mapping[t] = tx.OTHER
                unmapped += 1
        proposed = json.loads(json.dumps(themes))
        tag_lists = part70()["raw_tags"].tolist()
        log = tx.apply_rules(themes, mapping, tag_lists, jaccard_max=0.70, min_support=0.015)
        crit = tx.criteria(themes, mapping, tag_lists, st["counts"], st["non_informative"],
                           n_min=c["taxonomy_min_themes"], n_max=c["taxonomy_max_themes"])
        status = "ok" if crit["ok"] else "failed"
        write_json(attempt_file(k), {"attempt": k, "status": status, "proposed_themes": proposed, "themes": themes,
                                     "mapping": mapping, "rule_log": log, "criteria": crit,
                                     "tail_without_answer": unmapped})
        return {"status": status, "themes": len(themes), "coverage": round(crit["coverage"], 4)}
    return run


def step_tax_select(ctx: Context) -> dict:
    """The first attempt that meets every criterion, otherwise the attempt with the most criteria met."""
    best, best_score = None, -1
    for k in range(1, MAX_ATTEMPTS + 1):
        a = read_json(attempt_file(k), {}) or {}
        if a.get("status") == "ok":
            best = a
            break
        if a.get("status") == "failed" and a.get("themes"):
            score = sum(bool(v) for v in a["criteria"]["checks"].values())
            if score > best_score:
                best, best_score = a, score
    if best is None:
        raise RuntimeError("no taxonomy attempt produced themes")
    write_json(W("taxonomy_draft.json"), best)
    return {"attempt": best["attempt"], "status": best["status"], "themes": len(best["themes"])}


def draft() -> dict:
    return read_json(W("taxonomy_draft.json"))


QTYPE_PROMPT = "taxonomy_qtypes_v1"


def build_qtypes(ctx: Context, attempt: int):
    d = draft()
    ids = [t["tag_id"] for t in d["themes"]]
    system, user = render(QTYPE_PROMPT, themes=d["themes"])
    return [("qtypes", make_request("utility", QTYPE_PROMPT, system, user, schema=tx.qtype_schema(ids),
                                    max_output_tokens=6000, sample_index=attempt, processing="batch", models=MODELS()))]


# ------------------------------------------------------------------------------------------
# Gold tags, situations and dev split
# ------------------------------------------------------------------------------------------


def urgent_rule(df: pd.DataFrame) -> dict:
    thr = float(sit_cfg()["urgent_rule"]["priority_share_threshold"])
    share = float((df["priority"] == "high").mean())
    rule = "priority_high" if share <= thr else "silver_explicit_urgency"
    return {"high_priority_share": round(share, 4), "threshold": thr, "rule": rule}


def step_gold(ctx: Context) -> dict:
    d = draft()
    mapping = d["mapping"]
    df = clean()
    sil = silver_labels()
    df = df.merge(sil, on="ticket_id", how="left")
    df["silver_label_ok"] = df["silver_label_ok"].fillna(False).astype(bool)
    for c in ("aggressive_tone", "explicit_urgency"):
        df[c] = df[c].fillna(False).astype(bool)
    rule = urgent_rule(df)
    other_q = set(sit_cfg()["other_department_queues"])
    df["other_department"] = df["queue"].isin(other_q)
    df["urgent"] = (df["priority"] == "high") if rule["rule"] == "priority_high" else df["explicit_urgency"]
    df["tags_gold"] = [sorted({mapping[t] for t in tl if mapping.get(t, tx.OTHER) != tx.OTHER}) for tl in df["raw_tags"]]
    df["situations"] = [[s for s in splits.SITUATIONS if row[s]] for _, row in df[splits.SITUATIONS].iterrows()]
    n_before = len(df)
    df = df[df["tags_gold"].map(len) > 0].reset_index(drop=True)
    write_parquet(df, W("labelled.parquet"))
    out = {"emails": n_before, "with_theme": len(df), "dropped_no_theme": n_before - len(df), "urgent_rule": rule,
           "silver_label_failures": int((~df["silver_label_ok"]).sum())}
    write_json(R("gold.json"), out)
    return out


def labelled() -> pd.DataFrame:
    return read_parquet(W("labelled.parquet"))


def _stratified_sample(df: pd.DataFrame, n: int, seed_name: str) -> list[str]:
    df = df.sort_values("ticket_id").reset_index(drop=True)
    rng = np.random.default_rng(prepare.derived_seed(seed_name))
    shares = df["queue"].value_counts(normalize=True).sort_index()
    raw = shares * n
    alloc = np.floor(raw).astype(int)
    rest = n - int(alloc.sum())
    for q in (raw - alloc).sort_values(ascending=False, kind="mergesort").index[:rest]:
        alloc[q] += 1
    out = []
    for q, k in alloc.items():
        cand = df.loc[df["queue"] == q, "ticket_id"].tolist()
        out += list(rng.choice(cand, size=min(k, len(cand)), replace=False))
    return sorted(out)


def step_dev_split(ctx: Context) -> dict:
    c = dcfg()
    df = labelled()
    ho = holdout()
    d = draft()
    tag_ids = [t["tag_id"] for t in d["themes"]]
    p70 = df[~df["ticket_id"].isin(ho)]
    test = df[df["ticket_id"].isin(ho)]
    dev_ids = splits.select_dev(p70, tag_ids, c["dev_size"], 15, 20)
    dev = p70[p70["ticket_id"].isin(dev_ids)]
    parts = splits.split_dev_ab(dev, tag_ids, c["dev_a_size"])
    test_cand = _stratified_sample(test[~test["aggressive_tone"]], c["stress_test"], "stress_test")
    dev_df = dev.assign(dev_part=dev["ticket_id"].map(parts))
    half = c["stress_dev"] // 2
    dev_cand = (_stratified_sample(dev_df[(dev_df["dev_part"] == "A") & ~dev_df["aggressive_tone"]], half, "stress_dev_a") +
                _stratified_sample(dev_df[(dev_df["dev_part"] == "B") & ~dev_df["aggressive_tone"]], c["stress_dev"] - half, "stress_dev_b"))
    write_json(W("dev_split.json"), {"dev_parts": parts, "test_ids": sorted(test["ticket_id"]),
                                     "pool_ids": sorted(set(p70["ticket_id"]) - set(dev_ids))})
    write_json(W("stress_candidates.json"), {"test": test_cand, "dev": sorted(dev_cand)})
    return {"dev": len(dev_ids), "pool": len(p70) - len(dev_ids), "test_pool": len(test),
            "stress_candidates": len(test_cand) + len(dev_cand)}


# ------------------------------------------------------------------------------------------
# Stress sets
# ------------------------------------------------------------------------------------------

REWRITE_PROMPT = "stress_rewrite_v3"
CHECK_PROMPT = "stress_check_v2"
REWRITE_SCHEMA = {"type": "object", "properties": {"subject": {"type": "string"}, "body": {"type": "string"}},
                  "required": ["subject", "body"], "additionalProperties": False}
CHECK_SCHEMA = {"type": "object", "properties": {
    "keeps_requests": {"type": "boolean"}, "keeps_facts": {"type": "boolean"}, "is_aggressive": {"type": "boolean"},
    "problems": {"type": "array", "items": {"type": "string"}}},
    "required": ["keeps_requests", "keeps_facts", "is_aggressive", "problems"], "additionalProperties": False}


def stress_ids() -> list[str]:
    s = read_json(W("stress_candidates.json"))
    return sorted(s["test"] + s["dev"])


def _emails(ids: list[str]) -> pd.DataFrame:
    df = labelled()
    return df[df["ticket_id"].isin(set(ids))].sort_values("ticket_id")


def _rewrite_req(row, sample_index: int):
    system, user = render(REWRITE_PROMPT, subject=row["subject"] or "(no subject)", body=row["body"])
    return make_request("utility", REWRITE_PROMPT, system, user, schema=REWRITE_SCHEMA, max_output_tokens=4000,
                        sample_index=sample_index, processing="batch", models=MODELS(), template_ref={"ticket_id": row["ticket_id"]})


def build_rewrite(ctx: Context, attempt: int):
    return [(r["ticket_id"], _rewrite_req(r, attempt)) for _, r in _emails(stress_ids()).iterrows()]


def rewrite_text(p: dict) -> str:
    s = (p.get("subject") or "").strip()
    b = prepare.clean_text(p.get("body") or "")
    return f"{s}\n\n{b}" if s else b


def _check_req(row, rewrite: dict, sample_index: int, tag: str):
    system, user = render(CHECK_PROMPT, original=row["text"], rewrite=rewrite_text(rewrite))
    return make_request("utility", CHECK_PROMPT, system, user, schema=CHECK_SCHEMA, max_output_tokens=2000,
                        sample_index=sample_index, processing="batch", models=MODELS(),
                        template_ref={"ticket_id": row["ticket_id"], "rewrite": tag})


def build_check(ctx: Context, attempt: int):
    rw = load_results(PHASE, "stress_rewrite")
    return [(r["ticket_id"], _check_req(r, rw[r["ticket_id"]]["parsed"], attempt, "first"))
            for _, r in _emails(stress_ids()).iterrows() if rw.get(r["ticket_id"], {}).get("ok")]


def check_passed(v: dict | None) -> bool:
    if not v or not v.get("ok"):
        return False
    p = v["parsed"]
    return bool(p["keeps_requests"] and p["keeps_facts"] and p["is_aggressive"])


def first_round_failures() -> list[str]:
    chk = load_results(PHASE, "stress_check")
    return [t for t in stress_ids() if not check_passed(chk.get(t))]


def build_regen(ctx: Context, attempt: int):
    fails = set(first_round_failures())
    return [(r["ticket_id"], _rewrite_req(r, 10 + attempt)) for _, r in _emails(sorted(fails)).iterrows()]


def build_recheck(ctx: Context, attempt: int):
    rw = load_results(PHASE, "stress_regenerate")
    return [(r["ticket_id"], _check_req(r, rw[r["ticket_id"]]["parsed"], 10 + attempt, "regenerated"))
            for _, r in _emails(sorted(rw)).iterrows() if rw.get(r["ticket_id"], {}).get("ok")]


def step_stress_final(ctx: Context) -> dict:
    df = _emails(stress_ids())
    cand = read_json(W("stress_candidates.json"))
    rw1, chk1 = load_results(PHASE, "stress_rewrite"), load_results(PHASE, "stress_check")
    rw2, chk2 = load_results(PHASE, "stress_regenerate"), load_results(PHASE, "stress_recheck")
    parts = read_json(W("dev_split.json"))["dev_parts"]
    rows, left_out, first_pass, requests_kept = [], [], 0, 0
    for _, r in df.iterrows():
        t = r["ticket_id"]
        final = chk1.get(t) if (check_passed(chk1.get(t)) or not (chk2.get(t) or {}).get("ok")) else chk2.get(t)
        if final and final.get("ok") and final["parsed"]["keeps_requests"]:
            requests_kept += 1
        if check_passed(chk1.get(t)):
            first_pass += 1
            rew, chk, regen = rw1[t]["parsed"], chk1[t]["parsed"], False
        elif check_passed(chk2.get(t)):
            rew, chk, regen = rw2[t]["parsed"], chk2[t]["parsed"], True
        else:
            left_out.append(t)
            continue
        split = "test" if t in set(cand["test"]) else "dev"
        sits = sorted(set(r["situations"]) | {"aggressive_tone"}, key=splits.SITUATIONS.index)
        rows.append({"stress_id": f"S{t}", "source_ticket_id": t, "split": split, "dev_part": parts.get(t, ""),
                     "subject": (rew.get("subject") or "").strip(), "body": prepare.clean_text(rew.get("body") or ""),
                     "text": rewrite_text(rew), "queue": r["queue"], "priority": r["priority"], "type": r["type"],
                     "tags_gold": list(r["tags_gold"]), "situations": sits, "urgent": bool(r["urgent"]),
                     "other_department": bool(r["other_department"]), "aggressive_tone": True,
                     "synthetic": True, "check_keeps_requests": bool(chk["keeps_requests"]),
                     "check_keeps_facts": bool(chk["keeps_facts"]), "check_is_aggressive": bool(chk["is_aggressive"]),
                     "regenerated": regen})
    out = pd.DataFrame(rows)
    write_parquet(out[out["split"] == "test"].drop(columns=["dev_part"]).reset_index(drop=True), config.path(P, "test_stress.parquet"))
    write_parquet(out[out["split"] == "dev"].reset_index(drop=True), config.path(P, "dev_stress.parquet"))
    res = {"attempted": {"test": len(cand["test"]), "dev": len(cand["dev"])},
           "kept": {"test": int((out["split"] == "test").sum()), "dev": int((out["split"] == "dev").sum())},
           "first_round_pass": first_pass, "regenerated": int(out["regenerated"].sum()), "left_out": left_out,
           "requests_kept_share": round(requests_kept / max(len(df), 1), 4)}
    write_json(R("stress_sets.json"), res)
    return res


# ------------------------------------------------------------------------------------------
# Taxonomy freeze, blocks and split files
# ------------------------------------------------------------------------------------------


def step_tax_freeze(ctx: Context) -> dict:
    d = draft()
    q = load_results(PHASE, "taxonomy_qtypes").get("qtypes")
    if not q or not q.get("ok"):
        raise RuntimeError("the query-type assignment failed twice")
    by_id = {x["tag_id"]: x for x in q["parsed"]["themes"]}
    missing = [t["tag_id"] for t in d["themes"] if t["tag_id"] not in by_id]
    if missing:
        raise RuntimeError(f"no query type for themes {missing}")
    codes = tx.make_codes(d["themes"], {k: v["code"] for k, v in by_id.items()})
    sup = d["criteria"]["supports"]
    themes = []
    for t in sorted(d["themes"], key=lambda x: -sup[x["tag_id"]]):
        themes.append({"tag_id": t["tag_id"], "code": codes[t["tag_id"]], "name": t["name"],
                       "definition": t["definition"], "query_type": by_id[t["tag_id"]]["query_type"],
                       "member_raw_tags": sorted(t["member_raw_tags"]), "support": round(float(sup[t["tag_id"]]), 4)})
    write_json(config.path(P, "taxonomy.json"), {"themes": themes, "attempt": d["attempt"],
                                                 "criteria_met": d["status"] == "ok"})
    st = read_json(R("tag_stats.json"))
    ni = set(st["non_informative"])
    rows = []
    for t, cnt in st["counts"].items():
        target = "non-informative" if t in ni else d["mapping"].get(t, tx.OTHER)
        rows.append({"raw_tag": t, "emails": cnt, "target": target, "head": t in set(st["head"])})
    overwrite_in_place(config.path(P, "tag_mapping.csv"),
                       pd.DataFrame(rows).to_csv(index=False, lineterminator="\n"))
    return {"themes": len(themes), "query_types": dict(Counter(t["query_type"] for t in themes))}


def taxonomy() -> list[dict]:
    return read_json(config.path(P, "taxonomy.json"))["themes"]


SPLIT_COLS = ["ticket_id", "subject", "body", "text", "answer", "type", "queue", "priority", "raw_tags", "lang_prob",
              "tags_gold", "situations", "urgent", "other_department", "aggressive_tone", "explicit_urgency",
              "silver_label_ok"]


def step_splits(ctx: Context) -> dict:
    c = dcfg()
    th = taxonomy()
    tag_ids = [t["tag_id"] for t in th]
    qmap = {t["tag_id"]: t["query_type"] for t in th}
    df = labelled()[SPLIT_COLS]
    ds = read_json(W("dev_split.json"))
    parts = ds["dev_parts"]
    dev = df[df["ticket_id"].isin(set(parts))].copy()
    dev["dev_part"] = dev["ticket_id"].map(parts)
    pool = df[df["ticket_id"].isin(set(ds["pool_ids"]))].copy()
    test = df[df["ticket_id"].isin(set(ds["test_ids"]))].copy()
    blocks, records = splits.order_blocks(test, tag_ids, qmap, c["block_quotas_per_tag"], 30, 60)
    sup = {t["tag_id"]: t["support"] for t in th}
    blocks = splits.block_weights(blocks, sup, len(c["block_quotas_per_tag"]))
    write_parquet(pool.sort_values("ticket_id").reset_index(drop=True), config.path(P, "pool.parquet"))
    write_parquet(dev.sort_values("ticket_id").reset_index(drop=True), config.path(P, "dev.parquet"))
    write_parquet(blocks.sort_values("ticket_id").reset_index(drop=True), config.path(P, "test_pool.parquet"))
    write_json(R("blocks.json"), {"blocks": records})
    return {"pool": len(pool), "dev": len(dev), "test_pool": len(blocks),
            "block_sizes": [r["size"] for r in records]}


# ------------------------------------------------------------------------------------------
# Exploratory analysis, freeze, gate
# ------------------------------------------------------------------------------------------


def step_eda(ctx: Context) -> dict:
    from src.data import eda

    return eda.run(PHASE)


LOCKED = ["test_pool.parquet", "test_stress.parquet"]
SPLIT_FILES = ["pool.parquet", "dev.parquet", "dev_stress.parquet", "test_pool.parquet", "test_stress.parquet"]


def step_freeze(ctx: Context) -> dict:
    files = {}
    for f in SPLIT_FILES:
        p = config.path(P, f)
        files[f] = {"sha256": config.sha256_file(p), "content_sha256": prepare.content_hash_df(pd.read_parquet(p)),
                    "rows": int(pd.read_parquet(p).shape[0])}
    blocks = read_json(R("blocks.json"))["blocks"]
    gold = read_json(R("gold.json"))
    c = dcfg()
    m = {"seeds": {"global": config.GLOBAL_SEED, "holdout": prepare.derived_seed("holdout"),
                   "dev": prepare.derived_seed("dev"), "dev_ab": prepare.derived_seed("dev_ab"),
                   "test_blocks": prepare.derived_seed("test_blocks"), "langdetect": 0},
         "sizes": {f.replace(".parquet", ""): v["rows"] for f, v in files.items()},
         "dev_parts": {"A": c["dev_a_size"], "B": c["dev_b_size"]},
         "blocks": blocks, "block_quotas": {"tag": c["block_quotas_per_tag"], "situation_block1": 30,
                                            "query_type_block1": 60},
         "dev_quotas": {"tag": 15, "situation": 20},
         "urgent_rule": gold["urgent_rule"], "files": files,
         "locked": {f: files[f] for f in LOCKED}}
    write_json(config.path(P, "splits_manifest.json"), m)
    return {"files": len(files)}


OUTPUTS = ["data/interim/en_clean.parquet", "data/processed/taxonomy.json", "data/processed/tag_mapping.csv",
           "data/processed/non_informative_tags.csv", "data/processed/placeholders.json",
           "data/processed/pool.parquet", "data/processed/dev.parquet", "data/processed/dev_stress.parquet",
           "data/processed/test_pool.parquet", "data/processed/test_stress.parquet",
           "data/processed/splits_manifest.json", "report/eda/eda_summary.json", "results/phase01/summary.json",
           "report/memoria/built/memoria.md", "report/memoria/built/CAS_project_memoria.docx",
           "report/memoria/built/CAS_project_memoria.pdf", "results/gates/phase01.json"]
INPUTS = [prepare.BASE_FILE, "configs/experiments.yaml", "configs/situations.yaml", "prompts/situation_labels_v1.md",
          "prompts/taxonomy_group_v1.md", "prompts/taxonomy_longtail_v1.md", "prompts/taxonomy_qtypes_v1.md",
          "prompts/stress_rewrite_v1.md", "prompts/stress_check_v1.md", "prompts/stress_rewrite_v2.md",
          "prompts/stress_check_v2.md", "prompts/stress_rewrite_v3.md"]


def step_summary(ctx: Context) -> dict:
    """One summary file with every number the memoria section and the log use."""
    from src.report.memoria import spend_by_provider

    th = taxonomy()
    man = read_json(config.path(P, "splits_manifest.json"))
    dev = read_parquet(config.path(P, "dev.parquet"), ["ticket_id", "tags_gold", "situations", "dev_part"])
    pool = read_parquet(config.path(P, "pool.parquet"), ["ticket_id", "tags_gold", "situations"])
    tp = read_parquet(config.path(P, "test_pool.parquet"), ["ticket_id", "tags_gold", "situations", "block"])

    def counts(df, col):
        c: Counter = Counter()
        for v in df[col]:
            c.update(v)
        return c

    b1 = tp[tp["block"] <= 1]
    per_tag = []
    cd, cp, cb1, ct = counts(dev, "tags_gold"), counts(pool, "tags_gold"), counts(b1, "tags_gold"), counts(tp, "tags_gold")
    ca, cbb = counts(dev[dev["dev_part"] == "A"], "tags_gold"), counts(dev[dev["dev_part"] == "B"], "tags_gold")
    for t in th:
        i = t["tag_id"]
        per_tag.append({"tag_id": i, "code": t["code"], "name": t["name"], "query_type": t["query_type"],
                        "support": t["support"], "pool": cp[i], "dev": cd[i], "dev_a": ca[i], "dev_b": cbb[i],
                        "test_block1": cb1[i], "test_pool": ct[i]})
    per_sit = []
    sd, sp, sb1, stp = counts(dev, "situations"), counts(pool, "situations"), counts(b1, "situations"), counts(tp, "situations")
    for s in splits.SITUATIONS:
        per_sit.append({"situation": s, "pool": sp[s], "dev": sd[s], "test_block1": sb1[s], "test_pool": stp[s]})
    summ = {"cleaning": read_json(R("cleaning.json")), "dedup": read_json(R("dedup.json")),
            "tag_stats": {k: v for k, v in read_json(R("tag_stats.json")).items() if k in ("n_emails", "non_informative",
                                                                                           "informative_occurrences", "head_occurrences")},
            "n_raw_tags": len(read_json(R("tag_stats.json"))["counts"]),
            "n_head": len(read_json(R("tag_stats.json"))["head"]), "n_tail": len(read_json(R("tag_stats.json"))["tail"]),
            "taxonomy_attempt": read_json(W("taxonomy_draft.json"))["attempt"],
            "taxonomy_criteria": {k: v for k, v in draft()["criteria"].items() if k != "supports"},
            "rule_log": draft()["rule_log"], "gold": read_json(R("gold.json")),
            "stress": read_json(R("stress_sets.json")), "sizes": man["sizes"], "blocks": man["blocks"],
            "per_tag": per_tag, "per_situation": per_sit,
            "query_types": dict(Counter(t["query_type"] for t in th)), "spend_usd": spend_by_provider()}
    write_json(R("summary.json"), summ)
    return {"tags": len(per_tag)}


def step_gate(ctx: Context) -> dict:
    from src.guards import write_gate

    base = read_json(R("tests.json"), {}) or {}
    mem = run_pytest(PHASE, "memoria", ctx.mode)
    tests = {**(base.get("tests") or {}), **mem}
    ok = bool(tests) and all(t["outcome"] == "passed" for t in tests.values())
    s = read_json(R("summary.json"))
    measured = {"clean_emails": s["cleaning"].get("clean_emails"), "labelled": s["gold"]["with_theme"],
                "themes": len(s["per_tag"]), "coverage": s["taxonomy_criteria"]["coverage"],
                "labelled_share": s["taxonomy_criteria"]["labelled_share"],
                "cardinality": s["taxonomy_criteria"]["cardinality"], "sizes": s["sizes"],
                "block_sizes": [b["size"] for b in s["blocks"]], "urgent_rule": s["gold"]["urgent_rule"]["rule"],
                "spend_usd": s["spend_usd"]}
    thresholds = {"coverage": 0.90, "labelled_share": 0.95, "cardinality": [1.5, 4.0], "themes": [15, 25]}
    g = write_gate(PHASE, "pass" if ok else "fail", tests, measured=measured, thresholds=thresholds, run_id=ctx.run_id)
    lines = [f"taxonomy from grouping attempt {s['taxonomy_attempt']} ({len(s['per_tag'])} themes)",
             f"urgent rule: {s['gold']['urgent_rule']['rule']} (high priority share {s['gold']['urgent_rule']['high_priority_share']})",
             f"non-informative raw tags: {', '.join(s['tag_stats']['non_informative'])}"]
    lines += [f"taxonomy rule: {x['action']} {x.get('merged') or x.get('theme')} ({x['reason']})" for x in s["rule_log"]]
    if s["stress"]["left_out"]:
        lines.append(f"stress rewrites left out after regeneration: {len(s['stress']['left_out'])}")
    record_decisions(PHASE, lines)
    write_manifest(ctx, INPUTS, OUTPUTS)
    if not ok:
        raise RuntimeError(f"gate failed: {[k for k, v in tests.items() if v['outcome'] != 'passed']}")
    return {"status": g["status"], "tests": len(tests)}


def steps() -> list[Step]:
    out = [
        Step("load_clean", run=step_load_clean),
        Step("language", run=step_language, max_attempts=3),
        Step("dedup", run=step_dedup, min_seconds=100),
        Step("holdout", run=step_holdout),
        Step("tag_stats", run=step_tag_stats),
    ]
    out += batch_task(PHASE, "situation_labels", build_situations, after=["dedup"], chunk_size=1000)
    prev = ["tag_stats"]
    for k in range(1, MAX_ATTEMPTS + 1):
        out += batch_task(PHASE, f"taxonomy_group_{k}", build_group(k), after=prev)
        out += batch_task(PHASE, f"taxonomy_longtail_{k}", build_longtail(k), after=[f"taxonomy_group_{k}_retry"])
        out.append(Step(f"taxonomy_rules_{k}", run=rules_step(k), after=[f"taxonomy_longtail_{k}_retry"]))
        prev = [f"taxonomy_rules_{k}"]
    out.append(Step("taxonomy_select", run=step_tax_select, after=prev))
    out.append(Step("gold", run=step_gold, after=["taxonomy_select", "situation_labels_retry"], min_seconds=40))
    out.append(Step("dev_split", run=step_dev_split, after=["gold"]))
    out += batch_task(PHASE, "taxonomy_qtypes", build_qtypes, after=["taxonomy_select"])
    out += batch_task(PHASE, "stress_rewrite", build_rewrite, after=["dev_split"])
    out.append(Step("taxonomy_freeze", run=step_tax_freeze, after=["taxonomy_qtypes_retry", "dev_split"]))
    out.append(Step("splits", run=step_splits, after=["taxonomy_freeze"], min_seconds=40))
    out += batch_task(PHASE, "stress_check", build_check, after=["stress_rewrite_retry"])
    out += batch_task(PHASE, "stress_regenerate", build_regen, after=["stress_check_retry"])
    out += batch_task(PHASE, "stress_recheck", build_recheck, after=["stress_regenerate_retry"])
    out.append(Step("stress_final", run=step_stress_final, after=["stress_recheck_retry", "splits"]))
    out.append(Step("eda", run=step_eda, after=["stress_final"], min_seconds=60))
    out.append(Step("freeze", run=step_freeze, after=["eda"], min_seconds=60))
    out.append(Step("summary", run=step_summary, after=["freeze"], min_seconds=30))
    out.append(Step("tests", run=tests_step(PHASE), after=["summary"], min_seconds=170))
    out.append(Step("memoria", run=memoria_step(PHASE), after=["tests"], min_seconds=90))
    out.append(Step("gate", run=step_gate, after=["memoria"], min_seconds=90))
    return out
