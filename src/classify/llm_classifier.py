"""LLM classifier: prompt variables, output schema, validation and requests (Phase 3).

The classifier returns every tag that may apply with a confidence, a confidence for each situation
and a primary tag. An answer that is not valid (schema, unknown id, a confidence outside [0, 1], no
tag) is re-asked at most twice with a short description of the problem; each re-ask doubles the
output cap. The attempt chain of an item is followed through the response cache, so Flex calls and
batch calls give the same chain and a replay reproduces it.
"""
from __future__ import annotations

import json

from src.llm import LLMRequest, make_request
from src.prompts import render

SITS = ["urgent", "other_department", "aggressive_tone"]
ROLES = {"4.1m": "gen_small_gpt4", "5.4m": "gen_small_gpt5", "6L": "gen_small_gpt6", "6S": "gen_strong"}
LABELS = {"4.1m": "GPT-4.1 mini", "5.4m": "GPT-5.4 mini", "6L": "GPT-6 Luna", "6S": "GPT-6 Sol"}

URGENT_EXPLICIT = ("The email explicitly states that the matter is urgent, gives a deadline, or describes a "
                   "business impact that requires a fast response (for example work stopped, losses, customers "
                   "affected). A ticket that only describes a problem, without urgency or impact, is not urgent.")
NOT_AGGRESSIVE = "Plain dissatisfaction, a complaint or a firm request written politely is not aggressive."
INVALID_STATUS = "the output was not valid JSON matching the required schema, or it was cut at the output token limit"


def situation_defs(sit_cfg: dict, urgent_rule: str) -> list[dict]:
    s = sit_cfg["situations"]
    other = ", ".join(sit_cfg.get("other_department_queues") or [])
    urgent = URGENT_EXPLICIT if urgent_rule.startswith("silver") else " ".join(s["urgent"]["definition"].split())
    return [
        {"situation_id": "urgent", "definition": urgent, "anchors": list(s["urgent"].get("anchors") or [])},
        {"situation_id": "other_department",
         "definition": " ".join(s["other_department"]["definition"].split())
         + (f" Departments other than customer support: {other}." if other else ""),
         "anchors": list(s["other_department"].get("anchors") or [])},
        {"situation_id": "aggressive_tone",
         "definition": " ".join(s["aggressive_tone"]["definition"].split()) + " " + NOT_AGGRESSIVE,
         "anchors": list(s["aggressive_tone"].get("anchors") or [])},
    ]


def prompt_vars(taxonomy: list[dict], sit_cfg: dict, urgent_rule: str, examples: list[dict],
                definitions: dict | None = None, contrastive: list[dict] | None = None) -> dict:
    definitions = definitions or {}
    tags = [{"tag_id": t["tag_id"], "name": t["name"], "definition": definitions.get(t["tag_id"], t["definition"])}
            for t in taxonomy]
    return {"tags": tags, "situations": situation_defs(sit_cfg, urgent_rule), "examples": examples,
            "contrastive": contrastive or []}


def schema(tag_ids: list[str]) -> dict:
    conf = {"type": "number"}
    return {
        "type": "object", "additionalProperties": False, "required": ["tags", "situations", "primary_tag"],
        "properties": {
            "tags": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["tag_id", "confidence"],
                "properties": {"tag_id": {"type": "string", "enum": list(tag_ids)}, "confidence": conf}}},
            "situations": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["situation_id", "confidence"],
                "properties": {"situation_id": {"type": "string", "enum": list(SITS)}, "confidence": conf}}},
            "primary_tag": {"type": "string", "enum": list(tag_ids)},
        },
    }


def check(parsed, tag_ids: list[str]) -> str:
    """'' for a valid answer, otherwise a short description of the problem."""
    if not isinstance(parsed, dict):
        return "the output was not a JSON object"
    tags = parsed.get("tags") or []
    if not tags:
        return "no tag was given; at least one tag is required"
    seen: set[str] = set()
    for t in tags:
        tid = t.get("tag_id")
        if tid not in tag_ids:
            return f"unknown tag id {tid!r}"
        if tid in seen:
            return f"tag {tid} is listed twice"
        seen.add(tid)
        c = t.get("confidence")
        if isinstance(c, bool) or not isinstance(c, (int, float)) or not 0 <= c <= 1:
            return f"the confidence of {tid} is outside [0, 1]"
    seen = set()
    for s in parsed.get("situations") or []:
        sid = s.get("situation_id")
        if sid not in SITS:
            return f"unknown situation id {sid!r}"
        if sid in seen:
            return f"situation {sid} is listed twice"
        seen.add(sid)
        c = s.get("confidence")
        if isinstance(c, bool) or not isinstance(c, (int, float)) or not 0 <= c <= 1:
            return f"the confidence of {sid} is outside [0, 1]"
    if parsed.get("primary_tag") not in tag_ids:
        return "primary_tag is not a valid tag id"
    return ""


def outcome(hit: dict, tag_ids: list[str]) -> tuple[dict | None, str]:
    """The valid parsed answer of a cached response, or None and the reason it is not valid."""
    if hit.get("status") != "ok":
        return None, INVALID_STATUS
    parsed = hit.get("parsed")
    if parsed is None:
        try:
            parsed = json.loads(hit.get("text") or "")
        except (json.JSONDecodeError, TypeError):
            return None, INVALID_STATUS
    problem = check(parsed, tag_ids)
    return (None, problem) if problem else (parsed, "")


def retry_note(reason: str) -> str:
    return (f"\n\nYour previous answer to this email was rejected: {reason}. "
            "Answer again with a single JSON object that follows the required schema.")


def request(version: str, row: dict, attempt: int, reason: str, variables: dict, tag_ids: list[str], *,
            snapshot: str, effort, cap: int, processing: str, sample_index: int = 0,
            models: dict | None = None) -> LLMRequest:
    system, user = render(version, **variables, subject=row.get("subject") or "", body=row.get("body") or "")
    if attempt:
        user += retry_note(reason)
    return make_request("classification", version, system, user, schema=schema(tag_ids), schema_name="classification",
                        effort=effort, max_output_tokens=int(cap) * (2 ** attempt), sample_index=sample_index,
                        processing=processing, model=snapshot, models=models,
                        template_ref={"prompt": version, "key": row["key"], "attempt": attempt})


def confidences(parsed: dict, tag_ids: list[str]) -> tuple[dict, dict, str]:
    tc = {t["tag_id"]: float(t["confidence"]) for t in parsed.get("tags") or []}
    sc = {s["situation_id"]: float(s["confidence"]) for s in parsed.get("situations") or []}
    return {t: tc.get(t, 0.0) for t in tag_ids if t in tc}, {s: sc.get(s, 0.0) for s in SITS}, parsed["primary_tag"]
