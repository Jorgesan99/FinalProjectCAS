"""Phase 9 validation: static dashboard, numbers, report figures, Streamlit smoke test (reported), test lock, memoria."""
from __future__ import annotations

import json
import math
from html.parser import HTMLParser

import pandas as pd
import pytest

from src import config
from src.dashboard import data as D
from src.dashboard import figures as FG
from src.dashboard import static as S
from src.phases import phase09 as p9

R = config.path("results", "phase09")
HTML = config.path("dashboard", "static_dashboard.html")


def J(p):
    return json.loads(p.read_text(encoding="utf-8"))


def canon(x):
    return json.loads(config.canonical_json(x))


class Scan(HTMLParser):
    """Tags, attributes and JSON blocks of the page (script contents are data, not tags)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.attrs: list[tuple[str, dict]] = []
        self.ids: dict[str, str] = {}
        self.blobs: dict[str, str] = {}
        self.inline_scripts: list[str] = []
        self._cur: tuple[str | None, list] | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.attrs.append((tag, a))
        if a.get("id"):
            self.ids[a["id"]] = tag
        if tag == "script":
            self._cur = (a.get("id") if a.get("type") == "application/json" else None, [])

    def handle_data(self, data):
        if self._cur is not None:
            self._cur[1].append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._cur is not None:
            bid, buf = self._cur
            if bid:
                self.blobs[bid] = "".join(buf)
            else:
                self.inline_scripts.append("".join(buf))
            self._cur = None


def scan() -> Scan:
    s = Scan()
    s.feed(HTML.read_text(encoding="utf-8"))
    return s


def close(a, b) -> bool:
    if a is None or b is None or (isinstance(a, float) and math.isnan(a)) or (isinstance(b, float) and math.isnan(b)):
        return (a is None or (isinstance(a, float) and math.isnan(a))) and (b is None or (isinstance(b, float) and math.isnan(b)))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-12)
    return str(a) == str(b)


def rebuilt_by_phase11() -> bool:
    """Phase 11 rebuilds the static dashboard (new configurations, generation cost only, new view) and verifies it."""
    return config.path("results", "state", "phase11.json").exists()


def test_static_html():
    if rebuilt_by_phase11():
        pytest.skip("the static dashboard is rebuilt and verified by Phase 11")
    v = J(R / "views.json")
    text = HTML.read_text(encoding="utf-8")
    assert text == S.build_html(v, p9.plotly_js(), S.extra_view()), "the static dashboard differs from the page rebuilt from views.json"
    sc = scan()
    for tag, a in sc.attrs:
        assert "src" not in a, f"external resource in <{tag} src=...>"
        if "href" in a:
            assert a["href"].startswith("#"), f"external link {a['href']}"
        assert tag not in ("link", "iframe", "object", "embed", "img", "base"), tag
    assert any("plotly.js v" in s[:2000] for s in sc.inline_scripts), "Plotly is not embedded"
    specs, ids = S.figure_specs(v)
    assert canon(json.loads(sc.blobs["figure-specs"])) == canon(specs)
    for vid in D.VIEW_IDS:
        assert sc.ids.get(f"view-{vid}") == "section", vid
        assert canon(json.loads(sc.blobs[f"view-data-{vid}"])) == canon(v[vid]), vid
        if vid == "cases":
            assert sc.ids.get("case-select") == "select" and sc.ids.get("case-view") == "div"
            assert len(v["cases"]["cases"]) == len(v["cases"]["selection"]["selected"]) > 0
        else:
            assert ids[vid], f"view {vid} has no figure"
            assert all(sc.ids.get(fid) == "div" for fid in ids[vid]), vid


def test_numbers_match():
    v = J(R / "views.json")
    con = D.connect()
    try:
        assert canon(D.build_views(con)) == canon(v), "views.json differs from the views rebuilt from results.sqlite"
        f = D.email_frame(con)
        sig = D.signal_frame(con)
    finally:
        con.close()
    m = pd.read_csv(config.path("results", "phase07", "metrics_by_config.csv"))
    rows = {(r["run_name"], r["split"]): r for r in v["overview"]["rows"]}
    assert len(rows) == len(m)
    for r in m.to_dict("records"):
        o = rows[(r["run_name"], r["split"])]
        for k in D.OVERVIEW_FIELDS:
            assert close(o[k], r[k]), (r["run_name"], r["split"], k, o[k], r[k])
    agg = D.aggregate(f)
    for r in agg.to_dict("records"):
        o = rows[(r["run_name"], r["split"])]
        for k in ("n", "acceptable", "defect_free", "qi", "jis", "cost_common_per_email", "mean_overall"):
            assert close(o[k], r[k]), ("aggregate", r["run_name"], k)
    vd = J(config.path("report", "analysis", "verdicts.json"))
    assert canon(v["verdicts"]["verdicts"]) == canon(vd)
    cm = pd.read_csv(config.path("report", "analysis", "cost_model_results.csv"))
    base = cm[cm["scenario"] == "base"].set_index("run_name")
    for o in v["overview"]["rows"]:
        if o["split"] == D.NAT:
            assert close(o["cost_model_chf"], float(base.loc[o["run_name"], "total_chf"])), o["run_name"]
    if not rebuilt_by_phase11():
        sc = scan()
        assert canon(json.loads(sc.blobs["view-data-overview"])) == canon(v["overview"])
        assert canon(json.loads(sc.blobs["view-data-verdicts"])) == canon(v["verdicts"])
    for rule, col in (("pre-registered", "sent"), ("exploratory", "sent_exploratory")):
        thr = v["auto_send"]["thresholds"][rule]
        got = [int(D._sent(r, thr.get(r.query_type))) for r in sig.itertuples()]
        assert got == sig[col].tolist(), f"the automatic-sending signal does not reproduce the Phase 8 flags ({rule})"


def test_figures():
    v = J(R / "views.json")
    stored = J(R / "figures.json")["figures"]
    assert [f["name"] for f in stored] == FG.FIGURE_NAMES
    for f, (name, title, sections) in zip(stored, FG.FIGURES):
        assert f["title"] == title and f["sections"] == sections, name
        b = FG.path(name).read_bytes()
        assert b[:8] == b"\x89PNG\r\n\x1a\n" and len(b) > 5000, name
        assert f["data_sha256"] == FG.data_hash(name, v), f"{name} was drawn from other data"
    for extra in ("phase03_calibration", "phase06_evolution", "architecture_system", "architecture_orchestrator",
                  "architecture_information_control"):
        p = config.path("report", "figures", f"{extra}.png")
        assert p.exists() and p.stat().st_size > 2000, extra


def test_app_smoke():
    from streamlit.testing.v1 import AppTest

    t = int(config.experiments_cfg()["dashboard"]["app_smoke_timeout_seconds"])
    at = AppTest.from_file(str(config.path("dashboard", "app.py")), default_timeout=t)
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]
    for _vid, title, _p in D.VIEWS:
        at.sidebar.radio(key="view").set_value(title)
        at.run()
        assert not at.exception, (title, [str(e.value)[:300] for e in at.exception])
        assert at.title[0].value == title
    at.sidebar.radio(key="split").set_value("Stress set")
    at.sidebar.radio(key="view").set_value(D.VIEWS[0][1])
    at.run()
    assert not at.exception


def test_test_lock():
    from src.guards import assert_no_test_access

    assert_no_test_access()


def test_memoria():
    from src.report import memoria

    assert memoria.check(9) == []
    text = memoria.docx_text()
    assert "Analysis dashboard" in text and "static_dashboard.html" in text
