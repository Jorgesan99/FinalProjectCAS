"""Offline checks of the live demo (`dashboard/live_demo.py`, `src/demo/live.py`); no API call is made.

* The demo builds exactly the requests of the test run: its generation requests have the cache keys of the stored
  first-attempt replies of every configuration it offers, and its review requests those of the stored reviews.
* The page runs end to end (open an email, Generate answer, Review answer, New email) with the provider adapters
  replaced by the stored replies of the test run, read from the response cache in read-only mode.
* The page never shows an API key and writes nothing to the project folder.

Run from the project folder in the project's virtual environment:
`python -B -m pytest tests/live_demo -p no:cacheprovider -q`
"""
from __future__ import annotations

import html
import json
import random
import sqlite3
import urllib.parse

import pytest

from src import config
from src.demo import live as L
from src.llm import AnthropicAdapter, OpenAIAdapter, ProviderReply, StopError, Usage

FAKE_KEYS = {"OPENAI_API_KEY": "sk-proj-" + "Fake0penAiKey" * 4, "ANTHROPIC_API_KEY": "sk-ant-" + "FakeAnthropicKey" * 4}
WATCHED = [("results", "cache", "cache.sqlite"), ("results", "logs", "calls.jsonl"), ("results", "results.sqlite")]
DEMO_KEY = "T012668"


def _ro(p) -> sqlite3.Connection:
    """Read-only connection; usable from the thread in which AppTest runs the page."""
    return sqlite3.connect(f"file:{urllib.parse.quote(p.resolve().as_posix(), safe='/:')}?mode=ro", uri=True,
                           check_same_thread=False)


def _stamp() -> dict:
    out = {}
    for parts in WATCHED:
        p = config.path(*parts)
        out["/".join(parts)] = (p.stat().st_size, p.stat().st_mtime_ns) if p.exists() else None
    return out


@pytest.fixture
def replay(monkeypatch):
    """Fake keys in the environment (the real .env is not loaded over them) and adapters that answer with the
    stored reply of the identical request of the test run."""
    for k, v in FAKE_KEYS.items():
        monkeypatch.setenv(k, v)
    con = _ro(config.path("results", "cache", "cache.sqlite"))
    calls = []

    def call(self, req, processing):
        assert processing == "standard"
        row = con.execute("SELECT text, parsed, usage, model_returned FROM responses WHERE key = ?",
                          (req.cache_key(),)).fetchone()
        assert row is not None, f"no stored reply for {req.role} {req.prompt_version}"
        calls.append(req.provider)
        text, parsed, usage, model_returned = row
        return ProviderReply(text or "", json.loads(parsed) if parsed else None, Usage(**json.loads(usage or "{}")),
                             model_returned or req.model, {}, False)

    monkeypatch.setattr(OpenAIAdapter, "call", call)
    monkeypatch.setattr(AnthropicAdapter, "call", call)
    yield calls
    con.close()


def _stored(table: str, cfg_id: str, layer: str) -> list[tuple]:
    with _ro(config.path("results", "results.sqlite")) as c:
        return c.execute(f"SELECT key, cache_key, attempts FROM {table} WHERE config_id = ? AND layer_version = ? "
                         "AND sample_index = 0", (cfg_id, layer)).fetchall()


def shown(text: str) -> str:
    """A text as the page's boxes show it."""
    return html.escape(text.strip("\n")).replace("\n", "<br>")


def offered() -> list[str]:
    return [L.config_id(a, m) for a, _ in L.ARCHITECTURES for m, _ in L.MODELS if L.availability(a, m)[0]]


def test_offered_configurations():
    assert offered() == ["D-4.1m", "D-5.4m", "D-6L", "D-6S", "A-4.1m", "A-5.4m", "A-6L",
                         "F-4.1m", "F-5.4m", "F-6L", "F-6S"]
    assert not L.availability("A", "6S")[0]
    assert {L.layer_version(c) for c in offered() if c.startswith(("A", "F"))} == {L.final_layer()}


