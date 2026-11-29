"""Exploratory analysis of the prepared data: figures in `report/eda/` and `eda_summary.json`.

Figures are drawn with matplotlib (Agg backend, configuration directory in scratch) into memory and
written with `overwrite_in_place`. The test pool is summarised from its label columns only.
"""
from __future__ import annotations

import io
from collections import Counter

import numpy as np
import pandas as pd

from src import config
from src.io_safe import overwrite_in_place, read_json, write_json

OUT = ("report", "eda")
FIGURES = ["cleaning_counts.png", "volume_queue_type_priority.png", "tag_frequency.png", "tags_per_email.png",
           "query_types.png", "situations_by_split.png", "lengths.png", "tag_cooccurrence.png"]


def _save(fig, name: str) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=130, bbox_inches="tight", metadata={"Software": None})
    import matplotlib.pyplot as plt  # type: ignore

    plt.close(fig)
    rel = "/".join(OUT + (name,))
    overwrite_in_place(config.path(*OUT, name), buf.getvalue())
    return rel


def run(phase: int) -> dict:
    import matplotlib  # type: ignore

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore

    P = config.path("data", "processed")
    R = config.path("results", config.phase_tag(phase))
    themes = read_json(P / "taxonomy.json")["themes"]
    code = {t["tag_id"]: t["code"] for t in themes}
    qtype = {t["tag_id"]: t["query_type"] for t in themes}
    cols = ["ticket_id", "queue", "type", "priority", "tags_gold", "situations"]
    pool = pd.read_parquet(P / "pool.parquet", columns=cols + ["body", "answer"])
    dev = pd.read_parquet(P / "dev.parquet", columns=cols + ["body", "answer", "dev_part"])
    test = pd.read_parquet(P / "test_pool.parquet", columns=cols + ["block"])
    non_test = pd.concat([pool, dev], ignore_index=True)
    allv = pd.concat([non_test[cols], test[cols]], ignore_index=True)
    figs = []

    cl = read_json(R / "cleaning.json")
    steps = [("raw rows", cl["raw_rows"]), ("English", cl["english_rows"]), ("length filter", cl["after_length_filter"]),
             ("language check", cl["after_language_filter"]), ("deduplicated", cl["clean_emails"]),
             ("with a theme", len(allv))]
    fig, ax = plt.subplots(figsize=(7, 3.2))
    ax.barh([s for s, _ in steps][::-1], [v for _, v in steps][::-1], color="#3b6ea5")
    for i, (_, v) in enumerate(steps[::-1]):
        ax.text(v, i, f" {v:,}", va="center", fontsize=8)
    ax.set_xlabel("emails")
    ax.set_title("Emails after each preparation step")
    figs.append(_save(fig, FIGURES[0]))

    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    for ax, col in zip(axes, ("queue", "type", "priority")):
        vc = allv[col].value_counts()
        ax.barh(vc.index[::-1], vc.values[::-1], color="#3b6ea5")
        ax.set_title(col)
    fig.suptitle("Volume by queue, type and priority (all labelled emails)")
    figs.append(_save(fig, FIGURES[1]))

    tc = Counter()
    for v in allv["tags_gold"]:
        tc.update(v)
    order = [t["tag_id"] for t in themes]
    fig, ax = plt.subplots(figsize=(7, 0.28 * len(order) + 1))
    ax.barh([f"{code[t]} {t}" for t in order][::-1], [tc[t] for t in order][::-1], color="#3b6ea5")
    ax.set_xlabel("emails")
    ax.set_title("Tag frequency")
    figs.append(_save(fig, FIGURES[2]))

    n_tags = allv["tags_gold"].map(len)
    fig, ax = plt.subplots(figsize=(5, 3))
    vc = n_tags.value_counts().sort_index()
    ax.bar(vc.index.astype(str), vc.values, color="#3b6ea5")
    ax.set_xlabel("tags per email")
    ax.set_ylabel("emails")
    ax.set_title("Tags per email")
    figs.append(_save(fig, FIGURES[3]))

    qc = Counter()
    for v in allv["tags_gold"]:
        qc.update({qtype[t] for t in v})
    fig, ax = plt.subplots(figsize=(5, 3))
    ax.bar(list(qc.keys()), list(qc.values()), color="#3b6ea5")
    ax.set_ylabel("emails with at least one tag of the type")
    ax.set_title("Query types")
    figs.append(_save(fig, FIGURES[4]))

    sits = ["urgent", "other_department", "aggressive_tone"]
    groups = {"pool": pool, "dev-A": dev[dev["dev_part"] == "A"], "dev-B": dev[dev["dev_part"] == "B"],
              "test block 1": test[test["block"] <= 1], "test pool": test}
    sit_counts = {g: {s: int(sum(s in v for v in d["situations"])) for s in sits} for g, d in groups.items()}
    fig, ax = plt.subplots(figsize=(8, 3.2))
    x = np.arange(len(groups))
    for k, s in enumerate(sits):
        ax.bar(x + (k - 1) * 0.26, [sit_counts[g][s] for g in groups], width=0.26, label=s)
    ax.set_xticks(x)
    ax.set_xticklabels(list(groups))
    ax.set_yscale("log")
    ax.set_ylabel("emails (log scale)")
    ax.legend(fontsize=8)
    ax.set_title("Situations by split")
    figs.append(_save(fig, FIGURES[5]))

    fig, axes = plt.subplots(1, 2, figsize=(10, 3.2))
    axes[0].hist(non_test["body"].str.len(), bins=40, color="#3b6ea5")
    axes[0].set_title("Email body length (characters, pool and dev)")
    axes[1].hist(non_test["answer"].str.len(), bins=40, color="#7a9cc6")
    axes[1].set_title("Reference answer length (characters, pool and dev)")
    figs.append(_save(fig, FIGURES[6]))

    idx = {t: i for i, t in enumerate(order)}
    M = np.zeros((len(non_test), len(order)), dtype=np.int32)
    for r, v in enumerate(non_test["tags_gold"]):
        for t in v:
            M[r, idx[t]] = 1
    co = M.T @ M
    cnt = np.diag(co).astype(float)
    with np.errstate(divide="ignore", invalid="ignore"):
        jac = co / (cnt[:, None] + cnt[None, :] - co)
    np.fill_diagonal(jac, np.nan)
    fig, ax = plt.subplots(figsize=(8, 7))
    im = ax.imshow(jac, cmap="Blues", vmin=0, vmax=max(0.05, float(np.nanmax(jac))))
    ax.set_xticks(range(len(order)))
    ax.set_xticklabels([code[t] for t in order], rotation=90, fontsize=7)
    ax.set_yticks(range(len(order)))
    ax.set_yticklabels([code[t] for t in order], fontsize=7)
    fig.colorbar(im, ax=ax, shrink=0.7, label="co-occurrence Jaccard")
    ax.set_title("Tag co-occurrence (pool and dev)")
    figs.append(_save(fig, FIGURES[7]))

    summary = {
        "emails_labelled": int(len(allv)),
        "by_queue": allv["queue"].value_counts().to_dict(), "by_type": allv["type"].value_counts().to_dict(),
        "by_priority": allv["priority"].value_counts().to_dict(),
        "tag_frequency": {t: int(tc[t]) for t in order},
        "tags_per_email": {"mean": round(float(n_tags.mean()), 3), "distribution": {str(k): int(v) for k, v in vc.items()}},
        "query_type_emails": {k: int(v) for k, v in qc.items()},
        "situations_by_split": sit_counts,
        "body_length": {k: round(float(v), 1) for k, v in non_test["body"].str.len().describe().items()},
        "answer_length": {k: round(float(v), 1) for k, v in non_test["answer"].str.len().describe().items()},
        "max_cooccurrence_jaccard": round(float(np.nanmax(jac)), 4),
        "figures": figs,
    }
    write_json(config.path(*OUT, "eda_summary.json"), summary)
    return {"figures": len(figs)}
