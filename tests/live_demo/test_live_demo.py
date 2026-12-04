"""Offline checks of the live demo page (`dashboard/live_demo.html`, built by `src.demo.build_html`); no API call.

* The demo's Python requests are those of the test run: they have the cache keys of the stored first-attempt
  replies of every configuration the page offers, and of the stored reviews.
* The page's own JavaScript, run with Node, builds exactly the pipeline's request bodies (`OpenAIAdapter.body`
  and `AnthropicAdapter.params`) for every test email and configuration, for a regeneration and for reviews; its
  technical check, review parsing, endpoints and cost agree with the pipeline's functions.
* The page has the API KEYS section at the top with placeholders, contains no key, keeps an existing keys
  section when rebuilt, is listed in `.gitignore`, and the builder writes nothing else.

Run from the project folder in the project's virtual environment:
`python -B -m pytest tests/live_demo -p no:cacheprovider -q`
"""
from __future__ import annotations

import hashlib
import json
import random
import shutil
import sqlite3
import subprocess
import urllib.parse

import jsonschema
import pytest

from src import config
from src.demo import build_html as B
from src.demo import live as L
from src.evaluate import reviewer as rv
from src.generate import generator as gen
from src.llm import AnthropicAdapter, OpenAIAdapter, Usage, compute_cost

WATCHED = [("results", "cache", "cache.sqlite"), ("results", "logs", "calls.jsonl"), ("results", "results.sqlite")]
NODE = shutil.which("node")
HARNESS = r"""
const fs = require("fs"), vm = require("vm"), crypto = require("crypto");
const [page, jobFile, outFile] = process.argv.slice(2);
const html = fs.readFileSync(page, "utf8");
const between = (a, b) => { const i = html.indexOf(a) + a.length; return html.slice(i, html.indexOf(b, i)); };
const D = JSON.parse(between('<script type="application/json" id="demo-data">', "</script>"));
const ctx = {}; vm.createContext(ctx); vm.runInContext(between('<script id="demo-core">', "</script>"), ctx);
const C = ctx.DemoCore(D);
const sha = (t) => crypto.createHash("sha256").update(t, "utf8").digest("hex");
const E = {}; D.emails.forEach((e) => { E[e.key] = e; });
const job = JSON.parse(fs.readFileSync(jobFile, "utf8"));
const out = {gen: [], review: [], check: [], reviews: [], cost: []};
for (const [cfg, key, attempt, reason] of job.gen) {
  const b = C.generationBody(cfg, E[key], attempt, reason); b.input[0].content = sha(b.input[0].content); out.gen.push(b);
}
for (const [key, resp] of job.review) {
  const b = C.reviewBody(E[key], resp); b.system[0].text = sha(b.system[0].text); out.review.push(b);
}
for (const [cfg, key, text, trunc] of job.check) out.check.push(C.technicalCheck(cfg, text, trunc, E[key]).slice(0, 2));
for (const t of job.reviews) { const r = C.parseReview(t, null); out.reviews.push([r, C.endpoints(r)]); }
for (const [model, u] of job.cost) out.cost.push(C.cost(model, u));
fs.writeFileSync(outFile, JSON.stringify(out));
"""


def _ro(p) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{urllib.parse.quote(p.resolve().as_posix(), safe='/:')}?mode=ro", uri=True)


def _stamp() -> dict:
    out = {}
    for parts in WATCHED:
        p = config.path(*parts)
        out["/".join(parts)] = (p.stat().st_size, p.stat().st_mtime_ns) if p.exists() else None
    return out


def _sha(t: str) -> str:
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def _stored(table: str, cfg_id: str, layer: str) -> list[tuple]:
    with _ro(config.path("results", "results.sqlite")) as c:
        return c.execute(f"SELECT key, cache_key, attempts FROM {table} WHERE config_id = ? AND layer_version = ? "
                         "AND sample_index = 0", (cfg_id, layer)).fetchall()


