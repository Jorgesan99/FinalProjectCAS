"""Dashboard data: the numbers of every view, read only from `results/results.sqlite`.

The static dashboard (`src/dashboard/static.py`), the report figures (`src/dashboard/figures.py`) and the
Streamlit app (`dashboard/app.py`) take every value from this module, so they agree with each other and with the
Phase 7 and Phase 8 tables stored in the database.

* `build_views(con)` returns one JSON-serialisable dict per view (stored as `results/phase09/views.json`).
* `email_frame(con)` returns one row per (email, run) of the first generation with the endpoints, the scores, JIS,
  the API cost and the email's labels; `aggregate()` turns any filtered part of it into per-run metrics.
* `case(con, key)` returns everything the case explorer shows for one test email; `select_cases(con)` applies the
  selection rule of the static case explorer.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import urllib.parse
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src import config

NAT, STRESS = "test", "test_stress"
SPLITS = [NAT, STRESS]
DIMENSIONS = ["factual_accuracy", "precision", "completeness", "handling", "courtesy", "professionalism", "overall"]
ERRORS = ["factual_error", "hallucination", "missing_request", "wrong_handling", "unsafe_promise", "privacy",
          "discourtesy", "unprofessional", "imprecise", "format"]
QTYPES = ["procedure_policy", "technical", "general_info"]
SITUATIONS = ["none", "urgent", "other_department", "aggressive_tone"]
SMALL = {"4.1m": "GPT-4.1 mini", "5.4m": "GPT-5.4 mini", "6L": "GPT-6 Luna"}
CLASSIFIERS = {"baseline": "TF-IDF baseline", "4.1m": "GPT-4.1 mini", "5.4m": "GPT-5.4 mini", "6L": "GPT-6 Luna"}
MODEL_RANK = {"4.1m": 1, "5.4m": 2, "6L": 3, "6S": 4}
FAMILY_RANK = {"D0": 0, "D": 1, "A": 2, "F": 3}
OVERVIEW_FIELDS = ["run_name", "config_id", "layer_version", "model", "split", "n", "valid", "system_errors", "acceptable",
                   "defect_free", "qi", "jis", "convention_compliance", "n_acceptable", "n_defect_free",
                   *[f"mean_{d}" for d in DIMENSIONS], "unsupported_rate", "tokens_in_mean", "tokens_cached_mean",
                   "tokens_out_mean", "cost_per_email", "cost_common_per_email", "cost_per_acceptable",
                   "cost_common_per_acceptable"]

# (id, title, purpose): the views of the static dashboard and of the Streamlit app, in order.
VIEWS = [
    ("overview", "Overview",
     "Every configuration on the natural test emails and the stress set: the endpoints with 95% intervals, the mean "
     "score per dimension, JIS, the API cost per email and per acceptable reply, and the cost per email under the cost "
     "model."),
    ("verdicts", "Verdicts",
     "The verdicts on H1-H7 and on the hypothesis with their robustness labels, the confirmatory estimates with their "
     "confidence intervals, and the model-power gap with the gap-closure ratios."),
    ("groups", "By query type, situation and tag",
     "Heatmaps of the primary endpoint and of the acceptable rate by configuration and group, the value classes of the "
     "architecture effect, and the tag combinations with their size."),
    ("coverage", "Covered vs not covered",
     "Results for the emails that the layer covers (an applicable question-and-answer entry) and for the others."),
    ("model_gap", "Model gap",
     "Each small model with the document only and with the architecture (layer v1 and the final layer), against GPT-6 "
     "Sol with the document only and the configuration without company knowledge (H5)."),
    ("consistency", "Consistency",
     "Run-to-run consistency over three generations of the same email (H6) and cross-email consistency of the stated "
     "values."),
    ("volume", "Volume",
     "Test emails per tag, query type, situation, queue and priority, for the natural test block and the stress set."),
    ("errors", "Errors",
     "The reviewer's error categories per configuration and by severity, the most frequent unsupported claims and the "
     "compliance with the company conventions."),
    ("evolution", "Layer evolution",
     "A-6L on dev-A and dev-B for every layer version of the revision loop, and the test results of every architecture "
     "configuration with layer v1 and with the final layer."),
    ("classification", "Classification",
     "Per-tag and per-situation F1 of every classifier on the test emails, the calibration of the tag confidences, and "
     "the router and routing recall of every architecture run."),
    ("cost_quality", "Cost vs quality",
     "API cost per email against quality with the Pareto front, and the cost per email under the cost model with its "
     "sensitivity to the review time, the correction time and the hourly rate."),
    ("auto_send", "Automatic sending",
     "Automatic sending for A-6L with the final layer: the thresholds chosen on dev per query type, the coverage and "
     "the rates on the test emails, and the test rates over the threshold grid (descriptive)."),
    ("cases", "Case explorer",
     "Selected test emails with their gold and predicted labels, the routed sections, every configuration's reply side "
     "by side, the reviews with their errors and unsupported claims, and the corrected replies."),
]
VIEW_IDS = [v[0] for v in VIEWS]


def DCFG() -> dict:
    return config.experiments_cfg()["dashboard"]


# --------------------------------------------------------------------------------------------
# Database access and small helpers
# --------------------------------------------------------------------------------------------


def db_path() -> Path:
    return config.path("results", "results.sqlite")


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    """A read-only connection: the dashboard never writes to the database."""
    p = Path(path or db_path()).resolve()
    return sqlite3.connect(f"file:{urllib.parse.quote(p.as_posix())}?mode=ro", uri=True, check_same_thread=False)


def read(con, table: str, where: str = "", cols: str = "*", params: tuple = ()) -> pd.DataFrame:
    sql = f'SELECT {cols} FROM "{table}"' + (f" WHERE {where}" if where else "")
    return pd.read_sql(sql, con, params=params)


def doc(con, name: str, table: str = "documents") -> Any:
    row = con.execute(f'SELECT text FROM "{table}" WHERE name = ?', (name,)).fetchone()
    if row is None:
        raise KeyError(f"{table}.{name}")
    try:
        return json.loads(row[0])
    except ValueError:
        return row[0]


def to_num(df: pd.DataFrame, cols) -> pd.DataFrame:
    for c in cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def jlist(x) -> list:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return []
    if isinstance(x, (list, tuple)):
        return list(x)
    try:
        v = json.loads(x)
    except (TypeError, ValueError):
        return [x] if x else []
    return list(v) if isinstance(v, (list, tuple)) else ([v] if v else [])


def clean(o: Any) -> Any:
    """JSON-safe values: numpy scalars to Python, NaN and infinity to None."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (bool, np.bool_)):
        return bool(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (float, np.floating)):
        f = float(o)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if o is pd.NA or o is pd.NaT:
        return None
    return o