@pytest.mark.parametrize("cfg_id", offered())
def test_generation_requests_match_test_run(cfg_id):
    table = "p11_responses" if cfg_id in ("F-4.1m", "F-5.4m", "F-6S") else "responses"
    rows = [r for r in _stored(table, cfg_id, L.layer_version(cfg_id)) if r[2] == 1]
    assert len(rows) > 200
    for key, cache_key, _ in random.Random(7).sample(rows, 40):
        assert L.generation_request(cfg_id, L.email(key)).cache_key() == cache_key, key


def test_review_requests_match_test_run():
    with _ro(config.path("results", "results.sqlite")) as c:
        rows = c.execute("SELECT r.key, r.review_key, s.response FROM reviews r JOIN responses s ON s.key = r.key AND "
                         "s.config_id = r.config_id AND s.layer_version = r.layer_version AND s.sample_index = "
                         "r.sample_index WHERE r.sample_index = 0 AND r.system_error = 0 AND r.config_id IN "
                         "('D-6S', 'F-6L')").fetchall()
    assert len(rows) > 500
    for key, review_key, response in random.Random(7).sample(rows, 60):
        assert L.review_request(L.email(key), response).cache_key() == review_key, key


def test_generate_and_review_offline(replay):
    before = _stamp()
    row = L.email(DEMO_KEY)
    g = L.generate("F-6L", row)
    assert g["ok"] and g["parsed"]["response"] and g["model"] == L.snapshot("F-6L")
    r = L.review(row, g["parsed"]["response"])
    assert set(r["review"]["scores"]) == set(L.CRITERIA)
    assert r["model"] == L.frozen_reviewer()["model"]
    stored = L.stored_outcome("F-6L", DEMO_KEY)
    assert stored["response"] == g["parsed"]["response"]
    assert bool(stored["acceptable"]) == r["endpoints"]["acceptable"]
    assert replay == ["openai", "anthropic"]
    assert _stamp() == before


def test_page_end_to_end_offline(replay):
    from streamlit.testing.v1 import AppTest

    before = _stamp()
    at = AppTest.from_file(str(config.path("dashboard", "live_demo.py")), default_timeout=90)
    at.run()
    assert not at.exception
    btn = lambda label: next(b for b in at.button if b.label == label)  # noqa: E731

    at.text_input[0].input(DEMO_KEY)
    btn("Open email").click()
    at.run()
    assert not at.exception
    page = " ".join(m.value for m in at.markdown)
    assert html.escape(L.email(DEMO_KEY)["subject"]) in page

    btn("Generate answer").click()
    at.run()
    assert not at.exception and not at.error
    stored = L.stored_outcome("F-6L", DEMO_KEY)
    page = " ".join(m.value for m in at.markdown)
    assert shown(stored["response"]) in page

    btn("Review answer").click()
    at.run()
    assert not at.exception and not at.error
    labels = {m.label: m.value for m in at.metric}
    assert labels["Acceptable"] == ("yes" if stored["acceptable"] else "no")
    assert labels["Overall"] == f"{int(stored['scores']['overall'])} / 5"
    assert replay == ["openai", "anthropic"]

    at.selectbox[0].select("GPT-6 Sol")
    at.selectbox[1].select("Document + classification and routed structured layer")
    at.run()
    assert at.warning and btn("Generate answer").disabled

    btn("New email").click()
    at.run()
    assert not at.exception and btn("Review answer").disabled

    text = " ".join(str(x.value) for x in [*at.markdown, *at.caption, *at.code, *at.metric])
    assert not any(v in text for v in FAKE_KEYS.values())
    assert _stamp() == before


def test_errors_never_show_keys():
    exc = StopError("missing_key", "openai", "Incorrect API key provided: " + FAKE_KEYS["OPENAI_API_KEY"])
    assert "OPENAI_API_KEY" in L.friendly(exc)
    msg = L.friendly(RuntimeError("bad key " + FAKE_KEYS["ANTHROPIC_API_KEY"]))
    assert FAKE_KEYS["ANTHROPIC_API_KEY"] not in msg and "[redacted]" in msg
