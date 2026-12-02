"""Presentation of Phase 11: the author's 10-slide structure, the required examiner questions, the themes of the question
bank, the demo script and the whole-layer figure.

The slide content is rule-based: every number comes from the facts sheet through a placeholder, every exploratory
comparison is a rule-based statement, and every result of the pre-registered addendum is its rule-based statement. The
cost of a configuration is its generation cost only. Rendering (deck.md, speaker notes, question bank, .pptx) uses the
functions of `src/report/presentation.py`.
"""
from __future__ import annotations

from src import config
from src.report import presentation as PR

TITLES = [
    "Bigger model or better structure?",
    "The project: what it does and its key figures",
    "Why this project: three reasons",
    "A fictional company that takes the newest model without any architecture",
    "Method: models × knowledge, two measures and an independent judge",
    "Pre-registered result (unchanged)",
    "Finding 1: model generation",
    "Finding 2: document vs whole layer for the four models",
    "Finding 3: routing by classification does not pay",
    "Recommendation and refined hypothesis",
]
EXPLORATORY_SLIDES = {7, 8, 10}
VERDICT_SLIDES = {6, 10}
THEMES = [
    ("motivation", "why the question matters: documentation given to an AI assistant, cheaper models, company structure"),
    ("data", "data and synthetic emails: the dataset, cleaning, tags, situations, stress sets, the simulated company"),
    ("design", "design choices: GPT models under test and Claude as judge, automated evaluation in place of manual review, "
               "the technical document given to the baseline, the whole layer for four models, reasoning effort per configuration"),
    ("validity", "validity: judge reliability, ceiling effects, overfitting to development data, statistics, the addendum "
                 "written after the main results"),
    ("preregistration", "the pre-registered results, the pre-registered addendum and the exploratory analysis, and how they "
                        "are kept apart"),
    ("results", "results: configurations, endpoints, hypotheses H1-H7 and the addendum tests E1-E4"),
    ("tokens_cost", "tokens and cost: tokens per reply, reasoning, caching and the generation cost of a configuration"),
    ("limitations", "limitations of the study"),
    ("business", "business use: which configuration a company should run, automatic sending, orchestrator, information control"),
    ("future", "future work, including the new pre-registered study"),
]
REQUIRED = PR.REQUIRED + [
    "Is GPT-6 Sol better with the layer, and is it worth its cost?",
    "Why was routing left out of the four-model comparison?",
    "Why do you report only the generation cost?",
]
REQUIRED_THEME = dict(zip(REQUIRED, ["preregistration", "results", "design", "tokens_cost", "results", "results", "validity",
                                     "results", "design", "tokens_cost"]))
FIGURE = "report/figures/p11_whole_layer.png"