def _stored_reviews(n: int) -> list[tuple]:
    with _ro(config.path("results", "results.sqlite")) as c:
        rows = c.execute("SELECT r.key, r.review_key, s.response FROM reviews r JOIN responses s ON s.key = r.key AND "
                         "s.config_id = r.config_id AND s.layer_version = r.layer_version AND s.sample_index = "
                         "r.sample_index WHERE r.sample_index = 0 AND r.system_error = 0 AND r.config_id IN "
                         "('D-6S', 'F-6L')").fetchall()
    return random.Random(7).sample(rows, n)


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    out = tmp_path_factory.mktemp("page") / "live_demo.html"
    before = _stamp()
    B.build(out)
    assert _stamp() == before
    return out


def run_page(page, job: dict, tmp_path) -> dict:
    if NODE is None:
        pytest.skip("Node.js is not installed")
    (tmp_path / "harness.js").write_text(HARNESS, encoding="utf-8")
    (tmp_path / "job.json").write_text(json.dumps(job), encoding="utf-8")
    res = subprocess.run([NODE, str(tmp_path / "harness.js"), str(page), str(tmp_path / "job.json"),
                          str(tmp_path / "out.json")], capture_output=True, text=True, timeout=150)
    assert res.returncode == 0, res.stderr[-2000:]
    return json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))


def test_offered_configurations():
    assert L.offered() == ["D-4.1m", "D-5.4m", "D-6L", "D-6S", "A-4.1m", "A-5.4m", "A-6L",
                           "F-4.1m", "F-5.4m", "F-6L", "F-6S"]
    assert not L.availability("A", "6S")[0]
    assert {L.layer_version(c) for c in L.offered() if c.startswith(("A", "F"))} == {L.final_layer()}


@pytest.mark.parametrize("cfg_id", L.offered())
def test_generation_requests_match_test_run(cfg_id):
    table = "p11_responses" if cfg_id in ("F-4.1m", "F-5.4m", "F-6S") else "responses"
    rows = [r for r in _stored(table, cfg_id, L.layer_version(cfg_id)) if r[2] == 1]
    assert len(rows) > 200
    for key, cache_key, _ in random.Random(7).sample(rows, 40):
        assert L.generation_request(cfg_id, L.email(key)).cache_key() == cache_key, key


def test_review_requests_match_test_run():
    for key, review_key, response in _stored_reviews(60):
        assert L.review_request(L.email(key), response).cache_key() == review_key, key


def test_page_bodies_equal_pipeline(page, tmp_path):
    keys = list(L.emails())
    gen_job = [[c, k, 0, ""] for c in L.offered() for k in keys]
    gen_job += [[c, k, 1, "the response field was empty"] for c in L.offered() for k in keys[:5]]
    reviews = _stored_reviews(80)
    out = run_page(page, {"gen": gen_job, "review": [[k, r] for k, _, r in reviews], "check": [], "reviews": [],
                          "cost": []}, tmp_path)
    assert len(out["gen"]) == len(gen_job)
    for (cfg, key, attempt, reason), js in zip(gen_job, out["gen"]):
        py = OpenAIAdapter.body(L.generation_request(cfg, L.email(key), attempt, reason))
        py["input"][0]["content"] = _sha(py["input"][0]["content"])
        assert js == py, (cfg, key, attempt)
    for (key, _, resp), js in zip(reviews, out["review"]):
        py = AnthropicAdapter.params(L.review_request(L.email(key), resp))
        py["system"][0]["text"] = _sha(py["system"][0]["text"])
        assert js == py, key


