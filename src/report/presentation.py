"""Presentation material of Phase 10: the 13 slides (`presentation/deck.md`), the deck (`deck.pptx` with speaker notes
on every slide, and a PDF copy), the speaker notes (`speaker_notes.md`), the question bank (`question_bank.md`) and the
demo script (`demo_script.md`).

The slide content is rule-based: every number comes from the facts sheet through a placeholder, and every exploratory
comparison is a rule-based statement. The speaker notes and the question-bank answers are drafted by the utility model
with placeholders only (`src/report/draft.py`, `src/report/textcheck.py`).
"""
from __future__ import annotations

import json

from src import config
from src.report import textcheck as TC

THEMES = [
    ("motivation", "why the question matters: documentation given to an AI assistant, cheaper models, company structure"),
    ("data", "data and synthetic emails: the dataset, cleaning, tags, situations, stress sets, the simulated company"),
    ("design", "design choices: GPT models under test and Claude as judge, automated evaluation in place of manual review, "
               "the technical document given to the baseline, reasoning effort per configuration"),
    ("validity", "validity: judge reliability, ceiling effects, overfitting to development data, statistics"),
    ("preregistration", "the pre-registered results and the exploratory analysis, and how they are kept apart"),
    ("results", "results: configurations, endpoints, hypotheses H1-H7"),
    ("tokens_cost", "tokens and cost: tokens per reply, reasoning, caching, API cost and total cost with review time"),
    ("limitations", "limitations of the study"),
    ("business", "business use: which configuration a company should run, automatic sending, orchestrator, information control"),
    ("future", "future work, including the new pre-registered study"),
]
REQUIRED = [
    "Was the within-generation claim your hypothesis from the start?",
    "Why is the pre-registered hypothesis not supported?",
    "Did you compare GPT-6 Luna and GPT-6 Sol at the same reasoning effort?",
    "How many tokens does each reply use, and what decides the cost?",
    "Is GPT-6 Luna better than GPT-6 Sol?",
    "Why is the whole layer better than classification with a routed layer?",
    "Do many exploratory comparisons not inflate false positives?",
]
EXPLORATORY_SLIDES = {2, 7, 8, 9}
VERDICT_SLIDES = {6, 13}
TITLES = [
    "Problem and question",
    "The answer",
    "Data and the simulated company",
    "System and configurations",
    "Evaluation",
    "Pre-registered test",
    "Finding 1: model generation matters more than structure",
    "Finding 2: within GPT-6, the lower-cost model with the whole layer",
    "Finding 3: tokens and cost",
    "Finding 4: routing by classification does not pay at this layer size",
    "Limitations",
    "Business implications",
    "Conclusion and refined hypothesis",
]


