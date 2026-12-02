"""Phase 11 - deliverables (steps 11-16 of the phase plan), built on the Phase 10 modules.

Steps: exploratory analysis with the generation cost and the whole-layer configurations (`p10_*` tables, statements and
figures rebuilt as shared outputs; the figure of the four-model comparison) -> dashboard (the Phase 9 views with the new
configurations and the generation cost only, the Phase 10 view, the view "Document vs whole layer (four models)") ->
facts sheet and the 10 slides -> drafts of the report's framing sections, the speaker notes and the question bank by the
utility model (Message Batches; placeholders only; at most two regenerations of the failing parts, then the rule-based
fallback) -> final drafts -> reference check -> report (Markdown, Word, PDF; section 8.3, Appendix K) -> presentation
(deck.md, speaker notes, question bank, demo script, deck.pptx and PDF) -> replay check in a clean copy (Phases 0-10
validated, then the Phase 11 tests) -> README -> memoria data -> summary -> validation tests -> memoria -> package
(git-sync, then the zip) -> gate.

The cost of a configuration is its generation cost only; the pre-registered cost model appears only where the H1
verdict rule needs it (memoria section 10, report Appendix K, a note in the dashboard's Verdicts view).
"""
from __future__ import annotations

import json
import shutil
import time

import pandas as pd

from src import config
from src.analysis import exploratory as X
from src.io_safe import copy_in, overwrite_in_place, read_json, read_jsonl, scratch_dir, write_json
from src.llm import make_request
from src.phases import phase02 as p2
from src.phases import phase10 as p10
from src.phases.batching import batch_task, load_results, work_dir
from src.phases.common import memoria_step, record_decisions, results_dir, run_pytest, write_manifest
from src.prompts import render
from src.report import deck11 as K
from src.report import draft as DR
from src.report import package as PK
from src.report import presentation as PR
from src.report import references as RF
from src.report import textcheck as TC
from src.runner import Context, Step, StepPartial

PHASE = 11
PROMPTS = {"report": "report_draft_v2", "notes": "speaker_notes_v2", "qbank": "question_bank_v2"}
LATE_TESTS = "memoria or package or deliverables or earlier_phases or replay"


def R(name: str):
    return results_dir(PHASE) / name


def W(name: str):
    return work_dir(PHASE) / name


def A(name: str):
    return config.path("report", "analysis", name)


# ------------------------------------------------------------------------------------------
# 11. Exploratory analysis; 12. dashboard
# ------------------------------------------------------------------------------------------


def step_exploratory(ctx: Context) -> dict:
    import sqlite3

    x = X.compute()
    write_json(A("exploratory.json"), x)
    tabs = X.tables(x)
    p10.write_csv(tabs["p10_exploratory_contrasts"], A("exploratory_contrasts.csv"))
    p10.write_csv(p10.flat(tabs["p10_generation_dominance"]), A("generation_dominance.csv"))
    p10.write_csv(tabs["p10_tokens"], A("tokens_by_config.csv"))
    write_json(A("exploratory_statements.json"), {"label": "exploratory", "rules": p10.RULES, "statements": x["statements"]})
    work = scratch_dir("phase11-sqlite")
    p = work / "results.sqlite"
    for f in (p, work / "results.sqlite-journal"):
        if f.exists():
            f.unlink()  # scratch, outside the project folder
    shutil.copyfile(config.path("results", "results.sqlite"), p)
    con = sqlite3.connect(str(p))
    for name, df in tabs.items():
        con.execute(f'DROP TABLE IF EXISTS "{name}"')
        p10.flat(df).to_sql(name, con, index=False)
    con.commit()
    con.execute("VACUUM")
    con.close()
    copy_in(p, config.path("results", "results.sqlite"))
    fd = X.figure_data(x)
    fw = scratch_dir("phase11-figures")
    paths = X.draw(fd, fw)
    figs = {}
    for k, src in paths.items():
        copy_in(src, config.path("report", "figures", f"{k}.png"))
        figs[k] = {"path": f"report/figures/{k}.png", "data_sha256": X.figure_hashes(fd)[k]}
    kd = K.figure_data()
    K.draw_figure(kd, fw / "p11_whole_layer.png")
    copy_in(fw / "p11_whole_layer.png", config.path(K.FIGURE))
    figs["p11_whole_layer"] = {"path": K.FIGURE, "data_sha256": K.figure_hash(kd)}
    write_json(R("figures.json"), {"figures": figs})
    return {"contrasts": len(x["contrasts"]), "family": x["meta"]["family_size"], "verdicts": x["meta"]["verdict_counts"]}