def test_page_checks_and_scores_match_pipeline(page, tmp_path):
    key = "T012668"
    e = L.email(key)
    ok = json.dumps({"response": "Dear customer, thank you.", "needs_escalation": False, "info_requested": [],
                     "items_applied": []})
    cases = [["F-6L", key, ok, False], ["F-6L", key, ok, True], ["F-6L", key, "{not json", False],
             ["D-6L", key, ok, False],  # items_applied is not part of the D schema
             ["F-6L", key, json.dumps({"response": "  ", "needs_escalation": False, "info_requested": [],
                                       "items_applied": []}), False],
             ["F-6L", key, json.dumps({"response": "Hello [Customer Name], see [NAME] and [TD-05] or [123].",
                                       "needs_escalation": True, "info_requested": ["x"], "items_applied": ["GL-01"]}),
              False]]
    with _ro(config.path("results", "cache", "cache.sqlite")) as cache:
        texts = [cache.execute("SELECT text FROM responses WHERE key = ?", (rk,)).fetchone()[0]
                 for _, rk, _ in _stored_reviews(40)]
    usages = [["gpt-6-luna", {"input": 22591, "cached": 22390, "cache_write": 0, "output": 504, "reasoning": 0}],
              ["gpt-4.1-mini-2025-04-14", {"input": 15023, "cached": 0, "cache_write": 0, "output": 222, "reasoning": 0}],
              ["claude-sonnet-5-5", {"input": 28458, "cached": 0, "cache_write": 26900, "output": 1180, "reasoning": 0}]]
    out = run_page(page, {"gen": [], "review": [], "check": cases, "reviews": texts, "cost": usages}, tmp_path)

    exp_gen = L.exp_cfg()["generation"]
    for (cfg, _k, text, trunc), (cat, reason) in zip(cases, out["check"]):
        if trunc:
            assert (cat, reason) == ("truncated", "the output was cut at the output token limit")
            continue
        req = L.generation_request(cfg, e)
        try:
            parsed = json.loads(text)
            jsonschema.validate(parsed, req.schema)
        except (json.JSONDecodeError, jsonschema.ValidationError):
            assert cat == "schema"
            continue
        kind = gen.kind_of(L.configurations()[cfg])
        assert [cat, reason] == list(gen.check(parsed, kind, f"{e['subject']}\n{e['body']}", exp_gen)), text
    assert out["check"][-1][0] == "placeholder" and "[Customer Name]" in out["check"][-1][1]

    for text, (r, ep) in zip(texts, out["reviews"]):
        py = rv.normalise(json.loads(text))
        assert r == py
        pe = rv.endpoints(py)
        assert ep["acceptable"] == pe["acceptable"] and ep["defect_free"] == pe["defect_free"]
        assert ep["qi"] == pytest.approx(pe["qi"]) and ep["critical"] == pe["critical"]

    for (model, u), js in zip(usages, out["cost"]):
        assert js == pytest.approx(compute_cost(L.prices(), model, Usage(**u), "standard"))


def test_keys_section(page, tmp_path):
    html = page.read_text(encoding="utf-8")
    head = html[:2000]
    assert B.KEYS_START in head and B.KEYS_END in head
    assert 'const OPENAI_API_KEY = "PASTE_YOUR_OPENAI_API_KEY_HERE";' in head
    assert 'const ANTHROPIC_API_KEY = "PASTE_YOUR_ANTHROPIC_API_KEY_HERE";' in head
    assert not any(p.search(html) for p in config.SECRET_PATTERNS)
    # a rebuild keeps the keys section of the existing page verbatim
    mine = tmp_path / "live_demo.html"
    custom = B.DEFAULT_KEYS.replace("PASTE_YOUR_OPENAI_API_KEY_HERE", "openai-test-value").replace(
        "PASTE_YOUR_ANTHROPIC_API_KEY_HERE", "anthropic-test-value")
    mine.write_text(html.replace(B.DEFAULT_KEYS, custom), encoding="utf-8")
    B.build(mine)
    rebuilt = mine.read_text(encoding="utf-8")
    assert custom in rebuilt and rebuilt.count(B.KEYS_START) == 1


def test_page_is_gitignored():
    from src.gitsync import _generated_entries

    assert "dashboard/live_demo.html" in _generated_entries(config.path(".gitignore").read_text(encoding="utf-8"))
