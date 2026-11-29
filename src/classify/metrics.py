"""Multi-label metrics, threshold search and calibration (Phase 3).

Macro averages are taken over the labels that have at least one gold positive in the evaluated rows.
Thresholds are searched on a fixed grid; ties keep the lowest threshold.
"""
from __future__ import annotations

from collections import Counter

import numpy as np


def grid(spec: list[float] | None = None) -> list[float]:
    lo, hi, step = spec or (0.05, 0.95, 0.05)
    n = int(round((hi - lo) / step))
    return [round(lo + i * step, 4) for i in range(n + 1)]


def binarize(sets: list, labels: list[str]) -> np.ndarray:
    idx = {lab: i for i, lab in enumerate(labels)}
    Y = np.zeros((len(sets), len(labels)), dtype=np.int8)
    for r, s in enumerate(sets):
        for lab in s:
            if lab in idx:
                Y[r, idx[lab]] = 1
    return Y


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f = 2 * p * r / (p + r) if (p + r) else 0.0
    return float(p), float(r), float(f)


def multilabel_metrics(Y, P, labels: list[str]) -> dict:
    Y = np.asarray(Y, dtype=np.int8)
    P = np.asarray(P, dtype=np.int8)
    tp = (Y & P).sum(0)
    fp = ((1 - Y) & P).sum(0)
    fn = (Y & (1 - P)).sum(0)
    mp, mr, mf = prf(int(tp.sum()), int(fp.sum()), int(fn.sum()))
    per = {}
    for j, lab in enumerate(labels):
        p, r, f = prf(int(tp[j]), int(fp[j]), int(fn[j]))
        per[lab] = {"precision": p, "recall": r, "f1": f, "support": int(Y[:, j].sum()), "predicted": int(P[:, j].sum())}
    present = [lab for lab in labels if per[lab]["support"] > 0]

    def mean(k: str) -> float:
        return float(np.mean([per[lab][k] for lab in present])) if present else 0.0

    n = len(Y)
    return {"n": int(n), "micro_precision": mp, "micro_recall": mr, "micro_f1": mf,
            "macro_precision": mean("precision"), "macro_recall": mean("recall"), "macro_f1": mean("f1"),
            "hamming_loss": float((Y != P).mean()) if Y.size else 0.0,
            "subset_accuracy": float((Y == P).all(1).mean()) if n else 0.0,
            "cardinality_gold": float(Y.sum(1).mean()) if n else 0.0,
            "cardinality_pred": float(P.sum(1).mean()) if n else 0.0,
            "per_label": per}


def binary_metrics(y, p) -> dict:
    y = np.asarray(y, dtype=np.int8)
    p = np.asarray(p, dtype=np.int8)
    tp, fp, fn = int((y & p).sum()), int(((1 - y) & p).sum()), int((y & (1 - p)).sum())
    pr, rc, f = prf(tp, fp, fn)
    return {"precision": pr, "recall": rc, "f1": f, "support": int(y.sum()), "predicted": int(p.sum()), "n": int(len(y))}


def apply_tags(C, thr_global: float, thr_per: dict, labels: list[str], fallback) -> np.ndarray:
    """Tags whose confidence reaches their threshold; a row with no tag gets its fallback (primary) tag."""
    thr = np.array([thr_per.get(lab, thr_global) for lab in labels], dtype=float)
    P = (np.asarray(C, dtype=float) >= thr - 1e-12).astype(np.int8)
    for i in range(len(P)):
        if not P[i].any():
            P[i, int(fallback[i])] = 1
    return P


def search_global(Y, C, labels: list[str], fallback, candidates: list[float]) -> tuple[float, float]:
    best_t, best_f = candidates[0], -1.0
    for t in candidates:
        f = multilabel_metrics(Y, apply_tags(C, t, {}, labels, fallback), labels)["micro_f1"]
        if f > best_f + 1e-12:
            best_t, best_f = t, f
    return float(best_t), float(best_f)


def search_binary(y, c, candidates: list[float]) -> tuple[float, float]:
    best_t, best_f = candidates[0], -1.0
    y = np.asarray(y, dtype=np.int8)
    c = np.asarray(c, dtype=float)
    for t in candidates:
        f = binary_metrics(y, (c >= t - 1e-12).astype(np.int8))["f1"]
        if f > best_f + 1e-12:
            best_t, best_f = t, f
    return float(best_t), float(best_f)


def confusion_pairs(gold_sets: list, pred_sets: list, top: int = 10) -> list[dict]:
    """Pairs (gold tag missed, wrong tag predicted) counted over the emails where both happen."""
    c: Counter = Counter()
    for g, p in zip(gold_sets, pred_sets):
        for a in sorted(set(g) - set(p)):
            for b in sorted(set(p) - set(g)):
                c[(a, b)] += 1
    rows = sorted(c.items(), key=lambda x: (-x[1], x[0]))[:top]
    return [{"gold": a, "predicted": b, "count": int(n)} for (a, b), n in rows]


def calibration(Y, C, bins: int = 10) -> dict:
    """Reliability curve and expected calibration error over every (email, label) pair."""
    y = np.asarray(Y, dtype=float).ravel()
    c = np.asarray(C, dtype=float).ravel()
    if not len(y):
        return {"ece": 0.0, "curve": [], "pairs": 0}
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(c, edges[1:-1], right=False), 0, bins - 1)
    curve, ece = [], 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            conf, acc = float(c[m].mean()), float(y[m].mean())
            ece += float(m.mean()) * abs(acc - conf)
            curve.append({"bin": b, "n": int(m.sum()), "confidence": conf, "accuracy": acc})
    return {"ece": float(ece), "curve": curve, "pairs": int(len(y))}