def records(df: pd.DataFrame) -> list[dict]:
    return [clean(r) for r in df.to_dict("records")]


def run_key(name: str) -> tuple:
    """Order of the runs: D0, then per small model D, A (layer versions in order), then F, then GPT-6 Sol."""
    cfg, _, layer = str(name).partition("/")
    fam, _, model = cfg.partition("-")
    if fam == "D0":
        return (0, 0, layer)
    return (MODEL_RANK.get(model, 9), FAMILY_RANK.get(fam, 9), layer)


def run_label(name: str) -> str:
    return name[:-5] if name.endswith("/none") else name.replace("/", " ")


def sort_runs(names) -> list[str]:
    return sorted(set(names), key=run_key)


def wilson(k: float, n: float, z: float) -> list:
    if not n:
        return [None, None]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [max(0.0, c - h), min(1.0, c + h)]


def mean_ci(center, values, z: float) -> list:
    v = np.asarray([x for x in values if x is not None and not (isinstance(x, float) and math.isnan(x))], float)
    if center is None or (isinstance(center, float) and math.isnan(center)) or len(v) < 2:
        return [None, None]
    h = z * float(v.std(ddof=1)) / math.sqrt(len(v))
    return [float(center) - h, float(center) + h]


def counts(values) -> list[dict]:
    s = pd.Series(list(values), dtype=object).value_counts()
    return [{"group": str(g), "n": int(n)} for g, n in sorted(s.items(), key=lambda x: (-x[1], str(x[0])))]


# --------------------------------------------------------------------------------------------
# Frames
# --------------------------------------------------------------------------------------------


def emails(con) -> pd.DataFrame:
    e = to_num(read(con, "emails"), ["block", "order", "weight"])
    e["tags"] = e["tags_gold"].map(jlist)
    e["situation_list"] = e["situations"].map(jlist)
    return e


def final_layer(con) -> str:
    lv = to_num(read(con, "layer_versions"), ["final"])
    return str(lv.loc[lv["final"] == 1, "version"].iloc[0])


def primary(con) -> str:
    return str(doc(con, "endpoint_decision")["primary"])


def nat_metrics(con) -> pd.DataFrame:
    m = read(con, "metrics_by_config")
    m = m[m["split"] == NAT].copy()
    return m.set_index("run_name")


REVIEW_COLS = ["key", "split", "config_id", "layer_version", "sample_index", "system_error", "acceptable", "defect_free",
               "qi", *DIMENSIONS, "n_errors", "n_unsupported"]


def email_frame(con) -> pd.DataFrame:
    """One row per (email, run) of the first generation (sample index 0): endpoints, scores, JIS, API cost, labels.

    A system error (no valid reply) counts as not acceptable and not defect-free; QI, the scores and JIS are averaged
    over the valid replies only, as in the Phase 7 metrics."""
    rv = read(con, "reviews", cols=", ".join(f'"{c}"' for c in REVIEW_COLS))
    rv = to_num(rv, ["sample_index", "system_error", "acceptable", "defect_free", "qi", "n_errors", "n_unsupported",
                     *DIMENSIONS])
    rv = rv[rv["sample_index"] == 0].drop(columns="sample_index")
    js = to_num(read(con, "jis", cols="key, config_id, layer_version, sample_index, jis, convention_compliance"),
                ["sample_index", "jis", "convention_compliance"])
    js = js[js["sample_index"] == 0].drop(columns="sample_index")
    rs = to_num(read(con, "responses", cols="key, config_id, layer_version, sample_index, needs_escalation, cost_usd, "
                     "cost_common_usd, classification_cost_usd, classification_cost_common_usd"),
                ["sample_index", "needs_escalation", "cost_usd", "cost_common_usd", "classification_cost_usd",
                 "classification_cost_common_usd"])
    rs = rs[rs["sample_index"] == 0].drop(columns="sample_index")
    on = ["key", "config_id", "layer_version"]
    f = rv.merge(js, on=on, how="left").merge(rs, on=on, how="left")
    f["run_name"] = f["config_id"] + "/" + f["layer_version"]
    em = emails(con)[["key", "queue", "priority", "query_type", "situation", "tags", "situation_list", "subject"]]
    f = f.merge(em, on="key", how="left")
    f["system_error"] = f["system_error"].fillna(0).astype(int)
    for c in ("acceptable", "defect_free"):
        f[c] = f[c].fillna(0).astype(float)
        f.loc[f["system_error"] == 1, c] = 0.0
    f["api_cost_usd"] = f["cost_usd"].fillna(0) + f["classification_cost_usd"].fillna(0)
    f["api_cost_common_usd"] = f["cost_common_usd"].fillna(0) + f["classification_cost_common_usd"].fillna(0)
    return f


