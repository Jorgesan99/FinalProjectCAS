"""The structured response layer: items, identifiers, rendering, token budget and index.

The layer is a JSON document (`knowledge/response_layer_vN.json`) whose items have stable
identifiers: `QA-<TAG>-NN` (question-and-answer entries of a tag), `GL-NN` (global guidelines),
`GL-<TAG>-NN` (guidelines of a tag), `GL-<SIT>-NN` (guidelines of a situation) and `FM-NN` (forms and
language). The rendered Markdown of each section is exactly what an architecture configuration
receives, and the token budget is counted on it.
"""
from __future__ import annotations

import re
from typing import Any

from src.knowledge.document import tokens

SITUATION_NAMES = {"urgent": "Urgent request", "other_department": "Request for another department",
                   "aggressive_tone": "Aggressive tone"}
ITEM_ID_RE = re.compile(r"^(QA-[A-Z]{2,6}-\d{2}|GL-\d{2}|GL-[A-Z]{2,6}-\d{2}|FM-\d{2})$")

ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "item_id": {"type": "string", "pattern": ITEM_ID_RE.pattern},
        "section": {"type": "string"},
        "type": {"enum": ["qa", "guideline", "form"]},
        "scope": {"enum": ["global", "tag", "situation"]},
        "tag_id": {"type": ["string", "null"]},
        "situation_id": {"type": ["string", "null"]},
        "question": {"type": "string"},
        "text": {"type": "string", "minLength": 1},
        "info_to_request": {"type": "array", "items": {"type": "string"}},
        "escalate": {"type": ["boolean", "null"]},
        "kind": {"enum": ["good_practice", "company_convention"]},
        "severity": {"enum": ["critical", "major", "minor"]},
        "pattern": {"type": ["string", "null"]},
        "pattern_example": {"type": ["string", "null"]},
        "sources": {"type": "array", "items": {"type": "string", "pattern": r"^TD-\d{2}$"}},
        "status": {"enum": ["active", "deprecated"]},
    },
    "required": ["item_id", "section", "type", "scope", "tag_id", "situation_id", "question", "text",
                 "info_to_request", "escalate", "kind", "severity", "pattern", "pattern_example", "sources", "status"],
    "additionalProperties": False,
}
LAYER_SCHEMA = {
    "type": "object",
    "properties": {"version": {"type": "string"}, "company": {"type": "string"}, "technical_doc_sha256": {"type": "string"},
                   "sections": {"type": "array"}, "items": {"type": "array", "items": ITEM_SCHEMA}},
    "required": ["version", "company", "technical_doc_sha256", "sections", "items"],
}


# --------------------------------------------------------------------------------------------
# Sections and identifiers
# --------------------------------------------------------------------------------------------


def section_keys(taxonomy: list[dict], situations: list[str]) -> list[str]:
    return ["global", "forms"] + [f"tag:{t['tag_id']}" for t in taxonomy] + [f"situation:{s}" for s in situations]


def section_title(key: str, taxonomy: list[dict], sit_codes: dict[str, str]) -> str:
    if key == "global":
        return "Global guidelines"
    if key == "forms":
        return "Forms and language"
    kind, k = key.split(":", 1)
    if kind == "tag":
        t = next(x for x in taxonomy if x["tag_id"] == k)
        return f"Topic: {t['name']} ({t['code']})"
    return f"Situation: {SITUATION_NAMES.get(k, k)} ({sit_codes[k]})"


def section_kind(key: str) -> str:
    return "tag" if key.startswith("tag:") else ("situation" if key.startswith("situation:") else key)


def _item(item_id: str, section: str, typ: str, scope: str, src: dict, tag_id=None, situation_id=None) -> dict:
    pattern = (src.get("pattern") or "").strip() or None
    example = (src.get("pattern_example") or "").strip() or None
    return {"item_id": item_id, "section": section, "type": typ, "scope": scope, "tag_id": tag_id,
            "situation_id": situation_id, "question": (src.get("question") or "").strip(),
            "text": (src.get("answer") if typ == "qa" and src.get("answer") is not None else src.get("text", "")).strip(),
            "info_to_request": [x.strip() for x in (src.get("info_to_request") or []) if x and x.strip()],
            "escalate": bool(src.get("escalate")) if typ == "qa" else None,
            "kind": src.get("kind", "good_practice"), "severity": src.get("severity", "major"),
            "pattern": pattern, "pattern_example": example if pattern else None,
            "sources": sorted(dict.fromkeys(src.get("sources") or [])), "status": "active"}


def items_from_tag(tag: dict, parsed: dict) -> list[dict]:
    key = f"tag:{tag['tag_id']}"
    out = [_item(f"QA-{tag['code']}-{k:02d}", key, "qa", "tag", q, tag_id=tag["tag_id"])
           for k, q in enumerate(parsed.get("qa") or [], 1)]
    out += [_item(f"GL-{tag['code']}-{k:02d}", key, "guideline", "tag", g, tag_id=tag["tag_id"])
            for k, g in enumerate(parsed.get("guidelines") or [], 1)]
    return out


