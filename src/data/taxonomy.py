"""Tag taxonomy: grouping of raw tags into business themes, long-tail mapping, merge rules, quality
criteria, query types and codes.

The utility model proposes the themes (prompt `taxonomy_group_v1`), maps the long-tail tags
(`taxonomy_longtail_v1`) and assigns a query type and a code to each final theme from its definition
(`taxonomy_qtypes_v1`). Merges, supports and every quality criterion are computed here.
"""
from __future__ import annotations

import itertools
import re
from collections import Counter

import numpy as np

QUERY_TYPES = ["procedure_policy", "technical", "general_info"]
OTHER = "other"

GROUP_SCHEMA = {
    "type": "object",
    "properties": {
        "themes": {"type": "array", "items": {
            "type": "object",
            "properties": {"tag_id": {"type": "string"}, "name": {"type": "string"},
                           "definition": {"type": "string"},
                           "member_raw_tags": {"type": "array", "items": {"type": "string"}}},
            "required": ["tag_id", "name", "definition", "member_raw_tags"], "additionalProperties": False}},
        "other": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["themes", "other"], "additionalProperties": False,
}


def longtail_schema(theme_ids: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {"mappings": {"type": "array", "items": {
            "type": "object",
            "properties": {"raw_tag": {"type": "string"}, "tag_id": {"type": "string", "enum": theme_ids + [OTHER]}},
            "required": ["raw_tag", "tag_id"], "additionalProperties": False}}},
        "required": ["mappings"], "additionalProperties": False,
    }


def qtype_schema(theme_ids: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {"themes": {"type": "array", "items": {
            "type": "object",
            "properties": {"tag_id": {"type": "string", "enum": theme_ids},
                           "query_type": {"type": "string", "enum": QUERY_TYPES},
                           "code": {"type": "string"}},
            "required": ["tag_id", "query_type", "code"], "additionalProperties": False}}},
        "required": ["themes"], "additionalProperties": False,
    }


def snake(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
    return s or "theme"


def normalise_grouping(parsed: dict, head: list[str]) -> tuple[list[dict], dict[str, str]]:
    """Themes with unique snake_case ids, and the mapping head tag -> theme id | other. A head tag the
    model did not place is mapped to `other`; a tag placed twice keeps its first theme."""
    head_set = set(head)
    themes, mapping, seen_ids = [], {}, set()
    for th in parsed.get("themes", []):
        tid = snake(th.get("tag_id") or th.get("name", ""))
        base, k = tid, 2
        while tid in seen_ids or tid == OTHER:
            tid, k = f"{base}_{k}", k + 1
        members = []
        for t in th.get("member_raw_tags", []):
            from src.data.prepare import normalise_tag

            t = normalise_tag(t)
            if t in head_set and t not in mapping:
                mapping[t] = tid
                members.append(t)
        if not members:
            continue
        seen_ids.add(tid)
        themes.append({"tag_id": tid, "name": th["name"].strip(), "definition": th["definition"].strip(),
                       "member_raw_tags": members})
    for t in head:
        mapping.setdefault(t, OTHER)
    return themes, mapping


def email_labels(tag_lists: list[list[str]], mapping: dict[str, str]) -> list[set[str]]:
    out = []
    for tl in tag_lists:
        out.append({mapping[t] for t in tl if mapping.get(t, OTHER) != OTHER})
    return out


def supports(labels: list[set[str]], ids: list[str]) -> dict[str, float]:
    n = max(len(labels), 1)
    c: Counter = Counter()
    for s in labels:
        c.update(s)
    return {i: c.get(i, 0) / n for i in ids}


def jaccard_pairs(labels: list[set[str]], ids: list[str]) -> dict[tuple[str, str], float]:
    idx = {t: k for k, t in enumerate(ids)}
    M = np.zeros((len(labels), len(ids)), dtype=bool)
    for r, s in enumerate(labels):
        for t in s:
            M[r, idx[t]] = True
    inter = M.T.astype(np.int32) @ M.astype(np.int32)
    cnt = np.diag(inter)
    out = {}
    for a, b in itertools.combinations(range(len(ids)), 2):
        union = cnt[a] + cnt[b] - inter[a, b]
        out[(ids[a], ids[b])] = float(inter[a, b] / union) if union else 0.0
    return out


def _merge(themes: list[dict], mapping: dict[str, str], keep: str, drop: str, reason: str, log: list) -> None:
    tk = next(t for t in themes if t["tag_id"] == keep)
    td = next(t for t in themes if t["tag_id"] == drop)
    tk["member_raw_tags"] = tk["member_raw_tags"] + td["member_raw_tags"]
    tk["definition"] = tk["definition"].rstrip(".") + f". This theme also includes {td['name'].lower()}."
    for k, v in list(mapping.items()):
        if v == drop:
            mapping[k] = keep
    themes.remove(td)
    log.append({"action": "merge", "into": keep, "merged": drop, "reason": reason})


def apply_rules(themes: list[dict], mapping: dict[str, str], tag_lists: list[list[str]], *,
                jaccard_max: float = 0.70, min_support: float = 0.015, cooc_merge_min: float = 0.25) -> list[dict]:
    """Merge themes with co-occurrence Jaccard >= jaccard_max; merge a theme with support below
    min_support into the theme it co-occurs with most (if that share >= cooc_merge_min), otherwise
    drop it (its raw tags go to `other`). Returns the log of actions; themes and mapping change in place."""
    log: list[dict] = []
    while True:
        ids = [t["tag_id"] for t in themes]
        labels = email_labels(tag_lists, mapping)
        sup = supports(labels, ids)
        jac = jaccard_pairs(labels, ids)
        hi = [(v, a, b) for (a, b), v in jac.items() if v >= jaccard_max]
        if hi:
            v, a, b = max(hi)
            keep, drop = (a, b) if sup[a] >= sup[b] else (b, a)
            _merge(themes, mapping, keep, drop, f"jaccard {v:.2f}", log)
            continue
        small = sorted([(s, i) for i, s in sup.items() if s < min_support])
        if small:
            s, i = small[0]
            with_i = [lab for lab in labels if i in lab]
            co: Counter = Counter()
            for lab in with_i:
                co.update(lab - {i})
            best = max(co.items(), key=lambda kv: (kv[1], kv[0]))[0] if co else None
            share = co[best] / len(with_i) if best and with_i else 0.0
            if best and share >= cooc_merge_min:
                _merge(themes, mapping, best, i, f"support {s:.4f} < {min_support}", log)
            else:
                td = next(t for t in themes if t["tag_id"] == i)
                for k, v in list(mapping.items()):
                    if v == i:
                        mapping[k] = OTHER
                themes.remove(td)
                log.append({"action": "drop", "theme": i, "reason": f"support {s:.4f} < {min_support}"})
            continue
        return log


def definition_max_cosine(themes: list[dict]) -> tuple[float, list[str]]:
    from sklearn.feature_extraction.text import TfidfVectorizer  # type: ignore

    if len(themes) < 2:
        return 0.0, []
    defs = [t["definition"] for t in themes]
    X = TfidfVectorizer(ngram_range=(1, 1), stop_words="english").fit_transform(defs)
    S = (X @ X.T).toarray()
    np.fill_diagonal(S, 0.0)
    a, b = np.unravel_index(int(np.argmax(S)), S.shape)
    return float(S[a, b]), [themes[a]["tag_id"], themes[b]["tag_id"]]


def criteria(themes: list[dict], mapping: dict[str, str], tag_lists: list[list[str]], counts: dict[str, int],
             non_informative: list[str], *, n_min: int, n_max: int, coverage_min: float = 0.90,
             labelled_min: float = 0.95, card_range: tuple[float, float] = (1.5, 4.0),
             support_range: tuple[float, float] = (0.015, 0.40), jaccard_max: float = 0.70,
             definition_cos_max: float = 0.85) -> dict:
    ids = [t["tag_id"] for t in themes]
    labels = email_labels(tag_lists, mapping)
    sup = supports(labels, ids)
    jac = jaccard_pairs(labels, ids)
    ni = set(non_informative)
    informative_occ = sum(c for t, c in counts.items() if t not in ni)
    covered_occ = sum(c for t, c in counts.items() if t not in ni and mapping.get(t, OTHER) != OTHER)
    coverage = covered_occ / max(informative_occ, 1)
    labelled = sum(1 for s in labels if s) / max(len(labels), 1)
    card = float(np.mean([len(s) for s in labels if s])) if any(labels) else 0.0
    max_j = max(jac.values()) if jac else 0.0
    dcos, dpair = definition_max_cosine(themes)
    oversized = sorted(i for i, s in sup.items() if s > support_range[1])
    undersized = sorted(i for i, s in sup.items() if s < support_range[0])
    checks = {
        "n_themes": n_min <= len(themes) <= n_max,
        "coverage": coverage >= coverage_min,
        "labelled_share": labelled >= labelled_min,
        "cardinality": card_range[0] <= card <= card_range[1],
        "support_range": not oversized and not undersized,
        "jaccard": max_j < jaccard_max,
        "distinct_definitions": dcos < definition_cos_max,
    }
    return {"ok": all(checks.values()), "checks": checks, "n_themes": len(themes), "coverage": coverage,
            "labelled_share": labelled, "cardinality": card, "max_jaccard": max_j,
            "max_definition_cosine": dcos, "closest_definitions": dpair, "oversized": oversized,
            "undersized": undersized, "supports": sup}


def feedback_text(crit: dict, n_min: int, n_max: int) -> str:
    """Constraints for the next grouping attempt, from the criteria the last attempt missed."""
    lines = []
    c = crit["checks"]
    if not c["n_themes"]:
        lines.append(f"The previous grouping ended with {crit['n_themes']} themes after the merge rules; "
                     f"produce between {n_min} and {n_max} themes that stay distinct.")
    if crit["oversized"]:
        lines.append("These themes covered more than 40% of the emails and must be split into narrower themes "
                     "by sub-grouping their raw tags: " + ", ".join(crit["oversized"]) + ".")
    if crit["undersized"] or not c["n_themes"]:
        lines.append("Avoid themes that cover less than 1.5% of the emails: merge rare tags into a related theme.")
    if not c["jaccard"]:
        lines.append("Some themes almost always occur together; merge themes that describe the same need.")
    if not c["coverage"] or not c["labelled_share"]:
        lines.append("Assign more of the listed tags to a theme; use `other` only for tags with no business meaning.")
    if not c["distinct_definitions"]:
        lines.append("Write clearly distinct definitions; the closest pair was " +
                     " and ".join(crit["closest_definitions"]) + ".")
    if not c["cardinality"]:
        lines.append(f"The mean number of themes per email was {crit['cardinality']:.2f}; aim for 1.5 to 4.")
    return "\n".join(f"- {x}" for x in lines)


def make_codes(themes: list[dict], proposed: dict[str, str]) -> dict[str, str]:
    """Unique 2-6 capital-letter codes: the model's proposal when valid and unused, otherwise a code
    built from the theme name."""
    used: set[str] = set()
    out: dict[str, str] = {}
    for th in themes:
        tid = th["tag_id"]
        cand = re.sub(r"[^A-Z]", "", (proposed.get(tid) or "").upper())
        if not (2 <= len(cand) <= 6) or cand in used:
            words = [w for w in re.split(r"[^A-Za-z]+", th["name"]) if w]
            options = []
            if len(words) >= 2:
                options.append("".join(w[0] for w in words)[:6].upper())
            letters = re.sub(r"[^A-Za-z]", "", th["name"]).upper()
            options += [letters[:k] for k in (4, 5, 6, 3)]
            options += [letters[:3] + str_letter for str_letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
            cand = next((o for o in options if 2 <= len(o) <= 6 and o.isalpha() and o not in used), None)
            if cand is None:
                raise ValueError(f"no unique code for theme {tid}")
        used.add(cand)
        out[tid] = cand
    return out
