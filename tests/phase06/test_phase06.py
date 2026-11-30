"""Phase 6 validation tests (layer revision loop). They read the stored layer versions, change records,
responses, reviews and decisions, and recompute every deterministic rule; the model-based checks
(traceability, consistency, applicability, reviews) are read from their stored results and the response
cache. No model is called and the test pool is never read."""
from __future__ import annotations

import json
import math
import re

import jsonschema
import pandas as pd
import pytest

from src import config
from src.knowledge import document as tdoc
from src.knowledge import layer as lay
from src.knowledge import revision as rev
from src.phases import phase05 as p5
from src.phases import phase06 as p6
from src.phases.batching import load_results

K = config.path("knowledge")
R = config.path("results", "phase06")
P = config.path("data", "processed")


def J(p):
    return json.loads(p.read_text(encoding="utf-8"))


def close(a, b, tol=1e-9) -> bool:
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return abs(float(a) - float(b)) <= tol


@pytest.fixture(scope="module")
def versions():
    return ["v1"] + p6.evaluated_versions()


@pytest.fixture(scope="module")
def iterations():
    return [k for k in range(1, p6.iterations() + 1) if p6.has_version(k)]


@pytest.fixture(scope="module")
def cache():
    from src.llm import ResponseCache

    return ResponseCache(config.path("results", "cache", "cache.sqlite"))


def used_changes(k: int) -> list[dict]:
    c = p6.changes_rec(k)
    return next(a for a in c["attempts"] if a["attempt"] == c["attempt_used"])["accepted"]


def test_layer_versions_valid(versions):
    keys, codes, lc, b = p6.keys(), p6.codes(), p6.LC(), p6.budget()
    v1_keys = set(pd.read_parquet(K / "applicability_dev_v1.parquet", columns=["key"])["key"])
    for v in versions[1:]:
        doc = p6.layer(v)
        jsonschema.validate(doc, lay.LAYER_SCHEMA)
        assert doc["version"] == v and doc["parent"] == f"v{int(v[1:]) - 1}"
        assert doc["company"] == p6.layer("v1")["company"]
        ids = [x["item_id"] for x in doc["items"]]
        assert len(ids) == len(set(ids))
        assert {x["item_id"] for x in p6.layer(doc["parent"])["items"]} <= set(ids)
        for it in doc["items"]:
            k = it["section"]
            assert k in keys, it["item_id"]
            if k == "global":
                assert re.fullmatch(r"GL-\d{2}", it["item_id"]) and it["type"] == "guideline" and it["scope"] == "global"
            elif k == "forms":
                assert re.fullmatch(r"FM-\d{2}", it["item_id"]) and it["type"] == "form" and it["scope"] == "global"
            elif k.startswith("tag:"):
                prefix = "QA" if it["type"] == "qa" else "GL"
                assert re.fullmatch(rf"{prefix}-{codes[k]}-\d{{2}}", it["item_id"]) and it["tag_id"] == k[4:]
            else:
                assert re.fullmatch(rf"GL-{codes[k]}-\d{{2}}", it["item_id"]) and it["situation_id"] == k[10:]
            if it["type"] == "qa":
                assert it["question"] and isinstance(it["escalate"], bool)
            assert lay.regex_problem(it) is None, it["item_id"]
        assert J(K / p6.index_file(v)) == lay.build_index(doc, keys)
        assert (K / f"response_layer_{v}.md").read_text(encoding="utf-8") == p6.layer_text(doc)
        for key in keys:
            assert rev.count_problem(key, doc["items"], lc) is None, (v, key)
        toks = p6.layer_tokens(doc["items"])
        assert {s["key"]: s["tokens"] for s in doc["sections"]} == toks
        assert doc["budget"] == b
        for key, t in toks.items():
            assert t <= lay.limit_of(key, b["limits"]), (v, key, t)
        assert sum(toks.values()) <= b["total"]
        ap = pd.read_parquet(K / p6.appl_file(v))
        assert set(ap["key"]) == v1_keys and ap["key"].is_unique and (ap["layer_version"] == v).all()
        active = {x["item_id"]: x for x in lay.active(doc["items"])}
        for cand, appl, qa in zip(ap["candidate_item_ids"], ap["applicable_item_ids"], ap["has_applicable_qa"]):
            assert set(appl) <= set(cand) <= set(active)
            assert bool(qa) == any(active[i]["type"] == "qa" for i in appl)


