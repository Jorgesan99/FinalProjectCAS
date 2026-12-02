"""The final report (`report/final_report.md`, `.docx`, `.pdf`).

The report is assembled from parts, each recorded in `results/phase10/report_parts.json` with the hash of its text:

* `drafted`: the framing sections written by the utility model (`report/sections/<id>.md`, placeholders only), filled
  from the facts sheet;
* `memoria`: memoria sections rendered from their templates with the snapshot frozen by this build
  (`results/phase10/report_snapshot.json`), so the technical content is written once;
* `template`: report-only templates in `report/templates/` (hypotheses, methodology) and the appendix tables;
* `file`: appendices copied from project files (rubric, technical document, final layer, changelog, reliability study);
* `references`: the numbered list of the cited entries of `report/references.bib`.

Numbers come from result files through placeholders; citations `[@key]` become numbers. Word is built with pandoc and the
memoria's style template, PDF from the Word file with LibreOffice; both run in the scratch directory.
"""
from __future__ import annotations

import re
import shutil

from src import config
from src.io_safe import copy_in, overwrite_in_place, read_json, run_in_scratch, scratch_dir, write_json
from src.report import memoria as M
from src.report import references as RF
from src.report import textcheck as TC

OUT_MD = ("report", "final_report.md")
OUT_DOCX = ("report", "final_report.docx")
OUT_PDF = ("report", "final_report.pdf")
TITLE = "Generative AI Architecture for Classifying and Responding to Business Emails"
CHAPTERS = [
    ("1", "Abstract"), ("2", "Introduction and motivation"), ("3", "Related work"), ("4", "Hypothesis and objectives"),
    ("5", "Data"), ("6", "System architecture"), ("7", "Methodology"), ("8", "Results"), ("9", "Discussion"),
    ("10", "Limitations"), ("11", "Business implications"), ("12", "Conclusion"), ("13", "References"), ("14", "Appendices"),
]
HEAD_RE = re.compile(r"^(#+)\s", re.M)


def demote(text: str, by: int) -> str:
    out, fence = [], False
    for line in text.splitlines():
        if line.startswith("```"):
            fence = not fence
        if not fence and HEAD_RE.match(line):
            line = "#" * by + line
        out.append(line)
    return "\n".join(out) + "\n"


def strip_title(text: str) -> str:
    lines = text.strip("\n").splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    return "\n".join(lines).strip("\n") + "\n"


def memoria_section(sid: str, snap: dict) -> str:
    sec = next(s for s in M.sections() if s["id"] == sid)
    return M.render_section(sec, snap)


def split_section(text: str, heading: str) -> tuple[str, str]:
    """(part before `## heading`, part from it on)."""
    i = text.find(f"\n## {heading}")
    return (text, "") if i < 0 else (text[:i + 1], text[i + 1:])


def render_template(name: str, ctx: dict) -> str:
    import jinja2  # type: ignore

    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(config.path("report", "templates"))),
                             undefined=jinja2.StrictUndefined, keep_trailing_newline=True, trim_blocks=True, lstrip_blocks=True)
    return env.get_template(name).render(**ctx)


def usage_table() -> str:
    rows = M.usage_by_role()
    group = {"gen_small_gpt4": "generation under test", "gen_small_gpt5": "generation under test",
             "gen_small_gpt6": "generation under test", "gen_strong": "generation under test",
             "classification": "classification (system under test)", "reviewer": "evaluation (primary reviewer)",
             "reviewer_secondary": "evaluation (secondary reviewer)", "bulk_label": "utility (bulk labelling)",
             "utility": "utility tasks and drafting", "ping": "setup (pings and probes)"}
    lines = ["| Provider | Role | Use | Model | Calls | Input tokens | Output tokens | Cost (USD) |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['provider']} | {r['role']} | {group.get(r['role'], r['role'])} | {r['model']} | {r['calls']:,} | "
                     f"{r['tokens_in']:,} | {r['tokens_out']:,} | {r['cost_usd']:.2f} |")
    return "\n".join(lines) + "\n"


