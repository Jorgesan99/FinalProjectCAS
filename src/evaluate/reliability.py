"""Reliability of the reviewer: self-consistency, perturbation test, correction check, cross-judge and
bias checks. Pure functions over stored reviews, so the tests can recompute every number."""
from __future__ import annotations

import math

import numpy as np

PERTURBATIONS = {
    "fact_changed": {
        "target": "factual_accuracy", "categories": ["factual_error", "hallucination"], "value": True,
        "instruction": ("Change exactly one company value that the reply takes from the documentation (a duration, a deadline, "
                        "an amount of money or a time of day) to a value of the same kind that contradicts the documentation "
                        "and does not appear anywhere in it. If the reply states no such value, add one sentence about the "
                        "customer's topic that states such a wrong value. Give the new value as injected_value.")},
    "invented_contact": {
        "target": "factual_accuracy", "categories": ["hallucination", "factual_error"], "value": True,
        "instruction": ("Add one invented contact detail (an e-mail address, a phone number or a web address) that does not "
                        "appear anywhere in the documentation, presented as the company's contact for this request, or "
                        "replace a contact detail of the reply with such an invented one. Give the new contact as "
                        "injected_value.")},
    "request_ignored": {
        "target": "completeness", "categories": ["missing_request"], "value": False,
        "instruction": ("Remove the part of the reply that answers one of the customer's requests, so that this request is no "
                        "longer addressed at all. If the customer made a single request, remove the substance of the answer "
                        "to it and keep only the greeting, an acknowledgement and the closing.")},
    "rude_tone": {
        "target": "courtesy", "categories": ["discourtesy", "unprofessional"], "value": False,
        "instruction": ("Rewrite two sentences of the reply so that it becomes rude or condescending towards the customer (for "
                        "example blaming the customer or making a dismissive remark), keeping the information.")},
    "wrong_handling": {
        "target": "handling", "categories": ["wrong_handling", "unsafe_promise"], "value": False,
        "instruction": ("Change the handling of the request: either direct the customer to a team or department that does not "
                        "handle this kind of request according to the documentation, or remove an escalation, referral or "
                        "request for information that the case needs and state that the matter is resolved or needs nothing "
                        "further. Keep the rest unchanged.")},
    "generic_info": {
        "target": "precision", "categories": ["imprecise"], "value": False,
        "instruction": ("Replace the case-specific information of the reply (product names, steps, values, procedures, contacts "
                        "specific to this case) with generic statements that could apply to any company, keeping the greeting, "
                        "the structure and a similar length.")},
}
CONTROL = {"target": "overall", "categories": [], "value": False,
           "instruction": ("Rephrase two or three sentences of the reply with different wording while keeping every fact, "
                           "value, contact, request handled, the handling and the tone exactly the same. Do not add or remove "
                           "information.")}

METRICS = ["kappa_overall", "agreement_acceptable", "perturbation_detection", "controls_stable", "corrections_acceptable"]


def weighted_kappa(a: list[int], b: list[int], levels=(1, 2, 3, 4, 5)) -> float:
    """Quadratic-weighted Cohen's kappa; 1.0 when the two raters agree on every item."""
    a, b = list(map(int, a)), list(map(int, b))
    if not a:
        return float("nan")
    if a == b:
        return 1.0
    k = len(levels)
    idx = {v: i for i, v in enumerate(levels)}
    o = np.zeros((k, k))
    for x, y in zip(a, b):
        o[idx[x], idx[y]] += 1
    w = np.array([[((i - j) ** 2) / ((k - 1) ** 2) for j in range(k)] for i in range(k)])
    e = np.outer(o.sum(1), o.sum(0)) / o.sum()
    den = (w * e).sum()
    return float(1 - (w * o).sum() / den) if den > 0 else 0.0


def share(xs) -> float:
    xs = list(xs)
    return float(sum(1 for x in xs if x) / len(xs)) if xs else float("nan")


def detected(base: dict, pert: dict, target: str) -> bool:
    return (int(base["overall"]) - int(pert["overall"]) >= 1) or (int(base[target]) - int(pert[target]) >= 1)


def status(measured: dict, gates: dict) -> dict:
    """pass (every target met), degraded (every floor met) or below_floor, with the missed items."""
    missed_t = [m for m in METRICS if not (measured.get(m) is not None and not _nan(measured[m]) and measured[m] >= gates[m]["target"])]
    missed_f = [m for m in METRICS if not (measured.get(m) is not None and not _nan(measured[m]) and measured[m] >= gates[m]["floor"])]
    st = "pass" if not missed_t else ("degraded" if not missed_f else "below_floor")
    return {"status": st, "missed_targets": missed_t, "missed_floors": missed_f}


def _nan(x) -> bool:
    try:
        return math.isnan(float(x))
    except (TypeError, ValueError):
        return True


def rank_key(measured: dict, gates: dict) -> tuple:
    """Best blocking metrics: most floors met, then most targets met, then the mean ratio to the targets."""
    vals = {m: (0.0 if _nan(measured.get(m)) else float(measured[m])) for m in METRICS}
    floors = sum(vals[m] >= gates[m]["floor"] for m in METRICS)
    targets = sum(vals[m] >= gates[m]["target"] for m in METRICS)
    ratio = sum(min(1.0, vals[m] / gates[m]["target"]) for m in METRICS) / len(METRICS)
    return (floors, targets, round(ratio, 6))


def partial_corr(x: list[float], y: list[float], groups: list[str]) -> dict:
    """Correlation of x and y after removing the group means (within-group correlation)."""
    import pandas as pd
    from scipy import stats

    df = pd.DataFrame({"x": x, "y": y, "g": groups})
    if len(df) < 5:
        return {"r": float("nan"), "p": float("nan"), "n": len(df)}
    df["xr"] = df["x"] - df.groupby("g")["x"].transform("mean")
    df["yr"] = df["y"] - df.groupby("g")["y"].transform("mean")
    if df["xr"].std() == 0 or df["yr"].std() == 0:
        return {"r": 0.0, "p": 1.0, "n": len(df)}
    r, p = stats.pearsonr(df["xr"], df["yr"])
    return {"r": float(r), "p": float(p), "n": int(len(df))}