def aggregate(f: pd.DataFrame) -> pd.DataFrame:
    """Per-run metrics of any part of `email_frame` (the Streamlit filters)."""
    rows = []
    for (run, split), g in f.groupby(["run_name", "split"], sort=False):
        valid = g[g["system_error"] == 0]
        n, acc = len(g), float(g["acceptable"].sum())
        rows.append({"run_name": run, "split": split, "n": n, "valid": len(valid), "system_errors": n - len(valid),
                     "acceptable": float(g["acceptable"].mean()), "defect_free": float(g["defect_free"].mean()),
                     "qi": float(valid["qi"].mean()) if len(valid) else None,
                     "jis": float(valid["jis"].mean()) if len(valid) else None,
                     "convention_compliance": float(valid["convention_compliance"].mean()) if len(valid) else None,
                     **{f"mean_{d}": (float(valid[d].mean()) if len(valid) else None) for d in DIMENSIONS},
                     "cost_common_per_email": float(g["api_cost_common_usd"].mean()),
                     "cost_common_per_acceptable": (float(g["api_cost_common_usd"].sum()) / acc) if acc else None})
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["_k"] = df["run_name"].map(run_key)
    return df.sort_values(["split", "_k"]).drop(columns="_k").reset_index(drop=True)


# --------------------------------------------------------------------------------------------
# Views
# --------------------------------------------------------------------------------------------


def meta(con) -> dict:
    e = emails(con)
    runs = sort_runs(read(con, "metrics_by_config", cols="run_name")["run_name"])
    plan = doc(con, "analysis_plan")
    return {"title": "Generative AI Architecture for Classifying and Responding to Business Emails",
            "author": "Jorge de Santiago - CAS in Artificial Intelligence (Lugano)",
            "source": "results/results.sqlite", "primary": primary(con), "final_layer": final_layer(con),
            "emails": {s: int((e["split"] == s).sum()) for s in SPLITS}, "runs": runs,
            "run_labels": {r: run_label(r) for r in runs},
            "analysis_plan_written": plan.split("\n")[0] if isinstance(plan, str) else None,
            "views": [{"id": i, "title": t, "purpose": p} for i, t, p in VIEWS]}


def overview(con, f: pd.DataFrame) -> dict:
    z = float(DCFG()["ci_z"])
    m = read(con, "metrics_by_config")
    cm = read(con, "p8_cost_model_results")
    base = cm[cm["scenario"] == "base"].set_index("run_name")
    rows = []
    m["_k"] = m["run_name"].map(run_key)
    m["_s"] = m["split"].map({NAT: 0, STRESS: 1})
    for r in m.sort_values(["_s", "_k"]).to_dict("records"):
        g = f[(f["run_name"] == r["run_name"]) & (f["split"] == r["split"])]
        valid = g[g["system_error"] == 0]
        row = {k: r.get(k) for k in OVERVIEW_FIELDS}
        row["label"] = run_label(r["run_name"])
        row["acceptable_ci"] = wilson(r["n_acceptable"], r["n"], z)
        row["defect_free_ci"] = wilson(r["n_defect_free"], r["n"], z)
        row["qi_ci"] = mean_ci(r["qi"], valid["qi"].tolist(), z)
        row["jis_ci"] = mean_ci(r["jis"], valid["jis"].tolist(), z)
        if r["split"] == NAT and r["run_name"] in base.index:
            b = base.loc[r["run_name"]]
            row["cost_model_chf"] = b["total_chf"]
            row["cost_model_rank"] = b["rank"]
            row["api_per_acceptable_chf"] = b["api_per_acceptable_chf"]
        rows.append(row)
    return {"z": z, "ci_method": "Wilson score intervals for the rates; mean +/- z * SD / sqrt(n) over the valid replies "
                                 "for QI and JIS", "rows": clean(rows)}


def verdicts(con) -> dict:
    v = doc(con, "verdicts", "p8_documents")
    st = doc(con, "stats")
    keep = ["id", "hypothesis", "contrast", "endpoint", "estimate", "ci", "p", "p_holm", "result", "robustness",
            "significant", "margin", "method", "test", "rate_a", "rate_b", "n", "a", "b", "spread", "jis"]
    fam = [{k: x.get(k) for k in keep if k in x} for x in st["family"]]
    return clean({"verdicts": v, "family": fam, "gap": st["gap"], "primary": st["primary"], "margin": st["margin"],
                  "alpha": st["alpha"], "n_tests": st["n_tests"], "correction": st["correction"],
                  "deviations": st.get("deviations") or [], "h7": st["secondary"].get("H7_gee"),
                  "h1_f6l": st["secondary"].get("H1_F6L"),
                  "table": records(read(con, "p8_verdicts"))})