def slide_specs(facts: dict) -> list[dict]:
    fl = facts["final_layer"]
    F, FS, F41, F54 = f"F6L_{fl}", f"F6S_{fl}", f"F41m_{fl}", f"F54m_{fl}"
    A6, A41, A54 = f"A6L_{fl}", f"A41m_{fl}", f"A54m_{fl}"
    s = [
        ["A generative AI architecture for classifying and answering business emails.",
         "Jorge de Santiago · CAS in Artificial Intelligence, Lugano · final project."],
        ["Pipeline: a customer email is classified into topics and situations, a GPT model drafts the reply with the simulated "
         "company's knowledge, and an automated Claude reviewer and rule checks score every reply.",
         "Data: {{v:n.clean_emails}} clean English emails of a public support dataset (CC BY-NC 4.0), {{v:n.tags}} topics; the "
         "company {{v:company.name}} has a technical document of {{v:td.tokens}} tokens and a structured response layer of "
         "{{v:layer.final.items}} items that adds no facts.",
         "Experiment: {{v:n.setups}} configurations on the same {{v:n.test_emails}} natural test emails and "
         "{{v:n.stress_emails}} aggressive-tone rewrites, locked until the analysis was pre-registered.",
         "Everything is code: every result is recomputed offline from the shipped package, without API keys."],
        ["AI can now build any technical project, so our job is the analysis and the ideas: AI agents wrote and ran the code, "
         "while I set the question, the design decisions and the analysis.",
         "AI changes fast, and what stays is the concept of models: GPT-4.1 mini shuts down on {{v:date.gpt41_shutdown}}; "
         "knowing how to choose and combine models lasts.",
         "The case applies to a real company: every support inbox faces the same choice of model, knowledge and cost."],
        ["{{v:company.name}} (fictional) plugs the newest, most powerful model into its inbox with its documentation, and "
         "nothing else.",
         "It pays the top price for every email: a generation cost of {{v:D6S.gen_cost}} per reply with GPT-6 Sol, against "
         "{{v:D6L.gen_cost}} with GPT-6 Luna.",
         "It knows the facts, not the rules: only {{v:D6S.defect_free}} of GPT-6 Sol's replies are flawless, and wrong handling "
         "appears in {{v:errors.wrong_handling.min}} to {{v:errors.wrong_handling.max}} of the replies of the test runs with "
         "company knowledge.",
         "Nothing classifies, checks or measures the replies, and the service is locked to one model that will be retired.",
         "The real question: does reply quality depend on the power of the model, or on the architecture around it?"],
        ["Four GPT models: GPT-4.1 mini, GPT-5.4 mini and GPT-6 Luna (low cost, minimum reasoning effort; GPT-4.1 mini at "
         "temperature 0) and GPT-6 Sol (strong, default effort).",
         "Knowledge: none (D0-6L); the technical document only (D, four models); the document and the layer routed by "
         "classification (A, the three low-cost models); the document and the whole structured layer (F, four models: F-4.1m, "
         "F-5.4m and F-6S added by the pre-registered addendum).",
         "Two measures: usable replies (acceptable: no critical error, overall and factual accuracy rated at least four of five) "
         "and flawless replies (defect-free: no error at all).",
         "Independent judge: {{v:reviewer.model}} never sees the configuration (self-consistency kappa {{v:reviewer.kappa_test}} "
         "on test); rule checks give a judge-independent score.",
         "Hypotheses fixed before the test emails were opened; the addendum ({{v:add.n_tests}} tests, Holm) written before any "
         "reply of its new configurations was generated."],
        ["H1: a low-cost model with the architecture gives as many flawless replies as D-6S, within {{v:margin}}.",
         "{{v:text.verdict_line}}",
         "Flawless replies: D-6S {{v:D6S.defect_free}}; A-6L {{v:" + A6 + ".defect_free}}, A-4.1m {{v:" + A41 + ".defect_free}}, "
         "A-5.4m {{v:" + A54 + ".defect_free}}.",
         "Architecture against the document alone (H2): {{v:verdict.H2-4.1m}} for GPT-4.1 mini, {{v:verdict.H2-5.4m}} for "
         "GPT-5.4 mini, {{v:verdict.H2-6L}} for GPT-6 Luna."],
        ["Exploratory analysis: {{v:x.dominated}} of the {{v:x.pairs}} pairs of an older-generation configuration and a GPT-6 "
         "Luna configuration are dominated (better on no endpoint, higher generation cost).",
         "{{s:generation.D6L_vs_A41m_" + fl + ".acceptable|short}}.",
         "With the whole layer for every model: {{s:add.E3-4.1m-acceptable|short}}; {{s:add.E3-5.4m-acceptable|short}}.",
         "Company knowledge is needed too: usable replies {{v:D06L.acceptable}} without it (D0-6L) and {{v:D6L.acceptable}} "
         "with the document (D-6L)."],
        ["{{s:add.E1.summary}}",
         "Usable and flawless replies with the whole layer: F-4.1m {{v:" + F41 + ".acceptable}} and {{v:" + F41 + ".defect_free}}, "
         "F-5.4m {{v:" + F54 + ".acceptable}} and {{v:" + F54 + ".defect_free}}, F-6L {{v:" + F + ".acceptable}} and "
         "{{v:" + F + ".defect_free}}, F-6S {{v:" + FS + ".acceptable}} and {{v:" + FS + ".defect_free}}.",
         "{{s:add.E2.summary}}",
         "Generation cost per reply: F-6L {{v:" + F + ".gen_cost}}, F-6S {{v:" + FS + ".gen_cost}} ({{v:add.ratio.f6s_f6l}} times "
         "as much), D-6S {{v:D6S.gen_cost}}.",
         "Exploratory analysis: {{s:within." + F + "_vs_D6S.acceptable|short}}."],
        ["H4: routing (A-6L) against the whole layer (F-6L), {{v:verdict.H4}}: {{v:estimate.H4}} on flawless replies.",
         "Routing gives each email only part of the layer, while the whole layer is mostly served from the provider's cache "
         "({{v:cost.cached_share_layer_F}} of its tokens, against {{v:cost.cached_share_layer_A}} for the routed sections).",
         "Break-even: routing would become cheaper only above about {{v:cost.break_even_tokens}} layer tokens "
         "({{v:cost.break_even_ratio}} times this layer) at equal caching; with the measured caching, never.",
         "So the four-model comparison gives every model the whole layer, without classification."],
        ["{{v:text.verdict_line}}",
         "Recommendation: choose the newest generation, give it all the company knowledge, send the whole structured layer "
         "(no routing at this size) and keep a reviewer and rule checks on every reply.",
         "Usable replies at the lowest generation cost: F-6L ({{v:" + F + ".acceptable}}, {{v:" + F + ".gen_cost}} per reply); "
         "the most flawless replies: F-6S ({{v:" + FS + ".defect_free}}, {{v:" + FS + ".gen_cost}} per reply).",
         "Main message, from the exploratory analysis: {{v:text.main_message}}",
         "Refined hypothesis, for confirmation in a new pre-registered study: {{v:text.refined_hypothesis}}",
         "{{s:refined.support}}"],
    ]
    figs = {2: "report/figures/architecture_system.png", 6: "report/figures/phase09_verdicts.png",
            7: "report/figures/p10_generation.png", 8: FIGURE}
    return [{"number": i + 1, "title": TITLES[i], "bullets": b, "figure": figs.get(i + 1),
             "exploratory": (i + 1) in EXPLORATORY_SLIDES} for i, b in enumerate(s)]