def items_from_global(parsed: dict, sit_codes: dict[str, str]) -> list[dict]:
    out = [_item(f"GL-{k:02d}", "global", "guideline", "global", g) for k, g in enumerate(parsed.get("global") or [], 1)]
    for s, code in sit_codes.items():
        out += [_item(f"GL-{code}-{k:02d}", f"situation:{s}", "guideline", "situation", g, situation_id=s)
                for k, g in enumerate(parsed.get(s) or [], 1)]
    out += [_item(f"FM-{k:02d}", "forms", "form", "global", f) for k, f in enumerate(parsed.get("forms") or [], 1)]
    return out


def apply_fix(items: list[dict], parsed: dict) -> tuple[list[dict], list[dict]]:
    """Apply a fix answer to the items of one section. Returns (new items, change log)."""
    by_id = {x["item_id"]: x for x in parsed.get("items") or []}
    out, log = [], []
    for it in items:
        f = by_id.get(it["item_id"])
        if f is None or f.get("action") == "keep":
            out.append(it)
            continue
        if f.get("action") == "remove":
            log.append({"item_id": it["item_id"], "action": "remove"})
            continue
        new = _item(it["item_id"], it["section"], it["type"], it["scope"],
                    {**f, "answer": f.get("text"), "kind": f.get("kind") or it["kind"],
                     "severity": f.get("severity") or it["severity"]},
                    tag_id=it["tag_id"], situation_id=it["situation_id"])
        if it["type"] != "qa":
            new["question"], new["info_to_request"], new["escalate"] = "", [], None
        changed = {k for k in ("question", "text", "info_to_request", "escalate", "kind", "severity", "pattern",
                               "pattern_example", "sources") if new[k] != it[k]}
        log.append({"item_id": it["item_id"], "action": "revise", "fields": sorted(changed)})
        out.append(new)
    return out, log


# --------------------------------------------------------------------------------------------
# Rendering, budget and index
# --------------------------------------------------------------------------------------------


def render_item(it: dict) -> str:
    if it["type"] == "qa":
        info = "; ".join(it["info_to_request"]) or "nothing"
        return (f"- [{it['item_id']}] Q: {it['question']}\n  A: {it['text']}\n"
                f"  Ask for: {info}. Escalate: {'yes' if it['escalate'] else 'no'}.")
    return f"- [{it['item_id']}] {it['text']}"


def active(items: list[dict]) -> list[dict]:
    return [x for x in items if x["status"] == "active"]


def render_section(key: str, items: list[dict], taxonomy: list[dict], sit_codes: dict[str, str]) -> str:
    rows = [render_item(x) for x in active(items) if x["section"] == key]
    return f"### {section_title(key, taxonomy, sit_codes)}\n" + "\n".join(rows) + "\n"


def render_layer(layer: dict, taxonomy: list[dict], sit_codes: dict[str, str], keys: list[str]) -> str:
    head = (f"# {layer['company']}: structured response layer {layer['version']}\n\n"
            "Guidance for the support assistant on top of the technical documentation: question-and-answer "
            "entries, guidelines, and forms and language. Item identifiers are stable across versions.\n\n")
    return head + "\n".join(render_section(k, layer["items"], taxonomy, sit_codes) for k in keys)


def budget_limits(cfg: dict, n_tags: int, n_sits: int) -> dict:
    lim = cfg["limits"]
    total = cfg["budget_per_tag"] * n_tags + cfg["budget_per_situation"] * n_sits + cfg["budget_fixed"]
    share = cfg["v1_share"]
    return {"limits": dict(lim), "total": total, "v1_share": share,
            "v1_limits": {k: int(v * share) for k, v in lim.items()}, "v1_total": int(total * share)}


def limit_of(key: str, limits: dict) -> int:
    return limits[section_kind(key)]


def section_tokens(items: list[dict], taxonomy: list[dict], sit_codes: dict[str, str], keys: list[str]) -> dict[str, int]:
    return {k: tokens(render_section(k, items, taxonomy, sit_codes)) for k in keys}


def build_index(layer: dict, keys: list[str]) -> dict:
    idx: dict[str, Any] = {"version": layer["version"], "global": [], "forms": [], "tags": {}, "situations": {}}
    for k in keys:
        ids = [x["item_id"] for x in active(layer["items"]) if x["section"] == k]
        if k in ("global", "forms"):
            idx[k] = ids
        elif k.startswith("tag:"):
            idx["tags"][k[4:]] = ids
        else:
            idx["situations"][k[10:]] = ids
    return idx


def regex_problem(it: dict) -> str | None:
    if not it.get("pattern"):
        return None
    try:
        rx = re.compile(it["pattern"])
    except re.error as exc:
        return f"the pattern of {it['item_id']} does not compile ({exc})"
    if not it.get("pattern_example") or not rx.search(it["pattern_example"]):
        return f"the pattern of {it['item_id']} does not match its example"
    return None


def item_text(it: dict) -> str:
    """All text of an item that can state a fact."""
    return " ".join([it["question"], it["text"], " ".join(it["info_to_request"])]).strip()
