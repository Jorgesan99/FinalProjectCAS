"""Live demo: one test email, one GPT reply and one Claude review, with synchronous API calls.

The demo shows the project's process on a single email:

1. a random English test email (natural test set or stress set), read from `results/results.sqlite`;
2. a configuration = a generation model (GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna, GPT-6 Sol) and an
   architecture (D: the company's technical document only; A: the document plus the classification and the
   routed sections of the structured layer; F: the document plus the whole structured layer);
3. the reply of the OpenAI model, with exactly the request of the test run: the pipeline's own prompt
   assembly (`src.generate.generator.request`) with the frozen base prompt, the final layer version, the
   configuration's reasoning effort and output cap and the JSON schema, then the technical check with at most
   one regeneration, as in the pipeline;
4. the review by the frozen reviewer (the Claude model and rubric selected in Phase 5, built by
   `src.evaluate.reviewer.review_request`): the six dimension scores and the overall score (1-5), the errors,
   the unsupported claims, and the endpoints computed in code (acceptable, defect-free, QI).

Both calls use standard (synchronous) processing: no Flex, no Batch and no response cache, so every press of a
button is a real API call. The demo writes nothing to the project folder: no cache entry, no call-log line and
no result. The API keys come from `.env` at the project root and are never shown or logged.

The routing of an A configuration is the one its router produced for the email in the test run (the
classification is part of the stored test results), so A is offered for the models that have an A
configuration in the test run.
"""
from __future__ import annotations

import json
import random
import sqlite3
import time
import urllib.parse
from contextlib import closing
from functools import lru_cache

from src import config
from src.evaluate import reviewer as rv
from src.generate import generator as gen
from src.io_safe import read_json
from src.knowledge import layer as lay
from src.llm import (AnthropicAdapter, BadRequest, InvalidOutput, LLMRequest, ModelUnavailable, OpenAIAdapter,
                     StopError, TransientError, compute_cost, validate_output)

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
TRANSIENT_ATTEMPTS = 3
REVIEW_TABLES = [("reviews", "responses"), ("p11_reviews", "p11_responses")]


class DemoError(Exception):
    """A problem shown to the user as it is."""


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
    """Every generation configuration of the project: models.yaml and the Phase 11 extension."""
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


def arch_name(arch: str) -> str:
    return dict(ARCHITECTURES)[arch]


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
    if key not in emails():
        raise DemoError(f"There is no test email with the key {key}.")
    return emails()[key]


def random_email(exclude: str | None = None, rng: random.Random | None = None) -> dict:
    pool = [k for k in emails() if k != exclude]
    return emails()[(rng or random).choice(pool)]


@lru_cache(maxsize=None)
def routing(cfg_id: str) -> dict[str, dict]:
    with closing(db()) as c:
        rows = c.execute("SELECT key, tags, situations, tag_conf FROM routing WHERE config_id = ?", (cfg_id,)).fetchall()
    return {k: {"tags": json.loads(t or "[]"), "situations": json.loads(s or "[]"), "tag_conf": json.loads(tc or "{}")}
            for k, t, s, tc in rows}


def routed_for(cfg_id: str, key: str) -> dict | None:
    if gen.kind_of(configurations()[cfg_id]) != "arch":
        return None
    e = routing(cfg_id).get(key)
    if e is None:
        raise DemoError(f"{cfg_id} has no routing for the email {key}.")
    return {"tags": list(e["tags"]), "situations": list(e["situations"])}


def tag_names(tags: list[str]) -> list[str]:
    names = {x["tag_id"]: x["name"] for x in knowledge("none").taxonomy}
    return [names.get(t, t) for t in tags]


def situation_names(sits: list[str]) -> list[str]:
    return [lay.SITUATION_NAMES.get(s, s) for s in sits]


def stored_outcome(cfg_id: str, key: str) -> dict | None:
    """The reply and review of this configuration for this email in the project's test run (first generation)."""
    layer = layer_version(cfg_id)
    scores = ", ".join(rv.SCORES)
    with closing(db()) as c:
        for rev_t, resp_t in REVIEW_TABLES:
            row = c.execute(f"SELECT {scores}, acceptable, defect_free, qi, system_error FROM {rev_t} "
                            "WHERE config_id = ? AND layer_version = ? AND key = ? AND sample_index = 0",
                            (cfg_id, layer, key)).fetchone()
            if row is None:
                continue
            resp = c.execute(f"SELECT response, cost_usd, processing_mode FROM {resp_t} "
                             "WHERE config_id = ? AND layer_version = ? AND key = ? AND sample_index = 0",
                             (cfg_id, layer, key)).fetchone()
            n = len(rv.SCORES)
            out = {"scores": {d: row[i] for i, d in enumerate(rv.SCORES)}, "acceptable": row[n],
                   "defect_free": row[n + 1], "qi": row[n + 2], "system_error": row[n + 3]}
            if resp:
                out.update(response=resp[0], cost_usd=resp[1], processing=resp[2])
            return out
    return None


# --------------------------------------------------------------------------------------------
# Calls
# --------------------------------------------------------------------------------------------


def redact(text: str) -> str:
    for pat in config.SECRET_PATTERNS:
        text = pat.sub("[redacted]", text)
    return text