def slide_specs(facts: dict) -> list[dict]:
    fl = facts["final_layer"]
    F, A6 = f"F6L_{fl}", f"A6L_{fl}"
    A41, A54 = f"A41m_{fl}", f"A54m_{fl}"
    acc = f"within.{F}_vs_D6S.acceptable"
    dfree = f"within.{F}_vs_D6S.defect_free"
    cost = f"within.{F}_vs_D6S.total_cost"
    fam = f"generation.D6L_vs_{A41}.acceptable"
    fam2 = f"generation.D6L_vs_{A54}.acceptable"
    s = [
        ["Companies often give an AI assistant their technical documentation and let it answer customer emails.",
         "Question: can company structure (classification of the email, a structured response layer, automated review) let a "
         "cheaper model replace a stronger one?",
         "Prototype: {{v:n.test_emails}} natural test emails of a public support dataset, a simulated company, GPT models under "
         "test and an automated Claude reviewer."],
        ["Main message (exploratory analysis): {{v:text.main_message}}",
         "Usable replies: F-6L {{v:" + F + ".acceptable}}, D-6S {{v:D6S.acceptable}}; {{s:" + acc + "|short}}.",
         "Total cost per email: F-6L {{v:" + F + ".total_cost}}, D-6S {{v:D6S.total_cost}}; {{s:" + cost + "|short}}.",
         "Usable replies: D-6L {{v:D6L.acceptable}}, A-4.1m with the architecture {{v:" + A41 + ".acceptable}}; {{s:" + fam + "|short}}.",
         "{{v:text.verdict_line}}"],
        ["Customer Support Tickets dataset (CC BY-NC 4.0): {{v:n.clean_emails}} clean English emails, {{v:n.tags}} tags, situations "
         "urgent, other department and aggressive tone (stress rewrites).",
         "Simulated company {{v:company.name}}: a technical document of {{v:td.tokens}} tokens, frozen and identical for every configuration.",
         "Structured response layer (final version {{v:layer.final.version}}): {{v:layer.final.items}} items, {{v:layer.final.tokens}} "
         "tokens of question-and-answer entries, guidelines and forms; it adds no facts.",
         "Development set of {{v:n.dev_emails}} emails for every rule and revision; a locked test set opened once."],
        ["Model generations and tiers: GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna (lower cost) and GPT-6 Sol (stronger, more expensive).",
         "Reasoning effort fixed before the test: minimum for the small models (GPT-4.1 mini at temperature 0), default for GPT-6 Sol.",
         "D: technical document only. F: document and the whole structured layer. A: classification of topics and situations, "
         "then the document and the routed layer sections.",
         "D0-6L: no company knowledge (the proposal's direct configuration, as a reference)."],
        ["Automated reviewer {{v:reviewer.model}}: frozen rubric, facts judged only against the technical document; it never "
         "sees the layer, the tags or the configuration (status {{v:reviewer.status}}).",
         "Reliability: self-consistency kappa {{v:reviewer.kappa_dev}} on development data and {{v:reviewer.kappa_test}} on test; "
         "agreement with Claude Opus 5.5 kappa {{v:reviewer.cross_kappa_test}}.",
         "Endpoints: acceptable (a usable reply), defect-free (a flawless reply), quality index; judge-independent score from "
         "deterministic checks."],
        ["Pre-registered hypothesis H1: a small model with the architecture is non-inferior to D-6S (margin {{v:margin}}) at a "
         "lower cost per acceptable reply.",
         "Primary endpoint chosen by rule on development data: {{v:primary.endpoint}}.",
         "{{v:text.verdict_line}}",
         "Where the gap lies, flawless replies: D-6S {{v:D6S.defect_free}}; A-6L {{v:" + A6 + ".defect_free}}, A-4.1m "
         "{{v:" + A41 + ".defect_free}}, A-5.4m {{v:" + A54 + ".defect_free}}."],
        ["Exploratory analysis: {{v:x.dominated}} of the {{v:x.pairs}} pairs of an older-generation configuration and a GPT-6 "
         "Luna configuration are dominated (better on no endpoint, higher total cost).",
         "{{s:" + fam + "|short}}.",
         "{{s:" + fam2 + "|short}}."],
        ["Exploratory analysis within the GPT-6 generation:",
         "{{s:" + acc + "|short}}.",
         "{{s:" + dfree + "|short}}.",
         "Gap closure on flawless replies: F-6L closes {{v:x.gap." + F + ".defect_free}} of the D-6L to D-6S gap (exploratory)."],
        ["Exploratory analysis: every reply reads about {{v:tokens.D6L.input}} input tokens (the technical document), mostly cached.",
         "Output tokens: D-6L {{v:tokens.D6L.output}}, D-6S {{v:tokens.D6S.output}}, of which {{v:tokens.D6S.reasoning}} reasoning "
         "tokens on average (at most {{v:tokens.D6S.reasoning_max}}).",
         "API cost per reply: D-6L {{v:tokens.D6L.api_usd}}, F-6L {{v:tokens." + F + ".api_usd}}, D-6S {{v:tokens.D6S.api_usd}}.",
         "Review and correction time dominate the total: F-6L {{v:" + F + ".total_cost}} vs D-6S {{v:D6S.total_cost}} per email; "
         "{{s:" + cost + "|short}}."],
        ["H4: routing (A-6L) against the whole layer (F-6L), {{v:verdict.H4}}: {{v:estimate.H4}} on flawless replies.",
         "Break-even: routing would become cheaper only above about {{v:cost.break_even_tokens}} layer tokens at the common cached "
         "share; with the measured caching it never does.",
         "Layer revision (H3): {{v:verdict.H3}}. Consistency (H6): {{v:verdict.H6}}."],
        ["The exploratory analysis was defined after the test results were known: it suggests, it does not confirm.",
         "Reasoning effort is not matched between GPT-6 Luna (minimum) and GPT-6 Sol (default).",
         "Synthetic data and a simulated company; an automated reviewer without a human calibration sample.",
         "One test run; GPT-4.1 mini shuts down on {{v:date.gpt41_shutdown}}."],
        ["Run the lower-cost model with the whole structured layer: F-6L has the lowest total cost per email under the cost "
         "model ({{v:" + F + ".total_cost}}).",
         "Automatic sending: none under the pre-registered rule; in the exploratory variant, {{v:auto.exploratory.technical.coverage}} "
         "of the technical emails would be sent, {{v:auto.exploratory.technical.acceptable}} of them acceptable (exploratory).",
         "Next steps: an orchestrator over several knowledge sources, and information control based on the sender."],
        ["{{v:text.verdict_line}}",
         "Main message, from the exploratory analysis: {{v:text.main_message}}",
         "Refined hypothesis, for confirmation in a new pre-registered study: {{v:text.refined_hypothesis}}",
         "{{s:refined.support}}"],
    ]
    figs = {4: "report/figures/architecture_system.png", 6: "report/figures/phase09_verdicts.png",
            7: "report/figures/p10_generation.png", 8: "report/figures/p10_within_gpt6.png", 9: "report/figures/p10_tokens.png",
            12: "report/figures/architecture_orchestrator.png"}
    return [{"number": i + 1, "title": TITLES[i], "bullets": b, "figure": figs.get(i + 1),
             "exploratory": (i + 1) in EXPLORATORY_SLIDES} for i, b in enumerate(s)]


