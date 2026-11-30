"""Layer revision loop (Phase 6): error clusters and their attribution, the reviser's change lists and
their validation, and the stopping rule.

* **Error units.** Every error that the reviewer logged for a dev-A response is one unit, with its
  category, severity, evidence, the email's situations, gold tags and query types.
* **Attribution** of a unit to a cause, using the applicability labels of the layer version the
  configuration received: `document` when the reviewer's evidence says that the documentation lacks the
  information; `classification` when an applicable topic or situation item was not routed (A only);
  `generation` when every applicable topic or situation item was in the prompt; `layer` when no topic or
  situation item applies. Global items and forms are in every prompt and are not used for attribution.
* **Clusters:** first by error category x situation (the email's first situation in the order aggressive
  tone, other department, urgent, or `none`), then by tag. A cluster needs at least `min_emails` distinct
  dev-A emails. A tag sub-cluster that qualifies is kept; a category x situation cluster is kept when none
  of its tag sub-clusters qualifies. Clusters are ranked by the summed severity weight of their emails.
* **Changes** are applied one by one and atomically; a change that breaks a rule is rejected with its
  reason and the layer stays as it was before it.
* **Stopping rule:** a new version is accepted when it improves the primary endpoint on dev-A by the
  minimum gain (or mean `overall` by its minimum gain), and the one-sided bootstrap lower bounds of its
  dev-B changes stay above the tolerances, and its dev-B unsupported-claim rate does not increase.
"""
from __future__ import annotations

import re
from collections import defaultdict

import numpy as np

from src.knowledge import document as tdoc
from src.knowledge import layer as lay

SEVERITY_WEIGHT = {"critical": 3, "major": 2, "minor": 1}
SIT_ORDER = ["aggressive_tone", "other_department", "urgent"]
CAUSES = ["document", "classification", "generation", "layer"]
ACTIONS = ["add", "modify", "deprecate"]
DOC_GAP_RE = re.compile(
    r"(?:documentation|document)\s+(?:does not|doesn't|do not|gives no|has no|lists no|lists none|contains no|"
    r"says nothing|is silent|provides no|states no|mentions no|offers no)"
    r"|not (?:stated|covered|documented|listed|mentioned|specified|given|provided|described|defined|included) "
    r"(?:in|by) the (?:technical )?(?:documentation|document)"
    r"|no (?:information|details?|mention|guidance) (?:in|from) the (?:technical )?(?:documentation|document)",
    re.I)
GLOBAL_ID_RE = re.compile(r"^(?:GL-\d{2}|FM-\d{2})$")


# --------------------------------------------------------------------------------------------
# Error units, attribution and clusters
# --------------------------------------------------------------------------------------------


def scoped(ids) -> set[str]:
    """Topic and situation items (global guidelines and forms excluded)."""
    return {i for i in ids if not GLOBAL_ID_RE.match(i)}


def attribute(evidence: str, applicable, delivered, whole_layer: bool) -> str:
    if DOC_GAP_RE.search(evidence or ""):
        return "document"
    app = scoped(applicable)
    if not whole_layer and app - set(delivered):
        return "classification"
    if app:
        return "generation"
    return "layer"


def situation_group(situations) -> str:
    for s in SIT_ORDER:
        if s in set(situations or []):
            return s
    return "none"


def error_units(rows: list[dict], applicability: dict, qtype: dict) -> list[dict]:
    """rows: review rows (key, config_id, layer_version, errors (list), situations, tags_gold, delivered,
    whole_layer). applicability: key -> applicable item ids of the layer version the row received."""
    out = []
    for r in rows:
        for j, e in enumerate(r["errors"]):
            app = applicability.get(r["key"], [])
            out.append({"key": r["key"], "config_id": r["config_id"], "layer_version": r["layer_version"], "n": j,
                        "category": e["category"], "severity": e["severity"], "evidence": e.get("evidence", ""),
                        "situation": situation_group(r["situations"]), "tags": sorted(r["tags_gold"]),
                        "query_types": sorted({qtype[t] for t in r["tags_gold"] if t in qtype}),
                        "cause": attribute(e.get("evidence", ""), app, r["delivered"], r["whole_layer"])})
    return out


