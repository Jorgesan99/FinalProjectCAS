"""The dashboard view "Within-generation comparison (exploratory)", added by Phase 10 and rebuilt by Phase 11.

It reads only the `p10_*` tables of `results/results.sqlite` (written by `src/analysis/exploratory.py`) and is shared
by the static page (`src/dashboard/static.py`, as an extra view) and the Streamlit app. The cost shown is the generation
cost per reply (common price basis).
"""
from __future__ import annotations

import html
import sqlite3

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src import config

VID = "within_generation"
TITLE = "Within-generation comparison (exploratory)"
PURPOSE = ("Exploratory analysis of the same test results, defined after the confirmatory analysis: model generation against "
           "the structure added to the prompt, the GPT-6 configurations against each other, tokens and the generation cost "
           "per reply. Every sentence is the rule-based statement of its contrast (Holm correction within the exploratory "
           "family); the pre-registered verdicts are in the Verdicts view and are unchanged.")
TABLES = ["p10_summary", "p10_exploratory_contrasts", "p10_generation_dominance", "p10_tokens", "p10_gap_closure",
          "p10_cost", "p10_statements"]
COLORS = {"GPT-4.1 mini": "#8c6d31", "GPT-5.4 mini": "#6b6ecf", "GPT-6 Luna": "#17becf", "GPT-6 Sol": "#d62728"}


def _con():
    return sqlite3.connect(f"file:{config.path('results', 'results.sqlite')}?mode=ro", uri=True)


def available(con=None) -> bool:
    own = con is None
    con = con or _con()
    try:
        have = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        return all(t in have for t in TABLES)
    finally:
        if own:
            con.close()


def _records(df: pd.DataFrame) -> list[dict]:
    return [{k: (None if (isinstance(v, float) and v != v) else v) for k, v in r.items()} for r in df.to_dict(orient="records")]


def view_data(con=None) -> dict | None:
    own = con is None
    con = con or _con()
    try:
        if not available(con):
            return None
        q = lambda t: _records(pd.read_sql(f'select * from "{t}"', con))  # noqa: E731
        c = pd.read_sql("select * from p10_exploratory_contrasts", con)
        keep = c[(c["group"] == "within") | (c["family_contrast"].astype(bool))]
        st = pd.read_sql("select * from p10_statements", con)
        support = _records(st[st["kind"] == "support"])
        gaps = q("p10_gap_closure")
        return {"summary": q("p10_summary"), "contrasts": _records(keep.drop(columns=["short"])),
                "dominance": q("p10_generation_dominance"), "tokens": q("p10_tokens"), "gap_closure": gaps,
                "gap_statements": _records(st[st["kind"] == "gap_closure"].drop_duplicates("text")),
                "cost": q("p10_cost"), "support": support}
    finally:
        if own:
            con.close()


def figures(v: dict) -> list[tuple[str, str, go.Figure]]:
    out = []
    s = v["summary"]
    f = make_subplots(rows=1, cols=2, subplot_titles=("Acceptable (usable) replies", "Defect-free replies"))
    for g, col in COLORS.items():
        pts = [r for r in s if r["generation"] == g]
        for k, ep in enumerate(("acceptable", "defect_free"), start=1):
            f.add_trace(go.Scatter(x=[r["gen_cost"] for r in pts], y=[100 * r[ep] for r in pts], mode="markers+text",
                                   text=[r["label"] for r in pts], textposition="top center", name=g, legendgroup=g,
                                   showlegend=(k == 1), marker={"color": col, "size": 10}), row=1, col=k)
    f.update_xaxes(title_text="Generation cost per reply (USD, common price basis, log scale)", type="log")
    f.update_yaxes(title_text="%")
    f.update_layout(height=460, margin={"t": 60, "l": 50, "r": 20, "b": 50},
                    title="Quality against generation cost, by model generation (exploratory)")
    out.append(("x-generation", "Quality against generation cost", f))
    final = [r for r in s if r["run_name"].startswith(("D-6L/", "A-6L/", "F-6L/", "D-6S/", "F-6S/"))]
    order = {"D-6L": 0, "A-6L": 1, "F-6L": 2, "D-6S": 3, "F-6S": 4}
    final = [r for r in final if not (r["run_name"].startswith("A-6L/") and r["run_name"] != _final_a(s))]
    final.sort(key=lambda r: order[r["run_name"].split("/")[0]])
    f2 = make_subplots(rows=1, cols=4, subplot_titles=("Acceptable (%)", "Defect-free (%)", "QI", "JIS (%)"))
    for k, ep in enumerate(("acceptable", "defect_free", "qi", "jis"), start=1):
        m = 1 if ep == "qi" else 100
        f2.add_trace(go.Bar(x=[r["label"] for r in final], y=[m * r[ep] for r in final],
                            error_y={"type": "data", "symmetric": False, "array": [m * (r[f"{ep}_hi"] - r[ep]) for r in final],
                                     "arrayminus": [m * (r[ep] - r[f"{ep}_lo"]) for r in final]},
                            marker={"color": ["#17becf", "#1f77b4", "#2ca02c", "#d62728", "#9467bd"][:len(final)]}, showlegend=False),
                     row=1, col=k)
    f2.update_layout(height=420, margin={"t": 60, "l": 40, "r": 20, "b": 60}, title="Within GPT-6, with 95% intervals (exploratory)")
    out.append(("x-within", "Within GPT-6", f2))
    t = v["tokens"]
    f3 = go.Figure()
    f3.add_trace(go.Bar(x=[r["run_name"] for r in t], y=[r["visible_out_mean"] for r in t], name="visible output"))
    f3.add_trace(go.Bar(x=[r["run_name"] for r in t], y=[r["tokens_reasoning_mean"] for r in t], name="reasoning"))
    f3.update_layout(barmode="stack", height=400, title="Output tokens per reply, reasoning shown apart (exploratory)",
                     margin={"t": 60, "l": 50, "r": 20, "b": 80})
    out.append(("x-tokens", "Tokens per reply", f3))
    return out


