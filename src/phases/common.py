"""Steps shared by every phase: validation tests, memoria update and build, gate, manifest."""
from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from src import config
from src.io_safe import read_json, scratch_dir, tool_env, write_json, overwrite_in_place
from src.runner import Context

VOLATILE_KEYS = {"written", "run_id", "ts", "generated", "started", "finished", "submitted", "last_poll",
                 "completed", "runs"}


def results_dir(phase: int) -> Path:
    d = config.path("results", config.phase_tag(phase))
    d.mkdir(parents=True, exist_ok=True)
    return d


def run_pytest(phase: int, select: str | None, mode: str, timeout: int = 160) -> dict[str, dict]:
    """Run the phase's pytest suite in a subprocess (pytest cache disabled, temp files in scratch)."""
    work = scratch_dir(f"pytest-{config.phase_tag(phase)}")
    junit = work / "junit.xml"
    if junit.exists():
        junit.unlink()  # scratch, outside the project folder
    cmd = [sys.executable, "-B", "-m", "pytest", f"tests/{config.phase_tag(phase)}", "-p", "no:cacheprovider",
           "-q", "--junitxml", str(junit), "--basetemp", str(work / "tmp"), "-o", "console_output_style=classic"]
    if select:
        cmd += ["-k", select]
    env = tool_env()
    env["CAS_MODE"] = mode
    env["CAS_PROJECT_ROOT"] = str(config.project_root())
    res = subprocess.run(cmd, cwd=str(config.project_root()), env=env, capture_output=True, text=True,
                         timeout=timeout)
    if not junit.exists():
        raise RuntimeError(f"pytest produced no report: {res.stdout[-1500:]} {res.stderr[-1500:]}")
    out: dict[str, dict] = {}
    for tc in ET.parse(junit).getroot().iter("testcase"):
        name = tc.get("name", "")
        outcome, msg = "passed", ""
        for child in tc:
            if child.tag in ("failure", "error"):
                outcome, msg = "failed", (child.get("message") or child.text or "")[:600]
            elif child.tag == "skipped":
                outcome, msg = "skipped", (child.get("message") or "")[:300]
        out[name] = {"outcome": outcome, "message": msg, "file": tc.get("classname", "")}
    return out


def tests_step(phase: int, exclude: str = "memoria", gate_status=None):
    """Run the phase's validation tests (all but the memoria test) and record them in `tests.json`.

    When every test passes, `tests.json` carries the status the gate will take: `gate_status()` returns
    `degraded` for a quality target missed above its floor, otherwise `pass`. The memoria's gate table reads
    this status before the gate itself is written.
    """
    def _run(ctx: Context) -> dict:
        tests = run_pytest(phase, f"not {exclude}", ctx.mode)
        status = "pass" if tests and all(t["outcome"] == "passed" for t in tests.values()) else "fail"
        if status == "pass" and gate_status is not None:
            status = "degraded" if gate_status() == "degraded" else "pass"
        write_json(results_dir(phase) / "tests.json", {"status": status, "tests": tests})
        if status == "fail":
            failed = [k for k, v in tests.items() if v["outcome"] != "passed"]
            raise RuntimeError(f"validation tests failed: {failed}")
        return {"tests": len(tests), "status": status}

    return _run


def memoria_step(phase: int):
    def _run(ctx: Context) -> dict:
        from src.report import memoria

        done = memoria.update(phase)
        built = memoria.build()
        write_json(results_dir(phase) / "memoria_build.json", {"sections": done, **built})
        return {"sections": done, "pdf": built["pdf"]}

    return _run