FALLBACK_ANSWERS = {
    REQUIRED[0]: ("No. The hypothesis tested before the test set was opened is the one of the analysis plan (H1 to H7), "
                  "and it is reported unchanged: {{v:text.verdict_line}} The within-generation claim comes from an "
                  "exploratory analysis of the same test results, defined after the confirmatory analysis; it is the "
                  "refined hypothesis for a new pre-registered study."),
    REQUIRED[1]: ("On the primary endpoint, {{v:primary.endpoint}}, GPT-6 Sol with the document only reached {{v:D6S.defect_free}}, "
                  "while the low-cost models with the architecture stayed far below it, so the non-inferiority test of H1 "
                  "failed for every low-cost model ({{v:verdict.overall}}). The errors that remain are wrong handling and "
                  "imprecise content, attributed mostly to generation: the guidance was in the prompt, but the model did not apply it."),
    REQUIRED[2]: ("No. Reasoning effort was fixed per configuration before the test, as a company would deploy each model: "
                  "minimum for GPT-6 Luna, default for GPT-6 Sol. In the exploratory analysis of tokens, D-6S used "
                  "{{v:tokens.D6S.reasoning}} reasoning tokens per reply on average and D-6L {{v:tokens.D6L.reasoning}}. "
                  "The comparison is between two deployments, not between the two models at equal effort."),
    REQUIRED[3]: ("Exploratory analysis of the stored usage: a reply reads about {{v:tokens.D6L.input}} input tokens, mostly the "
                  "technical document, which the provider caches; D-6L writes {{v:tokens.D6L.output}} output tokens and D-6S "
                  "{{v:tokens.D6S.output}}. The generation cost per reply is {{v:D6L.gen_cost}} for D-6L and {{v:D6S.gen_cost}} "
                  "for D-6S at the common price basis: caching and the model's price decide it."),
    REQUIRED[4]: ("Not as a model. In the exploratory analysis, {{s:within.D6L_vs_D6S.acceptable|short}}, and "
                  "{{s:within.D6L_vs_D6S.defect_free|short}}. With the whole structured layer, "
                  "{{s:within.F6L_v2_vs_D6S.acceptable|short}}."),
    REQUIRED[5]: ("H4 was pre-registered as routing being worth it; the result went the other way ({{v:verdict.H4}}, "
                  "{{v:estimate.H4}} on flawless replies). Routing misses some applicable sections, and with provider caching "
                  "the whole layer is almost free: routing would only become cheaper above about {{v:cost.break_even_tokens}} "
                  "layer tokens at the common cached share, and never with the measured caching."),
    REQUIRED[6]: ("They would without a correction. The exploratory family has {{v:x.family_size}} tests, all with the Holm "
                  "correction within the family, and every exploratory sentence follows fixed rules. Even so, the analysis was "
                  "defined after the results were known, so it is exploratory: it motivates the refined hypothesis, which "
                  "needs a new pre-registered study."),
    REQUIRED[7]: ("Better, yes: {{s:add.E1-6S-defect_free|short}}. Worth its cost depends on the measure. {{s:add.E2.summary}} "
                  "Its generation cost per reply is {{v:add.ratio.f6s_f6l}} times that of F-6L ({{v:F6S_v2.gen_cost}} against "
                  "{{v:F6L_v2.gen_cost}}), so GPT-6 Sol pays only where flawless replies are needed."),
    REQUIRED[8]: ("Because the pre-registered test H4 already showed that the whole layer beats routing on flawless replies "
                  "({{v:estimate.H4}}), and with provider caching the whole layer is also cheaper at this layer size. The "
                  "addendum therefore compares each model with the document only and with the whole layer."),
    REQUIRED[9]: ("The cost of a configuration is what it costs to generate its replies: the API cost of the GPT calls at the "
                  "common price basis, {{v:F6L_v2.gen_cost}} per reply for F-6L and {{v:D6S.gen_cost}} for D-6S. The Claude "
                  "reviewer and the corrections are the project's evaluation, the same for every configuration, not part of "
                  "the system a company would run."),
}