def groups(con) -> dict:
    out: dict = {"primary": primary(con)}
    cols = ["run_name", "config_id", "layer_version", "n", "acceptable", "defect_free", "qi", "jis"]
    for kind, table in (("query_type", "metrics_by_query_type"), ("situation", "metrics_by_situation"),
                        ("tag", "metrics_by_tag")):
        t = read(con, table)
        t["_k"] = t["run_name"].map(run_key)
        t = t.sort_values(["_k", kind])
        out[kind] = records(t[cols[:3] + [kind] + cols[3:]].rename(columns={kind: "group"}))
    c = read(con, "metrics_by_combo")
    out["combo"] = records(c[["run_name", "combo", "n", "acceptable", "defect_free", "qi", "jis"]])
    vc = read(con, "p8_value_classes")
    out["value_classes"] = records(vc)
    out["min_combo_n"] = int(c["n"].min()) if len(c) else None
    return out


def coverage(con) -> dict:
    c = read(con, "metrics_by_coverage")
    c["_k"] = c["run_name"].map(run_key)
    c = c.sort_values(["_k", "covered"])
    return {"primary": primary(con),
            "rows": records(c[["run_name", "config_id", "layer_version", "covered", "n", "acceptable", "defect_free",
                               "qi", "jis"]])}


def model_gap(con) -> dict:
    m = nat_metrics(con)
    fin = final_layer(con)
    pe = primary(con)
    st = doc(con, "stats")
    h5 = next((x for x in st["family"] if x.get("hypothesis") == "H5"), {})

    def pick(name):
        if name not in m.index:
            return None
        r = m.loc[name]
        return {"run_name": name, "defect_free": r["defect_free"], "acceptable": r["acceptable"], "qi": r["qi"],
                "jis": r["jis"]}

    rows = [{"model": k, "label": lab, "D": pick(f"D-{k}/none"), "A_v1": pick(f"A-{k}/v1"), "A_final": pick(f"A-{k}/{fin}")}
            for k, lab in SMALL.items()]
    return clean({"primary": pe, "final_layer": fin, "rows": rows, "strong": pick("D-6S/none"),
                  "no_knowledge": pick("D0-6L/none"), "full_layer": pick(f"F-6L/{fin}"),
                  "h5": {k: h5.get(k) for k in ("estimate", "ci", "p", "p_holm", "method", "spread", "robustness")},
                  "gap": st["gap"]})


def consistency(con) -> dict:
    c = doc(con, "consistency")
    by = to_num(read(con, "consistency_by_email"), ["generations", "valid", "sd_overall", "sd_jis", "primary_agree",
                                                    "facts_agreement", "handling_agree"])
    by["_k"] = by["run_name"].map(run_key)
    by = by.sort_values(["_k", "key"]).drop(columns="_k")
    st = doc(con, "stats")
    h6 = next((x for x in st["family"] if x.get("hypothesis") == "H6"), {})
    return clean({"summary": c, "by_email": records(by),
                  "h6": {k: h6.get(k) for k in ("estimate", "ci", "p", "p_holm", "method", "rate_a", "rate_b", "robustness",
                                                 "result")}})


def volume(con) -> dict:
    e = emails(con)
    out = {}
    for s in SPLITS:
        d = e[e["split"] == s]
        sits = [x for lst in d["situation_list"] for x in lst] + ["none"] * int((d["situation_list"].map(len) == 0).sum())
        out[s] = {"emails": int(len(d)), "tag": counts(t for lst in d["tags"] for t in lst),
                  "query_type": counts(d["query_type"]), "situation": counts(sits), "queue": counts(d["queue"]),
                  "priority": counts(d["priority"])}
    return out


_NORM = re.compile(r"[^a-z0-9%$.,:/@ -]+")


def norm_claim(s: str) -> str:
    s = re.sub(r"\s+", " ", str(s).lower()).strip()
    return _NORM.sub("", s).strip(" .,:-")


def errors(con) -> dict:
    m = read(con, "metrics_by_config")
    m = m[m["split"] == NAT].copy()
    m["_k"] = m["run_name"].map(run_key)
    m = m.sort_values("_k")
    rates = records(m[["run_name", *[f"err_{c}" for c in ERRORS], "unsupported_rate", "convention_compliance"]])
    rv = read(con, "reviews", cols="key, split, config_id, layer_version, sample_index, system_error, errors, "
              "unsupported_claims")
    rv = to_num(rv, ["sample_index", "system_error"])
    rv = rv[(rv["sample_index"] == 0) & (rv["split"] == NAT) & (rv["system_error"].fillna(0) == 0)]
    rv["run_name"] = rv["config_id"] + "/" + rv["layer_version"]
    sev: dict = {}
    claims: dict = {}
    for r in rv.itertuples():
        for e in jlist(r.errors):
            if isinstance(e, dict):
                k = (r.run_name, e.get("category"), e.get("severity"))
                sev[k] = sev.get(k, 0) + 1
        for c in jlist(r.unsupported_claims):
            text = c.get("claim") if isinstance(c, dict) else c
            if not text:
                continue
            n = norm_claim(text)
            a = claims.setdefault(n, {"claim": str(text).strip(), "count": 0, "runs": set()})
            a["count"] += 1
            a["runs"].add(r.run_name)
    top_n = int(DCFG()["top_unsupported_claims"])
    top = sorted(claims.values(), key=lambda a: (-a["count"], -len(a["runs"]), a["claim"]))[:top_n]
    severity = [{"run_name": k[0], "category": k[1], "severity": k[2], "n": v}
                for k, v in sorted(sev.items(), key=lambda x: (run_key(x[0][0]), str(x[0][1]), str(x[0][2])))]
    return clean({"rates": rates, "severity": severity, "replies": int(len(rv)), "distinct_claims": len(claims),
                  "top_unsupported": [{"claim": a["claim"], "count": a["count"], "runs": sorted(a["runs"], key=run_key)}
                                      for a in top]})


