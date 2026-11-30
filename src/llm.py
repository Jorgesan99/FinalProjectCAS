"""Single entry point for every model call of the project.

* Roles map to providers: generation and classification (the system under test) go to OpenAI GPT
  models; review and utility roles go to Anthropic Claude models.
* Run modes: `live` calls the APIs and stores every response in the cache; `replay` only reads the
  cache (a missing entry is an error and no network client is ever created); `dry` estimates tokens
  and cost without calling anything.
* Cache key = SHA-256 of (provider, model snapshot, prompt version, hash of the rendered input,
  parameters, sample_index). A deliberate repetition uses sample_index 1, 2, ... and is therefore a
  real call.
* Every call is written to the call log with tokens, cost, latency and processing mode. Costs come
  from `configs/prices.yaml`. A per-provider budget guard refuses any call whose projected cost would
  push spend over its cap.
* Structured output: JSON-schema output formats of both providers (OpenAI `text.format`, Anthropic
  `output_config.format`), validated again with jsonschema.
* Processing modes: `standard`, `flex` (OpenAI Flex) and `batch` (OpenAI Batch API, Anthropic
  Message Batches, as submit -> poll -> collect).
"""
from __future__ import annotations

import asyncio
import datetime as _dt
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from src import config
from src.io_safe import append_jsonl, read_jsonl, scratch_dir, sqlite_connect, overwrite_in_place

# --------------------------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------------------------


class LLMError(Exception):
    pass


class BudgetExceeded(LLMError):
    pass


class ReplayMiss(LLMError):
    pass


class InvalidOutput(LLMError):
    def __init__(self, msg: str, raw: str = ""):
        super().__init__(msg)
        self.raw = raw


class TransientError(LLMError):
    def __init__(self, msg: str, kind: str = "transient"):
        super().__init__(msg)
        self.kind = kind


class FlexUnavailable(LLMError):
    """Raised after N consecutive 'resource unavailable' responses in Flex: switch the step to Batch."""


class QueueLimitError(LLMError):
    """A batch was rejected for queue size: halve the chunk and re-submit."""


class ModelUnavailable(LLMError):
    pass


class BadRequest(LLMError):
    pass


class StopError(LLMError):
    """A condition only the author can fix (missing key, credit, organisation verification)."""

    def __init__(self, code: str, provider: str, msg: str):
        super().__init__(f"{provider}: {code}: {msg}")
        self.code = code
        self.provider = provider


# --------------------------------------------------------------------------------------------
# Requests and results
# --------------------------------------------------------------------------------------------


def provider_of_model(model: str) -> str:
    if model.startswith("claude"):
        return "anthropic"
    if model.startswith(("gpt", "o1", "o3", "o4")):
        return "openai"
    raise ValueError(f"unknown provider for model {model}")


@dataclass
class LLMRequest:
    role: str
    model: str
    prompt_version: str
    system: str
    user: str
    schema: dict | None = None
    schema_name: str = "output"
    params: dict = field(default_factory=dict)
    sample_index: int = 0
    processing: str = "flex"
    template_ref: dict = field(default_factory=dict)
    custom_id: str | None = None

    @property
    def provider(self) -> str:
        return provider_of_model(self.model)

    def input_hash(self) -> str:
        return config.sha256_text(config.canonical_json(
            {"system": self.system, "user": self.user, "schema": self.schema, "schema_name": self.schema_name}))

    def cache_key(self) -> str:
        return config.sha256_text(config.canonical_json(
            [self.provider, self.model, self.prompt_version, self.input_hash(), self.params, int(self.sample_index)]))

    def cid(self) -> str:
        return (self.custom_id or self.cache_key()[:40])[:64]


@dataclass
class Usage:
    input: int = 0          # all input tokens (cached and cache writes included)
    cached: int = 0         # input tokens read from the provider's prompt cache
    cache_write: int = 0    # input tokens written to the cache (Anthropic)
    output: int = 0         # output tokens (reasoning included)
    reasoning: int = 0

    def as_dict(self) -> dict[str, int]:
        return {"input": self.input, "cached": self.cached, "cache_write": self.cache_write,
                "output": self.output, "reasoning": self.reasoning}


@dataclass
class LLMResult:
    key: str
    text: str
    parsed: Any
    usage: Usage
    cost_usd: float
    latency_ms: int
    processing: str
    status: str
    cache_hit: bool
    model_returned: str = ""
    headers: dict = field(default_factory=dict)


@dataclass
class ProviderReply:
    text: str
    parsed: Any
    usage: Usage
    model_returned: str
    headers: dict
    truncated: bool = False


# --------------------------------------------------------------------------------------------
# Cache
# --------------------------------------------------------------------------------------------


