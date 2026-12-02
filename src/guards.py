"""Gate checks and the test-set lock.

The only way to read test emails is `load_test_block`. It serves Phase 7, once every gate 0-6 is `pass` or
`degraded` and `configs/analysis_plan.yaml` fixes the block, and Phase 11, once every gate 0-10 is `pass` or
`degraded` and the pre-registered addendum `configs/analysis_plan_addendum.yaml` exists. Every access is appended
to `results/logs/test_access.jsonl`; the validation of the phases asserts that no access precedes its
pre-registration: every entry comes from Phase 7 and is later than the `written` time of the analysis plan, or
from Phase 11 and is later than the `written` time of the addendum.
"""
from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import Any

from src import config
from src.io_safe import append_jsonl, read_json, read_jsonl, write_json

LOCKED_FILES = ("data/processed/test_pool.parquet", "data/processed/test_stress.parquet")
OK_STATUSES = ("pass", "degraded")


class GateError(Exception):
    pass


class TestLockError(Exception):
    __test__ = False


def gate_path(phase: int) -> Path:
    return config.path("results", "gates", f"{config.phase_tag(phase)}.json")


def gate_status(phase: int) -> str | None:
    g = read_json(gate_path(phase), None)
    return g.get("status") if g else None


def gate_ok(phase: int) -> bool:
    return gate_status(phase) in OK_STATUSES


def require_gates(phases: list[int]) -> None:
    missing = [p for p in phases if not gate_ok(p)]
    if missing:
        raise GateError(f"gates not passed: {missing}")


def write_gate(phase: int, status: str, tests: dict[str, Any], measured: dict[str, Any] | None = None,
               thresholds: dict[str, Any] | None = None, notes: list[str] | None = None, run_id: str = "") -> dict:
    if status not in ("pass", "degraded", "fail"):
        raise ValueError(status)
    g = {"phase": phase, "status": status, "tests": tests, "measured": measured or {},
         "thresholds": thresholds or {}, "notes": notes or [], "run_id": run_id,
         "written": _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    write_json(gate_path(phase), g)
    return g


def current_phase() -> int:
    """The first phase whose gate is not pass/degraded."""
    for p in range(0, 12):
        if not gate_ok(p):
            return p
    return 12


def access_log() -> Path:
    return config.path("results", "logs", "test_access.jsonl")


PREREGISTRATION = {7: "analysis_plan.yaml", 11: "analysis_plan_addendum.yaml"}


def _written(name: str) -> str:
    p = config.path("configs", name)
    return str((config.load_yaml(str(p)) or {}).get("written", "")) if p.exists() else ""


def assert_no_test_access() -> None:
    """No test access before its pre-registration: the access log is empty, or every entry comes from Phase 7
    and is later than the `written` time of `configs/analysis_plan.yaml`, or from Phase 11 and is later than the
    `written` time of `configs/analysis_plan_addendum.yaml`."""
    entries = read_jsonl(access_log())
    if not entries:
        return
    for e in entries:
        ts = _dt.datetime.fromisoformat(str(e.get("ts", "")).replace("Z", "+00:00"))
        phase = int(e.get("phase", -1))
        written = _written(PREREGISTRATION[phase]) if phase in PREREGISTRATION else ""
        if not written:
            raise TestLockError(f"test access outside Phases 7 and 11 or before their pre-registration: {e}")
        if ts < _dt.datetime.fromisoformat(written.replace("Z", "+00:00")):
            raise TestLockError(f"test access before {PREREGISTRATION[phase]} was written: {e}")


def load_test_block(phase: int, what: str = "test_pool"):
    if phase not in PREREGISTRATION:
        raise TestLockError("test emails can only be read in Phases 7 and 11")
    require_gates(list(range(0, phase)))
    plan_p = config.path("configs", "analysis_plan.yaml")
    if not plan_p.exists():
        raise TestLockError("analysis_plan.yaml is missing (pre-registration comes first)")
    if not _written(PREREGISTRATION[phase]):
        raise TestLockError(f"{PREREGISTRATION[phase]} is missing (pre-registration comes first)")
    plan = config.load_yaml(str(plan_p))
    block = (plan.get("test_set") or plan.get("test") or {}).get("block")
    if not block:
        raise TestLockError("the analysis plan does not fix the test block")
    manifest = read_json(config.path("data", "processed", "splits_manifest.json"), {})
    fname = {"test_pool": LOCKED_FILES[0], "test_stress": LOCKED_FILES[1]}[what]
    p = config.path(fname)
    expected = (manifest.get("locked") or {}).get(Path(fname).name, {}).get("sha256")
    if expected and config.sha256_file(p) != expected:
        raise TestLockError(f"{fname} does not match its locked hash")
    import pandas as pd  # type: ignore

    df = pd.read_parquet(p)
    if what == "test_pool":
        df = df[df["block"] <= int(block)]
    append_jsonl(access_log(), {"ts": _dt.datetime.now(_dt.timezone.utc).isoformat(), "phase": phase,
                                "file": fname, "block": block, "rows": int(len(df))})
    return df