def evolution(con) -> dict:
    ev = to_num(read(con, "evolution_dev"), ["system_error", "acceptable", "defect_free", "qi", "jis", "overall"])
    ev = ev[ev["split"] == "dev"]
    rows = []
    for (v, part), g in ev.groupby(["layer_version", "dev_part"]):
        valid = g[g["system_error"].fillna(0) == 0]
        rows.append({"layer_version": v, "dev_part": part, "n": int(len(g)),
                     "defect_free": float(g["defect_free"].fillna(0).mean()),
                     "acceptable": float(g["acceptable"].fillna(0).mean()), "qi": float(valid["qi"].mean()),
                     "jis": float(valid["jis"].mean()), "overall": float(valid["overall"].mean())})
    lv = to_num(read(con, "layer_versions"), ["items", "tokens", "final", "used_on_test"])
    m = nat_metrics(con)
    test = []
    for k in SMALL:
        for v in lv.loc[lv["used_on_test"] == 1, "version"]:
            name = f"A-{k}/{v}"
            if name in m.index:
                r = m.loc[name]
                test.append({"model": k, "layer_version": v, "run_name": name, "defect_free": r["defect_free"],
                             "acceptable": r["acceptable"], "qi": r["qi"], "jis": r["jis"]})
    return clean({"primary": primary(con), "final_layer": final_layer(con), "dev": rows, "layers": records(lv),
                  "test": test})


def calibration(con, bins: int) -> dict:
    p = to_num(read(con, "predictions", "split = ?", cols="key, model, tag_conf_json", params=(NAT,)), [])
    gold = emails(con).set_index("key")["tags"].to_dict()
    out = {}
    for model, g in p.groupby("model"):
        conf, lab = [], []
        for r in g.itertuples():
            tc = json.loads(r.tag_conf_json) if isinstance(r.tag_conf_json, str) else {}
            gs = set(gold.get(r.key, []))
            for t, c in tc.items():
                conf.append(float(c))
                lab.append(1.0 if t in gs else 0.0)
        conf_a, lab_a = np.asarray(conf), np.asarray(lab)
        idx = np.minimum((conf_a * bins).astype(int), bins - 1)
        rows, ece = [], 0.0
        for b in range(bins):
            sel = idx == b
            n = int(sel.sum())
            if n:
                mc, fr = float(conf_a[sel].mean()), float(lab_a[sel].mean())
                ece += n / len(conf_a) * abs(fr - mc)
                rows.append({"bin": b, "low": b / bins, "high": (b + 1) / bins, "n": n, "mean_conf": mc, "freq": fr})
        out[str(model)] = {"pairs": int(len(conf_a)), "ece": ece, "bins": rows}
    return out


def classification(con) -> dict:
    c = doc(con, "classification_test")
    cls = {}
    for k in CLASSIFIERS:
        x = c["classifiers"].get(k)
        if not x:
            continue
        t, s = x.get("tags") or {}, x.get("situations") or {}
        cls[k] = {"label": CLASSIFIERS[k], "micro_f1": t.get("micro_f1"), "macro_f1": t.get("macro_f1"),
                  "subset_accuracy": t.get("subset_accuracy"), "hamming_loss": t.get("hamming_loss"),
                  "tag_f1": {tag: v.get("f1") for tag, v in sorted((t.get("per_label") or {}).items())},
                  "tag_support": {tag: v.get("support") for tag, v in sorted((t.get("per_label") or {}).items())},
                  "situation_f1": {sit: v.get("f1") for sit, v in sorted(s.items()) if isinstance(v, dict)},
                  "prompt_version": x.get("prompt_version"), "model": x.get("model"),
                  "cost_common_usd_per_email": x.get("cost_common_usd_per_email")}
    routers = {r["config_id"]: json.loads(r["json"]) for r in read(con, "routers").to_dict("records")}
    routing = [{"run_name": k, **v} for k, v in sorted(c.get("routing", {}).items(), key=lambda x: run_key(x[0]))]
    return clean({"classifiers": cls, "routing": routing,
                  "routers": {k: {"router": v.get("router"), "classifier_prompt": v.get("classifier_prompt"),
                                  "model": v.get("model"), "max_tag_sections": v.get("max_tag_sections")}
                              for k, v in sorted(routers.items())},
                  "calibration": calibration(con, int(DCFG()["calibration_bins"]))})


def pareto(points: list[dict], x: str, y: str) -> list[str]:
    """Runs not dominated on (lower x, higher y)."""
    out = []
    for p in points:
        if p.get(x) is None or p.get(y) is None:
            continue
        dominated = any(q is not p and q.get(x) is not None and q.get(y) is not None and q[x] <= p[x] and q[y] >= p[y]
                        and (q[x] < p[x] or q[y] > p[y]) for q in points)
        if not dominated:
            out.append(p["run_name"])
    return sort_runs(out)