class ResponseCache:
    """SQLite response cache (journal mode PERSIST). Rendered prompts are not stored: the request
    hash and the template/variable references are, and prompts are rebuilt from the templates."""

    def __init__(self, p: Path):
        import threading

        self.path = p
        self.lock = threading.RLock()      # concurrent calls (call_many) share one connection
        self.con = sqlite_connect(p, shared=True)
        self.con.execute(
            """CREATE TABLE IF NOT EXISTS responses (
                key TEXT PRIMARY KEY, provider TEXT, model TEXT, prompt_version TEXT, input_hash TEXT,
                template_ref TEXT, params TEXT, sample_index INTEGER, text TEXT, parsed TEXT,
                usage TEXT, headers TEXT, model_returned TEXT, status TEXT, processing TEXT,
                cost_usd REAL, latency_ms INTEGER, run_id TEXT)""")
        self.con.commit()

    def get(self, key: str) -> dict | None:
        with self.lock:
            cur = self.con.execute("SELECT * FROM responses WHERE key=?", (key,))
            row = cur.fetchone()
            cols = [c[0] for c in cur.description]
        if not row:
            return None
        d = dict(zip(cols, row))
        for k in ("template_ref", "params", "parsed", "usage", "headers"):
            d[k] = json.loads(d[k]) if d[k] else None
        return d

    def put(self, req: LLMRequest, reply: ProviderReply, status: str, cost: float, latency_ms: int,
            processing: str, run_id: str, commit: bool = True) -> None:
        with self.lock:
            self._put(req, reply, status, cost, latency_ms, processing, run_id, commit)

    def _put(self, req: LLMRequest, reply: ProviderReply, status: str, cost: float, latency_ms: int,
             processing: str, run_id: str, commit: bool) -> None:
        self.con.execute(
            "INSERT OR REPLACE INTO responses VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (req.cache_key(), req.provider, req.model, req.prompt_version, req.input_hash(),
             config.canonical_json(req.template_ref), config.canonical_json(req.params), int(req.sample_index),
             reply.text, json.dumps(reply.parsed) if reply.parsed is not None else None,
             json.dumps(reply.usage.as_dict()), json.dumps(reply.headers or {}), reply.model_returned,
             status, processing, cost, latency_ms, run_id))
        if commit:
            self.con.commit()

    def count(self) -> int:
        return self.con.execute("SELECT COUNT(*) FROM responses").fetchone()[0]


# --------------------------------------------------------------------------------------------
# Pricing and token estimates
# --------------------------------------------------------------------------------------------


def _price_entry(prices: dict, model: str) -> dict:
    models = prices.get("models", prices)
    if model in models:
        return models[model]
    # snapshot ids (e.g. gpt-5.4-mini-2026-03-17) fall back to their alias entry
    for alias in sorted(models, key=len, reverse=True):
        if model.startswith(alias):
            return models[alias]
    raise KeyError(f"no price entry for {model}")


def mode_multiplier(entry: dict, processing: str) -> float:
    if processing == "batch":
        return float(entry.get("batch_multiplier", 1.0))
    if processing == "flex":
        return float(entry.get("flex_multiplier", 1.0))
    return 1.0


def compute_cost(prices: dict, model: str, usage: Usage, processing: str) -> float:
    e = _price_entry(prices, model)
    rates = dict(e)
    lc = e.get("long_context")
    if lc and usage.input > int(lc.get("threshold_tokens", 10**12)):
        rates.update({k: v for k, v in lc.items() if k != "threshold_tokens"})
    uncached = max(usage.input - usage.cached - usage.cache_write, 0)
    cache_write_rate = rates.get("cache_write", rates["input"])
    usd = (uncached * rates["input"] + usage.cached * rates["cached_input"]
           + usage.cache_write * cache_write_rate + usage.output * rates["output"]) / 1e6
    return round(usd * mode_multiplier(e, processing), 8)


_ENCODER = None


