"""Phase 0 - Setup.

Steps: folders and keys -> environment record -> configuration check -> dataset download and
verification -> tool check -> model resolution with pings and account limits -> Flex support check
-> caching probes (OpenAI Flex, OpenAI Batch, Anthropic Message Batches) -> cached shares ->
prices check -> validation tests -> memoria -> gate.
"""
from __future__ import annotations

import importlib.metadata as md
import random
import re
import shutil
import subprocess
from typing import Any

from src import config
from src.io_safe import ensure_dirs, read_json, write_json, write_new
from src.llm import (BadRequest, BudgetExceeded, InvalidOutput, ModelUnavailable, StopError, LLMRequest,
                     make_request)
from src.phases.common import (memoria_step, record_decisions, results_dir, run_pytest, tests_step,
                               write_manifest)
from src.runner import Context, PhaseStop, Step, StepPartial

PHASE = 0
GEN_ROLES = ["gen_small_gpt4", "gen_small_gpt5", "gen_small_gpt6", "gen_strong"]
ANTHROPIC_ROLES = ["utility", "bulk_label", "reviewer", "reviewer_secondary"]
FOLDERS = ["data/raw/customer-support-tickets", "data/interim", "data/processed", "data/human_ratings",
           "knowledge", "prompts", "configs", "src", "tests", "results/state", "results/logs", "results/cache",
           "results/gates", "results/manifests", "dashboard", "report/figures", "report/memoria/templates",
           "report/memoria/built/sections", "presentation", "docs", "vendor/wheels", "models"]
PING_SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}, "echo": {"type": "string"}},
               "required": ["ok", "echo"], "additionalProperties": False}
PROBE_SCHEMA = {"type": "object", "properties": {"item": {"type": "integer"}, "code": {"type": "string"}},
                "required": ["item", "code"], "additionalProperties": False}
PROBE_ROWS = 88
PROBE_ITEMS = [7, 42, 77]

AUTHOR_ACTIONS = {
    ("missing_key", "openai"): "Write a valid OPENAI_API_KEY in .env at the project root.",
    ("missing_key", "anthropic"): "Write a valid ANTHROPIC_API_KEY in .env at the project root.",
    ("credit", "openai"): "Load prepaid credit on the OpenAI API account (USD 20, no automatic recharge).",
    ("credit", "anthropic"): "Claim the Ultra plan's monthly API credit in the Claude Console for the organisation of the API key.",
    ("verification", "openai"): "Complete the organisation verification in the OpenAI platform settings.",
}


def _stop(exc: StopError) -> PhaseStop:
    action = AUTHOR_ACTIONS.get((exc.code, exc.provider), f"Fix the {exc.provider} account ({exc.code}).")
    return PhaseStop(f"{exc.provider}: {exc.code}", action)


# ------------------------------------------------------------------------------------------
# Local steps
# ------------------------------------------------------------------------------------------


def step_folders(ctx: Context) -> dict:
    ensure_dirs(FOLDERS)
    if not config.path(".env.example").exists():
        write_new(config.path(".env.example"),
                  "# Copy to .env and fill in. .env is never committed or shared.\n"
                  "OPENAI_API_KEY=\nANTHROPIC_API_KEY=\nGITHUB_REPO=owner/name\nGITHUB_TOKEN=\n")
    config.load_env()
    if ctx.mode == "live":
        for var, prov in (("OPENAI_API_KEY", "openai"), ("ANTHROPIC_API_KEY", "anthropic")):
            if not config.env_present(var):
                raise PhaseStop(f"{var} missing", AUTHOR_ACTIONS[("missing_key", prov)])
    return {"folders": len(FOLDERS)}


def _req_names() -> list[str]:
    names = []
    for line in config.path("requirements.in").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            names.append(re.split(r"[<>=!~ ]", line)[0])
    return names


def step_environment(ctx: Context) -> dict:
    from src import env as envmod

    versions = {}
    for n in _req_names():
        try:
            versions[n] = md.version(n)
        except md.PackageNotFoundError:
            versions[n] = None
    data = {**envmod.describe(), "packages": versions}
    write_json(results_dir(PHASE) / "environment.json", data)
    missing = [k for k, v in versions.items() if v is None]
    if missing:
        raise RuntimeError(f"packages missing from the environment: {missing}")
    return {"packages": len(versions)}