def test_no_new_facts(versions, iterations):
    cat = p6.catalogue()
    ids = set(p6.td_ids())
    for v in versions[1:]:
        for it in lay.active(p6.layer(v)["items"]):
            assert set(it["sources"]) <= ids, it["item_id"]
            for val in tdoc.extract_values(lay.item_text(it)):
                assert tdoc.value_covered(val["value"], cat[0], cat[1]), (v, it["item_id"], val["value"])
    for k in iterations:
        c = p6.changes_rec(k)
        trace = load_results(p6.PHASE, f"it{k}_a{c['attempt_used']}_trace")
        for ch in used_changes(k):
            if ch["action"] == "deprecate":
                continue
            assert trace[ch["section"]]["ok"], (k, ch["item_id"])
            for cl in ch["trace"]:
                assert cl["supported"] and cl["td_section"].strip() in ids, (k, ch["item_id"], cl)
            stored = [x for x in trace[ch["section"]]["parsed"]["claims"] if x["item_id"] == ch["item_id"]]
            assert stored == ch["trace"]


def test_document_frozen(versions):
    fz = J(K / "frozen.json")
    assert fz["technical_doc.md"]["sha256"] == config.sha256_file(K / "technical_doc.md")
    assert fz["technical_facts.json"]["sha256"] == config.sha256_file(K / "technical_facts.json")
    assert fz["layers"]["v1"]["sha256"] == config.sha256_file(K / "response_layer_v1.json")
    doc_sha = config.sha256_text((K / "technical_doc.md").read_text(encoding="utf-8"))
    for v in versions:
        assert p6.layer(v)["technical_doc_sha256"] == doc_sha, v
    fin = J(K / "final.json")
    assert fin["technical_doc_sha256"] == fz["technical_doc.md"]["sha256"]
    assert fin["sha256"] == config.sha256_file(config.path(fin["file"]))


