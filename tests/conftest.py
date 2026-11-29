"""Shared fixtures: an isolated project root and a mocked provider adapter."""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import pytest

REAL_ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
if str(REAL_ROOT) not in sys.path:
    sys.path.insert(0, str(REAL_ROOT))

from src.llm import BadRequest, ProviderReply, QueueLimitError, TransientError, Usage  # noqa: E402


@pytest.fixture
def toy_root(tmp_path, monkeypatch):
    """A temporary project root with a copy of the configuration files."""
    root = tmp_path / "proj"
    (root / "configs").mkdir(parents=True)
    for f in (REAL_ROOT / "configs").glob("*.yaml"):
        shutil.copyfile(f, root / "configs" / f.name)
    shutil.copytree(REAL_ROOT / "prompts", root / "prompts")
    monkeypatch.setenv("CAS_PROJECT_ROOT", str(root))
    monkeypatch.setenv("CAS_SCRATCH", str(tmp_path / "scratch"))
    monkeypatch.setenv("CAS_MODE", "live")
    return root


class MockAdapter:
    """Scriptable provider adapter: returns queued replies or raises queued errors."""

    def __init__(self, provider: str = "openai"):
        self.provider = provider
        self.calls = 0
        self.script: list = []
        self.batches: dict[str, list] = {}
        self.batch_submits = 0
        self.reject_above: int | None = None
        self.pending_polls = 0

    def _reply(self, req) -> ProviderReply:
        return ProviderReply(json.dumps({"ok": True, "echo": "ping"}), None,
                             Usage(input=100, cached=0, output=10), req.model, {"x-ratelimit-limit-requests": "500"})

    def call(self, req, processing):
        self.calls += 1
        if self.script:
            item = self.script.pop(0)
            if isinstance(item, Exception):
                raise item
            if isinstance(item, str):
                return ProviderReply(item, None, Usage(input=100, output=10), req.model, {})
            return item
        return self._reply(req)

    def batch_submit(self, reqs):
        self.batch_submits += 1
        if self.reject_above is not None and len(reqs) > self.reject_above:
            raise QueueLimitError("enqueued token limit reached")
        bid = f"batch_{self.batch_submits}"
        self.batches[bid] = list(reqs)
        return bid

    def batch_status(self, bid):
        if self.pending_polls > 0:
            self.pending_polls -= 1
            return "pending", "in_progress"
        return "ended", ""

    def batch_results(self, bid):
        return {r.cid(): self._reply(r) for r in self.batches[bid]}


@pytest.fixture
def mock_openai():
    return MockAdapter("openai")


@pytest.fixture
def mock_anthropic():
    return MockAdapter("anthropic")


def make_client(toy_root, adapters, caps=None, mode="live"):
    from src.llm import LLMClient

    return LLMClient(mode=mode, run_id="test", adapters=adapters, retry_wait=(0, 0),
                     caps=caps or {"openai_cap_usd": 20, "anthropic_cap_usd_per_month": 150},
                     cache_path=toy_root / "results" / "cache" / "cache.sqlite",
                     call_log=toy_root / "results" / "logs" / "calls.jsonl")


def ping_request(model="gpt-6-luna", sample_index=0, role="gen_small_gpt6", schema=True):
    from src.llm import LLMRequest

    sch = {"type": "object", "properties": {"ok": {"type": "boolean"}, "echo": {"type": "string"}},
           "required": ["ok", "echo"], "additionalProperties": False} if schema else None
    return LLMRequest(role=role, model=model, prompt_version="ping_v1", system="sys", user="user",
                      schema=sch, params={"max_output_tokens": 50}, sample_index=sample_index, processing="flex")


__all__ = ["MockAdapter", "make_client", "ping_request", "TransientError", "BadRequest"]
