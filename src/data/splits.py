"""Development split, pool and the nested test blocks.

* dev: quota sampling (every tag and situation up to its minimum, rarest first) inside the 70% part,
  then a queue-proportional fill to the dev size; dev-A / dev-B by multi-label iterative
  stratification over tags, situations and queue.
* test order: greedy nested blocks that reach the per-tag, per-situation and per-query-type quotas
  while keeping each queue within a few points of its share of the test candidate pool; sampling
  weights per block by post-stratification on (queue, rarest tag).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.data.prepare import derived_seed

SITUATIONS = ["urgent", "other_department", "aggressive_tone"]


def label_matrix(df: pd.DataFrame, items: list[tuple[str, str]], tag_qtype: dict[str, str]) -> np.ndarray:
    """Boolean matrix emails x quota items; items are ("tag", id), ("situation", id) or ("query_type", id)."""
    M = np.zeros((len(df), len(items)), dtype=bool)
    col = {it: k for k, it in enumerate(items)}
    for r, (tags, sits) in enumerate(zip(df["tags_gold"], df["situations"])):
        for t in tags:
            if ("tag", t) in col:
                M[r, col[("tag", t)]] = True
            q = tag_qtype.get(t)
            if q and ("query_type", q) in col:
                M[r, col[("query_type", q)]] = True
        for s in sits:
            if ("situation", s) in col:
                M[r, col[("situation", s)]] = True
    return M


def select_dev(part70: pd.DataFrame, tag_ids: list[str], size: int, min_tag: int, min_sit: int) -> list[str]:
    df = part70.sort_values("ticket_id").reset_index(drop=True)
    rng = np.random.default_rng(derived_seed("dev"))
    items = [("tag", t) for t in tag_ids] + [("situation", s) for s in SITUATIONS]
    M = label_matrix(df, items, {})
    need = np.array([min_tag if k == "tag" else min_sit for k, _ in items])
    need = np.minimum(need, M.sum(0))
    chosen = np.zeros(len(df), dtype=bool)
    order = np.argsort(M.sum(0), kind="stable")  # rarest first
    for j in order:
        have = int((M[:, j] & chosen).sum())
        if have >= need[j]:
            continue
        cand = np.flatnonzero(M[:, j] & ~chosen)
        pick = rng.choice(cand, size=min(len(cand), int(need[j] - have)), replace=False)
        chosen[pick] = True
    if chosen.sum() > size:
        raise ValueError(f"dev quotas need {int(chosen.sum())} emails, more than the dev size {size}")
    # queue-proportional fill
    shares = df["queue"].value_counts(normalize=True)
    while chosen.sum() < size:
        cur = df.loc[chosen, "queue"].value_counts()
        target = shares * size
        gap = (target - cur.reindex(target.index, fill_value=0)).sort_values(ascending=False)
        q = gap.index[0]
        cand = np.flatnonzero((df["queue"].values == q) & ~chosen)
        if len(cand) == 0:
            cand = np.flatnonzero(~chosen)
        chosen[rng.choice(cand)] = True
    return sorted(df.loc[chosen, "ticket_id"].tolist())


def split_dev_ab(dev: pd.DataFrame, tag_ids: list[str], size_a: int) -> dict[str, str]:
    from iterstrat.ml_stratifiers import MultilabelStratifiedShuffleSplit  # type: ignore

    df = dev.sort_values("ticket_id").reset_index(drop=True)
    queues = sorted(df["queue"].unique())
    Y = np.zeros((len(df), len(tag_ids) + len(SITUATIONS) + len(queues)), dtype=int)
    for r, row in df.iterrows():
        for t in row["tags_gold"]:
            Y[r, tag_ids.index(t)] = 1
        for s in row["situations"]:
            Y[r, len(tag_ids) + SITUATIONS.index(s)] = 1
        Y[r, len(tag_ids) + len(SITUATIONS) + queues.index(row["queue"])] = 1
    msss = MultilabelStratifiedShuffleSplit(n_splits=1, test_size=len(df) - size_a,
                                            random_state=derived_seed("dev_ab") % (2 ** 31))
    a_idx, b_idx = next(msss.split(np.zeros(len(df)), Y))
    a_idx, b_idx = sorted(int(i) for i in a_idx), sorted(int(i) for i in b_idx)
    # the stratifier balances labels, not sizes: move the surplus (seeded) to reach the exact sizes
    rng = np.random.default_rng(derived_seed("dev_ab_size"))
    while len(a_idx) > size_a:
        k = int(rng.integers(len(a_idx)))
        b_idx.append(a_idx.pop(k))
    while len(a_idx) < size_a:
        k = int(rng.integers(len(b_idx)))
        a_idx.append(b_idx.pop(k))
    out = {df["ticket_id"].iloc[i]: "A" for i in a_idx}
    out.update({df["ticket_id"].iloc[i]: "B" for i in b_idx})
    return out


def order_blocks(test: pd.DataFrame, tag_ids: list[str], tag_qtype: dict[str, str], tag_quotas: list[int],
                 sit_quota: int, qtype_quota: int, queue_slack: float = 0.03, queue_tol: float = 0.04) -> tuple[pd.DataFrame, list[dict]]:
    """Assign each test-pool email to the first nested block that contains it (1-4; 5 = never used).
    Returns the table with `block` and `order`, and one record per block with its quotas."""
    df = test.sort_values("ticket_id").reset_index(drop=True)
    rng = np.random.default_rng(derived_seed("test_blocks"))
    tiebreak = rng.permutation(len(df)).astype(float) / len(df)
    qtypes = sorted(set(tag_qtype.values()))
    items = [("tag", t) for t in tag_ids] + [("situation", s) for s in SITUATIONS] + [("query_type", q) for q in qtypes]
    M = label_matrix(df, items, tag_qtype)
    avail = M.sum(0)
    queues = df["queue"].values
    qnames = sorted(set(queues))
    pop = np.array([(queues == q).mean() for q in qnames])
    qidx = np.array([qnames.index(q) for q in queues])
    chosen = np.zeros(len(df), dtype=bool)
    block = np.full(len(df), 5, dtype=int)
    order = np.full(len(df), -1, dtype=int)
    pos = 0
    records = []

    def add(i: int, b: int) -> None:
        nonlocal pos
        chosen[i] = True
        block[i] = b
        order[i] = pos
        pos += 1

    for b, tq in enumerate(tag_quotas, start=1):
        need = np.array([tq if k == "tag" else (sit_quota if k == "situation" else qtype_quota) for k, _ in items])
        if b > 1:
            need = np.where([k == "tag" for k, _ in items], need, 0)
        need = np.minimum(need, avail)
        while True:
            have = (M & chosen[:, None]).sum(0)
            deficit = need - have
            open_items = deficit > 0
            if not open_items.any():
                break
            gain = (M[:, open_items] * (1.0 / np.maximum(deficit[open_items], 1))).sum(1)
            gain[chosen] = 0
            if gain.max() <= 0:
                break
            n_cur = chosen.sum() + 1
            cur_share = np.bincount(qidx[chosen], minlength=len(qnames)) / n_cur
            ok_queue = (cur_share + 1.0 / n_cur) <= pop + queue_slack
            masked = np.where(ok_queue[qidx], gain, 0)
            score = masked if masked.max() > 0 else gain
            score = score + 1e-9 * tiebreak * (score > 0)
            add(int(np.argmax(score)), b)
        # queue balance
        while True:
            n_cur = chosen.sum()
            shares = np.bincount(qidx[chosen], minlength=len(qnames)) / max(n_cur, 1)
            gap = pop - shares
            if np.abs(gap).max() <= queue_tol:
                break
            qi = int(np.argmax(gap))
            cand = np.flatnonzero((qidx == qi) & ~chosen)
            if len(cand) == 0:
                break
            add(int(cand[np.argmin(tiebreak[cand])]), b)
        have = (M & chosen[:, None]).sum(0)
        records.append({
            "block": b, "size": int(chosen.sum()), "tag_quota": tq,
            "quota_met_or_pool_max": bool(np.all(have >= need)),
            "pool_max_items": [f"{k}:{v}" for (k, v), a, n in zip(items, avail, need) if a < (tq if k == "tag" else (sit_quota if k == "situation" else qtype_quota)) and (b == 1 or k == "tag")],
            "min_per_tag": int(min(have[k] for k, (kind, _) in enumerate(items) if kind == "tag")),
            "counts": {f"{k}:{v}": int(h) for (k, v), h in zip(items, have)},
            "queue_shares": {q: round(float(s), 4) for q, s in zip(qnames, np.bincount(qidx[chosen], minlength=len(qnames)) / max(chosen.sum(), 1))},
        })
    out = df.copy()
    out["block"] = block
    out["order"] = order
    return out, records


def block_weights(test: pd.DataFrame, tag_support: dict[str, float], n_blocks: int = 4) -> pd.DataFrame:
    """Post-stratification weights per block on (queue, rarest tag), normalised to mean 1 inside the block."""
    df = test.copy()
    rare = [min(tags, key=lambda t: (tag_support.get(t, 0.0), t)) if len(tags) else "" for tags in df["tags_gold"]]
    stratum = pd.Series([f"{q}|{r}" for q, r in zip(df["queue"], rare)], index=df.index)
    pop = stratum.value_counts()
    for b in range(1, n_blocks + 1):
        inb = df["block"] <= b
        cnt = stratum[inb].value_counts()
        w = stratum.map(lambda s: pop[s] / cnt[s] if s in cnt.index else np.nan)
        w = w.where(inb)
        w = w / w[inb].mean()
        df[f"sample_weight_b{b}"] = w.round(8)
    return df
