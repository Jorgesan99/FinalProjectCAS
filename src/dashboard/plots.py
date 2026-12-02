"""Plotly figures of the dashboard views, shared by the static HTML and the Streamlit app.

Every function takes the data of one view (as built by `src.dashboard.data`) and returns a list of
`(figure_id, title, figure)`; no function computes a number that is not in the view data.
"""
from __future__ import annotations

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src.dashboard.data import DIMENSIONS, ERRORS, NAT, QTYPES, SMALL, STRESS, run_key, run_label

COLORS = {"D0": "#9e9e9e", "D": "#4c78a8", "A": "#f58518", "F": "#54a24b", "S": "#b279a2"}
CLASS_COLORS = {"harmful": "#d62728", "benefits": "#2ca02c", "not_worth_its_cost": "#ff7f0e", "limited": "#9e9e9e"}
LAYOUT = dict(template="plotly_white", height=420, margin=dict(l=60, r=20, t=50, b=90), font=dict(size=12),
              legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))


def family(name: str) -> str:
    cfg = str(name).split("/")[0]
    if cfg.startswith("D-6S"):
        return "S"
    return cfg.split("-")[0]


def color(name: str) -> str:
    return COLORS.get(family(name), "#333333")


def _fig(title: str, **kw) -> go.Figure:
    f = go.Figure()
    f.update_layout(**{**LAYOUT, "title": title, **kw})
    return f


def _err(rows, key):
    lo = [(r[key] - r[f"{key}_ci"][0]) if r.get(f"{key}_ci") and r[f"{key}_ci"][0] is not None else None for r in rows]
    hi = [(r[f"{key}_ci"][1] - r[key]) if r.get(f"{key}_ci") and r[f"{key}_ci"][1] is not None else None for r in rows]
    if all(x is None for x in lo):
        return None
    return dict(type="data", symmetric=False, array=hi, arrayminus=lo, thickness=1.2, width=3)


def _pct_axis(f: go.Figure, **kw):
    f.update_yaxes(tickformat=".0%", rangemode="tozero", **kw)


# --------------------------------------------------------------------------------------------


