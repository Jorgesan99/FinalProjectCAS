"""Phase 10 - Report, presentation and deliverables.

Steps: exploratory analysis (`src/analysis/exploratory.py`: tables, statements, figures and the `p10_*` tables of
results.sqlite; no model calls) -> the within-generation view of the dashboard -> the facts sheet and the slide content ->
drafts of the report's framing sections, the speaker notes and the question bank by the utility model (Message Batches;
placeholders only; at most two regenerations of the failing parts, then the rule-based fallback) -> final drafts ->
reference check -> report (Markdown, Word, PDF) -> presentation (deck.md, speaker notes, question bank, demo script,
deck.pptx and PDF) -> end-to-end replay check in a clean copy -> README -> deliverables -> summary -> validation tests ->
memoria (sections 10 and 12) -> package (git-sync, then the shareable zip) -> gate.

The pre-registered hypothesis, the confirmatory tests and the verdicts are only read; every exploratory result is
labelled as such and worded by its rule-based statement.
"""
from __future__ import annotations

import json
import shutil
import time

import pandas as pd

from src import config
from src.analysis import exploratory as X
from src.io_safe import copy_in, overwrite_in_place, read_json, read_jsonl, run_in_scratch, scratch_dir, write_json
from src.llm import make_request
from src.phases import phase02 as p2
from src.phases.batching import batch_task, load_results, work_dir
from src.phases.common import memoria_step, record_decisions, results_dir, run_pytest, write_manifest
from src.prompts import render
from src.report import draft as DR
from src.report import package as PK
from src.report import presentation as PR
from src.report import references as RF
from src.report import textcheck as TC
from src.runner import Context, Step, StepPartial

PHASE = 10
AN = ("report", "analysis")
LATE_TESTS = "memoria or package or deliverables or wording"


def A(name: str):
    return config.path(*AN, name)


def R(name: str):
    return results_dir(PHASE) / name


def W(name: str):
    return work_dir(PHASE) / name


def RC() -> dict:
    return config.experiments_cfg()["report"]


def PC() -> dict:
    return config.experiments_cfg()["presentation"]


def write_csv(df: pd.DataFrame, p) -> None:
    overwrite_in_place(p, df.to_csv(index=False))


