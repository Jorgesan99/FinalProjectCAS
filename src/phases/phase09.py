"""Phase 9 - Analysis dashboard.

Steps: view data (every number the dashboard shows, read only from `results/results.sqlite` by
`src/dashboard/data.py`) -> report figures (matplotlib PNGs of the main views, each hashed by the data it plots) ->
static dashboard (one offline HTML file with Plotly embedded) -> summary -> validation tests (the Streamlit smoke test
is reported, not blocking) -> memoria section 11 and the figures of sections 5, 9 and 10 -> gate.

No model is called: the phase only reads the results of Phases 7 and 8.
"""
from __future__ import annotations

import json
import re

from src import config
from src.io_safe import copy_in, overwrite_in_place, read_json, read_jsonl, scratch_dir, write_json
from src.phases.common import memoria_step, record_decisions, results_dir, run_pytest, write_manifest
from src.runner import Context, Step

PHASE = 9
HTML = ("dashboard", "static_dashboard.html")
APP = ("dashboard", "app.py")
REPORTED = {"test_app_smoke"}  # reported, not blocking


def R(name: str):
    return results_dir(PHASE) / name


def plotly_js() -> str:
    from plotly.offline import get_plotlyjs

    return get_plotlyjs()


def plotly_js_version(js: str | None = None) -> str:
    m = re.search(r"plotly\.js v(\d+\.\d+\.\d+)", (js or plotly_js())[:2000])
    return m.group(1) if m else "unknown"


def views() -> dict:
    return read_json(R("views.json"))


def step_views(ctx: Context) -> dict:
    from src.dashboard import data as D

    con = D.connect()
    try:
        v = D.build_views(con)
    finally:
        con.close()
    write_json(R("views.json"), v)
    return {"views": len(v) - 1, "cases": len(v["cases"]["cases"])}


def step_figures(ctx: Context) -> dict:
    from src.dashboard import figures as FG

    out = FG.build_all(views())
    write_json(R("figures.json"), {"figures": out})
    return {"figures": len(out)}


def step_html(ctx: Context) -> dict:
    from src.dashboard import static as S

    js = plotly_js()
    text = S.build_html(views(), js, S.extra_view())
    work = scratch_dir("phase09-html")
    tmp = work / "static_dashboard.html"
    tmp.write_text(text, encoding="utf-8")
    copy_in(tmp, config.path(*HTML))
    return {"bytes": len(text.encode("utf-8")), "plotly_js": plotly_js_version(js)}


def decisions_log() -> list[dict]:
    return [d for d in read_jsonl(config.path("results", "logs", "decisions.jsonl")) if int(d.get("phase", -1)) == PHASE]


def step_summary(ctx: Context) -> dict:
    import plotly

    from src.dashboard import data as D
    from src.dashboard import static as S

    v = views()
    _specs, ids = S.figure_specs(v)
    html_p = config.path(*HTML)
    sel = v["cases"]["selection"]
    figs = read_json(R("figures.json"))["figures"]
    out = {"primary": v["meta"]["primary"], "final_layer": v["meta"]["final_layer"], "emails": v["meta"]["emails"],
           "runs": v["meta"]["runs"], "views_bytes": R("views.json").stat().st_size,
           "views": [{"id": i, "title": t, "purpose": p, "figures": len(ids[i])} for i, t, p in D.VIEWS],
           "html": {"path": "/".join(HTML), "bytes": html_p.stat().st_size, "sha256": config.sha256_file(html_p),
                    "plotly_python": plotly.__version__, "plotly_js": plotly_js_version(), "figures": sum(len(x) for x in ids.values())},
           "ci_method": v["overview"]["ci_method"], "ci_z": v["overview"]["z"],
           "cases": {"seed": sel["seed"], "rule": sel["rule"], "available": sel["available"], "demo": sel["demo"],
                     "demo_order": sel["demo_order"], "selected": len(sel["selected"]),
                     "categories": [{**c, "available": sel["available"][c["id"]], "quota": sel["rule"][c["id"]],
                                     "selected": sum(1 for x in sel["selected"] if x["selected_as"] == c["id"])}
                                    for c in sel["categories"]],
                     "demo_subjects": {k: next((c["subject"] for c in v["cases"]["cases"] if c["key"] == x), None)
                                       for k, x in sel["demo"].items()}},
           "figures": figs,
           "app": {"path": "/".join(APP), "filters": ["configuration", "layer version", "split", "query type", "situation",
                                                       "tag", "queue", "priority"],
                   "simulators": ["cost model (review minutes, correction minutes, hourly rate)",
                                  "automatic-sending thresholds per query type"],
                   "case_explorer_emails": v["meta"]["emails"]["test"] + v["meta"]["emails"]["test_stress"]},
           "decisions": [{"id": d.get("id"), "step": d.get("step"), "reason": d.get("reason")} for d in decisions_log()]}
    by: dict = {}  # the strata are counted together
    for s in sel["selected"]:
        k = "stratum" if s["selected_as"].startswith("stratum") else s["selected_as"]
        by[k] = by.get(k, 0) + 1
    out["cases"]["by_selection"] = by
    write_json(R("summary.json"), out)
    return {"views": len(out["views"]), "html_bytes": out["html"]["bytes"]}