def overview(v: dict, split: str = NAT) -> list:
    rows = [r for r in v["rows"] if r["split"] == split]
    labels = [run_label(r["run_name"]) for r in rows]
    out = []
    f = _fig(f"Acceptable and defect-free rate per configuration ({'natural test emails' if split == NAT else 'stress set'}, 95% intervals)",
             barmode="group")
    for key, name, opa in (("acceptable", "Acceptable", 1.0), ("defect_free", "Defect-free", 0.55)):
        f.add_bar(x=labels, y=[r[key] for r in rows], name=name, marker_color=[color(r["run_name"]) for r in rows],
                  marker_opacity=opa, error_y=_err(rows, key), hovertemplate="%{x}: %{y:.1%}<extra>" + name + "</extra>")
    _pct_axis(f)
    out.append((f"overview-endpoints-{split}", "Endpoints", f))
    f = make_subplots(rows=1, cols=2, subplot_titles=("Quality index (mean of the six scores)", "Judge-independent score (JIS)"))
    f.add_bar(x=labels, y=[r["qi"] for r in rows], error_y=_err(rows, "qi"), marker_color=[color(r["run_name"]) for r in rows],
              showlegend=False, row=1, col=1, hovertemplate="%{x}: %{y:.2f}<extra>QI</extra>")
    f.add_bar(x=labels, y=[r["jis"] for r in rows], error_y=_err(rows, "jis"), marker_color=[color(r["run_name"]) for r in rows],
              showlegend=False, row=1, col=2, hovertemplate="%{x}: %{y:.1%}<extra>JIS</extra>")
    f.update_yaxes(range=[1, 5], row=1, col=1)
    f.update_yaxes(tickformat=".0%", range=[0.5, 1.0], row=1, col=2)
    f.update_layout(**LAYOUT, title="Quality index and JIS (95% intervals)")
    out.append((f"overview-qi-jis-{split}", "Quality index and JIS", f))
    z = [[r.get(f"mean_{d}") for r in rows] for d in DIMENSIONS]
    f = go.Figure(go.Heatmap(z=z, x=labels, y=[d.replace("_", " ") for d in DIMENSIONS], zmin=1, zmax=5, colorscale="Blues",
                             text=[[("" if x is None else f"{x:.2f}") for x in row] for row in z], texttemplate="%{text}",
                             hovertemplate="%{y} - %{x}: %{z:.2f}<extra></extra>"))
    f.update_layout(**LAYOUT, title="Mean score per dimension (1-5)")
    out.append((f"overview-dimensions-{split}", "Scores per dimension", f))
    if split == NAT and v.get("generation_cost_only"):
        f = make_subplots(rows=1, cols=2, subplot_titles=("Generation cost per reply (USD, common price basis)",
                                                          "Generation cost per acceptable reply (USD)"))
        f.add_bar(x=labels, y=[r.get("cost_common_per_email") for r in rows], marker_color=[color(r["run_name"]) for r in rows],
                  showlegend=False, row=1, col=1, hovertemplate="%{x}: %{y:.5f} USD<extra></extra>")
        f.add_bar(x=labels, y=[r.get("cost_common_per_acceptable") for r in rows], marker_color=[color(r["run_name"]) for r in rows],
                  showlegend=False, row=1, col=2, hovertemplate="%{x}: %{y:.5f} USD<extra></extra>")
        f.update_yaxes(type="log")
        f.update_layout(**LAYOUT, title="Generation cost (log scale)")
        out.append(("overview-cost", "Generation cost", f))
    elif split == NAT:
        f = make_subplots(rows=1, cols=2, subplot_titles=("API cost per email (USD, common price basis)",
                                                          "Cost per email under the cost model (CHF)"))
        f.add_bar(x=labels, y=[r.get("cost_common_per_email") for r in rows], marker_color=[color(r["run_name"]) for r in rows],
                  showlegend=False, row=1, col=1, hovertemplate="%{x}: %{y:.5f} USD<extra></extra>")
        f.add_bar(x=labels, y=[r.get("cost_model_chf") for r in rows], marker_color=[color(r["run_name"]) for r in rows],
                  showlegend=False, row=1, col=2, hovertemplate="%{x}: %{y:.3f} CHF<extra></extra>")
        f.update_layout(**LAYOUT, title="Cost per email")
        out.append(("overview-cost", "Cost per email", f))
    return out


def verdicts(v: dict) -> list:
    fam = [x for x in v["family"] if x.get("id") not in ("H5", "H6") and x.get("ci")]
    ys = [f"{x['id']}: {x.get('contrast', '')}" for x in fam]
    f = _fig(f"Confirmatory estimates on {v['primary'].replace('_', '-')} (95% CI)", height=460)
    f.add_scatter(x=[x["estimate"] for x in fam], y=ys, mode="markers",
                  marker=dict(size=10, color=[(("#2ca02c" if x["estimate"] > 0 else "#d62728") if x.get("significant") else "#4c78a8")
                                                for x in fam]),
                  error_x=dict(type="data", symmetric=False, array=[x["ci"][1] - x["estimate"] for x in fam],
                               arrayminus=[x["estimate"] - x["ci"][0] for x in fam]),
                  hovertemplate="%{y}: %{x:+.1%}<extra></extra>", showlegend=False)
    f.add_vline(x=0, line_color="#333", line_width=1)
    f.add_vline(x=v["margin"], line_dash="dash", line_color="#d62728", annotation_text="non-inferiority margin")
    f.update_xaxes(tickformat="+.0%")
    f.update_yaxes(autorange="reversed")
    out = [("verdicts-forest", "Confirmatory estimates", f)]
    gap = v["gap"]
    ms = list(gap)
    f = _fig("Model-power gap (D-m minus D-6S) and gap closure", barmode="group")
    f.add_bar(x=[SMALL.get(m, m) for m in ms], y=[gap[m]["d_minus_strong"] for m in ms], name="Gap without the architecture",
              error_y=dict(type="data", symmetric=False, array=[gap[m]["ci"][1] - gap[m]["d_minus_strong"] for m in ms],
                           arrayminus=[gap[m]["d_minus_strong"] - gap[m]["ci"][0] for m in ms]), marker_color="#4c78a8")
    f.update_yaxes(tickformat="+.0%")
    out.append(("verdicts-gap", "Model-power gap", f))
    return out