def resolved(slides: list[dict], facts: dict) -> list[dict]:
    out = []
    for s in slides:
        r = dict(s)
        r["bullets"] = [TC.fill(b, facts) for b in s["bullets"]]
        out.append(r)
    return out


def slide_problems(slides: list[dict], facts: dict) -> list[str]:
    out = []
    for s in slides:
        text = " ".join(s["bullets"])
        for p in TC.problems(text, facts):
            out.append(f"slide {s['number']}: {p}")
    return out


# ------------------------------------------------------------------------------------------
# Markdown outputs
# ------------------------------------------------------------------------------------------


def deck_md(slides: list[dict], notes: dict) -> str:
    lines = ["# Generative AI Architecture for Classifying and Responding to Business Emails",
             "", "Final presentation · CAS in Artificial Intelligence (Lugano) · Jorge de Santiago", ""]
    for s in slides:
        lab = " *(exploratory analysis)*" if s["exploratory"] else ""
        lines += [f"## Slide {s['number']}. {s['title']}{lab}", ""]
        lines += [f"- {b}" for b in s["bullets"]]
        if s.get("figure"):
            lines += ["", f"![{s['title']}](../{s['figure']})"]
        lines += ["", f"**Speaker notes.** {notes[s['number']]}", ""]
    return "\n".join(lines) + "\n"


def notes_md(slides: list[dict], notes: dict) -> str:
    lines = ["# Speaker notes", "", "Fifteen-minute talk, one note per slide. The main message comes from an exploratory "
             "analysis of the test results; the pre-registered verdict is shown unchanged.", ""]
    for s in slides:
        lines += [f"## Slide {s['number']}. {s['title']}", "", notes[s["number"]], ""]
    return "\n".join(lines) + "\n"


def qbank_md(questions: list[dict], slides: list[dict], themes: list | None = None) -> str:
    title = {s["number"]: s["title"] for s in slides}
    lines = ["# Question bank", "", f"{len(questions)} questions an examiner is likely to ask, with a short answer, its numbers "
             "and where the slides or the dashboard show it. Exploratory results are labelled as such.", ""]
    for th, desc in (themes or THEMES):
        qs = [q for q in questions if q["theme"] == th]
        if not qs:
            continue
        lines += [f"## {th.replace('_', ' ').capitalize()}", "", f"*{desc[0].upper() + desc[1:]}.*", ""]
        for q in qs:
            where = ", ".join(f"slide {n} ({title.get(n, '')})" for n in q["slides"])
            if q.get("dashboard_view"):
                where = (where + "; " if where else "") + f"dashboard view: {q['dashboard_view']}"
            lines += [f"**Q{q['n']}. {q['question']}**", "", q["answer"], "", f"*Where:* {where or 'the report'}", ""]
    return "\n".join(lines) + "\n"


def demo_md(demo: list[dict], minutes: list[int]) -> str:
    lines = ["# Demo script", "",
             f"A {minutes[0]}–{minutes[1]}-minute walk-through of the static dashboard (`dashboard/static_dashboard.html`, opens "
             "offline with a double click) and its case explorer. The three test emails were chosen by rule from the case "
             "explorer of Phase 9 (the first selected email of each rule).", "",
             "1. **Overview (about 1 minute).** Open the page and show the Overview view: the acceptable and defect-free "
             "rates of every configuration with their 95% intervals, and the cost per email under the cost model.",
             "2. **Within-generation comparison (about 1 minute).** Open the view *Within-generation comparison "
             "(exploratory)*: say that it is exploratory, show the quality-against-cost figure coloured by model generation "
             "and the GPT-6 bars, and read the statement for F-6L against D-6S on acceptable replies.",
             "3. **Cost vs quality (about 30 seconds).** Show the Pareto front and the cost-model sensitivity.",
             "4. **Case explorer (2 to 2.5 minutes).** Select the three emails below, in this order; for each, show the email, "
             "the predicted labels and routing, and the replies of F-6L and D-6S side by side with their reviews.", ""]
    for i, d in enumerate(demo, start=1):
        lines += [f"### Email {i}: `{d['key']}` — {d['subject']}", "",
                  f"- Rule: {d['rule']}.",
                  f"- Split: {d['split']}; query type: {d['query_type']}; situation: {d['situation']}.",
                  f"- F-6L: acceptable {d['f_acceptable']}, defect-free {d['f_defect_free']}; D-6S: acceptable "
                  f"{d['s_acceptable']}, defect-free {d['s_defect_free']}.",
                  f"- What to point out: {d['point']}", ""]
    lines += ["5. **Close (about 20 seconds).** Return to the Verdicts view and repeat the pre-registered verdict, then the "
              "main message as an exploratory finding.", ""]
    return "\n".join(lines) + "\n"