def cost_quality(con) -> dict:
    m = nat_metrics(con)
    cm = read(con, "p8_cost_model_results")
    base = cm[cm["scenario"] == "base"].set_index("run_name")
    pe = primary(con)
    pts = []
    for name in sort_runs(m.index):
        r = m.loc[name]
        pts.append(clean({"run_name": name, "label": run_label(name), "api_usd": r["cost_common_per_email"],
                          "api_per_acceptable_usd": r["cost_common_per_acceptable"], "acceptable": r["acceptable"],
                          "defect_free": r["defect_free"], "qi": r["qi"],
                          "cost_model_chf": base.loc[name, "total_chf"] if name in base.index else None}))
    sens = []
    scen = [s for s in cm["scenario"].drop_duplicates()]
    for name in sort_runs(cm["run_name"]):
        g = cm[cm["run_name"] == name].set_index("scenario")
        main = [s for s in scen if s != "auto_send_exploratory" and s in g.index]
        sens.append(clean({"run_name": name, **{s: g.loc[s, "total_chf"] for s in scen if s in g.index},
                           "rank_base": g.loc["base", "rank"] if "base" in g.index else None,
                           "rank_min": int(g.loc[main, "rank"].min()), "rank_max": int(g.loc[main, "rank"].max())}))
    b0 = cm[cm["scenario"] == "base"].iloc[0]
    return clean({"primary": pe, "points": pts, "pareto": {pe: pareto(pts, "api_usd", pe),
                                                            "acceptable": pareto(pts, "api_usd", "acceptable")},
                  "scenarios": scen, "sensitivity": sens,
                  "base_params": {"review_minutes": b0["review_minutes"], "correction_minutes": b0["correction_minutes"],
                                  "hourly_rate_chf": b0["hourly_rate_chf"]},
                  "fixed": records(read(con, "p8_fixed_costs")),
                  "base_rows": records(cm[cm["scenario"] == "base"][["run_name", "api_usd", "api_chf", "acceptable",
                                                                     "auto_share", "total_chf", "rank"]])})


def checks_ok(rc: pd.DataFrame) -> dict:
    """Every deterministic check counted in JIS and every format check passed (conventions excluded)."""
    rc = to_num(rc.copy(), ["in_jis", "passed"])
    r = rc[(rc["in_jis"] == 1) | (rc["type"] == "format")]
    return r.groupby("key")["passed"].apply(lambda s: bool(np.all(s == 1))).to_dict()


def signal_frame(con) -> pd.DataFrame:
    """The automatic-sending signal of A-6L with the final layer on every test email: routing confidence, escalation
    flag, deterministic checks and the endpoints (the same signal as Phase 8)."""
    fin = final_layer(con)
    cfg = "A-6L"
    fl = to_num(read(con, "p8_auto_send_flags"), ["conf", "sent", "sent_exploratory"])
    rs = to_num(read(con, "responses", "config_id = ? AND layer_version = ?", cols="key, split, sample_index, system_error, "
                     "needs_escalation", params=(cfg, fin)), ["sample_index", "system_error", "needs_escalation"])
    rs = rs[rs["sample_index"] == 0]
    rv = to_num(read(con, "reviews", "config_id = ? AND layer_version = ?", cols="key, sample_index, defect_free, acceptable",
                     params=(cfg, fin)), ["sample_index", "defect_free", "acceptable"])
    rv = rv[rv["sample_index"] == 0].set_index("key")
    rc = to_num(read(con, "rule_checks", "config_id = ? AND layer_version = ?", cols="key, sample_index, type, passed, in_jis",
                     params=(cfg, fin)), ["sample_index"])
    ok = checks_ok(rc[rc["sample_index"] == 0])
    conf = fl.set_index("key")["conf"].to_dict()
    qt = emails(con).set_index("key")["query_type"].to_dict()
    rows = []
    for r in rs.itertuples():
        se = bool(r.system_error == 1)
        rows.append({"key": r.key, "split": r.split, "query_type": qt.get(r.key), "conf": float(conf.get(r.key, 0.0)),
                     "escalation": True if se else bool(r.needs_escalation == 1),
                     "checks_ok": bool(ok.get(r.key, True)) and not se, "system_error": se,
                     "defect_free": (not se) and r.key in rv.index and bool(rv.loc[r.key, "defect_free"] == 1),
                     "acceptable": (not se) and r.key in rv.index and bool(rv.loc[r.key, "acceptable"] == 1)})
    out = pd.DataFrame(rows).sort_values("key").reset_index(drop=True)
    flags = fl.set_index("key")
    out["sent"] = out["key"].map(flags["sent"]).fillna(0).astype(int)
    out["sent_exploratory"] = out["key"].map(flags["sent_exploratory"]).fillna(0).astype(int)
    return out


def simulate_sending(sig: pd.DataFrame, thresholds: dict, endpoint: str) -> dict:
    """Coverage and rates among the emails sent at the given threshold per query type (None = never sent)."""
    out = {}
    for q in [*QTYPES, "all"]:
        d = sig if q == "all" else sig[sig["query_type"] == q]
        if q == "all":
            sent = pd.Series([_sent(r, thresholds.get(r.query_type)) for r in d.itertuples()], index=d.index, dtype=bool)
        else:
            sent = pd.Series([_sent(r, thresholds.get(q)) for r in d.itertuples()], index=d.index, dtype=bool)
        s = d[sent]
        out[q] = clean({"emails": int(len(d)), "sent": int(len(s)), "coverage": (len(s) / len(d)) if len(d) else None,
                        "rate_sent": float(s[endpoint].mean()) if len(s) else None,
                        "rate_sent_acceptable": float(s["acceptable"].mean()) if len(s) else None})
    return out


def _sent(r, t) -> bool:
    return t is not None and not (isinstance(t, float) and math.isnan(t)) and r.conf >= float(t) and not r.escalation \
        and r.checks_ok


