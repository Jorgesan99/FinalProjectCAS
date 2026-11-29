"""Routing of the structured layer's sections and the router-selection rule (Phase 3).

A router turns a classification into the layer sections given to an A configuration: the global
items and the forms always, plus the sections of at most `max_tags` predicted tags (ranked by
confidence; the primary tag when no tag passes its threshold) and of the predicted situations.

Candidates per model: its own LLM classifier, the classical baseline, and their union (ranked by the
higher of the two confidences). Routing recall = share of an email's applicable layer items (from
the applicability labels) contained in the routed prompt.
"""
from __future__ import annotations

CANDIDATES = ["llm", "baseline", "union"]   # order used for ties: the LLM classifier first


def ranked(conf: dict, chosen) -> list[str]:
    return sorted(chosen, key=lambda t: (-float(conf.get(t, 0.0)), t))


def route(candidate: str, llm: dict | None, bl: dict, max_tags: int) -> dict:
    """`llm` / `bl`: {"tags": thresholded tag ids, "tag_conf": {id: conf}, "situations": [...], "primary": id}."""
    if candidate == "llm":
        tags = ranked(llm["tag_conf"], llm["tags"]) or [llm["primary"]]
        sits = set(llm["situations"])
    elif candidate == "baseline":
        tags = ranked(bl["tag_conf"], bl["tags"]) or [bl["primary"]]
        sits = set(bl["situations"])
    elif candidate == "union":
        both = set(llm["tags"]) | set(bl["tags"])
        conf = {t: max(float(llm["tag_conf"].get(t, 0.0)), float(bl["tag_conf"].get(t, 0.0))) for t in both}
        tags = ranked(conf, both) or [llm["primary"]]
        sits = set(llm["situations"]) | set(bl["situations"])
    else:
        raise ValueError(candidate)
    return {"tags": tags[:max_tags], "situations": sorted(sits)}


def delivered_items(routed: dict, index: dict) -> set[str]:
    ids = set(index.get("global", [])) | set(index.get("forms", []))
    for t in routed["tags"]:
        ids |= set((index.get("tags") or {}).get(t, []))
    for s in routed["situations"]:
        ids |= set((index.get("situations") or {}).get(s, []))
    return ids


def routable_items(index: dict) -> set[str]:
    ids: set[str] = set()
    for v in (index.get("tags") or {}).values():
        ids |= set(v)
    for v in (index.get("situations") or {}).values():
        ids |= set(v)
    return ids


def routed_tokens(routed: dict, section_tokens: dict) -> int:
    return int(section_tokens.get("global", 0) + section_tokens.get("forms", 0)
               + sum(section_tokens.get(f"tag:{t}", 0) for t in routed["tags"])
               + sum(section_tokens.get(f"situation:{s}", 0) for s in routed["situations"]))


def recall(applicable, delivered: set[str]) -> float | None:
    a = set(applicable)
    if not a:
        return None
    return len(a & delivered) / len(a)


def choose(stats: dict, margin: float) -> str:
    """Highest routing recall; a candidate within `margin` of it with fewer routed tokens is preferred;
    remaining ties go to the LLM classifier."""
    best = max(float(s["recall"]) for s in stats.values())
    eligible = [c for c in CANDIDATES if c in stats and float(stats[c]["recall"]) >= best - margin - 1e-9]
    return min(eligible, key=lambda c: (round(float(stats[c]["tokens"]), 6), CANDIDATES.index(c)))
