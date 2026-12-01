"""Exploratory analysis of the test results (Phase 10).

Comparisons of the Phase 7 test results that are not in `configs/analysis_plan.yaml`, computed after the confirmatory
analysis and labelled *exploratory* wherever they are used. They never change a pre-registered verdict: the analysis
plan, the verdicts and every Phase 7-8 output are only read.

* Data: `results/results.sqlite` only (responses, reviews, JIS and the Phase 8 cost-model rows), natural test emails
  (the stress set is reported apart), the layer versions of the confirmatory analysis; a system error counts as not
  acceptable.
* Methods: paired bootstrap by ticket (fixed seed per contrast) for differences and ratios, exact McNemar for
  `acceptable` and `defect_free`, Wilcoxon signed-rank for QI and JIS, a two-sided bootstrap p-value for the total
  cost per email; non-inferiority at the pre-registered margins; Holm correction over every test of the exploratory
  family (difference tests and non-inferiority tests), with raw and adjusted p-values.
* Wording: every contrast becomes one sentence by fixed rules (`statement()`); these sentences are the only wording
  of exploratory results used in the report, the memoria, the deck, the speaker notes and the question bank.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from functools import lru_cache

import numpy as np
import pandas as pd

from src import config

NAT, STRESS = "test", "test_stress"
QUALITY = ["acceptable", "defect_free", "qi", "jis"]
ENDPOINTS = QUALITY + ["total_cost"]
BINARY = {"acceptable", "defect_free"}
EP_LABEL = {"acceptable": "acceptable (usable) replies", "defect_free": "defect-free replies", "qi": "quality index (QI)",
            "jis": "judge-independent score (JIS)", "total_cost": "total cost per email"}
EP_SHORT = {"acceptable": "acceptable", "defect_free": "defect-free", "qi": "QI", "jis": "JIS", "total_cost": "total cost"}
METHOD = {"acceptable": "exact McNemar", "defect_free": "exact McNemar", "qi": "Wilcoxon signed-rank",
          "jis": "Wilcoxon signed-rank", "total_cost": "paired bootstrap"}
GENERATION = {"gpt-4.1": "GPT-4.1 generation", "gpt-5": "GPT-5 generation", "gpt-6": "GPT-6 generation"}
MINUS = "−"


def XCFG() -> dict:
    return config.experiments_cfg()["exploratory"]


def connect() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{config.path('results', 'results.sqlite')}?mode=ro", uri=True)


# ------------------------------------------------------------------------------------------
# Data
# ------------------------------------------------------------------------------------------


def final_layer(con) -> str:
    return str(con.execute("select version from layer_versions where final=1").fetchone()[0])


def resolve(name: str, final: str) -> str:
    return name.replace("/final", f"/{final}")


def label(run: str) -> str:
    cfg, layer = run.split("/")
    if layer == "none" or cfg.startswith("F-"):
        return cfg
    return f"{cfg} ({layer})"


def generation(model: str) -> str:
    m = str(model)
    if m.startswith("gpt-4.1"):
        return "GPT-4.1 mini"
    if m.startswith("gpt-5"):
        return "GPT-5.4 mini"
    if m.startswith("gpt-6-sol"):
        return "GPT-6 Sol"
    return "GPT-6 Luna"


def effort_label(model: str, effort: str) -> str:
    return "temperature 0 (no reasoning)" if str(model).startswith("gpt-4.1") else f"{effort} reasoning effort"


SQL = """
select r.key, r.split, r.config_id, r.layer_version, r.model, r.effort, r.system_error, r.processing_mode,
       r.tokens_in, r.tokens_cached, r.tokens_out, r.tokens_reasoning, r.cost_usd, r.cost_common_usd,
       r.classification_cost_usd, r.classification_cost_common_usd,
       v.acceptable, v.defect_free, v.qi, j.jis
from responses r
left join reviews v on v.key=r.key and v.split=r.split and v.config_id=r.config_id and v.layer_version=r.layer_version
     and v.sample_index=r.sample_index
left join jis j on j.key=r.key and j.split=r.split and j.config_id=r.config_id and j.layer_version=r.layer_version
     and j.sample_index=r.sample_index
