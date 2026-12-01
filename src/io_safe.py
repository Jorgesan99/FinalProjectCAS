"""File handling that never deletes, renames over or moves anything inside the project folder.

Outputs are either new files (`write_new`) or existing files overwritten in place
(`overwrite_in_place`, which truncates and rewrites the same inode). Tools that create lock or
temporary files run in a scratch directory outside the project folder (`run_in_scratch`) and their
results are copied in (`copy_in`). SQLite databases use journal mode PERSIST, which keeps the
journal file instead of deleting it.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import uuid
from pathlib import Path
from typing import Any, Iterable

from src import config

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")


def scratch_dir(name: str | None = None) -> Path:
    """A fresh (or named) directory inside the scratch root, outside the project folder."""
    d = config.scratch_root() / (name or f"job-{uuid.uuid4().hex[:10]}")
    d.mkdir(parents=True, exist_ok=True)
    return d


def tool_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["MPLCONFIGDIR"] = str(scratch_dir("mplconfig"))
    env.setdefault("HOME", str(Path.home()))
    return env


os.environ.setdefault("MPLCONFIGDIR", str(config.scratch_root() / "mplconfig"))


def _ensure_parent(p: Path) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)


def write_new(p: Path | str, data: str | bytes) -> Path:
    """Create a file that must not exist yet."""
    p = Path(p)
    _ensure_parent(p)
    mode = "xb" if isinstance(data, bytes) else "x"
    kw: dict[str, Any] = {} if isinstance(data, bytes) else {"encoding": "utf-8", "newline": "\n"}
    with open(p, mode, **kw) as fh:
        fh.write(data)
    return p


def overwrite_in_place(p: Path | str, data: str | bytes) -> Path:
    """Write a file, creating it or truncating and rewriting it in place (same inode, no rename)."""
    p = Path(p)
    _ensure_parent(p)
    mode = "wb" if isinstance(data, bytes) else "w"
    kw: dict[str, Any] = {} if isinstance(data, bytes) else {"encoding": "utf-8", "newline": "\n"}
    with open(p, mode, **kw) as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    return p


def write_json(p: Path | str, obj: Any) -> Path:
    return overwrite_in_place(p, json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False, default=str) + "\n")


def read_json(p: Path | str, default: Any = None) -> Any:
    p = Path(p)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def append_jsonl(p: Path | str, record: dict[str, Any]) -> None:
    p = Path(p)
    _ensure_parent(p)
    with open(p, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(record, sort_keys=True, ensure_ascii=False, default=str) + "\n")


def read_jsonl(p: Path | str) -> list[dict[str, Any]]:
    p = Path(p)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def copy_in(src: Path | str, dst: Path | str) -> Path:
    """Copy a file produced in scratch into the project folder (overwrite in place)."""
    src, dst = Path(src), Path(dst)
    return overwrite_in_place(dst, src.read_bytes())


def run_in_scratch(cmd: list[str], cwd: Path | None = None, timeout: int = 170,
                   check: bool = True) -> subprocess.CompletedProcess:
    """Run an external tool with its working directory in scratch."""
    cwd = cwd or scratch_dir()
    res = subprocess.run(cmd, cwd=str(cwd), env=tool_env(), capture_output=True, text=True, timeout=timeout)
    if check and res.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed ({res.returncode}): {res.stderr[-2000:]}")
    return res


def _hot_journal(p: Path) -> Path | None:
    j = Path(str(p) + "-journal")
    if not j.exists() or j.stat().st_size < 28:
        return None
    with open(j, "rb") as fh:
        head = fh.read(8)
    return j if head == bytes.fromhex("d9d505f920a163d7") else None


def recover_hot_journal(p: Path | str) -> bool:
    """Roll back a hot journal left by an interrupted write. Opening such a database in the project
    folder fails, because SQLite deletes the journal after the rollback and deleting is not allowed
    there. The database and its journal are copied to scratch, SQLite rolls the transaction back there,
    the journal in the project folder is emptied in place and the recovered database is copied over the
    original (same inode). Returns True when a rollback was done."""
    p = Path(p)
    j = _hot_journal(p)
    if j is None:
        return False
    work = scratch_dir("sqlite-recover")
    name = f"{p.name}.{uuid.uuid4().hex[:8]}"
    db, jr = work / name, work / f"{name}-journal"
    db.write_bytes(p.read_bytes())
    jr.write_bytes(j.read_bytes())
    con = sqlite3.connect(str(db), timeout=30)
    ok = con.execute("PRAGMA quick_check").fetchone()[0]
    con.close()
    if ok != "ok":
        raise sqlite3.DatabaseError(f"{p.name}: integrity check after the rollback failed: {ok}")
    with open(j, "r+b") as fh:
        fh.truncate(0)
    overwrite_in_place(p, db.read_bytes())
    db.unlink()  # scratch, outside the project folder
    return True


def sqlite_connect(p: Path | str, shared: bool = False) -> sqlite3.Connection:
    """SQLite connection with journal mode PERSIST (the journal is kept, never deleted). A `shared`
    connection may be used from several threads; its user serialises access with a lock. A hot journal
    left by an interrupted write is rolled back first (`recover_hot_journal`)."""
    p = Path(p)
    _ensure_parent(p)
    con = sqlite3.connect(str(p), timeout=30, check_same_thread=not shared)
    try:
        con.execute("PRAGMA journal_mode=PERSIST")
    except sqlite3.OperationalError as exc:
        con.close()
        if "disk I/O error" not in str(exc) or not recover_hot_journal(p):
            raise
        con = sqlite3.connect(str(p), timeout=30, check_same_thread=not shared)
        con.execute("PRAGMA journal_mode=PERSIST")
    con.execute("PRAGMA synchronous=NORMAL")
    return con


def ensure_dirs(dirs: Iterable[str]) -> None:
    for d in dirs:
        config.path(d).mkdir(parents=True, exist_ok=True)