def step_tests(ctx: Context) -> dict:
    """Validation tests (all but the memoria test). `test_app_smoke` is reported and does not block the gate."""
    tests = run_pytest(PHASE, "not memoria", ctx.mode, timeout=165)
    blocking = {k: t for k, t in tests.items() if k not in REPORTED}
    status = "pass" if blocking and all(t["outcome"] == "passed" for t in blocking.values()) else "fail"
    write_json(R("tests.json"), {"status": status, "tests": tests, "reported": sorted(REPORTED)})
    if status == "fail":
        raise RuntimeError(f"validation tests failed: {[k for k, t in blocking.items() if t['outcome'] != 'passed']}")
    return {"tests": len(tests), "status": status}


INPUTS = ["results/results.sqlite", "configs/experiments.yaml", "results/phase07/metrics_by_config.csv",
          "report/analysis/verdicts.json", "report/analysis/cost_model_results.csv"]


def outputs() -> list[str]:
    outs = ["dashboard/static_dashboard.html", "dashboard/app.py", "src/dashboard/data.py", "src/dashboard/plots.py",
            "src/dashboard/static.py", "src/dashboard/figures.py"]
    outs += ["results/phase09/" + x for x in ("views.json", "figures.json", "summary.json")]
    outs += ["report/memoria/built/memoria.md", "report/memoria/built/CAS_project_memoria.docx",
             "report/memoria/built/CAS_project_memoria.pdf", "results/gates/phase09.json"]
    return outs


def step_gate(ctx: Context) -> dict:
    from src.guards import write_gate

    base_t = read_json(R("tests.json"), {}) or {}
    mem = run_pytest(PHASE, "memoria", ctx.mode)
    tests = {**(base_t.get("tests") or {}), **mem}
    blocking = {k: t for k, t in tests.items() if k not in REPORTED}
    ok = bool(blocking) and all(t["outcome"] == "passed" for t in blocking.values())
    s = read_json(R("summary.json"))
    smoke = {k: tests[k]["outcome"] for k in REPORTED if k in tests}
    notes = [f"{k} (reported, not blocking): {o}" for k, o in smoke.items()]
    measured = {"views": len(s["views"]), "html_bytes": s["html"]["bytes"], "figures": len(s["figures"]),
                "cases": s["cases"]["selected"], "demo": s["cases"]["demo"], "app_smoke": smoke}
    gate = write_gate(PHASE, "pass" if ok else "fail", tests, measured=measured, thresholds={}, notes=notes, run_id=ctx.run_id)
    lines = [f"static dashboard: {len(s['views'])} views, {s['html']['figures']} Plotly figures, {s['cases']['selected']} "
             f"test emails in the case explorer (seed {s['cases']['seed']}); demo emails "
             + ", ".join(f"{k} {x}" for k, x in s["cases"]["demo"].items()),
             f"report figures: {len(s['figures'])} PNGs drawn from the dashboard's view data",
             f"Streamlit smoke test (reported): {', '.join(f'{k} {o}' for k, o in smoke.items()) or 'not run'}"]
    lines += [f"{d['id']} (taken by the run, {d['step']}): {d['reason']}" for d in s.get("decisions", [])]
    record_decisions(PHASE, lines)
    write_manifest(ctx, INPUTS, outputs())
    if not ok:
        raise RuntimeError(f"gate failed: {[k for k, x in blocking.items() if x['outcome'] != 'passed']}")
    return {"status": gate["status"], "tests": len(tests)}


def steps() -> list[Step]:
    return [Step("views", run=step_views, after=[], min_seconds=30),
            Step("figures", run=step_figures, after=["views"], min_seconds=60),
            Step("html", run=step_html, after=["views"], min_seconds=30),
            Step("summary", run=step_summary, after=["figures", "html"], min_seconds=20),
            Step("tests", run=step_tests, after=["summary"], min_seconds=150),
            Step("memoria", run=memoria_step(PHASE), after=["tests"], min_seconds=90),
            Step("gate", run=step_gate, after=["memoria"], min_seconds=90)]
