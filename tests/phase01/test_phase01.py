"""Phase 1 validation tests (data preparation). They read the stored outputs and recompute every
rule from them; no model is called. The test pool is read through its label columns only."""
from __future__ import annotations

import json
from collections import Counter

import numpy as np
import pandas as pd
import pytest

from src import config

P = config.path("data", "processed")
R = config.path("results", "phase01")
SITS = ["urgent", "other_department", "aggressive_tone"]
LABEL_COLS = ["ticket_id", "queue", "priority", "tags_gold", "situations", "urgent", "other_department",
              "aggressive_tone", "explicit_urgency"]


def _read(name, columns=None):
    df = pd.read_parquet(P / name, columns=columns)
    for c in ("tags_gold", "situations", "raw_tags"):
        if c in df.columns:
            df[c] = [list(v) for v in df[c]]
    return df


@pytest.fixture(scope="module")
def tax():
    return json.loads((P / "taxonomy.json").read_text(encoding="utf-8"))["themes"]


@pytest.fixture(scope="module")
def frames():
    return {"pool": _read("pool.parquet"), "dev": _read("dev.parquet"),
            "test": _read("test_pool.parquet", LABEL_COLS + ["block", "order"] + [f"sample_weight_b{k}" for k in range(1, 5)])}


def test_schema(frames, tax):
    ids = {t["tag_id"] for t in tax}
    clean = pd.read_parquet(config.path("data", "interim", "en_clean.parquet"))
    for c in ["ticket_id", "subject", "body", "text", "answer", "type", "queue", "priority", "raw_tags", "lang_prob"]:
        assert c in clean.columns, c
    assert clean["ticket_id"].is_unique and clean["text"].str.len().min() > 0
    for name, df in frames.items():
        assert df["ticket_id"].is_unique, name
        assert df["ticket_id"].str.fullmatch(r"T\d{6}").all(), name
        assert df["tags_gold"].map(len).min() >= 1, name
        assert all(set(v) <= ids for v in df["tags_gold"]), name
        if "text" in df.columns:
            assert df["text"].notna().all() and (df["text"].str.len() > 0).all(), name


def test_language():
    from src.data.prepare import english_prob

    clean = pd.read_parquet(config.path("data", "interim", "en_clean.parquet"))
    thr = config.experiments_cfg()["data"]["english_min_prob"]
    assert (clean["lang_prob"] >= thr).all()
    probs = json.loads((R / "work" / "lang_probs.json").read_text(encoding="utf-8"))
    rng = np.random.default_rng(0)
    sample = rng.choice(sorted(probs), size=min(120, len(probs)), replace=False)
    cleaned = pd.read_parquet(R / "work" / "cleaned.parquet", columns=["ticket_id", "text"]).set_index("ticket_id")
    for tid in sample:
        p = english_prob(cleaned.loc[tid, "text"])
        assert (p >= thr) == (probs[tid] >= thr), tid


def test_dedup(frames):
    from src.data.prepare import near_duplicate_pairs, norm_for_hash, tfidf_matrix

    clean = pd.read_parquet(config.path("data", "interim", "en_clean.parquet"), columns=["ticket_id", "text"])
    keys = clean["text"].map(norm_for_hash)
    assert keys.is_unique
    texts = pd.concat([_read("pool.parquet", ["ticket_id", "text"]).assign(s="pool"),
                       _read("dev.parquet", ["ticket_id", "text"]).assign(s="dev"),
                       clean[clean["ticket_id"].isin(set(frames["test"]["ticket_id"]))].assign(s="test")],
                      ignore_index=True)
    X = tfidf_matrix(texts["text"].tolist()).tocsr()
    split = texts["s"].values
    thr = config.experiments_cfg()["data"]["near_duplicate_cosine"]
    cross = []
    for a, others in (("test", ("pool", "dev")), ("dev", ("pool",))):
        ia = np.flatnonzero(split == a)
        ib = np.flatnonzero(np.isin(split, others))
        XbT = X[ib].T.tocsc()
        for s in range(0, len(ia), 1500):
            S = (X[ia[s:s + 1500]] @ XbT).tocoo()
            cross += [(int(ia[s + i]), int(ib[j])) for i, j, v in zip(S.row, S.col, S.data) if v >= thr - 1e-6]
    assert cross == []


