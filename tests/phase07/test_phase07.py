"""Phase 7 validation tests (final evaluation on the test set). They read the stored test tables, the
response cache, the call log and the statistics, and recompute every deterministic result; no model is
called and the locked test files are only hashed, never read."""
from __future__ import annotations

import json
import math
import sqlite3

import pandas as pd
import pytest

from src import config
from src.evaluate import reviewer as rv
from src.evaluate import rule_checks as rc
from src.io_safe import read_jsonl
from src.phases import phase04 as p4
from src.phases import phase07 as p7

R = config.path("results", "phase07")
P = config.path("data", "processed")


def J(p):
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def cache():
    from src.llm import ResponseCache

    return ResponseCache(config.path("results", "cache", "cache.sqlite"))


@pytest.fixture(scope="module")
def resp():
    return p7.responses_all()


@pytest.fixture(scope="module")
def reviews():
    frames = [p7.read_run(r["name"], "reviews") for r in p7.runs()]
    frames.append(pd.read_parquet(config.path(p7.cons_path("reviews"))))
    return pd.concat(frames, ignore_index=True)


def test_hash_check():
    man = J(P / "splits_manifest.json")
    before = J(R / "unlock.json")["locked_sha256_before"]
    for f in p7.LOCKED:
        h = config.sha256_file(P / f)
        assert h == man["locked"][f]["sha256"] == before[f], f
    from src.guards import assert_no_test_access

    assert_no_test_access()
    acc = read_jsonl(config.path("results", "logs", "test_access.jsonl"))
    assert acc and all(int(a["phase"]) in (7, 11) for a in acc)
    acc7 = [a for a in acc if int(a["phase"]) == 7]
    assert {a["file"] for a in acc7} == {f"data/processed/{f}" for f in p7.LOCKED}


def test_block_frozen(resp):
    plan = p7.AP()["test_set"]
    u = J(R / "unlock.json")
    df = p7.emails_df()
    nat, st = df[df["split"] == "test"], df[df["split"] == "test_stress"]
    assert u["block"] == plan["block"] and len(nat) == plan["emails"] == u["pool_rows_read"]
    assert len(st) == plan["stress_emails"] == u["stress_rows_read"]
    assert nat["block"].between(1, plan["block"]).all()
    assert nat["key"].is_unique and st["key"].is_unique
    want = set(df["key"])
    for r in p7.runs():
        got = set(resp.loc[(resp["run_name"] == r["name"]) & (resp["sample_index"] == 0), "key"])
        assert got == want, r["name"]


def test_gpt41_first():
    gen41, other = [], []
    snap41 = p4.snapshot("4.1m")
    for r in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if r.get("cache_hit") or not str(r.get("run_id", "")).startswith("p7-"):
            continue
        if not str(r.get("prompt_version", "")).startswith("generator_"):
            continue
        (gen41 if r.get("model") == snap41 else other).append(r["ts"])
    assert gen41, "no GPT-4.1 mini generation call in Phase 7"
    if other:
        assert max(gen41) <= min(other), (max(gen41), min(other))


def test_completeness(resp, reviews):
    keys = set(p7.keys())
    for r in p7.runs():
        d = resp[(resp["run_name"] == r["name"]) & (resp["sample_index"] == 0)]
        assert set(d["key"]) == keys and len(d) == len(keys), r["name"]
    ck = set(p7.cons_keys())
    assert len(ck) == int(p7.cons()["emails"])
    c = resp[resp["sample_index"] > 0]
    for cfg_id, layer in p7.cons_runs():
        for si in p7.cons()["extra_generations"]:
            d = c[(c["config_id"] == cfg_id) & (c["layer_version"] == layer) & (c["sample_index"] == int(si))]
            assert set(d["key"]) == ck, (cfg_id, si)
    assert len(reviews) == len(resp)
    rid_r = set(resp["config_id"] + "/" + resp["layer_version"] + "/" + resp["key"] + "#" + resp["sample_index"].astype(str))
    rid_v = set(reviews["config_id"] + "/" + reviews["layer_version"] + "/" + reviews["key"] + "#" + reviews["sample_index"].astype(str))
    assert rid_r == rid_v
    bad = resp[~resp["valid"] | resp["system_error"]]
    known = set(p7.refusals()) | set(p7.no_results())
    for r in bad.itertuples():
        assert r.chain_keys[-1] in known or r.final_problem in ("schema", "empty", "language", "placeholder", "truncated"), r.key