def demo_cases() -> list[dict]:
    from src.analysis import exploratory as X
    from src.io_safe import read_json

    s9 = read_json(config.path("results", "phase09", "summary.json"))["cases"]
    v9 = read_json(config.path("results", "phase09", "views.json"))["cases"]["cases"]
    byk = {c["key"]: c for c in v9}
    con = X.connect()
    final = X.final_layer(con)
    try:
        def outcome(key, cfg, layer, split):
            r = con.execute("select acceptable, defect_free from reviews where key=? and config_id=? and layer_version=? and "
                            "split=? and sample_index=0", (key, cfg, layer, split)).fetchone()
            return (bool(r[0]), bool(r[1])) if r else (False, False)
        rules = {"whole_layer_beats_strong": "GPT-6 Luna with the whole layer (F-6L) acceptable, GPT-6 Sol with the document only (D-6S) not",
                 "both_acceptable": "F-6L and D-6S both acceptable",
                 "aggressive_tone": "an aggressive customer (rewrite of the test stress set)",
                 "other_department": "a request for another department"}
        points = {"whole_layer_beats_strong": "the layer's guidance on handling (what to ask for, when to escalate) that D-6S misses; "
                                              "one email is an example, not evidence",
                  "both_acceptable": "both replies are usable; compare their length and the reviewer's remaining minor findings",
                  "aggressive_tone": "the de-escalation guideline of the layer and the courtesy scores",
                  "other_department": "the redirection to the right department's contact"}
        out = []
        for rid in s9["demo_order"]:
            key = s9["demo"][rid]
            c = byk[key]
            fa, fd = outcome(key, "F-6L", final, c["split"])
            sa, sd = outcome(key, "D-6S", "none", c["split"])
            out.append({"rule_id": rid, "rule": rules[rid], "key": key, "subject": c["subject"], "split": c["split"],
                        "query_type": c["query_type"], "situation": c["situation"], "situations": c.get("situations", []),
                        "f_acceptable": "yes" if fa else "no", "f_defect_free": "yes" if fd else "no",
                        "s_acceptable": "yes" if sa else "no", "s_defect_free": "yes" if sd else "no", "point": points[rid]})
        return out
    finally:
        con.close()


# ------------------------------------------------------------------------------------------
# Deck (.pptx and .pdf)
# ------------------------------------------------------------------------------------------


def build_pptx(slides: list[dict], notes: dict, out_path) -> None:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    navy = RGBColor(0x1F, 0x3A, 0x5F)
    for s in slides:
        sl = prs.slides.add_slide(blank)
        tb = sl.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
        p = tb.text_frame.paragraphs[0]
        p.text = f"{s['number']}. {s['title']}"
        p.font.size, p.font.bold, p.font.color.rgb = Pt(28), True, navy
        if s["exploratory"]:
            lb = sl.shapes.add_textbox(Inches(9.8), Inches(6.95), Inches(3.3), Inches(0.4))
            q = lb.text_frame.paragraphs[0]
            q.text = "Exploratory analysis"
            q.font.size, q.font.italic, q.font.color.rgb = Pt(14), True, RGBColor(0xC0, 0x50, 0x20)
        width = Inches(6.3) if s.get("figure") else Inches(12.3)
        body = sl.shapes.add_textbox(Inches(0.5), Inches(1.3), width, Inches(5.6))
        tf = body.text_frame
        tf.word_wrap = True
        for i, b in enumerate(s["bullets"]):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.text = "• " + b
            para.font.size = Pt(15 if len(s["bullets"]) > 3 or s.get("figure") else 18)
            para.space_after = Pt(8)
        if s.get("figure"):
            sl.shapes.add_picture(str(config.path(s["figure"])), Inches(7.0), Inches(1.4), width=Inches(5.9))
        sl.notes_slide.notes_text_frame.text = notes[s["number"]]
    prs.save(str(out_path))


def pptx_texts(path) -> list[dict]:
    from pptx import Presentation

    prs = Presentation(str(path))
    out = []
    for sl in prs.slides:
        texts = [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame]
        pics = sum(1 for sh in sl.shapes if sh.shape_type == 13)
        notes = sl.notes_slide.notes_text_frame.text if sl.has_notes_slide else ""
        out.append({"texts": texts, "notes": notes, "pictures": pics})
    return out


def slides_json(slides: list[dict]) -> str:
    return json.dumps(slides, ensure_ascii=False, indent=1)
