"""Phase 4 validation tests (response generation). They read the stored plan, routing and responses,
rebuild every prompt from the templates and inputs, follow every attempt chain through the response
cache and compare costs with the call log. No model is called and the test pool is never read."""
from __future__ import annotations

import json

import jsonschema
import pandas as pd
import pytest

from src import config
from src.generate import generator as gen
from src.io_safe import read_jsonl
from src.phases import phase04 as p4

R = config.path("results", "phase04")
P = config.path("data", "processed")


def J(p):
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def plan():
    return J(R / "plan.json")


@pytest.fixture(scope="module")
def frames(plan):
    return {n: pd.read_parquet(config.path(r["path"])) for n, r in plan["runs"].items()}


@pytest.fixture(scope="module")
def cache():
    from src.llm import ResponseCache

    return ResponseCache(config.path("results", "cache", "cache.sqlite"))


@pytest.fixture(scope="module")
def frozen():
    return J(R / "frozen.json")


def item_of(row, run) -> p4.Item:
    return p4.Item(row.config_id, row.key, row.base_prompt_version, p4.processing_of(p4.mkey(row.config_id), row.key, run))


def test_completeness(plan, frames):
    cfg = p4.gc()
    assert set(plan["runs"]) == ({f"pilot/{c}" for c in p4.cfgs()} | {f"dev/{c}" for c in cfg["dev_runs"]["dev"]}
                                 | {f"dev_b/{c}" for c in cfg["dev_runs"]["dev_b"]})
    df = p4.dev_df()
    nat_a = set(df.loc[p4.mask(df, "A", True), "key"])
    assert len(plan["pilot_keys"]) == cfg["pilot_emails"] and set(plan["pilot_keys"]) <= nat_a
    assert plan["standard_keys"] == plan["pilot_keys"][:config.experiments_cfg()["llm"]["standard_pilot_emails"]]
    for name, run in plan["runs"].items():
        f = frames[name]
        assert list(f["key"]) == list(run["keys"]), name
        assert f["key"].is_unique and (f["config_id"] == run["config"]).all(), name
        if run["split"] == "dev":
            assert set(run["keys"]) == set(df["key"])
        if run["split"] == "dev_b":
            assert set(run["keys"]) == set(df.loc[p4.mask(df, "B", True), "key"])
    assert sum(len(f) for f in frames.values()) == plan["pairs"]


def test_response_validity(frames):
    cfg = p4.gc()
    total = errors = 0
    for name, f in frames.items():
        kind = gen.kind_of(p4.cfgs()[f["config_id"].iloc[0]])
        sch = gen.schema(kind)
        for r in f.itertuples():
            total += 1
            assert r.valid != r.system_error, (name, r.key)
            if r.system_error:
                errors += 1
                assert r.final_problem in ("refused", "no_result", "truncated") + gen.TEMPLATE_DEFECTS, (name, r.key)
                continue
            assert r.response.strip(), (name, r.key)
            assert gen.english_prob(r.response) >= float(cfg["english_min_prob"]), (name, r.key)
            assert not gen.unknown_tokens(r.response, p4.email_of(r.key)), (name, r.key)
            d = {"response": r.response, "needs_escalation": bool(r.needs_escalation),
                 "info_requested": list(r.info_requested)}
            if kind in gen.WITH_ITEMS:
                d["items_applied"] = list(r.items_applied)
            else:
                assert len(r.items_applied) == 0
            jsonschema.validate(d, sch)
            assert 1 <= r.attempts <= cfg["attempts"]
    assert errors / total <= float(cfg["system_errors"]["floor"]) + 1e-12


def test_prompt_isolation(frames, cache, frozen):
    kn = p4.kn()
    doc = kn.document
    all_ids = kn.active_ids()
    routing = J(R / "routing.json")
    seen = set()
    for name, f in frames.items():
        run = name.split("/")[0]
        for r in f.itertuples():
            assert r.base_prompt_version == frozen["base"]
            st, _, _, parsed, hits = p4.walk(cache, item_of(r, run))
            assert st != "missing", (name, r.key)
            assert [h["key"] for h in hits] == list(r.chain_keys) and hits[-1]["key"] == r.cache_key, (name, r.key)
            if st == "ok":
                assert parsed["response"] == r.response
            if r.cache_key in seen:
                continue
            seen.add(r.cache_key)
            cfg = p4.cfgs()[r.config_id]
            kind = gen.kind_of(cfg)
            assert r.prompt_version == gen.TEMPLATES[kind]
            routed = p4.routed_for(r.config_id, r.key)
            system, user = gen.render_prompt(kind, r.base_prompt_version, kn, p4.rows()[r.key], routed)
            assert system.startswith(gen.base_text(kn, r.base_prompt_version))
            email = gen.email_text(r.base_prompt_version, p4.rows()[r.key])
            assert user.endswith(email)
            text = (system + "\n" + user[:len(user) - len(email)])
            ids = set(gen.ITEM_IN_TEXT_RE.findall(text))
            if kind == "nodoc":
                assert doc not in text and "## TD-01" not in text and kn.profile in system
            else:
                assert system.count(doc) == 1, (name, r.key)
            if kind in ("nodoc", "doc"):
                assert not ids and "# Structured guidance" not in text, (name, r.key)
            elif kind == "arch":
                exp = set(routing["configs"][r.config_id]["emails"][r.key]["items"])
                assert ids == exp == set(r.routed_items), (name, r.key)
                static = {i for s in gen.static_sections() for i in kn.section_ids(s)}
                assert static <= set(gen.ITEM_IN_TEXT_RE.findall(system))
                assert not (set(gen.ITEM_IN_TEXT_RE.findall(system)) - static)
            else:
                assert ids == all_ids == set(r.routed_items), (name, r.key)