def test_review_schema(reviews, resp):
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
    assert not reviews.loc[reviews["system_error"], "acceptable"].any()
    main = ok[ok["sample_index"] == 0]
    has = main["corrected_response"].fillna("").str.strip().str.len() > 0
    assert (~has | ~main["acceptable"]).all()
    assert set(main.loc[~main["acceptable"] & ~has, "correction_source"]) <= {"not_sampled"}
    assert set(main.loc[~main["acceptable"] & has, "correction_source"]) <= {"review", "correction_call"}


def test_endpoint_logic(reviews):
    ok = reviews[~reviews["system_error"]]
    for r in ok.to_dict("records"):
        rev = {"scores": {d: int(r[d]) for d in rv.SCORES}, "errors": json.loads(r["errors"])}
        ep = rv.endpoints(rev)
        assert ep["acceptable"] == bool(r["acceptable"]), r["key"]
        assert ep["defect_free"] == bool(r["defect_free"]), r["key"]
        assert abs(ep["qi"] - float(r["qi"])) < 1e-9


def test_rubric_independence(cache, resp):
    from src.phases import phase05 as p5

    sel = p7.selection()
    chk = rv.rubric_independence(sel["rubric"], p5.layer_texts())
    assert chk["ok"], chk
    systems = set()
    ok = resp[resp["valid"] & ~resp["system_error"]]
    for row in ok.sample(n=min(300, len(ok)), random_state=7).to_dict("records"):
        req = p7.main_req(row)
        parsed, _ = p5.lookup(cache, req)
        assert parsed is not None, row["rid"]
        e = p7.rows()[row["key"]]
        parts = rv.email_parts(e["subject"], e["body"])
        assert req.user == (f"Customer e-mail\n\nSubject: {parts['subject']}\n\n{parts['body']}\n\n---\n\n"
                            f"Draft reply to review\n\n{row['response'].strip()}")
        systems.add(req.system)
    assert len(systems) == 1
    system = systems.pop()
    assert not rv.ITEM_ID_RE.search(system)
    assert rv.technical_doc() in system


def test_checks_recompute(resp):
    ch = p7.rules()
    for r in p7.runs()[:3]:
        jis = p7.read_run(r["name"], "jis").set_index("key")
        d = resp[(resp["run_name"] == r["name"]) & (resp["sample_index"] == 0) & resp["valid"] & ~resp["system_error"]]
        for row in d.head(40).to_dict("records"):
            j = rc.jis(p7.checks_for(row, ch["version"]), tuple(ch["excluded"]))
            assert abs(j["jis"] - float(jis.loc[row["key"], "jis"])) < 1e-9, row["key"]


def test_consistency_real_calls(resp):
    calls = {r["key"] for r in read_jsonl(config.path("results", "logs", "calls.jsonl"))
             if not r.get("cache_hit") and str(r.get("run_id", "")).startswith("p7-")}
    for cfg_id, layer in p7.cons_runs():
        d = resp[(resp["config_id"] == cfg_id) & (resp["layer_version"] == layer) & resp["key"].isin(p7.cons_keys())]
        for key, g in d.groupby("key"):
            ks = list(g["cache_key"])
            assert len(set(ks)) == len(ks) == 1 + len(p7.cons()["extra_generations"]), (cfg_id, key)
            for r in g[g["sample_index"] > 0].itertuples():
                if r.valid:
                    assert r.cache_key in calls, (cfg_id, key, r.sample_index)