def _weight(units: list[dict]) -> int:
    best: dict[str, int] = {}
    for u in units:
        best[u["key"]] = max(best.get(u["key"], 0), SEVERITY_WEIGHT.get(u["severity"], 1))
    return sum(best.values())


def _summary(cid: str, level: str, category: str, situation: str, tag: str | None, units: list[dict],
             qtype: dict) -> dict:
    causes = defaultdict(int)
    for u in units:
        causes[u["cause"]] += 1
    qts = defaultdict(int)
    for u in units:
        for q in u["query_types"]:
            qts[q] += 1
    return {"cluster_id": cid, "level": level, "category": category, "situation": situation, "tag": tag,
            "query_type": qtype.get(tag) if tag else (max(sorted(qts), key=lambda q: qts[q]) if qts else None),
            "emails": sorted({u["key"] for u in units}), "n_emails": len({u["key"] for u in units}),
            "n_errors": len(units), "weight": _weight(units),
            "severities": dict(sorted(defaultdict(int, {s: sum(1 for u in units if u["severity"] == s)
                                                        for s in SEVERITY_WEIGHT}).items())),
            "causes": dict(sorted(causes.items())), "configs": sorted({u["config_id"] for u in units})}


def clusters(units: list[dict], qtype: dict, min_emails: int) -> list[dict]:
    lvl1: dict[tuple, list] = defaultdict(list)
    for u in units:
        lvl1[(u["category"], u["situation"])].append(u)
    out = []
    for (cat, sit), us in lvl1.items():
        subs = defaultdict(list)
        for u in us:
            for t in u["tags"]:
                subs[t].append(u)
        kept = {t: v for t, v in subs.items() if len({x["key"] for x in v}) >= min_emails}
        if kept:
            for t, v in kept.items():
                out.append(_summary("", "tag", cat, sit, t, v, qtype))
        elif len({x["key"] for x in us}) >= min_emails:
            out.append(_summary("", "situation", cat, sit, None, us, qtype))
    out.sort(key=lambda c: (-c["weight"], -c["n_emails"], c["category"], c["situation"], c["tag"] or ""))
    for i, c in enumerate(out, 1):
        c["cluster_id"] = f"C{i:02d}"
    return out


def attribution_table(units: list[dict]) -> dict:
    by: dict[str, dict] = {}
    for u in units:
        d = by.setdefault(u["config_id"], {c: 0 for c in CAUSES})
        d[u["cause"]] += 1
    tot = {c: sum(v[c] for v in by.values()) for c in CAUSES}
    n = sum(tot.values())
    return {"by_config": by, "total": tot, "n": n,
            "shares": {c: (tot[c] / n if n else 0.0) for c in CAUSES}}


# --------------------------------------------------------------------------------------------
# Changes
# --------------------------------------------------------------------------------------------


def ngrams(text: str, n: int = 8) -> set[tuple[str, ...]]:
    w = re.findall(r"[a-z0-9@.\-+/:]+", (text or "").lower())
    return {tuple(w[i:i + n]) for i in range(0, max(0, len(w) - n + 1))}


def allowed_types(key: str) -> list[str]:
    k = lay.section_kind(key)
    return {"tag": ["qa", "guideline"], "situation": ["guideline"], "global": ["guideline"], "forms": ["form"]}[k]


def scope_of(key: str) -> str:
    k = lay.section_kind(key)
    return "global" if k in ("global", "forms") else k


def id_prefix(key: str, typ: str, codes: dict) -> str:
    k = lay.section_kind(key)
    if k == "global":
        return "GL-"
    if k == "forms":
        return "FM-"
    code = codes[key]
    return f"{'QA' if typ == 'qa' else 'GL'}-{code}-"


