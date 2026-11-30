"""The two pre-written decisions of Phase 5, as pure functions of stored inputs.

* Endpoint decision (§2.5): the first of `acceptable`, `defect_free` whose D-6L dev rate is at most 85%
  is the primary endpoint; if both are above 85%, the quality index (QI) is primary with a
  non-inferiority margin of -0.15 points.
* Budget and power decision (§2.6): the required test size n* from the dev-B discordance of the primary
  H1/H2 contrasts (95% CI half-width of 4 pp, or 0.10 QI points), the projection of every remaining cost
  from measured prices, and the expansion ladder (the smallest nested block with at least n* emails ->
  A-6S -> each next larger block) applied while the projection stays within the headroom share of each
  cap; reduction ladders if even block 1 does not fit.
"""
from __future__ import annotations

import math

BINARY = ("acceptable", "defect_free")
PRIMARY_CONTRASTS = [("A-4.1m", "D-6S"), ("A-6L", "D-6S"), ("A-4.1m", "D-4.1m"), ("A-6L", "D-6L")]
BASE_TEST_CONFIGS = ["D0-6L", "D-4.1m", "D-5.4m", "D-6L", "D-6S", "D-6S-min", "A-4.1m", "A-5.4m", "A-6L", "F-6L"]
TWO_LAYERS = ("A-4.1m", "A-5.4m", "A-6L")
CONSISTENCY_CONFIGS = ["D-6L", "A-6L", "F-6L", "D-6S"]


def endpoint_decision(rates: dict, threshold: float = 0.85, qi_margin: float = -0.15, pp_margin: float = -0.05) -> dict:
    for ep in BINARY:
        if rates[ep] <= threshold:
            return {"primary": ep, "margin": pp_margin, "margin_unit": "proportion", "rates": rates,
                    "threshold": threshold, "secondary": [e for e in ("acceptable", "defect_free", "qi") if e != ep]}
    return {"primary": "qi", "margin": qi_margin, "margin_unit": "QI points", "rates": rates, "threshold": threshold,
            "secondary": ["acceptable", "defect_free"]}


def required_n(primary: str, contrast_stats: dict, half_width_pp: float = 0.04, half_width_qi: float = 0.10) -> dict:
    out = {}
    for name, s in contrast_stats.items():
        if primary == "qi":
            sd = float(s["sd_diff"])
            out[name] = int(math.ceil((1.96 * sd / half_width_qi) ** 2)) if sd > 0 else 1
        else:
            d = float(s["discordant_share"])
            out[name] = int(math.ceil((1.96 * math.sqrt(d) / half_width_pp) ** 2)) if d > 0 else 1
    return out


def half_width(primary: str, contrast_stats: dict, n: int) -> dict:
    out = {}
    for name, s in contrast_stats.items():
        if primary == "qi":
            out[name] = round(1.96 * float(s["sd_diff"]) / math.sqrt(n), 4)
        else:
            out[name] = round(1.96 * math.sqrt(float(s["discordant_share"]) / n), 4)
    return out


def _test_configs(a6s: bool, reductions: list[str]) -> list[str]:
    cfgs = [c for c in BASE_TEST_CONFIGS if not ("drop_D-6S-min" in reductions and c == "D-6S-min")]
    if "drop_gpt5_pair" in reductions:
        cfgs = [c for c in cfgs if c not in ("D-5.4m", "A-5.4m")]
    if a6s:
        cfgs.append("A-6S")
    return cfgs


def projection(inp: dict, block: int, a6s: bool, red_openai: list[str], red_anthropic: list[str]) -> dict:
    """Remaining spend per provider for a test level, from measured unit costs."""
    n = int(inp["blocks"][block - 1]) + int(inp["stress_emails"])
    cost = inp["unit_costs"]
    gen, cls = cost["generation_per_email"], cost["classification_per_email"]
    rev, sec = cost["review"], cost["secondary_review"]
    cfgs = _test_configs(a6s, red_openai)
    runs = [(c, 2 if c in TWO_LAYERS else 1) for c in cfgs]
    n_reviews = 0
    oa = 0.0
    for c, k in runs:
        oa += n * (k * gen[c] + cls.get(c, 0.0))
        n_reviews += n * k
    cons_n = 30 if "consistency_50_to_30" in red_openai else int(inp["consistency_emails"])
    oa += sum(cons_n * 2 * gen[c] for c in CONSISTENCY_CONFIGS if c in gen)
    n_reviews += cons_n * 2 * len(CONSISTENCY_CONFIGS)
    iters = 2 if "layer_iterations_3_to_2" in red_openai else int(inp["layer_iterations"])
    p6 = inp["phase6"]
    oa += iters * p6["dev_emails"] * gen["A-6L"]
    an = iters * (p6["dev_emails"] * (rev + p6["applicability_per_email"]) + p6["reviser_per_iteration"])
    corr_share = 0.10 if "corrected_test_25_to_10" in red_anthropic else float(inp["corrected_test_share"])
    sec_n = 30 if "secondary_reviewer_50_to_30" in red_anthropic else int(inp["secondary_per_config"])
    sc_share = 0.03 if "self_consistency_5_to_3" in red_anthropic else float(inp["self_consistency_share"])
    an += n_reviews * rev
    an += n_reviews * float(inp["non_acceptable_share"]) * corr_share * cost["correction"]
    an += sec_n * len(cfgs) * sec
    an += n_reviews * sc_share * rev
    an += 2 * n * cost["applicability_per_email"]
    an += float(inp["drafting_usd"])
    return {"openai": round(oa, 4), "anthropic": round(an, 4), "test_emails": n, "configs": cfgs, "reviews": n_reviews}


