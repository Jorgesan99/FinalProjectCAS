"""Phase 8 - Analysis and business implications.

Steps: automatic sending (thresholds per query type chosen on dev data, then applied to the test emails)
-> cost model (API cost, review and correction time, sensitivity over the assumption ranges, fixed costs
amortised per 1,000 emails, the break-even layer size for routing) -> hypothesis verdicts (the rules of the
analysis plan applied to `results/phase07/stats.json`) -> the three levels of company knowledge -> value
classes by query type, situation and tag -> persistent errors and document gaps -> architecture diagrams
of the orchestrator and of information control (Graphviz, matplotlib as the fallback) -> the tables given
to the utility model -> findings drafted by the utility model, with a numeric check against those tables
and at most two regenerations of the sections with untraceable numbers -> results.sqlite -> summary ->
validation tests -> memoria section 10 -> gate.

Every number comes from the Phase 7 results, the analysis plan and the cost-model assumptions; the
findings text is the only model-written part, and every number in it must match a table value.
"""
from __future__ import annotations

import io
import json
import math
import re
import shutil
from functools import lru_cache

import numpy as np
import pandas as pd

from src import config
from src.io_safe import copy_in, overwrite_in_place, read_json, read_jsonl, run_in_scratch, scratch_dir, write_json
from src.llm import make_request
from src.phases import phase02 as p2
from src.phases import phase07 as p7
from src.phases.batching import batch_task, load_results, work_dir
from src.phases.common import memoria_step, record_decisions, results_dir, run_pytest, tests_step, write_manifest
from src.prompts import render
from src.report import numcheck
from src.runner import Context, Step

PHASE = 8
AN = ("report", "analysis")
FIG = ("report", "figures")
SMALL = ["4.1m", "5.4m", "6L"]
QTYPES = ["procedure_policy", "technical", "general_info"]
SITUATION_GROUPS = ["none", "urgent", "other_department", "aggressive_tone"]
CLASSES = ["harmful", "benefits", "not_worth_its_cost", "limited"]
SECTIONS = [
    ("hypothesis", "Hypothesis and verdicts",
     "the overall verdict on the hypothesis and the verdict of every confirmatory test (H1 per small model, H2 per small "
     "model, H3, H4, H5, H6) with its robustness label; the model-power gap and the gap closure; H1 for F-6L and H7 as "
     "secondary results"),
    ("knowledge_levels", "Three levels of company knowledge",
     "the step from no company knowledge (D0-6L) to the technical document (D-6L) and from the document to the "
     "architecture (A-6L with the final layer), on every endpoint and JIS; descriptive"),
    ("value", "Where the architecture adds value",
     "the value classes of the architecture effect by query type and situation (primary) and by tag (exploratory), "
     "with the class rule"),
    ("persistent_errors", "Persistent errors and document gaps",
     "the error categories and unsupported values that persist across configurations and layer versions, their likely "
     "causes from the attribution of the revision loop, and the document gaps"),
    ("consistency", "Consistency",
     "run-to-run consistency over repeated generations (H6) and cross-email consistency"),
    ("reliability_cost", "Reliability and cost trade-offs",
     "the reliability of the automated reviewer on test; the cost model with review and correction time, its "
     "sensitivity over the assumption ranges, the fixed costs and the break-even layer size for routing"),
    ("automatic_sending", "Automatic sending",
     "automatic sending for A-6L: the thresholds per query type chosen on dev data, the coverage and the rates on the "
     "test emails, and the exploratory variant on acceptable"),
]
DESIGN_SECTIONS = [("orchestrator", "Orchestrator with several knowledge sources (design)"),
                   ("information_control", "Information control based on the sender (design)")]