def _heat(rows: list, kind: str, value: str, title: str, fid: str):
    runs = sorted({r["run_name"] for r in rows}, key=run_key)
    groups = sorted({r["group"] for r in rows})
    idx = {(r["run_name"], r["group"]): r for r in rows}
    z = [[(idx.get((run, g)) or {}).get(value) for run in runs] for g in groups]
    txt = [[("" if idx.get((run, g)) is None or idx[(run, g)].get(value) is None
             else f"{idx[(run, g)][value]:.0%}") for run in runs] for g in groups]
    ns = [[(idx.get((run, g)) or {}).get("n") for run in runs] for g in groups]
    f = go.Figure(go.Heatmap(z=z, x=[run_label(r) for r in runs], y=[g.replace("_", " ") for g in groups], zmin=0, zmax=1,
                             colorscale="Viridis", text=txt, texttemplate="%{text}", customdata=ns,
                             hovertemplate="%{y} - %{x}: %{z:.1%} (n=%{customdata})<extra></extra>"))
    f.update_layout(**{**LAYOUT, "height": max(320, 28 * len(groups) + 160)}, title=title)
    return (fid, title, f)


def groups(v: dict) -> list:
    pe = v["primary"]
    out = []
    for kind, label in (("query_type", "query type"), ("situation", "situation"), ("tag", "tag")):
        out.append(_heat(v[kind], kind, pe, f"{pe.replace('_', '-')} rate by configuration and {label}", f"groups-{kind}-{pe}"))
        out.append(_heat(v[kind], kind, "acceptable", f"Acceptable rate by configuration and {label}",
                         f"groups-{kind}-acceptable"))
    vc = [r for r in v["value_classes"] if r["model"] == "pooled"]
    vc = sorted(vc, key=lambda r: ({"query_type": 0, "situation": 1, "tag": 2}.get(r["group_kind"], 3), -(r["effect"] or 0)))
    f = _fig(f"Architecture effect on {pe.replace('_', '-')} by group (pooled small models, 95% CI) and value class",
             height=max(420, 22 * len(vc) + 160))
    for cls, col in CLASS_COLORS.items():
        sub = [r for r in vc if r["value_class"] == cls]
        if not sub:
            continue
        f.add_scatter(x=[r["effect"] for r in sub], y=[f"{r['group_kind'].replace('_', ' ')}: {r['group']}" for r in sub],
                      mode="markers", name=cls.replace("_", " "), marker=dict(color=col, size=9),
                      error_x=dict(type="data", symmetric=False, array=[r["ci_high"] - r["effect"] for r in sub],
                                   arrayminus=[r["effect"] - r["ci_low"] for r in sub]),
                      hovertemplate="%{y}: %{x:+.1%}<extra>" + cls + "</extra>")
    f.add_vline(x=0, line_color="#333", line_width=1)
    f.update_xaxes(tickformat="+.0%")
    f.update_yaxes(autorange="reversed", categoryorder="array",
                   categoryarray=[f"{r['group_kind'].replace('_', ' ')}: {r['group']}" for r in vc])
    out.append(("groups-value-classes", "Value classes", f))
    return out


def coverage(v: dict) -> list:
    pe = v["primary"]
    rows = v["rows"]
    out = []
    for key, name in ((pe, pe.replace("_", "-")), ("acceptable", "Acceptable")):
        f = _fig(f"{name} rate, covered vs not covered emails", barmode="group")
        for cov, lab, opa in ((1, "Covered", 1.0), (0, "Not covered", 0.5)):
            sub = sorted([r for r in rows if int(r["covered"]) == cov], key=lambda r: run_key(r["run_name"]))
            f.add_bar(x=[run_label(r["run_name"]) for r in sub], y=[r[key] for r in sub], name=lab, marker_opacity=opa,
                      customdata=[r["n"] for r in sub], marker_color=[color(r["run_name"]) for r in sub],
                      hovertemplate="%{x}: %{y:.1%} (n=%{customdata})<extra>" + lab + "</extra>")
        _pct_axis(f)
        out.append((f"coverage-{key}", f"Coverage - {name}", f))
    return out


