"""Optional human calibration of the automated reviewer.

`export_sample()` writes an Excel form with 60 blind dev responses stratified by configuration
(email, response and empty score columns) to `data/human_ratings/human_sample.xlsx`; the key that
links each row to its review is kept in `results/phase05/human_sample_key.json`.
`import_ratings()` reads the filled form back and reports the weighted kappa on `overall` and the
agreement on `acceptable` in `results/phase05/human_calibration.json`.
"""
from __future__ import annotations

import glob

from src import config
from src.io_safe import read_json, write_json

N_SAMPLE = 60
DIMENSIONS = ["factual_accuracy", "precision", "completeness", "handling", "courtesy", "professionalism", "overall"]


def _reviews():
    import pandas as pd  # type: ignore

    files = sorted(glob.glob(str(config.path("results", "phase05", "dev", "*", "*", "reviews.parquet"))))
    if not files:
        return None
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def export_sample() -> int:
    import pandas as pd  # type: ignore

    rev = _reviews()
    if rev is None:
        print("no dev reviews yet: the human sample is available after Phase 5")
        return 1
    dev = pd.read_parquet(config.path("data", "processed", "dev.parquet"))[["ticket_id", "text"]]
    rev = rev[rev["sample_index"] == 0].merge(dev, on="ticket_id")
    per = max(1, N_SAMPLE // rev["config_id"].nunique())
    sample = (rev.groupby("config_id", group_keys=False)
              .apply(lambda g: g.sample(min(len(g), per), random_state=config.GLOBAL_SEED))
              .sample(frac=1, random_state=config.GLOBAL_SEED).head(N_SAMPLE).reset_index(drop=True))
    sample["sample_id"] = [f"H{i + 1:03d}" for i in range(len(sample))]
    form = sample[["sample_id", "text", "response"]].rename(columns={"text": "email"})
    for d in DIMENSIONS:
        form[d] = None
    form["critical_error"] = None
    out = config.path("data", "human_ratings", "human_sample.xlsx")
    out.parent.mkdir(parents=True, exist_ok=True)
    form.to_excel(out, index=False)
    write_json(config.path("results", "phase05", "human_sample_key.json"),
               sample[["sample_id", "ticket_id", "config_id", "layer_version", "overall", "acceptable"]]
               .to_dict(orient="records"))
    print(f"wrote {out}")
    return 0


def import_ratings() -> int:
    import pandas as pd  # type: ignore
    from sklearn.metrics import cohen_kappa_score  # type: ignore

    form_p = config.path("data", "human_ratings", "human_sample.xlsx")
    key = read_json(config.path("results", "phase05", "human_sample_key.json"), None)
    if not form_p.exists() or not key:
        print("no human sample to import")
        return 1
    form = pd.read_excel(form_p).dropna(subset=["overall", "factual_accuracy"])
    df = form.merge(pd.DataFrame(key), on="sample_id", suffixes=("_human", "_judge"))
    if df.empty:
        print("the form has no ratings yet")
        return 1
    human_acc = ((df["overall_human"] >= 4) & (df["factual_accuracy"] >= 4)
                 & (df["critical_error"].fillna("no").astype(str).str.lower().isin(["no", "0", "false", ""])))
    res = {"n": int(len(df)),
           "weighted_kappa_overall": float(cohen_kappa_score(df["overall_human"].astype(int),
                                                             df["overall_judge"].astype(int), weights="quadratic")),
           "agreement_acceptable": float((human_acc == df["acceptable"].astype(bool)).mean())}
    write_json(config.path("results", "phase05", "human_calibration.json"), res)
    print(res)
    return 0