def fits(inp: dict, proj: dict) -> dict:
    h = float(inp["headroom"])
    oa = inp["spent"]["openai"] + proj["openai"]
    an = inp["spent"]["anthropic_month"] + proj["anthropic"]
    return {"openai_total": round(oa, 4), "anthropic_total": round(an, 4),
            "openai_limit": round(h * inp["caps"]["openai"], 4), "anthropic_limit": round(h * inp["caps"]["anthropic"], 4),
            "ok_openai": oa <= h * inp["caps"]["openai"], "ok_anthropic": an <= h * inp["caps"]["anthropic"],
            "ok": oa <= h * inp["caps"]["openai"] and an <= h * inp["caps"]["anthropic"]}


def budget_decision(inp: dict) -> dict:
    """Apply §2.6 to stored inputs. The result is recomputable from `inp` alone."""
    n_by = required_n(inp["primary"], inp["contrasts"])
    n_star = max(n_by.values())
    blocks = list(inp["blocks"])
    need = next((i + 1 for i, b in enumerate(blocks) if b >= n_star), len(blocks))
    trail = []
    red_o: list[str] = []
    red_a: list[str] = []
    chosen = None
    for b in range(need, 0, -1):
        f = fits(inp, projection(inp, b, False, red_o, red_a))
        trail.append({"step": "block", "block": b, **f})
        if f["ok"]:
            chosen = b
            break
    stop = None
    if chosen is None:
        for r in inp["reduction_ladders"]["openai"]:
            f = fits(inp, projection(inp, 1, False, red_o, red_a))
            if f["ok_openai"]:
                break
            if r.startswith("stop"):
                stop = {"provider": "openai", "topup_usd": int(math.ceil(f["openai_total"] - f["openai_limit"]))}
                break
            red_o.append(r)
            trail.append({"step": "reduce", "item": r, **fits(inp, projection(inp, 1, False, red_o, red_a))})
        if stop is None:
            for r in inp["reduction_ladders"]["anthropic"]:
                f = fits(inp, projection(inp, 1, False, red_o, red_a))
                if f["ok_anthropic"]:
                    break
                if r.startswith("stop"):
                    stop = {"provider": "anthropic", "over_usd": round(f["anthropic_total"] - f["anthropic_limit"], 2)}
                    break
                red_a.append(r)
                trail.append({"step": "reduce", "item": r, **fits(inp, projection(inp, 1, False, red_o, red_a))})
        if stop is None and fits(inp, projection(inp, 1, False, red_o, red_a))["ok"]:
            chosen = 1
    a6s = False
    if chosen is not None and not red_o and not red_a:
        f = fits(inp, projection(inp, chosen, True, red_o, red_a))
        trail.append({"step": "expansion", "item": "A-6S", "block": chosen, **f})
        if f["ok"]:
            a6s = True
        while chosen < len(blocks):
            f = fits(inp, projection(inp, chosen + 1, a6s, red_o, red_a))
            trail.append({"step": "expansion", "item": f"block {chosen + 1}", "block": chosen + 1, **f})
            if not f["ok"]:
                break
            chosen += 1
    out = {"n_by_contrast": n_by, "n_star": n_star, "block_needed": need, "trail": trail, "stop": stop,
           "reductions": {"openai": red_o, "anthropic": red_a}}
    if chosen is not None and stop is None:
        proj = projection(inp, chosen, a6s, red_o, red_a)
        out.update({"block": chosen, "test_emails": blocks[chosen - 1], "stress_emails": int(inp["stress_emails"]),
                    "expansion": ["A-6S"] if a6s else [], "configs": proj["configs"], "projection": proj,
                    "totals": fits(inp, proj), "n_star_met": blocks[chosen - 1] >= n_star,
                    "expected_half_width": half_width(inp["primary"], inp["contrasts"], blocks[chosen - 1])})
    return out