def demo_md(demo: list[dict], minutes: list[int]) -> str:
    lines = ["# Demo script", "",
             f"A {minutes[0]}–{minutes[1]}-minute walk-through of the static dashboard (`dashboard/static_dashboard.html`, opens "
             "offline with a double click) and its case explorer. The three test emails were chosen by rule from the case "
             "explorer of Phase 9 (the first selected email of each rule).", "",
             "1. **Overview (about 1 minute).** Open the page and show the Overview view: the acceptable and defect-free "
             "rates of every configuration with their 95% intervals, and the generation cost per reply.",
             "2. **Document vs whole layer (about 1 minute).** Open the view *Document vs whole layer (four models)*: the "
             "2 × 4 grid of usable and flawless replies, then the addendum's tests E1–E4 and the generation cost per reply.",
             "3. **Within-generation comparison (about 30 seconds).** Open the view *Within-generation comparison "
             "(exploratory)*: say that it is exploratory and read the statement for F-6L against D-6S on acceptable replies.",
             "4. **Case explorer (2 to 2.5 minutes).** Select the three emails below, in this order; for each, show the email "
             "and the replies of F-6L, F-6S and D-6S side by side with their reviews.", ""]
    for i, d in enumerate(demo, start=1):
        lines += [f"### Email {i}: `{d['key']}` — {d['subject']}", "",
                  f"- Rule: {d['rule']}.",
                  f"- Split: {d['split']}; query type: {d['query_type']}; situation: {d['situation']}.",
                  f"- F-6L: acceptable {d['f_acceptable']}, defect-free {d['f_defect_free']}; F-6S: acceptable "
                  f"{d['fs_acceptable']}, defect-free {d['fs_defect_free']}; D-6S: acceptable {d['s_acceptable']}, "
                  f"defect-free {d['s_defect_free']}.",
                  f"- What to point out: {d['point']}", ""]
    lines += ["5. **Close (about 20 seconds).** Return to the Verdicts view and repeat the pre-registered verdict, then the "
              "addendum's result and the main message as an exploratory finding.", ""]
    return "\n".join(lines) + "\n"