def estimate_tokens(text: str) -> int:
    global _ENCODER
    if _ENCODER is None:
        try:
            os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(config.scratch_root() / "tiktoken"))
            import tiktoken  # type: ignore

            _ENCODER = tiktoken.get_encoding("o200k_base")
        except Exception:
            _ENCODER = False
    if _ENCODER:
        return len(_ENCODER.encode(text, disallowed_special=()))
    return max(1, len(text) // 4)


def projected_cost(prices: dict, req: LLMRequest) -> float:
    tokens_in = estimate_tokens(req.system) + estimate_tokens(req.user) + (
        estimate_tokens(json.dumps(req.schema)) if req.schema else 0) + 20
    max_out = int(req.params.get("max_output_tokens", 1024))
    return compute_cost(prices, req.model, Usage(input=tokens_in, output=max_out), req.processing)


# --------------------------------------------------------------------------------------------
# Schema validation
# --------------------------------------------------------------------------------------------


def validate_output(req: LLMRequest, text: str, parsed: Any) -> Any:
    if req.schema is None:
        if not text.strip():
            raise InvalidOutput("empty output", text)
        return None
    if parsed is None:
        try:
            parsed = json.loads(text)
        except (json.JSONDecodeError, TypeError) as exc:
            raise InvalidOutput(f"the output was not valid JSON: {exc}", text) from exc
    import jsonschema  # type: ignore

    try:
        jsonschema.validate(parsed, req.schema)
    except jsonschema.ValidationError as exc:
        raise InvalidOutput(f"the output did not match the schema: {exc.message}", text) from exc
    return parsed


# --------------------------------------------------------------------------------------------
# Provider adapters
# --------------------------------------------------------------------------------------------

RATE_HEADER_KEYS = ("ratelimit",)


def _keep_headers(headers: Any) -> dict:
    try:
        items = headers.items()
    except AttributeError:
        return {}
    return {k.lower(): v for k, v in items if any(t in k.lower() for t in RATE_HEADER_KEYS)}


class OpenAIAdapter:
    provider = "openai"

    def __init__(self, completion_window: str = "24h"):
        self._client = None
        self.completion_window = completion_window

    @property
    def client(self):
        if self._client is None:
            from openai import OpenAI  # type: ignore

            if not config.env_present("OPENAI_API_KEY"):
                raise StopError("missing_key", "openai", "OPENAI_API_KEY is not set in .env")
            self._client = OpenAI(max_retries=0, timeout=180)
        return self._client

    @staticmethod
    def body(req: LLMRequest) -> dict:
        b: dict[str, Any] = {
            "model": req.model,
            "input": [{"role": "system", "content": req.system}, {"role": "user", "content": req.user}],
            "max_output_tokens": int(req.params.get("max_output_tokens", 1024)),
            "store": False,
        }
        if req.params.get("reasoning_effort"):
            b["reasoning"] = {"effort": req.params["reasoning_effort"]}
        if "temperature" in req.params and req.params["temperature"] is not None:
            b["temperature"] = req.params["temperature"]
        if req.schema is not None:
            b["text"] = {"format": {"type": "json_schema", "name": req.schema_name, "schema": req.schema,
                                    "strict": True}}
        b["prompt_cache_key"] = config.sha256_text(req.system)[:32]
        return b

    def _map_error(self, exc: Exception, processing: str) -> Exception:
        import openai  # type: ignore

        msg = str(exc)[:500]
        low = msg.lower()
        if isinstance(exc, openai.AuthenticationError):
            return StopError("missing_key", "openai", "the API key was rejected")
        if isinstance(exc, openai.PermissionDeniedError):
            if "verif" in low:
                return StopError("verification", "openai", msg)
            return ModelUnavailable(msg)
        if isinstance(exc, openai.RateLimitError):
            if "insufficient_quota" in low or "quota" in low and "exceeded" in low:
                return StopError("credit", "openai", "insufficient quota (prepaid credit)")
            if processing == "flex":
                return TransientError(msg, kind="flex_unavailable")
            return TransientError(msg)
        if isinstance(exc, openai.NotFoundError):
            return ModelUnavailable(msg)
        if isinstance(exc, openai.BadRequestError):
            if "verif" in low:
                return StopError("verification", "openai", msg)
            if "does not exist" in low or "model_not_found" in low:
                return ModelUnavailable(msg)
            if "enqueued" in low or "queue" in low:
                return QueueLimitError(msg)
            return BadRequest(msg)
        if isinstance(exc, (openai.APIConnectionError, openai.APITimeoutError, openai.InternalServerError)):
            return TransientError(msg)
        if isinstance(exc, openai.APIStatusError) and getattr(exc, "status_code", 0) >= 500:
            return TransientError(msg)
        return exc

    @staticmethod
    def _parse_body(d: dict) -> ProviderReply:
        text_parts = []
        for item in d.get("output", []) or []:
            if item.get("type") == "message":
                for c in item.get("content", []) or []:
                    if c.get("type") == "output_text":
                        text_parts.append(c.get("text", ""))
        u = d.get("usage") or {}
        usage = Usage(
            input=int(u.get("input_tokens", 0) or 0),
            cached=int((u.get("input_tokens_details") or {}).get("cached_tokens", 0) or 0),
            output=int(u.get("output_tokens", 0) or 0),
            reasoning=int((u.get("output_tokens_details") or {}).get("reasoning_tokens", 0) or 0),
        )
        truncated = d.get("status") == "incomplete"
        return ProviderReply("".join(text_parts), None, usage, d.get("model", ""), {}, truncated)

    def call(self, req: LLMRequest, processing: str) -> ProviderReply:
        body = self.body(req)
        if processing == "flex":
            body["service_tier"] = "flex"
        try:
            raw = self.client.responses.with_raw_response.create(**body)
            resp = raw.parse()
        except Exception as exc:  # noqa: BLE001
            raise self._map_error(exc, processing) from exc
        reply = self._parse_body(resp.model_dump())
        reply.headers = _keep_headers(raw.headers)
        return reply

    # ---- batch ----
    def batch_submit(self, reqs: list[LLMRequest]) -> str:
        lines = [json.dumps({"custom_id": r.cid(), "method": "POST", "url": "/v1/responses",
                             "body": self.body(r)}) for r in reqs]
        f = scratch_dir("batches") / f"openai-{uuid.uuid4().hex[:8]}.jsonl"
        f.write_text("\n".join(lines) + "\n", encoding="utf-8")
        try:
            with open(f, "rb") as fh:
                up = self.client.files.create(file=fh, purpose="batch")
            b = self.client.batches.create(input_file_id=up.id, endpoint="/v1/responses",
                                           completion_window=self.completion_window)
        except Exception as exc:  # noqa: BLE001
            raise self._map_error(exc, "batch") from exc
        return b.id

    def batch_status(self, batch_id: str) -> tuple[str, str]:
        try:
            b = self.client.batches.retrieve(batch_id)
        except Exception as exc:  # noqa: BLE001
            raise self._map_error(exc, "batch") from exc
        if b.status in ("completed",):
            return "ended", ""
        if b.status in ("expired", "cancelled") and (b.output_file_id or getattr(b, "error_file_id", None)):
            # A batch that ends at its completion window, or is cancelled, keeps the requests it completed:
            # they are collected, and the requests without a result go to the retry pass.
            return "ended", b.status
        if b.status in ("failed", "expired", "cancelled"):
            reason = ""
            errs = getattr(b, "errors", None)
            if errs and getattr(errs, "data", None):
                reason = "; ".join(f"{e.code}: {e.message}" for e in errs.data)
            if "token_limit" in reason or "enqueued" in reason.lower():
                return "queue_rejected", reason
            return "failed", reason or b.status
        return "pending", b.status

    def batch_progress(self, batch_id: str) -> dict | None:
        """Requests finished and total, and hours since submission, of a batch in progress."""
        try:
            b = self.client.batches.retrieve(batch_id)
        except Exception as exc:  # noqa: BLE001
            raise self._map_error(exc, "batch") from exc
        rc = getattr(b, "request_counts", None)
        if b.status != "in_progress" or rc is None or not getattr(b, "created_at", None):
            return None
        age = (time.time() - float(b.created_at)) / 3600.0
        return {"finished": int(rc.completed or 0) + int(rc.failed or 0), "total": int(rc.total or 0),
                "age_hours": age}

    def batch_cancel(self, batch_id: str) -> None:
        try:
            self.client.batches.cancel(batch_id)
        except Exception as exc:  # noqa: BLE001
            raise self._map_error(exc, "batch") from exc

    def batch_results(self, batch_id: str) -> dict[str, ProviderReply | Exception]:
        b = self.client.batches.retrieve(batch_id)
        out: dict[str, ProviderReply | Exception] = {}
        for fid, is_err in ((b.output_file_id, False), (getattr(b, "error_file_id", None), True)):
            if not fid:
                continue
            content = self.client.files.content(fid).text
            for line in content.splitlines():
                if not line.strip():
                    continue
                d = json.loads(line)
                resp = d.get("response") or {}
                if is_err or d.get("error") or int(resp.get("status_code", 200)) >= 400:
                    out[d["custom_id"]] = BadRequest(json.dumps(d.get("error") or resp.get("body"))[:500])
                else:
                    out[d["custom_id"]] = self._parse_body(resp.get("body") or {})
        return out


class AnthropicAdapter:
    provider = "anthropic"

    def __init__(self):
        self._client = None

    @property
    def client(self):
        if self._client is None:
            import anthropic  # type: ignore

            if not config.env_present("ANTHROPIC_API_KEY"):
                raise StopError("missing_key", "anthropic", "ANTHROPIC_API_KEY is not set in .env")
            self._client = anthropic.Anthropic(max_retries=0, timeout=180)
        return self._client

    @staticmethod
    def params(req: LLMRequest) -> dict:
        p: dict[str, Any] = {
            "model": req.model,
            "max_tokens": int(req.params.get("max_output_tokens", 1024)),
            "system": [{"type": "text", "text": req.system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": req.user}],
        }
        if req.params.get("temperature") is not None:
            p["temperature"] = req.params["temperature"]
        out_cfg: dict[str, Any] = {}
        if req.schema is not None:
            out_cfg["format"] = {"type": "json_schema", "schema": req.schema}
        if req.params.get("effort"):
            out_cfg["effort"] = req.params["effort"]
        if out_cfg:
            p["output_config"] = out_cfg
        return p

    def _map_error(self, exc: Exception) -> Exception:
        import anthropic  # type: ignore

        msg = str(exc)[:500]
        low = msg.lower()
        if isinstance(exc, anthropic.AuthenticationError):
            return StopError("missing_key", "anthropic", "the API key was rejected")
        if isinstance(exc, anthropic.PermissionDeniedError):
            return ModelUnavailable(msg)
        if isinstance(exc, anthropic.NotFoundError):
            return ModelUnavailable(msg)
        if isinstance(exc, anthropic.BadRequestError):
            if "credit balance" in low or "billing" in low:
                return StopError("credit", "anthropic", "credit balance too low")
            return BadRequest(msg)
        if isinstance(exc, anthropic.RateLimitError):
            return TransientError(msg)
        if isinstance(exc, (anthropic.APIConnectionError, anthropic.APITimeoutError, anthropic.InternalServerError)):
            return TransientError(msg)
        if isinstance(exc, anthropic.APIStatusError) and getattr(exc, "status_code", 0) >= 500:
            return TransientError(msg)
        return exc

    @staticmethod
    def _parse_message(m: Any, req_has_schema: bool) -> ProviderReply:
        d = m if isinstance(m, dict) else m.model_dump()
        parsed = None
        texts = []
        for blk in d.get("content", []) or []:
            if blk.get("type") == "tool_use":
                parsed = blk.get("input")
            elif blk.get("type") == "text":
                texts.append(blk.get("text", ""))
        u = d.get("usage") or {}
        cache_read = int(u.get("cache_read_input_tokens", 0) or 0)
        cache_write = int(u.get("cache_creation_input_tokens", 0) or 0)
        usage = Usage(input=int(u.get("input_tokens", 0) or 0) + cache_read + cache_write,
                      cached=cache_read, cache_write=cache_write, output=int(u.get("output_tokens", 0) or 0))
        text = json.dumps(parsed, ensure_ascii=False) if parsed is not None else "".join(texts)
        truncated = d.get("stop_reason") == "max_tokens"
        return ProviderReply(text, parsed, usage, d.get("model", ""), {}, truncated)

    def call(self, req: LLMRequest, processing: str) -> ProviderReply:
        try:
            raw = self.client.messages.with_raw_response.create(**self.params(req))
            msg = raw.parse()
        except Exception as exc:  # noqa: BLE001
            raise self._map_error(exc) from exc
        reply = self._parse_message(msg, req.schema is not None)
        reply.headers = _keep_headers(raw.headers)
        return reply

    def batch_submit(self, reqs: list[LLMRequest]) -> str:
        try:
            b = self.client.messages.batches.create(
                requests=[{"custom_id": r.cid(), "params": self.params(r)} for r in reqs])
        except Exception as exc:  # noqa: BLE001
            err = self._map_error(exc)
            if isinstance(err, BadRequest) and ("too many" in str(err).lower() or "size" in str(err).lower()):
                raise QueueLimitError(str(err)) from exc
            raise err from exc
        return b.id

    def batch_status(self, batch_id: str) -> tuple[str, str]:
        try:
            b = self.client.messages.batches.retrieve(batch_id)
        except Exception as exc:  # noqa: BLE001
            raise self._map_error(exc) from exc
        if b.processing_status == "ended":
            return "ended", ""
        return "pending", b.processing_status

    def batch_progress(self, batch_id: str) -> dict | None:
        """Requests finished and total, and hours since submission, of a batch in progress."""
        try:
            b = self.client.messages.batches.retrieve(batch_id)
        except Exception as exc:  # noqa: BLE001
            raise self._map_error(exc) from exc
        rc = getattr(b, "request_counts", None)
        if b.processing_status != "in_progress" or rc is None or getattr(b, "created_at", None) is None:
            return None
        counts = {k: int(getattr(rc, k, 0) or 0) for k in ("processing", "succeeded", "errored", "canceled", "expired")}
        total = sum(counts.values())
        created = b.created_at
        if isinstance(created, str):
            created = _dt.datetime.fromisoformat(created.replace("Z", "+00:00"))
        age = (_dt.datetime.now(_dt.timezone.utc) - created).total_seconds() / 3600.0
        return {"finished": total - counts["processing"], "total": total, "age_hours": age}

    def batch_cancel(self, batch_id: str) -> None:
        try:
            self.client.messages.batches.cancel(batch_id)
        except Exception as exc:  # noqa: BLE001
            raise self._map_error(exc) from exc

    def batch_results(self, batch_id: str) -> dict[str, ProviderReply | Exception]:
        out: dict[str, ProviderReply | Exception] = {}
        for entry in self.client.messages.batches.results(batch_id):
            r = entry.result
            if r.type == "succeeded":
                out[entry.custom_id] = self._parse_message(r.message, True)
            else:
                out[entry.custom_id] = BadRequest(f"batch entry {r.type}: {str(getattr(r, 'error', ''))[:300]}")
        return out


# --------------------------------------------------------------------------------------------
# Client
# --------------------------------------------------------------------------------------------


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class LLMClient:
    def __init__(self, mode: str | None = None, run_id: str = "adhoc", adapters: dict | None = None,
                 prices: dict | None = None, caps: dict | None = None, retry_wait: tuple[float, float] | None = None,
                 max_attempts: int | None = None, flex_switch_after: int | None = None,
                 cache_path: Path | None = None, call_log: Path | None = None):
        self.mode = mode or os.environ.get("CAS_MODE", "live")
        if self.mode not in ("live", "replay", "dry"):
            raise ValueError(self.mode)
        self.run_id = run_id
        self.prices = prices if prices is not None else config.prices_cfg()
        exp = None
        if caps is None:
            exp = config.experiments_cfg()
            caps = exp["budget"]
        self.caps = caps
        if exp is None:
            try:
                exp = config.experiments_cfg()
            except Exception:  # noqa: BLE001
                exp = {}
        llm_cfg = exp.get("llm") or {}
        self.completion_window = llm_cfg.get("batch_completion_window", "24h")
        self.batch_stall_hours = float(llm_cfg.get("batch_stall_hours", 3))
        self.batch_stall_finished_share = float(llm_cfg.get("batch_stall_finished_share", 0.95))
        self.cache = ResponseCache(cache_path or config.path("results", "cache", "cache.sqlite"))
        self.call_log = call_log or config.path("results", "logs", "calls.jsonl")
        self._adapters = dict(adapters or {})
        self.retry_wait = tuple(retry_wait or llm_cfg.get("retry_wait_seconds", (2, 60)))
        self.max_attempts = int(max_attempts or llm_cfg.get("max_attempts", 6))
        self.flex_switch_after = int(flex_switch_after or llm_cfg.get("flex_to_batch_after", 5))
        self.flex_unavailable_streak = 0
        self.network_requests = 0
        self._spent = self._load_spent()

    # ---- adapters ----
    def adapter(self, provider: str):
        if self.mode != "live":
            raise ReplayMiss(f"no network access in {self.mode} mode")
        if provider not in self._adapters:
            self._adapters[provider] = (OpenAIAdapter(self.completion_window) if provider == "openai"
                                        else AnthropicAdapter())
        return self._adapters[provider]

    # ---- budget ----
    def _load_spent(self) -> dict[str, float]:
        month = _now()[:7]
        spent = {"openai": 0.0, "anthropic": 0.0}
        for r in read_jsonl(self.call_log):
            if r.get("cache_hit") or r.get("status") in ("refused",):
                continue
            prov = r.get("provider")
            if prov == "anthropic" and str(r.get("ts", ""))[:7] != month:
                continue
            if prov in spent:
                spent[prov] += float(r.get("cost_usd") or 0)
        return spent

    def cap(self, provider: str) -> float:
        return float(self.caps["openai_cap_usd"] if provider == "openai" else self.caps["anthropic_cap_usd_per_month"])

    def spent(self, provider: str) -> float:
        return self._spent.get(provider, 0.0)

    def guard(self, reqs: list[LLMRequest]) -> None:
        by_prov: dict[str, float] = {}
        for r in reqs:
            by_prov[r.provider] = by_prov.get(r.provider, 0.0) + projected_cost(self.prices, r)
        for prov, proj in by_prov.items():
            if self.spent(prov) + proj > self.cap(prov):
                raise BudgetExceeded(
                    f"{prov}: projected {self.spent(prov) + proj:.4f} USD exceeds the cap {self.cap(prov):.2f} USD")

    # ---- logging ----
    def _log(self, req: LLMRequest, res: LLMResult, buffer: list | None = None) -> None:
        key_env = "OPENAI_API_KEY" if req.provider == "openai" else "ANTHROPIC_API_KEY"
        rec = {
            "ts": _now(), "run_id": self.run_id, "provider": req.provider, "model": req.model,
            "model_returned": res.model_returned, "role": req.role, "prompt_version": req.prompt_version,
            "sample_index": req.sample_index, "key": res.key, "tokens_in": res.usage.input,
            "tokens_cached": res.usage.cached, "tokens_cache_write": res.usage.cache_write,
            "tokens_out": res.usage.output, "tokens_reasoning": res.usage.reasoning,
            "cost_usd": res.cost_usd, "latency_ms": res.latency_ms, "processing_mode": res.processing,
            "status": res.status, "cache_hit": res.cache_hit,
            "key_fp": config.key_fingerprint(os.environ.get(key_env)) if not res.cache_hit else "",
        }
        if buffer is None:
            append_jsonl(self.call_log, rec)
        else:
            buffer.append(rec)
        if not res.cache_hit:
            self._spent[req.provider] = self._spent.get(req.provider, 0.0) + res.cost_usd

    def _from_cache(self, req: LLMRequest, hit: dict, buffer: list | None = None) -> LLMResult:
        usage = Usage(**(hit["usage"] or {}))
        res = LLMResult(hit["key"], hit["text"] or "", hit["parsed"], usage, 0.0, 0, hit["processing"],
                        hit["status"], True, hit.get("model_returned") or "", hit.get("headers") or {})
        self._log(req, res, buffer)
        if hit["status"] == "invalid":
            raise InvalidOutput("cached invalid output", res.text)
        res.parsed = validate_output(req, res.text, res.parsed)
        return res

    # ---- synchronous calls ----
    def call(self, req: LLMRequest) -> LLMResult:
        key = req.cache_key()
        hit = self.cache.get(key)
        if hit:
            return self._from_cache(req, hit)
        if self.mode == "replay":
            raise ReplayMiss(f"cache miss for {req.role}/{req.model}/{req.prompt_version} key={key[:12]}")
        if self.mode == "dry":
            est = Usage(input=estimate_tokens(req.system + req.user),
                        output=int(req.params.get("max_output_tokens", 1024)))
            return LLMResult(key, "", None, est, compute_cost(self.prices, req.model, est, req.processing), 0,
                             req.processing, "dry", False)
        self.guard([req])
        processing = "standard" if req.processing == "standard" else ("flex" if req.processing == "flex" else "standard")
        adapter = self.adapter(req.provider)
        if req.provider == "anthropic" and processing == "flex":
            processing = "standard"
        attempt = 0
        while True:
            attempt += 1
            t0 = time.time()
            try:
                self.network_requests += 1
                reply = adapter.call(req, processing)
                break
            except TransientError as exc:
                if exc.kind == "flex_unavailable":
                    self.flex_unavailable_streak += 1
                    if self.flex_unavailable_streak >= self.flex_switch_after:
                        raise FlexUnavailable(str(exc)) from exc
                if attempt >= self.max_attempts:
                    raise
                time.sleep(min(self.retry_wait[1], self.retry_wait[0] * (2 ** (attempt - 1))))
        if processing == "flex":
            self.flex_unavailable_streak = 0
        latency = int((time.time() - t0) * 1000)
        cost = compute_cost(self.prices, req.model, reply.usage, processing)
        status = "ok"
        err: InvalidOutput | None = None
        try:
            if reply.truncated:
                raise InvalidOutput("the output was cut at the output token limit", reply.text)
            reply.parsed = validate_output(req, reply.text, reply.parsed)
        except InvalidOutput as exc:
            status, err = "invalid", exc
        self.cache.put(req, reply, status, cost, latency, processing, self.run_id)
        res = LLMResult(key, reply.text, reply.parsed, reply.usage, cost, latency, processing, status, False,
                        reply.model_returned, reply.headers)
        self._log(req, res)
        if err:
            raise err
        return res

    async def acall(self, req: LLMRequest, sem: asyncio.Semaphore) -> LLMResult | Exception:
        async with sem:
            try:
                return await asyncio.to_thread(self.call, req)
            except (InvalidOutput, BadRequest, ReplayMiss, ModelUnavailable) as exc:
                return exc

    def call_many(self, reqs: list[LLMRequest], concurrency: int = 4) -> list[LLMResult | Exception]:
        """Concurrent calls with a concurrency limit. Stop conditions and budget refusals propagate."""

        async def _run():
            from concurrent.futures import ThreadPoolExecutor

            # the default executor has only min(32, cpus + 4) threads; one thread per concurrent call
            asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=max(1, concurrency)))
            sem = asyncio.Semaphore(concurrency)
            return await asyncio.gather(*[self.acall(r, sem) for r in reqs])

        return asyncio.run(_run())

    # ---- batches ----
    def batch_submit(self, reqs: list[LLMRequest], chunk_size: int, max_halvings: int = 4) -> list[dict]:
        """Submit the uncached requests in chunks. Returns chunk records for the state file."""
        todo = [r for r in reqs if not self.cache.get(r.cache_key())]
        if not todo:
            return []
        if self.mode != "live":
            raise ReplayMiss(f"{len(todo)} batch requests missing from the cache in {self.mode} mode")
        self.guard(todo)
        by_provider: dict[str, list[LLMRequest]] = {}
        for r in todo:
            by_provider.setdefault(r.provider, []).append(r)
        chunks: list[dict] = []
        for prov, items in by_provider.items():
            adapter = self.adapter(prov)
            i = 0
            size = max(1, int(chunk_size))
            halvings = 0
            while i < len(items):
                part = items[i:i + size]
                try:
                    self.network_requests += 1
                    bid = adapter.batch_submit(part)
                except QueueLimitError:
                    if halvings >= max_halvings or size == 1:
                        raise
                    size = max(1, size // 2)
                    halvings += 1
                    continue
                chunks.append({"provider": prov, "batch_id": bid, "custom_ids": [r.cid() for r in part],
                               "size": len(part), "submitted": _now(), "status": "pending", "halvings": halvings})
                i += len(part)
        return chunks

    def batch_poll(self, chunks: list[dict], reqs: list[LLMRequest] | None = None, max_halvings: int = 4) -> str:
        """Poll every chunk; 'ended' when all have ended. A chunk rejected for queue size before
        processing is re-submitted at half size (at most `max_halvings` times)."""
        if not chunks:
            return "ended"
        if self.mode != "live":
            raise ReplayMiss("batch polling needs live mode")
        all_done = True
        new_chunks = []
        by_cid = {r.cid(): r for r in (reqs or [])}
        for ch in chunks:
            if ch["status"] in ("ended", "collected"):
                continue
            adapter = self.adapter(ch["provider"])
            status, reason = adapter.batch_status(ch["batch_id"])
            if status == "queue_rejected" and reqs is not None and ch.get("halvings", 0) < max_halvings:
                ch["status"] = "rejected"
                part = [by_cid[c] for c in ch["custom_ids"] if c in by_cid]
                half = max(1, len(part) // 2)
                sub = self.batch_submit(part, half, max_halvings - ch.get("halvings", 0) - 1)
                for s in sub:
                    s["halvings"] = ch.get("halvings", 0) + 1
                new_chunks.extend(sub)
                all_done = False
            elif status == "failed":
                ch["status"] = "failed"
                ch["reason"] = reason
            elif status == "ended":
                ch["status"] = "ended"
            else:
                self._cancel_if_stalled(adapter, ch)
                all_done = False
        chunks.extend(new_chunks)
        return "ended" if all_done else "pending"

    def _cancel_if_stalled(self, adapter, ch: dict) -> bool:
        """Cancel a stalled batch: still in progress `batch_stall_hours` after submission with either at
        least `batch_stall_finished_share` of its requests finished (its last requests have stalled) or none
        finished (it has not started). The cancelled batch keeps its completed requests, which are
        collected; the requests without a result go to the step's next pass with the same request
        (`finished_at_cancel` records how many had finished, so that a step can tell a queue that never
        started from one whose last requests stalled).
        Requests are never re-sent while the batch is running."""
        if ch.get("cancel_requested") or not hasattr(adapter, "batch_progress"):
            return False
        prog = adapter.batch_progress(ch["batch_id"])
        if not prog or prog["total"] <= 0:
            return False
        share = prog["finished"] / prog["total"]
        if prog["age_hours"] < self.batch_stall_hours:
            return False
        if prog["finished"] > 0 and share < self.batch_stall_finished_share:
            return False
        adapter.batch_cancel(ch["batch_id"])
        ch["cancel_requested"] = _now()
        ch["finished_at_cancel"] = int(prog["finished"])
        ch["cancel_reason"] = (f"stalled: {prog['finished']}/{prog['total']} requests finished "
                               f"{prog['age_hours']:.1f} h after submission")
        return True

    def batch_collect(self, chunks: list[dict], reqs: list[LLMRequest]) -> dict[str, LLMResult | Exception]:
        """Store the results of ended chunks in the cache and return results by custom_id. Requests
        already cached (including those of an earlier collect) are served from the cache."""
        by_cid = {r.cid(): r for r in reqs}
        out: dict[str, LLMResult | Exception] = {}
        buf: list[dict] = []

        def flush() -> None:
            self.cache.con.commit()
            if buf:
                Path(self.call_log).parent.mkdir(parents=True, exist_ok=True)
                with open(self.call_log, "a", encoding="utf-8", newline="\n") as fh:
                    fh.write("".join(json.dumps(r, sort_keys=True, ensure_ascii=False, default=str) + "\n" for r in buf))
                buf.clear()

        for ch in chunks:
            if ch["status"] != "ended":
                continue
            adapter = self.adapter(ch["provider"])
            results = adapter.batch_results(ch["batch_id"])
            for cid, reply in results.items():
                req = by_cid.get(cid)
                if req is None or self.cache.get(req.cache_key()):
                    continue
                if isinstance(reply, Exception):
                    out[cid] = reply
                    continue
                cost = compute_cost(self.prices, req.model, reply.usage, "batch")
                status = "ok"
                try:
                    if reply.truncated:
                        raise InvalidOutput("the output was cut at the output token limit", reply.text)
                    reply.parsed = validate_output(req, reply.text, reply.parsed)
                except InvalidOutput:
                    status = "invalid"
                self.cache.put(req, reply, status, cost, 0, "batch", self.run_id, commit=False)
                res = LLMResult(req.cache_key(), reply.text, reply.parsed, reply.usage, cost, 0, "batch", status,
                                False, reply.model_returned, {})
                self._log(req, res, buf)
            flush()
            ch["status"] = "collected"
        for cid, req in by_cid.items():
            if cid in out:
                continue
            hit = self.cache.get(req.cache_key())
            if hit:
                try:
                    out[cid] = self._from_cache(req, hit, buf)
                except InvalidOutput as exc:
                    out[cid] = exc
        flush()
        return out


# --------------------------------------------------------------------------------------------
# Role helpers
# --------------------------------------------------------------------------------------------


def role_provider(role: str, models: dict | None = None) -> str:
    models = models or config.models_cfg()
    return models["roles"][role]["provider"]


def resolved_model(role: str, models: dict | None = None) -> str:
    models = models or config.models_cfg()
    res = (models.get("resolved") or {}).get(role)
    if not res:
        raise LLMError(f"role {role} has no resolved model (run Phase 0)")
    return res["snapshot"]


def effort_params(model: str, effort: str | None, models: dict | None = None) -> dict:
    """Reasoning effort per configuration: 'minimum' = lowest supported level; 'default' = the
    model's own default (parameter omitted); models without reasoning run at temperature 0."""
    models = models or config.models_cfg()
    spec = None
    for alias, s in (models.get("models") or {}).items():
        if model == alias or model.startswith(alias):
            spec = s
            break
    spec = spec or {}
    levels = spec.get("effort_levels") or []
    if not levels:
        return {"temperature": 0} if spec.get("supports_temperature", True) else {}
    if effort in (None, "default"):
        return {}
    if effort == "minimum":
        return {"reasoning_effort": levels[0]}
    if effort not in levels:
        raise ValueError(f"{model} does not support effort {effort}")
    return {"reasoning_effort": effort}


def make_request(role: str, prompt_version: str, system: str, user: str, *, schema: dict | None = None,
                 schema_name: str = "output", effort: str | None = None, max_output_tokens: int = 1024,
                 sample_index: int = 0, processing: str = "flex", template_ref: dict | None = None,
                 custom_id: str | None = None, model: str | None = None, models: dict | None = None,
                 extra_params: dict | None = None) -> LLMRequest:
    """Build a request for a role, enforcing that the model belongs to the role's provider."""
    models = models or config.models_cfg()
    model = model or resolved_model(role, models)
    prov = role_provider(role, models)
    if provider_of_model(model) != prov:
        raise ValueError(f"role {role} must use {prov}, got {model}")
    params = {"max_output_tokens": int(max_output_tokens)}
    if prov == "openai":
        params.update(effort_params(model, effort, models))
    if extra_params:
        params.update(extra_params)
    return LLMRequest(role=role, model=model, prompt_version=prompt_version, system=system, user=user,
                      schema=schema, schema_name=schema_name, params=params, sample_index=sample_index,
                      processing=processing, template_ref=template_ref or {}, custom_id=custom_id)
