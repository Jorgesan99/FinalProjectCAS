"""Phase 11 validation tests (whole-layer comparison across the four models). They read the stored pilot and test
tables, the response cache, the call log and the statistics, and recompute every deterministic result; no model is
called and the locked test files are only hashed through the guard's log."""
from __future__ import annotations

import json
import sqlite3

import pandas as pd
import pytest

from src import config
from src.evaluate import reviewer as rv
from src.generate import generator as gen
from src.io_safe import read_json, read_jsonl
from src.phases import phase04 as p4
from src.phases import phase07 as p7
from src.phases import phase11 as P
from src.phases.common import content_hash

R = config.path("results", "phase11")


def J(p):
    return json.loads(p.read_text(encoding="utf-8"))


def ts(x: str):
    import datetime as dt

    return dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))


@pytest.fixture(scope="module")
def cache():
    from src.llm import ResponseCache

    return ResponseCache(config.path("results", "cache", "cache.sqlite"))


@pytest.fixture(scope="module")
def resp():
    return P.responses_all()


@pytest.fixture(scope="module")
def reviews():
    frames = [P.read_new(c, "reviews") for c in P.test_cfgs()] + [pd.read_parquet(config.path(P.cons_path("reviews")))]
    return pd.concat(frames, ignore_index=True)


def test_addendum_before_generation(resp):
    rec = J(R / "addendum.json")
    assert P.addendum_hash() == rec["sha256"]
    written = ts(config.load_yaml(str(config.path(P.ADDENDUM)))["written"])
    assert ts(rec["written"]) == written
    keys = {k for ks in resp["chain_keys"] for k in ks}
    first = [ts(r["ts"]) for r in read_jsonl(config.path("results", "logs", "calls.jsonl"))
             if not r.get("cache_hit") and str(r.get("run_id", "")).startswith("p11-") and r.get("key") in keys]
    assert first and min(first) > written
    acc = [ts(e["ts"]) for e in read_jsonl(config.path("results", "logs", "test_access.jsonl")) if int(e.get("phase", -1)) == 11]
    assert acc and min(acc) > written
    entry = J(R / "entry.json")["frozen"]
    for f in ("configs/analysis_plan.yaml", "report/analysis/verdicts.json"):
        assert config.sha256_file(config.path(f)) == entry[f], f
    m6 = J(config.path("results", "phase06", "manifest_latest.json"))
    assert content_hash(config.path("configs", "analysis_plan.yaml")) == m6["outputs"]["configs/analysis_plan.yaml"]
    m8 = J(config.path("results", "phase08", "manifest_latest.json"))
    assert content_hash(config.path("report", "analysis", "verdicts.json")) == m8["outputs"]["report/analysis/verdicts.json"]


def test_same_block():
    e11 = P.emails_df()
    e7 = p7.emails_df()
    assert list(e11["key"]) == list(e7["key"])
    for c in ("split", "subject", "body", "query_type", "situation"):
        assert list(e11[c]) == list(e7[c]), c
    u = J(R / "unlock.json")
    assert u["emails"] == J(config.path("results", "phase07", "unlock.json"))["emails"]
    assert u["locked_sha256"] == p7.locked_hashes()


def test_frozen_inputs():
    assert P.frozen_hashes() == J(R / "entry.json")["frozen"]
    f6l = p4.cfgs()["F-6L"]
    keys = P.test_keys()[:5] + P.test_keys()[-3:]
    for c in P.test_cfgs():
        cfg = P.cfg_of(c)
        for k in keys:
            mine = P.make(P.Item("test", c, k, 0, "flex"), 0, "")
            ref = gen.request("F-6L" if gen.kind_of(cfg) == "full" else "D-6L",
                              f6l if gen.kind_of(cfg) == "full" else p4.cfgs()["D-6L"], P.test_rows()[k],
                              P.kn(P.layer_for(c)), p4.frozen_base(), None, 0, "", "flex", p4.MODELS(), p4.EXP())
            assert (mine.system, mine.user) == (ref.system, ref.user), (c, k)
            assert mine.prompt_version == ref.prompt_version


def test_gpt41_first_p11(resp):
    snap41 = p4.snapshot("4.1m")
    keys = {k for ks in resp["chain_keys"] for k in ks}
    gen41, other = [], []
    for r in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if r.get("cache_hit") or not str(r.get("run_id", "")).startswith("p11-") or r.get("key") not in keys:
            continue
        (gen41 if r.get("model") == snap41 else other).append(r["ts"])
    assert gen41, "no GPT-4.1 mini test generation call in Phase 11"
    if other:
        assert max(gen41) <= min(other), (max(gen41), min(other))


def test_completeness(resp, reviews):
    keys = set(P.test_keys())
    for c in P.test_cfgs():
        d = resp[(resp["config_id"] == c) & (resp["sample_index"] == 0)]
        assert set(d["key"]) == keys and len(d) == len(keys), c
    ck = set(P.cons_keys())
    c = resp[resp["sample_index"] > 0]
    for si in P.XC()["consistency"]["extra_generations"]:
        d = c[(c["config_id"] == P.cons_cfg()) & (c["sample_index"] == int(si))]
        assert set(d["key"]) == ck, si
    assert len(reviews) == len(resp)
    known = set(P.refusals()) | set(P.no_results())
    for r in resp[~resp["valid"] | resp["system_error"]].itertuples():
        assert r.chain_keys[-1] in known or r.final_problem in ("schema", "empty", "language", "placeholder", "truncated"), r.key
    pv = J(R / "pilot_validation.json")
    assert set(pv["configs"]) == set(P.pilot_cfgs())