def demo_cases() -> list[dict]:
    from src.analysis import exploratory as X

    out = PR.demo_cases()
    con = X.connect()
    try:
        fin = X.final_layer(con)
        for d in out:
            r = con.execute("select acceptable, defect_free from p11_reviews where key=? and config_id='F-6S' and layer_version=? "
                            "and split=? and sample_index=0", (d["key"], fin, d["split"])).fetchone()
            d["fs_acceptable"] = "yes" if r and r[0] else "no"
            d["fs_defect_free"] = "yes" if r and r[1] else "no"
    finally:
        con.close()
    return out


def figure_data() -> dict:
    from src.dashboard import extension as E

    v = E.view_data()
    return {"cells": [{k: c[k] for k in ("model_label", "knowledge", "acceptable", "defect_free", "acceptable_ci", "defect_free_ci")}
                      for c in v["cells"] if c["split"] == "test"]}


def draw_figure(fd: dict, out_path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    models = ["GPT-4.1 mini", "GPT-5.4 mini", "GPT-6 Luna", "GPT-6 Sol"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4))
    xs = np.arange(len(models))
    for ax, ep, title in ((axes[0], "acceptable", "Acceptable (usable) replies"), (axes[1], "defect_free", "Defect-free replies")):
        for k, (kn, col) in enumerate((("document", "#4c78a8"), ("whole layer", "#54a24b"))):
            cs = [next(c for c in fd["cells"] if c["model_label"] == m and c["knowledge"] == kn) for m in models]
            ys = [100 * c[ep] for c in cs]
            err = [[100 * (c[ep] - c[f"{ep}_ci"][0]) for c in cs], [100 * (c[f"{ep}_ci"][1] - c[ep]) for c in cs]]
            ax.bar(xs + (k - 0.5) * 0.38, ys, 0.38, yerr=err, capsize=3, color=col,
                   label="document only (D)" if kn == "document" else "document + whole layer (F)")
        ax.set_xticks(xs)
        ax.set_xticklabels(models, fontsize=8)
        ax.set_ylabel("% of natural test emails")
        ax.set_title(title, fontsize=10)
        ax.grid(axis="y", alpha=0.3)
    axes[0].legend(fontsize=8, loc="upper left")
    fig.suptitle("Document only vs document + whole layer, four models, 95% intervals (pre-registered addendum)", fontsize=10)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def figure_hash(fd: dict) -> str:
    return config.sha256_text(config.canonical_json(fd))


# ------------------------------------------------------------------------------------------
# Updated texts of the Claude Slides deck (slides 5, 7, 8 and 10)
# ------------------------------------------------------------------------------------------

CLAUDE_DECK = "https://claude.ai/artifact/ERfHztt3MMbWYqXUcVp9aL"


