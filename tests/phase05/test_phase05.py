"""Phase 5 validation tests (automated evaluation). They read the stored reviews, checks and decisions,
rebuild every reviewer request from the templates and inputs, and recompute the endpoints, the reliability
metrics, the check validation and both decisions from stored inputs. No model is called and the test pool is
never read."""
from __future__ import annotations

import json
import math
import re

import pandas as pd
import pytest

from src import config
from src.evaluate import decisions as dec
from src.evaluate import reliability as rel
from src.evaluate import reviewer as rv
from src.evaluate import rule_checks as rc
from src.phases import phase05 as p5

R = config.path("results", "phase05")
P = config.path("data", "processed")


def J(p):
    return json.loads(p.read_text(encoding="utf-8"))


def same(a, b, tol=1e-9) -> bool:
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= tol
    return a == b


@pytest.fixture(scope="module")
def cache():
    from src.llm import ResponseCache

    return ResponseCache(config.path("results", "cache", "cache.sqlite"))


@pytest.fixture(scope="module")
def reviews():
    return p5.load_reviews()


def test_review_schema(reviews):
    resp = p5.responses()
    assert len(reviews) == len(resp)
    assert set(reviews.loc[reviews["system_error"], "key"]) == set(resp.loc[~resp["valid"] | resp["system_error"], "key"])
    ok = reviews[~reviews["system_error"]]
    for d in rv.SCORES:
        assert ok[d].between(1, 5).all() and (ok[d] == ok[d].round()).all(), d
    ids = set(rv.td_ids())
    assert all(set(x) <= ids for x in ok["td_sections_used"])
    assert all(set(x) <= set(rv.CATEGORIES) for x in ok["error_categories"])
    for e in ok["errors"]:
        for x in json.loads(e):
            assert x["severity"] in rv.SEVERITIES
            if x["category"] in rv.ALWAYS_CRITICAL:
                assert x["severity"] == "critical"
    has = ok["corrected_response"].fillna("").str.strip().str.len() > 0
    assert (has == ~ok["acceptable"]).all()
    assert not reviews.loc[reviews["system_error"], "acceptable"].any()


def test_endpoint_logic(reviews):
    ok = reviews[~reviews["system_error"]]
    for r in ok.to_dict("records"):
        rev = {"scores": {d: int(r[d]) for d in rv.SCORES}, "errors": json.loads(r["errors"])}
        ep = rv.endpoints(rev)
        assert ep["acceptable"] == bool(r["acceptable"]), r["key"]
        assert ep["defect_free"] == bool(r["defect_free"]), r["key"]
        assert abs(ep["qi"] - float(r["qi"])) < 1e-9
        crit = any(e["severity"] == "critical" for e in rev["errors"])
        assert bool(r["acceptable"]) == (r["overall"] >= 4 and r["factual_accuracy"] >= 4 and not crit)
        assert bool(r["defect_free"]) == (bool(r["acceptable"]) and len(rev["errors"]) == 0)


def test_rubric_independence(cache):
    sel = J(R / "reviewer_selection.json")
    layer = p5.layer_texts()
    for v in sorted({sel["rubric"], rv.BASE_RUBRIC, *[m["rubric"] for m in sel["studies"]]}):
        chk = rv.rubric_independence(v, layer)
        assert chk["ok"], chk
    forbidden = set(config.models_cfg()["configurations"]) | {"gpt-", "items_applied", "other_department", "aggressive_tone",
                                                               "routed", "layer_version"}
    forbidden |= {t["tag_id"] for t in J(P / "taxonomy.json")["themes"]}
    systems = set()
    for row in p5.valid_rows():
        req = p5.main_req(row)
        parsed, hit = p5.lookup(cache, req)
        assert parsed is not None, row["rid"]
        e = p5.emails()[row["key"]]
        parts = rv.email_parts(e["subject"], e["body"])
        assert req.user == (f"Customer e-mail\n\nSubject: {parts['subject']}\n\n{parts['body']}\n\n---\n\n"
                            f"Draft reply to review\n\n{row['response'].strip()}")
        systems.add(req.system)
    assert len(systems) == 1
    system = systems.pop()
    rubric_part = system.split("# Company documentation", 1)[0]
    assert not rv.ITEM_ID_RE.search(system)
    for f in forbidden:
        assert f not in rubric_part, f
    assert rv.technical_doc() in system