def A(*parts: str):
    p = config.path(*AN, *parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def R(name: str):
    return results_dir(PHASE) / name


def W(name: str):
    return work_dir(PHASE) / name


def write_csv(df: pd.DataFrame, p) -> None:
    overwrite_in_place(p, df.to_csv(index=False, lineterminator="\n"))


def clean(v):
    if isinstance(v, (np.floating,)):
        v = float(v)
    if isinstance(v, (np.integer,)):
        v = int(v)
    if isinstance(v, (np.bool_,)):
        v = bool(v)
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def records(df: pd.DataFrame) -> list[dict]:
    return [{k: clean(v) for k, v in r.items()} for r in df.to_dict("records")]


# ------------------------------------------------------------------------------------------
# Inputs: the analysis plan, the Phase 7 results and the configuration
# ------------------------------------------------------------------------------------------


def AP() -> dict:
    return p7.AP()


@lru_cache(maxsize=1)
def ACFG() -> dict:
    return config.experiments_cfg()["analysis"]


def primary() -> str:
    return AP()["endpoints"]["primary"]


def margin() -> float:
    return float(AP()["endpoints"]["margin"])


def alpha() -> float:
    return float(AP()["confirmatory_family"]["alpha"])


def final_version() -> str:
    return AP()["layer"]["final_version"]


def final_run(cfg: str) -> str:
    return f"{cfg}/{final_version()}"


def stats() -> dict:
    return read_json(config.path("results", "phase07", "stats.json"))


def metrics() -> pd.DataFrame:
    return pd.read_csv(config.path("results", "phase07", "metrics_by_config.csv"))


def nat_metrics() -> dict:
    m = metrics()
    return {r["run_name"]: r for r in records(m[m["split"] == "test"])}


def cost_params() -> dict:
    """The pre-registered cost-model assumptions (analysis plan, equal to `cost_model.yaml`) with the exchange rate of
    `experiments.yaml` (`analysis.exchange_rate`)."""
    plan = AP()["cost_model"]
    cm = config.load_yaml("cost_model.yaml")
    out = {}
    for k in ("review_minutes", "correction_minutes", "hourly_rate_chf"):
        if plan[k] != cm[k]:
            raise ValueError(f"cost_model.yaml differs from the analysis plan for {k}")
        out[k] = {"default": float(plan[k]["default"]), "range": [float(x) for x in plan[k]["range"]]}
    fx = ACFG()["exchange_rate"]
    out["chf_per_usd"] = float(fx["chf_per_usd"])
    out["usd_per_chf"] = float(fx["usd_per_chf"])
    out["exchange_rate_date"] = str(fx["date"])
    out["exchange_rate_source"] = str(fx["source"])
    out["amortised_per"] = int(plan.get("fixed_costs_amortised_per") or cm["fixed_costs_amortised_per"])
    return out


# ------------------------------------------------------------------------------------------
# 1. Automatic sending (A-6L): thresholds on dev data, applied to the test emails
# ------------------------------------------------------------------------------------------


def wilson_lb(k: int, n: int, z: float) -> float:
    if n == 0:
        return 0.0
    p = k / n
    den = 1 + z * z / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return float((centre - half) / den)


def grid() -> list[float]:
    step = float(ACFG()["auto_send"]["threshold_grid_step"])
    n = int(round(1 / step))
    return [round(i * step, 4) for i in range(n + 1)]


def _lst(x) -> list:
    if x is None:
        return []
    if isinstance(x, str):
        try:
            return list(json.loads(x))
        except ValueError:
            return [x]
    return list(x)


def checks_ok(rc: pd.DataFrame) -> dict:
    """Every deterministic check counted in JIS and every format check passed (conventions excluded)."""
    r = rc[(rc["in_jis"].astype(bool)) | (rc["type"] == "format")]
    return r.groupby("key")["passed"].apply(lambda s: bool(np.all(s.astype(bool)))).to_dict()


def _signal_frame(resp: pd.DataFrame, rev: pd.DataFrame, rc: pd.DataFrame, conf: dict) -> pd.DataFrame:
    ok = checks_ok(rc)
    rv = rev.set_index("key")
    rows = []
    for r in resp.to_dict("records"):
        k = r["key"]
        se = bool(r.get("system_error"))
        rows.append({"key": k, "split": r["split"], "conf": float(conf.get(k, 0.0)),
                     "escalation": bool(r.get("needs_escalation")) if not se else True,
                     "checks_ok": bool(ok.get(k, True)) and not se, "system_error": se,
                     "defect_free": bool(rv.loc[k, "defect_free"]) if k in rv.index and not se else False,
                     "acceptable": bool(rv.loc[k, "acceptable"]) if k in rv.index and not se else False})
    return pd.DataFrame(rows)


def _dev_dirs(v: str) -> tuple:
    if v == "v1":
        return (config.path("results", "phase04", "dev", "A-6L", "v1"), config.path("results", "phase05", "dev", "A-6L", "v1"))
    d = config.path("results", "phase06", "dev", "A-6L", v)
    return d, d


@lru_cache(maxsize=1)
def dev_frame() -> pd.DataFrame:
    """Natural dev emails of A-6L with the final layer: routing confidence, escalation flag, checks and endpoints."""
    v = final_version()
    rd, vd = _dev_dirs(v)
    resp = pd.read_parquet(rd / "responses.parquet")
    resp = resp[(resp["split"] == "dev") & (resp["sample_index"].astype(int) == 0)]
    rev = pd.read_parquet(vd / "reviews.parquet")
    rc = pd.read_parquet(vd / "rule_checks.parquet")
    pred = pd.read_parquet(config.path("results", "phase03", "dev_pred_6L.parquet"))
    tc = {r.key: json.loads(r.tag_conf_json) for r in pred.itertuples()}
    conf = {}
    for r in resp.to_dict("records"):
        tags = _lst(r.get("routed_tags"))
        conf[r["key"]] = max([float(tc.get(r["key"], {}).get(t, 0.0)) for t in tags], default=0.0)
    f = _signal_frame(resp, rev, rc, conf)
    dev = pd.read_parquet(config.path("data", "processed", "dev.parquet"))
    qt = {r.ticket_id: p7.query_type(list(r.tags_gold)) for r in dev.itertuples()}
    f["query_type"] = f["key"].map(qt)
    return f


@lru_cache(maxsize=1)
def test_frame() -> pd.DataFrame:
    """Test emails (natural and stress) of A-6L with the final layer."""
    name = final_run(ACFG()["auto_send"]["config"])
    resp, rev, rc = (p7.read_run(name, k) for k in ("responses", "reviews", "rule_checks"))
    resp = resp[resp["sample_index"].astype(int) == 0]
    rt = read_json(config.path(p7.routing_path(ACFG()["auto_send"]["config"])))["emails"]
    conf = {k: max([float(c) for c in (e.get("tag_conf") or {}).values()], default=0.0) for k, e in rt.items()}
    f = _signal_frame(resp, rev, rc, conf)
    em = p7.emails_df().set_index("key")
    f["query_type"] = f["key"].map(em["query_type"])
    return f


def choose_thresholds(dev: pd.DataFrame, endpoint: str) -> dict:
    """Per query type, the lowest grid threshold at which the Wilson lower bound of the endpoint rate among the
    emails that would be sent reaches the target; None when no threshold reaches it (never sent)."""
    if set(dev["split"]) - {"dev"}:
        raise ValueError("thresholds are chosen on natural dev emails only")
    tgt, z = float(ACFG()["auto_send"]["wilson_target"]), float(ACFG()["auto_send"]["wilson_z"])
    out = {}
    for qt in QTYPES:
        d = dev[dev["query_type"] == qt]
        base = d[(~d["escalation"]) & d["checks_ok"]]
        curve, chosen = [], None
        for t in grid():
            s = base[base["conf"] >= t]
            k, n = int(s[endpoint].sum()), int(len(s))
            lb = wilson_lb(k, n, z)
            curve.append({"threshold": t, "n": n, "k": k, "rate": (k / n) if n else None, "wilson_lb": lb})
            if chosen is None and n > 0 and lb >= tgt:
                chosen = t
        best = max(curve, key=lambda c: (c["wilson_lb"], -c["threshold"]))
        out[qt] = {"threshold": chosen, "dev_emails": int(len(d)), "curve": curve, "best_wilson_lb": best["wilson_lb"],
                   "best_threshold": best["threshold"]}
    return out


def apply_thresholds(f: pd.DataFrame, thr: dict) -> pd.Series:
    t = f["query_type"].map(lambda q: thr.get(q, {}).get("threshold"))
    return pd.Series([(tt is not None and not math.isnan(float(tt)) and c >= float(tt) and not e and ok)
                      for tt, c, e, ok in zip(t, f["conf"], f["escalation"], f["checks_ok"])], index=f.index)


def auto_send_rows(dev: pd.DataFrame, test: pd.DataFrame, endpoint: str, label: str) -> tuple[list[dict], dict, pd.Series]:
    thr = choose_thresholds(dev, endpoint)
    sent = apply_thresholds(test, thr)
    dsent = apply_thresholds(dev, thr)
    rows = []
    for qt in QTYPES + ["all"]:
        mt = (test["split"] == "test") & ((test["query_type"] == qt) if qt != "all" else True)
        md = (dev["query_type"] == qt) if qt != "all" else pd.Series(True, index=dev.index)
        st, sd = test[mt & sent], dev[md & dsent]
        n_t = int(mt.sum())
        rows.append({"rule": label, "endpoint": endpoint, "query_type": qt,
                     "threshold": thr[qt]["threshold"] if qt != "all" else None,
                     "dev_emails": int(md.sum()), "dev_sent": int(len(sd)),
                     "dev_rate_sent": float(sd[endpoint].mean()) if len(sd) else None,
                     "dev_wilson_lb": wilson_lb(int(sd[endpoint].sum()), int(len(sd)), float(ACFG()["auto_send"]["wilson_z"])) if len(sd) else None,
                     "test_emails": n_t, "test_sent": int(len(st)), "test_coverage": (len(st) / n_t) if n_t else None,
                     "test_rate_sent_primary": float(st[primary()].mean()) if len(st) else None,
                     "test_rate_sent_acceptable": float(st["acceptable"].mean()) if len(st) else None,
                     "test_rate_all_primary": float(test[mt][primary()].mean()) if n_t else None})
    return rows, thr, sent


def step_auto_send(ctx: Context) -> dict:
    dev, test = dev_frame(), test_frame()
    rows, thr, sent = auto_send_rows(dev, test, primary(), "pre-registered")
    ex = ACFG()["auto_send"]["exploratory_endpoint"]
    rows_x, thr_x, sent_x = auto_send_rows(dev, test, ex, "exploratory")
    write_csv(pd.DataFrame(rows + rows_x), A("auto_send.csv"))
    flags = pd.DataFrame({"key": test["key"], "split": test["split"], "query_type": test["query_type"], "conf": test["conf"],
                          "sent": sent.astype(bool), "sent_exploratory": sent_x.astype(bool)})
    write_json(R("auto_send.json"), {"config": ACFG()["auto_send"]["config"], "layer": final_version(), "endpoint": primary(),
                                     "exploratory_endpoint": ex, "grid": grid(),
                                     "wilson_target": float(ACFG()["auto_send"]["wilson_target"]),
                                     "thresholds": {k: {kk: vv for kk, vv in v.items()} for k, v in thr.items()},
                                     "thresholds_exploratory": thr_x,
                                     "dev_keys": sorted(dev["key"]), "flags": records(flags)})
    allr = next(r for r in rows if r["query_type"] == "all")
    return {"thresholds": {q: thr[q]["threshold"] for q in QTYPES}, "coverage": allr["test_coverage"],
            "thresholds_exploratory": {q: thr_x[q]["threshold"] for q in QTYPES}}


def auto_flags() -> dict:
    d = read_json(R("auto_send.json"))
    return {r["key"]: r for r in d["flags"]}


def auto_share(run_name: str, keys: list[str] | None = None, exploratory: bool = False) -> float:
    """Share of the emails sent automatically: only the scope configuration with the final layer sends."""
    if run_name != final_run(ACFG()["auto_send"]["config"]):
        return 0.0
    fl = auto_flags()
    ks = keys if keys is not None else [k for k, v in fl.items() if v["split"] == "test"]
    if not ks:
        return 0.0
    col = "sent_exploratory" if exploratory else "sent"
    return float(np.mean([bool(fl[k][col]) for k in ks if k in fl]))


# ------------------------------------------------------------------------------------------
# 2. Cost model
# ------------------------------------------------------------------------------------------

PARAMS = ("review_minutes", "correction_minutes", "hourly_rate_chf")


def email_cost(api_usd: float, acceptable: float, auto: float, p: dict, chf_per_usd: float) -> dict:
    api = api_usd * chf_per_usd
    review = (1.0 - auto) * p["review_minutes"] / 60.0 * p["hourly_rate_chf"]
    corr = (1.0 - acceptable) * p["correction_minutes"] / 60.0 * p["hourly_rate_chf"]
    return {"api_chf": api, "review_chf": review, "correction_chf": corr, "total_chf": api + review + corr}


def scenarios(cp: dict) -> list[tuple[str, str | None, dict]]:
    base = {k: cp[k]["default"] for k in PARAMS}
    out = [("base", None, dict(base))]
    for k in PARAMS:
        lo, hi = cp[k]["range"]
        out.append((f"{k}_low", k, {**base, k: lo}))
        out.append((f"{k}_high", k, {**base, k: hi}))
    out.append(("all_low", None, {k: cp[k]["range"][0] for k in PARAMS}))
    out.append(("all_high", None, {k: cp[k]["range"][1] for k in PARAMS}))
    return out


def fixed_costs() -> dict:
    """One-off API spend by category (USD from the call log, converted to CHF) and the amount per email when
    amortised over the configured number of emails, per configuration family."""
    cats = ACFG()["fixed_costs"]
    cp = cost_params()
    usd = {c: 0.0 for c in cats}
    for r in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if r.get("cache_hit"):
            continue
        rid = str(r.get("run_id", ""))
        m = re.match(r"p(\d+)-", rid)
        if not m:
            continue
        ph, pv = int(m.group(1)), str(r.get("prompt_version", ""))
        for c, specs in cats.items():
            for s in (specs if isinstance(specs, list) else [specs]):
                if int(s["phase"]) == ph and any(x == "*" or pv.startswith(x) for x in s["prompts"]):
                    usd[c] += float(r.get("cost_usd") or 0)
                    break
            else:
                continue
            break
    chf = {c: v * cp["chf_per_usd"] for c, v in usd.items()}
    fam = {}
    for f, cs in ACFG()["fixed_costs_by_family"].items():
        tot = sum(chf[c] for c in cs)
        fam[f] = {"categories": list(cs), "total_chf": tot, "per_email_chf": tot / cp["amortised_per"]}
    return {"usd": usd, "chf": chf, "families": fam, "amortised_per": cp["amortised_per"]}


def family_of(cfg: str) -> str:
    return "D0" if cfg.startswith("D0") else cfg.split("-")[0]


def break_even() -> dict:
    """The layer size (delivered tokens) above which routing (A) becomes cheaper than sending the whole layer (F),
    from the measured tokens of D-6L, A-6L and F-6L with the final layer, the prices of the model, the cached
    shares and the classification cost of A."""
    nm = nat_metrics()
    d, a, f = nm["D-6L/none"], nm[final_run("A-6L")], nm[final_run("F-6L")]
    model = str(a["model"])
    from src.llm import _price_entry

    pr = _price_entry(p7.prices(), model)
    p_in, p_c, p_out = (float(pr[k]) / 1e6 for k in ("input", "cached_input", "output"))
    s = p7.common_share()
    rt = read_json(config.path(p7.routing_path("A-6L")))["emails"]
    nat = set(p7.natural_keys())
    cls_common = float(np.mean([e["classification_cost_common_usd"] for k, e in rt.items() if k in nat]))
    cls_actual = float(np.mean([e["classification_cost_usd"] for k, e in rt.items() if k in nat]))
    dF, dA = f["tokens_in_mean"] - d["tokens_in_mean"], a["tokens_in_mean"] - d["tokens_in_mean"]
    rho = dA / dF
    dout = (a["tokens_out_mean"] - f["tokens_out_mean"]) * p_out
    p_common = (1 - s) * p_in + s * p_c
    sF = (f["tokens_cached_mean"] - d["tokens_cached_mean"]) / dF
    sA = (a["tokens_cached_mean"] - d["tokens_cached_mean"]) / dA if dA else 0.0
    sF, sA = min(max(sF, 0.0), 1.0), min(max(sA, 0.0), 1.0)
    pF, pA = (1 - sF) * p_in + sF * p_c, (1 - sA) * p_in + sA * p_c

    def solve(num: float, den: float):
        if den <= 0:
            return None, "routing never becomes cheaper"
        if num <= 0:
            return 0.0, "routing is cheaper at every layer size"
        return num / den, "routing becomes cheaper above this size"

    lc, nc = solve(cls_common + dout, (1 - rho) * p_common)
    lm, nmsg = solve(cls_actual + dout, pF - rho * pA)
    vers = read_json(config.path("results", "phase06", "summary.json"))["versions"]
    layer_tokens = int(next(v["tokens"] for v in vers if v["version"] == final_version()))
    return {"model": model, "prices_per_million": {"input": p_in * 1e6, "cached_input": p_c * 1e6, "output": p_out * 1e6},
            "common_cached_share": s, "delivered_layer_tokens_F": dF, "delivered_layer_tokens_A": dA, "routed_share": rho,
            "layer_tokens_final": layer_tokens,
            "classification_usd_common": cls_common, "classification_usd_actual": cls_actual,
            "output_difference_usd": dout, "cached_share_layer_F": sF, "cached_share_layer_A": sA,
            "break_even_tokens_common": lc, "break_even_common_note": nc,
            "break_even_ratio_common": (lc / dF) if lc is not None else None,
            "break_even_tokens_measured": lm, "break_even_measured_note": nmsg,
            "break_even_ratio_measured": (lm / dF) if lm is not None else None}


def cost_rows() -> list[dict]:
    cp = cost_params()
    fx = fixed_costs()
    nm = nat_metrics()
    rows = []
    for name in p7.run_names():
        m = nm[name]
        auto = auto_share(name)
        for sc, param, p in scenarios(cp):
            c = email_cost(float(m["cost_common_per_email"]), float(m["acceptable"]), auto, p, cp["chf_per_usd"])
            fixed = fx["families"][family_of(m["config_id"])]["per_email_chf"]
            rows.append({"run_name": name, "config_id": m["config_id"], "layer_version": m["layer_version"], "scenario": sc,
                         "param": param, "review_minutes": p["review_minutes"], "correction_minutes": p["correction_minutes"],
                         "hourly_rate_chf": p["hourly_rate_chf"], "api_usd": float(m["cost_common_per_email"]),
                         "acceptable": float(m["acceptable"]), "auto_share": auto, **c,
                         "cost_per_acceptable_chf": c["total_chf"],
                         "api_per_acceptable_chf": (c["api_chf"] / float(m["acceptable"])) if m["acceptable"] else None,
                         "fixed_per_email_chf": fixed, "total_with_fixed_chf": c["total_chf"] + fixed})
        ex = auto_share(name, exploratory=True)
        if name == final_run(ACFG()["auto_send"]["config"]):
            p = {k: cp[k]["default"] for k in PARAMS}
            c = email_cost(float(m["cost_common_per_email"]), float(m["acceptable"]), ex, p, cp["chf_per_usd"])
            fixed = fx["families"][family_of(m["config_id"])]["per_email_chf"]
            rows.append({"run_name": name, "config_id": m["config_id"], "layer_version": m["layer_version"],
                         "scenario": "auto_send_exploratory", "param": "auto_share", **p, "api_usd": float(m["cost_common_per_email"]),
                         "acceptable": float(m["acceptable"]), "auto_share": ex, **c, "cost_per_acceptable_chf": c["total_chf"],
                         "api_per_acceptable_chf": (c["api_chf"] / float(m["acceptable"])) if m["acceptable"] else None,
                         "fixed_per_email_chf": fixed, "total_with_fixed_chf": c["total_chf"] + fixed})
    df = pd.DataFrame(rows)
    df["rank"] = df.groupby("scenario")["total_chf"].rank(method="min").astype(int)
    return records(df)


def step_cost_model(ctx: Context) -> dict:
    rows = cost_rows()
    write_csv(pd.DataFrame(rows), A("cost_model_results.csv"))
    df = pd.DataFrame(rows)
    sens = []
    for sc, g in df.groupby("scenario", sort=False):
        b = g.sort_values(["total_chf", "run_name"]).iloc[0]
        sens.append({"scenario": sc, "cheapest_run": b["run_name"], "cheapest_total_chf": float(b["total_chf"])})
    rng = []
    for name, g in df[df["scenario"] != "auto_send_exploratory"].groupby("run_name", sort=False):
        rng.append({"run_name": name, "base_total_chf": float(g[g["scenario"] == "base"]["total_chf"].iloc[0]),
                    "min_total_chf": float(g["total_chf"].min()), "max_total_chf": float(g["total_chf"].max()),
                    "base_rank": int(g[g["scenario"] == "base"]["rank"].iloc[0]),
                    "best_rank": int(g["rank"].min()), "worst_rank": int(g["rank"].max())})
    out = {"params": cost_params(), "fixed": fixed_costs(), "break_even": break_even(), "sensitivity": sens, "ranges": rng}
    write_json(R("cost_model.json"), out)
    base = df[df["scenario"] == "base"].sort_values("total_chf")
    return {"cheapest": base.iloc[0]["run_name"], "break_even_tokens": out["break_even"]["break_even_tokens_common"]}


def base_costs() -> dict:
    df = pd.read_csv(A("cost_model_results.csv"))
    b = df[df["scenario"] == "base"]
    return dict(zip(b["run_name"], b["cost_per_acceptable_chf"].astype(float)))


# ------------------------------------------------------------------------------------------
# 3. Hypothesis verdicts
# ------------------------------------------------------------------------------------------

DIRECTION = {"H2": 1, "H3": 1, "H4": 1, "H5": 1, "H6": -1}


def compute_verdicts(st: dict, costs: dict) -> dict:
    fam = {r["id"]: r for r in st["family"]}
    mg, a = float(st["margin"]), float(st["alpha"])
    out = {"primary": st["primary"], "margin": mg, "alpha": a, "h1": {}, "tests": {}}
    strong = "D-6S/none"
    for m in SMALL:
        r = fam[f"H1-{m}"]
        g = st["gap"][m]
        passed = bool(r["p_holm"] < a)
        gap = bool(g["ci"][0] <= mg)
        ca, cs = costs.get(final_run(f"A-{m}")), costs.get(strong)
        cheaper = bool(ca is not None and cs is not None and ca < cs)
        if not passed:
            v, why = "not_supported", "the non-inferiority test fails after the Holm correction"
        elif not gap:
            v, why = "not_informative", "D-m alone is also non-inferior to D-6S (no model-power gap)"
        elif not cheaper:
            v, why = "not_supported", "the cost per acceptable response of A-m is not lower than that of D-6S"
        else:
            v, why = "supported", "non-inferior after Holm, a model-power gap exists and A-m is cheaper per acceptable response"
        clo = g.get("closure") or {}
        out["h1"][m] = {"verdict": v, "reason": why, "test_passed": passed, "estimate": r["estimate"], "ci": r["ci"],
                        "p_holm": r["p_holm"], "gap_exists": gap, "gap": g["d_minus_strong"], "gap_ci": g["ci"],
                        "cost_a_chf": ca, "cost_strong_chf": cs, "cheaper": cheaper,
                        "gap_closure": clo.get("estimate"), "gap_closure_ci": clo.get("ci"), "robustness": r["robustness"]}
    for tid, r in fam.items():
        if tid.startswith("H1-"):
            continue
        h = r["hypothesis"]
        sig = bool(r["p_holm"] < a)
        est = r["spread"]["estimate"] if tid == "H5" else r["estimate"]
        want = DIRECTION[h]
        if not sig:
            v = "not_supported"
        elif (est > 0 and want > 0) or (est < 0 and want < 0):
            v = "supported"
        else:
            v = "opposite"
        out["tests"][tid] = {"hypothesis": h, "contrast": r["contrast"], "verdict": v, "significant": sig, "estimate": est,
                             "ci": r["spread"]["ci"] if tid == "H5" else r["ci"], "p": r["p"], "p_holm": r["p_holm"],
                             "result": r["result"], "robustness": r["robustness"]}
    sec = st["secondary"]
    f = sec["H1_F6L"]
    out["secondary"] = {
        "H1_F6L": {"estimate": f["estimate"], "ci": f["ci"], "p_noninferiority": f["p_noninferiority"],
                   "noninferior": bool(f["p_noninferiority"] < a)},
        "H7": {"estimable": bool(sec["H7_gee"].get("estimable")), "p": sec["H7_gee"].get("p"),
               "significant": bool(sec["H7_gee"].get("estimable") and sec["H7_gee"].get("p") is not None and sec["H7_gee"]["p"] < a)}}
    h1_any = any(v["verdict"] == "supported" for v in out["h1"].values())
    h2_any = any(v["verdict"] == "supported" for k, v in out["tests"].items() if k.startswith("H2-"))
    h5 = out["tests"].get("H5", {}).get("verdict") == "supported"
    h6 = out["tests"].get("H6", {}).get("verdict") == "supported"
    if h1_any and (h5 or h6):
        overall = "supported"
    elif h1_any or h2_any or h6:
        overall = "partly_supported"
    else:
        overall = "not_supported"
    used = [r for k, r in fam.items() if k.startswith(("H1-", "H2-")) or k in ("H5", "H6")]
    rob = "judge-dependent" if any(r["robustness"] == "judge-dependent" for r in used) else "robust"
    out["overall"] = {"verdict": overall, "robustness": rob, "h1_supported_any": h1_any, "h2_supported_any": h2_any,
                      "h5_supported": h5, "h6_supported": h6}
    return out


def step_verdicts(ctx: Context) -> dict:
    v = compute_verdicts(stats(), base_costs())
    write_json(A("verdicts.json"), v)
    return {"overall": v["overall"]["verdict"], "h1": {m: x["verdict"] for m, x in v["h1"].items()}}


# ------------------------------------------------------------------------------------------
# 4. Three levels of company knowledge (descriptive)
# ------------------------------------------------------------------------------------------

LEVELS = [("no company knowledge", "D0-6L/none"), ("technical document", "D-6L/none"), ("architecture", None)]
STEPS = [("document vs no knowledge", "D-6L/none", "D0-6L/none"), ("architecture 6L", None, "D-6L/none"),
         ("architecture vs no knowledge", None, "D0-6L/none")]
LEVEL_EPS = ["acceptable", "defect_free", "qi", "jis"]


def knowledge_levels() -> dict:
    nm = nat_metrics()
    levels = []
    for label, run in LEVELS:
        run = run or final_run("A-6L")
        m = nm[run]
        levels.append({"level": label, "run_name": run, **{ep: m[ep] for ep in LEVEL_EPS},
                       "cost_common_per_email_usd": m["cost_common_per_email"]})
    sec = stats()["secondary"]["contrasts"]
    steps = []
    for label, a, b in STEPS:
        a = a or final_run("A-6L")
        for ep in LEVEL_EPS:
            c = next(x for x in sec if x["a"] == a and x["b"] == b and x["endpoint"] == ep and x["split"] == "test")
            steps.append({"step": label, "a": a, "b": b, "endpoint": ep, "estimate": c["estimate"], "ci_low": c["ci"][0],
                          "ci_high": c["ci"][1], "p": c["p"], "method": c["method"]})
    return {"levels": levels, "steps": steps}


def step_levels(ctx: Context) -> dict:
    k = knowledge_levels()
    write_json(R("knowledge_levels.json"), k)
    write_csv(pd.DataFrame(k["steps"]), A("knowledge_levels.csv"))
    return {"levels": len(k["levels"]), "steps": len(k["steps"])}


# ------------------------------------------------------------------------------------------
# 5. Value classes
# ------------------------------------------------------------------------------------------


def value_class(effect: float, lo: float, hi: float, cost_a, cost_d) -> str:
    if hi < 0:
        return "harmful"
    if effect >= 0.10 and lo > 0:
        return "benefits"
    if effect < 0.05 and cost_a is not None and cost_d is not None and cost_a > cost_d:
        return "not_worth_its_cost"
    return "limited"


def group_keys() -> dict:
    em = p7.emails_df().set_index("key")
    nat = p7.natural_keys()
    out = {}
    for qt in QTYPES:
        out[("query_type", qt, "test")] = [k for k in nat if em.loc[k, "query_type"] == qt]
    for s in ["none", "urgent", "other_department"]:
        out[("situation", s, "test")] = [k for k in nat if em.loc[k, "situation"] == s]
    em2 = p7.emails_df()
    out[("situation", "aggressive_tone", "test_stress")] = list(em2.loc[em2["split"] == "test_stress", "key"])
    from src.phases import phase03 as p3

    for tg in p3.tag_ids():
        out[("tag", tg, "test")] = [k for k in nat if tg in em.loc[k, "tags_gold"]]
    return out


@lru_cache(maxsize=1)
def main_table() -> pd.DataFrame:
    return p7.main_table()


def group_cost(run_name: str, ks: list[str], split: str) -> float | None:
    cp = cost_params()
    t = main_table()
    d = t[(t["run_name"] == run_name) & (t["split"] == split) & t["key"].isin(ks)]
    if not len(d):
        return None
    p = {k: cp[k]["default"] for k in PARAMS}
    c = email_cost(float(d["total_cost_common_usd"].mean()), float(d["acceptable"].mean()), auto_share(run_name, list(d["key"])),
                   p, cp["chf_per_usd"])
    return c["total_chf"]


def value_rows() -> list[dict]:
    gk = group_keys()
    out = []
    for e in stats()["effects_by_group"]:
        ks = gk[(e["group_kind"], e["group"], e["split"])]
        if e["model"] == "pooled":
            ca = [group_cost(final_run(f"A-{m}"), ks, e["split"]) for m in SMALL]
            cd = [group_cost(f"D-{m}/none", ks, e["split"]) for m in SMALL]
            cost_a = float(np.mean(ca)) if all(x is not None for x in ca) else None
            cost_d = float(np.mean(cd)) if all(x is not None for x in cd) else None
        else:
            cost_a = group_cost(final_run(f"A-{e['model']}"), ks, e["split"])
            cost_d = group_cost(f"D-{e['model']}/none", ks, e["split"])
        cls = value_class(float(e["effect"]), float(e["ci_low"]), float(e["ci_high"]), cost_a, cost_d)
        out.append({"group_kind": e["group_kind"], "group": e["group"], "split": e["split"], "model": e["model"],
                    "n": e["n"], "rate_a": e["rate_a"], "rate_d": e["rate_d"], "effect": e["effect"], "ci_low": e["ci_low"],
                    "ci_high": e["ci_high"], "cost_a_chf": cost_a, "cost_d_chf": cost_d, "value_class": cls,
                    "analysis": "primary" if e["group_kind"] in ("query_type", "situation") else "exploratory"})
    return out


def step_value_classes(ctx: Context) -> dict:
    rows = value_rows()
    write_csv(pd.DataFrame(rows), A("value_classes.csv"))
    pooled = [r for r in rows if r["model"] == "pooled"]
    return {c: sum(1 for r in pooled if r["value_class"] == c) for c in CLASSES}


# ------------------------------------------------------------------------------------------
# 6. Persistent errors and document gaps
# ------------------------------------------------------------------------------------------


def dev_versions() -> list[str]:
    s = read_json(config.path("results", "phase06", "summary.json"))
    return [v["version"] for v in s["versions"]]


def dev_error_rates() -> dict:
    out = {}
    for v in dev_versions():
        _, vd = _dev_dirs(v)
        f = vd / "reviews.parquet"
        if not f.exists():
            continue
        r = pd.read_parquet(f)
        r = r[r["split"] == "dev"]
        cats = [set(_lst(x)) for x in r["error_categories"]]
        from src.evaluate import reviewer as rv

        out[v] = {c: float(np.mean([c in s for s in cats])) if cats else 0.0 for c in rv.CATEGORIES}
    return out


def attribution_units() -> list[dict]:
    units = []
    for k in range(1, 10):
        p = config.path("results", "phase06", f"iteration_{k}", "error_units.json")
        if not p.exists():
            break
        e = read_json(config.path("results", "phase06", f"iteration_{k}", "errors.json"), {}) or {}
        if not e.get("active"):
            continue
        units += [{**u, "iteration": k} for u in read_json(p)["units"]]
    return units


def reviser_gaps() -> list[dict]:
    s = read_json(config.path("results", "phase06", "summary.json"))
    out = []
    for it in s["iterations"]:
        if not it.get("active"):
            continue
        k, a = it.get("iteration"), it.get("attempt_used", 0)
        res = load_results(6, f"it{k}_a{a}_reviser")
        p = p2.ok_parsed(res, "reviser") or {}
        for g in p.get("document_gaps", []):
            out.append({"iteration": k, "cluster_id": g["cluster_id"], "missing_information": g["missing_information"]})
    return out


def unsupported_values() -> list[dict]:
    cnt: dict[str, dict] = {}
    for name in p7.run_names():
        rc = p7.read_run(name, "rule_checks")
        rc = rc[(rc["type"] == "fact") & (~rc["passed"].astype(bool)) & (rc["split"] == "test")]
        for r in rc.itertuples():
            v = re.sub(r"\s+", " ", str(r.value).strip().lower())
            e = cnt.setdefault(v, {"value": v, "kind": str(r.value_kind), "runs": set(), "replies": 0})
            e["runs"].add(name)
            e["replies"] += 1
    rows = [{"value": e["value"], "kind": e["kind"], "runs": len(e["runs"]), "replies": e["replies"],
             "run_names": sorted(e["runs"])} for e in cnt.values()]
    return sorted(rows, key=lambda r: (-r["runs"], -r["replies"], r["value"]))


def persistent_rows() -> tuple[list[dict], dict]:
    from src.evaluate import reviewer as rv

    pe = ACFG()["persistent_errors"]
    mn = float(pe["min_rate"])
    nm = nat_metrics()
    know = [n for n in p7.run_names() if not n.startswith("D0-")]
    dev = dev_error_rates()
    units = attribution_units()
    rows = []
    for c in rv.CATEGORIES:
        tr = {n: float(nm[n][f"err_{c}"]) for n in know}
        us = [u for u in units if u["category"] == c]
        causes = {x: sum(1 for u in us if u["cause"] == x) for x in ("generation", "classification", "layer", "document")}
        sev = {x: sum(1 for u in us if u["severity"] == x) for x in ("critical", "major", "minor")}
        dv = {v: dev[v][c] for v in dev}
        persistent = bool(min(tr.values()) >= mn and (not dv or min(dv.values()) >= mn))
        rows.append({"kind": "error_category", "name": c, "persistent": persistent, "test_min_rate": min(tr.values()),
                     "test_max_rate": max(tr.values()), "test_mean_rate": float(np.mean(list(tr.values()))),
                     "rate_D0": float(nm["D0-6L/none"][f"err_{c}"]),
                     **{f"test_{n}": r for n, r in tr.items()}, **{f"dev_{v}": r for v, r in dv.items()},
                     "units": len(us), **{f"cause_{x}": n for x, n in causes.items()},
                     **{f"severity_{x}": n for x, n in sev.items()},
                     "likely_cause": max(causes, key=lambda x: (causes[x], x)) if us else None,
                     "runs": None, "replies": None})
    uv = unsupported_values()
    for r in uv[: int(pe["unsupported_top"])]:
        rows.append({"kind": "unsupported_value", "name": r["value"], "persistent": bool(r["runs"] >= int(pe["unsupported_min_runs"])),
                     "value_kind": r["kind"], "runs": r["runs"], "replies": r["replies"]})
    ur = {n: float(nm[n]["unsupported_rate"]) for n in p7.run_names()}
    gaps = {"units": [{"iteration": u["iteration"], "category": u["category"], "config_id": u["config_id"],
                       "key": u["key"], "evidence": u["evidence"]} for u in units if u["cause"] == "document"],
            "reviser": reviser_gaps()}
    extra = {"unsupported_rate": ur, "document_gaps": gaps, "unsupported_values_total": len(uv),
             "unsupported_values_persistent": sum(1 for r in uv if r["runs"] >= int(pe["unsupported_min_runs"])),
             "dev_versions": list(dev), "runs_with_knowledge": know, "min_rate": mn,
             "unsupported_min_runs": int(pe["unsupported_min_runs"])}
    return rows, extra


def step_persistent(ctx: Context) -> dict:
    rows, extra = persistent_rows()
    write_csv(pd.DataFrame(rows), A("persistent_errors.csv"))
    write_json(R("persistent_errors.json"), extra)
    return {"persistent": [r["name"] for r in rows if r["persistent"] and r["kind"] == "error_category"]}


# ------------------------------------------------------------------------------------------
# 7. Designs: the tested architecture, an orchestrator and information control (diagrams + text)
# ------------------------------------------------------------------------------------------

DOT_HEAD = ('digraph G {\n  graph [rankdir=LR, fontname="Helvetica", fontsize=11, nodesep=0.35, ranksep=0.45, '
            'pad=0.2, bgcolor="white"];\n  node [shape=box, style="rounded,filled", fillcolor="#EEF3F8", color="#1F3A5F", '
            'fontname="Helvetica", fontsize=10];\n  edge [color="#4A5B6E", fontname="Helvetica", fontsize=9];\n')

DIAGRAMS = {
    "system": {
        "title": "Architecture tested in the project",
        "nodes": [("email", "Customer email"), ("cls", "Classification\\n(topics and situations:\\nLLM classifier + baseline)"),
                  ("router", "Router\\n(sections of the\\npredicted topics and situations)"),
                  ("td", "Technical document\\n(every configuration)"), ("layer", "Structured response layer\\n(global items + sections)"),
                  ("prompt", "Prompt assembly\\n(base prompt, document,\\nglobal items, routed sections)"),
                  ("gen", "Generator\\n(small GPT model)"), ("checks", "Deterministic checks\\n(facts, handling, privacy)"),
                  ("review", "Automated reviewer\\n(Claude, document only)"), ("human", "Human review\\nor automatic sending"),
                  ("reply", "Reply to the customer"), ("rev", "Revision loop\\n(error attribution,\\nreviser agent)")],
        "edges": [("email", "cls"), ("cls", "router"), ("layer", "router"), ("router", "prompt"), ("td", "prompt"),
                  ("email", "prompt"), ("prompt", "gen"), ("gen", "checks"), ("gen", "review"), ("checks", "human"),
                  ("review", "human"), ("human", "reply"), ("review", "rev", "errors on dev"), ("rev", "layer", "new version")],
    },
    "orchestrator": {
        "title": "Orchestrator with several knowledge sources",
        "nodes": [("email", "Inbound email"), ("sender", "Sender identification\\n(CRM match, verification level)"),
                  ("cls", "Classification\\n(topics, situations, intent)"), ("orch", "Orchestrator\\n(plans the lookups)"),
                  ("crm", "Customer database\\n(read-only API)"), ("orders", "Booking and order\\ndatabase (read-only API)"),
                  ("kb", "Technical document and\\nstructured layer"), ("ext", "External APIs\\n(status page, shipping,\\npayment provider)"),
                  ("policy", "Context builder\\n(policy filter by sender level)"), ("gen", "Generator"),
                  ("checks", "Checks and reviewer"), ("decide", "Decision\\n(send, human review,\\nescalate)"),
                  ("dept", "Other department\\n(handover)"), ("log", "Audit log and\\nrevision loop")],
        "edges": [("email", "sender"), ("email", "cls"), ("sender", "orch"), ("cls", "orch"), ("orch", "crm"),
                  ("orch", "orders"), ("orch", "kb"), ("orch", "ext"), ("crm", "policy"), ("orders", "policy"),
                  ("kb", "policy"), ("ext", "policy"), ("policy", "gen"), ("gen", "checks"), ("checks", "decide"),
                  ("decide", "dept", "other department"), ("decide", "log")],
    },
    "information_control": {
        "title": "Information control based on the sender",
        "nodes": [("sender", "Sender"), ("verify", "Identity and verification\\n(address, account match,\\nverification step)"),
                  ("level", "Clearance level\\n(public, verified customer,\\naccount administrator, internal)"),
                  ("labels", "Data classification\\n(labels on layer items\\nand database fields)"),
                  ("policy", "Policy engine"), ("ctx", "Filtered context"), ("gen", "Generator"),
                  ("out", "Output checks\\n(no data above the level,\\nno credentials requested)"),
                  ("send", "Send"), ("redact", "Redact or ask\\nfor verification"), ("esc", "Escalate to a person"),
                  ("audit", "Audit log")],
        "edges": [("sender", "verify"), ("verify", "level"), ("level", "policy"), ("labels", "policy"), ("policy", "ctx"),
                  ("ctx", "gen"), ("gen", "out"), ("out", "send", "passes"), ("out", "redact", "data above level"),
                  ("out", "esc", "sensitive request"), ("policy", "audit"), ("out", "audit")],
    },
}


def dot_source(name: str) -> str:
    d = DIAGRAMS[name]
    lines = [DOT_HEAD, f'  labelloc="t"; label="{d["title"]}";\n']
    for nid, label in d["nodes"]:
        lines.append(f'  {nid} [label="{label}"];\n')
    for e in d["edges"]:
        lab = f' [label="{e[2]}"]' if len(e) > 2 else ""
        lines.append(f"  {e[0]} -> {e[1]}{lab};\n")
    lines.append("}\n")
    return "".join(lines)


def draw_matplotlib(name: str, out_png) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    d = DIAGRAMS[name]
    nodes = [n for n, _ in d["nodes"]]
    pos = {n: (i % 4, -(i // 4)) for i, n in enumerate(nodes)}
    fig, ax = plt.subplots(figsize=(12, 1.8 * (len(nodes) // 4 + 1)))
    for e in d["edges"]:
        (x0, y0), (x1, y1) = pos[e[0]], pos[e[1]]
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops={"arrowstyle": "->", "color": "#4A5B6E"})
    for n, label in d["nodes"]:
        x, y = pos[n]
        ax.text(x, y, label.replace("\\n", "\n"), ha="center", va="center", fontsize=8,
                bbox={"boxstyle": "round", "fc": "#EEF3F8", "ec": "#1F3A5F"})
    ax.set_title(d["title"])
    ax.axis("off")
    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)


def designs(v: dict) -> dict:
    """Design text of the theoretical sections; sentences that depend on the results follow rules on the verdicts."""
    h4 = v["tests"].get("H4", {})
    if h4.get("verdict") == "opposite":
        routing = ("In this project the whole structured layer without classification (F-6L) gave better replies than routing "
                   "(H4), and the break-even analysis of the cost model shows when routing would become cheaper. The orchestrator "
                   "therefore sends the whole knowledge layer while it is below that size, and routes by classification only "
                   "beyond it or when the sources are too large for one prompt.")
    elif h4.get("verdict") == "supported":
        routing = ("In this project routing by classification gave better replies than the whole layer (H4), so the "
                   "orchestrator selects the knowledge sections by classification.")
    else:
        routing = ("In this project routing by classification and the whole layer gave no significantly different replies "
                   "(H4), so the orchestrator chooses between them by cost, using the break-even layer size of the cost model.")
    return {
        "orchestrator": {
            "title": DESIGN_SECTIONS[0][1], "diagram": "report/figures/architecture_orchestrator.png",
            "paragraphs": [
                "The prototype gives the generator one knowledge source: the company's technical document, with the structured "
                "response layer on top. A production system needs live, customer-specific information as well: the customer "
                "record, the customer's bookings and orders, and the state of external services. An orchestrator coordinates "
                "these sources for every email before the generator writes the reply.",
                "The orchestrator receives the email together with the result of the classification (topics, situations and "
                "intent) and the sender's identification. It plans the lookups the request needs: the customer database and the "
                "booking or order database through read-only APIs, the technical document and the structured layer, and external "
                "APIs such as a service status page, a shipping tracker or the payment provider. Each lookup returns structured "
                "data with its source, so that the reply can be checked against it in the same way the deterministic checks of "
                "the project compare typed values with the fact catalogue.",
                "A context builder assembles the prompt from the results, after the information-control policy has removed "
                "everything the sender may not see. The generator drafts the reply; the deterministic checks and the reviewer "
                "check it; a decision step sends it automatically, passes it to a person for review, or hands the case over to "
                "another department. Every step is written to an audit log, and the errors found by the reviewer feed the "
                "revision loop of the structured layer.",
                routing],
        },
        "information_control": {
            "title": DESIGN_SECTIONS[1][1], "diagram": "report/figures/architecture_information_control.png",
            "paragraphs": [
                "Customer emails can ask for information that only some senders may receive: account details, invoices, "
                "security incidents or another customer's data. Information control decides, for every email, which data may "
                "enter the prompt and the reply, based on who the sender is.",
                "The sender is identified and verified first: the address is matched with the customer database, and a request "
                "about an account requires a verification step before account data is used. The result is a clearance level: "
                "public, verified customer, account administrator or internal. Every knowledge item and every database field "
                "carries a data classification label, and a policy engine admits into the context only the data whose label the "
                "clearance level allows. The generator therefore cannot reveal what it never received.",
                "The reply is checked again before it leaves: no data above the sender's level, no request for passwords, full "
                "card numbers or security codes (the privacy check of the project), and no promise outside policy. A reply that "
                "fails is redacted or replaced by a request for verification, and a sensitive request (a security incident, a "
                "data-protection request) is escalated to a person. The policy decisions and the checks are logged for audit.",
                "The architecture of the project already separates the knowledge the generator receives by section and checks "
                "every reply deterministically; information control adds the sender's clearance as a second key for that "
                "selection, so it fits the same pipeline without changing the generator."],
        },
    }


def step_diagrams(ctx: Context) -> dict:
    work = scratch_dir("phase08-diagrams")
    out = {}
    for name in DIAGRAMS:
        src = dot_source(name)
        dot_p = config.path(*FIG, f"architecture_{name}.dot")
        overwrite_in_place(dot_p, src)
        (work / f"{name}.dot").write_text(src, encoding="utf-8")
        png = work / f"{name}.png"
        if png.exists():
            png.unlink()  # scratch, outside the project folder
        tool = "graphviz"
        try:
            if not shutil.which("dot"):
                raise RuntimeError("Graphviz not available")
            run_in_scratch(["dot", "-Tpng", "-Gdpi=150", f"{name}.dot", "-o", f"{name}.png"], cwd=work, timeout=60)
        except Exception:  # noqa: BLE001
            tool = "matplotlib"
            draw_matplotlib(name, png)
        copy_in(png, config.path(*FIG, f"architecture_{name}.png"))
        out[name] = tool
    d = designs(read_json(A("verdicts.json")))
    d["tools"] = out
    write_json(A("designs.json"), d)
    return out


# ------------------------------------------------------------------------------------------
# 8. Findings: drafted by the utility model from the result tables, numbers checked
# ------------------------------------------------------------------------------------------


def r4(x):
    if isinstance(x, float):
        return None if (math.isnan(x) or math.isinf(x)) else round(x, 4)
    if isinstance(x, dict):
        return {k: r4(v) for k, v in x.items()}
    if isinstance(x, list):
        return [r4(v) for v in x]
    return x


def findings_tables() -> dict:
    st, v = stats(), read_json(A("verdicts.json"))
    nm = nat_metrics()
    cm = read_json(R("cost_model.json"))
    kl = read_json(R("knowledge_levels.json"))
    vc = pd.read_csv(A("value_classes.csv"))
    pe = pd.read_csv(A("persistent_errors.csv"))
    pex = read_json(R("persistent_errors.json"))
    au = pd.read_csv(A("auto_send.csv"))
    cons = read_json(config.path("results", "phase07", "consistency.json"))
    relt = read_json(config.path("results", "phase07", "reliability_test.json"))
    cr = pd.read_csv(A("cost_model_results.csv"))
    base = cr[cr["scenario"] == "base"]
    tab = {
        "plan": {"primary_endpoint": primary(), "margin": margin(), "alpha": alpha(), "confirmatory_tests": st["n_tests"],
                 "ci_level": 0.95, "test_emails": int(AP()["test_set"]["emails"]), "stress_emails": int(AP()["test_set"]["stress_emails"]),
                 "final_layer": final_version(), "value_class_benefit_min_effect": 0.10, "value_class_cost_max_effect": 0.05,
                 "auto_send_wilson_target": float(ACFG()["auto_send"]["wilson_target"]),
                 "persistent_min_rate": float(ACFG()["persistent_errors"]["min_rate"])},
        "configurations": [{"run": n, "acceptable": m["acceptable"], "defect_free": m["defect_free"], "qi": m["qi"], "jis": m["jis"],
                            "api_cost_per_email_usd": m["cost_common_per_email"]} for n, m in nm.items()],
        "verdicts": v,
        "knowledge_levels": kl,
        "value_classes_primary": records(vc[vc["analysis"] == "primary"][["group_kind", "group", "split", "model", "n", "effect",
                                                                            "ci_low", "ci_high", "cost_a_chf", "cost_d_chf", "value_class"]]),
        "value_classes_tags_pooled": records(vc[(vc["analysis"] == "exploratory") & (vc["model"] == "pooled")][
            ["group", "n", "effect", "ci_low", "ci_high", "value_class"]]),
        "value_class_counts_tags_pooled": {c: int(((vc["analysis"] == "exploratory") & (vc["model"] == "pooled") & (vc["value_class"] == c)).sum())
                                           for c in CLASSES},
        "persistent_errors": records(pe[pe["kind"] == "error_category"][["name", "persistent", "test_min_rate", "test_max_rate", "test_mean_rate",
                                                                         "rate_D0", "units", "cause_generation", "cause_classification",
                                                                         "cause_layer", "cause_document", "likely_cause"]
                                                                        + [c for c in pe.columns if c.startswith("dev_v")]]),
        "unsupported_values_top": records(pe[pe["kind"] == "unsupported_value"][["name", "persistent", "runs", "replies"]]),
        "unsupported_rate_by_run": pex["unsupported_rate"],
        "document_gaps": {"error_units_attributed_to_document": len(pex["document_gaps"]["units"]),
                          "gaps_named_by_reviser_count": len(pex["document_gaps"]["reviser"]),
                          "gaps_named_by_reviser": [g["missing_information"] for g in pex["document_gaps"]["reviser"]]},
        "consistency": {"runs": cons["runs"], "cross_email": cons["cross_email"],
                        "H6": next(r4({k: r[k] for k in ("estimate", "ci", "p", "p_holm", "mean_sd_a", "mean_sd_b", "result", "robustness")})
                                   for r in st["family"] if r["id"] == "H6")},
        "reviewer_reliability_test": {"reviewer": relt.get("reviewer"), "self_consistency": relt.get("self_consistency"),
                                      "cross_judge": {k: relt["cross_judge"][k] for k in ("kappa_overall", "agreement_acceptable", "mean_diff", "n")},
                                      "structure_bias": relt.get("structure_bias"), "length_bias": relt.get("length_bias"),
                                      "reviewer_status_dev": AP()["reviewer"]["status"]},
        "cost_model": {"assumptions": {k: cm["params"][k] for k in PARAMS}, "chf_per_usd": cm["params"]["chf_per_usd"],
                       "base": records(base[["run_name", "api_chf", "review_chf", "correction_chf", "total_chf", "acceptable",
                                             "auto_share", "rank"]]),
                       "sensitivity_cheapest": cm["sensitivity"], "ranges": cm["ranges"],
                       "fixed_costs_chf": cm["fixed"]["chf"], "fixed_per_email_chf_by_family": {f: x["per_email_chf"] for f, x in cm["fixed"]["families"].items()},
                       "amortised_per_emails": cm["fixed"]["amortised_per"],
                       "break_even": {k: cm["break_even"][k] for k in ("delivered_layer_tokens_F", "delivered_layer_tokens_A", "routed_share",
                                                                        "layer_tokens_final", "classification_usd_common",
                                                                        "break_even_tokens_common", "break_even_common_note",
                                                                        "break_even_ratio_common", "break_even_tokens_measured",
                                                                        "break_even_measured_note")}},
        "automatic_sending": records(au),
    }
    for r in tab["verdicts"]["h1"].values():
        r.pop("reason", None)
    return r4(json.loads(json.dumps(tab, default=float)))


def step_findings_input(ctx: Context) -> dict:
    t = findings_tables()
    write_json(A("findings_input.json"), t)
    return {"numbers": len(numcheck.table_values(t))}


def findings_schema() -> dict:
    return p2.obj({"sections": p2.arr(p2.obj({"id": {"type": "string", "enum": [s[0] for s in SECTIONS]}, "text": p2.S}))})


def draft_path():
    return W("findings_drafts.json")


def drafts() -> dict:
    return read_json(draft_path(), {}) or {}


def failing(a: int) -> list[dict]:
    """Sections whose best draft after attempt a still has untraceable numbers (or no draft)."""
    d = drafts()
    out = []
    for sid, _, _ in SECTIONS:
        e = d.get(sid)
        if e is None:
            out.append({"id": sid, "numbers": ["(no draft)"]})
        elif e["untraceable"]:
            out.append({"id": sid, "numbers": e["untraceable"]})
    return out


def findings_request(a: int, feedback: list[dict]):
    cfgf = ACFG()["findings"]
    t = read_json(A("findings_input.json"))
    secs = [{"id": s[0], "brief": s[2]} for s in SECTIONS if a == 0 or s[0] in {f["id"] for f in feedback}]
    system, user = render(cfgf["prompt"], tables=json.dumps(t, indent=1, ensure_ascii=False, sort_keys=True), sections=secs,
                          feedback=[f for f in feedback if f["numbers"] != ["(no draft)"]] if a else [])
    return make_request("utility", cfgf["prompt"], system, user, schema=findings_schema(), schema_name="findings",
                        max_output_tokens=int(cfgf["output_cap"]), sample_index=a, processing="batch",
                        template_ref={"phase": PHASE, "attempt": a})


def build_findings(a: int):
    def build(ctx: Context, attempt: int):
        if a == 0:
            return [("findings", findings_request(0, []))]
        fb = read_json(W(f"findings_check_{a - 1}.json"), {}) or {}
        if not fb.get("failing"):
            return []
        return [("findings", findings_request(a, fb["failing"]))]
    return build


def step_findings_check(a: int):
    def run(ctx: Context) -> dict:
        vals = numcheck.table_values(read_json(A("findings_input.json")))
        d = drafts() if a > 0 else {}
        res = load_results(PHASE, f"findings_a{a}")
        p = p2.ok_parsed(res, "findings") or {}
        for s in p.get("sections", []):
            sid, text = s["id"], s["text"].strip()
            if not text:
                continue
            bad = numcheck.untraceable(text, vals)
            cur = d.get(sid)
            if cur is None or (cur["untraceable"] and len(bad) <= len(cur["untraceable"])):
                d[sid] = {"text": text, "attempt": a, "untraceable": bad}
        write_json(draft_path(), d)
        fl = failing(a)
        write_json(W(f"findings_check_{a}.json"), {"attempt": a, "failing": fl})
        return {"failing": [f["id"] for f in fl]}
    return run


def fallback_text(sid: str) -> str:
    return ("The results for this part are given in the tables of memoria section 10 and in `report/analysis/`; "
            "no drafted text passed the numeric check.")


def step_findings(ctx: Context) -> dict:
    vals = numcheck.table_values(read_json(A("findings_input.json")))
    d = drafts()
    des = read_json(A("designs.json"))
    secs = []
    for sid, title, _ in SECTIONS:
        e = d.get(sid)
        if e is None:
            text, att, rep = fallback_text(sid), None, []
        else:
            rep = list(e["untraceable"])
            text = numcheck.replace_untraceable(e["text"], vals) if rep else e["text"]
            att = e["attempt"]
        secs.append({"id": sid, "title": title, "text": text, "attempt": att, "replaced": rep, "source": "utility model"})
    for sid, title in DESIGN_SECTIONS:
        x = des[sid]
        secs.append({"id": sid, "title": title, "text": "\n\n".join(x["paragraphs"]), "attempt": None, "replaced": [],
                     "source": "design", "diagram": x["diagram"]})
    models = config.models_cfg()
    from src.llm import resolved_model

    meta = {"model": resolved_model("utility", models), "prompt": ACFG()["findings"]["prompt"],
            "input": "report/analysis/findings_input.json"}
    md = ["# Findings\n",
          f"*Drafted by the utility model (`{meta['model']}`, prompt `{meta['prompt']}`) from the result tables in "
          f"`{meta['input']}`; every number in the drafted sections was checked against those tables. The two design "
          "sections are written from rules on the verdicts.*\n"]
    for s in secs:
        md.append(f"## {s['title']}\n")
        md.append(s["text"].strip() + "\n")
        if s.get("diagram"):
            md.append(f"![{s['title']}](../figures/{s['diagram'].split('/')[-1]})\n")
    overwrite_in_place(A("findings.md"), "\n".join(md))
    write_json(A("findings.json"), {**meta, "sections": secs})
    return {"replaced": {s["id"]: s["replaced"] for s in secs if s["replaced"]},
            "attempts": {s["id"]: s["attempt"] for s in secs if s["source"] == "utility model"}}


# ------------------------------------------------------------------------------------------
# 9. results.sqlite, summary, gate and steps
# ------------------------------------------------------------------------------------------

SQLITE = "results/results.sqlite"


def verdict_rows(v: dict) -> pd.DataFrame:
    rows = []
    for m, x in v["h1"].items():
        rows.append({"id": f"H1-{m}", "hypothesis": "H1", "verdict": x["verdict"], "robustness": x["robustness"],
                     "estimate": x["estimate"], "ci_low": x["ci"][0], "ci_high": x["ci"][1], "p_holm": x["p_holm"],
                     "gap_exists": x["gap_exists"], "gap_closure": x["gap_closure"], "cheaper": x["cheaper"]})
    for k, x in v["tests"].items():
        rows.append({"id": k, "hypothesis": x["hypothesis"], "verdict": x["verdict"], "robustness": x["robustness"],
                     "estimate": x["estimate"], "ci_low": x["ci"][0], "ci_high": x["ci"][1], "p_holm": x["p_holm"],
                     "gap_exists": None, "gap_closure": None, "cheaper": None})
    rows.append({"id": "overall", "hypothesis": "overall", "verdict": v["overall"]["verdict"], "robustness": v["overall"]["robustness"],
                 "estimate": None, "ci_low": None, "ci_high": None, "p_holm": None, "gap_exists": None, "gap_closure": None,
                 "cheaper": None})
    return pd.DataFrame(rows)


def sqlite_tables() -> dict[str, pd.DataFrame]:
    v = read_json(A("verdicts.json"))
    cm = read_json(R("cost_model.json"))
    tb = {"p8_verdicts": verdict_rows(v),
          "p8_value_classes": pd.read_csv(A("value_classes.csv")),
          "p8_persistent_errors": pd.read_csv(A("persistent_errors.csv")),
          "p8_cost_model_results": pd.read_csv(A("cost_model_results.csv")),
          "p8_auto_send": pd.read_csv(A("auto_send.csv")),
          "p8_knowledge_levels": pd.read_csv(A("knowledge_levels.csv")),
          "p8_fixed_costs": pd.DataFrame([{"category": c, "usd": cm["fixed"]["usd"][c], "chf": cm["fixed"]["chf"][c]}
                                          for c in cm["fixed"]["usd"]]),
          "p8_auto_send_flags": pd.DataFrame(read_json(R("auto_send.json"))["flags"])}
    docs = {"verdicts": A("verdicts.json"), "findings": A("findings.md"), "findings_json": A("findings.json"),
            "designs": A("designs.json"), "cost_model_summary": R("cost_model.json"), "cost_model_assumptions": config.path("configs", "cost_model.yaml"),
            "persistent_errors_extra": R("persistent_errors.json"), "knowledge_levels": R("knowledge_levels.json")}
    tb["p8_documents"] = pd.DataFrame([{"name": k, "text": p.read_text(encoding="utf-8")} for k, p in docs.items()])
    return tb


def step_sqlite(ctx: Context) -> dict:
    import sqlite3

    work = scratch_dir("phase08-sqlite")
    p = work / "results.sqlite"
    for f in (p, work / "results.sqlite-journal"):
        if f.exists():
            f.unlink()  # scratch, outside the project folder
    shutil.copyfile(config.path(SQLITE), p)
    con = sqlite3.connect(str(p))
    counts = {}
    for name, df in sqlite_tables().items():
        con.execute(f'DROP TABLE IF EXISTS "{name}"')
        p7._flat(df).to_sql(name, con, index=False)
        counts[name] = int(len(df))
    con.commit()
    con.execute("VACUUM")
    con.close()
    copy_in(p, config.path(SQLITE))
    write_json(R("sqlite_tables.json"), counts)
    return {"tables": len(counts)}


def phase_spend() -> dict:
    out: dict = {}
    for r in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if r.get("cache_hit") or not str(r.get("run_id", "")).startswith("p8-"):
            continue
        k = r.get("provider")
        out[k] = round(out.get(k, 0.0) + float(r.get("cost_usd") or 0), 6)
    return out


def decisions_log() -> list[dict]:
    return [d for d in read_jsonl(config.path("results", "logs", "decisions.jsonl")) if int(d.get("phase", -1)) == PHASE]


def step_summary(ctx: Context) -> dict:
    v = read_json(A("verdicts.json"))
    cm = read_json(R("cost_model.json"))
    vc = pd.read_csv(A("value_classes.csv"))
    pe = pd.read_csv(A("persistent_errors.csv"))
    cr = pd.read_csv(A("cost_model_results.csv"))
    au = pd.read_csv(A("auto_send.csv"))
    fj = read_json(A("findings.json"))
    nm = nat_metrics()
    out = {"primary": primary(), "margin": margin(), "alpha": alpha(), "final_layer": final_version(),
           "verdicts": v, "levels": read_json(R("knowledge_levels.json")),
           "value_classes": records(vc), "value_class_counts": {
               kind: {c: int(((vc["model"] == "pooled") & (vc["group_kind"] == kind) & (vc["value_class"] == c)).sum()) for c in CLASSES}
               for kind in ("query_type", "situation", "tag")},
           "persistent": records(pe), "persistent_extra": read_json(R("persistent_errors.json")),
           "cost": {"params": cm["params"], "fixed": cm["fixed"], "break_even": cm["break_even"], "sensitivity": cm["sensitivity"],
                    "ranges": cm["ranges"], "base": records(cr[cr["scenario"] == "base"].sort_values("total_chf")),
                    "exploratory_auto": records(cr[cr["scenario"] == "auto_send_exploratory"])},
           "auto_send": records(au), "auto_send_config": ACFG()["auto_send"],
           "findings": fj, "designs": read_json(A("designs.json")),
           "configs": {n: {"acceptable": m["acceptable"], "defect_free": m["defect_free"], "qi": m["qi"], "jis": m["jis"]}
                       for n, m in nm.items()},
           "spend_usd": phase_spend(),
           "decisions": [{"id": d.get("id"), "step": d.get("step"), "reason": d.get("reason")} for d in decisions_log()]}
    write_json(R("summary.json"), json.loads(json.dumps(out, default=float)))
    return {"overall": v["overall"]["verdict"]}


INPUTS = ["configs/analysis_plan.yaml", "configs/cost_model.yaml", "configs/experiments.yaml", "results/phase07/stats.json",
          "results/phase07/metrics_by_config.csv", "results/phase07/consistency.json", "results/phase07/reliability_test.json",
          "results/phase06/summary.json", "prompts/findings_v1.md"]


def outputs() -> list[str]:
    a = "report/analysis/"
    outs = [a + x for x in ("auto_send.csv", "cost_model_results.csv", "verdicts.json", "knowledge_levels.csv", "value_classes.csv",
                            "persistent_errors.csv", "designs.json", "findings_input.json", "findings.md", "findings.json")]
    outs += [f"report/figures/architecture_{n}.{s}" for n in DIAGRAMS for s in ("dot", "png")]
    outs += ["results/phase08/" + x for x in ("auto_send.json", "cost_model.json", "knowledge_levels.json", "persistent_errors.json",
                                              "summary.json")]
    outs += ["report/memoria/built/memoria.md", "report/memoria/built/CAS_project_memoria.docx",
             "report/memoria/built/CAS_project_memoria.pdf", "results/gates/phase08.json"]
    return outs


def step_gate(ctx: Context) -> dict:
    from src.guards import write_gate

    base_t = read_json(R("tests.json"), {}) or {}
    mem = run_pytest(PHASE, "memoria", ctx.mode)
    tests = {**(base_t.get("tests") or {}), **mem}
    ok = bool(tests) and all(t["outcome"] == "passed" for t in tests.values())
    s = read_json(R("summary.json"))
    v = s["verdicts"]
    replaced = {x["id"]: x["replaced"] for x in s["findings"]["sections"] if x["replaced"]}
    measured = {"overall": v["overall"], "h1": {m: x["verdict"] for m, x in v["h1"].items()},
                "tests": {k: x["verdict"] for k, x in v["tests"].items()},
                "value_class_counts": s["value_class_counts"],
                "cheapest_base": s["cost"]["base"][0]["run_name"],
                "break_even_tokens_common": s["cost"]["break_even"]["break_even_tokens_common"],
                "findings_numbers_replaced": replaced, "spend_usd": s["spend_usd"]}
    notes = [f"findings section {k}: untraceable numbers replaced by table references ({', '.join(x)})" for k, x in replaced.items()]
    gate = write_gate(PHASE, "pass" if ok else "fail", tests, measured=measured, thresholds={"alpha": alpha(), "margin": margin()},
                      notes=notes, run_id=ctx.run_id)
    lines = [f"overall verdict on the hypothesis: {v['overall']['verdict'].replace('_', ' ')} ({v['overall']['robustness']})"]
    lines += [f"H1-{m}: {x['verdict'].replace('_', ' ')} ({x['reason']})" for m, x in v["h1"].items()]
    lines += [f"{k}: {x['verdict'].replace('_', ' ')} ({x['robustness']})" for k, x in v["tests"].items()]
    lines.append("automatic sending (A-6L): thresholds per query type chosen on natural dev emails with the rule of the "
                 "analysis plan: " + ", ".join(f"{r['query_type']} {('never' if r['threshold'] is None or (isinstance(r['threshold'], float) and math.isnan(r['threshold'])) else r['threshold'])}"
                                                for r in s["auto_send"] if r["rule"] == "pre-registered" and r["query_type"] != "all"))
    lines += [f"{d['id']} (taken by the run, {d['step']}): {d['reason']}" for d in s.get("decisions", [])]
    record_decisions(PHASE, lines)
    write_manifest(ctx, INPUTS, outputs())
    if not ok:
        raise RuntimeError(f"gate failed: {[k for k, x in tests.items() if x['outcome'] != 'passed']}")
    return {"status": gate["status"], "tests": len(tests)}


def _status() -> str:
    return "pass"


def steps() -> list[Step]:
    out = [Step("auto_send", run=step_auto_send, after=[], min_seconds=60),
           Step("cost_model", run=step_cost_model, after=["auto_send"], min_seconds=30),
           Step("verdicts", run=step_verdicts, after=["cost_model"]),
           Step("levels", run=step_levels, after=["verdicts"]),
           Step("value_classes", run=step_value_classes, after=["cost_model"], min_seconds=90),
           Step("persistent", run=step_persistent, after=["verdicts"], min_seconds=60),
           Step("diagrams", run=step_diagrams, after=["verdicts"], min_seconds=30),
           Step("findings_input", run=step_findings_input, after=["levels", "value_classes", "persistent", "diagrams"])]
    prev = "findings_input"
    n_att = int(ACFG()["findings"]["attempts"])
    for a in range(n_att):
        out += batch_task(PHASE, f"findings_a{a}", build_findings(a), after=[prev])
        out.append(Step(f"findings_check_{a}", run=step_findings_check(a), after=[f"findings_a{a}_retry"]))
        prev = f"findings_check_{a}"
    out.append(Step("findings", run=step_findings, after=[prev]))
    out.append(Step("sqlite", run=step_sqlite, after=["findings"], min_seconds=60))
    out.append(Step("summary", run=step_summary, after=["sqlite"], min_seconds=30))
    out.append(Step("tests", run=tests_step(PHASE, gate_status=_status), after=["summary"], min_seconds=150))
    out.append(Step("memoria", run=memoria_step(PHASE), after=["tests"], min_seconds=90))
    out.append(Step("gate", run=step_gate, after=["memoria"], min_seconds=90))
    return out