def test_disjoint_splits(frames):
    a, b, c = (set(frames[k]["ticket_id"]) for k in ("pool", "dev", "test"))
    assert not (a & b) and not (a & c) and not (b & c)
    stress_t = _read("test_stress.parquet", ["source_ticket_id"])
    stress_d = _read("dev_stress.parquet", ["source_ticket_id", "dev_part"])
    assert set(stress_t["source_ticket_id"]) <= c
    assert set(stress_d["source_ticket_id"]) <= b


def test_taxonomy_quality(frames, tax):
    from src.data.taxonomy import definition_max_cosine, jaccard_pairs, supports

    c = config.experiments_cfg()["data"]
    assert c["taxonomy_min_themes"] <= len(tax) <= c["taxonomy_max_themes"]
    st = json.loads((R / "tag_stats.json").read_text(encoding="utf-8"))
    mapping = pd.read_csv(P / "tag_mapping.csv", keep_default_na=False)
    inf = mapping[mapping["target"] != "non-informative"]
    coverage = inf.loc[inf["target"] != "other", "emails"].sum() / inf["emails"].sum()
    assert coverage >= 0.90
    ids = [t["tag_id"] for t in tax]
    m = dict(zip(mapping["raw_tag"], mapping["target"]))
    clean = pd.read_parquet(config.path("data", "interim", "en_clean.parquet"), columns=["ticket_id", "raw_tags"])
    ho = set(json.loads((R / "work" / "holdout.json").read_text(encoding="utf-8"))["test_candidate_ids"])
    part = clean[~clean["ticket_id"].isin(ho)]
    labels = [{m[t] for t in tl if m.get(t) in set(ids)} for tl in part["raw_tags"]]
    assert len(part) == st["n_emails"]
    assert sum(1 for s in labels if s) / len(labels) >= 0.95
    card = np.mean([len(s) for s in labels if s])
    assert 1.5 <= card <= 4.0
    sup = supports(labels, ids)
    assert all(0.015 <= v <= 0.40 for v in sup.values()), sup
    assert max(jaccard_pairs(labels, ids).values()) < 0.70
    assert definition_max_cosine(tax)[0] < 0.85
    codes = [t["code"] for t in tax]
    assert len(set(codes)) == len(codes) and all(k.isalpha() and k.isupper() and 2 <= len(k) <= 6 for k in codes)
    assert all(t["query_type"] in ("procedure_policy", "technical", "general_info") for t in tax)
    ni = pd.read_csv(P / "non_informative_tags.csv")
    assert set(ni["raw_tag"]) == set(st["non_informative"])
    assert all(ni["share"] > c["non_informative_tag_share"])


def test_situations(frames):
    sit = config.load_yaml("situations.yaml")
    man = json.loads((P / "splits_manifest.json").read_text(encoding="utf-8"))
    rule = man["urgent_rule"]
    clean = pd.read_parquet(config.path("data", "interim", "en_clean.parquet"), columns=["priority"])
    share = float((clean["priority"] == "high").mean())
    assert abs(share - rule["high_priority_share"]) < 1e-4
    assert rule["rule"] == ("priority_high" if share <= sit["urgent_rule"]["priority_share_threshold"] else "silver_explicit_urgency")
    for name, df in frames.items():
        for s in SITS:
            assert df[s].isin([True, False]).all(), (name, s)
        assert (df["other_department"] == df["queue"].isin(sit["other_department_queues"])).all(), name
        exp_urg = (df["priority"] == "high") if rule["rule"] == "priority_high" else df["explicit_urgency"]
        assert (df["urgent"] == exp_urg).all(), name
        flags = [[s for s in SITS if r[s]] for _, r in df[SITS].iterrows()]
        assert [list(v) for v in df["situations"]] == flags, name


def test_stress_sets():
    c = config.experiments_cfg()["data"]
    res = json.loads((R / "stress_sets.json").read_text(encoding="utf-8"))
    t = _read("test_stress.parquet")
    d = _read("dev_stress.parquet")
    assert res["attempted"] == {"test": c["stress_test"], "dev": c["stress_dev"]}
    assert len(t) + len(d) + len(res["left_out"]) == c["stress_test"] + c["stress_dev"]
    assert res["requests_kept_share"] >= 0.95  # utility-model check of the requests on every attempted rewrite
    for df in (t, d):
        assert df["synthetic"].all() and df["aggressive_tone"].all()
        assert (df["check_keeps_requests"] & df["check_keeps_facts"] & df["check_is_aggressive"]).all()
        assert df["stress_id"].is_unique and (df["text"].str.len() > 0).all()
    assert set(d["dev_part"]) <= {"A", "B"}