def readme_commands() -> str:
    text = config.path("README.md").read_text(encoding="utf-8")
    i = text.find("## Commands")
    j = text.find("\n## ", i + 5)
    return text[i:j if j > 0 else None].replace("## Commands", "").strip() + "\n"


WHOLE_LAYER = "Whole-layer comparison across the four models (pre-registered addendum)"
COST_MODEL_APPENDIX = "K. Pre-registered cost model (Phase 8)"


def blocks(text: str) -> list[str]:
    """`text` cut before every heading of level 2 to 4 (outside code fences)."""
    out, cur, fence = [], [], False
    for line in text.splitlines():
        if line.startswith("```"):
            fence = not fence
        if not fence and re.match(r"^#{2,4} ", line) and cur:
            out.append("\n".join(cur) + "\n")
            cur = []
        cur.append(line)
    if cur:
        out.append("\n".join(cur) + "\n")
    return out


def split_cost_model(business: str) -> tuple[str, str]:
    """(main text, cost-model text): the blocks of the Phase 8 analysis that state costs with review and correction time
    (CHF amounts of the pre-registered cost model) leave the main text for Appendix K."""
    keep, move = [], []
    for b in blocks(business):
        (move if ("CHF" in b or "Pre-registered cost model" in b.split("\n", 1)[0]) else keep).append(b)
    return "".join(keep), "".join(move)


def parts(facts: dict, snap: dict, phase: int = 10) -> list[dict]:
    """Every part of the report, in order: (kind, source, title level, text)."""
    x = read_json(config.path("report", "analysis", "exploratory.json"))
    plan = config.load_yaml(str(config.path("configs", "analysis_plan.yaml")))
    drafted = read_json(config.path("results", config.phase_tag(phase), "drafts_final.json"))["report"]
    P: list[dict] = []

    def add(kind, source, text, heading=None):
        P.append({"kind": kind, "source": source, "heading": heading, "text": text})

    def chapter(num, title):
        P.append({"kind": "heading", "source": None, "heading": None, "text": f"# {num}. {title}\n"})

    def draft(sid):
        add("drafted", f"report/sections/{sid}.md", TC.fill(drafted[sid]["text"], facts) + "\n")

    chapter("1", "Abstract"); draft("abstract")
    chapter("2", "Introduction and motivation"); draft("introduction")
    chapter("3", "Related work"); draft("related_work")
    chapter("4", "Hypothesis and objectives")
    add("template", "report/templates/04_hypotheses.md.j2", render_template("04_hypotheses.md.j2", {"plan": plan}))
    chapter("5", "Data")
    add("memoria", "3", strip_title(memoria_section("3", snap)))
    chapter("6", "System architecture")
    add("static", "architecture figure", "![The architecture tested in the project](report/figures/architecture_system.png)\n")
    for k, (sid, title) in enumerate((("4", "Simulated company and knowledge"), ("5", "Classification"), ("6", "Response generation")), start=1):
        add("memoria", sid, f"## 6.{k} {title}\n\n" + demote(strip_title(memoria_section(sid, snap)), 1))
    chapter("7", "Methodology")
    add("template", "report/templates/07_methodology.md.j2", render_template("07_methodology.md.j2", {"explo": x}))
    for k, (sid, title) in enumerate((("7", "Automated evaluation"), ("8", "Layer revision loop")), start=6):
        add("memoria", sid, f"## 7.{k} {title}\n\n" + demote(strip_title(memoria_section(sid, snap)), 1))
    chapter("8", "Results")
    s9, whole = split_section(strip_title(memoria_section("9", snap)), WHOLE_LAYER)
    add("memoria", "9", "## 8.1 Pre-registered results\n\n" + demote(s9, 1))
    s10 = strip_title(memoria_section("10", snap))
    business, explor = split_section(s10, "Exploratory analysis")
    add("memoria", "10:exploratory", "## 8.2 Exploratory analysis\n\n" + demote(explor.replace("## Exploratory analysis\n", "", 1), 1))
    if phase >= 11 and whole:
        add("memoria", "9:whole_layer", f"## 8.3 {WHOLE_LAYER}\n\n" + demote(whole.replace(f"## {WHOLE_LAYER}\n", "", 1), 1))
    chapter("9", "Discussion"); draft("discussion")
    s12 = strip_title(memoria_section("12", snap))
    lim, _concl = split_section(s12, "Conclusions")
    chapter("10", "Limitations")
    add("memoria", "12:limitations", lim.replace("## Limitations\n", "", 1))
    chapter("11", "Business implications")
    if phase >= 11:
        main, _cost = split_cost_model(business)
        add("template", "report:cost_note", "In this report the cost of a configuration is its generation cost: the API cost of "
            "the GPT calls that produce its replies (generation, plus classification for the architecture configurations) at "
            f"the common price basis. The parts of the Phase 8 analysis that use the pre-registered cost model (review and "
            f"correction time, used only by the H1 verdict rule) are in Appendix {COST_MODEL_APPENDIX.split('.')[0]}.\n")
        add("memoria", "10:analysis", main)
    else:
        add("memoria", "10:analysis", business)
    chapter("12", "Conclusion"); draft("conclusion")
    return P


