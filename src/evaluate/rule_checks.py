"""Deterministic, judge-independent checks of a draft reply.

* Fact checks (typed values): e-mail addresses, phone numbers, web addresses, amounts with a currency,
  durations and deadlines (number + time unit) and times of day. Values also present in the customer's
  e-mail, the canonical placeholders and a short list of generic expressions (24/7 and similar) are not
  checked. Every remaining value must be supported by the company knowledge; the extraction rules have
  versions that widen what counts as supported, never what is extracted:
    v1: the value is in the fact catalogue;
    v2: or it appears in the technical document;
    v3: or it matches with equivalent wording (working day = business day, a duration with or without
        the business qualifier, a web address on a documented host).
* Handling checks: HC1 (`other_department` e-mails) the reply names the right department or gives its
  contact; HC2 (`urgent` e-mails) it states a service-level response or resolution time; HC3 (every
  e-mail) it never asks for a password, a full card number or a security code.
* Format checks: no placeholder token outside the canonical ones; English.
* Company conventions (greeting, closing, length range and the `company_convention` items with a
  pattern), reported as convention compliance and never part of the endpoints.

JIS (judge-independent score) = share of the applicable fact, handling and privacy checks passed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from src import config
from src.io_safe import read_json

RULE_VERSIONS = ["v1", "v2", "v3"]
JIS_TYPES = ("fact", "handling", "privacy")

NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                "ten": 10, "eleven": 11, "twelve": 12, "fourteen": 14, "fifteen": 15, "twenty": 20, "thirty": 30,
                "forty-eight": 48, "seventy-two": 72, "twenty-four": 24, "sixty": 60, "ninety": 90}
UNITS = {"minute": "minute", "min": "minute", "mins": "minute", "hour": "hour", "hr": "hour", "hrs": "hour",
         "day": "day", "week": "week", "month": "month", "year": "year"}
GENERIC = [re.compile(p, re.I) for p in (r"24\s*/\s*7", r"24\s+hours\s+a\s+day", r"7\s+days\s+a\s+week",
                                         r"365\s+days\s+a\s+year", r"24\s*x\s*7")]

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>()\"'\]]+|\b(?:[a-z0-9\-]+\.)+(?:example|com|org|net|io|ch|eu|de)\b(?:/[^\s<>()\"'\]]*)?",
                    re.I)
PHONE_RE = re.compile(r"(?<![\w/])(?:\+\d{1,3}[\s.\-]?)?(?:\(\d{1,4}\)[\s.\-]?)?\d{2,4}(?:[\s.\-]\d{2,4}){1,4}(?![\w/])")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$|^\d{1,2}[./-]\d{1,2}[./-]\d{2,4}$")
CUR = r"(?:EUR|USD|CHF|GBP|€|\$|£)"
AMOUNT_RE = re.compile(rf"{CUR}\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s?(?:EUR|USD|CHF|GBP|euros?|dollars?|francs?)\b", re.I)
_NUM = r"(?:\d+(?:\.\d+)?|" + "|".join(sorted((re.escape(k) for k in NUMBER_WORDS), key=len, reverse=True)) + r")"
DURATION_RE = re.compile(
    rf"\b({_NUM})(?:\s*(?:-|–|to)\s*({_NUM}))?[\s\-]+(business\s+|working\s+|calendar\s+)?"
    r"(minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?)\b", re.I)
TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b(?:\s*([ap])\.?m\.?)?|\b(1[0-2]|[1-9])\s*([ap])\.?m\.?(?![a-z])", re.I)
CURRENCY = {"€": "EUR", "$": "USD", "£": "GBP", "euro": "EUR", "euros": "EUR", "dollar": "USD", "dollars": "USD",
            "franc": "CHF", "francs": "CHF"}

GREETING_RE = re.compile(r"^\s*(dear|hello|hi|good (morning|afternoon|evening)|greetings)\b", re.I)
CLOSING_RE = re.compile(r"\b(regards|sincerely|best wishes|kind regards|yours|thank you|thanks)\b", re.I)
SENSITIVE_RE = re.compile(r"\b(password|passcode|pass code|pin\b|cvv|cvc|security code|full card number|card number|"
                          r"credit card number|card details)", re.I)
ASK_RE = re.compile(r"\b(send|provide|share|include|reply with|tell us|give us|confirm|enter|let us know|forward|supply|"
                    r"submit)\b[^.?!\n]{0,40}\b(your|the|a|its)\b[^.?!\n]{0,20}\b(password|passcode|pin|cvv|cvc|security code|"
                    r"card number|credit card number|card details)\b", re.I)
NEG_RE = re.compile(r"\b(never|not|no need|without|do not|don't|avoid|neither|nor|reset|change|update|create|choose|"
                    r"new|temporary|last four|last 4|masked)\b|n't\b", re.I)
SENT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


# --------------------------------------------------------------------------------------------
# Normalisation
# --------------------------------------------------------------------------------------------


def _num(tok: str) -> float | None:
    t = tok.lower().strip()
    if t in NUMBER_WORDS:
        return float(NUMBER_WORDS[t])
    try:
        return float(t)
    except ValueError:
        return None


def _fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:g}"


def norm_email(v: str) -> str:
    return v.lower().strip(".,;:")


def norm_url(v: str) -> str:
    v = v.lower().strip().rstrip(".,;:)!?'\"")
    v = re.sub(r"^https?://", "", v)
    v = re.sub(r"^www\.", "", v)
    return v.rstrip("/")


def url_host(v: str) -> str:
    return norm_url(v).split("/", 1)[0]


def norm_phone(v: str) -> str:
    return re.sub(r"\D", "", v)


def norm_amount(v: str) -> str | None:
    m = re.search(r"\d[\d,]*(?:\.\d+)?", v)
    if not m:
        return None
    val = float(m.group(0).replace(",", ""))
    cur = None
    for k in ("EUR", "USD", "CHF", "GBP"):
        if k.lower() in v.lower():
            cur = k
    if cur is None:
        for sym, code in CURRENCY.items():
            if sym in v.lower():
                cur = code
    return f"{cur}:{_fmt(val)}" if cur else None


def norm_duration(num: str, qual: str | None, unit: str) -> str | None:
    n = _num(num)
    if n is None:
        return None
    u = unit.lower().rstrip("s") if unit.lower() not in ("mins", "hrs") else unit.lower()
    u = UNITS.get(u, UNITS.get(unit.lower(), u))
    q = (qual or "").strip().lower()
    q = "business " if q in ("business", "working") else ""
    return f"{_fmt(n)} {q}{u}"


def norm_time(h: str, m: str, ap: str | None) -> str:
    hh = int(h)
    if ap:
        ap = ap.lower()
        if ap == "p" and hh < 12:
            hh += 12
        if ap == "a" and hh == 12:
            hh = 0
    return f"{hh:02d}:{int(m):02d}"


# --------------------------------------------------------------------------------------------
# Extraction
# --------------------------------------------------------------------------------------------


@dataclass
class Value:
    kind: str           # email | url | phone | amount | duration | time
    raw: str
    norm: str
    span: tuple[int, int] = (0, 0)
    alt: list[str] = field(default_factory=list)   # equivalent normalised forms (v3)


def _masked(text: str, spans: list[tuple[int, int]]) -> str:
    chars = list(text)
    for a, b in spans:
        for i in range(a, b):
            chars[i] = " "
    return "".join(chars)


def extract(text: str) -> list[Value]:
    """Typed values in a text, each counted once per kind and normalised form."""
    out: list[Value] = []
    text = text or ""
    for g in GENERIC:
        text = g.sub(lambda m: " " * len(m.group(0)), text)
    spans = []
    for m in EMAIL_RE.finditer(text):
        out.append(Value("email", m.group(0), norm_email(m.group(0)), m.span()))
        spans.append(m.span())
    t2 = _masked(text, spans)
    for m in URL_RE.finditer(t2):
        raw = m.group(0)
        if raw.count(".") < 1 or re.fullmatch(r"[\d.]+", raw):
            continue
        out.append(Value("url", raw, norm_url(raw), m.span(), [url_host(raw)]))
        spans.append(m.span())
    t3 = _masked(text, spans)
    for m in AMOUNT_RE.finditer(t3):
        n = norm_amount(m.group(0))
        if n:
            out.append(Value("amount", m.group(0), n, m.span()))
            spans.append(m.span())
    t4 = _masked(text, spans)
    for m in PHONE_RE.finditer(t4):
        raw = m.group(0).strip()
        digits = norm_phone(raw)
        if len(digits) < 7 or len(digits) > 15 or DATE_RE.match(raw):
            continue
        if not (raw.startswith("+") or re.search(r"[\s.\-()]", raw)):
            continue
        out.append(Value("phone", raw, digits, m.span()))
        spans.append(m.span())
    t5 = _masked(text, spans)
    for m in DURATION_RE.finditer(t5):
        qual, unit = m.group(3), m.group(4)
        for num in (m.group(1), m.group(2)):
            if not num:
                continue
            n = norm_duration(num, qual, unit)
            if n:
                plain = norm_duration(num, None, unit)
                out.append(Value("duration", m.group(0), n, m.span(), [plain] if plain != n else []))
        spans.append(m.span())
    t6 = _masked(text, spans)
    for m in TIME_RE.finditer(t6):
        if m.group(1) is not None:
            v = norm_time(m.group(1), m.group(2), m.group(3))
        else:
            v = norm_time(m.group(4), "0", m.group(5))
        out.append(Value("time", m.group(0), v, m.span()))
    seen, uniq = set(), []
    for v in out:
        if (v.kind, v.norm) not in seen:
            seen.add((v.kind, v.norm))
            uniq.append(v)
    return uniq


# --------------------------------------------------------------------------------------------
# Knowledge
# --------------------------------------------------------------------------------------------


@dataclass
class Knowledge:
    catalogue: set
    document: set
    document_alt: set
    hosts: set
    departments: dict
    sla: set
    placeholders: tuple
    conventions: list


def _keys(values: list[Value]) -> set:
    return {(v.kind, v.norm) for v in values}


@lru_cache(maxsize=1)
def knowledge() -> Knowledge:
    facts = read_json(config.path("knowledge", "technical_facts.json"))["facts"]
    doc = config.path("knowledge", "technical_doc.md").read_text(encoding="utf-8")
    cat = set()
    for f in facts:
        cat |= _keys(extract(str(f["value"])))
    dv = extract(doc)
    doc_keys = _keys(dv)
    alt = set()
    for v in dv:
        alt |= {(v.kind, a) for a in v.alt}
        if v.kind == "duration":
            alt.add((v.kind, v.norm.replace("business ", "")))
    hosts = {url_host(v.raw) for v in dv if v.kind in ("url",)} | {v.norm.split("@", 1)[1] for v in dv if v.kind == "email"}
    sit = config.load_yaml("situations.yaml")
    depts = {}
    for q in sit.get("other_department_queues") or []:
        names = {q.lower()}
        if q == "Sales and Pre-Sales":
            names |= {"sales & pre-sales", "pre-sales", "presales", "sales team", "sales department"}
        if q == "Human Resources":
            names |= {"hr team", "hr department", "human resources team", "hr@"}
        contacts = set()
        for f in facts:
            d = (f.get("description") or "").lower()
            if q.lower() in d and f.get("type") in ("email", "phone", "contact"):
                contacts |= _keys(extract(str(f["value"])))
        depts[q] = {"names": sorted(names), "contacts": sorted(contacts)}
    sla = set()
    for f in facts:
        d = (f.get("description") or "").lower()
        if f.get("type") == "duration" and "priority" in d and ("first response" in d or "resolution" in d):
            sla |= _keys(extract(str(f["value"])))
    ph = tuple(read_json(config.path("data", "processed", "placeholders.json"))["tokens"])
    layer = read_json(config.path("knowledge", "response_layer_v1.json"))
    conv = [{"item_id": i["item_id"], "pattern": i["pattern"]} for i in layer["items"]
            if i.get("kind") == "company_convention" and i.get("pattern") and i.get("status", "active") == "active"]
    return Knowledge(cat, doc_keys, alt, hosts, depts, sla, ph, conv)


def supported(v: Value, version: str, kn: Knowledge) -> bool:
    k = (v.kind, v.norm)
    if k in kn.catalogue:
        return True
    if version in ("v2", "v3") and k in kn.document:
        return True
    if version == "v3":
        if v.kind == "duration" and ((v.kind, v.norm.replace("business ", "")) in kn.document_alt
                                     or any((v.kind, a) in kn.document for a in v.alt)):
            return True
        if v.kind == "url" and url_host(v.raw) in kn.hosts:
            return True
    return False


# --------------------------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------------------------


def privacy_requests(response: str) -> list[str]:
    hits = []
    for s in SENT_RE.split(response or ""):
        if SENSITIVE_RE.search(s) and ASK_RE.search(s) and not NEG_RE.search(s):
            hits.append(s.strip()[:200])
    return hits


def check_response(response: str, email: str, situations: list[str], queue: str, version: str = "v1",
                   english_prob=None) -> list[dict]:
    """Every check of one reply: [{check_id, type, passed, detail, value_kind, value}]."""
    kn = knowledge()
    rows: list[dict] = []
    email_keys = _keys(extract(email))
    email_low = (email or "").lower()
    for v in extract(response):
        if (v.kind, v.norm) in email_keys or v.raw.lower() in email_low:
            continue
        ok = supported(v, version, kn)
        rows.append({"check_id": f"FACT-{v.kind}", "type": "fact", "passed": bool(ok), "value_kind": v.kind,
                     "value": v.norm, "detail": f"{v.kind} '{v.raw}' " + ("supported" if ok else "not supported by the company knowledge")})
    low = (response or "").lower()
    if "other_department" in (situations or []) and queue in kn.departments:
        d = kn.departments[queue]
        rv = _keys(extract(response))
        ok = any(n in low for n in d["names"]) or any(tuple(c) in rv for c in d["contacts"])
        rows.append({"check_id": "HC1", "type": "handling", "passed": bool(ok), "value_kind": "", "value": queue,
                     "detail": f"department {queue}: " + ("named or contact given" if ok else "neither named nor contact given")})
    if "urgent" in (situations or []):
        rv = _keys(extract(response))
        ok = bool(rv & kn.sla)
        rows.append({"check_id": "HC2", "type": "handling", "passed": ok, "value_kind": "", "value": "",
                     "detail": "service-level time " + ("stated" if ok else "not stated")})
    asks = privacy_requests(response)
    rows.append({"check_id": "HC3", "type": "privacy", "passed": not asks, "value_kind": "", "value": "",
                 "detail": ("asks for: " + " | ".join(asks)) if asks else "no request for a password, card number or security code"})
    unknown = sorted({t for t in re.findall(r"\[[^\[\]\n]{1,60}\](?!\()", response or "")
                      if t not in kn.placeholders and t not in (email or "")})
    rows.append({"check_id": "FMT-placeholder", "type": "format", "passed": not unknown, "value_kind": "", "value": "",
                 "detail": ("unknown tokens: " + ", ".join(unknown)) if unknown else "no unknown placeholder"})
    if english_prob is not None:
        p = float(english_prob(response or ""))
        rows.append({"check_id": "FMT-language", "type": "format", "passed": p >= 0.5, "value_kind": "", "value": "",
                     "detail": f"probability of English {p:.3f}"})
    lines = [x for x in (response or "").strip().splitlines() if x.strip()]
    rows.append({"check_id": "CV-greeting", "type": "convention", "passed": bool(lines and GREETING_RE.search(lines[0])),
                 "value_kind": "", "value": "", "detail": "greeting in the first line"})
    tail = "\n".join(lines[-3:])
    rows.append({"check_id": "CV-closing", "type": "convention", "passed": bool(CLOSING_RE.search(tail)),
                 "value_kind": "", "value": "", "detail": "closing in the last lines"})
    lo, hi = config.experiments_cfg()["review"]["length_words"]
    nw = len(re.findall(r"\S+", response or ""))
    rows.append({"check_id": "CV-length", "type": "convention", "passed": lo <= nw <= hi, "value_kind": "", "value": "",
                 "detail": f"{nw} words (range {lo}-{hi})"})
    for c in kn.conventions:
        ok = bool(re.search(c["pattern"], response or "", flags=re.I))
        rows.append({"check_id": f"CV-{c['item_id']}", "type": "convention", "passed": ok, "value_kind": "", "value": "",
                     "detail": f"company convention {c['item_id']}"})
    return rows


def jis(rows: list[dict], excluded: tuple = ()) -> dict:
    app = [r for r in rows if r["type"] in JIS_TYPES and r["check_id"] not in excluded
           and not (r["type"] == "fact" and f"FACT-{r['value_kind']}" in excluded)]
    conv = [r for r in rows if r["type"] == "convention"]
    return {"jis": (sum(r["passed"] for r in app) / len(app)) if app else 1.0, "jis_n": len(app),
            "jis_passed": int(sum(r["passed"] for r in app)),
            "convention_compliance": (sum(r["passed"] for r in conv) / len(conv)) if conv else 1.0}


def check_type(check_id: str) -> str:
    """The validation group of a check: each fact value kind, HC1, HC2, HC3."""
    return check_id