def next_id(items: list[dict], prefix: str) -> str:
    nums = [int(x["item_id"][len(prefix):]) for x in items
            if x["item_id"].startswith(prefix) and x["item_id"][len(prefix):].isdigit()]
    return f"{prefix}{(max(nums) + 1) if nums else 1:02d}"


def build_item(ch: dict, base: dict | None, key: str, typ: str, item_id: str) -> dict:
    qa = typ == "qa"
    k = lay.section_kind(key)
    tag_id = key[4:] if k == "tag" else None
    sit_id = key[10:] if k == "situation" else None
    return {"item_id": item_id, "section": key, "type": typ, "scope": scope_of(key), "tag_id": tag_id,
            "situation_id": sit_id, "question": (ch.get("question") or "").strip() if qa else "",
            "text": (ch.get("text") or "").strip(),
            "info_to_request": [x.strip() for x in (ch.get("info_to_request") or []) if x and x.strip()] if qa else [],
            "escalate": bool(ch.get("escalate")) if qa else None,
            "kind": ch.get("kind") or (base or {}).get("kind") or "good_practice",
            "severity": ch.get("severity") or (base or {}).get("severity") or "major",
            "pattern": (base or {}).get("pattern"), "pattern_example": (base or {}).get("pattern_example"),
            "sources": sorted(dict.fromkeys(ch.get("sources") or [])), "status": "active"}


def count_problem(key: str, items: list[dict], lc: dict) -> str | None:
    sec = [x for x in lay.active(items) if x["section"] == key]
    kind = lay.section_kind(key)
    if kind == "tag":
        n = sum(x["type"] == "qa" for x in sec)
        lo, hi = lc["qa_per_tag"]
        if not lo <= n <= hi:
            return f"the topic section would have {n} question-and-answer entries (allowed {lo} to {hi})"
    elif kind == "situation" and len(sec) < lc["situation_guidelines_min"]:
        return f"the situation section would have {len(sec)} guidelines (at least {lc['situation_guidelines_min']})"
    elif kind == "global" and len(sec) < lc["global_guidelines"][0]:
        return f"the global section would have {len(sec)} guidelines (at least {lc['global_guidelines'][0]})"
    elif kind == "forms" and len(sec) < lc["forms"][0]:
        return f"the forms section would have {len(sec)} items (at least {lc['forms'][0]})"
    return None


