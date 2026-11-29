"""Batch tasks: a set of model requests run through the provider batch APIs as resumable steps.

`batch_task(name, build, ...)` returns two `batch_llm` steps:

* `name` submits every request built by `build(ctx, attempt=0)` in chunks (one chunk per provider
  call, the chunk list saved in the state after each submission, so a time limit never causes a
  re-submission), then polls and collects;
* `name_retry` re-asks, with the next `sample_index` and a larger output cap (four times the first
  cap, at least 1,024 tokens, so that an answer cut at the output limit has room), the items whose
  first answer failed (invalid or truncated output, or a failed batch entry). With nothing to retry
  it completes without any request.

Results are stored per item in `results/phaseNN/work/<name>.json` as
`{item_id: {"ok": bool, "parsed": ..., "error": str}}`; `load_results(phase, name)` merges both
attempts.
"""
from __future__ import annotations

from typing import Callable

from src import config
from src.io_safe import read_json, write_json
from src.llm import BudgetExceeded, LLMRequest, LLMResult, StopError
from src.runner import Context, PhaseStop, Step, StepPartial, save_state

MIN_SECONDS_PER_SUBMIT = 35
RETRY_CAP_FACTOR = 4
RETRY_CAP_MIN = 1024

AUTHOR_ACTIONS = {
    ("missing_key", "openai"): "Write a valid OPENAI_API_KEY in .env at the project root.",
    ("missing_key", "anthropic"): "Write a valid ANTHROPIC_API_KEY in .env at the project root.",
    ("credit", "openai"): "Load prepaid credit on the OpenAI API account (no automatic recharge).",
    ("credit", "anthropic"): "Claim the Ultra plan's monthly API credit in the Claude Console for the organisation of the API key.",
    ("verification", "openai"): "Complete the organisation verification in the OpenAI platform settings.",
}

Build = Callable[[Context, int], list[tuple[str, LLMRequest]]]


def work_dir(phase: int):
    d = config.path("results", config.phase_tag(phase), "work")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _stop(exc: Exception) -> PhaseStop:
    if isinstance(exc, StopError):
        action = AUTHOR_ACTIONS.get((exc.code, exc.provider), f"Fix the {exc.provider} account ({exc.code}).")
        return PhaseStop(f"{exc.provider}: {exc.code}", action)
    return PhaseStop(f"budget guard: {exc}",
                     "Raise the budget cap in configs/experiments.yaml or top up the provider credit.")


def _chunk_size(exp: dict | None = None) -> int:
    exp = exp or config.experiments_cfg()
    return int((exp.get("llm") or {}).get("batch_max_requests", 2000))


def results_path(phase: int, name: str):
    return work_dir(phase) / f"{name}.json"


def load_results(phase: int, name: str) -> dict:
    first = read_json(results_path(phase, name), {}) or {}
    retry = read_json(results_path(phase, f"{name}_retry"), {}) or {}
    out = dict(first)
    for k, v in retry.items():
        if v.get("ok") or k not in out:
            out[k] = v
    return out


def _make_step(phase: int, step_name: str, base_name: str, build: Build, attempt: int, after: list[str] | None,
               chunk_size: int | None) -> Step:
    def items(ctx: Context) -> list[tuple[str, LLMRequest]]:
        if attempt == 0:
            return build(ctx, 0)
        first = read_json(results_path(phase, base_name), {}) or {}
        failed = {k for k, v in first.items() if not v.get("ok")}
        out = []
        for k, r in build(ctx, attempt):
            if k in failed:
                cap = int(r.params.get("max_output_tokens", 1024))
                r.params["max_output_tokens"] = max(RETRY_CAP_FACTOR * cap, RETRY_CAP_MIN)
                out.append((k, r))
        return out

    def submit(ctx: Context) -> list[dict]:
        its = items(ctx)
        reqs = sorted((r for _, r in its), key=lambda r: r.cid())
        todo = [r for r in reqs if not ctx.client.cache.get(r.cache_key())]
        size = chunk_size or _chunk_size()
        parts = [todo[i:i + size] for i in range(0, len(todo), size)]
        st = ctx.step_state
        done = st.setdefault("partial_chunks", [])
        done_idx = {c["part"] for c in done}
        for k, part in enumerate(parts):
            if k in done_idx:
                continue
            if done and ctx.time_left() < MIN_SECONDS_PER_SUBMIT:
                save_state(ctx.phase, ctx.state)
                raise StepPartial()
            try:
                sub = ctx.client.batch_submit(part, chunk_size=len(part))
            except (StopError, BudgetExceeded) as exc:
                raise _stop(exc) from exc
            for c in sub:
                c["part"] = k
            done.extend(sub)
            save_state(ctx.phase, ctx.state)
        chunks = list(done)
        st.pop("partial_chunks", None)
        return chunks

    def poll(ctx: Context, chunks: list[dict]) -> str:
        return ctx.client.batch_poll(chunks, [r for _, r in items(ctx)])

    def collect(ctx: Context, chunks: list[dict]) -> dict:
        its = items(ctx)
        reqs = [r for _, r in its]
        got = ctx.client.batch_collect(chunks, reqs)
        res = {}
        for iid, r in its:
            v = got.get(r.cid())
            if isinstance(v, LLMResult):
                res[iid] = {"ok": True, "parsed": v.parsed}
            else:
                res[iid] = {"ok": False, "error": (str(v) if v is not None else "missing result")[:300]}
        write_json(results_path(phase, step_name), res)
        return {"items": len(res), "ok": sum(1 for v in res.values() if v["ok"]),
                "failed": sum(1 for v in res.values() if not v["ok"])}

    return Step(step_name, kind="batch_llm", submit=submit, poll=poll, collect=collect, after=after)


def batch_task(phase: int, name: str, build: Build, after: list[str] | None, chunk_size: int | None = None) -> list[Step]:
    return [_make_step(phase, name, name, build, 0, after, chunk_size),
            _make_step(phase, f"{name}_retry", name, build, 1, [name], chunk_size)]