REQUIRED_KEYS = {
    "models.yaml": ["roles", "models"],
    "prices.yaml": ["models", "sources"],
    "experiments.yaml": ["seeds", "budget", "llm", "run", "gates"],
    "situations.yaml": ["situations", "other_department_queues", "urgent_rule"],
    "cost_model.yaml": ["review_minutes", "correction_minutes", "hourly_rate_chf"],
}


def step_configs(ctx: Context) -> dict:
    problems = []
    for name, keys in REQUIRED_KEYS.items():
        cfg = config.load_yaml(name)
        problems += [f"{name}: {k}" for k in keys if k not in cfg]
    if problems:
        raise RuntimeError(f"configuration keys missing: {problems}")
    return {"configs": len(REQUIRED_KEYS)}


def step_download(ctx: Context) -> dict:
    from src.data.download import download, verify

    status = verify() if ctx.mode == "replay" else download()
    write_json(results_dir(PHASE) / "download.json", status)
    bad = [k for k, v in status.items() if not v["sha256_ok"]]
    if bad:
        raise RuntimeError(f"raw files invalid: {bad}")
    return {"files": len(status)}


def _tool_version(cmd: list[str]) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        out = (r.stdout or r.stderr).strip().splitlines()
        return out[0][:120] if out else "available"
    except Exception:  # noqa: BLE001
        return None


def step_tools(ctx: Context) -> dict:
    tools = {"pandoc": _tool_version(["pandoc", "--version"]),
             "libreoffice": _tool_version(["soffice", "--version"]),
             "graphviz": _tool_version(["dot", "-V"])}
    tools["diagrams"] = "graphviz" if tools["graphviz"] else "matplotlib"
    write_json(results_dir(PHASE) / "tools.json", tools)
    _merge_generated("models.yaml", {"tools": tools})
    if not tools["pandoc"]:
        raise RuntimeError("pandoc is required for the memoria")
    return tools


def _generated(name: str) -> dict:
    import yaml  # type: ignore

    text = config.path("configs", name).read_text(encoding="utf-8")
    if config.GENERATED_MARKER not in text:
        return {}
    return yaml.safe_load(text.split(config.GENERATED_MARKER, 1)[1]) or {}


def _merge_generated(name: str, updates: dict) -> None:
    data = _generated(name)
    data.update(updates)
    config.write_generated_block(name, data)


# ------------------------------------------------------------------------------------------
# Model resolution, limits and Flex support
# ------------------------------------------------------------------------------------------


def _ping_request(role: str, model: str, models: dict, bare: bool = False, processing: str = "standard",
                  sample_index: int = 0, word: str = "ping") -> LLMRequest:
    """The availability ping asks for the word "ping"; the Flex check asks for "flex", so that its
    cache key differs from the standard ping and the Flex call is always a real request."""
    from src.prompts import render

    system, user = render("ping_v1", word=word)
    max_out = 512 if model.startswith("claude") else 256
    req = make_request(role, "ping_v1", system, user, schema=PING_SCHEMA, schema_name="ping",
                       effort=None if bare else "minimum", max_output_tokens=max_out, processing=processing,
                       model=model, models=models, sample_index=sample_index,
                       template_ref={"template": "ping_v1", "vars": {"word": word}})
    if bare:
        req.params = {"max_output_tokens": max_out}
    return req


