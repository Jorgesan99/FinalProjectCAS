"""Report figures (PNG, matplotlib): static versions of the main dashboard views for the memoria and the report.

`FIGURES` lists every figure with its title and the memoria sections that embed it. Each figure is drawn from the data
returned by `figure_data(name, views)`, and its content hash is the hash of that data (§2.8 of the plan): the PNG bytes
are checked for existence and size only.
"""
from __future__ import annotations

import io
import math

from src import config
from src.io_safe import copy_in, scratch_dir  # sets MPLCONFIGDIR before matplotlib is imported

from src.dashboard.data import ERRORS, NAT, QTYPES, SMALL, STRESS, run_key, run_label
from src.dashboard.plots import CLASS_COLORS, color

FIGURES = [
    ("phase09_endpoints", "Acceptable and defect-free rate per configuration on the natural test emails (95% Wilson intervals)",
     ["9", "11"]),
    ("phase09_model_gap", "Each small model with the document only and with the architecture (layer v1 and the final layer), "
     "against GPT-6 Sol with the document only", ["9"]),
    ("phase09_coverage", "Primary endpoint for covered and not covered emails", ["9"]),
    ("phase09_consistency", "Per-email standard deviation of overall over three generations", ["9"]),
    ("phase09_errors", "Share of replies with each error category (natural test emails)", ["9"]),
    ("phase09_layer_evolution", "A-6L per layer version on the development set, and the test results with layer v1 and the "
     "final layer", ["9"]),
    ("phase09_verdicts", "Confirmatory estimates on the primary endpoint with 95% confidence intervals", ["10"]),
    ("phase09_value_classes", "Architecture effect on the primary endpoint by group (pooled small models, 95% CI) and value "
     "class", ["10"]),
    ("phase09_cost_quality", "API cost per email against quality, with the Pareto front", ["10"]),
    ("phase09_auto_send", "Automatic sending for A-6L on the test emails: coverage and acceptable rate among the sent emails "
     "by routing-confidence threshold (descriptive)", ["10"]),
    ("phase09_classification", "Per-tag F1 on the natural test emails by classifier", ["5"]),
    ("phase09_volume", "Test emails per tag, query type, situation, queue and priority", ["11"]),
    ("phase09_dashboard_main", "Main views of the dashboard: overview, model gap, cost and quality, verdicts", ["11"]),
]
FIGURE_NAMES = [f[0] for f in FIGURES]


def path(name: str):
    return config.path("report", "figures", f"{name}.png")


# --------------------------------------------------------------------------------------------
# Data of each figure (only values of the views)
# --------------------------------------------------------------------------------------------


def _endpoints(v):
    rows = [r for r in v["overview"]["rows"] if r["split"] == NAT]
    return {"runs": [r["run_name"] for r in rows], "acceptable": [r["acceptable"] for r in rows],
            "acceptable_ci": [r["acceptable_ci"] for r in rows], "defect_free": [r["defect_free"] for r in rows],
            "defect_free_ci": [r["defect_free_ci"] for r in rows]}


def _model_gap(v):
    g = v["model_gap"]
    pe = g["primary"]
    return {"primary": pe, "final_layer": g["final_layer"],
            "models": [{"label": r["label"], pe: [(r.get(s) or {}).get(pe) for s in ("D", "A_v1", "A_final")],
                        "acceptable": [(r.get(s) or {}).get("acceptable") for s in ("D", "A_v1", "A_final")]} for r in g["rows"]],
            "refs": {k: {pe: (g.get(k) or {}).get(pe), "acceptable": (g.get(k) or {}).get("acceptable")}
                     for k in ("strong", "full_layer", "no_knowledge")}}


def _coverage(v):
    pe = v["coverage"]["primary"]
    rows = v["coverage"]["rows"]
    runs = sorted({r["run_name"] for r in rows}, key=run_key)
    idx = {(r["run_name"], int(r["covered"])): r for r in rows}
    return {"primary": pe, "runs": runs, "covered": [(idx.get((r, 1)) or {}).get(pe) for r in runs],
            "not_covered": [(idx.get((r, 0)) or {}).get(pe) for r in runs],
            "n_covered": [(idx.get((r, 1)) or {}).get("n") for r in runs], "n_not": [(idx.get((r, 0)) or {}).get("n") for r in runs]}


