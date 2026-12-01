"""Phase 0 validation tests (the exit gate requires all of them to pass)."""
from __future__ import annotations

import importlib
import json
import os
import socket
import time

import pytest

from conftest import REAL_ROOT, MockAdapter, make_client, ping_request
from src.llm import (BadRequest, BudgetExceeded, InvalidOutput, ProviderReply, ReplayMiss, TransientError, Usage,
                     compute_cost)

PHASE_DIR = REAL_ROOT / "results" / "phase00"


def _real(path: str):
    return json.loads((REAL_ROOT / path).read_text(encoding="utf-8"))


# ------------------------------------------------------------------ environment


def test_imports():
    env = _real("results/phase00/environment.json")
    import importlib.metadata as md

    for name, version in env["packages"].items():
        assert version is not None, name
        assert md.version(name) == version
    for mod in ["pandas", "pyarrow", "numpy", "scipy", "sklearn", "statsmodels", "iterstrat", "langdetect",
                "openai", "anthropic", "tiktoken", "pydantic", "jsonschema", "yaml", "tenacity", "dotenv", "tqdm",
                "joblib", "matplotlib", "plotly", "streamlit", "pytest", "jinja2", "docx", "pptx", "openpyxl"]:
        importlib.import_module(mod)


# ------------------------------------------------------------------ wrapper


def test_llm_mock(toy_root, mock_openai):
    client = make_client(toy_root, {"openai": mock_openai})
    res = client.call(ping_request())
    assert res.parsed == {"ok": True, "echo": "ping"}
    mock_openai.script = ["not json at all"]
    with pytest.raises(InvalidOutput):
        client.call(ping_request(sample_index=1))
    mock_openai.script = [json.dumps({"ok": "yes"})]
    with pytest.raises(InvalidOutput):
        client.call(ping_request(sample_index=2))
    mock_openai.script = [TransientError("503"), TransientError("timeout")]
    before = mock_openai.calls
    res = client.call(ping_request(sample_index=3))
    assert mock_openai.calls - before == 3 and res.parsed["ok"] is True
    mock_openai.script = [BadRequest("bad")]
    with pytest.raises(BadRequest):
        client.call(ping_request(sample_index=4))


def test_cache(toy_root, mock_openai):
    client = make_client(toy_root, {"openai": mock_openai})
    r1 = client.call(ping_request())
    n = mock_openai.calls
    r2 = client.call(ping_request())
    assert mock_openai.calls == n and r2.cache_hit and r2.cost_usd == 0
    r3 = client.call(ping_request(sample_index=1))
    assert mock_openai.calls == n + 1 and not r3.cache_hit and r3.key != r1.key
    log = [json.loads(x) for x in (toy_root / "results" / "logs" / "calls.jsonl").read_text().splitlines()]
    assert [x["cache_hit"] for x in log] == [False, True, False]


def test_cost(toy_root):
    from src import config

    prices = config.prices_cfg()
    u = Usage(input=1_000_000, cached=200_000, output=100_000)
    expected = (800_000 * 0.10 + 200_000 * 0.01 + 100_000 * 0.50) / 1e6
    assert compute_cost(prices, "gpt-6-luna", u, "standard") == pytest.approx(expected)
    assert compute_cost(prices, "gpt-6-luna", u, "flex") == pytest.approx(expected * 0.5)
    ua = Usage(input=10_000, cached=6_000, cache_write=2_000, output=1_000)
    exp_a = (2_000 * 2.00 + 6_000 * 0.10 + 2_000 * 2.50 + 1_000 * 10.00) / 1e6
    assert compute_cost(prices, "claude-sonnet-5-5", ua, "batch") == pytest.approx(exp_a * 0.5)
    ul = Usage(input=200_000, output=1_000)
    assert compute_cost(prices, "claude-haiku-5-5", ul, "standard") == pytest.approx((200_000 * 0.50 + 1_000 * 2.50) / 1e6)


def test_budget_guard(toy_root, mock_openai):
    client = make_client(toy_root, {"openai": mock_openai}, caps={"openai_cap_usd": 1e-9,
                                                                  "anthropic_cap_usd_per_month": 150})
    with pytest.raises(BudgetExceeded):
        client.call(ping_request())
    assert mock_openai.calls == 0