def test_blocks(frames, tax):
    test = frames["test"]
    c = config.experiments_cfg()["data"]
    q = c["block_quotas_per_tag"]
    qmap = {t["tag_id"]: t["query_type"] for t in tax}
    pop = test["queue"].value_counts(normalize=True)
    assert set(test["block"].unique()) <= {1, 2, 3, 4, 5}
    used = test[test["block"] <= 4]
    assert used["order"].is_unique and (used["order"] >= 0).all()
    assert (used.sort_values("order")["block"].diff().fillna(0) >= 0).all()  # nested: blocks in order
    avail_tag = Counter(t for v in test["tags_gold"] for t in v)
    for b, quota in enumerate(q, start=1):
        blk = test[test["block"] <= b]
        cnt = Counter(t for v in blk["tags_gold"] for t in v)
        for t in qmap:
            assert cnt[t] >= min(quota, avail_tag[t]), (b, t)
        shares = blk["queue"].value_counts(normalize=True).reindex(pop.index, fill_value=0)
        assert (shares - pop).abs().max() <= 0.05, (b, (shares - pop).abs().max())
        w = blk[f"sample_weight_b{b}"]
        assert w.notna().all() and (w > 0).all() and abs(w.mean() - 1) < 1e-6
    b1 = test[test["block"] <= 1]
    sit_avail = Counter(s for v in test["situations"] for s in v)
    sit_cnt = Counter(s for v in b1["situations"] for s in v)
    for s in SITS:
        assert sit_cnt[s] >= min(30, sit_avail[s]), s
    qt_avail = Counter(x for v in test["tags_gold"] for x in {qmap[t] for t in v})
    qt_cnt = Counter(x for v in b1["tags_gold"] for x in {qmap[t] for t in v})
    for k in set(qmap.values()):
        assert qt_cnt[k] >= min(60, qt_avail[k]), k


def test_split_quotas(frames, tax):
    dev = frames["dev"]
    c = config.experiments_cfg()["data"]
    assert len(dev) == c["dev_size"]
    assert (dev["dev_part"] == "A").sum() == c["dev_a_size"] and (dev["dev_part"] == "B").sum() == c["dev_b_size"]
    ho = set(json.loads((R / "work" / "holdout.json").read_text(encoding="utf-8"))["test_candidate_ids"])
    rest = pd.concat([frames["pool"], dev], ignore_index=True)
    assert not (set(rest["ticket_id"]) & ho)
    avail = Counter(t for v in rest["tags_gold"] for t in v)
    cnt = Counter(t for v in dev["tags_gold"] for t in v)
    for t in (x["tag_id"] for x in tax):
        assert cnt[t] >= min(15, avail[t]), t
    savail = Counter(s for v in rest["situations"] for s in v)
    scnt = Counter(s for v in dev["situations"] for s in v)
    for s in SITS:
        assert scnt[s] >= min(20, savail[s]), s


def test_test_lock():
    from src.guards import assert_no_test_access

    assert_no_test_access()
    man = json.loads((P / "splits_manifest.json").read_text(encoding="utf-8"))
    for f in ("test_pool.parquet", "test_stress.parquet"):
        assert config.sha256_file(P / f) == man["locked"][f]["sha256"], f
    from src.data.prepare import content_hash_df

    for f, v in man["files"].items():
        assert content_hash_df(pd.read_parquet(P / f)) == v["content_sha256"], f


def test_eda():
    s = json.loads(config.path("report", "eda", "eda_summary.json").read_text(encoding="utf-8"))
    for f in s["figures"]:
        p = config.path(f)
        assert p.exists() and p.stat().st_size > 1000, f


def test_memoria():
    from src.report import memoria

    assert memoria.check(1) == []
    text = memoria.docx_text()
    assert "Data" in text and "Tag taxonomy, codes and query types" in text
