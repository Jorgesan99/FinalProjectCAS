"""Classical baseline: TF-IDF (word 1-2-grams and character 3-5-grams) with one-vs-rest logistic
regression (balanced class weights, liblinear solver, fixed seed), one binary model per label."""
from __future__ import annotations

import numpy as np
from scipy import sparse


def vectorizers(cfg: dict):
    from sklearn.feature_extraction.text import TfidfVectorizer  # type: ignore

    w = TfidfVectorizer(analyzer="word", ngram_range=(1, 2), min_df=int(cfg["min_df"]),
                        max_features=int(cfg["word_max_features"]), sublinear_tf=True, dtype=np.float32)
    c = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=int(cfg["min_df"]),
                        max_features=int(cfg["char_max_features"]), sublinear_tf=True, dtype=np.float32)
    return w, c


def fit_features(texts: list[str], cfg: dict):
    w, c = vectorizers(cfg)
    X = sparse.hstack([w.fit_transform(texts), c.fit_transform(texts)]).tocsr()
    return (w, c), X


def transform(vecs, texts: list[str]):
    return sparse.hstack([v.transform(texts) for v in vecs]).tocsr()


def fit_labels(X, Y: np.ndarray, seed: int) -> list:
    """One logistic regression per label column; a constant column keeps its constant value."""
    from sklearn.linear_model import LogisticRegression  # type: ignore

    models: list = []
    for j in range(Y.shape[1]):
        y = Y[:, j]
        if y.min() == y.max():
            models.append(float(y[0]))
            continue
        m = LogisticRegression(class_weight="balanced", solver="liblinear", max_iter=1000, random_state=seed)
        m.fit(X, y)
        models.append(m)
    return models


def predict(models: list, X) -> np.ndarray:
    out = np.zeros((X.shape[0], len(models)), dtype=float)
    for j, m in enumerate(models):
        out[:, j] = m if isinstance(m, float) else m.predict_proba(X)[:, 1]
    return out
