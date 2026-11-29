"""Git history of the project folder.

* Repository in the project folder, branch `main`, with the repository-local identity of the author.
* `record_pending()` lists the changed files in `results/state/git_pending.json` (read-only git calls).
* `sync(message)` commits and pushes. Git deletes its own lock files, so it runs only in a session
  where deletion is allowed in the project folder.
* The remote is the author's private GitHub repository `GITHUB_REPO` (owner/name). The token
  `GITHUB_TOKEN` reaches git at run time through a credential helper that reads the environment
  variable; it is never written to `.git/config`, a remote URL, a log or any file.
* Before committing and before every push, the staged files and the commits to be pushed are scanned
  for OpenAI, Anthropic and GitHub key patterns and for the literal values of the secret environment
  variables. A matching file is removed from the commit and listed (by path only) for the author.
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import subprocess
from pathlib import Path

from src import config
from src.io_safe import overwrite_in_place, read_json, write_json

AUTHOR_NAME = "Jorge de Santiago"
AUTHOR_EMAIL = "jorgedesan99@gmail.com"
MAX_FILE_BYTES = 90 * 1024 * 1024
GITIGNORE_BASE = """# Secrets and environment
.env
.venv/
venv/
__pycache__/
*.pyc
# Wheelhouse (rebuilt with `python -m src.cli bootstrap --refresh-wheels`)
vendor/wheels/
# Raw data (re-created by `python -m src.data.download`)
data/raw/*
!data/raw/customer-support-tickets/
data/raw/customer-support-tickets/*
!data/raw/customer-support-tickets/SOURCE.md
# Scratch, probes and per-run state of the scheduler
.cas_scratch/
results/state/delete_probe
results/state/run_lock.json
results/state/git_pending.json
results/state/git_sync.json
"""
GENERATED = "# ---- files larger than 90 MB (travel in the shareable zip, listed in README) ----"


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _git(*args: str, check: bool = True, env: dict | None = None, timeout: int = 150) -> subprocess.CompletedProcess:
    e = dict(os.environ)
    e["GIT_TERMINAL_PROMPT"] = "0"
    if env:
        e.update(env)
    res = subprocess.run(["git", *args], cwd=str(config.project_root()), capture_output=True, text=True,
                         env=e, timeout=timeout)
    if check and res.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {_sanitize(res.stderr)[-800:]}")
    return res


def _sanitize(text: str) -> str:
    for var in config.SECRET_ENV_VARS:
        v = os.environ.get(var)
        if v:
            text = text.replace(v, "***")
    for pat in config.SECRET_PATTERNS:
        text = pat.sub("***", text)
    return text


def repo_exists() -> bool:
    return config.path(".git").is_dir()


def large_files() -> list[str]:
    root = config.project_root()
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).relative_to(root).as_posix()
        if rel.startswith((".git", "vendor/wheels", "data/raw")):
            dirnames[:] = []
            continue
        for f in filenames:
            p = Path(dirpath) / f
            try:
                if p.stat().st_size > MAX_FILE_BYTES:
                    out.append(p.relative_to(root).as_posix())
            except OSError:
                pass
    return sorted(out)


def write_gitignore(extra: list[str] | None = None) -> None:
    p = config.path(".gitignore")
    current = p.read_text(encoding="utf-8") if p.exists() else GITIGNORE_BASE
    head = current.split(GENERATED)[0].rstrip() + "\n"
    listed = sorted(set(large_files()) | set(extra or []) | set(_generated_entries(current)))
    text = head + "\n" + GENERATED + "\n" + "".join(f"/{x}\n" for x in listed)
    if not p.exists() or p.read_text(encoding="utf-8") != text:
        overwrite_in_place(p, text)


def _generated_entries(text: str) -> list[str]:
    if GENERATED not in text:
        return []
    return [ln.strip().lstrip("/") for ln in text.split(GENERATED)[1].splitlines() if ln.strip()]


def record_pending() -> dict:
    """List changed files without taking git locks."""
    root = config.project_root()
    files: list[str] = []
    if repo_exists():
        res = _git("--no-optional-locks", "status", "--porcelain", "-uall", check=False)
        files = [ln[3:] for ln in res.stdout.splitlines() if ln.strip()]
    else:
        last = read_json(config.path("results", "state", "git_sync.json"), {}) or {}
        for dirpath, dirnames, filenames in os.walk(root):
            rel = Path(dirpath).relative_to(root).as_posix()
            if rel.startswith((".git", "vendor/wheels", "data/raw")):
                dirnames[:] = []
                continue
            for f in filenames:
                if f == ".env":
                    continue
                files.append((Path(dirpath) / f).relative_to(root).as_posix())
        files.sort()
        del last
    data = {"generated": _now(), "repo": repo_exists(), "count": len(files), "files": files[:5000]}
    write_json(config.path("results", "state", "git_pending.json"), data)
    return data


def deletion_allowed() -> bool:
    probe = config.path("results", "state", "delete_probe")
    try:
        probe.write_text("probe")
        os.remove(probe)
        return True
    except OSError:
        return False


def _secret_values() -> list[bytes]:
    return [os.environ[v].encode() for v in config.SECRET_ENV_VARS if os.environ.get(v, "").strip()]


def scan_bytes(data: bytes) -> bool:
    for v in _secret_values():
        if v in data:
            return True
    text = data.decode("latin-1")
    return any(p.search(text) for p in config.SECRET_PATTERNS)


def scan_staged() -> list[str]:
    res = _git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR")
    flagged = []
    for name in [n for n in res.stdout.split("\0") if n]:
        p = config.path(name)
        try:
            if p.is_file() and scan_bytes(p.read_bytes()):
                flagged.append(name)
        except OSError:
            pass
    return flagged


def scan_commits(rev_range: str) -> bool:
    res = _git("log", "-p", "--no-color", rev_range, check=False, timeout=170)
    return scan_bytes(res.stdout.encode("utf-8", "replace"))


def _push_env() -> dict:
    return {"GIT_TERMINAL_PROMPT": "0"}


def _helper_args() -> list[str]:
    helper = '!f() { echo username=x-access-token; echo "password=${GITHUB_TOKEN}"; }; f'
    return ["-c", "credential.helper=", "-c", f"credential.helper={helper}"]


def init_repo() -> None:
    if not repo_exists():
        _git("init", "-q", "-b", "main")
    _git("config", "user.name", AUTHOR_NAME)
    _git("config", "user.email", AUTHOR_EMAIL)
    _git("config", "core.autocrlf", "false")
    _git("config", "core.filemode", "false")
    write_gitignore()


def push() -> dict:
    repo = os.environ.get("GITHUB_REPO", "").strip()
    if not repo or not config.env_present("GITHUB_TOKEN"):
        return {"pushed": False, "reason": "GITHUB_REPO or GITHUB_TOKEN missing in .env"}
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+", repo):
        return {"pushed": False, "reason": "GITHUB_REPO is not in owner/name form"}
    url = f"https://github.com/{repo}.git"
    remotes = _git("remote", check=False).stdout.split()
    if "origin" not in remotes:
        _git("remote", "add", "origin", url)
    else:
        _git("remote", "set-url", "origin", url)
    fetch = _git(*_helper_args(), "fetch", "-q", "origin", check=False, env=_push_env())
    if fetch.returncode != 0:
        return {"pushed": False, "reason": "fetch failed: " + _sanitize(fetch.stderr)[-300:]}
    has_remote_main = _git("rev-parse", "--verify", "-q", "origin/main", check=False).returncode == 0
    if has_remote_main:
        base = _git("merge-base", "main", "origin/main", check=False)
        if base.returncode != 0:
            _git("merge", "-q", "--allow-unrelated-histories", "-X", "ours", "-m",
                 "Merge the GitHub repository history into the project history", "origin/main")
    rev_range = "origin/main..main" if has_remote_main else "main"
    if scan_commits(rev_range):
        return {"pushed": False, "reason": "secret scan matched in the commits to push", "secret_found": True}
    res = _git(*_helper_args(), "push", "-q", "origin", "main", check=False, env=_push_env(), timeout=170)
    if res.returncode != 0:
        return {"pushed": False, "reason": "push failed: " + _sanitize(res.stderr)[-300:]}
    return {"pushed": True, "remote": repo}


def sync(message: str) -> dict:
    if not deletion_allowed():
        out = {"committed": False, "pushed": False, "reason": "deletion is not allowed in this session"}
        record_pending()
        return out
    init_repo()
    _git("add", "-A")
    flagged = scan_staged()
    if flagged:
        for f in flagged:
            _git("rm", "--cached", "-q", "--", f)
        write_gitignore(flagged)
        _git("add", ".gitignore")
    staged = _git("diff", "--cached", "--name-only").stdout.split()
    committed = False
    if staged:
        _git("commit", "-q", "-m", message)
        committed = True
    head = _git("rev-parse", "--short", "HEAD", check=False).stdout.strip()
    result = {"committed": committed, "head": head, "flagged_files": flagged, "ts": _now()}
    if head:
        result.update(push())
    write_json(config.path("results", "state", "git_sync.json"), result)
    record_pending()
    return result