def test_routing(frames):
    stored = J(R / "routing.json")
    recomputed = p4.compute_routing()
    assert json.loads(config.canonical_json(recomputed)) == json.loads(config.canonical_json(stored))
    maxt = int(config.experiments_cfg()["classification"]["router"]["max_tag_sections"])
    for name, f in frames.items():
        for r in f.itertuples():
            if gen.kind_of(p4.cfgs()[r.config_id]) != "arch":
                assert len(r.routed_tags) == 0 and len(r.routed_situations) == 0 and r.classification_cost_usd == 0
                continue
            e = stored["configs"][r.config_id]["emails"][r.key]
            assert list(r.routed_tags) == e["tags"] and list(r.routed_situations) == e["situations"]
            assert list(r.routed_sections) == e["sections"] and list(r.routed_items) == e["items"]
            assert 1 <= len(e["tags"]) <= maxt and e["sections"][:2] == gen.static_sections()
            assert abs(r.classification_cost_usd - e["classification_cost_usd"]) < 1e-12


def test_cost_reconciliation(frames):
    by_key: dict[str, float] = {}
    for rec in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if rec.get("cache_hit"):
            continue
        by_key[rec["key"]] = by_key.get(rec["key"], 0.0) + float(rec.get("cost_usd") or 0)
    p3 = config.path("results", "phase03")
    routers = J(p3 / "routers.json")["routers"]
    refused = set(p4.refusals()) | set(p4.no_results())
    for name, f in frames.items():
        keys = {k for ks in f["chain_keys"] for k in ks} - refused
        missing = [k for k in keys if k not in by_key]
        assert not missing, (name, missing[:3])
        log_total = sum(by_key[k] for k in keys)
        rows_total = float(f["cost_usd"].sum())
        assert abs(rows_total - log_total) <= 0.001 * max(log_total, 1e-9) + 1e-9, (name, rows_total, log_total)
        cfg_id = f["config_id"].iloc[0]
        if cfg_id in routers and routers[cfg_id]["uses_llm"]:
            pr = pd.read_parquet(p3 / f"dev_pred_{p4.safe(routers[cfg_id]['model_key'])}.parquet").set_index("key")["cost_usd"]
            for r in f.itertuples():
                assert abs(r.classification_cost_usd - round(float(pr.loc[r.key]), 8)) < 1e-12


def test_cache_rerun(plan, frozen):
    from src.llm import LLMClient

    client = LLMClient(mode="replay", run_id="test-cache-rerun",
                       call_log=config.scratch_root() / "test_cache_rerun_calls.jsonl")
    reqs = []
    for name, run in plan["runs"].items():
        if run["split"] != "pilot":
            continue
        for key in run["keys"]:
            it = p4.Item(run["config"], key, frozen["base"], p4.processing_of(p4.mkey(run["config"]), key, "pilot"))
            st, k, req, _, hits = p4.walk(client.cache, it)
            assert st != "missing", (name, key)
            reqs += [p4.make(it, j, hits[j - 1]["reason"] if j else "") for j in range(len(hits))]
    assert client.batch_submit(reqs, chunk_size=100) == []
    assert client.network_requests == 0


def test_frozen_prompts(frozen):
    for v, h in frozen["prompts"].items():
        assert config.sha256_file(config.path("prompts", f"{v}.md")) == h, v
    assert frozen["base"] in frozen["prompts"] and set(gen.TEMPLATES.values()) <= set(frozen["prompts"])
    base = gen.base_text(p4.kn(), frozen["base"])
    assert base.count("Base your answer on the company documentation and do not state company-specific details "
                      "that it does not contain.") == 1
    assert frozen["technical_doc_sha256"] == J(config.path("knowledge", "frozen.json"))["technical_doc.md"]["sha256"]


def test_test_lock():
    from src.guards import assert_no_test_access

    assert_no_test_access()
    man = J(P / "splits_manifest.json")
    for f in ("test_pool.parquet", "test_stress.parquet"):
        assert config.sha256_file(P / f) == man["locked"][f]["sha256"], f


def test_memoria():
    from src.report import memoria

    assert memoria.check(4) == []
    text = memoria.docx_text()
    assert "Response generation" in text and "Pilot" in text