def extras() -> list[dict]:
    from src.dashboard import extension as E
    from src.dashboard import static as S

    return [x for x in (S.extra_view(), E.extra_view()) if x]


def step_dashboard(ctx: Context) -> dict:
    from src.dashboard import extension as E
    from src.dashboard import static as S
    from src.phases import phase09 as p9

    write_json(R("views.json"), E.views11())
    v = read_json(R("views.json"))  # the page is built from the stored views, as its test rebuilds it
    text = S.build_html(v, p9.plotly_js(), extras())
    work = scratch_dir("phase11-html")
    tmp = work / "static_dashboard.html"
    tmp.write_text(text, encoding="utf-8")
    copy_in(tmp, config.path("dashboard", "static_dashboard.html"))
    return {"bytes": len(text.encode("utf-8")), "runs": len(v["meta"]["runs"])}


# ------------------------------------------------------------------------------------------
# 13-14. Facts, slides and the drafts of the utility model
# ------------------------------------------------------------------------------------------


def facts() -> dict:
    return read_json(A("report_facts.json"))


def step_facts(ctx: Context) -> dict:
    f = DR.build_facts()
    write_json(A("report_facts.json"), f)
    slides = K.slide_specs(f)
    bad = PR.slide_problems(slides, f)
    if bad:
        raise RuntimeError(f"slide content: {bad[:5]}")
    write_json(R("slides.json"), {"slides": slides})
    return {"values": len(f["values"]), "statements": len(f["statements"]), "slides": len(slides)}


def step_slides_update(ctx: Context) -> dict:
    """The updated texts of slides 5, 7, 8 and 10 of the Claude Slides deck (`presentation/slides_update.md`)."""
    f = facts()
    for s in K.slides_update_specs(f):
        bad = [p for x in s["content"] + [s["footer"], s["notes"]] for p in TC.problems(x, f) if "exploratory" not in p]
        if bad:
            raise RuntimeError(f"slide {s['slide']} update: {bad[:3]}")
    overwrite_in_place(config.path("presentation", "slides_update.md"), K.slides_update_md(f))
    return {"slides": [s["slide"] for s in K.slides_update_specs(f)]}


def slides_raw() -> list[dict]:
    return read_json(R("slides.json"))["slides"]


def qbank_schema() -> dict:
    return p2.obj({"questions": p2.arr(p2.obj({"theme": {"type": "string", "enum": [t[0] for t in K.THEMES]},
                                               "question": p2.S, "answer": p2.S,
                                               "slides": p2.arr({"type": "integer"}), "dashboard_view": p2.S}))})


def view_titles() -> list[str]:
    from src.dashboard import data as D
    from src.dashboard import exploratory_view as XV
    from src.dashboard import extension as E

    return [t for _i, t, _p in D.VIEWS] + [XV.TITLE, E.TITLE]


def report_request(a: int, fb: list[dict]):
    rc = p10.RC()
    want = [k for k in rc["framing_sections"] if a == 0 or k in {x["id"] for x in fb}]
    secs = [{"id": k, "min_words": rc["framing_sections"][k][1], "max_words": rc["framing_sections"][k][2],
             "brief": DR.FRAMING[k]} for k in want]
    system, user = render(PROMPTS["report"], facts=DR.prompt_facts(facts()), sections=secs, feedback=fb if a else [])
    return make_request("utility", PROMPTS["report"], system, user, schema=p10.report_schema(), schema_name="report_sections",
                        max_output_tokens=int(rc["draft_output_cap"]) * 2, sample_index=a, processing="batch",
                        template_ref={"phase": PHASE, "part": "report", "attempt": a})


def notes_request(a: int, fb: list[dict]):
    pc = p10.PC()
    sl = slides_raw()
    want = [s["number"] for s in sl if a == 0 or str(s["number"]) in {str(x["id"]) for x in fb}]
    system, user = render(PROMPTS["notes"], facts=DR.prompt_facts(facts()), slides=sl, wanted=want, feedback=fb if a else [])
    return make_request("utility", PROMPTS["notes"], system, user, schema=p10.notes_schema(), schema_name="speaker_notes",
                        max_output_tokens=int(pc["notes_output_cap"]) * 2, sample_index=a, processing="batch",
                        template_ref={"phase": PHASE, "part": "notes", "attempt": a})