def _ping(ctx: Context, role: str, model: str, models: dict) -> dict:
    """One minimal structured call; returns availability, snapshot, headers and notes."""
    notes = []
    for attempt in ("normal", "repeat", "bare"):
        req = _ping_request(role, model, models, bare=(attempt == "bare"),
                            sample_index=1 if attempt == "repeat" else 0)
        try:
            res = ctx.client.call(req)
        except StopError as exc:
            raise _stop(exc) from exc
        except BudgetExceeded as exc:
            raise PhaseStop(str(exc), "Raise the budget cap in configs/experiments.yaml or add credit.") from exc
        except ModelUnavailable as exc:
            return {"available": False, "reason": str(exc)[:300]}
        except InvalidOutput as exc:
            notes.append(f"{attempt}: invalid output ({str(exc)[:120]})")
            continue
        except BadRequest as exc:
            notes.append(f"{attempt}: request rejected ({str(exc)[:200]})")
            if attempt == "bare":
                return {"available": False, "reason": "; ".join(notes)}
            continue
        ok = bool(res.parsed and res.parsed.get("ok") is True and res.parsed.get("echo", "").strip().lower() == "ping")
        if not ok:
            notes.append(f"{attempt}: unexpected content")
            continue
        snapshot = res.model_returned if res.model_returned.startswith(model) else model
        return {"available": True, "snapshot": snapshot, "model_returned": res.model_returned,
                "headers": res.headers, "params": req.params, "attempt": attempt, "notes": notes,
                "cost_usd": res.cost_usd, "key": res.key}
    return {"available": False, "reason": "; ".join(notes)}


def _limits(provider: str, headers: dict) -> dict:
    def num(*keys):
        for k in keys:
            if k in headers:
                try:
                    return int(float(str(headers[k]).split(",")[0]))
                except ValueError:
                    return None
        return None

    if provider == "openai":
        return {"requests_per_minute": num("x-ratelimit-limit-requests"),
                "tokens_per_minute": num("x-ratelimit-limit-tokens")}
    return {"requests_per_minute": num("anthropic-ratelimit-requests-limit"),
            "tokens_per_minute": num("anthropic-ratelimit-tokens-limit"),
            "input_tokens_per_minute": num("anthropic-ratelimit-input-tokens-limit"),
            "output_tokens_per_minute": num("anthropic-ratelimit-output-tokens-limit")}


def step_resolve(ctx: Context) -> dict:
    models = config.models_cfg()
    # available models are kept from the checkpoint; unavailable ones are pinged again on resume
    pings: dict[str, dict] = {m: p for m, p in (ctx.get_checkpoint({}) or {}).items() if p.get("available")}
    resolved: dict[str, dict] = {}
    decisions: list[str] = []
    assigned: set[str] = set()

    def ping_once(role: str, model: str) -> dict:
        if model not in pings:
            if ctx.time_left() < 25:
                ctx.checkpoint(pings)
                raise StepPartial()
            pings[model] = _ping(ctx, role, model, models)
            ctx.checkpoint(pings)
        return pings[model]

    for role in GEN_ROLES:
        spec = models["roles"][role]
        chosen = None
        for i, cand in enumerate(spec["candidates"]):
            if cand in assigned:
                decisions.append(f"{role}: {cand} skipped (already assigned to another generation role)")
                continue
            p = ping_once(role, cand)
            if p["available"]:
                chosen = cand
                if i > 0:
                    decisions.append(f"{role}: substituted {spec['candidates'][0]} -> {cand} (fallback in table order)")
                break
            decisions.append(f"{role}: {cand} unavailable ({p.get('reason', '')[:160]})")
        if chosen:
            assigned.add(chosen)
            resolved[role] = {"model": chosen, "snapshot": pings[chosen]["snapshot"], "provider": "openai"}
        else:
            decisions.append(f"{role}: no distinct model available; its D/A configuration pair is dropped")
    for role in ANTHROPIC_ROLES:
        spec = models["roles"][role]
        avail = []
        for cand in spec["candidates"]:
            p = ping_once(role, cand)
            if p["available"]:
                avail.append(cand)
            else:
                decisions.append(f"{role}: {cand} unavailable ({p.get('reason', '')[:160]})")
        if avail:
            resolved[role] = {"model": avail[0], "snapshot": pings[avail[0]]["snapshot"], "provider": "anthropic",
                              "available": avail}
            if avail[0] != spec["candidates"][0]:
                decisions.append(f"{role}: substituted {spec['candidates'][0]} -> {avail[0]}")
        else:
            raise PhaseStop(f"no Anthropic model available for role {role}",
                            "Check the Anthropic API key and its access to the Claude models in the Claude Console.")
    n_small = sum(1 for r in ("gen_small_gpt4", "gen_small_gpt5", "gen_small_gpt6") if r in resolved)
    if "gen_strong" not in resolved or n_small < 2:
        raise PhaseStop("not enough OpenAI generation models available (need the strong model and two small models)",
                        "Check the OpenAI API key's access to the GPT models (and organisation verification).")
    limits = {}
    for model, p in pings.items():
        if p.get("available"):
            limits[model] = _limits("openai" if model.startswith("gpt") else "anthropic", p.get("headers") or {})
    resolved["classification"] = {"provider": "openai", "model": "per configuration",
                                  "snapshot": "per configuration"}
    out = {"resolved": resolved, "pings": {m: {k: v for k, v in p.items() if k != "headers"} for m, p in pings.items()},
           "limits": limits, "decisions": decisions}
    write_json(results_dir(PHASE) / "resolved_models.json", out)
    _merge_generated("models.yaml", {"resolved": resolved, "limits": limits})
    record_decisions(PHASE, decisions or ["every role resolved to its default model"])
    return {"resolved": {r: v["snapshot"] for r, v in resolved.items()}, "decisions": len(decisions)}