def appendices(x: dict, snap: dict | None = None, phase: int = 10) -> list[dict]:
    prompts = sorted(p.stem for p in config.path("prompts").glob("*.md"))
    A = [{"kind": "template", "source": "appendix:prompts", "text": "## A. Prompts\n\nVersioned prompt templates in `prompts/` "
          "(a used version is never edited): " + ", ".join(f"`{p}`" for p in prompts) + ".\n"}]
    for letter, title, rel in (("B", "Reviewer rubric", "prompts/reviewer_v1.md"),
                               ("C", "Technical document", "knowledge/technical_doc.md"),
                               ("D", f"Final structured layer ({x['meta']['final_layer']})", f"knowledge/response_layer_{x['meta']['final_layer']}.md"),
                               ("E", "Layer changelog", "knowledge/CHANGELOG.md"),
                               ("F", "Reliability study of the reviewer (development data)", "results/phase05/reliability_report.md")):
        body = config.path(rel).read_text(encoding="utf-8")
        if rel.endswith("reviewer_v1.md"):
            body = "```\n" + body.strip() + "\n```"
        else:
            body = demote(body, 2)
        A.append({"kind": "file", "source": rel, "text": f"## {letter}. {title}\n\n*Source: `{rel}`.*\n\n{body.strip()}\n"})
    A.append({"kind": "template", "source": "appendix:human", "text": "## G. Human calibration\n\nNo blind human rating sample was "
              "returned (`data/human_ratings/` is empty), so the agreement of the automated reviewer with a human reviewer is "
              "not measured; the reliability evidence is the study of Appendix F, the test-set reliability of Section 8.1 and "
              "the judge-independent score.\n"})
    A.append({"kind": "template", "source": "appendix:usage", "text": "## H. Model roles and usage\n\nEvery provider call of "
              "the project from the call log (`results/logs/calls.jsonl`; cache hits excluded), by role.\n\n" + usage_table()})
    tok = ["| Configuration | Effort | Input | Cached | Output | Reasoning | Visible output | "
           + ("Generation USD per reply (spent) |" if phase >= 11 else "API USD per reply |"), "|---|---|---|---|---|---|---|---|"]
    for r in x["tokens"]:
        tok.append(f"| {r['run_name']} | {r['effort']} | {r['tokens_in_mean']:.0f} | {r['tokens_cached_mean']:.0f} | "
                   f"{r['tokens_out_mean']:.0f} | {r['tokens_reasoning_mean']:.0f} | {r['visible_out_mean']:.0f} | {r['api_usd_spent_mean']:.5f} |")
    A.append({"kind": "template", "source": "appendix:tokens", "text": "## I. Tokens per reply\n\nMean tokens per reply on the "
              "natural test emails (exploratory analysis, `report/analysis/tokens_by_config.csv`).\n\n" + "\n".join(tok) + "\n"})
    A.append({"kind": "template", "source": "appendix:reproducibility", "text": "## J. Reproducibility\n\nThe project runs from "
              "its command-line interface (`README.md`). Replay mode validates every phase offline from the shipped response cache "
              "and reproduces the content hashes of the run manifests; live mode calls the APIs with the user's own keys.\n\n"
              + readme_commands()})
    if phase >= 11 and snap is not None:
        s10 = strip_title(memoria_section("10", snap))
        business, _explor = split_section(s10, "Exploratory analysis")
        _main, cost = split_cost_model(business)
        A.append({"kind": "memoria", "source": "10:cost_model", "text": f"## {COST_MODEL_APPENDIX}\n\nThe pre-registered cost model "
                  "of the analysis plan adds to the API cost the review time of every reply and the correction time of every reply "
                  "that is not acceptable. It is part of the pre-registered analysis, because the H1 verdict rule refers to it, and is "
                  "used for no other comparison; it is not the cost of a configuration.\n\n" + demote(cost, 1)})
    return A