def test_review_schema(reviews):
    ok = reviews[~reviews["system_error"]]
    for d in rv.SCORES:
        assert ok[d].between(1, 5).all() and (ok[d] == ok[d].round()).all(), d
    assert all(set(x) <= set(rv.CATEGORIES) for x in ok["error_categories"])
    assert not reviews.loc[reviews["system_error"], "acceptable"].any()
    main = ok[ok["sample_index"] == 0]
    has = main["corrected_response"].fillna("").str.strip().str.len() > 0
    assert (~has | ~main["acceptable"]).all()
    assert set(main.loc[~main["acceptable"] & ~has, "correction_source"]) <= {"not_sampled"}


def test_endpoint_logic(reviews):
    ok = reviews[~reviews["system_error"]]
    for r in ok.to_dict("records"):
        ep = rv.endpoints({"scores": {d: int(r[d]) for d in rv.SCORES}, "errors": json.loads(r["errors"])})
        assert ep["acceptable"] == bool(r["acceptable"]) and ep["defect_free"] == bool(r["defect_free"]), r["key"]


def test_rubric_independence(cache, resp):
    from src.phases import phase05 as p5

    chk = rv.rubric_independence(p5.selection()["rubric"], p5.layer_texts())
    assert chk["ok"], chk
    ok = resp[resp["valid"] & ~resp["system_error"]]
    systems = set()
    for row in ok.sample(n=min(200, len(ok)), random_state=11).to_dict("records"):
        req = p7.main_req(row)
        assert p5.lookup(cache, req)[0] is not None, row["rid"]
        e = P.test_rows()[row["key"]]
        parts = rv.email_parts(e["subject"], e["body"])
        assert req.user == (f"Customer e-mail\n\nSubject: {parts['subject']}\n\n{parts['body']}\n\n---\n\n"
                            f"Draft reply to review\n\n{row['response'].strip()}")
        systems.add(req.system)
    assert len(systems) == 1
    assert not rv.ITEM_ID_RE.search(systems.pop())


def test_consistency_real_calls(resp):
    calls = {r["key"] for r in read_jsonl(config.path("results", "logs", "calls.jsonl"))
             if not r.get("cache_hit") and str(r.get("run_id", "")).startswith("p11-")}
    d = resp[(resp["config_id"] == P.cons_cfg()) & resp["key"].isin(P.cons_keys())]
    for key, g in d.groupby("key"):
        ks = list(g["cache_key"])
        assert len(set(ks)) == len(ks) == 1 + len(P.XC()["consistency"]["extra_generations"]), key
        for r in g[g["sample_index"] > 0].itertuples():
            if r.valid:
                assert r.cache_key in calls, (key, r.sample_index)


def test_stats_reproducible():
    again = P.compute_stats(P.main_table())
    assert json.dumps(again, sort_keys=True) == json.dumps(J(R / "stats.json"), sort_keys=True)


def test_addendum_adherence():
    s = J(R / "stats.json")
    ad = config.load_yaml(str(config.path(P.ADDENDUM)))
    planned = [t["id"] for t in ad["family"]["tests"]]
    assert [r["id"] for r in s["family"]] == planned and len(planned) == 16
    adj = p7.holm([r["p"] for r in s["family"]])
    assert all(abs(a - r["p_holm"]) < 1e-12 for a, r in zip(adj, s["family"]))
    for c in s["secondary"]["contrasts"]:
        assert "p_holm" not in c and "significant" not in c
    assert ad["configurations"]["secondary_run"] == P.secondary_on()


def test_cost_reconciliation(resp):
    by_key: dict = {}
    for rec in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if rec.get("cache_hit"):
            continue
        by_key[rec["key"]] = by_key.get(rec["key"], 0.0) + float(rec.get("cost_usd") or 0)
    refused = set(P.refusals()) | set(P.no_results())
    for name, f in resp.groupby("run_name"):
        keys = {k for ks in f["chain_keys"] for k in ks} - refused
        missing = [k for k in keys if k not in by_key]
        assert not missing, (name, missing[:3])
    con = sqlite3.connect(str(config.path(P.SQLITE)))
    db = con.execute("select coalesce(sum(cost_usd),0) from p11_responses").fetchone()[0]
    con.close()
    assert abs(db - float(resp["cost_usd"].sum())) < 1e-6
    mc = pd.read_csv(R / "metrics_by_config.csv")
    t = P.main_table()
    for r in mc[mc["split"] == "test"].to_dict("records"):
        d = t[(t["run_name"] == r["run_name"]) & (t["split"] == "test")]
        assert abs(float(d["gen_cost_usd"].mean()) - r["gen_cost_per_reply"]) < 1e-12, r["run_name"]


def test_sqlite_tables():
    con = sqlite3.connect(str(config.path(P.SQLITE)))
    names = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    need = {"p11_responses", "p11_reviews", "p11_rule_checks", "p11_jis", "p11_consistency_by_email", "p11_metrics_by_config",
            "p11_statistics", "p11_tokens", "p11_generation_cost", "p11_documents"}
    assert need <= names, need - names
    assert {"responses", "reviews", "metrics_by_config"} <= names
    con.close()


def test_test_lock():
    from src.guards import assert_no_test_access

    assert_no_test_access()
    assert J(R / "unlock.json")["locked_sha256"] == p7.locked_hashes()