def _consistency(v):
    by = v["consistency"]["by_email"]
    runs = sorted({r["run_name"] for r in by}, key=run_key)
    return {"runs": runs, "sd": [[r["sd_overall"] for r in by if r["run_name"] == run and r["sd_overall"] is not None]
                                 for run in runs]}


def _errors(v):
    rows = v["errors"]["rates"]
    return {"runs": [r["run_name"] for r in rows], "categories": ERRORS,
            "rates": [[r.get(f"err_{c}") for r in rows] for c in ERRORS]}


def _evolution(v):
    e = v["evolution"]
    pe = e["primary"]
    return {"primary": pe, "final_layer": e["final_layer"],
            "dev": sorted([[r["dev_part"], r["layer_version"], r[pe], r["acceptable"]] for r in e["dev"]]),
            "test": [[r["model"], r["layer_version"], r[pe], r["acceptable"]] for r in e["test"]]}


def _verdicts(v):
    fam = [x for x in v["verdicts"]["family"] if x.get("id") not in ("H5", "H6") and x.get("ci")]
    return {"margin": v["verdicts"]["margin"], "primary": v["verdicts"]["primary"],
            "rows": [[x["id"], x.get("contrast"), x["estimate"], x["ci"][0], x["ci"][1], bool(x.get("significant"))] for x in fam]}


def _value_classes(v):
    vc = [r for r in v["groups"]["value_classes"] if r["model"] == "pooled"]
    vc = sorted(vc, key=lambda r: ({"query_type": 0, "situation": 1, "tag": 2}.get(r["group_kind"], 3), -(r["effect"] or 0)))
    return {"primary": v["groups"]["primary"],
            "rows": [[r["group_kind"], r["group"], r["effect"], r["ci_low"], r["ci_high"], r["value_class"]] for r in vc]}


def _cost_quality(v):
    c = v["cost_quality"]
    pe = c["primary"]
    return {"primary": pe, "points": [[p["run_name"], p["api_usd"], p[pe], p["acceptable"]] for p in c["points"]],
            "pareto": c["pareto"]}


def _auto_send(v):
    a = v["auto_send"]
    return {"curve": [[r["query_type"], r["threshold"], r["coverage"], r["rate_acceptable"], r["sent"]] for r in a["test_curve"]],
            "config": a["config"]}


def _classification(v):
    cl = v["classification"]["classifiers"]
    tags = sorted({t for c in cl.values() for t in c["tag_f1"]})
    return {"classifiers": [c["label"] for c in cl.values()], "tags": tags,
            "f1": [[c["tag_f1"].get(t) for c in cl.values()] for t in tags]}


def _volume(v):
    vol = v["volume"]
    return {k: {s: [[r["group"], r["n"]] for r in vol[s][k]] for s in (NAT, STRESS)}
            for k in ("tag", "query_type", "situation", "queue", "priority")}


def _main(v):
    return {"endpoints": _endpoints(v), "model_gap": _model_gap(v), "cost_quality": _cost_quality(v), "verdicts": _verdicts(v)}


DATA = {"phase09_endpoints": _endpoints, "phase09_model_gap": _model_gap, "phase09_coverage": _coverage,
        "phase09_consistency": _consistency, "phase09_errors": _errors, "phase09_layer_evolution": _evolution,
        "phase09_verdicts": _verdicts, "phase09_value_classes": _value_classes, "phase09_cost_quality": _cost_quality,
        "phase09_auto_send": _auto_send, "phase09_classification": _classification, "phase09_volume": _volume,
        "phase09_dashboard_main": _main}


def figure_data(name: str, views: dict) -> dict:
    return DATA[name](views)


def data_hash(name: str, views: dict) -> str:
    return config.sha256_text(config.canonical_json(figure_data(name, views)))


# --------------------------------------------------------------------------------------------
# Drawing
# --------------------------------------------------------------------------------------------


def _plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "svg.hashsalt": "cas"})
    return plt


def _pct(ax, axis="y"):
    from matplotlib.ticker import PercentFormatter

    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(PercentFormatter(1.0, decimals=0))