def test_replay_mode(toy_root, mock_openai, monkeypatch):
    live = make_client(toy_root, {"openai": mock_openai})
    stored = live.call(ping_request())

    def no_network(*a, **k):
        raise AssertionError("network access in replay mode")

    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    replay = make_client(toy_root, {}, mode="replay")
    res = replay.call(ping_request())
    assert res.cache_hit and res.parsed == stored.parsed
    with pytest.raises(ReplayMiss):
        replay.call(ping_request(sample_index=7))
    assert replay.network_requests == 0


def test_provider_routing(toy_root):
    from src import config
    from src.llm import make_request, provider_of_model

    models = config.models_cfg()
    for role, spec in models["roles"].items():
        if spec["kind"] in ("generation", "classification"):
            assert spec["provider"] == "openai", role
        else:
            assert spec["provider"] == "anthropic", role
        for cand in spec["candidates"]:
            assert provider_of_model(cand) == spec["provider"]
    with pytest.raises(ValueError):
        make_request("reviewer", "ping_v1", "s", "u", model="gpt-6-luna", models=models)
    with pytest.raises(ValueError):
        make_request("gen_small_gpt6", "ping_v1", "s", "u", model="claude-haiku-5-5", models=models)
    req = make_request("classification", "ping_v1", "s", "u", model="gpt-6-luna", models=models)
    assert req.provider == "openai"


def test_distinct_models():
    data = _real("results/phase00/resolved_models.json")
    gen = [v["model"] for r, v in data["resolved"].items() if r.startswith("gen_")]
    assert len(gen) == len(set(gen))
    models = __import__("yaml").safe_load((REAL_ROOT / "configs" / "models.yaml").read_text())
    for role, v in data["resolved"].items():
        if role.startswith("gen_"):
            cands = models["roles"][role]["candidates"]
            assert v["model"] in cands
            skipped = cands[:cands.index(v["model"])]
            for s in skipped:
                assert not data["pings"].get(s, {}).get("available", False) or s in gen


# ------------------------------------------------------------------ runner and files


def _toy_steps(counter, batch_adapter=None):
    from src.runner import Step, StepPartial

    def slow(ctx):
        done = ctx.get_checkpoint(0)
        while done < 3:
            if ctx.time_left() <= 0:
                raise StepPartial()
            done += 1
            counter["work"] += 1
            ctx.checkpoint(done)
            time.sleep(0.05)
        return {"items": done}

    steps = [Step("a", run=lambda ctx: counter.__setitem__("a", counter["a"] + 1)), Step("slow", run=slow)]
    if batch_adapter is not None:
        def submit(ctx):
            counter["submits"] += 1
            return [{"batch_id": "b1", "status": "pending", "provider": "openai", "custom_ids": []}]

        def poll(ctx, chunks):
            return batch_adapter.batch_status("b1")[0]

        def collect(ctx, chunks):
            counter["collects"] += 1
            return {"ok": True}

        steps.append(Step("batch", kind="batch_llm", submit=submit, poll=poll, collect=collect))
    return steps


def test_runner(toy_root):
    from src.runner import EXIT_AGAIN, EXIT_DONE, EXIT_WAITING, load_state, run_phase

    counter = {"a": 0, "work": 0, "submits": 0, "collects": 0}
    code = run_phase(98, _toy_steps(counter), mode="replay", max_seconds=0.08)
    assert code == EXIT_AGAIN
    first = load_state(98)["steps"]["slow"]["checkpoint"]
    assert 1 <= first < 3
    code = run_phase(98, _toy_steps(counter), mode="replay", max_seconds=30)
    assert code == EXIT_DONE and counter["a"] == 1 and counter["work"] == 3
    adapter = MockAdapter()
    adapter.pending_polls = 1
    counter = {"a": 0, "work": 0, "submits": 0, "collects": 0}
    assert run_phase(97, _toy_steps(counter, adapter), mode="replay", max_seconds=30) == EXIT_WAITING
    assert run_phase(97, _toy_steps(counter, adapter), mode="replay", max_seconds=30) == EXIT_DONE
    assert counter["submits"] == 1 and counter["collects"] == 1


def test_no_delete_io(toy_root, monkeypatch, mock_openai):
    def boom(*a, **k):
        raise AssertionError("deletion or rename inside the project folder")

    for name in ("remove", "unlink", "rmdir", "replace", "rename"):
        monkeypatch.setattr(os, name, boom)
    from src.io_safe import append_jsonl, overwrite_in_place, sqlite_connect, write_json, write_new
    from src.runner import run_phase

    write_new(toy_root / "x" / "new.txt", "a")
    overwrite_in_place(toy_root / "x" / "new.txt", "b")
    write_json(toy_root / "x" / "d.json", {"a": 1})
    append_jsonl(toy_root / "x" / "l.jsonl", {"a": 1})
    con = sqlite_connect(toy_root / "x" / "db.sqlite")
    assert con.execute("PRAGMA journal_mode").fetchone()[0].lower() == "persist"
    client = make_client(toy_root, {"openai": mock_openai})
    client.call(ping_request())
    client.call(ping_request())
    counter = {"a": 0, "work": 0, "submits": 0, "collects": 0}
    assert run_phase(96, _toy_steps(counter), mode="replay", max_seconds=30) == 0
    assert (toy_root / "x" / "new.txt").read_text() == "b"