def flat(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for c in df.columns:
        if df[c].dtype == object and any(isinstance(v, (list, dict)) for v in df[c]):
            df[c] = [json.dumps(v, ensure_ascii=False, sort_keys=True) if isinstance(v, (list, dict)) else v for v in df[c]]
    return df


# ------------------------------------------------------------------------------------------
# 1. Exploratory analysis and the dashboard view
# ------------------------------------------------------------------------------------------

RULES = {"better": "superiority significant after Holm in the favourable direction",
         "worse": "the difference is significant after Holm in the other direction",
         "not_worse": "non-inferiority holds at its margin after Holm, without a significant difference",
         "not_different": "neither: not significantly different, non-inferiority not shown (no margin for the cost)"}


def step_exploratory(ctx: Context) -> dict:
    import sqlite3

    x = X.compute()
    write_json(A("exploratory.json"), x)
    tabs = X.tables(x)
    write_csv(tabs["p10_exploratory_contrasts"], A("exploratory_contrasts.csv"))
    write_csv(flat(tabs["p10_generation_dominance"]), A("generation_dominance.csv"))
    write_csv(tabs["p10_tokens"], A("tokens_by_config.csv"))
    write_json(A("exploratory_statements.json"), {"label": "exploratory", "rules": RULES, "statements": x["statements"]})
    work = scratch_dir("phase10-sqlite")
    p = work / "results.sqlite"
    for f in (p, work / "results.sqlite-journal"):
        if f.exists():
            f.unlink()  # scratch, outside the project folder
    shutil.copyfile(config.path("results", "results.sqlite"), p)
    con = sqlite3.connect(str(p))
    for name, df in tabs.items():
        con.execute(f'DROP TABLE IF EXISTS "{name}"')
        flat(df).to_sql(name, con, index=False)
    con.commit()
    con.execute("VACUUM")
    con.close()
    copy_in(p, config.path("results", "results.sqlite"))
    fd = X.figure_data(x)
    fw = scratch_dir("phase10-figures")
    paths = X.draw(fd, fw)
    figs = {}
    for k, src in paths.items():
        copy_in(src, config.path("report", "figures", f"{k}.png"))
        figs[k] = {"path": f"report/figures/{k}.png", "data_sha256": X.figure_hashes(fd)[k]}
    write_json(R("figures.json"), {"figures": figs})
    return {"contrasts": len(x["contrasts"]), "family": x["meta"]["family_size"], "verdicts": x["meta"]["verdict_counts"]}


def step_dashboard(ctx: Context) -> dict:
    from src.dashboard import static as S
    from src.phases import phase09 as p9

    js = p9.plotly_js()
    text = S.build_html(p9.views(), js, S.extra_view())
    work = scratch_dir("phase10-html")
    tmp = work / "static_dashboard.html"
    tmp.write_text(text, encoding="utf-8")
    copy_in(tmp, config.path("dashboard", "static_dashboard.html"))
    return {"bytes": len(text.encode("utf-8"))}


# ------------------------------------------------------------------------------------------
# 2. Facts, slides and the drafts of the utility model
# ------------------------------------------------------------------------------------------


def facts() -> dict:
    return read_json(A("report_facts.json"))


def step_facts(ctx: Context) -> dict:
    f = DR.build_facts()
    write_json(A("report_facts.json"), f)
    slides = PR.slide_specs(f)
    bad = PR.slide_problems(slides, f)
    if bad:
        raise RuntimeError(f"slide content: {bad[:5]}")
    write_json(R("slides.json"), {"slides": slides})
    return {"values": len(f["values"]), "statements": len(f["statements"]), "slides": len(slides)}


def slides_raw() -> list[dict]:
    return read_json(R("slides.json"))["slides"]


def report_schema() -> dict:
    return p2.obj({"sections": p2.arr(p2.obj({"id": {"type": "string", "enum": list(RC()["framing_sections"])}, "text": p2.S}))})


def notes_schema() -> dict:
    return p2.obj({"notes": p2.arr(p2.obj({"slide": {"type": "integer"}, "text": p2.S}))})


def qbank_schema() -> dict:
    return p2.obj({"questions": p2.arr(p2.obj({"theme": {"type": "string", "enum": [t[0] for t in PR.THEMES]},
                                               "question": p2.S, "answer": p2.S,
                                               "slides": p2.arr({"type": "integer"}), "dashboard_view": p2.S}))})


def view_titles() -> list[str]:
    from src.dashboard import data as D
    from src.dashboard import exploratory_view as XV

    return [t for _i, t, _p in D.VIEWS] + [XV.TITLE]


def report_request(a: int, fb: list[dict]):
    rc = RC()
    want = [k for k in rc["framing_sections"] if a == 0 or k in {x["id"] for x in fb}]
    secs = [{"id": k, "min_words": rc["framing_sections"][k][1], "max_words": rc["framing_sections"][k][2],
             "brief": DR.FRAMING[k]} for k in want]
    system, user = render(rc["draft_prompt"], facts=DR.prompt_facts(facts()), sections=secs, feedback=fb if a else [])
    return make_request("utility", rc["draft_prompt"], system, user, schema=report_schema(), schema_name="report_sections",
                        max_output_tokens=int(rc["draft_output_cap"]), sample_index=a, processing="batch",
                        template_ref={"phase": PHASE, "part": "report", "attempt": a})


def notes_request(a: int, fb: list[dict]):
    pc = PC()
    f = facts()
    sl = slides_raw()  # placeholders as written, so the model reuses them
    want = [s["number"] for s in sl if a == 0 or str(s["number"]) in {str(x["id"]) for x in fb}]
    system, user = render(pc["notes_prompt"], facts=DR.prompt_facts(f), slides=sl, wanted=want, feedback=fb if a else [])
    return make_request("utility", pc["notes_prompt"], system, user, schema=notes_schema(), schema_name="speaker_notes",
                        max_output_tokens=int(pc["notes_output_cap"]), sample_index=a, processing="batch",
                        template_ref={"phase": PHASE, "part": "notes", "attempt": a})


def qbank_request(a: int, fb: list[dict]):
    pc = PC()
    f = facts()
    sl = slides_raw()  # placeholders as written, so the model reuses them
    system, user = render(pc["questions_prompt"], facts=DR.prompt_facts(f), slides=sl, views=view_titles(),
                          themes=[{"id": t, "text": d} for t, d in PR.THEMES], required=PR.REQUIRED,
                          n_min=pc["questions"][0], n_max=pc["questions"][1], feedback=fb if a else [])
    return make_request("utility", pc["questions_prompt"], system, user, schema=qbank_schema(), schema_name="question_bank",
                        max_output_tokens=int(pc["questions_output_cap"]), sample_index=a, processing="batch",
                        template_ref={"phase": PHASE, "part": "qbank", "attempt": a})


def build_drafts(a: int):
    def build(ctx: Context, attempt: int):
        fb = (read_json(W(f"drafts_check_{a - 1}.json"), {}) or {}) if a > 0 else {}
        out = []
        if a == 0 or fb.get("report"):
            out.append(("report", report_request(a, fb.get("report") or [])))
        if a == 0 or fb.get("notes"):
            out.append(("notes", notes_request(a, fb.get("notes") or [])))
        if a == 0 or fb.get("qbank"):
            out.append(("qbank", qbank_request(a, fb.get("qbank") or [])))
        return out
    return build


NOTE_WORDS = (60, 280)
ANSWER_WORDS = (25, 240)


def note_problems(n: int, text: str, f: dict) -> list[str]:
    out = TC.problems(text, f, words=NOTE_WORDS)
    if n in (2, 13):
        low = text.lower()
        if "exploratory" not in low:
            out.append("the note must say that the main message comes from an exploratory analysis")
        if "pre-registered" not in low and "preregistered" not in low:
            out.append("the note must say that the pre-registered verdict is shown unchanged")
    return out


def qbank_eval(qs: list[dict], f: dict) -> tuple[list[str], dict[int, list[str]]]:
    pc = PC()
    per: dict[int, list[str]] = {}
    for i, q in enumerate(qs):
        p = TC.problems(q["answer"], f, words=ANSWER_WORDS)
        if any(s < 1 or s > len(PR.TITLES) for s in q["slides"]):
            p.append("slide numbers must be between 1 and 13")
        if q["dashboard_view"] and q["dashboard_view"] not in view_titles():
            p.append(f"unknown dashboard view '{q['dashboard_view'][:40]}'")
        if p:
            per[i] = p
    ok = [q for i, q in enumerate(qs) if i not in per]
    bank = []
    n0, n1 = pc["questions"]
    if not (n0 <= len(ok) <= n1):
        bank.append(f"{len(ok)} valid questions; between {n0} and {n1} are needed")
    have = {q["question"].strip() for q in ok}
    for r in PR.REQUIRED:
        if r not in have:
            bank.append(f"required question missing or invalid: {r}")
    themes = {q["theme"] for q in ok}
    for t, _d in PR.THEMES:
        if t not in themes:
            bank.append(f"theme {t} has no valid question")
    return bank, per


def state() -> dict:
    return read_json(W("drafts.json"), {}) or {"report": {}, "notes": {}, "qbank": None}


def step_drafts_check(a: int):
    def run(ctx: Context) -> dict:
        f = facts()
        bib = RF.load_bib()
        st = state() if a > 0 else {"report": {}, "notes": {}, "qbank": None}
        res = load_results(PHASE, f"drafts_a{a}")
        rc = RC()
        for sid, e in st["report"].items():  # the stored drafts are scored again with the current rules
            lim = rc["framing_sections"][sid]
            e["problems"] = TC.problems(e["text"], f, bib=bib, words=(lim[1], lim[2]), cite=True)
        for k, e in st["notes"].items():
            e["problems"] = note_problems(int(k), e["text"], f)
        if st["qbank"]:
            bank, per = qbank_eval(st["qbank"]["questions"], f)
            st["qbank"].update({"bank": bank, "per": {str(i): v for i, v in per.items()}, "score": len(bank) + len(per)})
        rep = p2.ok_parsed(res, "report") or {}
        for s in rep.get("sections", []):
            sid, text = s["id"], s["text"].strip()
            lim = rc["framing_sections"][sid]
            probs = TC.problems(text, f, bib=bib, words=(lim[1], lim[2]), cite=True)
            cur = st["report"].get(sid)
            if cur is None or len(probs) < len(cur["problems"]) or (cur["problems"] and len(probs) <= len(cur["problems"])):
                st["report"][sid] = {"text": text, "attempt": a, "problems": probs}
        nts = p2.ok_parsed(res, "notes") or {}
        for n in nts.get("notes", []):
            k = str(int(n["slide"]))
            if not 1 <= int(k) <= len(PR.TITLES):
                continue
            probs = note_problems(int(k), n["text"].strip(), f)
            cur = st["notes"].get(k)
            if cur is None or len(probs) < len(cur["problems"]) or (cur["problems"] and len(probs) <= len(cur["problems"])):
                st["notes"][k] = {"text": n["text"].strip(), "attempt": a, "problems": probs}
        qb = p2.ok_parsed(res, "qbank")
        if qb:
            bank, per = qbank_eval(qb["questions"], f)
            score = len(bank) + len(per)
            cur = st["qbank"]
            if cur is None or score <= cur["score"]:
                st["qbank"] = {"questions": qb["questions"], "attempt": a, "bank": bank,
                               "per": {str(k): v for k, v in per.items()}, "score": score}
        write_json(W("drafts.json"), st)
        fb = {"report": [{"id": k, "problems": v["problems"]} for k, v in st["report"].items() if v["problems"]]
                        + [{"id": k, "problems": ["no draft"]} for k in rc["framing_sections"] if k not in st["report"]],
              "notes": [{"id": k, "problems": v["problems"]} for k, v in st["notes"].items() if v["problems"]]
                       + [{"id": str(n), "problems": ["no note"]} for n in range(1, len(PR.TITLES) + 1) if str(n) not in st["notes"]],
              "qbank": []}
        q = st["qbank"]
        if q is None:
            fb["qbank"] = [{"id": "bank", "problems": ["no question bank"]}]
        elif q["bank"] or q["per"]:
            fb["qbank"] = [{"id": "bank", "problems": q["bank"]}] if q["bank"] else []
            fb["qbank"] += [{"id": f"question '{q['questions'][int(i)]['question'][:70]}'", "problems": p} for i, p in q["per"].items()]
        write_json(W(f"drafts_check_{a}.json"), fb)
        return {k: len(v) for k, v in fb.items()}
    return run


FALLBACK_ANSWERS = {
    PR.REQUIRED[0]: ("No. The hypothesis tested before the test set was opened is the one of the analysis plan (H1 to H7), "
                     "and it is reported unchanged: {{v:text.verdict_line}} The within-generation claim comes from an "
                     "exploratory analysis of the same test results, defined after the confirmatory analysis; it is the "
                     "refined hypothesis for a new pre-registered study."),
    PR.REQUIRED[1]: ("On the primary endpoint, {{v:primary.endpoint}}, GPT-6 Sol with the document only reached {{v:D6S.defect_free}}, "
                     "while the small models with the architecture stayed far below it, so the non-inferiority test of H1 "
                     "failed for every small model ({{v:verdict.overall}}). The errors that remain are wrong handling and "
                     "imprecise content, attributed mostly to generation: the guidance was in the prompt, but the model did not apply it."),
    PR.REQUIRED[2]: ("No. Reasoning effort was fixed per configuration before the test, as a company would deploy each model: "
                     "minimum for GPT-6 Luna, default for GPT-6 Sol. In the exploratory analysis of tokens, D-6S used "
                     "{{v:tokens.D6S.reasoning}} reasoning tokens per reply on average and D-6L {{v:tokens.D6L.reasoning}}. "
                     "The comparison is between two deployments, not between the two models at equal effort."),
    PR.REQUIRED[3]: ("Exploratory analysis of the stored usage: a reply reads about {{v:tokens.D6L.input}} input tokens, mostly the "
                     "technical document, which the provider caches; D-6L writes {{v:tokens.D6L.output}} output tokens and D-6S "
                     "{{v:tokens.D6S.output}}. The API cost per reply is {{v:tokens.D6L.api_usd}} for D-6L and {{v:tokens.D6S.api_usd}} "
                     "for D-6S, but review and correction time decide the total cost: {{v:F6L_v2.total_cost}} for F-6L and "
                     "{{v:D6S.total_cost}} for D-6S per email."),
    PR.REQUIRED[4]: ("Not as a model. In the exploratory analysis, {{s:within.D6L_vs_D6S.acceptable|short}}, and "
                     "{{s:within.D6L_vs_D6S.defect_free|short}}. With the whole structured layer, "
                     "{{s:within.F6L_v2_vs_D6S.acceptable|short}}, while {{s:within.F6L_v2_vs_D6S.defect_free|short}}."),
    PR.REQUIRED[5]: ("H4 was pre-registered as routing being worth it; the result went the other way ({{v:verdict.H4}}, "
                     "{{v:estimate.H4}} on flawless replies). Routing misses some applicable sections, and with provider caching "
                     "the whole layer is almost free: routing would only become cheaper above about {{v:cost.break_even_tokens}} "
                     "layer tokens at the common cached share, and never with the measured caching."),
    PR.REQUIRED[6]: ("They would without a correction. The exploratory family has {{v:x.family_size}} tests, all with the Holm "
                     "correction within the family, and every exploratory sentence follows fixed rules. Even so, the analysis was "
                     "defined after the results were known, so it is exploratory: it motivates the refined hypothesis, which "
                     "needs a new pre-registered study."),
}


def fallback_note(s: dict) -> str:
    text = f"On this slide, {s['title'].lower()}. " + " ".join(b if b.endswith(".") else b + "." for b in s["bullets"])
    if s["number"] in (2, 13):
        text += (" The main message comes from an exploratory analysis of the same test results, defined after the "
                 "confirmatory analysis; the pre-registered verdict is shown unchanged.")
    elif s["exploratory"] and "exploratory" not in text.lower():
        text += " These results are exploratory."
    return text


def step_drafts_final(ctx: Context) -> dict:
    from src.llm import resolved_model

    f = facts()
    st = state()
    model = resolved_model("utility", config.models_cfg())
    rc = RC()
    rep, fallbacks = {}, []
    for sid in rc["framing_sections"]:
        e = st["report"].get(sid)
        if e and not e["problems"]:
            rep[sid] = {"text": e["text"], "attempt": e["attempt"], "source": "utility model"}
        else:
            rep[sid] = {"text": DR.FALLBACK[sid], "attempt": None, "source": "fallback",
                        "problems": (e or {}).get("problems", ["no draft"])}
            fallbacks.append(f"report:{sid}")
        head = (f"<!-- {rc['framing_sections'][sid][0]}. Drafted by {model} with prompt {rc['draft_prompt']} (attempt "
                f"{rep[sid]['attempt']}); placeholders are filled by src/report/build_report.py. -->\n\n"
                if rep[sid]["source"] == "utility model" else
                f"<!-- {rc['framing_sections'][sid][0]}. Rule-based fallback text (src/report/draft.py); placeholders are "
                f"filled by src/report/build_report.py. -->\n\n")
        overwrite_in_place(config.path("report", "sections", f"{sid}.md"), head + rep[sid]["text"].strip() + "\n")
    notes = {}
    for s in slides_raw():
        k = str(s["number"])
        e = st["notes"].get(k)
        if e and not e["problems"]:
            notes[k] = {"text": e["text"], "attempt": e["attempt"], "source": "utility model"}
        else:
            notes[k] = {"text": fallback_note(s), "attempt": None, "source": "fallback"}
            fallbacks.append(f"note:{k}")
    q = st["qbank"] or {"questions": [], "per": {}}
    qs = [dict(x, source="utility model") for i, x in enumerate(q["questions"]) if str(i) not in q["per"]]
    have = {x["question"].strip() for x in qs}
    for r in PR.REQUIRED:
        if r not in have:
            th = {0: "preregistration", 1: "results", 2: "design", 3: "tokens_cost", 4: "results", 5: "results", 6: "validity"}[PR.REQUIRED.index(r)]
            qs.append({"theme": th, "question": r, "answer": FALLBACK_ANSWERS[r], "slides": [2, 6] if th != "tokens_cost" else [9],
                       "dashboard_view": "", "source": "fallback"})
            fallbacks.append(f"question:{r}")
    order = {t: i for i, (t, _d) in enumerate(PR.THEMES)}
    qs.sort(key=lambda x: order[x["theme"]])
    for i, x in enumerate(qs, start=1):
        x["n"] = i
    out = {"model": model, "report": rep, "notes": notes, "qbank": qs, "fallbacks": fallbacks,
           "attempts": {"report": sorted({v["attempt"] for v in rep.values() if v["attempt"] is not None}),
                        "qbank": q.get("attempt")}}
    write_json(R("drafts_final.json"), out)
    return {"fallbacks": fallbacks, "questions": len(qs)}


# ------------------------------------------------------------------------------------------
# 3. References, report, presentation
# ------------------------------------------------------------------------------------------


def step_references(ctx: Context) -> dict:
    bib = RF.load_bib()
    if PK.in_replay_copy():
        write_json(R("references_check.json"), {"skipped": "replay copy (no network check)", "keys": sorted(bib)})
        return {"skipped": True}
    res = RF.check_links(sorted(bib), bib, float(RC()["reference_timeout_seconds"]), deadline=time.time() + max(10.0, ctx.time_left() - 20))
    write_json(R("references_check.json"), {"links": res, "unresolved": [r["key"] for r in res if not r["resolved"]]})
    return {"checked": len(res), "unresolved": sum(1 for r in res if not r["resolved"])}


def step_report(ctx: Context) -> dict:
    from src.report import build_report as BR

    return BR.build_md_docx(facts())


def step_report_pdf(ctx: Context) -> dict:
    from src.report import build_report as BR

    return BR.build_pdf()


def final_texts() -> dict:
    f = facts()
    d = read_json(R("drafts_final.json"))
    slides = PR.resolved(slides_raw(), f)
    notes = {int(k): TC.fill(v["text"], f) for k, v in d["notes"].items()}
    qs = [dict(q, answer=TC.fill(q["answer"], f)) for q in d["qbank"]]
    return {"slides": slides, "notes": notes, "questions": qs}


def step_presentation(ctx: Context) -> dict:
    t = final_texts()
    overwrite_in_place(config.path("presentation", "deck.md"), PR.deck_md(t["slides"], t["notes"]))
    overwrite_in_place(config.path("presentation", "speaker_notes.md"), PR.notes_md(t["slides"], t["notes"]))
    overwrite_in_place(config.path("presentation", "question_bank.md"), PR.qbank_md(t["questions"], t["slides"]))
    demo = PR.demo_cases()
    write_json(R("demo.json"), {"demo": demo})
    overwrite_in_place(config.path("presentation", "demo_script.md"), PR.demo_md(demo, PC()["demo_minutes"]))
    work = scratch_dir("phase10-deck")
    out = work / "deck.pptx"
    PR.build_pptx(t["slides"], t["notes"], out)
    copy_in(out, config.path("presentation", "deck.pptx"))
    return {"slides": len(t["slides"]), "questions": len(t["questions"])}


def step_deck_pdf(ctx: Context) -> dict:
    work = scratch_dir("phase10-deck")
    shutil.copyfile(config.path("presentation", "deck.pptx"), work / "deck.pptx")
    run_in_scratch(["soffice", f"-env:UserInstallation=file://{work}/lo-profile", "--headless", "--convert-to", "pdf",
                    "--outdir", str(work), str(work / "deck.pptx")], cwd=work, timeout=150)
    copy_in(work / "deck.pdf", config.path("presentation", "deck.pdf"))
    return {"pdf": True}


# ------------------------------------------------------------------------------------------
# 4. Replay check, README, deliverables
# ------------------------------------------------------------------------------------------


def step_replay_prepare(ctx: Context) -> dict:
    if PK.in_replay_copy():
        write_json(R("replay.json"), {"skipped": "replay copy"})
        return {"skipped": True}
    base = config.path(PK.PK()["replay_dir"])
    n = len([p for p in base.iterdir() if p.is_dir()]) + 1 if base.exists() else 1
    attempt = f"a{n}"
    info = PK.prepare_copy(attempt)
    calls_before, _req = PK.calls_count(attempt)
    write_json(R("replay.json"), {"attempt": attempt, **info, "calls_before": calls_before})
    return info


def step_replay_run(ctx: Context) -> dict:
    if PK.in_replay_copy():
        return {"skipped": True}
    attempt = read_json(R("replay.json"))["attempt"]
    cp = ctx.get_checkpoint(None) or {"results": []}
    done = {r["phase"] for r in cp["results"]}
    for ph in PK.REPLAY_STEPS:
        if ph in done:
            continue
        left = ctx.time_left() - 15
        if left < 105:
            ctx.checkpoint(cp)
            raise StepPartial()
        cp["results"].append(PK.validate_copy(attempt, ph, min(160.0, left)))
        ctx.checkpoint(cp)
    write_json(R("replay_run.json"), {"attempt": attempt, **cp, "seconds": sum(r["seconds"] for r in cp["results"])})
    return {"phases": len(cp["results"]), "ok": sum(1 for r in cp["results"] if r.get("ok"))}


def step_replay_compare(ctx: Context) -> dict:
    if PK.in_replay_copy():
        return {"skipped": True}
    rep = read_json(R("replay.json"))
    run = read_json(R("replay_run.json"))
    out = PK.compare(rep["attempt"], run["results"], int(rep.get("calls_before", 0)), set(outputs()))
    out["minutes"] = round(run["seconds"] / 60, 1)
    write_json(R("replay_check.json"), out)
    return {"share": out["share"], "requests": out["provider_requests"], "mismatches": len(out["mismatches"])}


def step_readme(ctx: Context) -> dict:
    rp = read_json(R("replay_check.json"), None)
    PK.update_readme(rp)
    return {"replay": bool(rp)}


def decisions_log() -> list[dict]:
    return [d for d in read_jsonl(config.path("results", "logs", "decisions.jsonl")) if int(d.get("phase", -1)) == PHASE]


def step_summary(ctx: Context) -> dict:
    x = read_json(A("exploratory.json"))
    d = read_json(R("drafts_final.json"))
    parts = read_json(R("report_parts.json"))
    refs = read_json(R("references_check.json"), {}) or {}
    rp = read_json(R("replay_check.json"), None)
    from src.report.memoria import spend_by_provider

    calls = [c for c in read_jsonl(config.path("results", "logs", "calls.jsonl")) if str(c.get("run_id", "")).startswith("p10-")
             and not c.get("cache_hit")]
    out = {"exploratory": {**x["meta"], "dominated": sum(dd["dominated"] for dd in x["dominance"]), "pairs": len(x["dominance"]),
                           "refined_support": x["refined_hypothesis"]["support"], "headline": x["headline"],
                           "verdict_line": x["verdict_line"]},
           "drafts": {"model": d["model"], "fallbacks": d["fallbacks"], "attempts": d["attempts"], "questions": len(d["qbank"])},
           "report": {"parts": len(parts["parts"]), "cited": parts["cited"],
                      "words": len(config.path("report", "final_report.md").read_text(encoding="utf-8").split())},
           "references": {"entries": len(RF.load_bib()), "cited": len(parts["cited"]), "unresolved": refs.get("unresolved"),
                          "skipped": refs.get("skipped")},
           "presentation": {"slides": len(PR.TITLES), "exploratory_slides": sorted(PR.EXPLORATORY_SLIDES),
                            "demo": read_json(R("demo.json"))["demo"]},
           "replay": rp and {k: rp[k] for k in ("attempt", "hashes", "reproduced", "share", "provider_requests", "minutes")},
           "deliverables": PK.deliverables(),
           "spend_usd": {"phase10": {"anthropic": sum(float(c.get("cost_usd") or 0) for c in calls if c.get("provider") == "anthropic"),
                                     "openai": sum(float(c.get("cost_usd") or 0) for c in calls if c.get("provider") == "openai")},
                         "total": spend_by_provider()},
           "decisions": [{"id": dd.get("id"), "step": dd.get("step"), "reason": dd.get("reason")} for dd in decisions_log()]}
    write_json(R("summary.json"), out)
    return {"fallbacks": len(d["fallbacks"])}


def step_tests(ctx: Context) -> dict:
    tests = run_pytest(PHASE, f"not ({LATE_TESTS})", ctx.mode, timeout=165)
    status = "pass" if tests and all(t["outcome"] in ("passed", "skipped") for t in tests.values()) else "fail"
    if status == "pass" and gate_status() == "degraded":
        status = "degraded"
    write_json(R("tests.json"), {"status": status, "tests": tests})
    if status == "fail":
        raise RuntimeError(f"validation tests failed: {[k for k, t in tests.items() if t['outcome'] == 'failed']}")
    return {"tests": len(tests), "status": status}


def gate_status() -> str:
    """`degraded` when a floor of `gates` in experiments.yaml was set below its target by a recorded decision."""
    g = (config.experiments_cfg().get("gates") or {}).get("replay_hashes")
    rp = read_json(R("replay_check.json"), None)
    if g and rp and rp["share"] < float(g.get("target", 1.0)):
        return "degraded"
    return "pass"


# ------------------------------------------------------------------------------------------
# 5. Package and gate
# ------------------------------------------------------------------------------------------


def step_package(ctx: Context) -> dict:
    if PK.in_replay_copy():
        write_json(R("package.json"), {"skipped": "replay copy"})
        return {"skipped": True}
    cp = ctx.get_checkpoint({"synced": False, "next": 0})
    if not cp["synced"]:
        from src.gitsync import sync

        res = sync("Phase 10: report, presentation and deliverables (history saved before the shareable zip)")
        cp["synced"] = True
        cp["sync"] = {k: res.get(k) for k in ("head", "committed", "pushed", "reason")}
        write_json(W("zip_members.json"), {"members": PK.zip_members()})
        ctx.checkpoint(cp)
        if ctx.time_left() < 60:
            raise StepPartial()
    members = read_json(W("zip_members.json"))["members"]
    cp["next"] = PK.write_zip(members, int(cp["next"]), time.time() + max(10.0, ctx.time_left() - 25))
    ctx.checkpoint(cp)
    if cp["next"] < len(members):
        raise StepPartial()
    out = {"members": len(members), "bytes": PK.zip_path().stat().st_size, "sync": cp.get("sync")}
    write_json(R("package.json"), out)
    return out


INPUTS = ["results/results.sqlite", "configs/analysis_plan.yaml", "configs/experiments.yaml", "report/analysis/verdicts.json",
          "results/phase07/stats.json", "report/references.bib", "prompts/report_draft_v1.md", "prompts/speaker_notes_v1.md",
          "prompts/question_bank_v1.md"]


def outputs() -> list[str]:
    outs = ["report/analysis/" + f for f in ("exploratory.json", "exploratory_contrasts.csv", "generation_dominance.csv",
                                             "tokens_by_config.csv", "exploratory_statements.json", "report_facts.json")]
    outs += [f"report/figures/{k}.png" for k in ("p10_generation", "p10_within_gpt6", "p10_tokens")]
    outs += [f"report/sections/{k}.md" for k in RC()["framing_sections"]]
    outs += ["report/final_report.md", "report/final_report.docx", "report/final_report.pdf"]
    outs += ["presentation/" + f for f in ("deck.md", "speaker_notes.md", "question_bank.md", "demo_script.md", "deck.pptx", "deck.pdf")]
    outs += ["dashboard/static_dashboard.html", "dashboard/app.py", "src/dashboard/static.py", "src/dashboard/exploratory_view.py"]
    outs += ["results/phase10/" + f for f in ("figures.json", "slides.json", "drafts_final.json", "report_parts.json", "demo.json",
                                             "summary.json")]
    outs += ["report/memoria/built/memoria.md", "report/memoria/built/CAS_project_memoria.docx",
             "report/memoria/built/CAS_project_memoria.pdf", "results/gates/phase10.json"]
    return outs


def step_gate(ctx: Context) -> dict:
    from src.guards import write_gate

    base_t = read_json(R("tests.json"), {}) or {}
    late = run_pytest(PHASE, LATE_TESTS, ctx.mode, timeout=165)
    tests = {**(base_t.get("tests") or {}), **late}
    ok = bool(tests) and all(t["outcome"] in ("passed", "skipped") for t in tests.values())
    status = ("degraded" if gate_status() == "degraded" else "pass") if ok else "fail"
    s = read_json(R("summary.json"))
    rp = s.get("replay") or {}
    measured = {"exploratory_tests": s["exploratory"]["family_size"], "dominated": s["exploratory"]["dominated"],
                "refined_support": s["exploratory"]["refined_support"], "fallbacks": s["drafts"]["fallbacks"],
                "questions": s["drafts"]["questions"], "report_words": s["report"]["words"],
                "replay_share": rp.get("share"), "replay_requests": rp.get("provider_requests"),
                "unresolved_references": s["references"]["unresolved"]}
    notes = [f"unresolved references (listed in the log): {', '.join(s['references']['unresolved'] or []) or 'none'}"]
    gate = write_gate(PHASE, status, tests, measured=measured, thresholds={"replay_hashes": 1.0}, notes=notes, run_id=ctx.run_id)
    lines = [f"exploratory analysis: {s['exploratory']['family_size']} tests with Holm within the family; "
             f"{s['exploratory']['dominated']} of {s['exploratory']['pairs']} older-generation pairs dominated; refined hypothesis "
             f"{s['exploratory']['refined_support']}",
             f"drafts by the utility model: fallbacks used for {', '.join(s['drafts']['fallbacks']) or 'none'}",
             f"end-to-end replay: {rp.get('reproduced')} of {rp.get('hashes')} content hashes reproduced, "
             f"{rp.get('provider_requests')} provider requests"]
    lines += [f"{dd['id']} (taken by the run, {dd['step']}): {dd['reason']}" for dd in s.get("decisions", [])]
    record_decisions(PHASE, lines)
    write_manifest(ctx, INPUTS, outputs())
    if not ok:
        raise RuntimeError(f"gate failed: {[k for k, t in tests.items() if t['outcome'] == 'failed']}")
    return {"status": gate["status"], "tests": len(tests)}


def steps() -> list[Step]:
    out = [Step("exploratory", run=step_exploratory, after=[], min_seconds=90),
           Step("dashboard", run=step_dashboard, after=["exploratory"], min_seconds=60),
           Step("facts", run=step_facts, after=["exploratory"], min_seconds=20)]
    prev = "facts"
    for a in range(int(RC()["attempts"])):
        out += batch_task(PHASE, f"drafts_a{a}", build_drafts(a), after=[prev])
        out.append(Step(f"drafts_check_{a}", run=step_drafts_check(a), after=[f"drafts_a{a}_retry"]))
        prev = f"drafts_check_{a}"
    out += [Step("drafts_final", run=step_drafts_final, after=[prev]),
            Step("references", run=step_references, after=["drafts_final"], min_seconds=60),
            Step("report", run=step_report, after=["references", "dashboard"], min_seconds=120),
            Step("report_pdf", run=step_report_pdf, after=["report"], min_seconds=140),
            Step("presentation", run=step_presentation, after=["drafts_final"], min_seconds=60),
            Step("deck_pdf", run=step_deck_pdf, after=["presentation"], min_seconds=120),
            Step("replay_prepare", run=step_replay_prepare, after=["report_pdf", "deck_pdf"], min_seconds=90),
            Step("replay_run", run=step_replay_run, after=["replay_prepare"], min_seconds=100),
            Step("replay_compare", run=step_replay_compare, after=["replay_run"], min_seconds=60),
            Step("readme", run=step_readme, after=["replay_compare"]),
            Step("summary", run=step_summary, after=["readme"], min_seconds=20),
            Step("tests", run=step_tests, after=["summary"], min_seconds=160),
            Step("memoria", run=memoria_step(PHASE), after=["tests"], min_seconds=120),
            Step("package", run=step_package, after=["memoria"], min_seconds=120),
            Step("gate", run=step_gate, after=["package"], min_seconds=150)]
    return out
