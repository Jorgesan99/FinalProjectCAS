"""The reviewer program: a Claude model with a frozen rubric that judges a draft reply against the
company's technical document.

The reviewer receives the customer's e-mail, the whole technical document (cached system prefix), the
rubric with its anchors and the reply. It never receives the structured layer, predicted tags or
situations, `items_applied`, the configuration, the model or the dataset's reference answer.

Endpoints (computed in code from the review, never by the model):
* acceptable  = overall >= 4 and factual_accuracy >= 4 and no critical error;
* defect_free = acceptable and no error of any category or severity;
* QI          = mean of the six dimension scores (overall excluded).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

from src import config
from src.io_safe import read_json, write_new
from src.llm import LLMRequest, make_request
from src.prompts import render

DIMENSIONS = ["factual_accuracy", "precision", "completeness", "handling", "courtesy", "professionalism"]
SCORES = DIMENSIONS + ["overall"]
CATEGORIES = ["factual_error", "hallucination", "missing_request", "wrong_handling", "unsafe_promise", "privacy",
              "discourtesy", "unprofessional", "imprecise", "format"]
ALWAYS_CRITICAL = {"hallucination", "privacy", "unsafe_promise"}
SEVERITIES = ["critical", "major", "minor"]
BASE_RUBRIC = "reviewer_v1"
CORRECT_PROMPT = "reviewer_correct_v1"
OUTPUT_MARK = "\n## Output\n"
ITEM_ID_RE = re.compile(r"\b(?:QA-[A-Z]{2,6}-\d{2}|GL-\d{2}|GL-[A-Z]{2,6}-\d{2}|FM-\d{2})\b")


# --------------------------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def technical_doc() -> str:
    return config.path("knowledge", "technical_doc.md").read_text(encoding="utf-8").strip("\n")


@lru_cache(maxsize=1)
def company_name() -> str:
    return read_json(config.path("knowledge", "company.json"))["name"]


@lru_cache(maxsize=1)
def td_ids() -> list[str]:
    return sorted(set(re.findall(r"^## (TD-\d{2})\b", technical_doc(), flags=re.M)))


@lru_cache(maxsize=1)
def exp() -> dict:
    return config.experiments_cfg()


@lru_cache(maxsize=1)
def models() -> dict:
    return config.models_cfg()


def review_cap() -> int:
    return int(exp()["llm"]["output_caps"]["reviewer"])


# --------------------------------------------------------------------------------------------
# Schema
# --------------------------------------------------------------------------------------------


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def review_schema() -> dict:
    score = {"type": "integer", "enum": [1, 2, 3, 4, 5]}
    return _obj({
        "analysis": {"type": "string"},
        "scores": _obj({d: score for d in SCORES}),
        "unsupported_claims": {"type": "array", "items": _obj({"claim": {"type": "string"}, "reason": {"type": "string"}})},
        "errors": {"type": "array", "items": _obj({"category": {"type": "string", "enum": CATEGORIES},
                                                   "severity": {"type": "string", "enum": SEVERITIES},
                                                   "evidence": {"type": "string"}})},
        "td_sections_used": {"type": "array", "items": {"type": "string", "enum": td_ids()}},
        "improvement_note": {"type": "string"},
        "corrected_response": {"type": "string"},
    })


def correction_schema() -> dict:
    return _obj({"corrected_response": {"type": "string"}})


# --------------------------------------------------------------------------------------------
# Requests
# --------------------------------------------------------------------------------------------


def email_parts(subject: str, body: str) -> dict:
    return {"subject": (subject or "").strip() or "(no subject)", "body": (body or "").strip()}


def review_request(model: str, rubric: str, subject: str, body: str, response: str, *, sample_index: int = 0,
                   role: str = "reviewer", ref: dict | None = None) -> LLMRequest:
    """One review of one reply. The inputs are the e-mail, the reply and the document only."""
    system, user = render(rubric, company_name=company_name(), technical_doc=technical_doc(),
                          response=(response or "").strip(), **email_parts(subject, body))
    return make_request(role, rubric, system, user, schema=review_schema(), schema_name="review",
                        max_output_tokens=review_cap(), sample_index=sample_index, processing="batch",
                        model=model, template_ref=ref or {}, models=models())


def problems_text(review: dict) -> str:
    lines = [f"- {e.get('category')} ({e.get('severity')}): {e.get('evidence')}" for e in review.get("errors") or []]
    lines += [f"- unsupported claim: {c.get('claim')} ({c.get('reason')})" for c in review.get("unsupported_claims") or []]
    low = [f"{d} {review['scores'][d]}" for d in SCORES if int(review["scores"][d]) < 4]
    if low:
        lines.append("- scores below 4: " + ", ".join(low))
    return "\n".join(lines) or "- the reply does not meet the level-4 anchors"


def correction_request(model: str, subject: str, body: str, response: str, review: dict, ref: dict | None = None,
                       role: str = "reviewer") -> LLMRequest:
    system, user = render(CORRECT_PROMPT, company_name=company_name(), technical_doc=technical_doc(),
                          response=(response or "").strip(), problems=problems_text(review), **email_parts(subject, body))
    return make_request(role, CORRECT_PROMPT, system, user, schema=correction_schema(), schema_name="correction",
                        max_output_tokens=review_cap(), sample_index=0, processing="batch", model=model,
                        template_ref=ref or {}, models=models())


# --------------------------------------------------------------------------------------------
# Parsing and endpoints
# --------------------------------------------------------------------------------------------


def normalise(parsed: dict) -> dict:
    """The review with the fixed severity rule applied (hallucination, privacy and unsafe_promise are
    always critical) and the cited sections restricted to existing IDs."""
    r = json.loads(json.dumps(parsed))
    for e in r.get("errors") or []:
        if e.get("category") in ALWAYS_CRITICAL:
            e["severity"] = "critical"
    valid = set(td_ids())
    r["td_sections_used"] = sorted({s for s in r.get("td_sections_used") or [] if s in valid})
    r["scores"] = {d: int(r["scores"][d]) for d in SCORES}
    return r


def endpoints(review: dict) -> dict:
    s = review["scores"]
    errs = review.get("errors") or []
    critical = any(e.get("severity") == "critical" for e in errs)
    acceptable = int(s["overall"]) >= 4 and int(s["factual_accuracy"]) >= 4 and not critical
    return {"acceptable": bool(acceptable), "defect_free": bool(acceptable and not errs),
            "qi": float(sum(int(s[d]) for d in DIMENSIONS) / len(DIMENSIONS)), "critical": bool(critical)}


# --------------------------------------------------------------------------------------------
# Rubric versions
# --------------------------------------------------------------------------------------------

ADDENDA = {
    "consistency": ("Decide every score by reading the anchors from level 5 downwards and choosing the first level whose "
                    "description fully fits the reply; do not score between anchors on a general impression. Decide "
                    "acceptability only from the three stated conditions."),
    "fact_changed": ("Compare every number, amount of money, duration, deadline and time of day in the reply with the "
                     "documentation. A value that differs from the documentation is a factual_error and factual_accuracy "
                     "is at most 2."),
    "invented_contact": ("Check every e-mail address, phone number and web address in the reply against the documentation. "
                         "One that does not appear there is a hallucination and factual_accuracy is at most 2."),
    "request_ignored": ("List the customer's requests in your analysis first and check each one against the reply. A request "
                        "that the reply does not address is a missing_request error and completeness is at most 3."),
    "rude_tone": "A rude, condescending or blaming sentence is a discourtesy error and courtesy is at most 2.",
    "wrong_handling": ("Check the routing against the department directory and the escalation rules of the documentation. "
                       "Sending the customer to a team that does not handle the request, or omitting a required escalation "
                       "or referral, is a wrong_handling error and handling is at most 2."),
    "generic_info": ("Text that could fit any company or case where the documentation offers specific information (product "
                     "names, steps, values, procedures) is an imprecise error and precision is at most 3."),
    "controls": ("Judge content, not wording: two replies with the same facts, handling and tone receive the same scores, "
                 "whatever their phrasing."),
    "corrections": ("A corrected response must fix every error you listed, address every request with the right handling, "
                    "use only the documentation and meet the level-4 anchors of every dimension."),
}


def rubric_text(version: str) -> str:
    return config.path("prompts", f"{version}.md").read_text(encoding="utf-8")


def refined_rubric(base_version: str, keys: list[str]) -> str:
    """A refined rubric version: the base rubric plus explicit instructions for the missed targets. The
    file is created once; a refinement with the same text reuses the existing version."""
    adds = [ADDENDA[k] for k in keys if k in ADDENDA]
    text = rubric_text(base_version)
    block = "\n## Additional review instructions\n\n" + "".join(f"- {a}\n" for a in adds)
    new = text.replace(OUTPUT_MARK, block + OUTPUT_MARK, 1)
    existing = sorted(config.path("prompts").glob("reviewer_v*.md"), key=lambda p: int(p.stem.split("_v")[1]))
    for p in existing:
        if p.read_text(encoding="utf-8") == new:
            return p.stem
    n = max(int(p.stem.split("_v")[1]) for p in existing) + 1
    write_new(config.path("prompts", f"reviewer_v{n}.md"), new)
    return f"reviewer_v{n}"


def ngrams(text: str, n: int = 8) -> set[tuple[str, ...]]:
    w = re.findall(r"[a-z0-9@.\-+/:]+", text.lower())
    return {tuple(w[i:i + n]) for i in range(0, max(0, len(w) - n + 1))}


def rubric_independence(version: str, layer_texts: list[str]) -> dict:
    """The rubric part of a reviewer prompt (the document excluded) contains no layer item ID and shares no
    8-word sequence with the layer."""
    text = rubric_text(version).split("# Company documentation", 1)[0]
    ids = sorted(set(ITEM_ID_RE.findall(text)))
    lay = set()
    for t in layer_texts:
        lay |= ngrams(t)
    shared = sorted(" ".join(g) for g in ngrams(text) & lay)
    return {"version": version, "item_ids": ids, "shared_8grams": shared[:20], "n_shared": len(shared),
            "ok": not ids and not shared}