def test_batch_chunking(toy_root, mock_openai):
    client = make_client(toy_root, {"openai": mock_openai})
    mock_openai.reject_above = 2
    reqs = [ping_request(sample_index=i) for i in range(8)]
    for i, r in enumerate(reqs):
        r.custom_id = f"r{i}"
    chunks = client.batch_submit(reqs, chunk_size=8)
    assert sum(c["size"] for c in chunks) == 8 and max(c["size"] for c in chunks) <= 2
    assert client.batch_poll(chunks, reqs) == "ended"
    out = client.batch_collect(chunks, reqs)
    assert len(out) == 8 and all(not isinstance(v, Exception) for v in out.values())
    n = mock_openai.batch_submits
    assert client.batch_submit(reqs, chunk_size=8) == [] and mock_openai.batch_submits == n
    # A batch that expires or is cancelled after completing part of its requests counts as ended, so the
    # completed requests are collected; a batch that failed without any result counts as failed.
    from types import SimpleNamespace
    from src.llm import OpenAIAdapter

    def status_of(**kw):
        b = SimpleNamespace(**{"output_file_id": None, "error_file_id": None, "errors": None, **kw})
        ad = OpenAIAdapter.__new__(OpenAIAdapter)
        ad.__dict__["_client"] = SimpleNamespace(batches=SimpleNamespace(retrieve=lambda _id: b))
        return ad.batch_status("b")[0]

    assert status_of(status="expired", output_file_id="f1") == "ended"
    assert status_of(status="cancelled", error_file_id="f2") == "ended"
    assert status_of(status="expired") == "failed"
    assert status_of(status="failed") == "failed"
    assert status_of(status="in_progress") == "pending"
    # A stalled batch (still in progress 3 h after submission with at least 95% of its requests finished,
    # or none finished) is cancelled once; a recent batch or one that is still progressing is left running.

    class Stalled:
        def __init__(self, finished, age):
            self.prog = {"finished": finished, "total": 100, "age_hours": age}
            self.cancelled = []

        def batch_status(self, bid):
            return ("ended", "cancelled") if self.cancelled else ("pending", "in_progress")

        def batch_progress(self, bid):
            return self.prog

        def batch_cancel(self, bid):
            self.cancelled.append(bid)

    for finished, age, expect in ((98, 3.5, True), (98, 1.0, False), (80, 5.0, False), (0, 3.5, True), (0, 1.0, False)):
        ad = Stalled(finished, age)
        cl = make_client(toy_root, {"openai": ad})
        ch = [{"provider": "openai", "batch_id": "b9", "custom_ids": [], "size": 1, "status": "pending"}]
        assert cl.batch_poll(ch) == "pending"
        assert bool(ad.cancelled) == expect and bool(ch[0].get("cancel_requested")) == expect
        if expect:
            assert ch[0]["finished_at_cancel"] == finished
            assert cl.batch_poll(ch) == "ended" and ad.cancelled == ["b9"]


def test_secret_scan(monkeypatch):
    from src import gitsync

    monkeypatch.setenv("GITHUB_TOKEN", "tok-" + "x" * 30)
    assert gitsync.scan_bytes(b"value: tok-" + b"x" * 30)
    assert gitsync.scan_bytes(b"key=sk-proj-" + b"A" * 40)
    assert gitsync.scan_bytes(b"key=sk-ant-api03-" + b"B" * 40)
    assert gitsync.scan_bytes(b"token ghp_" + b"C" * 36)
    assert not gitsync.scan_bytes(b"an ordinary line of text with sk- and ghp_ but no secret")
    assert not gitsync.scan_bytes(b"guidelines: ask-for-missing-information-before-escalating, task-scheduler-configuration")
    assert gitsync.scan_bytes(b'"api_key": "sk-' + b"D" * 40 + b'"')
    assert "tok-" not in gitsync._sanitize("remote said tok-" + "x" * 30)
    helper = " ".join(gitsync._helper_args())
    assert "${GITHUB_TOKEN}" in helper and "x" * 30 not in helper
    ignore = gitsync.GITIGNORE_BASE
    for entry in (".env", ".git/", "vcs/", "_to_delete/", "vendor/wheels/", "data/raw/*"):
        assert entry in ignore


