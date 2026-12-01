"""Version control of the project.

* The repository database lives in the Linux VM, outside the project folder (`config.git_dir()`), and
  the project folder is its work tree (`git --git-dir=<database> --work-tree=<project folder>`). Git
  creates and deletes its lock and temporary files only in the VM, so nothing is ever deleted in the
  project folder.
* The VM home is erased after each session, so every sync first restores the database: from the bundle
  `vcs/repo.bundle` in the project folder, or, when there is no bundle yet, from the `.git` folder in the
  project folder (read only; it is never written to). The index is then set to the last commit with
  `git read-tree HEAD`, which does not touch the work tree.
* Only commands that leave the work tree untouched are used (add, update-index, write-tree, commit-tree,
  update-ref, read-tree, fetch, push, bundle). A commit records the current state of the project folder;
  when the remote branch has moved ahead, it becomes the parent of the new commit (both heads are parents
  when each side has commits of its own).
* Branch `main`, repository-local identity of the author, one commit per sync that changed files.
* Remote: the author's private GitHub repository `GITHUB_REPO` (owner/name). The token `GITHUB_TOKEN`
  reaches git at run time through a credential helper that reads the environment variable; it is never
  written to the git config, a remote URL, a log or any file.
* Secret scan: the staged files before the commit and the commits to be pushed before the push (OpenAI,
  Anthropic and GitHub key patterns and the literal values of the secret environment variables). A
  matching file is left out of the commit, added to `.gitignore` and listed by path only; if the commits
  to push still match, nothing is pushed.
* After the commit (and the push), a full bundle of the repository is written in the VM and copied over
  `vcs/repo.bundle` (overwrite in place). Commits that could not be pushed travel in the bundle and are
  pushed by a later sync.
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import subprocess
from pathlib import Path

from src import config
from src.io_safe import copy_in, overwrite_in_place, read_json, scratch_dir, write_json

AUTHOR_NAME = "Jorge de Santiago"
AUTHOR_EMAIL = "jorgedesan99@gmail.com"
BRANCH = "refs/heads/main"
REMOTE_BRANCH = "refs/remotes/origin/main"
MAX_FILE_BYTES = 90 * 1024 * 1024
SKIP_DIRS = (".git", "vcs", "_to_delete", "_replay", "vendor/wheels", "data/raw")
GITIGNORE_BASE = """# Secrets and environment
.env
.venv/
venv/
__pycache__/
*.pyc
# Version control: the repository database lives in the VM; its bundle and the legacy folder stay out
.git/
vcs/
# Files moved aside for the author to empty
_to_delete/
# Clean copy of the end-to-end replay check, and the shareable package (Phase 10)
_replay/
CAS-final-project.zip
# Wheelhouse (rebuilt with `python -m src.cli bootstrap --refresh-wheels`)
vendor/wheels/
# Raw data (re-created by `python -m src.data.download`)
data/raw/*
!data/raw/customer-support-tickets/
data/raw/customer-support-tickets/*
!data/raw/customer-support-tickets/SOURCE.md
# Scratch and per-run state of the scheduler
.cas_scratch/
results/state/run_lock.json
results/state/git_pending.json
results/state/git_sync.json
"""
GENERATED = "# ---- files larger than 90 MB (travel in the shareable zip, listed in README) ----"


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def git_dir() -> Path:
    return config.git_dir()


def bundle_path() -> Path:
    return config.path("vcs", "repo.bundle")


def legacy_dir() -> Path:
    return config.path(".git")


def _run(cmd: list[str], check: bool = True, env: dict | None = None, timeout: int = 150,
         stdin: str | None = None) -> subprocess.CompletedProcess:
    e = dict(os.environ)
    e["GIT_TERMINAL_PROMPT"] = "0"
    e["GIT_CONFIG_NOSYSTEM"] = "1"
    e["TMPDIR"] = str(scratch_dir("git-tmp"))
    if env:
        e.update(env)
    res = subprocess.run(cmd, cwd=str(config.project_root()), capture_output=True, text=True, env=e,
                         timeout=timeout, input=stdin)
    if check and res.returncode != 0:
        sub = next((c for c in cmd[1:] if not c.startswith("-")), "")
        raise RuntimeError(f"git {sub} failed: {_sanitize(res.stderr)[-800:]}")
    return res


def _git(*args: str, check: bool = True, env: dict | None = None, timeout: int = 150,
         stdin: str | None = None) -> subprocess.CompletedProcess:
    """Git with the database in the VM and the project folder as work tree."""
    cmd = ["git", f"--git-dir={git_dir()}", f"--work-tree={config.project_root()}", *args]
    return _run(cmd, check=check, env=env, timeout=timeout, stdin=stdin)


def _sanitize(text: str) -> str:
    for var in config.SECRET_ENV_VARS:
        v = os.environ.get(var)
        if v:
            text = text.replace(v, "***")
    for pat in config.SECRET_PATTERNS:
        text = pat.sub("***", text)
    return text


def _rev(ref: str) -> str | None:
    res = _git("rev-parse", "--verify", "-q", f"{ref}^{{commit}}", check=False)
    return res.stdout.strip() or None if res.returncode == 0 else None


def _is_ancestor(a: str, b: str) -> bool:
    return _git("merge-base", "--is-ancestor", a, b, check=False).returncode == 0


def repo_exists() -> bool:
    gd = git_dir()
    return (gd / "HEAD").exists() and (gd / "objects").is_dir()


# --------------------------------------------------------------------------------------------
# Restore
# --------------------------------------------------------------------------------------------


def _configure() -> None:
    for key, value in (("core.bare", "false"), ("core.autocrlf", "false"), ("core.filemode", "false"),
                       ("gc.auto", "0"), ("user.name", AUTHOR_NAME), ("user.email", AUTHOR_EMAIL),
                       ("remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")):
        _git("config", key, value)


def restore() -> dict:
    """Restore the repository database in the VM and set the index to the last commit."""
    gd = git_dir()
    bundle, legacy = bundle_path(), legacy_dir()
    source = "session"
    refspecs = ["+refs/heads/*:refs/heads/*", "+refs/remotes/origin/*:refs/remotes/origin/*"]
    if not repo_exists():
        gd.mkdir(parents=True, exist_ok=True)
        _run(["git", "init", "-q", "--bare", str(gd)])
        _run(["git", f"--git-dir={gd}", "symbolic-ref", "HEAD", BRANCH])
        if bundle.is_file():
            source = "bundle"
            _run(["git", f"--git-dir={gd}", "fetch", "-q", "--update-head-ok", str(bundle), *refspecs])
        elif (legacy / "HEAD").is_file():
            source = "project .git folder (read only)"
            _run(["git", f"--git-dir={gd}", "fetch", "-q", "--update-head-ok", str(legacy), *refspecs])
        else:
            source = "new repository"
    elif bundle.is_file():
        # a bundle newer than the database of this session moves the branch forward only
        _run(["git", f"--git-dir={gd}", "fetch", "-q", "--update-head-ok", str(bundle),
              f"{BRANCH}:{BRANCH}"], check=False)
    _configure()
    head = _rev(BRANCH)
    if head:
        _git("read-tree", head)
    return {"source": source, "head": head[:7] if head else None, "git_dir_outside_project": True}


# --------------------------------------------------------------------------------------------
# .gitignore, pending changes
# --------------------------------------------------------------------------------------------


def large_files() -> list[str]:
    root = config.project_root()
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).relative_to(root).as_posix()
        if any(rel == d or rel.startswith(d + "/") for d in SKIP_DIRS):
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


def _generated_entries(text: str) -> list[str]:
    if GENERATED not in text:
        return []
    return [ln.strip().lstrip("/") for ln in text.split(GENERATED)[1].splitlines() if ln.strip()]


def write_gitignore(extra: list[str] | None = None) -> None:
    p = config.path(".gitignore")
    current = p.read_text(encoding="utf-8") if p.exists() else ""
    listed = sorted(set(large_files()) | set(extra or []) | set(_generated_entries(current)))
    text = GITIGNORE_BASE + "\n" + GENERATED + "\n" + "".join(f"/{x}\n" for x in listed)
    if current != text:
        overwrite_in_place(p, text)


def record_pending() -> dict:
    """List the files changed since the last commit (git status against the restored index)."""
    files: list[str] = []
    if not repo_exists():
        restore()
    if repo_exists():
        res = _git("status", "--porcelain", "-uall", check=False)
        files = [ln[3:] for ln in res.stdout.splitlines() if ln.strip()]
    data = {"generated": _now(), "repo": repo_exists(), "count": len(files), "files": files[:5000]}
    write_json(config.path("results", "state", "git_pending.json"), data)
    return data


# --------------------------------------------------------------------------------------------
# Secret scan
# --------------------------------------------------------------------------------------------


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


def _flagged_in_range(rev_range: str) -> list[str]:
    flagged: set[str] = set()
    commits = _git("rev-list", rev_range, check=False).stdout.split()
    for c in commits:
        names = _git("diff-tree", "--no-commit-id", "-r", "--root", "--name-only", "--diff-filter=ACMR", "-z", c,
                     check=False).stdout.split("\0")
        for name in [n for n in names if n]:
            blob = subprocess.run(["git", f"--git-dir={git_dir()}", "cat-file", "blob", f"{c}:{name}"],
                                  capture_output=True, timeout=60)
            if blob.returncode == 0 and scan_bytes(blob.stdout):
                flagged.add(name)
    return sorted(flagged)


# --------------------------------------------------------------------------------------------
# Commit, push, bundle
# --------------------------------------------------------------------------------------------


def _helper_args() -> list[str]:
    helper = '!f() { echo username=x-access-token; echo "password=${GITHUB_TOKEN}"; }; f'
    return ["-c", "credential.helper=", "-c", f"credential.helper={helper}"]


def _parents(head: str | None, remote: str | None) -> list[str]:
    if not head and not remote:
        return []
    if not remote or head == remote:
        return [head] if head else []
    if not head or _is_ancestor(head, remote):
        return [remote]
    if _is_ancestor(remote, head):
        return [head]
    return [head, remote]


def _tree_of(commit: str) -> str:
    return _git("rev-parse", f"{commit}^{{tree}}").stdout.strip()


def _new_commit(tree: str, parents: list[str], message: str) -> str:
    args = ["commit-tree", tree]
    for p in parents:
        args += ["-p", p]
    sha = _git(*args, "-F", "-", stdin=message.rstrip() + "\n").stdout.strip()
    old = _rev(BRANCH)
    _git("update-ref", BRANCH, sha, *([old] if old else []))
    return sha


def commit(message: str) -> dict:
    """Commit the current state of the project folder on `main` (no work-tree writes)."""
    write_gitignore()
    _git("add", "-A")
    for f in large_files():
        # a file that grew past the limit after it was first committed stays out of every later commit
        _git("update-index", "--force-remove", "--", f)
    flagged = scan_staged()
    for f in flagged:
        _git("update-index", "--force-remove", "--", f)
    if flagged:
        write_gitignore(flagged)
        _git("add", "--", ".gitignore")
    tree = _git("write-tree").stdout.strip()
    head, remote = _rev(BRANCH), _rev(REMOTE_BRANCH)
    parents = _parents(head, remote)
    if len(parents) == 1 and _tree_of(parents[0]) == tree:
        if parents[0] != head:
            _git("update-ref", BRANCH, parents[0])
        return {"committed": False, "head": parents[0][:7], "flagged_files": flagged}
    sha = _new_commit(tree, parents, message)
    return {"committed": True, "head": sha[:7], "parents": [p[:7] for p in parents], "flagged_files": flagged}


def _remote_url() -> tuple[str | None, str]:
    repo = os.environ.get("GITHUB_REPO", "").strip()
    if not repo or not config.env_present("GITHUB_TOKEN"):
        return None, "GITHUB_REPO or GITHUB_TOKEN missing in .env"
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+", repo):
        return None, "GITHUB_REPO is not in owner/name form"
    return f"https://github.com/{repo}.git", repo


def setup_remote() -> dict:
    url, info = _remote_url()
    if not url:
        return {"remote": None, "reason": info}
    _git("config", "remote.origin.url", url)
    fetch = _git(*_helper_args(), "fetch", "-q", "origin", check=False, timeout=170)
    if fetch.returncode != 0:
        return {"remote": info, "fetched": False, "reason": "fetch failed: " + _sanitize(fetch.stderr)[-300:]}
    return {"remote": info, "fetched": True}


def _drop_from_unpushed(remote: str, files: list[str], message: str) -> None:
    """Rebuild the unpushed commits as one commit on top of the remote head, without the flagged files."""
    _git("read-tree", BRANCH)
    for f in files:
        _git("update-index", "--force-remove", "--", f)
    tree = _git("write-tree").stdout.strip()
    _git("update-ref", BRANCH, remote)
    _new_commit(tree, [remote], message)
    write_gitignore(files)


def push(message: str) -> dict:
    url, info = _remote_url()
    if not url:
        return {"pushed": False, "reason": info}
    head, remote = _rev(BRANCH), _rev(REMOTE_BRANCH)
    if not head:
        return {"pushed": False, "reason": "no commit to push"}
    if remote and _is_ancestor(head, remote):
        return {"pushed": True, "remote": info, "up_to_date": True}
    rev_range = f"{REMOTE_BRANCH}..{BRANCH}" if remote else BRANCH
    flagged: list[str] = []
    if scan_commits(rev_range):
        flagged = _flagged_in_range(rev_range)
        if remote and flagged:
            _drop_from_unpushed(remote, flagged, message)
        if scan_commits(rev_range):
            return {"pushed": False, "reason": "secret scan matched in the commits to push", "secret_found": True,
                    "flagged_files": flagged}
    res = _git(*_helper_args(), "push", "-q", "origin", f"{BRANCH}:{BRANCH}", check=False, timeout=170)
    if res.returncode != 0:
        return {"pushed": False, "reason": "push failed: " + _sanitize(res.stderr)[-300:], "flagged_files": flagged}
    _git("update-ref", REMOTE_BRANCH, _rev(BRANCH) or "")
    return {"pushed": True, "remote": info, "flagged_files": flagged}


def save_bundle() -> dict:
    """Write a full bundle of the repository in the VM and copy it over `vcs/repo.bundle`."""
    if not _rev(BRANCH):
        return {"saved": False, "reason": "no commit yet"}
    work = scratch_dir("git-bundle")
    out = work / "repo.bundle"
    _run(["git", f"--git-dir={git_dir()}", "bundle", "create", "-q", str(out), "--all"], timeout=170)
    _run(["git", f"--git-dir={git_dir()}", "bundle", "verify", "-q", str(out)], timeout=170)
    copy_in(out, bundle_path())
    return {"saved": True, "bytes": out.stat().st_size}


def sync(message: str) -> dict:
    restored = restore()
    remote = setup_remote()
    result: dict = {"ts": _now(), "restored_from": restored["source"]}
    result.update(commit(message))
    if remote.get("remote") and remote.get("fetched") is False:
        result.update({"pushed": False, "reason": remote["reason"]})
    else:
        pushed = push(message)
        flagged = sorted(set(result.get("flagged_files", [])) | set(pushed.pop("flagged_files", []) or []))
        result.update(pushed)
        result["flagged_files"] = flagged
        result["head"] = (_rev(BRANCH) or "")[:7]
    result["bundle"] = save_bundle()
    write_json(config.path("results", "state", "git_sync.json"), result)
    record_pending()
    return result
