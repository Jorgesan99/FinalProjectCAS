"""Phase 1 data preparation: loading, cleaning, language filter, deduplication, hold-out and raw tags.

Every function is deterministic: seeds derive from the global seed, `langdetect` uses
`DetectorFactory.seed = 0`, and ties are broken by `ticket_id`.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import unicodedata
from collections import Counter
from typing import Iterable

import numpy as np
import pandas as pd

from src import config

BASE_FILE = "data/raw/customer-support-tickets/aa_dataset-tickets-multi-lang-5-2-50-version.csv"
TAG_COLS = [f"tag_{i}" for i in range(1, 9)]
HTML_TAGS = {"br", "p", "div", "span", "b", "i", "u", "strong", "em", "ul", "ol", "li", "hr", "html", "body"}
KNOWN_PLACEHOLDERS = {
    "name": "[NAME]", "acc_num": "[ACCOUNT_NUMBER]", "account_number": "[ACCOUNT_NUMBER]",
    "tel_num": "[PHONE_NUMBER]", "phone_number": "[PHONE_NUMBER]", "email": "[EMAIL]",
    "email_address": "[EMAIL]", "address": "[ADDRESS]", "date": "[DATE]", "company": "[COMPANY]",
}
_ESCAPES = {"n": "\n", "r": "", "t": " ", '"': '"', "'": "'", "\\": "\\"}
_ESC_RE = re.compile(r"\\([nrt\"'\\])")
_BR_RE = re.compile(r"<\s*br\s*/?\s*>", re.IGNORECASE)
_ANGLE_RE = re.compile(r"<\s*(/?)\s*([A-Za-z][A-Za-z0-9_ ]{0,30}?)\s*/?\s*>")


def derived_seed(name: str) -> int:
    """Per-step seed derived from the global seed."""
    h = hashlib.sha256(f"{config.GLOBAL_SEED}:{name}".encode()).hexdigest()
    return int(h[:8], 16)


# --------------------------------------------------------------------------------------------
# Loading and cleaning
# --------------------------------------------------------------------------------------------


def load_english() -> pd.DataFrame:
    """English rows of the base file, with `ticket_id` from the original (0-based) row order."""
    df = pd.read_csv(config.path(BASE_FILE), dtype=str, keep_default_na=False)
    df["ticket_id"] = [f"T{i:06d}" for i in range(len(df))]
    en = df[df["language"].str.strip().str.lower() == "en"].copy()
    for c in ("subject", "body", "answer"):
        en[c] = en[c].fillna("")
    return en.reset_index(drop=True)


def normalise_tag(t: str) -> str:
    t = unicodedata.normalize("NFKC", str(t)).strip().lower()
    return re.sub(r"[\s_\-]+", " ", t).strip()


def raw_tags(row: pd.Series | dict) -> list[str]:
    out: list[str] = []
    for c in TAG_COLS:
        v = row.get(c, "") if isinstance(row, dict) else row[c]
        if isinstance(v, str) and v.strip():
            t = normalise_tag(v)
            if t and t not in out:
                out.append(t)
    return out


def _placeholder_token(name: str) -> str:
    key = re.sub(r"\s+", "_", name.strip().lower())
    return KNOWN_PLACEHOLDERS.get(key, "[" + key.upper() + "]")


def clean_text(s: str, counter: Counter | None = None) -> str:
    """Decode escapes and HTML entities, turn placeholders into canonical tokens, normalise Unicode
    and whitespace."""
    s = "" if s is None else str(s)
    s = _ESC_RE.sub(lambda m: _ESCAPES[m.group(1)], s)
    s = html.unescape(s)
    s = _BR_RE.sub("\n", s)

    def angle(m: re.Match) -> str:
        name = m.group(2).strip().lower()
        if name in HTML_TAGS:
            return "\n" if name in ("p", "div", "li", "hr") else " "
        if m.group(1):  # a closing tag that is not HTML: drop it
            return " "
        tok = _placeholder_token(name)
        if counter is not None:
            counter[tok] += 1
        return tok

    s = _ANGLE_RE.sub(angle, s)
    s = unicodedata.normalize("NFKC", s).replace("\u00a0", " ").replace("\r", "")
    lines = [re.sub(r"[ \t\f\v]+", " ", ln).strip() for ln in s.split("\n")]
    s = "\n".join(lines)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def clean_frame(en: pd.DataFrame, min_chars: int, max_chars: int) -> tuple[pd.DataFrame, dict, dict]:
    """Clean subject, body and answer; build `text`; apply the body length filter."""
    counter: Counter = Counter()
    out = pd.DataFrame({
        "ticket_id": en["ticket_id"],
        "subject": [clean_text(x, counter) for x in en["subject"]],
        "body": [clean_text(x, counter) for x in en["body"]],
        "answer": [clean_text(x, None) for x in en["answer"]],
        "type": en["type"].str.strip(), "queue": en["queue"].str.strip(),
        "priority": en["priority"].str.strip().str.lower(),
        "raw_tags": [raw_tags(r) for r in en[TAG_COLS].to_dict("records")],
    })
    out["text"] = [(f"{s}\n\n{b}" if s else b) for s, b in zip(out["subject"], out["body"])]
    n0 = len(out)
    blen = out["body"].str.len()
    too_short = int((blen < min_chars).sum())
    too_long = int((blen > max_chars).sum())
    out = out[(blen >= min_chars) & (blen <= max_chars)].reset_index(drop=True)
    stats = {"english_rows": n0, "body_too_short": too_short, "body_too_long": too_long,
             "after_length_filter": len(out)}
    return out, stats, dict(sorted(counter.items()))


# --------------------------------------------------------------------------------------------
# Language
# --------------------------------------------------------------------------------------------


def english_prob(text: str) -> float:
    from langdetect import DetectorFactory, detect_langs  # type: ignore
    from langdetect.lang_detect_exception import LangDetectException  # type: ignore

    DetectorFactory.seed = 0
    try:
        for lp in detect_langs(text):
            if lp.lang == "en":
                return round(float(lp.prob), 6)
    except LangDetectException:
        return 0.0
    return 0.0


# --------------------------------------------------------------------------------------------
# Deduplication
# --------------------------------------------------------------------------------------------


def norm_for_hash(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


class _UnionFind:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, a: int) -> int:
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.p[rb] = ra
            else:
                self.p[ra] = rb


def tfidf_matrix(texts: list[str]):
    from sklearn.feature_extraction.text import TfidfVectorizer  # type: ignore

    vec = TfidfVectorizer(ngram_range=(1, 2), lowercase=True, dtype=np.float32)
    return vec.fit_transform(texts)


def near_duplicate_pairs(X, threshold: float, chunk: int = 1000) -> list[tuple[int, int, float]]:
    """Pairs (i < j) with cosine >= threshold, from chunked sparse products of L2-normalised rows."""
    pairs: list[tuple[int, int, float]] = []
    XT = X.T.tocsc()
    n = X.shape[0]
    for start in range(0, n, chunk):
        S = (X[start:start + chunk] @ XT).tocoo()
        for i, j, v in zip(S.row, S.col, S.data):
            gi = start + int(i)
            if int(j) > gi and v >= threshold - 1e-6:
                pairs.append((gi, int(j), round(float(v), 4)))
    return pairs


def deduplicate(df: pd.DataFrame, threshold: float) -> tuple[pd.DataFrame, dict, list[list[str]]]:
    """Exact duplicates on normalised text, then near-duplicates (TF-IDF word 1-2-grams, cosine >=
    threshold); the lowest ticket_id of each cluster is kept."""
    df = df.sort_values("ticket_id").reset_index(drop=True)
    keys = [hashlib.sha256(norm_for_hash(t).encode()).hexdigest() for t in df["text"]]
    first: dict[str, int] = {}
    keep_exact = []
    for i, k in enumerate(keys):
        if k in first:
            keep_exact.append(False)
        else:
            first[k] = i
            keep_exact.append(True)
    exact_removed = len(df) - sum(keep_exact)
    d1 = df[keep_exact].reset_index(drop=True)
    X = tfidf_matrix(d1["text"].tolist())
    pairs = near_duplicate_pairs(X, threshold)
    uf = _UnionFind(len(d1))
    for i, j, _ in pairs:
        uf.union(i, j)
    groups: dict[int, list[int]] = {}
    for i in range(len(d1)):
        groups.setdefault(uf.find(i), []).append(i)
    clusters = [sorted(d1["ticket_id"].iloc[g].tolist()) for g in groups.values() if len(g) > 1]
    clusters.sort()
    drop = {t for c in clusters for t in c[1:]}
    out = d1[~d1["ticket_id"].isin(drop)].reset_index(drop=True)
    stats = {"before": len(df), "exact_removed": exact_removed, "near_pairs": len(pairs),
             "near_clusters": len(clusters), "near_removed": len(drop), "after": len(out)}
    return out, stats, clusters


# --------------------------------------------------------------------------------------------
# Hold-out and raw tag statistics
# --------------------------------------------------------------------------------------------


def holdout_ids(ticket_ids: Iterable[str], share: float) -> list[str]:
    ids = sorted(ticket_ids)
    rng = np.random.default_rng(derived_seed("holdout"))
    perm = rng.permutation(len(ids))
    n = int(round(share * len(ids)))
    return sorted(ids[i] for i in perm[:n])


def tag_statistics(tag_lists: Iterable[list[str]], non_informative_share: float, head_cover: float = 0.95) -> dict:
    """Document frequency of each raw tag, the non-informative tags (present in more than the given
    share of emails), and the head tags covering `head_cover` of the remaining occurrences."""
    lists = list(tag_lists)
    n = len(lists)
    df_count: Counter = Counter()
    for tl in lists:
        df_count.update(set(tl))
    ranked = sorted(df_count.items(), key=lambda kv: (-kv[1], kv[0]))
    non_inf = [t for t, c in ranked if c / n > non_informative_share]
    informative = [(t, c) for t, c in ranked if t not in set(non_inf)]
    total = sum(c for _, c in informative)
    head, acc = [], 0
    for t, c in informative:
        if acc / max(total, 1) >= head_cover:
            break
        head.append(t)
        acc += c
    tail = [t for t, _ in informative if t not in set(head)]
    return {"n_emails": n, "counts": dict(ranked), "non_informative": non_inf, "head": head, "tail": tail,
            "informative_occurrences": total, "head_occurrences": acc}


def content_hash_df(df: pd.DataFrame) -> str:
    """Hash of a table's content as canonical sorted CSV (lists as JSON, floats rounded)."""
    d = df.copy()
    for c in d.columns:
        if d[c].dtype == object:
            d[c] = [json.dumps(list(v), ensure_ascii=False) if isinstance(v, (list, tuple, np.ndarray))
                    else ("" if v is None else str(v)) for v in d[c]]
        elif pd.api.types.is_float_dtype(d[c]):
            d[c] = d[c].round(8)
    d = d[sorted(d.columns)]
    key = "ticket_id" if "ticket_id" in d.columns else ("stress_id" if "stress_id" in d.columns else d.columns[0])
    d = d.sort_values(key, kind="mergesort").reset_index(drop=True)
    return config.sha256_text(d.to_csv(index=False, lineterminator="\n"))