def auto_send(con) -> dict:
    a = read(con, "p8_auto_send")
    sig = signal_frame(con)
    nat = sig[sig["split"] == NAT]
    pe = primary(con)
    step = float(config.experiments_cfg()["analysis"]["auto_send"]["threshold_grid_step"])
    grid = [round(i * step, 10) for i in range(int(round(1 / step)) + 1)]
    curve = []
    for q in QTYPES:
        d = nat[nat["query_type"] == q]
        base = d[(~d["escalation"]) & d["checks_ok"]]
        for t in grid:
            s = base[base["conf"] >= t]
            curve.append(clean({"query_type": q, "threshold": t, "emails": int(len(d)), "sent": int(len(s)),
                                "coverage": len(s) / len(d) if len(d) else None,
                                "rate_primary": float(s[pe].mean()) if len(s) else None,
                                "rate_acceptable": float(s["acceptable"].mean()) if len(s) else None}))
    thr = {}
    for rule in a["rule"].drop_duplicates():
        g = a[(a["rule"] == rule) & (a["query_type"] != "all")]
        thr[rule] = {r["query_type"]: clean(r["threshold"]) for r in g.to_dict("records")}
    return clean({"primary": pe, "config": "A-6L/" + final_layer(con), "rows": records(a), "thresholds": thr,
                  "test_curve": curve, "signal_emails": int(len(nat)),
                  "signal": {"escalation": int(nat["escalation"].sum()), "checks_failed": int((~nat["checks_ok"]).sum()),
                             "system_errors": int(nat["system_error"].sum())}})


# --------------------------------------------------------------------------------------------
# Case explorer
# --------------------------------------------------------------------------------------------

# (id, rule): categories of the case explorer; every category but `aggressive_tone` holds natural test emails.
CASE_CATEGORIES = [
    ("whole_layer_beats_strong", "GPT-6 Luna with the whole layer (F-6L, final layer) acceptable, GPT-6 Sol with the "
                                 "document only (D-6S) not"),
    ("both_acceptable", "F-6L (final layer) and D-6S both acceptable"),
    ("helps", "A-6L with the final layer acceptable, D-6L not"),
    ("no_difference", "every small model has the same acceptable and defect-free outcome with and without the "
                      "architecture"),
    ("hurts", "D-6L acceptable, A-6L with the final layer not"),
    ("aggressive_tone", "rewrites of the test stress set (aggressive tone)"),
    ("other_department", "natural emails for another department"),
]
CASE_IDS = [c[0] for c in CASE_CATEGORIES]
# The demo emails of the presentation: the first email of each of these categories in the seeded order.
DEMO = ["whole_layer_beats_strong", "both_acceptable", "aggressive_tone"]


def case_categories(con, f: pd.DataFrame) -> dict[str, list[str]]:
    """Every test email's categories (rules in `CASE_CATEGORIES`)."""
    fin = final_layer(con)
    acc = f.pivot_table(index="key", columns="run_name", values="acceptable", aggfunc="first")
    dfr = f.pivot_table(index="key", columns="run_name", values="defect_free", aggfunc="first")
    em = emails(con).set_index("key")
    out: dict[str, list[str]] = {}
    for k in sorted(em.index):
        cats = []
        if em.loc[k, "split"] == STRESS:
            cats.append("aggressive_tone")
        else:
            row_a, row_d = acc.loc[k], dfr.loc[k]
            fl, st = row_a.get(f"F-6L/{fin}"), row_a.get("D-6S/none")
            if fl == 1 and st == 0:
                cats.append("whole_layer_beats_strong")
            if fl == 1 and st == 1:
                cats.append("both_acceptable")
            a, d = row_a.get(f"A-6L/{fin}"), row_a.get("D-6L/none")
            if a == 1 and d == 0:
                cats.append("helps")
            if all(row_a.get(f"A-{m}/{fin}") == row_a.get(f"D-{m}/none") and row_d.get(f"A-{m}/{fin}") == row_d.get(f"D-{m}/none")
                   for m in SMALL):
                cats.append("no_difference")
            if a == 0 and d == 1:
                cats.append("hurts")
            if "other_department" in em.loc[k, "situation_list"]:
                cats.append("other_department")
        out[k] = cats
    return out


def select_cases(con, f: pd.DataFrame) -> dict:
    """Selection rule of the static case explorer: a seeded order of all test emails; the first emails of each
    category in that order, then up to `per_stratum` natural emails per query type x situation stratum, up to
    `max_cases` in total. The first selected email of each category in `DEMO` is a demo email of the presentation."""
    cfg = DCFG()["cases"]
    seed = int(config.experiments_cfg()["seeds"]["global"]) + int(cfg["seed_offset"])
    em = emails(con).set_index("key")
    keys = sorted(em.index)
    perm = [keys[i] for i in np.random.RandomState(seed).permutation(len(keys))]
    cats = case_categories(con, f)
    chosen: list[tuple[str, str]] = []
    seen: set[str] = set()
    cap = int(cfg["max_cases"])
    for cat in CASE_IDS:
        take = int(cfg[cat])
        for k in perm:
            if take <= 0 or len(chosen) >= cap:
                break
            if cat in cats[k] and k not in seen:
                chosen.append((k, cat))
                seen.add(k)
                take -= 1
    for q in QTYPES:
        for s in SITUATIONS[:3]:
            take = int(cfg["per_stratum"])
            for k in perm:
                if take <= 0 or len(chosen) >= cap:
                    break
                if k not in seen and em.loc[k, "split"] == NAT and em.loc[k, "query_type"] == q and em.loc[k, "situation"] == s:
                    chosen.append((k, f"stratum {q} / {s}"))
                    seen.add(k)
                    take -= 1
    demo = {cat: next((k for k, c in chosen if c == cat), None) for cat in DEMO}
    available = {c: sum(1 for k in keys if c in cats[k]) for c in CASE_IDS}
    return {"seed": seed, "rule": {k: cfg[k] for k in sorted(cfg)}, "available": available, "demo": demo, "demo_order": DEMO,
            "categories": [{"id": c, "rule": r} for c, r in CASE_CATEGORIES],
            "selected": [{"key": k, "split": em.loc[k, "split"], "selected_as": c, "categories": cats[k],
                          "query_type": em.loc[k, "query_type"], "situation": em.loc[k, "situation"]} for k, c in chosen]}