def step_flex_check(ctx: Context) -> dict:
    models = config.models_cfg()
    resolved = models["resolved"]
    done: dict[str, Any] = ctx.get_checkpoint({}) or {}
    for role in GEN_ROLES:
        if role not in resolved:
            continue
        snap = resolved[role]["snapshot"]
        if snap in done:
            continue
        if ctx.time_left() < 45:
            ctx.checkpoint(done)
            raise StepPartial()
        req = _ping_request(role, snap, models, processing="flex", word="flex")
        try:
            res = ctx.client.call(req)
            done[snap] = {"flex": res.processing == "flex", "latency_ms": res.latency_ms, "key": res.key}
        except StopError as exc:
            raise _stop(exc) from exc
        except (BadRequest, ModelUnavailable, InvalidOutput) as exc:
            done[snap] = {"flex": False, "reason": str(exc)[:200]}
        ctx.checkpoint(done)
    write_json(results_dir(PHASE) / "flex_support.json", done)
    _merge_generated("models.yaml", {"flex_supported": {m: bool(v["flex"]) for m, v in done.items()}})
    return {m: v["flex"] for m, v in done.items()}


# ------------------------------------------------------------------------------------------
# Caching probes
# ------------------------------------------------------------------------------------------


def probe_table() -> str:
    rng = random.Random(config.GLOBAL_SEED)
    colours = ["teal", "amber", "graphite", "ivory", "crimson", "olive", "navy", "silver", "coral", "slate"]
    rows = []
    for i in range(1, PROBE_ROWS + 1):
        code = (f"{chr(65 + rng.randrange(26))}{chr(65 + rng.randrange(26))}-{rng.randrange(1000, 9999)}-"
                f"{chr(65 + rng.randrange(26))}")
        rows.append(f"| {i:04d} | {code} | {colours[rng.randrange(10)]} | {rng.randrange(50, 999) / 100:.2f} kg | "
                    f"{rng.randrange(2015, 2027)} |")
    return "| item | code | colour | weight | year |\n|---|---|---|---|---|\n" + "\n".join(rows)


def probe_requests(role: str, model: str, processing: str) -> list[LLMRequest]:
    from src.prompts import render

    models = config.models_cfg()
    table = probe_table()
    reqs = []
    for item in PROBE_ITEMS:
        system, user = render("caching_probe_v1", table=table, item=item)
        reqs.append(make_request(role, "caching_probe_v1", system, user, schema=PROBE_SCHEMA, schema_name="probe",
                                 effort="minimum", max_output_tokens=256, processing=processing, model=model,
                                 models=models, custom_id=f"probe-{processing}-{item}",
                                 template_ref={"template": "caching_probe_v1", "vars": {"table": "probe_table()",
                                                                                         "item": item}}))
    return reqs


