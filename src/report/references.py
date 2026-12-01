"""References of the final report: a small BibTeX reader, numeric citations and the reference check.

Citations are written `[@key]` (or `[@a; @b]`) in the report sources. `render_citations` numbers the cited keys in
order of first use and replaces each citation with `[n]` (or `[n, m]`); `reference_list` formats the cited entries.
`check_links` tries to resolve every DOI and URL (HEAD, then GET) and lists the unresolved ones.
"""
from __future__ import annotations

import re
import urllib.request

from src import config

ENTRY_RE = re.compile(r"@(\w+)\{([^,\s]+),(.*?)\n\}", re.S)
FIELD_RE = re.compile(r"^\s*(\w+)\s*=\s*\{(.*)\},?\s*$", re.M)
CITE_RE = re.compile(r"\[(@[^\]\s;]+(?:\s*;\s*@[^\]\s;]+)*)\]")
KEY_RE = re.compile(r"@([^\s;\]]+)")


def bib_path():
    return config.path("report", "references.bib")


def load_bib(text: str | None = None) -> dict[str, dict]:
    text = text if text is not None else bib_path().read_text(encoding="utf-8")
    out = {}
    for kind, key, body in ENTRY_RE.findall(text):
        f = {k.lower(): v.strip() for k, v in FIELD_RE.findall(body)}
        f["type"] = kind.lower()
        out[key] = f
    return out


def cited_keys(text: str) -> list[str]:
    keys: list[str] = []
    for m in CITE_RE.finditer(text):
        for k in KEY_RE.findall(m.group(1)):
            if k not in keys:
                keys.append(k)
    return keys


def render_citations(text: str, order: list[str]) -> str:
    num = {k: i + 1 for i, k in enumerate(order)}

    def rep(m):
        ks = KEY_RE.findall(m.group(1))
        return "[" + ", ".join(str(num[k]) for k in ks) + "]"

    return CITE_RE.sub(rep, text)


def _clean(s: str) -> str:
    s = re.sub(r"\\[\"']\{?(\w)\}?", r"\1", s)
    return s.replace("{", "").replace("}", "").replace("--", "–")


def format_entry(e: dict) -> str:
    parts = [_clean(e.get("author", "")), f"({e.get('year', 'n.d.')}).", f"*{_clean(e.get('title', ''))}*."]
    venue = e.get("journal") or e.get("booktitle") or e.get("howpublished")
    if venue:
        v = _clean(venue)
        if e.get("volume"):
            v += f", {e['volume']}"
            if e.get("number"):
                v += f"({e['number']})"
        if e.get("pages"):
            v += f", {_clean(e['pages'])}"
        parts.append(v + ".")
    if e.get("doi"):
        parts.append(f"https://doi.org/{e['doi']}.")
    elif e.get("url"):
        parts.append(f"{e['url']}.")
    if e.get("note"):
        parts.append(_clean(e["note"]) + ".")
    return " ".join(p for p in parts if p and p != ".")


def reference_list(order: list[str], bib: dict[str, dict]) -> str:
    return "\n".join(f"{i + 1}. {format_entry(bib[k])}" for i, k in enumerate(order)) + "\n"


def link_of(e: dict) -> str | None:
    if e.get("doi"):
        return f"https://doi.org/{e['doi']}"
    return e.get("url")


def check_links(keys: list[str], bib: dict[str, dict], timeout: float, deadline=None) -> list[dict]:
    import time

    out = []
    for k in keys:
        url = link_of(bib[k])
        rec = {"key": k, "url": url, "resolved": False, "status": None, "error": None}
        if not url:
            rec["error"] = "no DOI or URL"
            out.append(rec)
            continue
        if deadline is not None and time.time() > deadline:
            rec["error"] = "not checked (time limit)"
            out.append(rec)
            continue
        for method in ("HEAD", "GET"):
            try:
                req = urllib.request.Request(url, method=method, headers={"User-Agent": "Mozilla/5.0 (CAS project reference check)"})
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    rec["status"] = int(r.status)
                    rec["resolved"] = 200 <= r.status < 400
                    rec["error"] = None
                if rec["resolved"]:
                    break
            except Exception as exc:  # noqa: BLE001
                code = getattr(exc, "code", None)
                rec["status"] = code
                rec["error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
                if code in (403, 405, 418, 429):  # the host answers, but refuses automated requests
                    rec["resolved"] = True
                    rec["error"] = f"HTTP {code} (host reached; automated requests refused)"
                    break
        out.append(rec)
    return out