def assemble(facts: dict, snap: dict, phase: int = 10) -> tuple[str, list[dict]]:
    x = read_json(config.path("report", "analysis", "exploratory.json"))
    P = parts(facts, snap, phase)
    P.append({"kind": "heading", "source": None, "heading": None, "text": "# 13. References\n"})
    ref_idx = len(P)
    P.append({"kind": "references", "source": "report/references.bib", "heading": None, "text": ""})
    P.append({"kind": "heading", "source": None, "heading": None, "text": "# 14. Appendices\n"})
    P += appendices(x, snap, phase)
    body_before = "\n".join(p["text"] for p in P)
    order = RF.cited_keys(body_before)
    bib = RF.load_bib()
    P[ref_idx]["text"] = RF.reference_list(order, bib)
    head = (f"---\ntitle: \"{TITLE}\"\nsubtitle: \"Final report · CAS in Artificial Intelligence (Lugano)\"\n"
            f"author: \"Jorge de Santiago\"\n---\n")
    md = head + "\n".join(RF.render_citations(p["text"], order).rstrip() + "\n" for p in P)
    return md, P


def build_md_docx(facts: dict, phase: int = 10) -> dict:
    snap = M.take_snapshot()
    snap["rendered_by_phase"] = phase
    write_json(config.path("results", config.phase_tag(phase), "report_snapshot.json"), snap)
    md, P = assemble(facts, snap, phase)
    overwrite_in_place(config.path(*OUT_MD), md)
    write_json(config.path("results", config.phase_tag(phase), "report_parts.json"),
               {"parts": [{"kind": p["kind"], "source": p["source"], "sha256": config.sha256_text(p["text"])} for p in P],
                "cited": RF.cited_keys("\n".join(p["text"] for p in P))})
    work = scratch_dir("report-build")
    (work / "final_report.md").write_text(md, encoding="utf-8")
    shutil.copyfile(M.ensure_reference_docx(), work / "reference.docx")
    run_in_scratch(["pandoc", "final_report.md", "-o", "final_report.docx", "--reference-doc=reference.docx", "--toc",
                    "--toc-depth=2", f"--resource-path={config.project_root()}"], cwd=work, timeout=150)
    copy_in(work / "final_report.docx", config.path(*OUT_DOCX))
    return {"md_sha256": config.sha256_text(md), "words": len(md.split()), "parts": len(P)}


def build_pdf() -> dict:
    work = scratch_dir("report-build")
    shutil.copyfile(config.path(*OUT_DOCX), work / "final_report.docx")
    if not shutil.which("soffice"):
        raise RuntimeError("LibreOffice (soffice) is not available")
    run_in_scratch(["soffice", f"-env:UserInstallation=file://{work}/lo-profile", "--headless", "--convert-to", "pdf",
                    "--outdir", str(work), str(work / "final_report.docx")], cwd=work, timeout=150)
    copy_in(work / "final_report.pdf", config.path(*OUT_PDF))
    return {"pdf": True, "bytes": (work / "final_report.pdf").stat().st_size}