def _shares(results: list) -> dict:
    ins = [r.usage.input for r in results]
    cached = [r.usage.cached for r in results]
    rep_in, rep_cached = sum(ins[1:]), sum(cached[1:])
    return {"requests": len(results), "input_tokens": ins, "cached_tokens": cached,
            "cache_write_tokens": [r.usage.cache_write for r in results],
            "cached_share_all": round(sum(cached) / sum(ins), 4) if sum(ins) else 0.0,
            "cached_share_repeat": round(rep_cached / rep_in, 4) if rep_in else 0.0}


def _flex_model() -> tuple[str, str] | None:
    models = config.models_cfg()
    flex = models.get("flex_supported") or {}
    for role in ("gen_small_gpt6", "gen_strong", "gen_small_gpt5", "gen_small_gpt4"):
        r = (models.get("resolved") or {}).get(role)
        if r and flex.get(r["snapshot"]):
            return role, r["snapshot"]
    return None


def step_probe_flex(ctx: Context) -> dict:
    fm = _flex_model()
    if not fm:
        out = {"mode": "openai_flex", "used": False, "reason": "no resolved model supports Flex"}
        write_json(results_dir(PHASE) / "probe_openai_flex.json", out)
        return out
    role, model = fm
    results = []
    for req in probe_requests(role, model, "flex"):
        if ctx.time_left() < 40:
            raise StepPartial()
        try:
            results.append(ctx.client.call(req))
        except StopError as exc:
            raise _stop(exc) from exc
    out = {"mode": "openai_flex", "used": True, "model": model, **_shares(results)}
    write_json(results_dir(PHASE) / "probe_openai_flex.json", out)
    return {"cached_share_repeat": out["cached_share_repeat"]}


def _batch_target(kind: str) -> tuple[str, str]:
    models = config.models_cfg()
    res = models["resolved"]
    if kind == "openai":
        for role in ("gen_small_gpt4", "gen_small_gpt5", "gen_small_gpt6"):
            if role in res:
                return role, res[role]["snapshot"]
    return "bulk_label", res["bulk_label"]["snapshot"]


def batch_probe_step(kind: str) -> Step:
    name = f"probe_{kind}_batch"

    def reqs() -> list[LLMRequest]:
        role, model = _batch_target(kind)
        return probe_requests(role, model, "batch")

    def submit(ctx: Context) -> list[dict]:
        try:
            return ctx.client.batch_submit(reqs(), chunk_size=len(PROBE_ITEMS))
        except StopError as exc:
            raise _stop(exc) from exc

    def poll(ctx: Context, chunks: list[dict]) -> str:
        return ctx.client.batch_poll(chunks, reqs())

    def collect(ctx: Context, chunks: list[dict]) -> dict:
        rs = reqs()
        got = ctx.client.batch_collect(chunks, rs)
        results = []
        for r in rs:
            v = got.get(r.cid())
            if v is None or isinstance(v, Exception):
                raise RuntimeError(f"batch probe {kind}: request {r.cid()} failed: {v}")
            results.append(v)
        out = {"mode": f"{kind}_batch", "used": True, "model": rs[0].model,
               "batch_ids": [c["batch_id"] for c in chunks], **_shares(results)}
        write_json(results_dir(PHASE) / f"probe_{kind}_batch.json", out)
        return {"cached_share_repeat": out["cached_share_repeat"]}

    return Step(name, kind="batch_llm", submit=submit, poll=poll, collect=collect, after=["flex_check"])


def step_probe_record(ctx: Context) -> dict:
    shares = {}
    detail = {}
    for mode, f in (("openai_flex", "probe_openai_flex.json"), ("openai_batch", "probe_openai_batch.json"),
                    ("anthropic_batch", "probe_anthropic_batch.json")):
        d = read_json(results_dir(PHASE) / f, None)
        if d is None:
            raise RuntimeError(f"probe result missing: {f}")
        detail[mode] = d
        if d.get("used"):
            shares[mode] = d["cached_share_repeat"]
    write_json(results_dir(PHASE) / "caching_probe.json", detail)
    _merge_generated("prices.yaml", {"cached_share": shares})
    return shares


