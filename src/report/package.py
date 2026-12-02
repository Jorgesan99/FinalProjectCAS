"""Reproducibility package of Phase 10: README run-time and cost table, the end-to-end replay check in a clean copy,
the shareable zip and the deliverables checklist.

* **Replay check.** A clean copy of the shareable package (the zip members, without `.env`, keys or git history), with
  the raw data as the download script re-creates them, is made in `_replay/<attempt>/`. With the keys removed from the
  environment and the git database in the scratch directory, `validate <phase> --mode replay` runs there for Phases
  0-9 (each phase's tests recompute its outputs from the response cache and its inputs, and its outputs are compared
  with the content hashes of its manifest), then the Phase 10 test suite (exploratory analysis, report, presentation).
  The check counts the content hashes reproduced and the provider requests of the copy (calls that were not cache hits).
* **Zip.** `CAS-final-project.zip` holds the project without `.env`, `.git/`, `_to_delete/`, `_replay/`, the
  wheelhouse and the raw data (re-created by the download script), with the history bundle `vcs/repo.bundle`; it is
  written in resumable chunks.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from src import config
from src.io_safe import read_json, read_jsonl

REPLAY_EXTRA = ["data/raw"]  # re-created by the download script in a fresh copy of the package
REPLAY_SKIP = ("vcs/",)      # the history bundle is not needed to verify the results
PHASE10_COMPARED = ["report/analysis/exploratory.json", "report/analysis/exploratory_contrasts.csv",
                    "report/analysis/generation_dominance.csv", "report/analysis/tokens_by_config.csv",
                    "report/analysis/exploratory_statements.json", "results/phase10/figures.json",
                    "report/final_report.md", "presentation/deck.pptx", "results/results.sqlite (p10 tables)",
                    "dashboard/static_dashboard.html"]
P10_GROUPS = {"10a": "exploratory or labels or report_numbers or references",
              "10b": "dashboard or report_sections or presentation"}
REPLAY_STEPS = list(range(0, 10)) + list(P10_GROUPS)
PHASE11_COMPARED = ["results/phase11 experiment outputs (stats, metrics, p11 tables)", "report/analysis/exploratory.json",
                    "report/analysis/exploratory_contrasts.csv", "results/results.sqlite (p10 and p11 tables)",
                    "dashboard/static_dashboard.html", "report/final_report.md", "presentation/deck.pptx",
                    "presentation/question_bank.md"]
P11_GROUPS = {"11a": "addendum or same_block or frozen or gpt41 or completeness or review_schema or endpoint or rubric or "
                     "consistency or stats or adherence or reconciliation or sqlite or test_lock",
              "11b": "exploratory or wording or dashboard or report or presentation or generation_cost"}
GROUPS = {**{k: (10, v) for k, v in P10_GROUPS.items()}, **{k: (11, v) for k, v in P11_GROUPS.items()}}


def replay_steps(phase: int) -> list:
    """Phases validated in the clean copy, then the test groups of the phase that runs the check."""
    groups = P10_GROUPS if phase == 10 else P11_GROUPS
    return list(range(0, phase)) + list(groups)


def PK() -> dict:
    return config.experiments_cfg()["package"]


def in_replay_copy() -> bool:
    return os.environ.get("CAS_REPLAY_CHECK") == "1"


# ------------------------------------------------------------------------------------------
# Replay check
# ------------------------------------------------------------------------------------------


def replay_root(attempt: str) -> Path:
    return config.path(PK()["replay_dir"], attempt)


def prepare_copy(attempt: str) -> dict:
    """A clean copy of the shareable package (the zip members) plus the raw data, without keys or git history."""
    root = replay_root(attempt)
    if root.exists():
        raise RuntimeError(f"{root} already exists; a new attempt id is needed")
    root.mkdir(parents=True)
    n = 0
    for rel in zip_members():
        if rel.startswith(REPLAY_SKIP):
            continue
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(config.path(rel), dst)
        n += 1
    for item in REPLAY_EXTRA:
        shutil.copytree(config.path(item), root / item, dirs_exist_ok=True)
    return {"root": str(root.relative_to(config.project_root())), "files": n}


def replay_env(attempt: str) -> dict:
    env = dict(os.environ)
    for v in list(config.SECRET_ENV_VARS) + ["GITHUB_REPO", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GITHUB_TOKEN"]:
        env.pop(v, None)
    scratch = config.scratch_root() / f"replay-{attempt}"
    scratch.mkdir(parents=True, exist_ok=True)
    env.update({"CAS_PROJECT_ROOT": str(replay_root(attempt)), "CAS_REPLAY_CHECK": "1", "CAS_SCRATCH": str(scratch),
                "CAS_GIT_DIR": str(scratch / "git"), "CAS_MODE": "replay", "PYTHONDONTWRITEBYTECODE": "1"})
    return env


def calls_count(attempt: str) -> tuple[int, int]:
    rows = read_jsonl(replay_root(attempt) / "results" / "logs" / "calls.jsonl")
    return len(rows), sum(1 for r in rows if not r.get("cache_hit"))


def validate_copy(attempt: str, phase, seconds: float) -> dict:
    """`validate <phase> --mode replay` in the clean copy; for Phase 10, its test suite in two groups (without the
    checks that need the finished package)."""
    root = replay_root(attempt)
    t0 = time.time()
    if phase in GROUPS:
        ph, sel = GROUPS[phase]
        cmd = [sys.executable, "-B", "-m", "pytest", f"tests/{config.phase_tag(ph)}", "-p", "no:cacheprovider", "-q", "-k", sel,
               "--basetemp", str(config.scratch_root() / f"replay-{attempt}" / "pytest")]
    else:
        cmd = [sys.executable, "-B", "-m", "src.cli", "validate", str(phase), "--mode", "replay"]
    out = {"phase": phase, "seconds": 0.0}
    try:
        res = subprocess.run(cmd, cwd=str(root), env=replay_env(attempt), capture_output=True, text=True, timeout=seconds)
    except subprocess.TimeoutExpired:
        out.update({"ok": False, "exit": None, "error": f"timeout after {seconds:.0f} s", "seconds": round(time.time() - t0, 1)})
        return out
    out.update({"exit": res.returncode, "seconds": round(time.time() - t0, 1)})
    if phase in GROUPS:
        out.update({"ok": res.returncode == 0, "tail": (res.stdout[-700:] + res.stderr[-300:])})
    else:
        try:
            j = json.loads(res.stdout[res.stdout.index("{"):])
            out.update({"ok": bool(j["ok"]), "tests": j["tests"], "failed": j["failed"], "manifest_mismatch": j["manifest_mismatch"]})
        except Exception:  # noqa: BLE001
            out.update({"ok": False, "error": (res.stdout[-600:] + res.stderr[-600:])})
    return out


def compare(attempt: str, results: list[dict], calls_before: int, rewritten: set[str]) -> dict:
    """Content hashes verified in the copy: every output of the manifests of Phases 0-9 (a phase's validation recomputes
    its outputs from the cache and the inputs and compares them with its manifest; an output that Phase 10 rewrites is
    verified by the Phase 10 tests instead), and the Phase 10 outputs written before the check (its tests recompute them)."""
    total = mism = 0
    rows = []
    for r in results:
        if r["phase"] in GROUPS:
            k = (len(PHASE10_COMPARED) // len(P10_GROUPS)) if r["phase"] in P10_GROUPS else (len(PHASE11_COMPARED) // len(P11_GROUPS))
            total += k
            if not r.get("ok"):
                mism += k
                rows.append({"phase": r["phase"], "tail": (r.get("tail") or r.get("error") or "")[-400:]})
            continue
        m = read_json(config.path("results", config.phase_tag(r["phase"]), "manifest_latest.json"), {}) or {}
        outs = [o for o in (m.get("outputs") or {}) if o not in rewritten]
        bad = [o for o in (r.get("manifest_mismatch") or []) if o not in rewritten]
        failed = r.get("failed") or []
        if not r.get("ok") and not failed and not r.get("manifest_mismatch"):
            bad = outs  # the validation did not run to the end
        elif failed:
            bad = outs
        total += len(outs)
        mism += len(set(bad))
        if bad:
            rows.append({"phase": r["phase"], "failed": failed, "manifest_mismatch": bad, "error": (r.get("error") or "")[:300]})
    new = read_jsonl(replay_root(attempt) / "results" / "logs" / "calls.jsonl")[calls_before:]  # calls made by the check
    req = sum(1 for c in new if not c.get("cache_hit"))
    return {"attempt": attempt, "hashes": total, "reproduced": total - mism, "share": ((total - mism) / total) if total else 0.0,
            "phases": [{k: r.get(k) for k in ("phase", "ok", "tests", "seconds", "manifest_mismatch")} for r in results],
            "mismatches": rows, "provider_requests": req, "calls_logged": len(new),
            "keys_in_environment": [v for v in config.SECRET_ENV_VARS if v in replay_env(attempt)]}


# ------------------------------------------------------------------------------------------
# README: run time and cost of a live run
# ------------------------------------------------------------------------------------------


def _ts(s: str) -> dt.datetime:
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


def run_times() -> dict:
    """Wall-clock hours per phase: the sum over its runs of the span between the first and the last step event."""
    spans: dict[str, list] = {}
    for r in read_jsonl(config.path("results", "logs", "runner.jsonl")):
        if r.get("run_id") and r.get("ts") and r.get("phase") is not None:
            spans.setdefault(r["run_id"], []).append((int(r["phase"]), _ts(r["ts"])))
    out: dict[int, float] = {}
    for _rid, ev in spans.items():
        ph = ev[0][0]
        ts = sorted(t for _p, t in ev)
        out[ph] = out.get(ph, 0.0) + (ts[-1] - ts[0]).total_seconds() / 3600
    return {str(k): round(v, 2) for k, v in sorted(out.items())}


def spend_by_phase() -> dict:
    out: dict[str, dict] = {}
    for r in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if r.get("cache_hit"):
            continue
        rid = str(r.get("run_id") or "")
        ph = rid[1:].split("-")[0] if rid.startswith("p") else "?"
        d = out.setdefault(ph, {"openai": 0.0, "anthropic": 0.0})
        d[r.get("provider", "?")] = d.get(r.get("provider", "?"), 0.0) + float(r.get("cost_usd") or 0)
    return out


README_MARK = "## Live run: time and cost"


def readme_section(replay: dict | None) -> str:
    rt, sp = run_times(), spend_by_phase()
    lines = [README_MARK, "", "Measured on the project's own live run (November–December 2026 prices). Wall-clock time is "
             "the sum of the time-boxed `run` calls of each phase, including the waits for provider batches; a live re-run "
             "with the same models costs about the same (GPT-4.1 mini only until 14 January 2027).", "",
             "| Phase | Wall-clock hours | OpenAI USD | Anthropic USD |", "|---|---|---|---|"]
    to, ta = 0.0, 0.0
    for ph in range(0, 12):
        s = sp.get(str(ph), {"openai": 0.0, "anthropic": 0.0})
        to += s.get("openai", 0.0)
        ta += s.get("anthropic", 0.0)
        lines.append(f"| {ph} | {rt.get(str(ph), 0.0):.2f} | {s.get('openai', 0.0):.2f} | {s.get('anthropic', 0.0):.2f} |")
    lines.append(f"| all | {sum(rt.values()):.2f} | {to:.2f} | {ta:.2f} |")
    lines.append("")
    if replay:
        lines += [f"The end-to-end replay check (every phase validated offline in a clean copy of the package, no keys) took "
                  f"about {replay.get('minutes', 0):.0f} minutes, reproduced {replay['reproduced']} of {replay['hashes']} "
                  f"content hashes and made {replay['provider_requests']} provider requests.", ""]
    lines += ["Verify every phase offline from the response cache (no keys needed; each validation recomputes the phase's "
              "outputs and compares them with the content hashes of its manifest):", "", "```bash"]
    lines += [f"python3 -B -m src.cli validate {ph} --mode replay" for ph in range(0, 12)]
    lines += ["```", "", "Run each phase live with your own keys in `.env` (call until exit code 0; `run-all` runs them in order):",
              "", "```bash"]
    lines += [f"python3 -B -m src.cli run {ph} --max-seconds 150" for ph in range(0, 12)]
    lines += ["python3 -B -m src.cli run-all --mode live", "```", ""]
    return "\n".join(lines)


def update_readme(replay: dict | None) -> str:
    from src.io_safe import overwrite_in_place

    p = config.path("README.md")
    text = p.read_text(encoding="utf-8")
    sec = readme_section(replay)
    if README_MARK in text:
        i = text.index(README_MARK)
        j = text.find("\n## ", i + len(README_MARK))
        text = text[:i] + sec + (text[j + 1:] if j > 0 else "")
    else:
        i = text.find("## Layout")
        text = text[:i] + sec + "\n" + text[i:] if i > 0 else text + "\n" + sec
    for line in ("python3 -B -m src.cli dashboard ", ):
        pass
    overwrite_in_place(p, text)
    return text


# ------------------------------------------------------------------------------------------
# Zip
# ------------------------------------------------------------------------------------------


def zip_path() -> Path:
    return config.path(PK()["zip_name"])


def zip_members() -> list[str]:
    pk = PK()
    root = config.project_root()
    excl = [e.rstrip("/") for e in pk["exclude"]]
    keep = set(pk["keep"])
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root).replace(os.sep, "/")
        rel_dir = "" if rel_dir == "." else rel_dir
        dirnames[:] = sorted(d for d in dirnames if d not in ("__pycache__",))
        for f in sorted(filenames):
            rel = f"{rel_dir}/{f}" if rel_dir else f
            if rel in keep:
                out.append(rel)
                continue
            if any(rel == e or rel.startswith(e + "/") for e in excl) or f.endswith(".pyc"):
                continue
            if rel in ("results/state/run_lock.json",):
                continue
            out.append(rel)
    return sorted(out)


def write_zip(members: list[str], start: int, deadline: float) -> int:
    """Add members[start:] until the deadline; returns the next index. The archive is closed after every chunk."""
    stored = tuple(PK()["stored_suffixes"])
    mode = "w" if start == 0 else "a"
    i = start
    with zipfile.ZipFile(zip_path(), mode, compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        while i < len(members) and time.time() < deadline:
            rel = members[i]
            p = config.path(rel)
            if p.exists():
                ct = zipfile.ZIP_STORED if rel.endswith(stored) else zipfile.ZIP_DEFLATED
                z.write(p, f"CAS-final-project/{rel}", compress_type=ct)
            i += 1
    return i


def zip_names() -> list[str]:
    with zipfile.ZipFile(zip_path()) as z:
        return z.namelist()


DELIVERABLES = [
    ("Reproducible prototype", ["src/cli.py", "src/llm.py", "src/runner.py", "README.md", "requirements.txt"]),
    ("Prepared dataset", ["data/processed/taxonomy.json", "data/processed/dev.parquet", "data/processed/test_pool.parquet",
                          "data/processed/splits_manifest.json"]),
    ("Documented knowledge base", ["knowledge/technical_doc.md", "knowledge/technical_facts.json", "knowledge/final.json",
                                   "knowledge/CHANGELOG.md"]),
    ("Evaluation dashboard", ["dashboard/static_dashboard.html", "dashboard/app.py"]),
    ("Report", ["report/final_report.docx", "report/final_report.pdf", "report/final_report.md", "report/references.bib"]),
    ("Project memoria", ["report/memoria/built/CAS_project_memoria.docx", "report/memoria/built/CAS_project_memoria.pdf"]),
    ("Presentation", ["presentation/deck.pptx", "presentation/deck.pdf", "presentation/deck.md",
                      "presentation/speaker_notes.md", "presentation/question_bank.md", "presentation/demo_script.md"]),
    ("Exploratory analysis", ["report/analysis/exploratory.json", "report/analysis/exploratory_contrasts.csv",
                              "report/analysis/generation_dominance.csv", "report/analysis/tokens_by_config.csv",
                              "report/analysis/exploratory_statements.json", "report/figures/p10_generation.png",
                              "report/figures/p10_within_gpt6.png", "report/figures/p10_tokens.png"]),
    ("Reproducibility package", ["configs/analysis_plan.yaml", "results/manifests", "results/cache/cache.sqlite",
                                 "vcs/repo.bundle", "CAS-final-project.zip"]),
]


def deliverables() -> list[dict]:
    out = []
    for item, paths in DELIVERABLES:
        missing = [p for p in paths if not config.path(p).exists()]
        out.append({"item": item, "paths": paths, "missing": missing, "present": not missing})
    return out
