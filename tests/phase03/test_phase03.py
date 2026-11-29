"""Phase 3 validation tests (classification and router selection). They read the stored predictions
and recompute every deterministic rule: the thresholds from the dev-A predictions, the routing recalls
from the predictions and the applicability labels, and the router rule from the recalls. No model is
called and the test pool is never read."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from src import config
from src.classify import metrics as mt
from src.classify import router as rt

R = config.path("results", "phase03")
P = config.path("data", "processed")
K = config.path("knowledge")
MODELS = ["41m", "54m", "6L", "6S"]
SITS = ["urgent", "other_department", "aggressive_tone"]


def J(p):
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tags():
    return [t["tag_id"] for t in J(P / "taxonomy.json")["themes"]]


@pytest.fixture(scope="module")
def cc():
    return config.experiments_cfg()["classification"]


@pytest.fixture(scope="module")
def gold():
    dev = pd.read_parquet(P / "dev.parquet", columns=["ticket_id", "tags_gold", "situations", "dev_part"])
    st = pd.read_parquet(P / "dev_stress.parquet", columns=["stress_id", "tags_gold", "situations", "dev_part"])
    out = {}
    for r in dev.itertuples():
        out[r.ticket_id] = {"tags": sorted(r.tags_gold), "sits": sorted(r.situations), "part": r.dev_part, "split": "dev"}
    for r in st.itertuples():
        out[r.stress_id] = {"tags": sorted(r.tags_gold), "sits": sorted(r.situations), "part": r.dev_part,
                            "split": "dev_stress"}
    return out


def frame(m):
    return pd.read_parquet(R / f"dev_pred_{m}.parquet")


def matrices(f, tags):
    C = np.array([[json.loads(x).get(t, 0.0) for t in tags] for x in f["tag_conf_json"]])
    S = np.array([[json.loads(x)[s] for s in SITS] for x in f["sit_conf_json"]])
    prim = np.array([tags.index(p) for p in f["primary_tag"]])
    return C, S, prim, f["fallback_baseline"].to_numpy()


def test_output_validity(tags, cc, gold):
    for m in MODELS + ["baseline"]:
        f = frame(m)
        assert f["key"].is_unique and set(f["key"]) == set(gold), m
        for r in f.itertuples():
            conf = json.loads(r.tag_conf_json)
            assert set(conf) <= set(tags)
            assert all(0 <= v <= 1 for v in conf.values())
            sc = json.loads(r.sit_conf_json)
            assert set(sc) == set(SITS) and all(0 <= v <= 1 for v in sc.values())
            assert len(r.tags_pred) >= 1 and set(r.tags_pred) <= set(tags)
            assert set(r.situations_pred) <= set(SITS)
            assert r.primary_tag in tags
        if m != "baseline":
            assert float(f["fallback_baseline"].mean()) <= cc["max_fallback_share"], m
            assert (f["valid"] == ~f["fallback_baseline"]).all()
            assert (f.loc[f["valid"], "attempts"] >= 1).all() and (f["attempts"] <= cc["attempts"]).all()


def test_determinism():
    d = J(R / "determinism.json")
    g = config.experiments_cfg()["gates"]["classifier_determinism"]
    cfg = config.experiments_cfg()["classification"]
    rates = []
    for m, v in d["models"].items():
        same = sum(1 for a, b in v["pairs_list"] if a == b)
        assert same == v["identical"] and len(v["pairs_list"]) == v["pairs"]
        assert v["pairs"] >= cfg["repeat_emails"] * (1 - cfg["max_fallback_share"]) - 1
        rates.append(same / v["pairs"])
    worst = min(rates)
    status = "pass" if worst >= g["target"] else ("degraded" if worst >= g["floor"] else "fail")
    assert d["status"] == status
    assert status != "fail", f"determinism {worst:.3f} below the floor {g['floor']}"
    from src.io_safe import sqlite_connect

    con = sqlite_connect(config.path("results", "cache", "cache.sqlite"))
    sel = J(R / "prompt_selection.json")
    models = config.models_cfg()
    roles = {"4.1m": "gen_small_gpt4", "5.4m": "gen_small_gpt5", "6L": "gen_small_gpt6", "6S": "gen_strong"}
    for m, v in sel.items():
        snap = models["resolved"][roles[m]]["snapshot"]
        n = con.execute("SELECT COUNT(*) FROM responses WHERE model=? AND prompt_version=? AND sample_index=1",
                        (snap, v["version"])).fetchone()[0]
        assert n >= cfg["repeat_emails"], m   # the repetitions are real calls with sample_index 1


def test_metric_code():
    Y = np.array([[1, 0, 1], [0, 1, 0]], dtype=np.int8)
    Pm = np.array([[1, 1, 0], [0, 1, 0]], dtype=np.int8)
    m = mt.multilabel_metrics(Y, Pm, ["a", "b", "c"])
    assert m["micro_precision"] == pytest.approx(2 / 3) and m["micro_recall"] == pytest.approx(2 / 3)
    assert m["micro_f1"] == pytest.approx(2 / 3)
    assert m["macro_f1"] == pytest.approx((1 + 2 / 3 + 0) / 3)
    assert m["hamming_loss"] == pytest.approx(2 / 6) and m["subset_accuracy"] == pytest.approx(0.5)
    assert mt.search_binary([1, 0, 1, 0], [0.9, 0.6, 0.7, 0.2], [0.5, 0.65, 0.8])[0] == 0.65
    P2 = mt.apply_tags(np.array([[0.1, 0.2, 0.05]]), 0.5, {}, ["a", "b", "c"], [1])
    assert P2.tolist() == [[0, 1, 0]]
    cal = mt.calibration(np.array([[1, 0]]), np.array([[0.95, 0.05]]))
    assert cal["ece"] == pytest.approx(0.05)
    pairs = mt.confusion_pairs([["a", "b"]], [["a", "c"]])
    assert pairs == [{"gold": "b", "predicted": "c", "count": 1}]
    assert rt.choose({"llm": {"recall": 0.90, "tokens": 900}, "baseline": {"recall": 0.885, "tokens": 800},
                      "union": {"recall": 0.95, "tokens": 1200}}, 0.02) == "union"
    assert rt.choose({"llm": {"recall": 0.95, "tokens": 1000}, "baseline": {"recall": 0.94, "tokens": 800},
                      "union": {"recall": 0.95, "tokens": 1200}}, 0.02) == "baseline"
    assert rt.choose({"llm": {"recall": 0.9, "tokens": 1000}, "baseline": {"recall": 0.9, "tokens": 1000},
                      "union": {"recall": 0.8, "tokens": 900}}, 0.02) == "llm"


def test_sanity_floor():
    met = J(R / "metrics_dev.json")
    floor = config.experiments_cfg()["gates"]["classifier_micro_f1_floor"]
    for m in ["4.1m", "5.4m", "6L", "6S"]:
        assert met["classifiers"][m]["dev"]["tags"]["micro_f1"] >= floor, m


def test_thresholds_dev_a(tags, cc, gold):
    g = mt.grid(cc["threshold_grid"])
    for m in MODELS:
        f = frame(m)
        C, S, prim, fb = matrices(f, tags)
        Y = mt.binarize([gold[k]["tags"] for k in f["key"]], tags)
        Ys = mt.binarize([gold[k]["sits"] for k in f["key"]], SITS)
        part = np.array([gold[k]["part"] == "A" for k in f["key"]])
        nat = np.array([gold[k]["split"] == "dev" for k in f["key"]])
        a = part & nat & ~fb
        thr = J(R / f"thresholds_{m}.json")
        t, _ = mt.search_global(Y[a], C[a], tags, prim[a], g)
        assert t == thr["tags_global"], m
        per = {tg: mt.search_binary(Y[a, j], C[a, j], g)[0] for j, tg in enumerate(tags)
               if int(Y[a, j].sum()) >= cc["per_tag_threshold_min_positives"]}
        assert per == thr["tags_per_tag"], m
        for j, s in enumerate(SITS):
            rows = part & ~fb & (np.ones(len(f), bool) if s == "aggressive_tone" else nat)
            assert mt.search_binary(Ys[rows, j], S[rows, j], g)[0] == thr["situations"][s], (m, s)
        Pt = mt.apply_tags(C, thr["tags_global"], thr["tags_per_tag"], tags, prim)
        assert [sorted(tg for tg, x in zip(tags, row) if x) for row in Pt] == [sorted(x) for x in f["tags_pred"]], m


def test_router_rule(gold):
    sel = J(R / "router_selection.json")
    routers = J(R / "routers.json")["routers"]
    margin = config.experiments_cfg()["classification"]["router"]["recall_margin"]
    maxt = config.experiments_cfg()["classification"]["router"]["max_tag_sections"]
    index = J(K / "layer_index.json")
    tokens = {s["key"]: s["tokens"] for s in J(K / "response_layer_v1.json")["sections"]}
    ap = pd.read_parquet(K / "applicability_dev_v1.parquet")
    appl = {k: list(v) for k, v, ok in zip(ap["key"], ap["applicable_item_ids"], ap["ok"]) if ok}
    bl = frame("baseline").set_index("key")
    assert set(sel["configs"]) == {"A-4.1m", "A-5.4m", "A-6L", "A-6S"}
    for cfg, v in sel["configs"].items():
        assert rt.choose(v["stats"], margin) == v["chosen"] == routers[cfg]["router"], cfg
        llm = frame(v["model"].replace(".", "")).set_index("key")
        keys = [k for k in llm.index if gold[k]["part"] == "A" and k in appl]

        def view(fr, k):
            r = fr.loc[k]
            return {"tags": list(r["tags_pred"]), "tag_conf": json.loads(r["tag_conf_json"]),
                    "situations": list(r["situations_pred"]), "primary": r["primary_tag"]}

        for cand in rt.CANDIDATES:
            recs, toks = [], []
            for k in keys:
                routed = rt.route(cand, view(llm, k), view(bl, k), maxt)
                r = rt.recall(appl[k], rt.delivered_items(routed, index))
                if r is not None:
                    recs.append(r)
                    toks.append(rt.routed_tokens(routed, tokens))
            assert np.mean(recs) == pytest.approx(v["stats"][cand]["recall"], abs=1e-9), (cfg, cand)
            assert np.mean(toks) == pytest.approx(v["stats"][cand]["tokens"], abs=1e-9), (cfg, cand)


def test_examples_from_pool():
    pool = set(pd.read_parquet(P / "pool.parquet", columns=["ticket_id"])["ticket_id"])
    ex = J(R / "fewshot.json")["examples"]
    assert len(ex) == config.experiments_cfg()["classification"]["fewshot"]
    assert all(e["ticket_id"] in pool for e in ex)
    versions = J(R / "classifier_versions.json") if (R / "classifier_versions.json").exists() else {}
    for v in versions.values():
        assert all(e["ticket_id"] in pool for e in v.get("contrastive") or [])


def test_test_lock():
    from src.guards import assert_no_test_access

    assert_no_test_access()
    man = J(P / "splits_manifest.json")
    for f in ("test_pool.parquet", "test_stress.parquet"):
        assert config.sha256_file(P / f) == man["locked"][f]["sha256"], f


def test_memoria():
    from src.report import memoria

    assert memoria.check(3) == []
    text = memoria.docx_text()
    assert "Classification" in text and "Router selection" in text
