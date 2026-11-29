"""Phase 2 validation tests (simulated company and knowledge). They read the stored artifacts and
recompute every deterministic rule; the model-based checks (style, traceability, consistency,
coverage, applicability) are read from their stored results. No model is called and the test pool
is never read."""
from __future__ import annotations

import json
import re

import jsonschema
import pandas as pd
import pytest

from src import config
from src.knowledge import document as tdoc
from src.knowledge import layer as lay

K = config.path("knowledge")
R = config.path("results", "phase02")
P = config.path("data", "processed")
SITS = ["urgent", "other_department", "aggressive_tone"]


def J(p):
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tax():
    return J(P / "taxonomy.json")["themes"]


@pytest.fixture(scope="module")
def doc():
    return (K / "technical_doc.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def layer():
    return J(K / "response_layer_v1.json")


@pytest.fixture(scope="module")
def kc():
    return config.experiments_cfg()["knowledge"]


@pytest.fixture(scope="module")
def codes():
    sc = config.load_yaml("situations.yaml")["situations"]
    return {s: sc[s]["code"] for s in SITS}


@pytest.fixture(scope="module")
def keys(tax):
    return lay.section_keys(tax, SITS)


def test_company_profile(kc):
    md = (K / "company_profile.md").read_text(encoding="utf-8")
    co = J(K / "company.json")
    assert co["name"] and co["name"] in md
    assert tdoc.tokens(md) <= kc["company_profile_max_tokens"]
    deps = sorted(d["name"] for d in co["departments"])
    assert deps == sorted(["Customer Support"] + config.load_yaml("situations.yaml")["other_department_queues"])
    assert not [v for v in tdoc.extract_values(md) if v["type"] in ("email", "url", "phone")]


def test_td_structure(doc, tax, kc):
    ids = [m.group(1) for m in tdoc.SECTION_RE.finditer(doc)]
    assert ids and len(ids) == len(set(ids))
    assert ids == [tdoc.td_id(i) for i in range(1, len(ids) + 1)]
    assert kc["td_sections"][0] <= len(ids) <= kc["td_sections"][1]
    outline = J(R / "work" / "outline.json")
    assert [s["td_section"] for s in outline["sections"]] == ids
    covered = {t for s in outline["sections"] for t in s["covers_tags"]}
    assert {t["tag_id"] for t in tax} <= covered
    n = tdoc.tokens(doc)
    assert kc["td_total_tokens"][0] <= n <= kc["td_total_tokens"][1], n
    style = J(R / "knowledge_validation_v1.json")["technical_doc"]["style"]
    for sid, s in tdoc.split_sections(doc).items():
        assert not tdoc.style_flags(s["text"]), sid
        st = style[sid]
        assert st["checked"] and not st["qa_format"] and not st["response_instructions"], sid


def test_facts_catalogue(doc):
    secs = tdoc.split_sections(doc)
    cat = J(K / "technical_facts.json")["facts"]
    assert cat
    ids = [f["fact_id"] for f in cat]
    assert len(ids) == len(set(ids))
    for f in cat:
        assert f["td_section"] in secs, f
        assert f["value"] and f["value"] in secs[f["td_section"]]["text"], f
        assert f["value"] in doc


def test_catalogue_recall(doc, kc):
    cat = J(K / "technical_facts.json")["facts"]
    total = hit = 0
    for sid, s in tdoc.split_sections(doc).items():
        norm = [tdoc.norm_value(f["value"]) for f in cat if f["td_section"] == sid]
        for m in tdoc.extract_values(s["text"]):
            total += 1
            hit += tdoc.value_covered(m["value"], norm)
    assert total > 0
    assert hit / total >= kc["catalogue_recall_min"], (hit, total)


def test_layer_schema(layer, tax, codes, keys, doc):
    jsonschema.validate(layer, lay.LAYER_SCHEMA)
    assert layer["version"] == "v1"
    assert layer["technical_doc_sha256"] == config.sha256_text(doc)
    ids = [x["item_id"] for x in layer["items"]]
    assert len(ids) == len(set(ids))
    code = {f"tag:{t['tag_id']}": t["code"] for t in tax}
    code.update({f"situation:{s}": c for s, c in codes.items()})
    for it in layer["items"]:
        assert it["section"] in keys, it["item_id"]
        k = it["section"]
        if k == "global":
            assert re.fullmatch(r"GL-\d{2}", it["item_id"]) and it["scope"] == "global" and it["type"] == "guideline"
        elif k == "forms":
            assert re.fullmatch(r"FM-\d{2}", it["item_id"]) and it["scope"] == "global" and it["type"] == "form"
        elif k.startswith("tag:"):
            assert it["scope"] == "tag" and it["tag_id"] == k[4:]
            prefix = "QA" if it["type"] == "qa" else "GL"
            assert re.fullmatch(rf"{prefix}-{code[k]}-\d{{2}}", it["item_id"]), it["item_id"]
        else:
            assert it["scope"] == "situation" and it["situation_id"] == k[10:] and it["type"] == "guideline"
            assert re.fullmatch(rf"GL-{code[k]}-\d{{2}}", it["item_id"]), it["item_id"]
        if it["type"] == "qa":
            assert it["question"] and isinstance(it["escalate"], bool)
    idx = J(K / "layer_index.json")
    assert idx == lay.build_index(layer, keys)
    md = (K / "response_layer_v1.md").read_text(encoding="utf-8")
    assert md == lay.render_layer(layer, tax, codes, keys)


def test_layer_coverage(layer, tax, keys):
    c = config.experiments_cfg()["knowledge"]["layer"]
    items = lay.active(layer["items"])
    for key in keys:
        sec = [x for x in items if x["section"] == key]
        kind = lay.section_kind(key)
        if kind == "tag":
            n = sum(x["type"] == "qa" for x in sec)
            assert c["qa_per_tag"][0] <= n <= c["qa_per_tag"][1], (key, n)
        elif kind == "situation":
            assert len(sec) >= c["situation_guidelines_min"], key
        elif kind == "global":
            assert len(sec) >= c["global_guidelines"][0]
        else:
            assert len(sec) >= c["forms"][0]


def test_layer_token_budget(layer, tax, codes, keys):
    c = config.experiments_cfg()["knowledge"]["layer"]
    b = lay.budget_limits(c, len(tax), len(SITS))
    assert layer["budget"] == b
    toks = lay.section_tokens(layer["items"], tax, codes, keys)
    stored = {s["key"]: s["tokens"] for s in layer["sections"]}
    assert stored == toks
    for key, t in toks.items():
        assert t <= lay.limit_of(key, b["limits"]), key
        assert t <= lay.limit_of(key, b["v1_limits"]), (key, t)
    assert sum(toks.values()) <= b["v1_total"] <= b["total"]


def test_layer_regex(layer):
    for it in layer["items"]:
        assert lay.regex_problem(it) is None, it["item_id"]
        if it["pattern"] is None:
            assert it["pattern_example"] is None


def test_traceability(layer, doc):
    td_ids = set(tdoc.split_sections(doc))
    cat = [tdoc.norm_value(f["value"]) for f in J(K / "technical_facts.json")["facts"]]
    cat_set = set(cat)
    for it in lay.active(layer["items"]):
        assert set(it["sources"]) <= td_ids, it["item_id"]
        for v in tdoc.extract_values(lay.item_text(it)):
            assert tdoc.value_covered(v["value"], cat, cat_set), (it["item_id"], v["value"])
    val = J(R / "layer_validation.json")
    assert val["final"]["unsupported_claims"] == 0
    assert val["final"]["value_failures"] == 0
    kept = {x["item_id"] for x in lay.active(layer["items"])}
    for i, claims in val["claims"].items():
        assert i in kept
        for c in claims:
            assert c["supported"] and c["td_section"].strip() in td_ids, (i, c)
    n = config.experiments_cfg()["knowledge"]["layer"]["fix_loops_max"]
    rev = J(R / "work" / f"layer_review_{n}.json")
    assert rev["trace_missing"] == [] and not rev["consistency_missing"]
    draft = {x["item_id"]: x for x in J(R / "work" / f"layer_draft_{n}.json")["items"]}
    accepted = set(val["repairs"]["accepted"])
    repaired = {x["item_id"]: x for x in J(R / "work" / "layer_repaired.json")["items"] if x["section"] in accepted}
    rep = J(R / "work" / "layer_repair_trace.json") if accepted else {}
    assert all(rep[k]["ok"] for k in accepted)
    for it in lay.active(layer["items"]):
        d = repaired.get(it["item_id"]) if it["section"] in accepted else draft[it["item_id"]]
        assert (d["question"], d["text"]) == (it["question"], it["text"]), it["item_id"]
        assert d["info_to_request"][:len(it["info_to_request"])] == it["info_to_request"], it["item_id"]


def test_layer_consistency(layer):
    n = config.experiments_cfg()["knowledge"]["layer"]["fix_loops_max"]
    rev = J(R / "work" / f"layer_review_{n}.json")
    kept = {x["item_id"] for x in lay.active(layer["items"])}
    high = [i for i in rev["issues"] if i["confidence"] == "high" and i["type"] != "duplicate"
            and all(j in kept for j in i["item_ids"])]
    assert high == []
    val = J(R / "layer_validation.json")
    assert val["final"]["high_issues"] == 0


def test_td_applicability(kc):
    cov = J(R / "td_coverage.json")
    dev = pd.read_parquet(P / "dev.parquet", columns=["ticket_id", "dev_part"])
    dev_a = set(dev.loc[dev["dev_part"] == "A", "ticket_id"])
    assert cov["n"] == kc["coverage_emails"]
    assert {r["ticket_id"] for r in cov["rows"]} <= dev_a
    assert all(r["ok"] for r in cov["rows"])
    assert cov["rate"] >= kc["coverage_target"], cov["rate"]


def test_applicability(layer):
    ap = pd.read_parquet(K / "applicability_dev_v1.parquet")
    dev = pd.read_parquet(P / "dev.parquet", columns=["ticket_id"])
    st = pd.read_parquet(P / "dev_stress.parquet", columns=["stress_id"])
    assert set(ap.loc[ap["split"] == "dev", "key"]) == set(dev["ticket_id"])
    assert set(ap.loc[ap["split"] == "dev_stress", "key"]) == set(st["stress_id"])
    assert ap["key"].is_unique and ap["ok"].all()
    active = {x["item_id"] for x in lay.active(layer["items"])}
    for cand, appl in zip(ap["candidate_item_ids"], ap["applicable_item_ids"]):
        assert set(appl) <= set(cand) <= active
    rel = J(R / "applicability_reliability.json")
    sel = next(v for v in rel["versions"] if v["prompt_version"] == rel["selected"])
    g = config.experiments_cfg()["gates"]["applicability"]
    assert sel["pairs"] >= 0.9 * config.experiments_cfg()["knowledge"]["applicability_repeat"]
    assert sel["repeat_agreement"] >= g["repeat_agreement"]["floor"], sel["repeat_agreement"]
    assert sel["mean_jaccard"] >= g["jaccard"]["floor"], sel["mean_jaccard"]
    target_met = sel["repeat_agreement"] >= g["repeat_agreement"]["target"] and sel["mean_jaccard"] >= g["jaccard"]["target"]
    assert sel["status"] == ("pass" if target_met else "degraded")


def test_no_test_data():
    from src.guards import assert_no_test_access

    assert_no_test_access()
    pool = set(pd.read_parquet(P / "pool.parquet", columns=["ticket_id"])["ticket_id"])
    samples = J(R / "work" / "profile_samples.json")
    assert all(set(v) <= pool for v in samples.values())
    dev = set(pd.read_parquet(P / "dev.parquet", columns=["ticket_id"])["ticket_id"])
    st = set(pd.read_parquet(P / "dev_stress.parquet", columns=["stress_id"])["stress_id"])
    ap = pd.read_parquet(K / "applicability_dev_v1.parquet", columns=["key"])
    assert set(ap["key"]) <= dev | st


def test_memoria():
    from src.report import memoria

    assert memoria.check(2) == []
    text = memoria.docx_text()
    name = J(K / "company.json")["name"]
    assert "Simulated company and knowledge" in text and name in text
