"""The project memoria: a living technical document generated from templates and result files.

* `report/memoria/sections.yaml` lists the sections, their owning and updating phases, templates and
  data sources.
* `update(phase)` renders every section owned or updated by that phase into
  `report/memoria/built/sections/<id>.md`.
* `build()` assembles all sections (sections of phases not yet run appear as a short planned
  summary) into `built/memoria.md`, then builds Word with pandoc and `reference.docx`, and PDF from
  the Word file with LibreOffice headless. Both tools run in the scratch directory; their outputs are
  copied in.
* No number is typed by hand: every value comes from a result or configuration file through a
  placeholder (Jinja2 with StrictUndefined, so an unresolved placeholder is an error).
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from src import config
from src.io_safe import copy_in, overwrite_in_place, read_json, read_jsonl, run_in_scratch, scratch_dir

MEMORIA = ("report", "memoria")
DOCX_NAME = "CAS_project_memoria.docx"
PDF_NAME = "CAS_project_memoria.pdf"


def mpath(*parts: str) -> Path:
    return config.path(*MEMORIA, *parts)


def sections() -> list[dict]:
    return config.load_yaml(str(mpath("sections.yaml")))["sections"]


def _owned_or_updated(sec: dict, phase: int) -> bool:
    upd = sec.get("updated_by") or []
    return sec["owner"] == phase or upd == "all" or phase in upd


# --------------------------------------------------------------------------------------------
# Context
# --------------------------------------------------------------------------------------------


def _load(p: Path) -> Any:
    if not p.exists():
        return None
    if p.suffix in (".yaml", ".yml"):
        return config.load_yaml(str(p))
    if p.suffix == ".jsonl":
        return read_jsonl(p)
    if p.suffix == ".json":
        return read_json(p)
    return p.read_text(encoding="utf-8")


def gate_table() -> list[dict]:
    rows = []
    for ph in range(0, 11):
        g = read_json(config.path("results", "gates", f"{config.phase_tag(ph)}.json"), None)
        tests = read_json(config.path("results", config.phase_tag(ph), "tests.json"), None)
        if g:
            n_tests = len(g.get("tests") or {})
            n_pass = sum(1 for t in (g.get("tests") or {}).values() if t.get("outcome") == "passed")
            rows.append({"phase": ph, "status": g["status"], "tests": n_tests, "passed": n_pass})
        elif tests:
            n_tests = len(tests.get("tests") or {})
            n_pass = sum(1 for t in (tests.get("tests") or {}).values() if t.get("outcome") == "passed")
            rows.append({"phase": ph, "status": tests.get("status", "running"), "tests": n_tests, "passed": n_pass})
    return rows


def usage_by_role() -> list[dict]:
    agg: dict[tuple, dict] = {}
    for r in read_jsonl(config.path("results", "logs", "calls.jsonl")):
        if r.get("cache_hit"):
            continue
        k = (r.get("provider"), r.get("role"), r.get("model"))
        a = agg.setdefault(k, {"provider": k[0], "role": k[1], "model": k[2], "calls": 0, "tokens_in": 0,
                               "tokens_out": 0, "cost_usd": 0.0})
        a["calls"] += 1
        a["tokens_in"] += int(r.get("tokens_in") or 0)
        a["tokens_out"] += int(r.get("tokens_out") or 0)
        a["cost_usd"] += float(r.get("cost_usd") or 0)
    return [agg[k] for k in sorted(agg, key=lambda x: tuple(str(i) for i in x))]


def spend_by_provider() -> dict[str, float]:
    out = {"openai": 0.0, "anthropic": 0.0}
    for r in usage_by_role():
        out[r["provider"]] = out.get(r["provider"], 0.0) + r["cost_usd"]
    return out


def take_snapshot() -> dict:
    """Values derived from logs and gate files, frozen at update time (they keep changing afterwards)."""
    prompts = sorted(p.name for p in config.path("prompts").glob("*.md")) if config.path("prompts").exists() else []
    return {"gates": gate_table(), "usage": usage_by_role(), "spend": spend_by_provider(), "prompts": prompts}


def context(sec: dict, snap: dict) -> dict:
    ctx: dict[str, Any] = {}
    for name, rel in (sec.get("data") or {}).items():
        ctx[name] = _load(config.path(rel))
    ctx.update(snap)
    ctx["sections"] = sections()
    return ctx


def _env():
    import jinja2  # type: ignore

    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(mpath("templates"))),
                             undefined=jinja2.StrictUndefined, keep_trailing_newline=True,
                             trim_blocks=True, lstrip_blocks=True)
    env.filters["usd"] = lambda v, nd=4: f"{float(v):.{nd}f}"
    env.filters["pct"] = lambda v, nd=1: f"{100 * float(v):.{nd}f}%"
    env.filters["num"] = lambda v: f"{int(v):,}"
    env.filters["yesno"] = lambda v: "yes" if v else "no"
    return env


def render_section(sec: dict, snap: dict) -> str:
    return _env().get_template(sec["template"]).render(**context(sec, snap))


def update(phase: int) -> list[str]:
    snap = take_snapshot()
    snap["rendered_by_phase"] = phase
    from src.io_safe import write_json

    write_json(mpath("built", "snapshot.json"), snap)
    index = read_json(mpath("built", "index.json"), {}) or {}
    done = []
    for sec in sections():
        if sec.get("template") and sec["owner"] <= phase and _owned_or_updated(sec, phase):
            text = render_section(sec, snap)
            overwrite_in_place(mpath("built", "sections", f"{sec['id']}.md"), text)
            index[sec["id"]] = phase
            done.append(sec["id"])
    write_json(mpath("built", "index.json"), index)
    return done


def planned(sec: dict) -> str:
    num = f"{sec['id']}. " if sec["id"].isdigit() else f"Appendix {sec['id']}. "
    return f"# {num}{sec['title']}\n\n*Planned (Phase {sec['owner']}).* {sec['planned'].strip()}\n"


def assemble() -> str:
    parts = ["---\ntitle: \"Generative AI Architecture for Classifying and Responding to Business Emails\"\n"
             "subtitle: \"Project memoria (technical documentation)\"\n"
             "author: \"Jorge de Santiago - CAS in Artificial Intelligence (Lugano)\"\n---\n"]
    for sec in sections():
        f = mpath("built", "sections", f"{sec['id']}.md")
        parts.append(f.read_text(encoding="utf-8") if f.exists() else planned(sec))
    return "\n\n".join(p.rstrip() + "\n" for p in parts)


def ensure_reference_docx() -> Path:
    ref = mpath("reference.docx")
    if ref.exists():
        return ref
    work = scratch_dir("memoria-ref")
    out = work / "reference.docx"
    res = run_in_scratch(["pandoc", "-o", str(out), "--print-default-data-file", "reference.docx"], cwd=work)
    del res
    try:
        import docx  # type: ignore
        from docx.shared import Pt, RGBColor

        d = docx.Document(str(out))
        st = d.styles
        st["Normal"].font.name = "Calibri"
        st["Normal"].font.size = Pt(11)
        for name, size in (("Title", 24), ("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 12)):
            if name in [s.name for s in st]:
                st[name].font.name = "Calibri"
                st[name].font.size = Pt(size)
                st[name].font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
        d.save(str(out))
    except Exception:  # noqa: BLE001
        pass
    copy_in(out, ref)
    return ref


def build() -> dict:
    md = assemble()
    overwrite_in_place(mpath("built", "memoria.md"), md)
    work = scratch_dir("memoria-build")
    (work / "memoria.md").write_text(md, encoding="utf-8")
    ref = ensure_reference_docx()
    shutil.copyfile(ref, work / "reference.docx")
    run_in_scratch(["pandoc", "memoria.md", "-o", "memoria.docx", "--reference-doc=reference.docx", "--toc",
                    "--toc-depth=2", f"--resource-path={config.project_root()}"], cwd=work)
    copy_in(work / "memoria.docx", mpath("built", DOCX_NAME))
    pdf_ok = False
    if shutil.which("soffice"):
        run_in_scratch(["soffice", f"-env:UserInstallation=file://{work}/lo-profile", "--headless",
                        "--convert-to", "pdf", "--outdir", str(work), str(work / "memoria.docx")], cwd=work,
                       timeout=170)
        if (work / "memoria.pdf").exists():
            copy_in(work / "memoria.pdf", mpath("built", PDF_NAME))
            pdf_ok = True
    return {"memoria_md_sha256": config.sha256_text(md), "docx": (work / "memoria.docx").stat().st_size,
            "pdf": pdf_ok}


# --------------------------------------------------------------------------------------------
# Checks used by test_memoria
# --------------------------------------------------------------------------------------------

PLACEHOLDER_RE = re.compile(r"\{\{|\}\}|\{%|%\}")
IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)")


def later_started(phase: int) -> list[int]:
    """Later phases that have started (state file present): they re-render the sections they own or update."""
    return [p for p in range(phase + 1, 12) if config.path("results", "state", f"{config.phase_tag(p)}.json").exists()]


def check(phase: int) -> list[str]:
    """Problems with the memoria for a phase (empty list = OK). A section that a later phase in progress re-renders
    is verified by that phase."""
    problems = []
    later = later_started(phase)
    snap = read_json(mpath("built", "snapshot.json"), None)
    index = read_json(mpath("built", "index.json"), {}) or {}
    if snap is None:
        return ["memoria snapshot missing (update not run)"]
    for sec in sections():
        if not (sec.get("template") and sec["owner"] <= phase and _owned_or_updated(sec, phase)):
            continue
        f = mpath("built", "sections", f"{sec['id']}.md")
        if not f.exists():
            problems.append(f"section {sec['id']} not built")
            continue
        text = f.read_text(encoding="utf-8")
        if PLACEHOLDER_RE.search(text):
            problems.append(f"section {sec['id']} has unresolved placeholders")
        for img in IMAGE_RE.findall(text):
            if not config.path(img).exists():
                problems.append(f"section {sec['id']} references a missing figure {img}")
        if (index.get(sec["id"]) == phase and int(snap.get("rendered_by_phase", -1)) == phase
                and not any(_owned_or_updated(sec, p) for p in later)):
            if render_section(sec, snap) != text:
                problems.append(f"section {sec['id']} differs from its result files (stale numbers)")
    gate_rows = {r["phase"]: r["status"] for r in snap.get("gates", [])}
    if phase not in gate_rows:
        problems.append(f"the gate table does not include phase {phase}")
    md = mpath("built", "memoria.md")
    if not later and (not md.exists() or md.read_text(encoding="utf-8") != assemble()):
        problems.append("built/memoria.md is not the assembly of the current sections")
    docx_p, pdf_p = mpath("built", DOCX_NAME), mpath("built", PDF_NAME)
    if not docx_p.exists() or docx_p.stat().st_size == 0:
        problems.append("memoria .docx missing")
    else:
        try:
            import docx  # type: ignore

            text = "\n".join(p.text for p in docx.Document(str(docx_p)).paragraphs)
            for sec in sections():
                if sec["title"] not in text:
                    problems.append(f"docx lacks section title {sec['title']}")
        except Exception as exc:  # noqa: BLE001
            problems.append(f"docx unreadable: {exc}")
    if not pdf_p.exists() or not pdf_p.read_bytes()[:5] == b"%PDF-":
        problems.append("memoria .pdf missing or invalid")
    return problems


def docx_text() -> str:
    import docx  # type: ignore

    return "\n".join(p.text for p in docx.Document(str(mpath("built", DOCX_NAME))).paragraphs)


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