def model_gap(v: dict) -> list:
    out = []
    for key, name in ((v["primary"], v["primary"].replace("_", "-")), ("acceptable", "Acceptable")):
        whole = any("F" in r for r in v["rows"])
        f = _fig(f"{name} rate: document only vs architecture" + (" and whole layer" if whole else "") + ", per model")
        xs = ["Document only (D)", "Architecture, layer v1", f"Architecture, final layer ({v['final_layer']})"]
        keys = ("D", "A_v1", "A_final")
        if whole:
            xs, keys = xs + [f"Whole layer, final ({v['final_layer']})"], keys + ("F",)
        for r in v["rows"]:
            ys = [(r.get(s) or {}).get(key) for s in keys]
            f.add_scatter(x=xs, y=ys, mode="lines+markers", name=r["label"], hovertemplate="%{x}: %{y:.1%}<extra>" + r["label"] + "</extra>")
        if whole and v.get("strong_row"):
            sr = v["strong_row"]
            f.add_scatter(x=[xs[0], xs[-1]], y=[(sr.get("D") or {}).get(key), (sr.get("F") or {}).get(key)], mode="lines+markers",
                          name=sr["label"], hovertemplate="%{x}: %{y:.1%}<extra>" + sr["label"] + "</extra>")
        refs = ((v.get("strong"), "GPT-6 Sol, document only (D-6S)", "dash"),
                (v.get("full_layer"), "GPT-6 Luna, whole layer (F-6L)", "dot"),
                (v.get("no_knowledge"), "No company knowledge (D0-6L)", "dashdot"))
        for ref, lab, dash in refs[2:] if whole else refs:
            if ref:
                f.add_scatter(x=xs, y=[ref[key]] * len(xs), mode="lines", name=lab, line=dict(dash=dash, color="#555"))
        _pct_axis(f)
        out.append((f"model-gap-{key}", f"Model gap - {name}", f))
    return out


def consistency(v: dict) -> list:
    by = v["by_email"]
    runs = sorted({r["run_name"] for r in by}, key=run_key)
    f = _fig("Per-email standard deviation of overall over three generations")
    for run in runs:
        f.add_box(y=[r["sd_overall"] for r in by if r["run_name"] == run], name=run_label(run), marker_color=color(run),
                  boxmean=True)
    f.update_layout(showlegend=False)
    out = [("consistency-sd", "Run-to-run variation", f)]
    s = v["summary"]["runs"]
    names = sorted(s, key=run_key)
    f = _fig("Agreement across the three generations", barmode="group")
    for key, lab in (("primary_agreement", "Same primary outcome"), ("facts_agreement", "Same stated facts"),
                     ("handling_agreement", "Same handling")):
        f.add_bar(x=[run_label(n) for n in names], y=[s[n].get(key) for n in names], name=lab)
    _pct_axis(f)
    out.append(("consistency-agreement", "Agreement", f))
    ce = v["summary"]["cross_email"]
    names = sorted(ce, key=run_key)
    f = _fig("Cross-email consistency: distinct values stated per tag and fact type")
    f.add_bar(x=[run_label(n) for n in names], y=[ce[n].get("mean_distinct_values_per_tag_kind") for n in names],
              marker_color=[color(n) for n in names])
    out.append(("consistency-cross-email", "Cross-email consistency", f))
    return out


def volume(v: dict) -> list:
    out = []
    for kind, lab in (("tag", "tag"), ("query_type", "query type"), ("situation", "situation"), ("queue", "queue"),
                      ("priority", "priority")):
        f = _fig(f"Test emails per {lab}", barmode="group", height=420 if kind != "tag" else 520)
        for s, name in ((NAT, "Natural test block"), (STRESS, "Stress set")):
            rows = v[s][kind]
            f.add_bar(x=[r["group"].replace("_", " ") for r in rows], y=[r["n"] for r in rows], name=name)
        out.append((f"volume-{kind}", f"Volume by {lab}", f))
    return out


