"""The company's technical document: section format, assembly, token counts, style heuristics and
typed value extraction.

The document is Markdown with one `## TD-NN <title>` heading per section; section identifiers are
stable for the whole project. Typed values (e-mail addresses, URLs, phone numbers, amounts,
percentages, times of day, durations and other numbers) are found by regular expressions; they are
the basis of the fact catalogue, of its recall test, of the traceability check of the structured
layer and of the deterministic fact checks of the evaluation.
"""
from __future__ import annotations

import re

SECTION_RE = re.compile(r"^## (TD-\d{2}) (.+)$", re.M)
TD_ID_RE = re.compile(r"^TD-\d{2}$")
TD_REF_RE = re.compile(r"\bTD-\d{2}\b")


def td_id(k: int) -> str:
    return f"TD-{k:02d}"


def clean_body(body: str, title: str = "") -> str:
    """Section body as stored: no level-1/2 headings (they are demoted), no repeated title line."""
    lines = body.strip().splitlines()
    if lines and title and lines[0].lstrip("# ").strip().lower() == title.strip().lower():
        lines = lines[1:]
    text = "\n".join(lines).strip()
    text = re.sub(r"^#{1,2} ", "### ", text, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text)


def section_block(sid: str, title: str, body: str) -> str:
    return f"## {sid} {title.strip()}\n\n{body.strip()}\n"


def assemble(company_name: str, sections: list[dict]) -> str:
    head = (f"# {company_name}: technical documentation\n\n"
            f"Internal documentation for the employees of {company_name}. Each section has a stable "
            f"identifier (TD-NN) that other sections use as a reference.\n")
    return head + "\n" + "\n".join(section_block(s["td_section"], s["title"], s["markdown"]) for s in sections)


def split_sections(doc: str) -> dict[str, dict]:
    matches = list(SECTION_RE.finditer(doc))
    out: dict[str, dict] = {}
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(doc)
        out[m.group(1)] = {"title": m.group(2).strip(), "text": doc[m.start():end]}
    return out


def tokens(text: str) -> int:
    from src.llm import estimate_tokens

    return estimate_tokens(text)


# --------------------------------------------------------------------------------------------
# Style heuristics (no question-and-answer format, no response-writing instructions)
# --------------------------------------------------------------------------------------------

QA_LINE_RE = re.compile(r"^\s*(?:[-*]\s*)?(?:\*\*)?(?:Q|Question)\s*\d*\s*[:.]", re.I | re.M)
QUESTION_HEADING_RE = re.compile(r"^#{3,6} .*\?\s*$", re.M)
RESPONSE_PHRASES = ("in your reply", "in your response", "when replying", "when responding to the customer",
                    "reply template", "response template", "sample reply", "sample response", "example reply",
                    "example response", "suggested reply", "suggested wording", "dear customer",
                    "thank you for contacting", "we apologise for", "we apologize for")


def style_flags(text: str) -> list[str]:
    flags = []
    if len(QA_LINE_RE.findall(text)) >= 2:
        flags.append("it contains question-and-answer lines")
    if len(QUESTION_HEADING_RE.findall(text)) >= 3:
        flags.append("several headings are phrased as customer questions")
    low = text.lower()
    hits = [p for p in RESPONSE_PHRASES if p in low]
    if hits:
        flags.append("it contains response-writing instructions or reply wording (" + ", ".join(hits) + ")")
    return flags


# --------------------------------------------------------------------------------------------
# Typed values
# --------------------------------------------------------------------------------------------

UNIT = r"(?:business |working |calendar )?(?:seconds?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?)"
VALUE_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")),
    ("url", re.compile(r"(?:https?://|www\.)[^\s<>()\[\]|`*\"']+[^\s<>()\[\]|`*\"'.,;:]")),
    ("url", re.compile(r"\b(?:[a-z0-9-]+\.)+example(?:/[^\s<>()\[\]|`*\"']*[^\s<>()\[\]|`*\"'.,;:])?", re.I)),
    ("phone", re.compile(r"\+\d{1,3}(?:[\s.-]?\(?\d{1,4}\)?){2,5}")),
    ("amount", re.compile(r"(?:USD|EUR|CHF|GBP|US\$|\$|€|£)\s?\d[\d,.']*\d|(?:USD|EUR|CHF|GBP|US\$|\$|€|£)\s?\d"
                          r"|\b\d[\d,.']*\s?(?:USD|EUR|CHF|GBP)\b")),
    ("percentage", re.compile(r"\b\d+(?:[.,]\d+)?\s?%")),
    ("time", re.compile(r"\b\d{1,2}:\d{2}(?:\s?[AaPp]\.?[Mm]\.?)?")),
    ("duration", re.compile(r"\b\d+(?:[.,]\d+)?(?:\s?(?:-|–|to)\s?\d+(?:[.,]\d+)?)?\s?" + UNIT + r"\b", re.I)),
    ("number", re.compile(r"\b\d+(?:[.,]\d+)*\b")),
]
GENERIC_VALUES = {"24/7", "24x7", "24 hours a day", "7 days a week", "365 days a year"}
MASKS = [re.compile(r"\bTD-\d{2}\b"), re.compile(r"^\s*\d+[.)]\s", re.M), re.compile(r"^#+\s+[\d.]+\s", re.M),
         re.compile(r"\b(?:QA-[A-Z]{2,6}|GL(?:-[A-Z]{2,6})?|FM)-\d{2}\b"), re.compile(r"\b24/7\b|\b24x7\b")]


def _masked(text: str) -> str:
    for rx in MASKS:
        text = rx.sub(lambda m: " " * len(m.group(0)), text)
    return text


def extract_values(text: str) -> list[dict]:
    """Typed values found in a text, earlier patterns taking precedence over overlapping later ones."""
    t = _masked(text)
    taken: list[tuple[int, int]] = []
    out = []
    for typ, rx in VALUE_PATTERNS:
        for m in rx.finditer(t):
            a, b = m.span()
            v = text[a:b].strip()
            if not v or any(a < y and x < b for x, y in taken):
                continue
            taken.append((a, b))
            out.append({"type": typ, "value": v, "start": a, "end": b})
    out.sort(key=lambda d: d["start"])
    return out


def norm_value(v: str) -> str:
    v = v.lower()
    v = re.sub(r"[‐-―−]", "-", v)
    v = re.sub(r"[\s  ]+", " ", v)
    return v.strip(" .,;:()*`'\"")


def value_covered(v: str, catalogue_norm: list[str], catalogue_set: set[str] | None = None) -> bool:
    n = norm_value(v)
    if not n or n in GENERIC_VALUES:
        return True
    if catalogue_set is not None and n in catalogue_set:
        return True
    rx = re.compile(r"(?<![\w.])" + re.escape(n) + r"(?![\w])")
    return any(n == c or rx.search(c) for c in catalogue_norm)


def context_of(text: str, start: int, end: int, width: int = 80) -> str:
    a = max(0, start - width)
    b = min(len(text), end + width)
    return re.sub(r"\s+", " ", text[a:b]).strip()