def _yerr(vals, cis):
    lo = [max(0.0, v - c[0]) if c and c[0] is not None else 0.0 for v, c in zip(vals, cis)]
    hi = [max(0.0, c[1] - v) if c and c[1] is not None else 0.0 for v, c in zip(vals, cis)]
    return [lo, hi]


def draw_endpoints(ax, d):
    import numpy as np

    x = np.arange(len(d["runs"]))
    ax.bar(x - 0.2, d["acceptable"], 0.4, yerr=_yerr(d["acceptable"], d["acceptable_ci"]), capsize=2,
           color=[color(r) for r in d["runs"]], label="acceptable")
    ax.bar(x + 0.2, d["defect_free"], 0.4, yerr=_yerr(d["defect_free"], d["defect_free_ci"]), capsize=2,
           color=[color(r) for r in d["runs"]], alpha=0.45, hatch="//", label="defect-free")
    ax.set_xticks(x, [run_label(r) for r in d["runs"]], rotation=45, ha="right")
    ax.set_ylim(0, 1.05)
    _pct(ax)
    ax.legend(loc="upper left", fontsize=8)
    ax.set_title("Acceptable and defect-free rate (natural test emails)")


def draw_model_gap(ax, d, key=None):
    key = key or d["primary"]
    xs = ["D", "A v1", f"A {d['final_layer']}"]
    for m in d["models"]:
        ax.plot(xs, m[key], marker="o", label=m["label"])
    for ref, lab, ls in (("strong", "D-6S", "--"), ("full_layer", "F-6L", ":"), ("no_knowledge", "D0-6L", "-.")):
        val = d["refs"][ref][key]
        if val is not None:
            ax.axhline(val, ls=ls, color="#555", lw=1)
            ax.text(2.05, val, lab, va="center", fontsize=8)
    _pct(ax)
    ax.set_ylim(bottom=0)
    ax.legend(fontsize=8, loc="best")
    ax.set_title(f"{key.replace('_', '-')} rate by small model")


def draw_cost_quality(ax, d, key="acceptable"):
    i = 2 if key == d["primary"] else 3
    pts = d["points"]
    ax.scatter([p[1] for p in pts], [p[i] for p in pts], c=[color(p[0]) for p in pts], s=40, zorder=3)
    for p in pts:
        ax.annotate(run_label(p[0]), (p[1], p[i]), textcoords="offset points", xytext=(3, 4), fontsize=7)
    front = sorted([p for p in pts if p[0] in d["pareto"][key]], key=lambda p: p[1])
    ax.plot([p[1] for p in front], [p[i] for p in front], "--", color="#d62728", lw=1, label="Pareto front")
    ax.set_xscale("log")
    ax.set_xlabel("API cost per email (USD, log scale)")
    _pct(ax)
    ax.legend(fontsize=8, loc="lower right")
    ax.set_title(f"API cost vs {key.replace('_', '-')} rate")


def draw_verdicts(ax, d):
    rows = d["rows"]
    ys = list(range(len(rows)))[::-1]
    for y, r in zip(ys, rows):
        col = ("#2ca02c" if r[2] > 0 else "#d62728") if r[5] else "#4c78a8"
        ax.errorbar(r[2], y, xerr=[[r[2] - r[3]], [r[4] - r[2]]], fmt="o", color=col, capsize=3)
    ax.axvline(0, color="#333", lw=0.8)
    ax.axvline(d["margin"], color="#d62728", ls="--", lw=1)
    ax.set_yticks(ys, [r[0] for r in rows])
    _pct(ax, "x")
    ax.text(d["margin"], len(rows) - 0.4, " margin (H1)", color="#d62728", fontsize=7, va="bottom")
    ax.set_title(f"Confirmatory estimates ({d['primary'].replace('_', '-')}, 95% CI; colour = significant after Holm)")


def _save(fig, name: str) -> int:
    work = scratch_dir("phase09-figures")
    out = work / f"{name}.png"
    fig.savefig(out, dpi=150, bbox_inches="tight", metadata={"Software": None})
    import matplotlib.pyplot as plt

    plt.close(fig)
    copy_in(out, path(name))
    return out.stat().st_size