def errors(v: dict) -> list:
    rows = v["rates"]
    runs = [r["run_name"] for r in rows]
    z = [[r.get(f"err_{c}") for r in rows] for c in ERRORS]
    f = go.Figure(go.Heatmap(z=z, x=[run_label(r) for r in runs], y=[c.replace("_", " ") for c in ERRORS], zmin=0, zmax=1,
                             colorscale="Reds", text=[[("" if x is None else f"{x:.0%}") for x in row] for row in z],
                             texttemplate="%{text}", hovertemplate="%{y} - %{x}: %{z:.1%}<extra></extra>"))
    f.update_layout(**LAYOUT, title="Share of replies with each error category (natural test emails)")
    out = [("errors-categories", "Error categories", f)]
    f = _fig("Unsupported claims and convention compliance", barmode="group")
    f.add_bar(x=[run_label(r) for r in runs], y=[r.get("unsupported_rate") for r in rows], name="Replies with an unsupported claim")
    f.add_bar(x=[run_label(r) for r in runs], y=[r.get("convention_compliance") for r in rows], name="Convention compliance")
    _pct_axis(f)
    out.append(("errors-unsupported", "Unsupported claims and conventions", f))
    return out


def evolution(v: dict) -> list:
    pe = v["primary"]
    f = _fig(f"A-6L per layer version on the development set ({pe.replace('_', '-')} and acceptable)")
    for part in sorted({r["dev_part"] for r in v["dev"]}):
        sub = sorted([r for r in v["dev"] if r["dev_part"] == part], key=lambda r: r["layer_version"])
        f.add_scatter(x=[r["layer_version"] for r in sub], y=[r[pe] for r in sub], mode="lines+markers",
                      name=f"dev-{part} {pe.replace('_', '-')}")
        f.add_scatter(x=[r["layer_version"] for r in sub], y=[r["acceptable"] for r in sub], mode="lines+markers",
                      name=f"dev-{part} acceptable", line=dict(dash="dot"))
    _pct_axis(f)
    out = [("evolution-dev", "Development set", f)]
    f = _fig(f"Test: layer v1 vs the final layer ({v['final_layer']})", barmode="group")
    for lv in sorted({r["layer_version"] for r in v["test"]}):
        sub = [r for r in v["test"] if r["layer_version"] == lv]
        f.add_bar(x=[f"{SMALL.get(r['model'], r['model'])} {k}" for r in sub for k in (pe.replace("_", "-"), "acceptable")],
                  y=[r[k] for r in sub for k in (pe, "acceptable")], name=f"layer {lv}")
    _pct_axis(f)
    out.append(("evolution-test", "Test v1 vs final", f))
    return out


def classification(v: dict) -> list:
    cl = v["classifiers"]
    names = list(cl)
    tags = sorted({t for c in cl.values() for t in c["tag_f1"]})
    z = [[cl[n]["tag_f1"].get(t) for n in names] for t in tags]
    f = go.Figure(go.Heatmap(z=z, x=[cl[n]["label"] for n in names], y=[t.replace("_", " ") for t in tags], zmin=0, zmax=1,
                             colorscale="Viridis", text=[[("" if x is None else f"{x:.2f}") for x in row] for row in z],
                             texttemplate="%{text}", hovertemplate="%{y} - %{x}: F1 %{z:.2f}<extra></extra>"))
    f.update_layout(**{**LAYOUT, "height": 640}, title="Per-tag F1 on the natural test emails")
    out = [("classification-tags", "Per-tag F1", f)]
    sits = sorted({s for c in cl.values() for s in c["situation_f1"]})
    f = _fig("Per-situation F1 and overall F1", barmode="group")
    for n in names:
        f.add_bar(x=["micro F1 (tags)", "macro F1 (tags)"] + [s.replace("_", " ") for s in sits],
                  y=[cl[n]["micro_f1"], cl[n]["macro_f1"]] + [cl[n]["situation_f1"].get(s) for s in sits], name=cl[n]["label"])
    f.update_yaxes(range=[0, 1])
    out.append(("classification-f1", "F1 summary", f))
    f = _fig("Calibration of the tag confidences (natural test emails)")
    f.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(dash="dash", color="#999"), name="perfect calibration")
    for n, c in v["calibration"].items():
        f.add_scatter(x=[b["mean_conf"] for b in c["bins"]], y=[b["freq"] for b in c["bins"]], mode="lines+markers",
                      name=f"{cl.get(n, {}).get('label', n)} (ECE {c['ece']:.3f})")
    f.update_xaxes(title="mean confidence", range=[0, 1])
    f.update_yaxes(title="observed frequency", range=[0, 1])
    out.append(("classification-calibration", "Calibration", f))
    return out