def apply_changes(items: list[dict], changes: list[dict], env: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """Apply a change list one change at a time. `env` holds: keys, codes (section key -> code), taxonomy,
    sit_codes, lc (layer config), budget (lay.budget_limits), catalogue (norm list, norm set), td_ids,
    cluster_ids, changes_max, email_ngrams, rubric_ngrams. Returns (items, accepted, rejected)."""
    cur = [dict(x) for x in items]
    accepted, rejected = [], []
    touched: dict[str, int] = {}
    limits, total = env["budget"]["limits"], env["budget"]["total"]
    for i, ch in enumerate(changes):
        rec = {"n": i + 1, **{k: ch.get(k) for k in ("action", "item_id", "section", "type", "cluster_ids",
                                                    "justification")}}

        def reject(reason: str) -> None:
            rejected.append({**rec, "reason": reason})

        if i >= env["changes_max"]:
            reject(f"beyond the limit of {env['changes_max']} changes")
            continue
        act = ch.get("action")
        if act not in ACTIONS:
            reject(f"unknown action {act!r}")
            continue
        cl = [c for c in (ch.get("cluster_ids") or []) if c]
        if not cl or not set(cl) <= set(env["cluster_ids"]):
            reject("the change is not linked to an error cluster of this iteration")
            continue
        by_id = {x["item_id"]: x for x in cur}
        if act in ("modify", "deprecate"):
            old = by_id.get((ch.get("item_id") or "").strip())
            if old is None or old["status"] != "active":
                reject(f"no active item {ch.get('item_id')!r} to {act}")
                continue
            key, typ, iid = old["section"], old["type"], old["item_id"]
        else:
            old = None
            key, typ = ch.get("section"), ch.get("type")
            if key not in env["keys"]:
                reject(f"unknown section {key!r}")
                continue
            if typ not in allowed_types(key):
                reject(f"an item of type {typ!r} cannot be added to section {key}")
                continue
            iid = next_id(cur, id_prefix(key, typ, env["codes"]))
        rec.update({"item_id": iid, "section": key, "type": typ})
        if iid in touched:
            reject(f"the item {iid} was already changed by change {touched[iid]}")
            continue
        if act == "deprecate":
            new = {**old, "status": "deprecated"}
        else:
            new = build_item(ch, old, key, typ, iid)
            if not new["text"] or (typ == "qa" and not new["question"]):
                reject("the item has no text" if not new["text"] else "the question-and-answer entry has no question")
                continue
            if not set(new["sources"]) <= set(env["td_ids"]):
                reject("a source is not a section of the technical documentation")
                continue
            bad = [v["value"] for v in tdoc.extract_values(lay.item_text(new))
                   if not tdoc.value_covered(v["value"], env["catalogue"][0], env["catalogue"][1])]
            if bad:
                reject(f"the value {bad[0]!r} is not written this way in the technical documentation")
                continue
            rp = lay.regex_problem(new)
            if rp:
                reject(rp)
                continue
            g = ngrams(lay.item_text(new))
            if g & env["email_ngrams"]:
                reject("the item repeats an 8-word sequence of a development email (not general)")
                continue
            if g & env["rubric_ngrams"]:
                reject("the item repeats an 8-word sequence of the reviewer's rubric")
                continue
            if old is not None and all(new[f] == old[f] for f in ("question", "text", "info_to_request", "escalate",
                                                                     "kind", "severity", "sources")):
                reject("the modification changes nothing")
                continue
        trial = [new if x["item_id"] == iid else x for x in cur] if old is not None else cur + [new]
        cp = count_problem(key, trial, env["lc"])
        if cp:
            reject(cp)
            continue
        toks = lay.section_tokens(trial, env["taxonomy"], env["sit_codes"], env["keys"])
        if toks[key] > lay.limit_of(key, limits):
            reject(f"section {key} would have {toks[key]} tokens (limit {lay.limit_of(key, limits)})")
            continue
        if sum(toks.values()) > total:
            reject(f"the layer would have {sum(toks.values())} tokens (budget {total})")
            continue
        cur = trial
        touched[iid] = i + 1
        accepted.append({**rec, "change": {k: ch.get(k) for k in ("question", "text", "info_to_request", "escalate",
                                                                  "kind", "severity", "sources")},
                         "before": old, "after": new})
    return cur, accepted, rejected


def revert(items: list[dict], base_items: list[dict], change: dict) -> list[dict]:
    """Undo one accepted change (restore the item of the base version, or drop an added item)."""
    iid = change["item_id"]
    base = {x["item_id"]: x for x in base_items}
    if iid in base:
        return [dict(base[iid]) if x["item_id"] == iid else x for x in items]
    return [x for x in items if x["item_id"] != iid]


def diff(old_items: list[dict], new_items: list[dict]) -> dict:
    """Item ids added, modified and deprecated between two versions."""
    old = {x["item_id"]: x for x in old_items}
    new = {x["item_id"]: x for x in new_items}
    added = sorted(i for i in new if i not in old and new[i]["status"] == "active")
    deprecated = sorted(i for i in new if i in old and old[i]["status"] == "active" and new[i]["status"] == "deprecated")
    modified = sorted(i for i in new if i in old and old[i]["status"] == "active" and new[i]["status"] == "active"
                      and old[i] != new[i])
    return {"added": added, "modified": modified, "deprecated": deprecated}


# --------------------------------------------------------------------------------------------
# Stopping rule
# --------------------------------------------------------------------------------------------


def lower_bound(diffs, n_boot: int, level: float, seed: int) -> float:
    """One-sided lower bound of the mean of paired differences (percentile bootstrap)."""
    d = np.asarray(list(diffs), dtype=float)
    if d.size == 0:
        return float("nan")
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, d.size, size=(n_boot, d.size))
    means = d[idx].mean(axis=1)
    return float(np.quantile(means, 1.0 - level))


