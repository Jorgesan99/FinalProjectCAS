"""Phase 8 validation: verdicts, value classes, cost model, automatic sending, diagrams, findings and memoria."""
from __future__ import annotations

import json
import sqlite3

import pandas as pd

from src import config
from src.phases import phase08 as p8
from src.report import numcheck


def A(*x):
    return config.path("report", "analysis", *x)


R = config.path("results", "phase08")


def J(p):
    return json.loads(p.read_text(encoding="utf-8"))


def canon(x):
    return json.loads(json.dumps(x, default=float))


def test_numbers_traceable():
    t = J(A("findings_input.json"))
    assert canon(p8.findings_tables()) == t, "the findings input differs from the result tables"
    vals = numcheck.table_values(t)
    md = A("findings.md").read_text(encoding="utf-8")
    assert numcheck.untraceable(md, vals) == []
    for s in J(A("findings.json"))["sections"]:
        assert numcheck.untraceable(s["text"], vals) == [], s["id"]


def test_questions_answered():
    fj = J(A("findings.json"))
    ids = [s["id"] for s in fj["sections"]]
    assert ids == [s[0] for s in p8.SECTIONS] + [s[0] for s in p8.DESIGN_SECTIONS]
    md = A("findings.md").read_text(encoding="utf-8")
    for s in fj["sections"]:
        assert len(s["text"].split()) >= 40, s["id"]
        assert f"## {s['title']}" in md
    v = J(A("verdicts.json"))
    hyp = next(s for s in fj["sections"] if s["id"] == "hypothesis")["text"].lower()
    assert v["overall"]["verdict"].replace("_", " ") in hyp


def test_verdict_rules():
    v = J(A("verdicts.json"))
    assert canon(p8.compute_verdicts(p8.stats(), p8.base_costs())) == v
    allowed = {"supported", "not_informative", "not_supported"}
    assert all(x["verdict"] in allowed for x in v["h1"].values())
    assert v["overall"]["verdict"] in {"supported", "partly_supported", "not_supported"}


def test_value_classes_exclusive():
    df = pd.read_csv(A("value_classes.csv"))
    assert not df.duplicated(["group_kind", "group", "split", "model"]).any()
    assert set(df["value_class"]) <= set(p8.CLASSES)
    for r in p8.records(df):
        assert r["value_class"] == p8.value_class(r["effect"], r["ci_low"], r["ci_high"], r["cost_a_chf"], r["cost_d_chf"])
    assert pd.DataFrame(p8.value_rows()).to_csv(index=False, lineterminator="\n") == A("value_classes.csv").read_text(encoding="utf-8")


def test_cost_model():
    assert pd.DataFrame(p8.cost_rows()).to_csv(index=False, lineterminator="\n") == A("cost_model_results.csv").read_text(encoding="utf-8")
    cm = J(R / "cost_model.json")
    assert canon(p8.break_even()) == cm["break_even"]
    assert canon(p8.fixed_costs()) == cm["fixed"]
    assert canon(p8.cost_params()) == cm["params"]
    plan = p8.AP()["cost_model"]
    for k in p8.PARAMS:
        assert cm["params"][k]["default"] == plan[k]["default"]


def test_auto_send_no_leak():
    dev, test = p8.dev_frame(), p8.test_frame()
    assert set(dev["split"]) == {"dev"}
    assert not (set(dev["key"]) & set(test["key"]))
    devp = pd.read_parquet(config.path("data", "processed", "dev.parquet"))
    assert set(dev["key"]) <= set(devp["ticket_id"])
    stored = J(R / "auto_send.json")
    thr = p8.choose_thresholds(dev, p8.primary())
    assert {q: thr[q]["threshold"] for q in p8.QTYPES} == {q: stored["thresholds"][q]["threshold"] for q in p8.QTYPES}
    assert sorted(dev["key"]) == stored["dev_keys"]
    try:
        p8.choose_thresholds(test, p8.primary())
        raise AssertionError("thresholds accepted test emails")
    except ValueError:
        pass


def test_persistent_errors():
    rows, extra = p8.persistent_rows()
    assert pd.DataFrame(rows).to_csv(index=False, lineterminator="\n") == A("persistent_errors.csv").read_text(encoding="utf-8")
    assert canon(extra) == J(R / "persistent_errors.json")


def test_diagrams():
    for name in p8.DIAGRAMS:
        dot = config.path("report", "figures", f"architecture_{name}.dot")
        png = config.path("report", "figures", f"architecture_{name}.png")
        assert dot.read_text(encoding="utf-8") == p8.dot_source(name)
        b = png.read_bytes()
        assert b[:8] == b"\x89PNG\r\n\x1a\n" and len(b) > 2000, name


def test_findings_cached():
    from src.llm import ResponseCache

    cache = ResponseCache(config.path("results", "cache", "cache.sqlite"))
    req = p8.findings_request(0, [])
    assert cache.get(req.cache_key()) is not None


def test_sqlite_phase08():
    counts = J(R / "sqlite_tables.json")
    con = sqlite3.connect(str(config.path("results", "results.sqlite")))
    try:
        for t, n in counts.items():
            assert con.execute(f'select count(*) from "{t}"').fetchone()[0] == n, t
    finally:
        con.close()


def test_test_lock():
    from src.guards import assert_no_test_access

    assert_no_test_access()


def test_memoria():
    from src.report import memoria

    assert memoria.check(8) == []
    text = memoria.docx_text()
    assert "Analysis and business implications" in text and "Hypothesis verdicts" in text