def cost_quality(v: dict) -> list:
    pe = v["primary"]
    out = []
    for key, name in ((pe, pe.replace("_", "-")), ("acceptable", "Acceptable")):
        pts = v["points"]
        gen = bool(v.get("generation_cost_only"))
        f = _fig(f"{'Generation cost per reply' if gen else 'API cost per email'} vs {name.lower()} rate (Pareto front)")
        f.add_scatter(x=[p["api_usd"] for p in pts], y=[p[key] for p in pts], mode="markers+text",
                      text=[p["label"] for p in pts], textposition="top center",
                      marker=dict(size=11, color=[color(p["run_name"]) for p in pts]), showlegend=False,
                      hovertemplate="%{text}: %{x:.5f} USD, %{y:.1%}<extra></extra>")
        front = sorted([p for p in pts if p["run_name"] in v["pareto"][key]], key=lambda p: p["api_usd"])
        f.add_scatter(x=[p["api_usd"] for p in front], y=[p[key] for p in front], mode="lines", name="Pareto front",
                      line=dict(color="#d62728", dash="dash"))
        f.update_xaxes(type="log", title=("Generation cost per reply" if gen else "API cost per email")
                       + " (USD, common price basis, log scale)")
        _pct_axis(f, title=f"{name} rate")
        out.append((f"cost-quality-{key}", f"Cost vs {name}", f))
    if v.get("generation_cost_only"):
        return out
    sens = v["sensitivity"]
    scen = [s for s in v["scenarios"] if s != "auto_send_exploratory"]
    f = _fig("Cost per email under the cost model, by scenario (CHF)", barmode="group", height=460)
    for s in scen:
        f.add_bar(x=[run_label(r["run_name"]) for r in sens], y=[r.get(s) for r in sens], name=s.replace("_", " "))
    out.append(("cost-quality-sensitivity", "Cost-model sensitivity", f))
    return out


def auto_send(v: dict) -> list:
    out = []
    for key, name in (("coverage", "Coverage"), ("rate_acceptable", "Acceptable rate among sent emails"),
                      ("rate_primary", f"{v['primary'].replace('_', '-')} rate among sent emails")):
        f = _fig(f"{name} by routing-confidence threshold, A-6L on the test emails (descriptive)")
        for q in QTYPES:
            sub = [r for r in v["test_curve"] if r["query_type"] == q]
            f.add_scatter(x=[r["threshold"] for r in sub], y=[r[key] for r in sub], mode="lines+markers", name=q.replace("_", " "),
                          customdata=[r["sent"] for r in sub], hovertemplate="t=%{x:.2f}: %{y:.1%} (sent %{customdata})<extra></extra>")
        _pct_axis(f)
        f.update_xaxes(title="routing-confidence threshold")
        out.append((f"auto-send-{key}", name, f))
    return out


FIGURES = {"overview": overview, "verdicts": verdicts, "groups": groups, "coverage": coverage, "model_gap": model_gap,
           "consistency": consistency, "volume": volume, "errors": errors, "evolution": evolution,
           "classification": classification, "cost_quality": cost_quality, "auto_send": auto_send}


def view_figures(view: str, data: dict) -> list:
    if view == "overview":
        return overview(data, NAT) + overview(data, STRESS)
    fn = FIGURES.get(view)
    return fn(data) if fn else []
