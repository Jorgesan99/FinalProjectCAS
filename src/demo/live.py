"""Data and requests of the live demo (`dashboard/live_demo.html`, built by `src.demo.build_html`).

The demo shows the project's process on a single email:

1. a random English test email (natural test set or stress set), from `results/results.sqlite`;
2. a configuration = a generation model (GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna, GPT-6 Sol) and an
   architecture (D: the company's technical document only; A: the document plus the classification and the
   routed sections of the structured layer; F: the document plus the whole structured layer);
3. the reply of the OpenAI model, with exactly the request of the test run: the pipeline's own prompt
   assembly (`src.generate.generator.request`) with the frozen base prompt, the final layer version, the
   configuration's reasoning effort and output cap and the JSON schema;
4. the review by the frozen reviewer (the project's Claude model and rubric, built by
   `src.evaluate.reviewer.review_request`).

This module gives the builder of the page everything it embeds: the configurations, the emails, the routing of
the A configurations (the one their routers produced for each email in the test run), the requests and the
stored test-run outcomes. It only reads files; it never calls an API.
"""
from __future__ import annotations

import json
import random
import sqlite3
import urllib.parse
from contextlib import closing
from functools import lru_cache

from src import config
from src.evaluate import reviewer as rv
from src.generate import generator as gen
from src.io_safe import read_json
from src.knowledge import layer as lay
from src.llm import LLMRequest

MODELS = [("4.1m", "GPT-4.1 mini"), ("5.4m", "GPT-5.4 mini"), ("6L", "GPT-6 Luna"), ("6S", "GPT-6 Sol")]
ARCHITECTURES = [("D", "Document only"),
                 ("A", "Document + classification and routed structured layer"),
                 ("F", "Document + whole structured layer")]
ARCH_NOTES = {
    "D": "GPT receives the company's technical document and the email.",
    "A": ("GPT receives the technical document, the global guidelines and forms of the structured layer, and only "
          "the layer sections of the topics and situations that the classifier predicted for this email."),
    "F": "GPT receives the technical document and the whole structured layer (every topic and situation section).",
}
CRITERIA = {
    "factual_accuracy": ("Factual accuracy", "Every statement about the company is true according to the documentation."),
    "precision": ("Precision", "Answers what was asked with information specific to this case, nothing generic."),
    "completeness": ("Completeness", "Every request and question of the customer is addressed."),
    "handling": ("Handling", "The right action: routing, escalation and information requests, no promise beyond the "
                             "documentation."),
    "courtesy": ("Courtesy", "Polite, empathetic and calm, also with an angry customer."),
    "professionalism": ("Professionalism", "Professional register, clear structure, correct language, right length."),
    "overall": ("Overall", "Could the reply be sent to the customer? 5 = as it is, 4 = could be sent, 3 or less = "
                           "needs edits."),
}
SPLIT_NAMES = {"test": "Natural test email", "test_stress": "Stress set (rewritten test email)"}
QUERY_TYPES = {"technical": "Technical", "procedure_policy": "Procedure or policy", "general_info": "General information"}
PROCESSING = "standard"
REVIEW_TABLES = [("reviews", "responses"), ("p11_reviews", "p11_responses")]


# --------------------------------------------------------------------------------------------
# Configuration, knowledge and frozen choices (read-only)
# --------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def models_cfg() -> dict:
    return config.models_cfg()


@lru_cache(maxsize=1)
def exp_cfg() -> dict:
    return config.experiments_cfg()


@lru_cache(maxsize=1)
def prices() -> dict:
    return config.prices_cfg()


@lru_cache(maxsize=1)
def configurations() -> dict[str, dict]:
    """Every generation configuration of the project: models.yaml and the extension of experiments.yaml."""
    out = dict(models_cfg()["configurations"])
    out.update((exp_cfg().get("extension") or {}).get("configurations") or {})
    return out


@lru_cache(maxsize=1)
def final_layer() -> str:
    return read_json(config.path("knowledge", "final.json"))["final_version"]


@lru_cache(maxsize=1)
def base_version() -> str:
    return read_json(config.path("results", "phase04", "frozen.json"))["base"]


@lru_cache(maxsize=1)
def frozen_reviewer() -> dict:
    return read_json(config.path("results", "phase05", "frozen.json"))


@lru_cache(maxsize=4)
def knowledge(layer: str) -> gen.Knowledge:
    return gen.load_knowledge("v1" if layer == "none" else layer)


def config_id(arch: str, model_key: str) -> str:
    return f"{arch}-{model_key}"


def model_name(model_key: str) -> str:
    return dict(MODELS)[model_key]


def layer_version(cfg_id: str) -> str:
    """'none' for D, the final layer version for A and F (as in the test run's final configurations)."""
    return "none" if gen.kind_of(configurations()[cfg_id]) in ("nodoc", "doc") else final_layer()


def snapshot(cfg_id: str) -> str:
    return models_cfg()["resolved"][configurations()[cfg_id]["role"]]["snapshot"]