def friendly(exc: Exception) -> str:
    """A message for the page, never containing a key."""
    if isinstance(exc, StopError):
        prov = "OpenAI" if exc.provider == "openai" else "Anthropic"
        var = "OPENAI_API_KEY" if exc.provider == "openai" else "ANTHROPIC_API_KEY"
        msg = {"missing_key": f"The {prov} API key is missing from .env or was rejected (check {var} in .env).",
               "credit": f"The {prov} account has no credit left.",
               "verification": f"{prov} requires the organization to be verified for this model."}.get(exc.code, str(exc))
    elif isinstance(exc, ModelUnavailable):
        msg = f"The model is not available to this API key: {exc}"
    elif isinstance(exc, BadRequest):
        msg = f"The provider rejected the request: {exc}"
    elif isinstance(exc, TransientError):
        msg = f"The provider did not answer (rate limit, timeout or server error) after {TRANSIENT_ATTEMPTS} attempts: {exc}"
    elif isinstance(exc, (DemoError, InvalidOutput)):
        msg = str(exc)
    else:
        msg = f"{type(exc).__name__}: {exc}"
    return redact(msg)


def keys_present() -> dict[str, bool]:
    config.load_env()
    return {"openai": config.env_present("OPENAI_API_KEY"), "anthropic": config.env_present("ANTHROPIC_API_KEY")}


def _call(adapter, req: LLMRequest):
    """One synchronous call (standard processing), retried on transient errors only."""
    for attempt in range(1, TRANSIENT_ATTEMPTS + 1):
        t0 = time.time()
        try:
            reply = adapter.call(req, PROCESSING)
            return reply, int((time.time() - t0) * 1000)
        except TransientError:
            if attempt == TRANSIENT_ATTEMPTS:
                raise
            time.sleep(2 * attempt)
    raise AssertionError("unreachable")


# --------------------------------------------------------------------------------------------
# Generation
# --------------------------------------------------------------------------------------------


def generation_request(cfg_id: str, row: dict, attempt: int = 0, reason: str = "") -> LLMRequest:
    """The request of the test run for this configuration and email (standard processing)."""
    cfg = configurations()[cfg_id]
    return gen.request(cfg_id, cfg, row, knowledge(layer_version(cfg_id)), base_version(), routed_for(cfg_id, row["key"]),
                       attempt, reason, PROCESSING, models_cfg(), exp_cfg())


def _problem(req: LLMRequest, reply, kind: str, row: dict) -> tuple[str, str, dict | None]:
    """('', '', parsed) for a technically valid reply, otherwise (category, reason, None) as in the pipeline."""
    if reply.truncated:
        return "truncated", "the output was cut at the output token limit", None
    try:
        parsed = validate_output(req, reply.text, reply.parsed)
    except InvalidOutput:
        return "schema", "the output was not valid JSON matching the required schema", None
    cat, reason = gen.check(parsed, kind, f"{row['subject']}\n{row['body']}", exp_cfg()["generation"])
    return (cat, reason, None) if cat else ("", "", parsed)


def generate(cfg_id: str, row: dict) -> dict:
    """Generate the reply with a live OpenAI call; one regeneration with a technical message if the first reply
    fails the technical check (the pipeline's rule)."""
    if not keys_present()["openai"]:
        raise DemoError("OPENAI_API_KEY is missing from .env at the project root.")
    kind = gen.kind_of(configurations()[cfg_id])
    adapter = OpenAIAdapter()
    attempts, reason, parsed, first = [], "", None, None
    for attempt in range(int(exp_cfg()["generation"]["attempts"])):
        req = generation_request(cfg_id, row, attempt, reason)
        first = first or req
        reply, latency = _call(adapter, req)
        cat, reason, parsed = _problem(req, reply, kind, row)
        attempts.append({"attempt": attempt, "problem": cat, "reason": reason, "latency_ms": latency,
                         "usage": reply.usage.as_dict(), "model_returned": reply.model_returned,
                         "cost_usd": compute_cost(prices(), req.model, reply.usage, PROCESSING)})
        if not cat:
            break
    usage = {k: sum(a["usage"][k] for a in attempts) for k in attempts[0]["usage"]}
    return {
        "cfg_id": cfg_id, "key": row["key"], "kind": kind, "layer": layer_version(cfg_id), "model": first.model,
        "model_returned": attempts[-1]["model_returned"], "effort": effort_label(cfg_id), "ok": parsed is not None,
        "parsed": parsed, "attempts": attempts, "usage": usage, "cost_usd": sum(a["cost_usd"] for a in attempts),
        "latency_ms": sum(a["latency_ms"] for a in attempts), "system": first.system, "user": first.user,
        "routed": routed_for(cfg_id, row["key"]), "cache_key": first.cache_key(),
    }


# --------------------------------------------------------------------------------------------
# Review
# --------------------------------------------------------------------------------------------


def review_request(row: dict, response: str) -> LLMRequest:
    fr = frozen_reviewer()
    return rv.review_request(fr["model"], fr["reviewer_prompt"], row["subject"], row["body"], response)


def review(row: dict, response: str) -> dict:
    """Review the reply with a live Anthropic call to the frozen reviewer and rubric."""
    if not keys_present()["anthropic"]:
        raise DemoError("ANTHROPIC_API_KEY is missing from .env at the project root.")
    req = review_request(row, response)
    reply, latency = _call(AnthropicAdapter(), req)
    if reply.truncated:
        raise DemoError("The review was cut at the output token limit; press Review answer again.")
    parsed = validate_output(req, reply.text, reply.parsed)
    r = rv.normalise(parsed)
    return {"review": r, "endpoints": rv.endpoints(r), "model": req.model, "model_returned": reply.model_returned,
            "rubric": frozen_reviewer()["reviewer_prompt"], "usage": reply.usage.as_dict(), "latency_ms": latency,
            "cost_usd": compute_cost(prices(), req.model, reply.usage, PROCESSING), "cache_key": req.cache_key()}