def test_checks_validation(cache):
    stored = J(R / "checks_validation.json")
    tab = p5.validation_tables(cache)
    choice = p5.choose_rules(tab)
    assert choice == stored["chosen"]
    for v in rc.RULE_VERSIONS:
        assert same(tab["versions"][v]["recall"], stored["versions"][v]["recall"])
        assert tab["versions"][v]["false_positives"] == stored["versions"][v]["false_positives"]
    lim = config.experiments_cfg()["gates"]["checks"]
    t = tab["versions"][choice["version"]]
    for g, a in t["false_positives"].items():
        if g not in choice["excluded"]:
            assert a["rate"] <= lim["false_positive_rate"], g
    rec = [r for r in t["recall_cases"] if f"FACT-{r['kind']}" not in choice["excluded"]]
    assert not rec or rel.share(r["caught"] for r in rec) >= lim["recall"]
    jis = p5.load_reviews("jis")
    resp = {(r["run"], r["config_id"], r["key"]): r for r in p5.responses().to_dict("records")}
    for r in jis[~jis["system_error"]].to_dict("records"):
        row = resp[(r["run"], r["config_id"], r["key"])]
        j = rc.jis(p5.checks_for(row, choice["version"]), tuple(choice["excluded"]))
        assert abs(j["jis"] - r["jis"]) < 1e-9 and j["jis_n"] == r["jis_n"], r["key"]


def test_reliability(cache):
    sel = J(R / "reviewer_selection.json")
    g = config.experiments_cfg()["gates"]["reviewer"]
    for m in sel["studies"]:
        c, r = m["model"], m["round"]
        new = p5.study_measure(cache, c, r)
        for k in rel.METRICS:
            assert same(new["measured"][k], m["measured"][k]), (c, r, k)
    chosen = next(m for m in sel["studies"] if m["model"] == sel["primary"] and m["rubric"] == sel["rubric"])
    st = rel.status(chosen["measured"], g)
    assert st["status"] in ("pass", "degraded")
    assert sel["status"] == ("pass" if st["status"] == "pass" else "degraded")
    first_pass = next((m for m in sel["studies"] if rel.status(m["measured"], g)["status"] == "pass"), None)
    if first_pass:
        assert (first_pass["model"], first_pass["rubric"]) == (sel["primary"], sel["rubric"])


def test_cross_judge():
    rep = J(R / "reliability_report.json")
    x = rep["cross_judge"]
    assert x["n"] >= 0.9 * int(config.experiments_cfg()["review"]["cross_judge"])
    assert x["secondary"] != rep["selection"]["primary"]


def test_length_bias():
    rep = J(R / "reliability_report.json")
    assert rep["length_bias"]["n"] > 0


def test_structure_bias():
    rep = J(R / "reliability_report.json")
    assert "difference" in rep["structure_bias"]


def test_decisions(reviews):
    ed = J(R / "endpoint_decision.json")
    d = reviews[(reviews["run"] == "dev") & (reviews["config_id"] == "D-6L") & (reviews["split"] == "dev")]
    rates = {"acceptable": float(d["acceptable"].mean()), "defect_free": float(d["defect_free"].mean()),
             "qi_mean": float(d["qi"].mean()), "n": int(len(d))}
    assert dec.endpoint_decision(rates) == ed
    bd = J(R / "budget_decision.json")
    inp = bd["inputs"]
    assert inp["primary"] == ed["primary"]
    assert inp["contrasts"] == json.loads(json.dumps(p5.contrast_stats(reviews, ed["primary"])))
    out = json.loads(json.dumps(dec.budget_decision(inp)))
    assert out == bd["decision"]
    assert not out.get("stop")
    assert out["totals"]["ok"]
    t = config.experiments_cfg()["test"]
    assert t["block"] == out["block"] and t["emails"] == out["test_emails"] and t["n_star"] == out["n_star"]
    assert list(t["expansion"] or []) == out["expansion"]


def test_test_lock():
    from src.guards import assert_no_test_access

    assert_no_test_access()
    man = J(P / "splits_manifest.json")
    for f in ("test_pool.parquet", "test_stress.parquet"):
        assert config.sha256_file(P / f) == man["locked"][f]["sha256"], f


def test_memoria():
    from src.report import memoria

    assert memoria.check(5) == []
    text = memoria.docx_text()
    assert "Automated evaluation" in text and "Reviewer selection" in text