def step_prices(ctx: Context) -> dict:
    prices = config.prices_cfg()["models"]
    resolved = config.models_cfg()["resolved"]
    missing = []
    checked = {}
    for role, r in resolved.items():
        if r.get("snapshot") == "per configuration":
            continue
        models = [r["model"]] + [m for m in r.get("available", []) if m != r["model"]]
        for m in models:
            e = prices.get(m)
            ok = bool(e and all(k in e for k in ("input", "cached_input", "output", "source", "date"))
                      and e.get("verified", False))
            checked[m] = ok
            if not ok:
                missing.append(m)
    write_json(results_dir(PHASE) / "prices_check.json", {"checked": checked, "missing": sorted(set(missing))})
    if missing:
        raise PhaseStop(f"price entries missing or unverified: {sorted(set(missing))}",
                        "Add the official prices (with source URL and date) for these models to configs/prices.yaml.")
    return {"models": len(checked)}


# ------------------------------------------------------------------------------------------
# Gate
# ------------------------------------------------------------------------------------------

OUTPUTS = ["configs/models.yaml", "configs/prices.yaml", "results/phase00/environment.json",
           "results/phase00/download.json", "results/phase00/tools.json", "results/phase00/resolved_models.json",
           "results/phase00/flex_support.json", "results/phase00/caching_probe.json",
           "results/phase00/prices_check.json", "report/memoria/built/memoria.md",
           "report/memoria/built/CAS_project_memoria.docx", "report/memoria/built/CAS_project_memoria.pdf",
           "results/gates/phase00.json"]
INPUTS = ["requirements.txt", "configs/experiments.yaml", "configs/situations.yaml", "configs/cost_model.yaml",
          "data/raw/customer-support-tickets/SOURCE.md", "prompts/ping_v1.md", "prompts/caching_probe_v1.md"]


def step_gate(ctx: Context) -> dict:
    from src.guards import write_gate

    base = read_json(results_dir(PHASE) / "tests.json", {}) or {}
    mem = run_pytest(PHASE, "memoria", ctx.mode)
    tests = {**(base.get("tests") or {}), **mem}
    ok = tests and all(t["outcome"] == "passed" for t in tests.values())
    probe = read_json(results_dir(PHASE) / "caching_probe.json", {}) or {}
    from src.report.memoria import spend_by_provider

    measured = {"cached_share": {m: d.get("cached_share_repeat") for m, d in probe.items() if d.get("used")},
                "spend_usd": spend_by_provider(),
                "resolved": {r: v["snapshot"] for r, v in (config.models_cfg().get("resolved") or {}).items()}}
    g = write_gate(PHASE, "pass" if ok else "fail", tests, measured=measured, run_id=ctx.run_id)
    write_manifest(ctx, INPUTS, OUTPUTS)
    write_json(results_dir(PHASE) / "summary.json", {"gate": g["status"], **measured,
                                                      "tests": {k: v["outcome"] for k, v in tests.items()}})
    if not ok:
        raise RuntimeError(f"gate failed: {[k for k, v in tests.items() if v['outcome'] != 'passed']}")
    return {"status": g["status"], "tests": len(tests)}


def steps() -> list[Step]:
    return [
        Step("folders", run=step_folders),
        Step("environment", run=step_environment),
        Step("configs", run=step_configs),
        Step("download", run=step_download),
        Step("tools", run=step_tools),
        Step("resolve_models", kind="sync_llm", run=step_resolve, max_attempts=3),
        Step("flex_check", kind="sync_llm", run=step_flex_check, max_attempts=3),
        Step("probe_openai_flex", kind="sync_llm", run=step_probe_flex, after=["flex_check"], max_attempts=3),
        batch_probe_step("openai"),
        batch_probe_step("anthropic"),
        Step("probe_record", run=step_probe_record,
             after=["probe_openai_flex", "probe_openai_batch", "probe_anthropic_batch"]),
        Step("prices_check", run=step_prices),
        Step("tests", run=tests_step(PHASE)),
        Step("memoria", run=memoria_step(PHASE)),
        Step("gate", run=step_gate),
    ]
