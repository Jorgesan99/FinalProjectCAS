"""Placeholders, numbers and wording of the model-drafted texts of Phase 10 (report framing sections, speaker notes,
question bank).

A drafted text never contains a number of its own: values come from `{{v:<id>}}` placeholders and exploratory
comparisons from `{{s:<id>}}` (full statement) or `{{s:<id>|short}}` placeholders of the facts sheet
(`report/analysis/report_facts.json`). `problems()` lists what breaks these rules (unknown placeholders, literal
numbers, a missing exploratory label, an exploratory result called confirmatory, a free-form comparative sentence about
an exploratory contrast, citations of unknown keys, length); `fill()` replaces the placeholders.
"""
from __future__ import annotations

import re

from src.report import numcheck

PH_RE = re.compile(r"\{\{\s*([vs])\s*:\s*([A-Za-z0-9_.\-/]+)\s*(?:\|\s*(short))?\s*\}\}")
LOOSE_PH_RE = re.compile(r"\{\{[^}]*\}\}")
CITE_RE = re.compile(r"\[@[^\]]*\]")
CFG_RE = re.compile(r"\b(?:D0|D|A|F)-(?:4\.1m|5\.4m|6L|6S)\b")
COMPARATIVE_RE = re.compile(r"\b(better|worse|outperform\w*|higher|lower|more|fewer|less|exceed\w*|beat\w*|superior|"
                            r"inferior|match\w*|equal\w*|as many|as good|non-inferior|ahead|behind|cheaper|dearer)\b", re.I)
CONFIRMATORY_MARK_RE = re.compile(r"\b(H[1-7](?:-[\w.]+)?|E[1-4](?:-[\w.]+)?|pre-registered|confirmatory|preregistered)\b", re.I)
NEGATION_RE = re.compile(r"\b(not|never|no|unlike|outside|apart|separate\w*|rather than|instead of|after)\b", re.I)
YEAR_RE = re.compile(r"^(19|20)\d\d$")
ALLOWED_LITERALS = ["CC BY-NC 4.0", "temperature 0", "24/7", "95%"]
SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"(])")


def placeholders(text: str) -> list[tuple[str, str, str | None]]:
    return [(m.group(1), m.group(2), m.group(3)) for m in PH_RE.finditer(text)]


def _is_x(kind: str, pid: str, facts: dict) -> bool:
    if kind == "s":
        return bool(facts["statements"].get(pid, {}).get("exploratory", True))
    v = facts["values"].get(pid)
    return bool(v and v.get("exploratory"))


def fill(text: str, facts: dict) -> str:
    def rep(m):
        kind, pid, form = m.group(1), m.group(2), m.group(3)
        if kind == "v":
            return str(facts["values"][pid]["display"])
        st = facts["statements"][pid]
        return st["short"] if form == "short" else st["text"]

    return PH_RE.sub(rep, text)


def exploratory_pairs(facts: dict) -> set[frozenset]:
    out = set()
    for st in facts.get("all_statements", facts["statements"]).values():
        if not st.get("exploratory", True):
            continue
        a, b = st.get("a_cfg"), st.get("b_cfg")
        if a and b and a != b:
            out.add(frozenset((a, b)))
    return out


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_RE.split(text.replace("\n", " ")) if s.strip()]


def problems(text: str, facts: dict, *, bib: dict | None = None, words: tuple[int, int] | None = None,
             cite: bool = False) -> list[str]:
    out: list[str] = []
    phs = placeholders(text)
    for kind, pid, _form in phs:
        pool = facts["values"] if kind == "v" else facts["statements"]
        if pid not in pool:
            out.append(f"unknown placeholder {{{{{kind}:{pid}}}}}")
    stripped = PH_RE.sub(" ", text)
    for m in LOOSE_PH_RE.finditer(stripped):
        out.append(f"malformed placeholder {m.group(0)[:40]}")
    stripped = LOOSE_PH_RE.sub(" ", stripped)
    keys = [k.strip().lstrip("@") for c in CITE_RE.findall(stripped) for k in c.strip("[]").split(";")]
    if keys and not cite:
        out.append("citations are not allowed in this text")
    if bib is not None:
        for k in keys:
            if k not in bib:
                out.append(f"unknown citation key @{k}")
    stripped = CITE_RE.sub(" ", stripped)
    for lit in ALLOWED_LITERALS:
        stripped = stripped.replace(lit, " ")
    nums = [n for n in numcheck.numbers(stripped) if not YEAR_RE.match(n)]
    if nums:
        out.append("numbers written without a value placeholder: " + ", ".join(sorted(set(nums))[:12]))
    uses_x = any(_is_x(k, p, facts) for k, p, _f in phs if (facts["values"] if k == "v" else facts["statements"]).get(p))
    if uses_x and "exploratory" not in text.lower():
        out.append("uses an exploratory value or statement without the word 'exploratory'")
    pairs = exploratory_pairs(facts)
    if not any(p.startswith("unknown") or p.startswith("malformed") for p in out):
        for s in sentences(fill(text, facts)):
            if ("Exploratory analysis," in s or "; exploratory)" in s) and re.search(r"\bconfirmatory\b", s, re.I) \
                    and not NEGATION_RE.search(s):
                out.append(f"an exploratory result is called confirmatory: \"{s[:90]}\"")
    for s in sentences(text):
        sph = placeholders(s)
        if any(k == "s" for k, _p, _f in sph):
            continue
        ids = set(CFG_RE.findall(PH_RE.sub(" ", s)))
        if len(ids) >= 2 and COMPARATIVE_RE.search(PH_RE.sub(" ", s)) and not CONFIRMATORY_MARK_RE.search(s):
            hit = [p for p in pairs if p <= ids]
            if hit:
                out.append(f"free-form comparison of an exploratory contrast (use its statement placeholder): \"{s[:100]}\"")
    if words:
        n = len(PH_RE.sub("X", text).split())  # a placeholder counts as one word: the length the drafting model controls
        if n < words[0] or n > words[1]:
            out.append(f"length {n} words, outside {words[0]}-{words[1]}")
    return out


def wording_problems(text: str, statements: list[dict], allowed: list[str]) -> list[str]:
    """Final-text check: every sentence that compares two configurations of an exploratory contrast (and is not marked as
    a confirmatory result) must contain the full or short form of one of the statements, or an allowed fixed text."""
    pairs = {frozenset((s["a_cfg"], s["b_cfg"])) for s in statements if s.get("a_cfg") and s.get("b_cfg") and s["a_cfg"] != s["b_cfg"]
             and s.get("exploratory", True)}
    forms = [s["text"] for s in statements] + [s["short"] for s in statements] + list(allowed)
    out = []
    for sent in sentences(text):
        ids = set(CFG_RE.findall(sent))
        if len(ids) < 2 or not COMPARATIVE_RE.search(sent) or CONFIRMATORY_MARK_RE.search(sent):
            continue
        if not any(p <= ids for p in pairs):
            continue
        if not any(f and (f in sent or sent.rstrip(".") in f) for f in forms):
            out.append(sent[:160])
    return out
