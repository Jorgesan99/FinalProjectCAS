"""Numeric traceability: every number in a drafted text must match a value of the result tables it was
drafted from, after rounding.

* `table_values(obj)` collects every numeric leaf of a JSON-like object (the tables given to the drafting
  model).
* `numbers(text)` extracts the numbers of a text, after removing identifiers that contain digits (model
  names such as GPT-4.1, configuration ids such as A-6L or D0-6L, hypothesis ids such as H1, layer
  versions such as v2, document sections such as TD-07, item ids, and everything inside code spans).
* A number written with d decimals is traceable when a table value v (or 100 v, a proportion written as a
  percentage or a difference of proportions written in percentage points) rounds to it at d decimals; the
  sign is ignored, since a negative difference may be written as a decrease.
* `untraceable(text, values)` lists the numbers that match no table value; `replace_untraceable` replaces
  them with a reference to the result tables.
"""
from __future__ import annotations

import math
import re
from typing import Any, Iterable

CODE_RE = re.compile(r"`[^`]*`")
ID_PATTERNS = [
    r"\b(?:GPT|gpt)-\d+(?:\.\d+)?(?:-[A-Za-z]+)?",                  # GPT-4.1, GPT-6
    r"\b(?:Claude\s+)?(?:Sonnet|Opus|Haiku|Luna|Sol)\s+\d+(?:\.\d+)?",  # Claude Sonnet 5.5
    r"\b[ADF]0?-\d+(?:\.\d+)?[A-Za-z]*(?:-min)?(?:/v\d+|/none)?",     # A-4.1m, D0-6L, D-6S-min, A-6L/v2
    r"\bH\d+(?:-\d+(?:\.\d+)?[A-Za-z]*)?\b",                         # H1, H1-4.1m
    r"\bv\d+r?\b",                                                   # v1, v2r
    r"\bTD-\d+\b",                                                   # TD-07
    r"\b[A-Z]{2,}(?:-[A-Z]+)*-\d+\b",                                # QA-BUG-04, GL-07, FM-03, HC1-like ids
    r"\bHC\d\b",
    r"\b[Ss]ection\s+\d+\b",
    r"\b[Pp]hase\s+\d+\b",
    r"\b[Ii]teration\s+\d+\b",
    r"\b[Bb]lock\s+\d+\b",
]
ID_RE = re.compile("|".join(ID_PATTERNS))
NUM_RE = re.compile(r"(?<![\w.])[-−+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\w])|(?<![\w.])[-−+]?\d+(?:\.\d+)?(?![\w])")


def table_values(obj: Any) -> list[float]:
    out: list[float] = []

    def walk(o: Any) -> None:
        if isinstance(o, bool) or o is None:
            return
        if isinstance(o, (int, float)):
            if not (isinstance(o, float) and (math.isnan(o) or math.isinf(o))):
                out.append(float(o))
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v)

    walk(obj)
    return sorted(set(out))


def strip_ids(text: str) -> str:
    return ID_RE.sub(" ", CODE_RE.sub(" ", text))


def numbers(text: str) -> list[str]:
    return [m.group(0) for m in NUM_RE.finditer(strip_ids(text))]


def _parse(tok: str) -> tuple[float, int]:
    t = tok.replace("−", "-").replace("+", "").replace(",", "")
    dec = len(t.split(".")[1]) if "." in t else 0
    return abs(float(t)), dec


def traceable(tok: str, values: Iterable[float]) -> bool:
    x, d = _parse(tok)
    tol = 0.5 * 10 ** (-d) + 1e-9
    for v in values:
        for c in (abs(v), abs(100.0 * v)):
            if abs(c - x) <= tol:
                return True
    return False


def untraceable(text: str, values: Iterable[float]) -> list[str]:
    vals = list(values)
    return [t for t in numbers(text) if not traceable(t, vals)]


def replace_untraceable(text: str, values: Iterable[float], ref: str = "(see the result tables)") -> str:
    """Replace every untraceable number outside identifiers and code spans with a table reference."""
    vals = list(values)
    protected: list[tuple[int, int]] = [m.span() for m in CODE_RE.finditer(text)] + [m.span() for m in ID_RE.finditer(text)]

    def inside(i: int, j: int) -> bool:
        return any(a <= i and j <= b for a, b in protected)

    out, last = [], 0
    for m in NUM_RE.finditer(text):
        i, j = m.span()
        if inside(i, j) or traceable(m.group(0), vals):
            continue
        k = j
        while k < len(text) and text[k] in " %":
            if text[k] == "%":
                k += 1
                break
            if text[k:k + 3] == " pp":
                k += 3
                break
            break
        out.append(text[last:i])
        out.append(ref)
        last = k
    out.append(text[last:])
    return "".join(out)
