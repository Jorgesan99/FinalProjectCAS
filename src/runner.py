"""Resumable phase steps.

A phase is an ordered list of named steps. Each step declares its kind (`local`, `sync_llm`,
`batch_llm`), its dependencies, inputs and outputs. `run_phase` advances as many steps as the time
limit allows and exits with a status code:

    0  done (gate written)        10  in progress, call again
    20 waiting for batches         1  failed after auto-fix (reason in the log)

State lives in `results/state/phaseNN.json`. Completed steps are skipped; a partial `sync_llm` step
resumes from its checkpoint; a submitted batch is never re-submitted, only polled and collected.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from src import config
from src.io_safe import append_jsonl, read_json, write_json

EXIT_DONE, EXIT_AGAIN, EXIT_WAITING, EXIT_FAILED = 0, 10, 20, 1


class StepPartial(Exception):
    """A step stopped at a checkpoint because the time limit was reached."""


class PhaseStop(Exception):
    """A stop case of the plan: only the author can fix it."""

    def __init__(self, reason: str, author_action: str):
        super().__init__(reason)
        self.reason = reason
        self.author_action = author_action


@dataclass
class Step:
    name: str
    kind: str = "local"                       # local | sync_llm | batch_llm
    run: Callable[["Context"], Any] | None = None
    submit: Callable[["Context"], list[dict]] | None = None
    poll: Callable[["Context", list[dict]], str] | None = None
    collect: Callable[["Context", list[dict]], Any] | None = None
    after: list[str] | None = None            # dependencies; None = every earlier step
    inputs: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    max_attempts: int = 2
    min_seconds: float = 0                    # a long local step starts only as the first step of a call
                                              # or with at least this much time left


@dataclass
class Context:
    phase: int
    mode: str
    run_id: str
    deadline: float
    state: dict
    step_name: str = ""
    root: Path = field(default_factory=config.project_root)
    _client: Any = None

    def time_left(self) -> float:
        return self.deadline - time.time()

    @property
    def step_state(self) -> dict:
        return self.state["steps"].setdefault(self.step_name, {})

    def checkpoint(self, data: Any) -> None:
        self.step_state["checkpoint"] = data
        save_state(self.phase, self.state)

    def get_checkpoint(self, default: Any = None) -> Any:
        return self.step_state.get("checkpoint", default)

    @property
    def client(self):
        if self._client is None:
            from src.llm import LLMClient

            self._client = LLMClient(mode=self.mode, run_id=self.run_id)
        return self._client


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_run_id(phase: int) -> str:
    ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M")
    return f"p{phase}-{ts}-{hashlib.sha256(str(time.time_ns()).encode()).hexdigest()[:4]}"


def state_path(phase: int) -> Path:
    return config.path("results", "state", f"{config.phase_tag(phase)}.json")


def load_state(phase: int) -> dict:
    return read_json(state_path(phase), None) or {"phase": phase, "steps": {}, "runs": []}


def save_state(phase: int, state: dict) -> None:
    write_json(state_path(phase), state)


def log_event(phase: int, event: str, **data: Any) -> None:
    append_jsonl(config.path("results", "logs", "runner.jsonl"),
                 {"ts": utc_now(), "phase": phase, "event": event, **data})


def _deps(steps: list[Step], i: int) -> list[str]:
    s = steps[i]
    return [x.name for x in steps[:i]] if s.after is None else list(s.after)


def run_phase(phase: int, steps: list[Step], mode: str = "live", max_seconds: float = 150,
              run_id: str | None = None) -> int:
    state = load_state(phase)
    run_id = run_id or new_run_id(phase)
    state.setdefault("runs", []).append({"run_id": run_id, "started": utc_now(), "mode": mode})
    state["mode"] = mode
    if state.get("stopped"):
        state.pop("stopped")
    save_state(phase, state)
    ctx = Context(phase=phase, mode=mode, run_id=run_id, deadline=time.time() + max_seconds, state=state)
    names = [s.name for s in steps]
    for n in names:
        state["steps"].setdefault(n, {"status": "pending", "attempts": 0})

    def status(n: str) -> str:
        return state["steps"][n]["status"]

    polled: set[str] = set()   # each batch step is polled at most once per call
    started_any = False

    while True:
        progressed = False
        waiting = False
        for i, step in enumerate(steps):
            st = state["steps"][step.name]
            if st["status"] == "done":
                continue
            if any(status(d) != "done" for d in _deps(steps, i)):
                if any(status(d) == "failed" for d in _deps(steps, i)):
                    continue
                continue
            if st["status"] == "failed" and st.get("attempts", 0) >= step.max_attempts:
                continue
            if ctx.time_left() <= 0 or (started_any and ctx.time_left() < step.min_seconds):
                save_state(phase, state)
                return EXIT_AGAIN
            started_any = True
            ctx.step_name = step.name
            if step.kind == "batch_llm" and step.name in polled:
                waiting = True
                continue
            try:
                if step.kind == "batch_llm":
                    polled.add(step.name)
                    outcome = _advance_batch(ctx, step)
                    if outcome == "waiting":
                        waiting = True
                        continue
                else:
                    st["status"] = "running"
                    st["started"] = st.get("started") or utc_now()
                    save_state(phase, state)
                    result = step.run(ctx) if step.run else None
                    if isinstance(result, dict):
                        st["result"] = result
                st["status"] = "done"
                st["finished"] = utc_now()
                st.pop("error", None)
                save_state(phase, state)
                log_event(phase, "step_done", step=step.name, run_id=run_id)
                progressed = True
            except StepPartial:
                # a batch step interrupted while submitting its chunks resumes its submission
                st["status"] = "pending" if (step.kind == "batch_llm" and not st.get("chunks")) else "running"
                save_state(phase, state)
                return EXIT_AGAIN
            except PhaseStop as stop:
                st["status"] = "stopped"
                st["error"] = stop.reason
                state["stopped"] = {"step": step.name, "reason": stop.reason, "author_action": stop.author_action,
                                    "ts": utc_now()}
                save_state(phase, state)
                log_event(phase, "stop", step=step.name, reason=stop.reason, author_action=stop.author_action)
                return EXIT_FAILED
            except Exception as exc:  # noqa: BLE001
                st["attempts"] = st.get("attempts", 0) + 1
                st["status"] = "failed"
                st["error"] = f"{type(exc).__name__}: {exc}"[:2000]
                save_state(phase, state)
                log_event(phase, "step_failed", step=step.name, error=st["error"],
                          trace=traceback.format_exc()[-3000:])
                if st["attempts"] < step.max_attempts:
                    st["status"] = "pending"
                    save_state(phase, state)
                    progressed = True
                    continue
                return EXIT_FAILED
        if all(status(n) == "done" for n in names):
            state["completed"] = utc_now()
            save_state(phase, state)
            return EXIT_DONE
        if not progressed:
            save_state(phase, state)
            if waiting:
                return EXIT_WAITING
            failed = [n for n in names if status(n) in ("failed", "stopped")]
            return EXIT_FAILED if failed else EXIT_AGAIN


def _advance_batch(ctx: Context, step: Step) -> str:
    st = ctx.step_state
    if st["status"] in ("pending", "failed") and not st.get("chunks"):
        chunks = step.submit(ctx) if step.submit else []
        st["chunks"] = chunks
        st["status"] = "waiting_batch"
        st["submitted"] = utc_now()
        save_state(ctx.phase, ctx.state)
        log_event(ctx.phase, "batch_submitted", step=step.name, batches=[c.get("batch_id") for c in chunks])
    chunks = st.get("chunks") or []
    if chunks:
        status = step.poll(ctx, chunks) if step.poll else "ended"
        save_state(ctx.phase, ctx.state)
        if status != "ended":
            st["status"] = "waiting_batch"
            st["last_poll"] = utc_now()
            save_state(ctx.phase, ctx.state)
            return "waiting"
    if step.collect:
        result = step.collect(ctx, chunks)
        if isinstance(result, dict):
            st["result"] = result
    return "done"
