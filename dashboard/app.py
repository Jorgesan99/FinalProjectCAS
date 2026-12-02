"""Streamlit app of the analysis dashboard.

The views of the static dashboard with sidebar filters (configuration, layer version, split, query type, situation,
tag, queue, priority), an automatic-sending threshold simulator and a case explorer over every test email, with the
whole-layer configurations of Phase 11 and the view "Document vs whole layer (four models)". The cost of a
configuration is its generation cost. Like the static dashboard, the app reads only `results/results.sqlite`.

Run from the project folder: `python3 -B -m src.cli dashboard` (or `streamlit run dashboard/app.py` inside the
project's virtual environment).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from src.dashboard import data as D  # noqa: E402
from src.dashboard import plots as PL  # noqa: E402
from src.dashboard import exploratory_view as XV  # noqa: E402
from src.dashboard import extension as E  # noqa: E402

st.set_page_config(page_title="CAS project dashboard", layout="wide")


@st.cache_resource
def connection():
    """results.sqlite, with the Phase 11 configurations added to the tables of the Phase 9 views when they exist."""
    return D.connect(E.union_db()) if E.available() else D.connect()


@st.cache_data(show_spinner="Reading results/results.sqlite ...")
def load() -> dict:
    c = connection()
    views = E.views11() if E.available() else D.build_views(c)
    return {"views": views, "frame": D.email_frame(c), "signal": D.signal_frame(c)}


@st.cache_data(show_spinner=False)
def load_whole_layer():
    """The Phase 11 view (document vs whole layer, four models), read only from the p11_* tables."""
    return E.view_data()


@st.cache_data(show_spinner=False)
def load_exploratory():
    """The Phase 10 view (within-generation comparison, exploratory), read only from the p10_* tables."""
    return XV.view_data()


@st.cache_data(show_spinner=False)
def load_case(key: str) -> dict:
    return D.case(connection(), key)


def show(figs) -> None:
    for _fid, _title, fig in figs:
        st.plotly_chart(fig)


def table(rows, cols=None) -> None:
    df = pd.DataFrame(rows)
    if cols:
        df = df[[c for c in cols if c in df.columns]]
    st.dataframe(df, hide_index=True)


data = load()
V = data["views"]
F = data["frame"]
META = V["meta"]
PE = META["primary"]

labels = [t for _i, t, _p in D.VIEWS]
XDATA = load_exploratory()
if XDATA is not None:
    labels.append(XV.TITLE)
WDATA = load_whole_layer()
if WDATA is not None:
    labels.append(E.TITLE)
view = st.sidebar.radio("View", labels, key="view")
if view == E.TITLE:
    st.title(view)
    st.caption(E.PURPOSE)
    for _fid, _title, fig in E.figures(WDATA):
        st.plotly_chart(fig, use_container_width=True)
    st.markdown(E.tables_html(WDATA), unsafe_allow_html=True)
    st.stop()
if view == XV.TITLE:
    st.title(view)
    st.caption(XV.PURPOSE)
    for _fid, _title, fig in XV.figures(XDATA):
        st.plotly_chart(fig, use_container_width=True)
    st.markdown(XV.tables_html(XDATA), unsafe_allow_html=True)
    st.stop()
vid = D.VIEW_IDS[labels.index(view)]

st.sidebar.markdown("### Filters")
runs = D.sort_runs(F["run_name"].unique())
sel_runs = st.sidebar.multiselect("Configurations", runs, default=runs, key="runs")
layers = sorted(F["layer_version"].unique())
sel_layers = st.sidebar.multiselect("Layer version", layers, default=layers, key="layers")
split_label = st.sidebar.radio("Split", ["Natural test emails", "Stress set"], key="split")
SPLIT = D.NAT if split_label.startswith("Natural") else D.STRESS
sel_qt = st.sidebar.multiselect("Query type", D.QTYPES, default=D.QTYPES, key="qtypes")
sel_sit = st.sidebar.multiselect("Situation", D.SITUATIONS, default=D.SITUATIONS, key="situations")
all_tags = sorted({t for lst in F["tags"] for t in lst})
sel_tags = st.sidebar.multiselect("Tag (any of; empty = all)", all_tags, default=[], key="tags")
queues = sorted(F["queue"].dropna().unique())
sel_queue = st.sidebar.multiselect("Queue", queues, default=queues, key="queues")
prios = sorted(F["priority"].dropna().unique())
sel_prio = st.sidebar.multiselect("Priority", prios, default=prios, key="priorities")


def email_mask(df: pd.DataFrame) -> pd.Series:
    sits = df["situation_list"].map(lambda s: set(s) if len(s) else {"none"})
    m = (df["split"] == SPLIT) & df["query_type"].isin(sel_qt) & df["queue"].isin(sel_queue) & df["priority"].isin(sel_prio)
    m &= sits.map(lambda s: bool(s & set(sel_sit)))
    if sel_tags:
        m &= df["tags"].map(lambda t: bool(set(t) & set(sel_tags)))
    return m


FF = F[email_mask(F) & F["run_name"].isin(sel_runs) & F["layer_version"].isin(sel_layers)]

st.title(view)
st.caption(dict((i, p) for i, _t, p in D.VIEWS)[vid])
st.caption(f"Data: {META['source']} · primary endpoint {PE} · final layer {META['final_layer']} · "
           f"{len(FF['key'].unique())} emails and {len(FF['run_name'].unique())} runs selected")

if vid == "overview":
    agg = D.aggregate(FF)
    if agg.empty:
        st.info("No email matches the filters.")
    else:
        show(PL.overview({"rows": D.records(agg), "generation_cost_only": V["overview"].get("generation_cost_only")}, SPLIT))
        table(D.records(agg), ["run_name", "n", "valid", "system_errors", "acceptable", "defect_free", "qi", "jis",
                               "convention_compliance", "cost_common_per_email", "cost_common_per_acceptable"])
        st.caption("Computed from the per-email results of the selected emails; without filters the values equal the "
                   "Phase 7 table `metrics_by_config` (the static dashboard adds the 95% intervals).")

elif vid == "verdicts":
    v = V["verdicts"]
    st.markdown(f"**Overall verdict on the hypothesis: {v['verdicts']['overall']['verdict'].replace('_', ' ')}** "
                f"({v['verdicts']['overall']['robustness']})")
    show(PL.verdicts(v))
    if v.get("cost_model_note"):
        st.caption(v["cost_model_note"])
    table(v["table"])
    table(v["family"], ["id", "hypothesis", "contrast", "endpoint", "estimate", "ci", "p", "p_holm", "result", "robustness"])

elif vid == "groups":
    rows = []
    for kind in ("query_type", "situation", "tag"):
        if kind == "situation":
            ex = FF.assign(group=FF["situation_list"].map(lambda s: list(s) if len(s) else ["none"])).explode("group")
        elif kind == "tag":
            ex = FF.assign(group=FF["tags"]).explode("group")
        else:
            ex = FF.assign(group=FF["query_type"])
        for (run, g), d in ex.groupby(["run_name", "group"]):
            rows.append({"kind": kind, "run_name": run, "group": g, "n": len(d), PE: d[PE].mean(),
                         "acceptable": d["acceptable"].mean()})
    gdf = pd.DataFrame(rows)
    if gdf.empty:
        st.info("No email matches the filters.")
    else:
        for kind in ("query_type", "situation", "tag"):
            sub = D.records(gdf[gdf["kind"] == kind])
            show([PL._heat(sub, kind, PE, f"{PE} rate by configuration and {kind.replace('_', ' ')} (filtered)", f"g-{kind}")])
    show([f for f in PL.groups(V["groups"]) if f[0] == "groups-value-classes"])
    table([{k: x for k, x in r.items() if not k.endswith("_chf")} for r in V["groups"]["value_classes"] if r["model"] == "pooled"])
    table(V["groups"]["combo"])

elif vid == "coverage":
    v = dict(V["coverage"], rows=[r for r in V["coverage"]["rows"] if r["run_name"] in sel_runs])
    show(PL.coverage(v))
    table(v["rows"])

elif vid == "model_gap":
    show(PL.model_gap(V["model_gap"]))
    table([{"model": r["label"], **{f"{k} {s}": (r.get(s) or {}).get(k) for s in ("D", "A_v1", "A_final")
                                    for k in (PE, "acceptable")}} for r in V["model_gap"]["rows"]])

elif vid == "consistency":
    show(PL.consistency(V["consistency"]))
    table([{"run_name": k, **x} for k, x in V["consistency"]["summary"]["runs"].items()])

elif vid == "volume":
    em = FF.drop_duplicates("key")
    c1, c2 = st.columns(2)
    c1.metric("Emails selected", len(em))
    c2.metric("Natural / stress emails in the database", f"{META['emails'][D.NAT]} / {META['emails'][D.STRESS]}")
    show(PL.volume(V["volume"]))

elif vid == "errors":
    v = dict(V["errors"], rates=[r for r in V["errors"]["rates"] if r["run_name"] in sel_runs])
    show(PL.errors(v))
    table(V["errors"]["top_unsupported"])

elif vid == "evolution":
    show(PL.evolution(V["evolution"]))
    table(V["evolution"]["dev"])
    table(V["evolution"]["layers"])

elif vid == "classification":
    show(PL.classification(V["classification"]))
    table([{"classifier": c["label"], "micro_f1": c["micro_f1"], "macro_f1": c["macro_f1"],
            "subset_accuracy": c["subset_accuracy"], "ece": V["classification"]["calibration"].get(k, {}).get("ece")}
           for k, c in V["classification"]["classifiers"].items()])
    table(V["classification"]["routing"])

elif vid == "cost_quality" and V["cost_quality"].get("generation_cost_only"):
    show(PL.cost_quality(V["cost_quality"]))
    table([p for p in V["cost_quality"]["points"] if p["run_name"] in sel_runs],
          ["run_name", "api_usd", "api_per_acceptable_usd", "acceptable", "defect_free", "qi"])
    st.caption("The cost of a configuration is its generation cost: the API cost of the calls that produce its replies "
               "(generation, plus classification for the architecture configurations) at the common price basis.")

elif vid == "cost_quality":
    show(PL.cost_quality(V["cost_quality"]))
    st.subheader("Cost-model simulator")
    bp = V["cost_quality"]["base_params"]
    c1, c2, c3 = st.columns(3)
    rev = c1.slider("Review minutes per email", 0.0, 10.0, float(bp["review_minutes"]), 0.5, key="review")
    cor = c2.slider("Correction minutes per non-acceptable reply", 0.0, 20.0, float(bp["correction_minutes"]), 0.5,
                    key="correction")
    rate = c3.slider("Hourly rate (CHF)", 10.0, 150.0, float(bp["hourly_rate_chf"]), 5.0, key="rate")
    sim = pd.DataFrame(V["cost_quality"]["base_rows"])
    sim["review_chf"] = (1 - sim["auto_share"]) * rev / 60 * rate
    sim["correction_chf"] = (1 - sim["acceptable"]) * cor / 60 * rate
    sim["total_chf"] = sim["api_chf"] + sim["review_chf"] + sim["correction_chf"]
    sim["rank"] = sim["total_chf"].rank(method="min").astype(int)
    sim = sim[sim["run_name"].isin(sel_runs)].sort_values("total_chf")
    st.dataframe(sim[["run_name", "api_chf", "acceptable", "review_chf", "correction_chf", "total_chf", "rank"]], hide_index=True)
    table(V["cost_quality"]["sensitivity"])

elif vid == "auto_send":
    a = V["auto_send"]
    show(PL.auto_send(a))
    st.subheader("Threshold simulator (A-6L with the final layer, selected emails)")
    pre = a["thresholds"].get("pre-registered", {})
    thr = {}
    cols = st.columns(len(D.QTYPES))
    for col, q in zip(cols, D.QTYPES):
        never = col.checkbox(f"{q}: never send", value=pre.get(q) is None, key=f"never-{q}")
        t = col.slider(f"{q}: threshold", 0.0, 1.0, float(pre.get(q) or 0.8), 0.05, key=f"thr-{q}")
        thr[q] = None if never else t
    sig = data["signal"]
    sig = sig[sig["key"].isin(set(FF["key"])) | (FF.empty & (sig["split"] == SPLIT))]
    res = D.simulate_sending(sig, thr, PE)
    table([{"query_type": q, **x} for q, x in res.items()])
    st.caption("The pre-registered thresholds were chosen on the natural dev emails; the simulator only describes the test "
               "emails.")
    table(a["rows"])

elif vid == "cases":
    em = FF.drop_duplicates("key").sort_values("key")
    if em.empty:
        st.info("No email matches the filters.")
    else:
        opts = [f"{r.key} · {r.subject}"[:110] for r in em.itertuples()]
        pick = st.selectbox(f"Email ({len(opts)} match the filters)", opts, key="case")
        c = load_case(pick.split(" · ")[0])
        st.markdown(f"**{c['key']} · {c['subject']}**")
        st.caption(f"Queue {c['queue']} · priority {c['priority']} · query type {c['query_type']} · situation {c['situation']} · "
                   f"gold tags: {', '.join(c['tags_gold'])}")
        st.text(c["body"])
        table(c["predictions"])
        table(c["routing"])
        shown = [r for r in c["runs"] if r["run_name"] in sel_runs]
        for i in range(0, len(shown), 2):
            cols = st.columns(2)
            for col, r in zip(cols, shown[i:i + 2]):
                with col:
                    st.markdown(f"**{D.run_label(r['run_name'])}** · acceptable: {r['acceptable']} · defect-free: "
                                f"{r['defect_free']} · QI: {r['qi']}")
                    st.text(r["response"] or "(system error: no valid reply)")
                    if r["errors"]:
                        table(r["errors"])
                    if r["unsupported_claims"]:
                        table(r["unsupported_claims"])
                    if r["corrected_response"]:
                        with st.expander("Corrected reply"):
                            st.text(r["corrected_response"])