def _final_a(s: list[dict]) -> str:
    a = sorted(r["run_name"] for r in s if r["run_name"].startswith("A-6L/"))
    return a[-1] if a else ""


def _e(x) -> str:
    return html.escape(str(x))


def _tbl(head: list[str], rows: list[list]) -> str:
    h = "".join(f"<th>{_e(c)}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{_e(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="tw"><table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>'


def tables_html(v: dict) -> str:
    st = "".join(f"<li>{_e(c['statement'])}</li>" for c in v["contrasts"] if c["group"] == "within")
    fam = "".join(f"<li>{_e(c['statement'])}</li>" for c in v["contrasts"] if c["group"] != "within")
    gaps = "".join(f"<li>{_e(g['text'])}</li>" for g in v["gap_statements"])
    sup = "".join(f"<li>{_e(s['text'])}</li>" for s in v["support"])
    dom = _tbl(["GPT-6 Luna configuration", "Older configuration", "Older better on", "GPT-6 Luna better on", "Older costs more",
                "Dominated"], [[d["luna"], d["older"], d["older_better_on"] or "none", d["luna_better_on"] or "none",
                                "yes" if d["older_costs_more"] else "no", "yes" if d["dominated"] else "no"] for d in v["dominance"]])
    tok = _tbl(["Configuration", "Effort", "Input", "Cached", "Output", "Reasoning", "Visible output", "API USD per reply (spent)",
                "API USD per reply (common basis)"],
               [[r["run_name"], r["effort"], f"{r['tokens_in_mean']:.0f}", f"{r['tokens_cached_mean']:.0f}",
                 f"{r['tokens_out_mean']:.0f}", f"{r['tokens_reasoning_mean']:.0f}", f"{r['visible_out_mean']:.0f}",
                 f"{r['api_usd_spent_mean']:.5f}", f"{r['api_usd_common_mean']:.5f}"] for r in v["tokens"]])
    cost = _tbl(["Configuration", "Generation USD per reply", "Generation USD per acceptable reply", "Spent USD per reply",
                 "Rank (per reply)"],
                [[r["run_name"], f"{r['gen_usd_per_reply']:.5f}",
                  "" if r["gen_usd_per_acceptable"] is None else f"{r['gen_usd_per_acceptable']:.5f}",
                  f"{r['spent_usd_per_reply']:.5f}", r["rank"]] for r in v["cost"]])
    return (f"<h3>Within GPT-6</h3><ul>{st}</ul><h3>Gap closure</h3><ul>{gaps}</ul>"
            f"<h3>GPT-6 Luna without the layer vs older models with the architecture</h3><ul>{fam}</ul>"
            f"<h3>Refined hypothesis</h3><ul>{sup}</ul><h3>Dominance (model generation)</h3>{dom}"
            f"<h3>Tokens and reasoning per reply</h3>{tok}<h3>Generation cost (common price basis)</h3>{cost}")