where r.sample_index = 0
order by r.split, r.config_id, r.layer_version, r.key
"""


def cost_base(con) -> pd.DataFrame:
    return pd.read_sql("select * from p8_cost_model_results", con)


def email_table(con) -> pd.DataFrame:
    """One row per (run, split, email) with the endpoints, tokens and the total cost per email under the base cost
    model of Phase 8 (API cost at the common price basis + review time + correction time of a non-acceptable reply)."""
    t = pd.read_sql(SQL, con)
    t["run_name"] = t["config_id"] + "/" + t["layer_version"]
    t["system_error"] = t["system_error"].fillna(0).astype(int).astype(bool)
    for c in BINARY:
        t[c] = t[c].fillna(0).astype(int).astype(bool) & ~t["system_error"]
    for c in ("qi", "jis"):
        t[c] = t[c].astype(float)
        t.loc[t["system_error"], c] = np.nan
    t["api_usd_common"] = t["cost_common_usd"] + t["classification_cost_common_usd"]
    t["api_usd_spent"] = t["cost_usd"] + t["classification_cost_usd"].fillna(0)
    cb = cost_base(con)
    base = cb[cb["scenario"] == "base"].set_index("run_name")
    tot = []
    for (run, split), d in t.groupby(["run_name", "split"], sort=False):
        b = base.loc[run]
        fx = float(b["api_chf"]) / float(b["api_usd"])
        api = d["api_usd_common"].fillna(d["api_usd_common"].mean()) * fx
        rate = float(b["hourly_rate_chf"]) / 60.0
        review = (1.0 - float(b["auto_share"])) * float(b["review_minutes"]) * rate
        corr = (1.0 - d["acceptable"].astype(float)) * float(b["correction_minutes"]) * rate
        tot.append((api + review + corr).rename("total_cost"))
    t["total_cost"] = pd.concat(tot).reindex(t.index)
    return t


def nat(t: pd.DataFrame) -> pd.DataFrame:
    return t[t["split"] == NAT]


# ------------------------------------------------------------------------------------------
# Statistics
# ------------------------------------------------------------------------------------------


def seed_for(name: str) -> int:
    h = int(hashlib.sha256(name.encode("utf-8")).hexdigest()[:8], 16)
    return int(config.GLOBAL_SEED + int(XCFG()["seed_offset"]) + h)


def boot_idx(n: int, name: str) -> np.ndarray:
    rng = np.random.default_rng(seed_for(f"{name}:{n}"))
    return rng.integers(0, n, size=(int(XCFG()["resamples"]), n))


def paired(t: pd.DataFrame, a: str, b: str, col: str) -> tuple[list[str], np.ndarray, np.ndarray]:
    n = nat(t)
    x = n[n["run_name"] == a].set_index("key")[col].astype(float)
    y = n[n["run_name"] == b].set_index("key")[col].astype(float)
    ks = sorted(set(x.index) & set(y.index))
    xv, yv = x.loc[ks].to_numpy(), y.loc[ks].to_numpy()
    ok = ~(np.isnan(xv) | np.isnan(yv))
    return [k for k, o in zip(ks, ok) if o], xv[ok], yv[ok]


def mcnemar(x: np.ndarray, y: np.ndarray) -> tuple[float, int, int]:
    from scipy.stats import binomtest

    b = int(np.sum((x == 1) & (y == 0)))
    c = int(np.sum((x == 0) & (y == 1)))
    return (1.0 if b + c == 0 else float(binomtest(b, b + c, 0.5).pvalue)), b, c


def wilcoxon(x: np.ndarray, y: np.ndarray) -> float:
    from scipy.stats import wilcoxon as wx

    d = x - y
    if len(d) == 0 or np.all(d == 0):
        return 1.0
    return float(wx(x, y, zero_method="wilcox", alternative="two-sided").pvalue)


def p_two_sided(bs: np.ndarray) -> float:
    n = len(bs)
    return float(min(1.0, 2 * min((np.sum(bs <= 0) + 1) / (n + 1), (np.sum(bs >= 0) + 1) / (n + 1))))


def holm(ps: list[float]) -> list[float]:
    m = len(ps)
    order = np.argsort(ps, kind="mergesort")
    adj = np.empty(m)
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * ps[i]))
        adj[i] = run
    return [float(v) for v in adj]


def sign(ep: str) -> int:
    """+1 when a higher value is better, -1 for the cost."""
    return -1 if ep == "total_cost" else 1


def contrast(t: pd.DataFrame, group: str, a: str, b: str, ep: str) -> dict:
    cid = f"{group}.{slug(a)}_vs_{slug(b)}.{ep}"
    _ks, x, y = paired(t, a, b, ep)
    d = x - y
    bs = d[boot_idx(len(d), cid)].mean(axis=1)
    est = float(d.mean())
    lo, hi = float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))
    rec = {"id": cid, "group": group, "a": a, "b": b, "endpoint": ep, "n": int(len(d)), "mean_a": float(np.mean(x)),
           "mean_b": float(np.mean(y)), "estimate": est, "ci_low": lo, "ci_high": hi, "method": METHOD[ep]}
    if ep in BINARY:
        p, ba, bb = mcnemar(x, y)
        rec.update({"p_diff": p, "a_only": ba, "b_only": bb})
    elif ep in ("qi", "jis"):
        rec["p_diff"] = wilcoxon(x, y)
    else:
        rec["p_diff"] = p_two_sided(bs)
    m = XCFG()["margins"].get(ep)
    rec["margin"] = None if m is None else float(m)
    rec["p_ni"] = None if m is None else float((np.sum(sign(ep) * bs <= float(m)) + 1) / (len(bs) + 1))
    return rec


def slug(run: str) -> str:
    cfg, layer = run.split("/")
    s = cfg.replace("-", "").replace(".", "")
    return s if layer == "none" else f"{s}_{layer}"


# ------------------------------------------------------------------------------------------
# Statements
# ------------------------------------------------------------------------------------------


def fmt_diff(ep: str, v: float) -> str:
    if ep in ("acceptable", "defect_free", "jis"):
        s = f"{100 * v:+.1f} pp"
    elif ep == "qi":
        s = f"{v:+.2f}"
    else:
        s = f"CHF {v:+.3f}"
    return s.replace("-", MINUS)


def fmt_p(p: float) -> str:
    fl = float(XCFG()["p_floor"])
    return f"< {fl:g}" if p < fl else f"= {p:.3f}"


def fmt_margin(ep: str, m: float) -> str:
    return (f"{100 * m:.0f} pp" if ep != "qi" else f"{m:.2f}").replace("-", MINUS)


def verdict_of(rec: dict, alpha: float) -> str:
    s = sign(rec["endpoint"])
    sup = rec["p_diff_holm"] < alpha
    if sup and s * rec["estimate"] > 0:
        return "better"
    if sup and s * rec["estimate"] < 0:
        return "worse"
    if rec.get("p_ni_holm") is not None and rec["p_ni_holm"] < alpha:
        return "not_worse"
    return "not_different"


def core(rec: dict) -> str:
    a, b, ep, v = label(rec["a"]), label(rec["b"]), rec["endpoint"], rec["verdict"]
    if ep == "total_cost":
        return {"better": f"{a} has a lower total cost per email than {b}",
                "worse": f"{a} has a higher total cost per email than {b}",
                "not_different": f"{a} is not significantly different from {b} in total cost per email",
                "not_worse": f"{a} is not significantly different from {b} in total cost per email"}[v]
    return {"better": f"{a} is better than {b}", "worse": f"{a} is worse than {b}", "not_worse": f"{a} is not worse than {b}",
            "not_different": f"{a} is not significantly different from {b}, non-inferiority not shown"}[v]


def statement(rec: dict) -> dict:
    ep = rec["endpoint"]
    ci = f"95% CI {fmt_diff(ep, rec['ci_low'])} to {fmt_diff(ep, rec['ci_high'])}"
    ni = ""
    if rec.get("p_ni_holm") is not None:
        ni = f", p {fmt_p(rec['p_ni_holm'])} for non-inferiority at {fmt_margin(ep, rec['margin'])}"
    text = (f"Exploratory analysis, {EP_LABEL[ep]}: {core(rec)} ({fmt_diff(ep, rec['estimate'])}, {ci}; Holm-adjusted "
            f"p {fmt_p(rec['p_diff_holm'])} for the difference{ni}).")
    on = "" if ep == "total_cost" else f" on {EP_LABEL[ep]}"
    short = f"{core(rec)}{on} ({fmt_diff(ep, rec['estimate'])}, {ci}; exploratory)"
    return {"id": rec["id"], "kind": "contrast", "verdict": rec["verdict"], "text": text, "short": short}


# ------------------------------------------------------------------------------------------
# The analysis
# ------------------------------------------------------------------------------------------


def contrast_pairs(final: str) -> list[tuple[str, str, str, bool]]:
    x = XCFG()
    fam = {(resolve(a, final), resolve(b, final)) for a, b in x["family_contrasts"]}
    out = []
    for lu in x["luna_configs"]:
        for old in x["older_configs"]:
            a, b = resolve(lu, final), resolve(old, final)
            out.append(("generation", a, b, (a, b) in fam))
    for a, b in x["within_gpt6"]:
        out.append(("within", resolve(a, final), resolve(b, final), False))
    return out


def run_meta(t: pd.DataFrame) -> dict:
    out = {}
    for run, d in nat(t).groupby("run_name", sort=True):
        out[run] = {"config_id": d["config_id"].iloc[0], "layer_version": d["layer_version"].iloc[0],
                    "model": d["model"].iloc[0], "generation": generation(d["model"].iloc[0]),
                    "effort": effort_label(d["model"].iloc[0], d["effort"].iloc[0])}
    return out


def summaries(t: pd.DataFrame, split: str = NAT) -> dict:
    out = {}
    for run, d in t[t["split"] == split].groupby("run_name", sort=True):
        ok = d[~d["system_error"]]
        out[run] = {"n": int(len(d)), "valid": int(len(ok)), "acceptable": float(d["acceptable"].mean()),
                    "defect_free": float(d["defect_free"].mean()), "qi": float(ok["qi"].mean()),
                    "qi_sd": float(ok["qi"].std(ddof=1)), "jis": float(ok["jis"].mean()), "jis_sd": float(ok["jis"].std(ddof=1)),
                    "total_cost": float(d["total_cost"].mean()), "api_chf": None}
    return out


def gap_closure(t: pd.DataFrame, contrasts: list[dict], final: str) -> list[dict]:
    x = XCFG()
    lo_run, hi_run = "D-6L/none", "D-6S/none"
    out = []
    for ep in ENDPOINTS:
        gap = next(c for c in contrasts if c["a"] == lo_run and c["b"] == hi_run and c["endpoint"] == ep)
        s = sign(ep)
        exists = (s * -gap["ci_high"]) > 0 if s > 0 else (gap["ci_low"] > 0)
        for xr in x["gap_closure"]:
            r = resolve(xr, final)
            rec = {"id": f"gap.{slug(r)}.{ep}", "run": r, "endpoint": ep, "gap_estimate": -gap["estimate"],
                   "gap_ci_low": -gap["ci_high"], "gap_ci_high": -gap["ci_low"], "gap_exists": bool(exists),
                   "ratio": None, "ci_low": None, "ci_high": None, "undefined_share": None}
            if exists:
                n = nat(t)
                frames = {k: n[n["run_name"] == k].set_index("key")[ep].astype(float) for k in (lo_run, hi_run, r)}
                ks = sorted(set.intersection(*[set(f.dropna().index) for f in frames.values()]))
                L, S, X = (frames[k].loc[ks].to_numpy() for k in (lo_run, hi_run, r))
                idx = boot_idx(len(ks), rec["id"])
                num, den = X[idx].mean(axis=1) - L[idx].mean(axis=1), S[idx].mean(axis=1) - L[idx].mean(axis=1)
                good = s * den > 0
                ratios = num[good] / den[good]
                rec.update({"ratio": float((X.mean() - L.mean()) / (S.mean() - L.mean())),
                            "ci_low": float(np.percentile(ratios, 2.5)), "ci_high": float(np.percentile(ratios, 97.5)),
                            "undefined_share": float(1 - good.mean()), "n": int(len(ks))})
            out.append(rec)
    return out


def gap_statement(g: dict) -> dict:
    ep = g["endpoint"]
    if g["gap_exists"]:
        text = (f"Exploratory analysis, {EP_LABEL[ep]}: {label(g['run'])} closes {g['ratio']:.2f} of the gap between D-6L "
                f"and D-6S (95% CI {g['ci_low']:.2f} to {g['ci_high']:.2f}).").replace("-0.", MINUS + "0.").replace(" -", " " + MINUS)
        short = f"{label(g['run'])} closes {g['ratio']:.2f} of the D-6L to D-6S gap on {EP_LABEL[ep]} (exploratory)"
    else:
        text = (f"Exploratory analysis, {EP_LABEL[ep]}: there is no gap between D-6L and D-6S to close (D-6S minus D-6L "
                f"{fmt_diff(ep, g['gap_estimate'])}, 95% CI {fmt_diff(ep, g['gap_ci_low'])} to {fmt_diff(ep, g['gap_ci_high'])}).")
        short = f"no D-6L to D-6S gap to close on {EP_LABEL[ep]} (exploratory)"
    return {"id": g["id"], "kind": "gap_closure", "verdict": "gap" if g["gap_exists"] else "no_gap", "text": text,
            "short": short}


def dominance(contrasts: list[dict], final: str) -> list[dict]:
    x = XCFG()
    by = {(c["a"], c["b"], c["endpoint"]): c for c in contrasts}
    out = []
    for lu in x["luna_configs"]:
        for old in x["older_configs"]:
            a, b = resolve(lu, final), resolve(old, final)
            older_better = [e for e in QUALITY if by[(a, b, e)]["verdict"] == "worse"]
            luna_better = [e for e in QUALITY if by[(a, b, e)]["verdict"] == "better"]
            cost_v = by[(a, b, "total_cost")]["verdict"]
            older_costs_more = cost_v == "better"
            dominated = (not older_better) and older_costs_more
            rec = {"id": f"dom.{slug(a)}_over_{slug(b)}", "luna": a, "older": b, "older_better_on": older_better,
                   "luna_better_on": luna_better, "older_costs_more": older_costs_more, "cost_verdict": cost_v,
                   "dominated": dominated,
                   "total_cost_luna": by[(a, b, "total_cost")]["mean_a"], "total_cost_older": by[(a, b, "total_cost")]["mean_b"]}
            if dominated:
                txt = (f"Exploratory analysis: {label(b)} is dominated by {label(a)} (better on no endpoint and a higher "
                       f"total cost per email).")
            else:
                parts = []
                if older_better:
                    parts.append(f"{label(b)} is better on {', '.join(EP_SHORT[e] for e in older_better)}")
                if not older_costs_more:
                    parts.append(f"{label(b)} does not have a significantly higher total cost per email")
                txt = f"Exploratory analysis: {label(b)} is not dominated by {label(a)} ({'; '.join(parts)})."
            rec["text"] = txt
            out.append(rec)
    return out


def tokens_table(t: pd.DataFrame) -> list[dict]:
    rows = []
    for run, d in nat(t).groupby("run_name", sort=True):
        m = d["model"].iloc[0]
        tin, tca = d["tokens_in"].astype(float), d["tokens_cached"].astype(float)
        tout, trs = d["tokens_out"].astype(float), d["tokens_reasoning"].fillna(0).astype(float)
        rows.append({"run_name": run, "config_id": d["config_id"].iloc[0], "layer_version": d["layer_version"].iloc[0],
                     "model": m, "generation": generation(m), "effort": effort_label(m, d["effort"].iloc[0]), "n": int(len(d)),
                     "tokens_in_mean": float(tin.mean()), "tokens_cached_mean": float(tca.mean()),
                     "cached_share": float(tca.sum() / tin.sum()) if tin.sum() else 0.0,
                     "tokens_out_mean": float(tout.mean()), "tokens_reasoning_mean": float(trs.mean()),
                     "tokens_reasoning_max": float(trs.max()), "visible_out_mean": float((tout - trs).mean()),
                     "api_usd_spent_mean": float(d["api_usd_spent"].mean()),
                     "api_usd_common_mean": float(d["api_usd_common"].mean()),
                     "processing_mode": str(d["processing_mode"].replace("", np.nan).dropna().mode().iloc[0])})
    return rows


def ratio_boot(t: pd.DataFrame, a: str, b: str, col: str, name: str) -> dict:
    _ks, x, y = paired(t, a, b, col)
    idx = boot_idx(len(x), name)
    r = x[idx].mean(axis=1) / y[idx].mean(axis=1)
    return {"ratio": float(x.mean() / y.mean()), "ci_low": float(np.percentile(r, 2.5)), "ci_high": float(np.percentile(r, 97.5)),
            "n": int(len(x))}


def cost_table(con, t: pd.DataFrame, final: str) -> dict:
    cb = cost_base(con)
    runs = [resolve(r, final) for r in XCFG()["cost_configs"]]
    rows = []
    for r in runs:
        g = cb[(cb["run_name"] == r) & (cb["scenario"] != "auto_send_exploratory")]
        b = g[g["scenario"] == "base"].iloc[0]
        rows.append({"run_name": r, "api_usd": float(b["api_usd"]), "api_chf": float(b["api_chf"]),
                     "total_chf_base": float(b["total_chf"]), "rank_base": int(b["rank"]),
                     "total_chf_min": float(g["total_chf"].min()), "total_chf_max": float(g["total_chf"].max()),
                     "rank_best": int(g["rank"].min()), "rank_worst": int(g["rank"].max()),
                     "scenarios": {s: float(v) for s, v in zip(g["scenario"], g["total_chf"])}})
    f, s = resolve("F-6L/final", final), "D-6S/none"
    t2 = t.copy()
    return {"rows": rows, "ratio_api": ratio_boot(t2, f, s, "api_usd_common", "ratio:api"),
            "ratio_total": ratio_boot(t2, f, s, "total_cost", "ratio:total")}


def compute(con=None) -> dict:
    own = con is None
    con = con or connect()
    try:
        x = XCFG()
        final = final_layer(con)
        t = email_table(con)
        recs = [contrast(t, g, a, b, ep) for g, a, b, _f in contrast_pairs(final) for ep in ENDPOINTS]
        fam = {(a, b) for g, a, b, f in contrast_pairs(final) if f}
        ps = [r["p_diff"] for r in recs] + [r["p_ni"] for r in recs if r["p_ni"] is not None]
        adj = holm(ps)
        k = len(recs)
        j = 0
        for i, r in enumerate(recs):
            r["p_diff_holm"] = adj[i]
            if r["p_ni"] is not None:
                r["p_ni_holm"] = adj[k + j]
                j += 1
            else:
                r["p_ni_holm"] = None
            r["family_contrast"] = (r["a"], r["b"]) in fam
            r["verdict"] = verdict_of(r, float(x["alpha"]))
        stmts = [statement(r) for r in recs]
        for r, s in zip(recs, stmts):
            r["statement"], r["short"] = s["text"], s["short"]
        gaps = gap_closure(t, recs, final)
        gst = [gap_statement(g) for g in gaps]
        dom = dominance(recs, final)
        tok = tokens_table(t)
        cost = cost_table(con, t, final)
        nat_sum, stress_sum = summaries(t, NAT), summaries(t, STRESS)
        by = {r["id"]: r for r in recs}
        fr = f"F6L_{final}"
        acc_id = f"within.{fr}_vs_D6S.acceptable"
        cost_id = f"within.{fr}_vs_D6S.total_cost"
        a41 = f"generation.D6L_vs_A41m_{final}.acceptable"
        va, vc = by[acc_id]["verdict"], by[cost_id]["verdict"]
        if va in ("better", "not_worse") and vc == "better":
            support = "supported in this study (exploratory)"
        elif va in ("better", "not_worse") or vc == "better":
            support = "partly supported in this study (exploratory)"
        else:
            support = "not supported in this study (exploratory)"
        refined = {"text": " ".join(str(x["refined_hypothesis"]).split()), "support": support,
                   "support_line": f"Support in this study, exploratory: {by[acc_id]['short']}; {by[cost_id]['short']}.",
                   "statements": [acc_id, cost_id]}
        v = json.loads(config.path("report", "analysis", "verdicts.json").read_text(encoding="utf-8"))
        pv = pd.read_sql("select * from p8_verdicts", con)
        overall = v["overall"]
        verdict_line = (f"Pre-registered verdict: {overall['verdict'].replace('_', ' ')} ({overall['robustness']}) on the "
                        f"primary endpoint ({v['primary'].replace('_', '-')} replies); H1 is not supported for "
                        + ", ".join(f"A-{m}" for m in v["h1"]) + ".") \
            if all(h["verdict"] == "not_supported" for h in v["h1"].values()) else \
            (f"Pre-registered verdict: {overall['verdict'].replace('_', ' ')} ({overall['robustness']}) on the primary endpoint "
             f"({v['primary'].replace('_', '-')} replies).")
        headline = [
            {"id": "usable_whole_layer_vs_strong", "a": resolve("F-6L/final", final), "b": "D-6S/none", "endpoint": "acceptable",
             "value_a": nat_sum[resolve("F-6L/final", final)]["acceptable"], "value_b": nat_sum["D-6S/none"]["acceptable"],
             "statement": acc_id},
            {"id": "total_cost_whole_layer_vs_strong", "a": resolve("F-6L/final", final), "b": "D-6S/none",
             "endpoint": "total_cost", "value_a": nat_sum[resolve("F-6L/final", final)]["total_cost"],
             "value_b": nat_sum["D-6S/none"]["total_cost"], "statement": cost_id},
            {"id": "usable_luna_doc_vs_41_arch", "a": "D-6L/none", "b": resolve("A-4.1m/final", final), "endpoint": "acceptable",
             "value_a": nat_sum["D-6L/none"]["acceptable"], "value_b": nat_sum[resolve("A-4.1m/final", final)]["acceptable"],
             "statement": a41}]
        statements = stmts + gst + [{"id": d["id"], "kind": "dominance", "verdict": "dominated" if d["dominated"] else "not_dominated",
                                    "text": d["text"], "short": d["text"].rstrip(".")} for d in dom]
        statements.append({"id": "refined.support", "kind": "support", "verdict": support, "text": refined["support_line"],
                           "short": refined["support_line"].rstrip(".")})
        counts = {}
        for r in recs:
            counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
        out = {"meta": {"final_layer": final, "split": NAT, "alpha": float(x["alpha"]), "resamples": int(x["resamples"]),
                        "seed_offset": int(x["seed_offset"]), "margins": x["margins"], "p_floor": float(x["p_floor"]),
                        "family_size": len(ps), "contrasts": len(recs), "difference_tests": k, "non_inferiority_tests": len(ps) - k,
                        "label": "exploratory", "verdict_counts": counts,
                        "main_message": " ".join(str(x["main_message"]).split())},
               "runs": run_meta(t), "summary": nat_sum, "summary_stress": stress_sum,
               "contrasts": recs, "gap_closure": gaps, "dominance": dom, "tokens": tok, "cost": cost,
               "refined_hypothesis": refined, "verdict_line": verdict_line, "headline": headline,
               "pre_registered": {"overall": overall, "primary": v["primary"],
                                  "verdicts": pv[["id", "hypothesis", "verdict", "robustness"]].to_dict(orient="records")}}
        out["statements"] = statements
        return json.loads(json.dumps(out, default=float))
    finally:
        if own:
            con.close()


# ------------------------------------------------------------------------------------------
# Tables, figures
# ------------------------------------------------------------------------------------------

CONTRAST_COLS = ["id", "group", "family_contrast", "a", "b", "endpoint", "n", "mean_a", "mean_b", "estimate", "ci_low",
                 "ci_high", "method", "p_diff", "p_diff_holm", "margin", "p_ni", "p_ni_holm", "verdict", "statement", "short"]


def tables(x: dict) -> dict[str, pd.DataFrame]:
    c = pd.DataFrame(x["contrasts"])[CONTRAST_COLS]
    dom = pd.DataFrame(x["dominance"])
    for col in ("older_better_on", "luna_better_on"):
        dom[col] = [", ".join(v) for v in dom[col]]
    tok = pd.DataFrame(x["tokens"])
    gap = pd.DataFrame(x["gap_closure"])
    cost = pd.DataFrame([{k: v for k, v in r.items() if k != "scenarios"} for r in x["cost"]["rows"]])
    st = pd.DataFrame(x["statements"])
    summ = pd.DataFrame(summary_rows(x))
    return {"p10_summary": summ, "p10_exploratory_contrasts": c, "p10_generation_dominance": dom, "p10_tokens": tok, "p10_gap_closure": gap,
            "p10_cost": cost, "p10_statements": st}


COLORS = {"GPT-4.1 mini": "#8c6d31", "GPT-5.4 mini": "#6b6ecf", "GPT-6 Luna": "#17becf", "GPT-6 Sol": "#d62728"}


def figure_data(x: dict) -> dict:
    s = x["summary"]
    gen = [{"run": r, "label": label(r), "generation": x["runs"][r]["generation"], "acceptable": v["acceptable"],
            "defect_free": v["defect_free"], "total_cost": v["total_cost"]} for r, v in sorted(s.items())]
    final = x["meta"]["final_layer"]
    within_runs = ["D-6L/none", f"A-6L/{final}", f"F-6L/{final}", "D-6S/none"]
    within = []
    for r in within_runs:
        v = s[r]
        row = {"run": r, "label": label(r)}
        for ep in QUALITY:
            if ep in BINARY:
                lo, hi = wilson(v[ep], v["n"])
            else:
                se = v[f"{ep}_sd"] / np.sqrt(v["valid"])
                lo, hi = v[ep] - 1.96 * se, v[ep] + 1.96 * se
            row[ep] = [v[ep], float(lo), float(hi)]
        within.append(row)
    tok = [{"run": r["run_name"], "label": label(r["run_name"]), "generation": r["generation"],
            "visible_out": r["visible_out_mean"], "reasoning": r["tokens_reasoning_mean"],
            "cached_in": r["tokens_cached_mean"], "uncached_in": r["tokens_in_mean"] - r["tokens_cached_mean"]} for r in x["tokens"]]
    return {"p10_generation": gen, "p10_within_gpt6": within, "p10_tokens": tok}


def summary_rows(x: dict) -> list[dict]:
    """Per configuration (natural test emails): the endpoints with 95% intervals (Wilson for the rates, mean +/- 1.96 SE
    for QI and JIS) and the total cost per email."""
    rows = []
    for r, v in sorted(x["summary"].items()):
        row = {"run_name": r, "label": label(r), "generation": x["runs"][r]["generation"], "effort": x["runs"][r]["effort"],
               "n": v["n"], "valid": v["valid"], "total_cost": v["total_cost"]}
        for ep in QUALITY:
            if ep in BINARY:
                lo, hi = wilson(v[ep], v["n"])
            else:
                se = v[f"{ep}_sd"] / np.sqrt(v["valid"])
                lo, hi = v[ep] - 1.96 * se, v[ep] + 1.96 * se
            row.update({ep: v[ep], f"{ep}_lo": float(lo), f"{ep}_hi": float(hi)})
        rows.append(row)
    return rows


def wilson(p: float, n: int, z: float = 1.96) -> tuple[float, float]:
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return float(c - h), float(c + h)


def draw(fd: dict, out_dir) -> dict:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    paths = {}
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    for ax, ep, title in ((axes[0], "acceptable", "Acceptable (usable) replies"), (axes[1], "defect_free", "Defect-free replies")):
        for g in COLORS:
            pts = [p for p in fd["p10_generation"] if p["generation"] == g]
            ax.scatter([p["total_cost"] for p in pts], [100 * p[ep] for p in pts], color=COLORS[g], label=g, s=46, zorder=3)
            for p in pts:
                ax.annotate(p["label"], (p["total_cost"], 100 * p[ep]), fontsize=7, xytext=(4, 3), textcoords="offset points")
        ax.set_xlabel("Total cost per email (CHF, base cost model)")
        ax.set_ylabel(f"{title} (%)")
        ax.set_title(title)
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=8, loc="lower left")
    fig.suptitle("Model generation vs structure: quality against total cost (natural test emails; exploratory analysis)", fontsize=10)
    fig.tight_layout()
    paths["p10_generation"] = out_dir / "p10_generation.png"
    fig.savefig(paths["p10_generation"], dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(1, 4, figsize=(13, 3.8))
    names = {"acceptable": "Acceptable (%)", "defect_free": "Defect-free (%)", "qi": "Quality index", "jis": "JIS (%)"}
    for ax, ep in zip(axes, QUALITY):
        k = 100 if ep in ("acceptable", "defect_free", "jis") else 1
        ys = [k * r[ep][0] for r in fd["p10_within_gpt6"]]
        err = [[k * (r[ep][0] - r[ep][1]) for r in fd["p10_within_gpt6"]], [k * (r[ep][2] - r[ep][0]) for r in fd["p10_within_gpt6"]]]
        cols = ["#17becf", "#1f77b4", "#2ca02c", "#d62728"]
        ax.bar(range(len(ys)), ys, yerr=err, color=cols, capsize=3)
        ax.set_xticks(range(len(ys)))
        ax.set_xticklabels([r["label"] for r in fd["p10_within_gpt6"]], rotation=30, ha="right", fontsize=8)
        ax.set_title(names[ep], fontsize=9)
        ax.grid(axis="y", alpha=0.3)
    fig.suptitle("Within the GPT-6 generation, with 95% intervals (natural test emails; exploratory analysis)", fontsize=10)
    fig.tight_layout()
    paths["p10_within_gpt6"] = out_dir / "p10_within_gpt6.png"
    fig.savefig(paths["p10_within_gpt6"], dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4))
    rows = fd["p10_tokens"]
    lab = [r["label"] for r in rows]
    xs = np.arange(len(rows))
    axes[0].bar(xs, [r["visible_out"] for r in rows], color="#4c72b0", label="visible output")
    axes[0].bar(xs, [r["reasoning"] for r in rows], bottom=[r["visible_out"] for r in rows], color="#dd8452", label="reasoning")
    axes[0].set_title("Output tokens per reply", fontsize=9)
    axes[1].bar(xs, [r["cached_in"] for r in rows], color="#55a868", label="cached input")
    axes[1].bar(xs, [r["uncached_in"] for r in rows], bottom=[r["cached_in"] for r in rows], color="#c44e52", label="uncached input")
    axes[1].set_title("Input tokens per reply", fontsize=9)
    for ax in axes:
        ax.set_xticks(xs)
        ax.set_xticklabels(lab, rotation=40, ha="right", fontsize=7)
        ax.legend(fontsize=8)
        ax.grid(axis="y", alpha=0.3)
    fig.suptitle("Tokens per reply by configuration, reasoning shown apart (natural test emails; exploratory analysis)", fontsize=10)
    fig.tight_layout()
    paths["p10_tokens"] = out_dir / "p10_tokens.png"
    fig.savefig(paths["p10_tokens"], dpi=150)
    plt.close(fig)
    return paths


def figure_hashes(fd: dict) -> dict:
    return {k: config.sha256_text(config.canonical_json(v)) for k, v in fd.items()}