def slides_update_specs(facts: dict) -> list[dict]:
    """The new texts of slides 5, 7, 8 and 10 of the Claude Slides deck, in that deck's layout (rule-based, placeholders)."""
    fl = facts["final_layer"]
    F, FS, F41, F54, A41 = f"F6L_{fl}", f"F6S_{fl}", f"F41m_{fl}", f"F54m_{fl}", f"A41m_{fl}"
    e1 = lambda m, ep: "{{v:add.E1-" + m + "-" + ep + ".estimate}}"  # noqa: E731
    return [
        {"slide": 5, "id": "method", "eyebrow": "The experiment", "title": "Same emails, same documentation, different setups",
         "content": ["Matrix row \"Whole structured layer\" (document + the whole layer: Q&A, guidelines, forms): tested for all "
                     "four models, GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna and GPT-6 Sol.",
                     "Other rows unchanged: no company knowledge (GPT-6 Luna), document only (four models), architecture (the "
                     "three low-cost models)."],
         "footer": "{{v:n.test_emails}} real and {{v:n.stress_emails}} angry-rewrite test emails, locked · whole layer for all "
                   "four models under a pre-registered addendum ({{v:add.n_tests}} tests, Holm)",
         "notes": "The whole-layer row now covers all four models: GPT-4.1 mini, GPT-5.4 mini and GPT-6 Sol were added with "
                  "exactly the same prompt as GPT-6 Luna, under a pre-registered addendum written before any of their test "
                  "replies was generated. Everything else on the slide is unchanged."},
        {"slide": 7, "id": "generation", "eyebrow": "Finding 1 · exploratory and addendum",
         "title": "Model generation matters more than structure",
         "content": ["Usable replies, bars: GPT-6 Sol whole layer {{v:" + FS + ".acceptable}}; GPT-6 Luna whole layer "
                     "{{v:" + F + ".acceptable}}; GPT-6 Luna document only {{v:D6L.acceptable}}; GPT-6 Sol document only "
                     "{{v:D6S.acceptable}}; GPT-5.4 mini whole layer {{v:" + F54 + ".acceptable}}; GPT-4.1 mini architecture "
                     "{{v:" + A41 + ".acceptable}}; GPT-4.1 mini whole layer {{v:" + F41 + ".acceptable}}; GPT-5.4 mini document "
                     "only {{v:D54m.acceptable}}; GPT-4.1 mini document only {{v:D41m.acceptable}}.",
                     "Callout: {{v:add.E3-4.1m-acceptable.estimate}}, GPT-6 Luna over GPT-4.1 mini, both with the whole layer "
                     "({{v:add.E3-5.4m-acceptable.estimate}} over GPT-5.4 mini; pre-registered addendum).",
                     "Callout: {{s:generation.D6L_vs_A41m_" + fl + ".acceptable|short}}.",
                     "Callout: {{v:x.dominated}} of {{v:x.pairs}} pairings where a GPT-6 Luna setup dominates an older-generation "
                     "setup (exploratory analysis)."],
         "footer": "Exploratory analysis (Holm within its own family) and pre-registered addendum E3 · {{v:n.test_emails}} real test emails",
         "notes": "Giving every model the same whole layer, a comparison pre-registered in the addendum, GPT-6 Luna gives "
                  "{{v:add.E3-4.1m-acceptable.estimate}} more usable replies than GPT-4.1 mini and "
                  "{{v:add.E3-5.4m-acceptable.estimate}} more than GPT-5.4 mini. In the exploratory analysis, "
                  "{{v:x.dominated}} of {{v:x.pairs}} older-generation setups are dominated by a GPT-6 Luna setup. Without "
                  "company knowledge, GPT-6 Luna gives only {{v:D06L.acceptable}} usable replies."},
        {"slide": 8, "id": "within", "eyebrow": "Finding 2 · pre-registered addendum",
         "title": "The whole layer helps all four models; Sol keeps the flawless edge",
         "content": ["Table, usable replies document → whole layer: GPT-4.1 mini {{v:D41m.acceptable}} → {{v:" + F41 + ".acceptable}} "
                     "(" + e1("4.1m", "acceptable") + "); GPT-5.4 mini {{v:D54m.acceptable}} → {{v:" + F54 + ".acceptable}} "
                     "(" + e1("5.4m", "acceptable") + "); GPT-6 Luna {{v:D6L.acceptable}} → {{v:" + F + ".acceptable}} "
                     "(" + e1("6L", "acceptable") + "); GPT-6 Sol {{v:D6S.acceptable}} → {{v:" + FS + ".acceptable}} "
                     "(" + e1("6S", "acceptable") + ").",
                     "Table, flawless replies document → whole layer: GPT-4.1 mini {{v:D41m.defect_free}} → "
                     "{{v:" + F41 + ".defect_free}} (not significant); GPT-5.4 mini {{v:D54m.defect_free}} → "
                     "{{v:" + F54 + ".defect_free}} (not significant); GPT-6 Luna {{v:D6L.defect_free}} → "
                     "{{v:" + F + ".defect_free}} (" + e1("6L", "defect_free") + "); GPT-6 Sol {{v:D6S.defect_free}} → "
                     "{{v:" + FS + ".defect_free}} (" + e1("6S", "defect_free") + ").",
                     "Table, generation cost per reply with the layer: GPT-4.1 mini {{v:" + F41 + ".gen_cost}}, GPT-5.4 mini "
                     "{{v:" + F54 + ".gen_cost}}, GPT-6 Luna {{v:" + F + ".gen_cost}}, GPT-6 Sol {{v:" + FS + ".gen_cost}}.",
                     "Take-away: {{s:add.E2.summary}} The generation cost per reply of F-6S is {{v:add.ratio.f6s_f6l}} times "
                     "that of F-6L."],
         "footer": "Pre-registered addendum E1–E2, Holm over {{v:add.n_tests}} tests · cost = GPT generation cost at the common price basis",
         "notes": "{{s:add.E1.summary}} {{s:add.E2.summary}} So GPT-6 Sol is better with the layer; whether it is worth its "
                  "cost depends on the reply needed: its generation cost per reply is {{v:add.ratio.f6s_f6l}} times that of "
                  "GPT-6 Luna with the layer."},
        {"slide": 10, "id": "recommend", "eyebrow": "Conclusion · back to Quillmere",
         "title": "Choose the generation first, then add structure",
         "content": ["First, choose the newest generation: with the same whole layer, GPT-6 Luna gave "
                     "{{v:add.E3-4.1m-acceptable.estimate}} and {{v:add.E3-5.4m-acceptable.estimate}} more usable replies "
                     "than GPT-4.1 mini and GPT-5.4 mini.",
                     "Second, give it all the company knowledge: the whole layer raised usable replies for all four models; GPT-6 "
                     "Luna {{v:D06L.acceptable}} with no knowledge, {{v:D6L.acceptable}} with the document, "
                     "{{v:" + F + ".acceptable}} with the layer.",
                     "Third, the low-cost model by default, GPT-6 Sol where a flawless reply matters: GPT-6 Sol with the layer gives "
                     "{{v:" + FS + ".defect_free}} flawless replies against {{v:" + F + ".defect_free}}, at "
                     "{{v:add.ratio.f6s_f6l}} times the generation cost.",
                     "Fourth, send the whole layer and keep control: skip topic routing at this layer size, and score every reply "
                     "with a reviewer and rule checks.",
                     "Next step: {{v:text.refined_hypothesis}}"],
         "footer": "Code, results and offline replay package: CAS-final-project.zip",
         "notes": "{{v:text.verdict_line}} Main message, from the exploratory analysis: {{v:text.main_message}}"},
    ]


def slides_update_md(facts: dict) -> str:
    from src.report import textcheck as TC

    lines = ["# Claude Slides deck: updated texts of slides 5, 7, 8 and 10", "",
             f"Deck: {CLAUDE_DECK}. The texts below replace those of the four slides, with the numbers of Phase 11 (the "
             "whole-layer comparison across the four models); every number comes from the facts sheet "
             "(`report/analysis/report_facts.json`). The cost of a configuration is its generation cost.", ""]
    for s in slides_update_specs(facts):
        lines += [f"## Slide {s['slide']} (`{s['id']}`): {s['title']}", "", f"*Eyebrow:* {s['eyebrow']}", ""]
        lines += [f"- {TC.fill(c, facts)}" for c in s["content"]]
        lines += ["", f"*Footer:* {TC.fill(s['footer'], facts)}", "", f"*Speaker notes:* {TC.fill(s['notes'], facts)}", ""]
    return "\n".join(lines) + "\n"