def test_git_repository_outside(toy_root, tmp_path, monkeypatch):
    """The repository database lives outside the project folder, which is only its work tree: the
    legacy `.git` folder is read and never written, nothing in the folder is deleted, secrets stay out
    of the commits, the database is restored from the bundle in a new session, and a remote head that
    moved ahead becomes a parent of the next commit."""
    import hashlib
    import shutil
    import subprocess

    from src import gitsync

    for var in ("GITHUB_REPO", "GITHUB_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    gd = tmp_path / "vm" / "git"
    monkeypatch.setenv("CAS_GIT_DIR", str(gd))
    genv = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org",
                GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.org")
    (toy_root / "README.md").write_text("first\n")
    (toy_root / ".env").write_text("SOME_KEY=value\n")
    for cmd in (["init", "-q", "-b", "main"], ["add", "README.md"], ["commit", "-q", "-m", "legacy"]):
        subprocess.run(["git", "-C", str(toy_root), *cmd], check=True, env=genv, capture_output=True)

    def snapshot(base):
        return {p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(base.rglob("*")) if p.is_file()}

    legacy_before = snapshot(toy_root / ".git")
    work_before = {k for k in snapshot(toy_root) if not k.startswith(".git/")}

    def g(*args):
        return subprocess.run(["git", f"--git-dir={gd}", *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    res = gitsync.sync("Phase 0: first sync")
    assert res["restored_from"].startswith("project .git")
    assert res["committed"] is True and res["pushed"] is False and "missing" in res["reason"]
    assert res["bundle"]["saved"] and (toy_root / "vcs" / "repo.bundle").is_file()
    assert snapshot(toy_root / ".git") == legacy_before
    work_after = {k for k in snapshot(toy_root) if not k.startswith(".git/")}
    assert work_before <= work_after
    assert work_after - work_before <= {".gitignore", "vcs/repo.bundle", "results/state/git_sync.json",
                                        "results/state/git_pending.json"}
    assert g("log", "-1", "--format=%an|%ae|%s", "main") == (
        f"{gitsync.AUTHOR_NAME}|{gitsync.AUTHOR_EMAIL}|Phase 0: first sync")
    assert g("rev-list", "--count", "main") == "2"
    tracked = set(g("ls-tree", "-r", "--name-only", "main").splitlines())
    assert ".env" not in tracked and not any(t.startswith("vcs/") for t in tracked)

    monkeypatch.setenv("GITHUB_TOKEN", "tok-" + "y" * 30)
    (toy_root / "leak.txt").write_text("tok-" + "y" * 30)
    (toy_root / "notes.md").write_text("notes\n")
    shutil.rmtree(gd)  # a new session: the VM home is empty
    res = gitsync.sync("second sync")
    assert res["restored_from"] == "bundle" and res["committed"] is True
    assert res["flagged_files"] == ["leak.txt"]
    tracked = set(g("ls-tree", "-r", "--name-only", "main").splitlines())
    assert "notes.md" in tracked and "leak.txt" not in tracked
    assert "/leak.txt" in (toy_root / ".gitignore").read_text()
    assert snapshot(toy_root / ".git") == legacy_before

    ahead = subprocess.run(["git", f"--git-dir={gd}", "commit-tree", "main^{tree}", "-p", "main~1", "-m", "remote"],
                           check=True, capture_output=True, text=True, env=genv).stdout.strip()
    g("update-ref", "refs/remotes/origin/main", ahead)
    (toy_root / "third.md").write_text("3\n")
    out = gitsync.commit("third sync")
    assert out["committed"] is True
    assert len(g("rev-list", "--parents", "-n", "1", "main").split()) == 3
    assert gitsync.record_pending()["count"] == 0
    assert (toy_root / "third.md").read_text() == "3\n" and (toy_root / "notes.md").exists()


# ------------------------------------------------------------------ live results of Phase 0


def test_live_ping():
    data = _real("results/phase00/resolved_models.json")
    from src.llm import LLMClient

    client = LLMClient(mode="replay", run_id="validate")
    for role, v in data["resolved"].items():
        if v.get("snapshot") == "per configuration":
            continue
        p = data["pings"][v["model"]]
        assert p["available"] is True
        hit = client.cache.get(p["key"])
        assert hit is not None and hit["status"] == "ok"
        parsed = hit["parsed"] if hit["parsed"] is not None else json.loads(hit["text"])
        assert parsed["ok"] is True and parsed["echo"].lower() == "ping"


def test_limits_and_probe():
    import yaml

    models = yaml.safe_load((REAL_ROOT / "configs" / "models.yaml").read_text())
    prices = yaml.safe_load((REAL_ROOT / "configs" / "prices.yaml").read_text())
    for role, v in models["resolved"].items():
        if v.get("snapshot") == "per configuration":
            continue
        assert v["model"] in models["limits"], role
        lim = models["limits"][v["model"]]
        assert lim.get("requests_per_minute") or lim.get("tokens_per_minute"), v["model"]
    probe = _real("results/phase00/caching_probe.json")
    assert set(probe) == {"openai_flex", "openai_batch", "anthropic_batch"}
    for mode, d in probe.items():
        if d["used"]:
            assert mode in prices["cached_share"]
            assert 0.0 <= prices["cached_share"][mode] <= 1.0
            assert d["requests"] == 3


def test_prices_complete():
    import yaml

    models = yaml.safe_load((REAL_ROOT / "configs" / "models.yaml").read_text())
    prices = yaml.safe_load((REAL_ROOT / "configs" / "prices.yaml").read_text())["models"]
    for role, v in models["resolved"].items():
        if v.get("snapshot") == "per configuration":
            continue
        for m in [v["model"]] + list(v.get("available", [])):
            e = prices[m]
            assert e["verified"] is True and e["source"].startswith("https://") and e["date"]
            assert all(isinstance(e[k], (int, float)) for k in ("input", "cached_input", "output"))


def test_download():
    from src.data.download import source_spec, verify

    spec = source_spec()
    assert spec["revision"].startswith("ddf1c81a")
    status = verify()
    assert set(status) == set(spec["files"]) and all(v["sha256_ok"] for v in status.values())


# ------------------------------------------------------------------ memoria


def test_memoria_build():
    from src.report import memoria

    for name in (memoria.DOCX_NAME, memoria.PDF_NAME, "memoria.md"):
        p = memoria.mpath("built", name)
        assert p.exists() and p.stat().st_size > 0, name
    assert memoria.mpath("built", memoria.PDF_NAME).read_bytes()[:5] == b"%PDF-"
    text = memoria.docx_text()
    assert "Environment and reproducibility" in text and "Overview" in text


def test_memoria():
    from src.report import memoria

    assert memoria.check(0) == []


def test_sqlite_hot_journal_recovery(tmp_path, monkeypatch):
    """A write interrupted in the middle of a transaction leaves a hot journal; `sqlite_connect` rolls it back
    in scratch and empties the journal in place, without deleting any file next to the database."""
    import shutil
    import sqlite3

    from src.io_safe import recover_hot_journal, sqlite_connect

    monkeypatch.setenv("CAS_SCRATCH", str(tmp_path / "scratch"))
    live = tmp_path / "live"
    live.mkdir()
    db = live / "c.sqlite"
    con = sqlite3.connect(str(db))
    con.execute("PRAGMA journal_mode=PERSIST")
    con.execute("CREATE TABLE t (k TEXT PRIMARY KEY, v TEXT)")
    con.executemany("INSERT INTO t VALUES (?, ?)", [(f"k{i}", "x" * 500) for i in range(200)])
    con.commit()
    con.execute("PRAGMA cache_size=1")
    con.execute("BEGIN")
    con.executemany("UPDATE t SET v = ? WHERE k = ?", [("y" * 500, f"k{i}") for i in range(200)])
    crashed = tmp_path / "crashed"
    crashed.mkdir()
    shutil.copyfile(db, crashed / "c.sqlite")
    shutil.copyfile(str(db) + "-journal", crashed / "c.sqlite-journal")
    con.rollback()
    con.close()
    before = sorted(x.name for x in crashed.iterdir())
    assert recover_hot_journal(crashed / "c.sqlite") is True
    assert sorted(x.name for x in crashed.iterdir()) == before
    assert (crashed / "c.sqlite-journal").stat().st_size == 0
    c2 = sqlite_connect(crashed / "c.sqlite")
    assert c2.execute("SELECT COUNT(*) FROM t WHERE v = ?", ("x" * 500,)).fetchone()[0] == 200
    assert c2.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    c2.close()
    assert recover_hot_journal(crashed / "c.sqlite") is False