def case(con, key: str) -> dict:
    em = read(con, "emails", "key = ?", params=(key,))
    if em.empty:
        raise KeyError(key)
    e = em.iloc[0]
    pr = read(con, "predictions", "key = ?", cols="model, tags_pred, situations_pred, primary_tag", params=(key,))
    rt = read(con, "routing", "key = ?", cols="config_id, tags, situations", params=(key,))
    rs = to_num(read(con, "responses", "key = ?", cols="config_id, layer_version, sample_index, response, needs_escalation, "
                     "info_requested, items_applied, system_error, final_problem", params=(key,)),
                ["sample_index", "needs_escalation", "system_error"])
    rv = to_num(read(con, "reviews", "key = ?", cols="config_id, layer_version, sample_index, acceptable, defect_free, qi, "
                     + ", ".join(DIMENSIONS) + ", errors, unsupported_claims, improvement_note, corrected_response, "
                     "correction_source", params=(key,)), ["sample_index", "acceptable", "defect_free", "qi", *DIMENSIONS])
    js = to_num(read(con, "jis", "key = ?", cols="config_id, layer_version, sample_index, jis", params=(key,)),
                ["sample_index", "jis"])
    rs = rs[rs["sample_index"] == 0]
    rv = rv[rv["sample_index"] == 0].set_index(["config_id", "layer_version"])
    js = js[js["sample_index"] == 0].set_index(["config_id", "layer_version"])
    runs = []
    for r in sorted(rs.to_dict("records"), key=lambda x: run_key(f"{x['config_id']}/{x['layer_version']}")):
        ix = (r["config_id"], r["layer_version"])
        se = bool(r["system_error"] == 1)
        v = rv.loc[ix] if ix in rv.index else None
        runs.append(clean({
            "run_name": f"{r['config_id']}/{r['layer_version']}", "system_error": se,
            "response": r["response"] if not se else None, "needs_escalation": bool(r["needs_escalation"] == 1),
            "info_requested": jlist(r["info_requested"]), "items_applied": jlist(r["items_applied"]),
            "problem": r["final_problem"] or None,
            "acceptable": None if v is None or se else bool(v["acceptable"] == 1),
            "defect_free": None if v is None or se else bool(v["defect_free"] == 1),
            "qi": None if v is None or se else v["qi"],
            "scores": {} if v is None or se else {d: v[d] for d in DIMENSIONS},
            "jis": js.loc[ix, "jis"] if ix in js.index else None,
            "errors": [] if v is None else [x for x in jlist(v["errors"]) if isinstance(x, dict)],
            "unsupported_claims": [] if v is None else [x for x in jlist(v["unsupported_claims"]) if isinstance(x, dict)],
            "improvement_note": None if v is None else (v["improvement_note"] or None),
            "corrected_response": None if v is None else (v["corrected_response"] or None),
            "correction_source": None if v is None else (v["correction_source"] or None)}))
    return clean({"key": key, "split": e["split"], "subject": e["subject"], "body": e["body"], "queue": e["queue"],
                  "priority": e["priority"], "query_type": e["query_type"], "situation": e["situation"],
                  "tags_gold": jlist(e["tags_gold"]), "situations": jlist(e["situations"]),
                  "predictions": [{"classifier": p["model"], "label": CLASSIFIERS.get(p["model"], p["model"]),
                                   "tags": jlist(p["tags_pred"]), "situations": jlist(p["situations_pred"]),
                                   "primary": p["primary_tag"]}
                                  for p in sorted(pr.to_dict("records"), key=lambda x: list(CLASSIFIERS).index(x["model"])
                                                  if x["model"] in CLASSIFIERS else 9)],
                  "routing": [{"config_id": x["config_id"], "tags": jlist(x["tags"]), "situations": jlist(x["situations"])}
                              for x in sorted(rt.to_dict("records"), key=lambda x: run_key(x["config_id"] + "/"))],
                  "runs": runs})


def cases(con, f: pd.DataFrame) -> dict:
    sel = select_cases(con, f)
    return clean({"selection": sel, "cases": [case(con, s["key"]) for s in sel["selected"]]})


def build_views(con) -> dict:
    f = email_frame(con)
    return clean({"meta": meta(con), "overview": overview(con, f), "verdicts": verdicts(con), "groups": groups(con),
                  "coverage": coverage(con), "model_gap": model_gap(con), "consistency": consistency(con),
                  "volume": volume(con), "errors": errors(con), "evolution": evolution(con),
                  "classification": classification(con), "cost_quality": cost_quality(con), "auto_send": auto_send(con),
                  "cases": cases(con, f)})