def paired(cur: dict, new: dict, field: str, valid_only: bool) -> list[float]:
    """Paired differences new - cur over the common emails. Each argument maps key -> row dict."""
    out = []
    for k in sorted(set(cur) & set(new)):
        a, b = cur[k], new[k]
        if valid_only and (a["system_error"] or b["system_error"]):
            continue
        out.append(float(b[field]) - float(a[field]))
    return out


def rate(rows: dict, field: str, valid_only: bool = False) -> float:
    vals = [float(r[field]) for r in rows.values() if not (valid_only and r["system_error"])]
    return float(np.mean(vals)) if vals else float("nan")


def unsupported_rate(rows: dict) -> float:
    vals = [float(r["n_unsupported"] > 0) for r in rows.values() if not r["system_error"]]
    return float(np.mean(vals)) if vals else float("nan")


def stopping_decision(cur_a: dict, new_a: dict, cur_b: dict, new_b: dict, primary: str, rule: dict,
                      seed: int) -> dict:
    """cur_a/new_a/cur_b/new_b: key -> row ({primary}, overall, n_unsupported, system_error) on natural dev-A and
    dev-B emails. System errors count as not acceptable and not defect-free; `overall` is compared on the pairs
    where both versions have a valid response."""
    gain_p = rate(new_a, primary) - rate(cur_a, primary)
    gain_o = float(np.mean(paired(cur_a, new_a, "overall", True))) if paired(cur_a, new_a, "overall", True) else 0.0
    lb_p = lower_bound(paired(cur_b, new_b, primary, False), rule["bootstrap"], rule["one_sided_level"], seed)
    lb_o = lower_bound(paired(cur_b, new_b, "overall", True), rule["bootstrap"], rule["one_sided_level"], seed + 1)
    uns_cur, uns_new = unsupported_rate(cur_b), unsupported_rate(new_b)
    c_dev_a = gain_p >= rule["primary_gain_pp"] - 1e-12 or gain_o >= rule["overall_gain"] - 1e-12
    c_dev_b = lb_p > rule["devb_primary_lb"] and lb_o > rule["devb_overall_lb"]
    c_uns = uns_new <= uns_cur + 1e-12
    return {"dev_a": {"primary_cur": rate(cur_a, primary), "primary_new": rate(new_a, primary), "primary_gain": gain_p,
                      "overall_gain": gain_o, "met": bool(c_dev_a)},
            "dev_b": {"primary_cur": rate(cur_b, primary), "primary_new": rate(new_b, primary),
                      "primary_change": rate(new_b, primary) - rate(cur_b, primary), "primary_lb": lb_p,
                      "overall_change": float(np.mean(paired(cur_b, new_b, "overall", True)) if paired(cur_b, new_b, "overall", True) else 0.0),
                      "overall_lb": lb_o, "met": bool(c_dev_b)},
            "unsupported": {"cur": uns_cur, "new": uns_new, "met": bool(c_uns)},
            "accepted": bool(c_dev_a and c_dev_b and c_uns)}


def final_version(evaluated: list[dict]) -> str:
    """evaluated: [{version, accepted, devb_primary, tokens}] for v2, v3, ... in order. The accepted version
    with the best dev-B primary endpoint (ties: the shorter layer); v1 if none was accepted."""
    acc = [e for e in evaluated if e["accepted"]]
    if not acc:
        return "v1"
    return min(acc, key=lambda e: (-round(e["devb_primary"], 12), e["tokens"], e["version"]))["version"]