def qbank_request(a: int, fb: list[dict]):
    pc = p10.PC()
    system, user = render(PROMPTS["qbank"], facts=DR.prompt_facts(facts()), slides=slides_raw(), views=view_titles(),
                          themes=[{"id": t, "text": d} for t, d in K.THEMES], required=K.REQUIRED,
                          n_min=pc["questions"][0], n_max=pc["questions"][1], feedback=fb if a else [])
    return make_request("utility", PROMPTS["qbank"], system, user, schema=qbank_schema(), schema_name="question_bank",
                        max_output_tokens=int(pc["questions_output_cap"]) * 2, sample_index=a, processing="batch",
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


COST_WORDS = ("CHF", "total cost")


def cost_problems(text: str) -> list[str]:
    low = text.lower()
    return [f"cost wording not allowed (the cost of a configuration is its generation cost): '{w}'"
            for w in COST_WORDS if w.lower() in low]


def note_problems(n: int, text: str, f: dict) -> list[str]:
    out = TC.problems(text, f, words=p10.NOTE_WORDS) + cost_problems(text)
    low = text.lower()
    if n in K.VERDICT_SLIDES and "pre-registered" not in low and "preregistered" not in low:
        out.append("the note must say that the pre-registered verdict is shown unchanged")
    if n == 10 and "exploratory" not in low:
        out.append("the note must say that the main message comes from an exploratory analysis")
    return out


def qbank_eval(qs: list[dict], f: dict) -> tuple[list[str], dict[int, list[str]]]:
    pc = p10.PC()
    per: dict[int, list[str]] = {}
    for i, q in enumerate(qs):
        p = TC.problems(q["answer"], f, words=p10.ANSWER_WORDS) + cost_problems(q["answer"])
        if any(s < 1 or s > len(K.TITLES) for s in q["slides"]):
            p.append(f"slide numbers must be between 1 and {len(K.TITLES)}")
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
    for r in K.REQUIRED:
        if r not in have:
            bank.append(f"required question missing or invalid: {r}")
    themes = {q["theme"] for q in ok}
    for t, _d in K.THEMES:
        if t not in themes:
            bank.append(f"theme {t} has no valid question")
    return bank, per


def state() -> dict:
    return read_json(W("drafts.json"), {}) or {"report": {}, "notes": {}, "qbank": None}


def report_problems(sid: str, text: str, f: dict, bib: dict) -> list[str]:
    lim = p10.RC()["framing_sections"][sid]
    return TC.problems(text, f, bib=bib, words=(lim[1], lim[2]), cite=True) + cost_problems(text)


def step_drafts_check(a: int):
    def run(ctx: Context) -> dict:
        f = facts()
        bib = RF.load_bib()
        st = state() if a > 0 else {"report": {}, "notes": {}, "qbank": None}
        res = load_results(PHASE, f"drafts_a{a}")
        rc = p10.RC()
        for sid, e in st["report"].items():
            e["problems"] = report_problems(sid, e["text"], f, bib)
        for k, e in st["notes"].items():
            e["problems"] = note_problems(int(k), e["text"], f)
        if st["qbank"]:
            bank, per = qbank_eval(st["qbank"]["questions"], f)
            st["qbank"].update({"bank": bank, "per": {str(i): v for i, v in per.items()}, "score": len(bank) + len(per)})
        rep = p2.ok_parsed(res, "report") or {}
        for s in rep.get("sections", []):
            sid, text = s["id"], s["text"].strip()
            probs = report_problems(sid, text, f, bib)
            cur = st["report"].get(sid)
            if cur is None or len(probs) < len(cur["problems"]) or (cur["problems"] and len(probs) <= len(cur["problems"])):
                st["report"][sid] = {"text": text, "attempt": a, "problems": probs}
        nts = p2.ok_parsed(res, "notes") or {}
        for n in nts.get("notes", []):
            k = str(int(n["slide"]))
            if not 1 <= int(k) <= len(K.TITLES):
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
                       + [{"id": str(n), "problems": ["no note"]} for n in range(1, len(K.TITLES) + 1) if str(n) not in st["notes"]],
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


def fallback_note(s: dict) -> str:
    text = f"On this slide, {s['title'][0].lower() + s['title'][1:]}. " + " ".join(b if b.endswith(".") else b + "." for b in s["bullets"])
    if s["number"] in K.VERDICT_SLIDES and "pre-registered" not in text.lower():
        text += " The pre-registered verdict is shown unchanged."
    if s["number"] == 10 or (s["exploratory"] and "exploratory" not in text.lower()):
        text += " The main message comes from an exploratory analysis of the same test results, defined after the confirmatory analysis."
    return text


def step_drafts_final(ctx: Context) -> dict:
    from src.llm import resolved_model

    st = state()
    model = resolved_model("utility", config.models_cfg())
    rc = p10.RC()
    rep, fallbacks = {}, []
    for sid in rc["framing_sections"]:
        e = st["report"].get(sid)
        if e and not e["problems"]:
            rep[sid] = {"text": e["text"], "attempt": e["attempt"], "source": "utility model"}
        else:
            rep[sid] = {"text": DR.FALLBACK[sid], "attempt": None, "source": "fallback",
                        "problems": (e or {}).get("problems", ["no draft"])}
            fallbacks.append(f"report:{sid}")
        head = (f"<!-- {rc['framing_sections'][sid][0]}. Drafted by {model} with prompt {PROMPTS['report']} (attempt "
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
    for r in K.REQUIRED:
        if r not in have:
            th = K.REQUIRED_THEME[r]
            qs.append({"theme": th, "question": r, "answer": K.FALLBACK_ANSWERS[r],
                       "slides": [6, 10] if th in ("preregistration", "validity") else [8] if th in ("results", "tokens_cost") else [5],
                       "dashboard_view": "", "source": "fallback"})
            fallbacks.append(f"question:{r}")
    order = {t: i for i, (t, _d) in enumerate(K.THEMES)}
    qs.sort(key=lambda x: order[x["theme"]])
    for i, x in enumerate(qs, start=1):
        x["n"] = i
    out = {"model": model, "prompts": PROMPTS, "report": rep, "notes": notes, "qbank": qs, "fallbacks": fallbacks,
           "attempts": {"report": sorted({v["attempt"] for v in rep.values() if v["attempt"] is not None}),
                        "qbank": q.get("attempt")}}
    write_json(R("drafts_final.json"), out)
    return {"fallbacks": fallbacks, "questions": len(qs)}


# ------------------------------------------------------------------------------------------
# 13-14. References, report, presentation
# ------------------------------------------------------------------------------------------


def step_references(ctx: Context) -> dict:
    bib = RF.load_bib()
    if PK.in_replay_copy():
        write_json(R("references_check.json"), {"skipped": "replay copy (no network check)", "keys": sorted(bib)})
        return {"skipped": True}
    res = RF.check_links(sorted(bib), bib, float(p10.RC()["reference_timeout_seconds"]),
                         deadline=time.time() + max(10.0, ctx.time_left() - 20))
    write_json(R("references_check.json"), {"links": res, "unresolved": [r["key"] for r in res if not r["resolved"]]})
    return {"checked": len(res), "unresolved": sum(1 for r in res if not r["resolved"])}


def step_report(ctx: Context) -> dict:
    from src.report import build_report as BR

    return BR.build_md_docx(facts(), phase=PHASE)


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
    overwrite_in_place(config.path("presentation", "question_bank.md"), PR.qbank_md(t["questions"], t["slides"], K.THEMES))
    demo = K.demo_cases()
    write_json(R("demo.json"), {"demo": demo})
    overwrite_in_place(config.path("presentation", "demo_script.md"), K.demo_md(demo, p10.PC()["demo_minutes"]))
    work = scratch_dir("phase11-deck")
    out = work / "deck.pptx"
    PR.build_pptx(t["slides"], t["notes"], out)
    copy_in(out, config.path("presentation", "deck.pptx"))
    return {"slides": len(t["slides"]), "questions": len(t["questions"])}


def step_deck_pdf(ctx: Context) -> dict:
    from src.io_safe import run_in_scratch

    work = scratch_dir("phase11-deck")
    shutil.copyfile(config.path("presentation", "deck.pptx"), work / "deck.pptx")
    run_in_scratch(["soffice", f"-env:UserInstallation=file://{work}/lo-profile", "--headless", "--convert-to", "pdf",
                    "--outdir", str(work), str(work / "deck.pptx")], cwd=work, timeout=150)
    copy_in(work / "deck.pdf", config.path("presentation", "deck.pdf"))
    return {"pdf": True}


# ------------------------------------------------------------------------------------------
# 15. Replay check, README
# ------------------------------------------------------------------------------------------


def step_replay_prepare(ctx: Context) -> dict:
    if PK.in_replay_copy():
        write_json(R("replay.json"), {"skipped": "replay copy"})
        return {"skipped": True}
    base = config.path(PK.PK()["replay_dir"])
    n = len([p for p in base.iterdir() if p.is_dir()]) + 1 if base.exists() else 1
    attempt = f"a{n}"
    while (base / attempt).exists():
        n += 1
        attempt = f"a{n}"
    cp = ctx.get_checkpoint(None)
    if cp and cp.get("attempt"):
        raise RuntimeError(f"an earlier preparation of {cp['attempt']} was interrupted; a new attempt id is needed")
    ctx.checkpoint({"attempt": attempt})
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
    for ph in PK.replay_steps(PHASE):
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


# ------------------------------------------------------------------------------------------
# 16. Memoria data, summary, tests, memoria, package, gate
# ------------------------------------------------------------------------------------------


def decisions_log() -> list[dict]:
    return [d for d in read_jsonl(config.path("results", "logs", "decisions.jsonl")) if int(d.get("phase", -1)) == PHASE]


def memoria_data() -> dict:
    s = read_json(R("stats.json"))
    budget = read_json(R("budget.json"))
    pilot = read_json(R("pilot_report.json"))
    pv = read_json(R("pilot_validation.json"), {}) or {}
    add = read_json(R("addendum.json"))
    cons = read_json(R("consistency.json"))
    rel = read_json(R("reliability_test.json"))
    plan = config.load_yaml(str(config.path("configs", "analysis_plan_addendum.yaml")))
    ext = config.experiments_cfg()["extension"]
    m = pd.read_csv(R("metrics_by_config.csv"))
    labels = {"4.1m": "GPT-4.1 mini", "5.4m": "GPT-5.4 mini", "6L": "GPT-6 Luna", "6S": "GPT-6 Sol"}
    order = {"4.1m": 0, "5.4m": 1, "6L": 2, "6S": 3}
    m["_o"] = m["model_key"].map(order) * 2 + (m["knowledge"] != "document").astype(int)
    m = m.sort_values(["split", "_o"])
    metrics = [{"run_name": r["run_name"], "split": r["split"], "model_label": labels.get(r["model_key"], r["model_key"]),
                "knowledge": "document only" if r["knowledge"] == "document" else "document + whole layer",
                **{k: (None if pd.isna(r[k]) else float(r[k])) for k in ("acceptable", "defect_free", "qi", "jis",
                                                                       "gen_cost_common_per_reply", "gen_cost_common_per_acceptable")}}
               for _i, r in m.iterrows()]
    f = facts()
    tests = [{k: t.get(k) for k in ("id", "group", "contrast", "endpoint", "estimate", "ci", "p", "p_holm", "result",
                                    "robustness", "statistic", "df")} for t in s["family"]]
    st = [f["statements"][f"add.{t['id']}"]["text"] for t in s["family"]]
    emails = {sp: int(m[(m["split"] == sp)]["n"].max()) for sp in ("test", "test_stress")}
    tok = s["secondary"]["tokens"]
    f6s = next((t for t in tok if t["run_name"].startswith("F-6S/")), {})
    new = sorted(set(m[m["phase"] == 11]["config_id"]))
    planned = sum(1 for c in ext["pilot_configs"]) * int(pilot.get("emails", 20) if isinstance(pilot.get("emails"), int) else 20)
    return {"final_layer": X.final_layer(X.connect()), "new_configs": new,
            "configs": [{"config_id": c, "effort": "temperature 0 (no reasoning)" if c.startswith("F-4.1m")
                         else f"{ext['configurations'][c]['effort']} reasoning effort"} for c in new],
            "emails": emails, "addendum": {"written": add["written"], "sha256": add["sha256"]},
            "n_tests": s["n_tests"], "alpha": s["alpha"], "margin": s["margin"], "resamples": s["bootstrap"]["resamples"],
            "pilot": {"emails": 20, "planned": planned, "valid": int(sum(c.get("valid", 0) for c in pilot["configs"].values()))},
            "budget": {k: budget.get(k) for k in ("projection_main_usd", "projection_all_usd", "headroom", "cap_usd")}
            | {"secondary_run": bool(budget.get("secondary", False))},
            "metrics": metrics, "tests": tests, "statements": st, "deviations": s.get("deviations", []),
            "ratios": s["secondary"]["cost"]["ratios"], "tokens": tok, "consistency": cons, "reliability": rel,
            "e1_summary": f["statements"]["add.E1.summary"]["text"], "e2_summary": f["statements"]["add.E2.summary"]["text"],
            "ratio_f6s_f6l": next(r["per_reply"] for r in s["secondary"]["cost"]["ratios"] if r["b"].startswith("F-6L")),
            "f6s_reasoning": f6s.get("reasoning", 0.0), "pilot_validation": pv.get("status"),
            "decisions": [{"id": d.get("id"), "step": d.get("step"), "reason": d.get("reason")} for d in decisions_log()]}


def step_memoria_data(ctx: Context) -> dict:
    d = memoria_data()
    write_json(R("memoria_data.json"), d)
    return {"tests": len(d["tests"]), "metrics": len(d["metrics"])}


def step_summary(ctx: Context) -> dict:
    x = read_json(A("exploratory.json"))
    d = read_json(R("drafts_final.json"))
    parts = read_json(R("report_parts.json"))
    refs = read_json(R("references_check.json"), {}) or {}
    rp = read_json(R("replay_check.json"), None)
    s = read_json(R("stats.json"))
    from src.report.memoria import spend_by_provider

    calls = [c for c in read_jsonl(config.path("results", "logs", "calls.jsonl")) if str(c.get("run_id", "")).startswith("p11-")
             and not c.get("cache_hit")]
    out = {"addendum": [{k: t.get(k) for k in ("id", "contrast", "endpoint", "estimate", "ci", "p_holm", "result", "robustness")}
                        for t in s["family"]],
           "exploratory": {**x["meta"], "dominated": sum(dd["dominated"] for dd in x["dominance"]), "pairs": len(x["dominance"]),
                           "refined_support": x["refined_hypothesis"]["support"], "verdict_line": x["verdict_line"]},
           "drafts": {"model": d["model"], "prompts": d["prompts"], "fallbacks": d["fallbacks"], "attempts": d["attempts"],
                      "questions": len(d["qbank"])},
           "report": {"parts": len(parts["parts"]), "cited": parts["cited"],
                      "words": len(config.path("report", "final_report.md").read_text(encoding="utf-8").split())},
           "references": {"entries": len(RF.load_bib()), "cited": len(parts["cited"]), "unresolved": refs.get("unresolved"),
                          "skipped": refs.get("skipped")},
           "presentation": {"slides": len(K.TITLES), "exploratory_slides": sorted(K.EXPLORATORY_SLIDES),
                            "verdict_slides": sorted(K.VERDICT_SLIDES), "demo": read_json(R("demo.json"))["demo"]},
           "replay": rp and {k: rp[k] for k in ("attempt", "hashes", "reproduced", "share", "provider_requests", "minutes")},
           "deliverables": PK.deliverables(),
           "spend_usd": {"phase11": {"anthropic": sum(float(c.get("cost_usd") or 0) for c in calls if c.get("provider") == "anthropic"),
                                     "openai": sum(float(c.get("cost_usd") or 0) for c in calls if c.get("provider") == "openai")},
                         "total": spend_by_provider()},
           "decisions": [{"id": dd.get("id"), "step": dd.get("step"), "reason": dd.get("reason")} for dd in decisions_log()]}
    write_json(R("summary.json"), out)
    return {"fallbacks": len(d["fallbacks"])}


def gate_status() -> str:
    g = (config.experiments_cfg().get("gates") or {}).get("replay_hashes")
    rp = read_json(R("replay_check.json"), None)
    if g and rp and rp["share"] < float(g.get("target", 1.0)):
        return "degraded"
    return "pass"


def step_tests(ctx: Context) -> dict:
    tests = run_pytest(PHASE, f"not ({LATE_TESTS})", ctx.mode, timeout=170)
    status = "pass" if tests and all(t["outcome"] in ("passed", "skipped") for t in tests.values()) else "fail"
    if status == "pass" and gate_status() == "degraded":
        status = "degraded"
    write_json(R("tests.json"), {"status": status, "tests": tests})
    if status == "fail":
        raise RuntimeError(f"validation tests failed: {[k for k, t in tests.items() if t['outcome'] == 'failed']}")
    return {"tests": len(tests), "status": status}


def step_package(ctx: Context) -> dict:
    if PK.in_replay_copy():
        write_json(R("package.json"), {"skipped": "replay copy"})
        return {"skipped": True}
    cp = ctx.get_checkpoint({"synced": False, "next": 0})
    if not cp["synced"]:
        from src.gitsync import sync

        res = sync("Phase 11: whole-layer comparison across the four models - deliverables (history saved before the shareable zip)")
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


INPUTS = ["results/results.sqlite", "configs/analysis_plan.yaml", "configs/analysis_plan_addendum.yaml",
          "configs/experiments.yaml", "report/analysis/verdicts.json", "results/phase11/stats.json", "report/references.bib",
          "prompts/report_draft_v2.md", "prompts/speaker_notes_v2.md", "prompts/question_bank_v2.md"]


def experiment_outputs() -> list[str]:
    """The outputs of the experiment steps (pilot, budget, addendum, test generation, reviews, statistics)."""
    root = config.project_root()
    outs = ["configs/analysis_plan_addendum.yaml"]
    outs += ["results/phase11/" + f for f in ("entry.json", "pilot_report.json", "pilot_validation.json", "budget.json",
                                             "addendum.json", "unlock.json", "consistency.json", "reliability_test.json",
                                             "stats.json", "metrics_by_config.csv", "metrics_by_query_type.csv",
                                             "metrics_by_situation.csv")]
    outs += sorted(str(p.relative_to(root)).replace("\\", "/") for p in config.path("results", "phase11").glob("pilot/*.parquet"))
    outs += sorted(str(p.relative_to(root)).replace("\\", "/") for p in config.path("results", "phase11").glob("test/**/*.parquet"))
    return outs


def outputs() -> list[str]:
    outs = experiment_outputs()
    outs += ["report/analysis/" + f for f in ("exploratory.json", "exploratory_contrasts.csv", "generation_dominance.csv",
                                             "tokens_by_config.csv", "exploratory_statements.json", "report_facts.json")]
    outs += [f"report/figures/{k}.png" for k in ("p10_generation", "p10_within_gpt6", "p10_tokens", "p11_whole_layer")]
    outs += [f"report/sections/{k}.md" for k in p10.RC()["framing_sections"]]
    outs += ["report/final_report.md", "report/final_report.docx", "report/final_report.pdf"]
    outs += ["presentation/" + f for f in ("deck.md", "speaker_notes.md", "question_bank.md", "demo_script.md", "deck.pptx", "deck.pdf",
                                           "slides_update.md")]
    outs += ["dashboard/static_dashboard.html", "dashboard/app.py", "src/dashboard/static.py", "src/dashboard/plots.py",
             "src/dashboard/exploratory_view.py", "src/dashboard/extension.py", "README.md"]
    outs += ["results/phase11/" + f for f in ("figures.json", "views.json", "slides.json", "drafts_final.json", "report_parts.json",
                                             "demo.json", "memoria_data.json", "summary.json")]
    outs += ["report/memoria/built/memoria.md", "report/memoria/built/CAS_project_memoria.docx",
             "report/memoria/built/CAS_project_memoria.pdf", "results/gates/phase11.json"]
    return outs


def step_gate(ctx: Context) -> dict:
    from src.guards import write_gate

    base_t = read_json(R("tests.json"), {}) or {}
    late = run_pytest(PHASE, LATE_TESTS, ctx.mode, timeout=175)
    tests = {**(base_t.get("tests") or {}), **late}
    ok = bool(tests) and all(t["outcome"] in ("passed", "skipped") for t in tests.values())
    status = ("degraded" if gate_status() == "degraded" else "pass") if ok else "fail"
    s = read_json(R("summary.json"))
    rp = s.get("replay") or {}
    measured = {"addendum_tests": len(s["addendum"]), "exploratory_tests": s["exploratory"]["family_size"],
                "fallbacks": s["drafts"]["fallbacks"], "questions": s["drafts"]["questions"], "report_words": s["report"]["words"],
                "replay_share": rp.get("share"), "replay_requests": rp.get("provider_requests"),
                "unresolved_references": s["references"]["unresolved"]}
    notes = [f"unresolved references (listed in the log): {', '.join(s['references']['unresolved'] or []) or 'none'}"]
    gate = write_gate(PHASE, status, tests, measured=measured, thresholds={"replay_hashes": 1.0}, notes=notes, run_id=ctx.run_id)
    b = read_json(R("budget.json"))
    lines = [f"addendum: {len(s['addendum'])} tests with Holm, written before any test generation of the new configurations",
             f"budget rule: secondary configurations {'run' if b.get('secondary') else 'not run'} "
             f"(projection USD {float(b.get('projection_all_usd', 0)):.2f} against 80% of the USD {float(b.get('cap_usd', 30)):.0f} cap)",
             f"exploratory analysis rebuilt with the generation cost: {s['exploratory']['family_size']} tests with Holm",
             f"drafts by the utility model: fallbacks used for {', '.join(s['drafts']['fallbacks']) or 'none'}",
             f"end-to-end replay: {rp.get('reproduced')} of {rp.get('hashes')} content hashes reproduced, "
             f"{rp.get('provider_requests')} provider requests"]
    lines += [f"{dd['id']} (taken by the run, {dd['step']}): {dd['reason']}" for dd in s.get("decisions", [])]
    record_decisions(PHASE, lines)
    write_manifest(ctx, INPUTS, outputs())
    if not ok:
        raise RuntimeError(f"gate failed: {[k for k, t in tests.items() if t['outcome'] == 'failed']}")
    return {"status": gate["status"], "tests": len(tests)}


def steps(after: str) -> list[Step]:
    out = [Step("x_exploratory", run=step_exploratory, after=[after], min_seconds=100),
           Step("x_dashboard", run=step_dashboard, after=["x_exploratory"], min_seconds=90),
           Step("x_facts", run=step_facts, after=["x_exploratory"], min_seconds=30)]
    prev = "x_facts"
    for a in range(int(p10.RC()["attempts"])):
        out += batch_task(PHASE, f"drafts_a{a}", build_drafts(a), after=[prev])
        out.append(Step(f"drafts_check_{a}", run=step_drafts_check(a), after=[f"drafts_a{a}_retry"]))
        prev = f"drafts_check_{a}"
    out += [Step("x_slides_update", run=step_slides_update, after=["x_facts"]),
            Step("x_drafts_final", run=step_drafts_final, after=[prev]),
            Step("x_references", run=step_references, after=["x_drafts_final"], min_seconds=60),
            Step("x_memoria_data", run=step_memoria_data, after=["x_drafts_final"], min_seconds=20),
            Step("x_report", run=step_report, after=["x_references", "x_dashboard", "x_memoria_data"], min_seconds=120),
            Step("x_report_pdf", run=step_report_pdf, after=["x_report"], min_seconds=140),
            Step("x_presentation", run=step_presentation, after=["x_drafts_final"], min_seconds=60),
            Step("x_deck_pdf", run=step_deck_pdf, after=["x_presentation"], min_seconds=120),
            Step("x_replay_prepare", run=step_replay_prepare, after=["x_report_pdf", "x_deck_pdf", "x_slides_update"],
                 min_seconds=120),
            Step("x_replay_run", run=step_replay_run, after=["x_replay_prepare"], min_seconds=100),
            Step("x_replay_compare", run=step_replay_compare, after=["x_replay_run"], min_seconds=60),
            Step("x_readme", run=step_readme, after=["x_replay_compare"]),
            Step("x_summary", run=step_summary, after=["x_readme"], min_seconds=20),
            Step("x_tests", run=step_tests, after=["x_summary"], min_seconds=170),
            Step("x_memoria", run=memoria_step(PHASE), after=["x_tests"], min_seconds=150),
            Step("x_package", run=step_package, after=["x_memoria"], min_seconds=120),
            Step("x_gate", run=step_gate, after=["x_package"], min_seconds=170)]
    return out