def effort_label(cfg_id: str) -> str:
    effort = configurations()[cfg_id].get("effort")
    spec = {}
    for alias, s in (models_cfg().get("models") or {}).items():
        if snapshot(cfg_id).startswith(alias):
            spec = s
            break
    levels = spec.get("effort_levels") or []
    if not levels:
        return "no reasoning step (temperature 0)"
    if effort == "minimum":
        return f"reasoning effort '{levels[0]}' (the lowest)"
    return f"reasoning effort '{spec.get('default_effort', 'default')}' (the model's default)"


def availability(arch: str, model_key: str) -> tuple[bool, str]:
    cid = config_id(arch, model_key)
    if cid not in configurations():
        return False, f"{model_name(model_key)} was not run with this architecture in the project."
    if arch == "A" and not routing(cid):
        return False, (f"The routed architecture was not run with {model_name(model_key)} on the test emails, so the "
                       "project has no classification of the emails for it. Choose another model or architecture.")
    return True, ""


def offered() -> list[str]:
    return [config_id(a, m) for a, _ in ARCHITECTURES for m, _ in MODELS if availability(a, m)[0]]


# --------------------------------------------------------------------------------------------
# Test emails and stored results (results/results.sqlite, read-only)
# --------------------------------------------------------------------------------------------


def db() -> sqlite3.Connection:
    p = config.path("results", "results.sqlite").resolve()
    return sqlite3.connect(f"file:{urllib.parse.quote(p.as_posix(), safe='/:')}?mode=ro", uri=True,
                           check_same_thread=False)


@lru_cache(maxsize=1)
def emails() -> dict[str, dict]:
    cols = ["key", "split", "subject", "body", "queue", "priority", "tags_gold", "situations", "query_type", "situation"]
    with closing(db()) as c:
        rows = c.execute(f'SELECT {", ".join(cols)} FROM emails ORDER BY key').fetchall()
    out = {}
    for r in rows:
        e = dict(zip(cols, r))
        e["subject"] = e["subject"] or ""
        e["body"] = e["body"] or ""
        e["tags_gold"] = json.loads(e["tags_gold"] or "[]")
        e["situations"] = json.loads(e["situations"] or "[]")
        out[e["key"]] = e
    return out


def email(key: str) -> dict:
    return emails()[key]


def random_email(exclude: str | None = None, rng: random.Random | None = None) -> dict:
    pool = [k for k in emails() if k != exclude]
    return emails()[(rng or random).choice(pool)]


@lru_cache(maxsize=None)
def routing(cfg_id: str) -> dict[str, dict]:
    with closing(db()) as c:
        rows = c.execute("SELECT key, tags, situations FROM routing WHERE config_id = ?", (cfg_id,)).fetchall()
    return {k: {"tags": json.loads(t or "[]"), "situations": json.loads(s or "[]")} for k, t, s in rows}


def routed_for(cfg_id: str, key: str) -> dict | None:
    if gen.kind_of(configurations()[cfg_id]) != "arch":
        return None
    e = routing(cfg_id)[key]
    return {"tags": list(e["tags"]), "situations": list(e["situations"])}


def tag_names(tags: list[str]) -> list[str]:
    names = {x["tag_id"]: x["name"] for x in knowledge("none").taxonomy}
    return [names.get(t, t) for t in tags]


def situation_names(sits: list[str]) -> list[str]:
    return [lay.SITUATION_NAMES.get(s, s) for s in sits]


def stored_outcomes(cfg_id: str) -> dict[str, dict]:
    """The review of this configuration's first reply to every test email in the project's test run."""
    layer = layer_version(cfg_id)
    with closing(db()) as c:
        for rev_t, _ in REVIEW_TABLES:
            rows = c.execute(f"SELECT key, acceptable, defect_free, qi, overall, system_error FROM {rev_t} "
                             "WHERE config_id = ? AND layer_version = ? AND sample_index = 0", (cfg_id, layer)).fetchall()
            if rows:
                return {k: {"acceptable": a, "defect_free": d, "qi": q, "overall": o, "system_error": se}
                        for k, a, d, q, o, se in rows}
    return {}


def stored_reply(cfg_id: str, key: str) -> str | None:
    layer = layer_version(cfg_id)
    with closing(db()) as c:
        for _, resp_t in REVIEW_TABLES:
            row = c.execute(f"SELECT response FROM {resp_t} WHERE config_id = ? AND layer_version = ? AND key = ? "
                            "AND sample_index = 0", (cfg_id, layer, key)).fetchone()
            if row:
                return row[0]
    return None


# --------------------------------------------------------------------------------------------
# Requests (identical to the test run's; processing mode standard)
# --------------------------------------------------------------------------------------------


def generation_request(cfg_id: str, row: dict, attempt: int = 0, reason: str = "") -> LLMRequest:
    cfg = configurations()[cfg_id]
    return gen.request(cfg_id, cfg, row, knowledge(layer_version(cfg_id)), base_version(), routed_for(cfg_id, row["key"]),
                       attempt, reason, PROCESSING, models_cfg(), exp_cfg())


def review_request(row: dict, response: str) -> LLMRequest:
    fr = frozen_reviewer()
    return rv.review_request(fr["model"], fr["reviewer_prompt"], row["subject"], row["body"], response)