def draw(name: str, d: dict) -> int:
    plt = _plt()
    import numpy as np

    if name == "phase09_endpoints":
        fig, ax = plt.subplots(figsize=(9, 4.2))
        draw_endpoints(ax, d)
    elif name == "phase09_model_gap":
        fig, axs = plt.subplots(1, 2, figsize=(10, 4))
        draw_model_gap(axs[0], d, d["primary"])
        draw_model_gap(axs[1], d, "acceptable")
    elif name == "phase09_coverage":
        fig, ax = plt.subplots(figsize=(9, 4))
        x = np.arange(len(d["runs"]))
        ax.bar(x - 0.2, [v or 0 for v in d["covered"]], 0.4, label="covered", color="#4c78a8")
        ax.bar(x + 0.2, [v or 0 for v in d["not_covered"]], 0.4, label="not covered", color="#bab0ac")
        ax.set_xticks(x, [run_label(r) for r in d["runs"]], rotation=45, ha="right")
        _pct(ax)
        ax.legend(fontsize=8)
        ax.set_title(f"{d['primary'].replace('_', '-')} rate, covered vs not covered emails")
    elif name == "phase09_consistency":
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.boxplot(d["sd"], showmeans=True)
        ax.set_xticks(range(1, len(d["runs"]) + 1), [run_label(r) for r in d["runs"]])
        ax.set_ylabel("SD of overall over 3 generations")
        ax.set_title("Run-to-run variation per email")
    elif name == "phase09_errors":
        fig, ax = plt.subplots(figsize=(10, 4.6))
        z = np.array([[np.nan if x is None else x for x in row] for row in d["rates"]], float)
        im = ax.imshow(z, cmap="Reds", vmin=0, vmax=1, aspect="auto")
        ax.set_xticks(range(len(d["runs"])), [run_label(r) for r in d["runs"]], rotation=45, ha="right")
        ax.set_yticks(range(len(d["categories"])), [c.replace("_", " ") for c in d["categories"]])
        for i in range(z.shape[0]):
            for j in range(z.shape[1]):
                if not math.isnan(z[i, j]):
                    ax.text(j, i, f"{z[i, j]:.0%}", ha="center", va="center", fontsize=7,
                            color="white" if z[i, j] > 0.5 else "black")
        fig.colorbar(im, ax=ax, fraction=0.03)
        ax.set_title("Share of replies with each error category")
    elif name == "phase09_layer_evolution":
        fig, axs = plt.subplots(1, 2, figsize=(10, 4))
        pe = d["primary"]
        for part in sorted({r[0] for r in d["dev"]}):
            sub = [r for r in d["dev"] if r[0] == part]
            axs[0].plot([r[1] for r in sub], [r[2] for r in sub], marker="o", label=f"dev-{part} {pe.replace('_', '-')}")
            axs[0].plot([r[1] for r in sub], [r[3] for r in sub], marker="s", ls=":", label=f"dev-{part} acceptable")
        _pct(axs[0])
        axs[0].legend(fontsize=7)
        axs[0].set_title("A-6L per layer version (development set)")
        models = list(dict.fromkeys(r[0] for r in d["test"]))
        x = np.arange(len(models))
        versions = sorted({r[1] for r in d["test"]})
        w = 0.8 / max(1, len(versions))
        for i, lv in enumerate(versions):
            vals = [next((r[3] for r in d["test"] if r[0] == m and r[1] == lv), 0) for m in models]
            axs[1].bar(x + i * w - 0.4 + w / 2, vals, w, label=f"layer {lv}")
        axs[1].set_xticks(x, [SMALL.get(m, m) for m in models])
        _pct(axs[1])
        axs[1].legend(fontsize=8)
        axs[1].set_title("Acceptable rate on test: layer v1 vs final")
    elif name == "phase09_verdicts":
        fig, ax = plt.subplots(figsize=(7.5, 4))
        draw_verdicts(ax, d)
    elif name == "phase09_value_classes":
        rows = d["rows"]
        fig, ax = plt.subplots(figsize=(8, max(4, 0.22 * len(rows) + 1)))
        ys = list(range(len(rows)))[::-1]
        for y, r in zip(ys, rows):
            ax.errorbar(r[2], y, xerr=[[r[2] - r[3]], [r[4] - r[2]]], fmt="o", color=CLASS_COLORS.get(r[5], "#333"), capsize=2,
                        ms=4)
        ax.axvline(0, color="#333", lw=0.8)
        ax.set_yticks(ys, [f"{r[0].replace('_', ' ')}: {r[1].replace('_', ' ')}" for r in rows], fontsize=7)
        _pct(ax, "x")
        from matplotlib.lines import Line2D

        ax.legend(handles=[Line2D([], [], marker="o", ls="", color=c, label=k.replace("_", " ")) for k, c in CLASS_COLORS.items()],
                  fontsize=7, loc="lower right")
        ax.set_title(f"Architecture effect on {d['primary'].replace('_', '-')} by group (pooled)")
    elif name == "phase09_cost_quality":
        fig, axs = plt.subplots(1, 2, figsize=(11, 4.2))
        draw_cost_quality(axs[0], d, d["primary"])
        draw_cost_quality(axs[1], d, "acceptable")
    elif name == "phase09_auto_send":
        fig, axs = plt.subplots(1, 2, figsize=(10, 3.8))
        for q in QTYPES:
            sub = [r for r in d["curve"] if r[0] == q]
            axs[0].plot([r[1] for r in sub], [r[2] for r in sub], label=q.replace("_", " "))
            axs[1].plot([r[1] for r in sub], [r[3] if r[3] is not None else np.nan for r in sub], label=q.replace("_", " "))
        for ax, t in zip(axs, ("Coverage", "Acceptable rate among sent emails")):
            _pct(ax)
            ax.set_xlabel("routing-confidence threshold")
            ax.set_title(t)
            ax.legend(fontsize=8)
    elif name == "phase09_classification":
        fig, ax = plt.subplots(figsize=(6.5, 7))
        z = np.array([[np.nan if x is None else x for x in row] for row in d["f1"]], float)
        im = ax.imshow(z, cmap="viridis", vmin=0, vmax=1, aspect="auto")
        ax.set_xticks(range(len(d["classifiers"])), d["classifiers"], rotation=30, ha="right")
        ax.set_yticks(range(len(d["tags"])), [t.replace("_", " ") for t in d["tags"]])
        for i in range(z.shape[0]):
            for j in range(z.shape[1]):
                if not math.isnan(z[i, j]):
                    ax.text(j, i, f"{z[i, j]:.2f}", ha="center", va="center", fontsize=7,
                            color="white" if z[i, j] < 0.5 else "black")
        fig.colorbar(im, ax=ax, fraction=0.04)
        ax.set_title("Per-tag F1 on test")
    elif name == "phase09_volume":
        fig, axs = plt.subplots(2, 3, figsize=(13, 7.5))
        for ax, k in zip(axs.flat, ("tag", "query_type", "situation", "queue", "priority")):
            rows = d[k][NAT]
            ax.barh([r[0].replace("_", " ") for r in rows][::-1], [r[1] for r in rows][::-1], color="#4c78a8", label="test")
            st = {r[0]: r[1] for r in d[k][STRESS]}
            if k in ("situation",) and st:
                ax.barh(["stress: " + g.replace("_", " ") for g in st], list(st.values()), color="#f58518", label="stress set")
            ax.set_title(f"Emails per {k.replace('_', ' ')}")
            ax.tick_params(axis="y", labelsize=7)
        axs.flat[-1].axis("off")
    elif name == "phase09_dashboard_main":
        fig, axs = plt.subplots(2, 2, figsize=(13, 8.5))
        draw_endpoints(axs[0, 0], d["endpoints"])
        draw_model_gap(axs[0, 1], d["model_gap"], d["model_gap"]["primary"])
        draw_cost_quality(axs[1, 0], d["cost_quality"], "acceptable")
        draw_verdicts(axs[1, 1], d["verdicts"])
        fig.tight_layout()
    else:
        raise KeyError(name)
    return _save(fig, name)


def build_all(views: dict) -> list[dict]:
    out = []
    for name, title, sections in FIGURES:
        d = figure_data(name, views)
        size = draw(name, d)
        out.append({"name": name, "title": title, "sections": sections, "path": f"report/figures/{name}.png",
                    "data_sha256": config.sha256_text(config.canonical_json(d)), "bytes": size})
    return out