def content_hash(p: Path) -> str:
    if not p.exists():
        return "missing"
    suf = p.suffix.lower()
    if suf == ".json":
        return config.sha256_text(config.canonical_json(_strip(read_json(p))))
    if suf in (".yaml", ".yml"):
        return config.sha256_text(config.canonical_json(_strip(config.load_yaml(str(p)))))
    if suf in (".md", ".txt", ".csv", ".j2", ".py"):
        return config.sha256_text(p.read_text(encoding="utf-8"))
    if suf == ".docx":
        import docx  # type: ignore

        return "docx:" + config.sha256_text("\n".join(x.text for x in docx.Document(str(p)).paragraphs))
    if suf == ".pptx":
        from pptx import Presentation  # type: ignore

        prs = Presentation(str(p))
        parts = []
        for sl in prs.slides:
            parts += [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame]
            parts.append(sl.notes_slide.notes_text_frame.text if sl.has_notes_slide else "")
        return "pptx:" + config.sha256_text("\n".join(parts))
    if suf == ".pdf":
        return "pdf:built" if p.read_bytes()[:5] == b"%PDF-" else "pdf:invalid"
    if suf == ".parquet":
        import pandas as pd  # type: ignore

        from src.data.prepare import content_hash_df

        return "table:" + content_hash_df(pd.read_parquet(p))
    return config.sha256_file(p)


def _strip(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in VOLATILE_KEYS}
    if isinstance(obj, list):
        return [_strip(x) for x in obj]
    return obj


def write_manifest(ctx: Context, inputs: list[str], outputs: list[str]) -> Path:
    from src import env as envmod

    m = {
        "run_id": ctx.run_id, "phase": ctx.phase, "mode": ctx.mode,
        "inputs": {p: content_hash(config.path(p)) for p in inputs},
        "outputs": {p: content_hash(config.path(p)) for p in outputs},
        "config_snapshot": {p.name: content_hash(p) for p in sorted(config.path("configs").glob("*.yaml"))},
        "environment": envmod.describe(),
    }
    p = config.path("results", "manifests", f"{ctx.run_id}.json")
    write_json(p, m)
    write_json(results_dir(ctx.phase) / "manifest_latest.json", {"manifest": p.name, **m})
    return p


SHARED_OUTPUTS = ("report/memoria/built/", "knowledge/CHANGELOG.md", "dashboard/", "src/dashboard/",
                  "report/analysis/exploratory", "report/analysis/generation_dominance.csv",
                  "report/analysis/tokens_by_config.csv", "report/analysis/report_facts.json", "report/figures/p10_",
                  "report/sections/", "report/final_report.", "presentation/", "README.md")


def _rewritten_later(phase: int, rel: str) -> bool:
    """A shared output (the memoria, the layer changelog that the revision loop extends, and the exploratory analysis,
    dashboard, report, presentation and README that Phase 11 rebuilds) is rewritten by a later phase and verified
    against the manifest of the latest phase that wrote it; while that later phase is in progress (state file present,
    gate missing), its own tests verify it."""
    if not rel.startswith(SHARED_OUTPUTS):
        return False
    for later in range(phase + 1, 12):
        m = read_json(config.path("results", config.phase_tag(later), "manifest_latest.json"), None)
        if m and rel in m.get("outputs", {}):
            return True
        if (later == 11 and config.path("results", "state", f"{config.phase_tag(later)}.json").exists()
                and not config.path("results", "gates", f"{config.phase_tag(later)}.json").exists()):
            return True
    return False


def verify_manifest(phase: int) -> list[str]:
    m = read_json(results_dir(phase) / "manifest_latest.json", None)
    if not m:
        return ["no manifest"]
    bad = []
    for rel, h in m["outputs"].items():
        if _rewritten_later(phase, rel):
            continue
        if content_hash(config.path(rel)) != h:
            bad.append(rel)
    return bad


def record_decisions(phase: int, lines: list[str]) -> None:
    write_json(results_dir(phase) / "decisions.json", {"phase": phase, "decisions": lines})
    head = ("# Decisions\n\nDecisions taken by the pipeline's pre-written rules, by phase. "
            "Generated from `results/phaseNN/decisions.json`.\n")
    parts = [head]
    for ph in range(0, 13):
        d = read_json(config.path("results", config.phase_tag(ph), "decisions.json"), None)
        if d and d.get("decisions"):
            parts.append(f"\n## Phase {ph}\n\n" + "".join(f"- {x}\n" for x in d["decisions"]))
    overwrite_in_place(config.path("docs", "decisions.md"), "".join(parts))