def test_changelog_matches_diff(versions):
    text = (K / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "\n## v1\n" in text
    parts = re.split(r"\n## (v\d+)\n", text)
    found = {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}
    assert set(found) == set(versions), sorted(found)
    for v in versions[1:]:
        doc = p6.layer(v)
        d = rev.diff(p6.layer(doc["parent"])["items"], doc["items"])
        got = {name: sorted(re.findall(rf"^- {verb} `([^`]+)`", found[v], re.M))
               for name, verb in (("added", "Added"), ("modified", "Modified"), ("deprecated", "Deprecated"))}
        assert got == d, (v, got, d)


def test_change_traceability(iterations):
    mn = int(p6.RV()["cluster_min_emails"])
    for k in range(1, p6.iterations() + 1):
        if not p6.active(k):
            continue
        err = J(R / f"iteration_{k}" / "errors.json")
        units = J(R / f"iteration_{k}" / "error_units.json")["units"]
        recomputed = []
        for cfg, v in p6.error_configs(k):
            recomputed += p6.units_for(cfg, v)
        assert recomputed == units
        assert rev.clusters(units, p6.qtype(), mn) == err["clusters"]
        assert err["top"] == [c["cluster_id"] for c in err["clusters"][:int(p6.RV()["top_clusters"])]]
        dev_a = {key for key, e in p6.emails().items() if e["dev_part"] == "A"}
        for c in err["clusters"]:
            assert c["n_emails"] >= mn and set(c["emails"]) <= dev_a
    for k in iterations:
        top = set(J(R / f"iteration_{k}" / "errors.json")["top"])
        for ch in used_changes(k):
            assert ch["cluster_ids"] and set(ch["cluster_ids"]) <= top, (k, ch["item_id"])
            assert (ch.get("justification") or "").strip(), (k, ch["item_id"])
        assert len(used_changes(k)) <= int(p6.RV()["changes_max"])


def test_generality(versions):
    mn = int(p6.RV()["min_applicable_dev_a"])
    dev_ng = p6.dev_ngrams()
    rub_ng = p6.rubric_ngrams()
    for v in versions[1:]:
        doc = p6.layer(v)
        d = rev.diff(p6.layer(doc["parent"])["items"], doc["items"])
        ap = pd.read_parquet(K / p6.appl_file(v))
        ap = ap[ap["dev_part"] == "A"]
        by_id = {x["item_id"]: x for x in doc["items"]}
        for i in d["added"] + d["modified"]:
            n = sum(1 for a in ap["applicable_item_ids"] if i in set(a))
            assert n >= mn, (v, i, n)
            g = rev.ngrams(lay.item_text(by_id[i]))
            assert not (g & dev_ng), (v, i)
            assert not (g & rub_ng), (v, i)


def test_version_runs(iterations, cache):
    """Responses and reviews of every evaluated version follow from the cache and the frozen pipeline."""
    for k in iterations:
        v = p6.new(k)
        resp = p6.read(p6.CFG(), v, "responses")
        assert list(resp["key"]) == p6.dev_keys()
        for r in resp.to_dict("records"):
            again = p6.response_row(k, r["key"], cache)
            for f in ("response", "valid", "system_error", "cache_key", "layer_version"):
                assert again[f] == r[f], (v, r["key"], f)
            assert list(again["routed_items"]) == list(r["routed_items"])
        revw = p6.read(p6.CFG(), v, "reviews")
        assert list(revw["key"]) == list(resp["key"])
        rows = p6.version_rows(k)
        for r, x in zip(rows, revw.to_dict("records")):
            again = p5.review_row(cache, r)
            for f in ("acceptable", "defect_free", "system_error", "n_errors", "n_unsupported", "overall"):
                assert again[f] == x[f] or (again[f] != again[f] and x[f] != x[f]), (v, r["key"], f)
            if not x["system_error"]:
                assert x["acceptable"] == (x["overall"] >= 4 and x["factual_accuracy"] >= 4 and not x["critical"])
                assert x["defect_free"] == (x["acceptable"] and x["n_errors"] == 0)
                assert (not x["acceptable"]) == bool(x["corrected_response"])


def test_stopping_rule(iterations):
    for k in iterations:
        d = J(R / f"iteration_{k}" / "decision.json")
        again = p6.decide(p6.base(k), p6.new(k), k)
        assert again["accepted"] == d["accepted"]
        for part in ("dev_a", "dev_b", "unsupported"):
            for key, val in again[part].items():
                if isinstance(val, bool):
                    assert val == d[part][key], (k, part, key)
                else:
                    assert close(val, d[part][key]), (k, part, key)
    for k in range(2, p6.iterations() + 1):
        prev = J(R / f"iteration_{k - 1}" / "decision.json") if (R / f"iteration_{k - 1}" / "decision.json").exists() else None
        if prev is None or not prev.get("accepted"):
            assert not p6.active(k) and not (R / f"iteration_{k}" / "decision.json").exists()
    fin = J(K / "final.json")
    assert fin["final_version"] == rev.final_version(p6.versions_table())
    assert fin["h3_testable"] == (fin["final_version"] != "v1")
    ev = pd.read_parquet(R / "evolution_dev.parquet")
    assert sorted(ev["layer_version"].unique()) == sorted(["v1"] + p6.evaluated_versions())


def test_routing_check():
    rc_ = J(R / "routing_check.json")
    units = p6.units_for(p6.CFG(), J(K / "final.json")["final_version"])
    share = rev.attribution_table(units)["shares"]["classification"]
    assert close(share, rc_["classification_share"])
    assert not rc_["triggered"] and share <= float(p6.RV()["routing_adjustment_share"])


def test_preregistration():
    from src.guards import assert_no_test_access

    assert_no_test_access()
    plan = config.load_yaml("analysis_plan.yaml")
    for key in ("test_set", "configurations", "layer", "endpoints", "confirmatory_family", "statistics", "verdicts",
                "definitions", "consistency_study", "secondary_analyses", "value_classes", "cost_model",
                "automatic_sending", "reviewer"):
        assert plan.get(key), key
    again = p6.analysis_plan()
    for key in again:
        if key != "written":
            assert json.loads(json.dumps(again[key])) == plan[key], key
    fin = J(K / "final.json")
    fam = plan["confirmatory_family"]
    assert fam["n_tests"] == len(fam["tests"]) == (10 if fin["h3_testable"] else 9)
    assert fam["alpha"] == 0.05 and fam["correction"] == "Holm"
    assert plan["endpoints"]["primary"] == J(config.path("results", "phase05", "endpoint_decision.json"))["primary"]
    bd = J(config.path("results", "phase05", "budget_decision.json"))["decision"]
    assert [c["config"] for c in plan["configurations"]] == bd["configs"]
    assert plan["test_set"]["block"] == bd["block"]
    assert plan["layer"]["final_version"] == fin["final_version"]
    assert {"H5", "H7"} <= set(plan["statistics"]["gee"])


def test_test_lock():
    from src.guards import assert_no_test_access

    assert_no_test_access()
    man = J(P / "splits_manifest.json")
    for f in ("test_pool.parquet", "test_stress.parquet"):
        assert config.sha256_file(P / f) == man["locked"][f]["sha256"], f


def test_memoria():
    from src.report import memoria

    assert memoria.check(6) == []
    text = memoria.docx_text()
    assert "Layer revision loop" in text and "Stopping rule" in text