def test_stats_reproducible():
    t, ce = p7.stats_inputs()
    again = p7.compute_stats(t, ce)
    stored = J(R / "stats.json")
    assert json.dumps(again, sort_keys=True) == json.dumps(stored, sort_keys=True)


def test_cost_reconciliation(resp):
    by_key: dict = {}
    for rec in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if rec.get("cache_hit"):
            continue
        by_key[rec["key"]] = by_key.get(rec["key"], 0.0) + float(rec.get("cost_usd") or 0)
    refused = set(p7.refusals()) | set(p7.no_results())
    for name, f in resp.groupby("run_name"):
        keys = {k for ks in f["chain_keys"] for k in ks} - refused
        missing = [k for k in keys if k not in by_key]
        assert not missing, (name, missing[:3])
        log_total = sum(by_key[k] for k in keys)
        rows_total = float(f["cost_usd"].sum())
        assert abs(rows_total - log_total) <= 0.001 * max(log_total, 1e-9) + 1e-9, (name, rows_total, log_total)
    con = sqlite3.connect(str(config.path(p7.SQLITE)))
    db = con.execute("select coalesce(sum(cost_usd),0) from calls where cache_hit = 0 and run_id like 'p7-%'").fetchone()[0]
    con.close()
    log = sum(float(r.get("cost_usd") or 0) for r in read_jsonl(config.path("results", "logs", "calls.jsonl"))
              if not r.get("cache_hit") and str(r.get("run_id", "")).startswith("p7-"))
    assert abs(db - log) < 1e-6
    for m in p7.cls_models():
        fr = pd.read_parquet(config.path(p7.pred_path(m))).set_index("key")["cost_usd"]
        for c in p7.a_configs():
            if p7.routers()[c]["model_key"] == m:
                e = p7.routing(c)["emails"]
                assert all(abs(e[k]["classification_cost_usd"] - round(float(fr.loc[k]), 8)) < 1e-12 for k in e)


def test_sqlite_integrity():
    con = sqlite3.connect(str(config.path(p7.SQLITE)))
    names = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    need = {"emails", "predictions", "routing", "applicability", "responses", "reviews", "rule_checks", "jis",
            "consistency_by_email", "runs", "calls", "layer_versions", "evolution_dev", "thresholds", "routers", "documents",
            "metrics_by_config", "metrics_by_query_type", "metrics_by_situation", "metrics_by_tag", "metrics_by_combo",
            "metrics_by_coverage", "effects_by_group", "dev_reviews", "dev_responses_a6l", "dev_jis", "dev_predictions"}
    assert need <= names, need - names
    emails = {r[0] for r in con.execute("select key from emails")}
    for t in ("responses", "reviews", "jis", "rule_checks", "predictions", "routing", "applicability"):
        ks = {r[0] for r in con.execute(f"select distinct key from {t}")}
        assert ks <= emails, t
    docs = {r[0] for r in con.execute("select name from documents")}
    assert {"analysis_plan", "cost_model", "stats"} <= docs
    mc = pd.read_sql("select * from metrics_by_config", con)
    for c in ("n", "acceptable", "defect_free", "system_errors", "cost_per_email", "cost_common_per_email"):
        assert not mc[c].isna().any(), c
    con.close()


def test_plan_adherence():
    s = J(R / "stats.json")
    planned = [t["id"] for t in p7.AP()["confirmatory_family"]["tests"] if t["id"] != "H3" or p7.h3_testable()]
    got = [r["id"] for r in s["family"]]
    assert got == planned
    assert s["n_tests"] == len(planned)
    assert all("p_holm" in r and "robustness" in r for r in s["family"])
    adj = p7.holm([r["p"] for r in s["family"]])
    assert all(abs(a - r["p_holm"]) < 1e-12 for a, r in zip(adj, s["family"]))
    for c in s["secondary"]["contrasts"]:
        assert "p_holm" not in c
    assert s["primary"] == p7.primary()


def test_memoria():
    from src.report import memoria

    assert memoria.check(7) == []
    text = memoria.docx_text()
    assert "Final evaluation" in text and "Confirmatory tests" in text
