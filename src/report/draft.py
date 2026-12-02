"""Facts sheet and model-drafted texts of the report and the talk (Phase 10, rebuilt by Phase 11).

* `build_facts()` collects, from the result files, every value the drafted texts may show (`values`, each with its
  display text and whether it is exploratory), the rule-based statements of the exploratory analysis, the fixed texts
  (main message, refined hypothesis, pre-registered verdict line) and a short description of the study (`context`).
* The utility model drafts the framing sections of the report (`report_draft_v1`), the speaker notes
  (`speaker_notes_v1`) and the question bank (`question_bank_v1`) with placeholders only (`src/report/textcheck.py`).
  A draft that breaks a rule is regenerated with the list of problems (at most two regenerations); a part that still
  fails is replaced by its rule-based fallback text.
* The cost of a configuration is its generation cost (the API cost of the calls that produce its replies, at the common
  price basis). Review and correction time appear only in the pre-registered cost model of the H1 verdict rule, which
  the facts sheet does not carry.
* With the Phase 11 results present, the facts sheet adds the whole-layer configurations (F-4.1m, F-5.4m, F-6S) and the
  tests of the pre-registered addendum (E1-E4) with their rule-based statements; addendum results are not exploratory.
"""
from __future__ import annotations

import json

import pandas as pd

from src import config
from src.analysis import exploratory as X
from src.io_safe import read_json

AN = ("report", "analysis")

FRAMING = {
    "abstract": "the question, the method (configurations, automated reviewer and deterministic checks, pre-registration), "
                "the pre-registered verdict, the whole-layer comparison of the four models under the pre-registered "
                "addendum, and then the main exploratory finding, labelled as exploratory, in that order; costs are "
                "generation costs only",
    "introduction": "why companies give language models their documentation to answer customer emails, the question of "
                    "whether company structure lets a cheaper model replace a stronger one, the objectives, and how the "
                    "study keeps its pre-registered analysis, its pre-registered addendum and its exploratory analysis apart",
    "related_work": "language models as customer-support assistants, retrieval-augmented generation and grounding in "
                    "company documents, language models as judges and their biases, non-inferiority and pre-registration; "
                    "cite the references",
    "discussion": "why the pre-registered hypothesis is not supported on flawless replies (the persistent errors come from "
                  "generation); why model generation dominates; what the whole layer does for each of the four models "
                  "(addendum E1) and whether GPT-6 Sol is worth its generation cost once both models have the layer (E2 and "
                  "the cost ratios); why routing by classification does not pay at this layer size; what the results mean "
                  "for a company; every cost sentence uses the generation cost",
    "conclusion": "the pre-registered verdict, the addendum's result for the four models, the main message (exploratory) "
                  "and the refined hypothesis for a new pre-registered study",
}


def XC() -> dict:
    return config.experiments_cfg()


def explo() -> dict:
    return read_json(config.path(*AN, "exploratory.json"))


def _pct(v):
    return f"{100 * float(v):.1f}%"


def _pp(v):
    return f"{100 * float(v):+.1f} pp".replace("-", X.MINUS)


def _val(display, value, meaning, exploratory=False):
    return {"display": display, "value": value, "meaning": meaning, "exploratory": bool(exploratory)}


def _usd(v) -> str:
    v = float(v)
    return f"USD {v:.5f}" if v < 0.001 else f"USD {v:.4f}"


def build_facts() -> dict:
    x = explo()
    final = x["meta"]["final_layer"]
    con = X.connect()
    try:
        pv = pd.read_sql("select * from p8_verdicts", con)
        auto = pd.read_sql("select * from p8_auto_send", con)
        pers = pd.read_sql("select * from p8_persistent_errors", con)
        layers = pd.read_sql("select * from layer_versions", con)
    finally:
        con.close()
    s1 = read_json(config.path("results", "phase01", "summary.json"))
    s2 = read_json(config.path("results", "phase02", "summary.json"))
    s5 = read_json(config.path("results", "phase05", "summary.json"))
    s8 = read_json(config.path("results", "phase08", "summary.json"))
    rel = read_json(config.path("results", "phase07", "reliability_test.json"))
    ed = read_json(config.path("results", "phase05", "endpoint_decision.json"))
    v: dict[str, dict] = {}
    for run, s in x["summary"].items():
        k = X.slug(run)
        nm = X.label(run)
        v[f"{k}.acceptable"] = _val(_pct(s["acceptable"]), s["acceptable"], f"share of acceptable replies of {nm} (natural test emails)")
        v[f"{k}.defect_free"] = _val(_pct(s["defect_free"]), s["defect_free"], f"share of defect-free replies of {nm}")
        v[f"{k}.qi"] = _val(f"{s['qi']:.2f}", s["qi"], f"mean quality index (1-5) of {nm}")
        v[f"{k}.jis"] = _val(_pct(s["jis"]), s["jis"], f"mean judge-independent score of {nm}")
        v[f"{k}.gen_cost"] = _val(_usd(s["gen_cost"]), s["gen_cost"], f"generation cost per reply of {nm} (API cost of generating the reply, common price basis)")
        if s.get("gen_cost_per_acceptable") is not None:
            v[f"{k}.gen_cost_acc"] = _val(_usd(s["gen_cost_per_acceptable"]), s["gen_cost_per_acceptable"], f"generation cost per acceptable reply of {nm} (common price basis)")
    for t in x["tokens"]:
        k = X.slug(t["run_name"])
        nm = X.label(t["run_name"])
        v[f"tokens.{k}.input"] = _val(f"{t['tokens_in_mean']:,.0f}", round(t["tokens_in_mean"]), f"mean input tokens per reply of {nm}", True)
        v[f"tokens.{k}.output"] = _val(f"{t['tokens_out_mean']:,.0f}", round(t["tokens_out_mean"]), f"mean output tokens per reply of {nm}", True)
        v[f"tokens.{k}.reasoning"] = _val(f"{t['tokens_reasoning_mean']:,.0f}", round(t["tokens_reasoning_mean"]), f"mean reasoning tokens per reply of {nm}", True)
        v[f"tokens.{k}.api_usd"] = _val(_usd(t["api_usd_spent_mean"]), t["api_usd_spent_mean"], f"generation cost per reply of {nm}, as spent (processing mode used)", True)
    dsx = next(t for t in x["tokens"] if t["run_name"] == "D-6S/none")
    v["tokens.D6S.reasoning_max"] = _val(f"{dsx['tokens_reasoning_max']:,.0f}", dsx["tokens_reasoning_max"], "largest number of reasoning tokens of a D-6S reply", True)
    v["n.test_emails"] = _val(str(x["summary"]["D-6L/none"]["n"]), x["summary"]["D-6L/none"]["n"], "natural test emails (block 1)")
    v["n.stress_emails"] = _val(str(x["summary_stress"]["D-6L/none"]["n"]), x["summary_stress"]["D-6L/none"]["n"], "aggressive-tone stress emails of the test set")
    v["n.configurations"] = _val(str(len(x["summary"])), len(x["summary"]), "configuration-layer runs on the test set")
    v["n.clean_emails"] = _val(f"{s1['cleaning']['clean_emails']:,}", s1["cleaning"]["clean_emails"], "clean English emails after filtering and deduplication")
    v["n.tags"] = _val(str(len(read_json(config.path('data', 'processed', 'taxonomy.json')))), len(read_json(config.path('data', 'processed', 'taxonomy.json'))), "tags of the taxonomy")
    v["n.dev_emails"] = _val(str(s1["sizes"]["dev"]), s1["sizes"]["dev"], "development emails (dev-A and dev-B)")
    v["company.name"] = _val(s2["company"]["name"], None, "name of the simulated company")
    v["td.tokens"] = _val(f"{s2['td']['tokens']:,}", s2["td"]["tokens"], "tokens of the technical document")
    fl = layers[layers["final"] == 1].iloc[0]
    v["layer.final.items"] = _val(str(int(fl["items"])), int(fl["items"]), "items of the final structured layer")
    v["layer.final.tokens"] = _val(f"{int(fl['tokens']):,}", int(fl["tokens"]), "tokens of the final structured layer")
    v["layer.final.version"] = _val(final, None, "final layer version")
    v["reviewer.model"] = _val("Claude Sonnet 5.5", None, "the primary reviewer")
    v["reviewer.status"] = _val(s5["selection"]["status"], None, "status of the reviewer in the reliability study")
    v["reviewer.kappa_dev"] = _val(f"{s5['selection']['measured']['kappa_overall']:.2f}", s5["selection"]["measured"]["kappa_overall"], "reviewer self-consistency on development data (weighted kappa on overall)")
    v["reviewer.kappa_test"] = _val(f"{rel['self_consistency']['kappa_overall']:.2f}", rel["self_consistency"]["kappa_overall"], "reviewer self-consistency on the test set (weighted kappa)")
    v["reviewer.cross_kappa_test"] = _val(f"{rel['cross_judge']['kappa_overall']:.2f}", rel["cross_judge"]["kappa_overall"], "agreement with the secondary reviewer Claude Opus 5.5 on the test set (weighted kappa)")
    d6l_dev = (ed.get("rates") or {}).get("acceptable") if isinstance(ed.get("rates"), dict) else None
    if d6l_dev is not None:
        v["endpoint.d6l_dev_acceptable"] = _val(_pct(d6l_dev), d6l_dev, "acceptable rate of D-6L on dev, which made defect-free the primary endpoint (rule: above 85%)")
    v["primary.endpoint"] = _val("defect-free replies", None, "the pre-registered primary endpoint")
    v["margin"] = _val(f"{X.MINUS}5 pp", -0.05, "non-inferiority margin of H1")
    for _i, r in pv.iterrows():
        tid = str(r["id"])
        v[f"verdict.{tid}"] = _val(str(r["verdict"]).replace("_", " ") + (f" ({r['robustness']})" if r.get("robustness") else ""), None, f"pre-registered verdict of {tid}: {r['hypothesis']}")
        if pd.notna(r.get("estimate")):
            est = float(r["estimate"])
            v[f"estimate.{tid}"] = _val(_pp(est) if abs(est) < 1.5 and tid != "H6" else f"{est:+.2f}".replace("-", X.MINUS), est,
                                       f"estimate of the confirmatory test {tid} on the primary endpoint")
    ov = x["pre_registered"]["overall"]
    v["verdict.overall"] = _val(f"{ov['verdict'].replace('_', ' ')} ({ov['robustness']})", None, "overall pre-registered verdict on the hypothesis")
    be = s8["cost"]["break_even"]
    v["cost.break_even_tokens"] = _val(f"{be['break_even_tokens_common']:,.0f}", be["break_even_tokens_common"], "layer size (tokens delivered) above which routing becomes cheaper than the whole layer, at the common cached share")
    v["cost.break_even_ratio"] = _val(f"{be['break_even_ratio_common']:.1f}", be["break_even_ratio_common"], "break-even size as a multiple of the final layer")
    v["cost.cached_share_layer_F"] = _val(_pct(be["cached_share_layer_F"]), be["cached_share_layer_F"], "measured cached share of the whole layer in F-6L prompts")
    v["cost.cached_share_layer_A"] = _val(_pct(be["cached_share_layer_A"]), be["cached_share_layer_A"], "measured cached share of the routed layer sections in A-6L prompts")
    for _i, r in pers.iterrows():
        if r["kind"] == "error_category" and bool(r["persistent"]):
            v[f"errors.{r['name']}.min"] = _val(_pct(r["test_min_rate"]), r["test_min_rate"], f"lowest rate of the persistent error {r['name']} over the test runs with company knowledge")
            v[f"errors.{r['name']}.max"] = _val(_pct(r["test_max_rate"]), r["test_max_rate"], f"highest rate of the persistent error {r['name']}")
    ex = auto[(auto["rule"] != "pre-registered") & (auto["query_type"] == "technical")]
    if len(ex):
        e = ex.iloc[0]
        v["auto.exploratory.technical.coverage"] = _val(_pct(e["test_coverage"]), e["test_coverage"], "share of technical test emails sent automatically under the exploratory rule on acceptable (A-6L)", True)
        v["auto.exploratory.technical.acceptable"] = _val(_pct(e["test_rate_sent_acceptable"]), e["test_rate_sent_acceptable"], "acceptable rate of those emails", True)
    v["x.family_size"] = _val(str(x["meta"]["family_size"]), x["meta"]["family_size"], "tests in the exploratory family (Holm)", True)
    v["x.dominated"] = _val(str(sum(d["dominated"] for d in x["dominance"])), sum(d["dominated"] for d in x["dominance"]), "older-generation configurations dominated by a GPT-6 Luna configuration", True)
    v["x.pairs"] = _val(str(len(x["dominance"])), len(x["dominance"]), "GPT-6 Luna vs older-generation pairs compared", True)
    ra = x["cost"]["ratio_api"]
    v["x.ratio_api"] = _val(f"{ra['ratio']:.3f}", ra["ratio"], "ratio of the generation cost per reply F-6L / D-6S (common price basis)", True)
    v["x.ratio_api_inv"] = _val(f"{1 / ra['ratio']:.0f}", 1 / ra["ratio"], "how many times higher the generation cost per reply of D-6S is than that of F-6L", True)
    for g in x["gap_closure"]:
        if g["gap_exists"]:
            k = f"x.gap.{X.slug(g['run'])}.{g['endpoint']}"
            v[k] = _val(f"{g['ratio']:.2f}".replace("-", X.MINUS), g["ratio"], f"share of the D-6L to D-6S gap on {g['endpoint']} closed by {X.label(g['run'])}", True)
    v["spend.openai"] = _val(f"USD {float(read_spend()['openai']):.2f}", float(read_spend()["openai"]), "OpenAI API spend of the whole project")
    v["spend.anthropic"] = _val(f"USD {float(read_spend()['anthropic']):.2f}", float(read_spend()["anthropic"]), "Anthropic API spend of the whole project")
    v["date.gpt41_shutdown"] = _val("14 January 2027", None, "shutdown date of GPT-4.1 mini")
    v["text.main_message"] = _val(x["meta"]["main_message"], None, "the main message of the report and the talk (from the exploratory analysis)", True)
    v["text.refined_hypothesis"] = _val(x["refined_hypothesis"]["text"], None, "the refined hypothesis, for a new pre-registered study", True)
    v["text.verdict_line"] = _val(x["verdict_line"], None, "the pre-registered verdict line")
    stm = {}
    all_st = {}
    cmap = {c["id"]: c for c in x["contrasts"]}
    dmap = {d["id"]: d for d in x["dominance"]}
    gmap = {g["id"]: g for g in x["gap_closure"]}
    for s in x["statements"]:
        rec = {"text": s["text"], "short": s["short"], "verdict": s["verdict"], "exploratory": True, "a_cfg": None, "b_cfg": None}
        if s["id"] in cmap:
            rec["a_cfg"], rec["b_cfg"] = cmap[s["id"]]["a"].split("/")[0], cmap[s["id"]]["b"].split("/")[0]
        elif s["id"] in dmap:
            rec["a_cfg"], rec["b_cfg"] = dmap[s["id"]]["luna"].split("/")[0], dmap[s["id"]]["older"].split("/")[0]
        all_st[s["id"]] = rec
        c = cmap.get(s["id"])
        g = gmap.get(s["id"])
        if (c and (c["group"] == "within" or c["family_contrast"])) or (g and (g["gap_exists"] or g["run"].startswith("F-"))) \
                or s["kind"] == "support":
            stm[s["id"]] = rec
    if x["meta"].get("new_configs"):
        add_phase11(v, stm, all_st, x)
    context = [
        f"Dataset: Customer Support Tickets (Tobi-Bueck/customer-support-tickets on Hugging Face, CC BY-NC 4.0), English synthetic helpdesk emails; tags grouped into a taxonomy, situations urgent, other department and aggressive tone (the last only in rewritten stress emails).",
        f"Simulated company {s2['company']['name']}: a technical document given whole to every configuration with company knowledge, and a structured response layer (question-and-answer entries, guidelines, forms) that adds no facts.",
        "Configurations: D0-6L GPT-6 Luna without company knowledge (reference); D-m model m with the technical document only; A-m model m with classification of topics and situations and the routed structured layer (layer v1 or the final layer); F-m model m with the document and the whole structured layer and no classification (F-6L in the main study; F-4.1m, F-5.4m and F-6S added by the pre-registered addendum); D-6S GPT-6 Sol (the stronger, more expensive model) with the document only. Low-cost models: GPT-4.1 mini (4.1m), GPT-5.4 mini (5.4m), GPT-6 Luna (6L).",
        "Reasoning effort was fixed per configuration before the test: minimum for the small models (GPT-4.1 mini at temperature 0), default for GPT-6 Sol.",
        "Every reply was judged by an automated reviewer (Claude Sonnet 5.5, a program with a frozen rubric that judges facts only against the technical document and never sees the layer, tags or configuration) and by deterministic checks (judge-independent score, JIS).",
        "Endpoints: acceptable = overall and factual accuracy at least 4 of 5 and no critical error (a usable reply); defect-free = acceptable with no error at all (a flawless reply); QI = mean of six dimension scores.",
        "The primary endpoint (defect-free), the test size, the hypotheses H1-H7 and their tests were fixed on development data and pre-registered before the test set was opened; the layer was revised on development data only.",
        "H1: a small model with the architecture is non-inferior to D-6S on the primary endpoint (margin -5 pp) at a lower cost per acceptable reply; H2: architecture vs document only; H3: layer revision; H4: routing (A-6L) vs whole layer (F-6L); H5: architecture reduces dependence on model power; H6: consistency; H7: by query type and situation.",
        "Persistent errors on every configuration: wrong handling and imprecise content, attributed mostly to generation (the model had the right guidance in the prompt but still made the error).",
        "Cost: the cost of a configuration is its generation cost, the API cost of the calls that produce its replies (generation, plus classification for the A configurations) at the common price basis (standard list prices with the measured cached share). Review and correction time and the cost of the Claude evaluation are never the cost of a configuration; a cost model with review time is used only inside the pre-registered H1 verdict rule and is not discussed in these texts.",
        "Pre-registered addendum (written after the main test results were known, before any reply of the new configurations was generated): the four models with the document only (D) and with the document plus the whole layer (F) on the same test emails; 16 tests with Holm correction: E1 the layer's effect on each model, E2 non-inferiority of F-6L to F-6S (margin -5 pp), E3 F-6L against F-4.1m and F-5.4m, E4 the model x layer interaction. Addendum results are confirmatory within the addendum, not exploratory, and are always named as results of the pre-registered addendum.",
        "The exploratory analysis was defined after the test results were known; it compares model generations, the GPT-6 configurations and tokens and the generation cost, with Holm correction within its own family, and never changes a pre-registered verdict.",
        "The methodological choices that differ from the proposal: an automated reviewer in place of manual human review, and the company's technical document given to the main baseline (D0-6L keeps the proposal's comparison without company knowledge as a reference).",
    ]
    bib = __import__("src.report.references", fromlist=["load_bib"]).load_bib()
    refs = [{"key": k, "what": e.get("what", "")} for k, e in bib.items()]
    return {"values": v, "statements": stm, "all_statements": all_st, "context": context, "references": refs,
            "final_layer": final}


def read_spend() -> dict:
    from src.report.memoria import spend_by_provider

    return spend_by_provider()


def prompt_facts(f: dict) -> str:
    """The facts sheet as given to the drafting model (without the full list of statements)."""
    vals = {k: {"text": v["display"], "meaning": v["meaning"], "exploratory": v["exploratory"]} for k, v in f["values"].items()}
    st = {k: {"full": s["text"], "short": s["short"]} for k, s in f["statements"].items()}
    return json.dumps({"values": vals, "statements": st, "context": f["context"], "references": f["references"]},
                      indent=1, ensure_ascii=False, sort_keys=True)


FALLBACK = {
    "abstract": ("This project asked whether company structure lets a lower-cost language model answer the customer-support "
                 "emails of a simulated company as well as a stronger model that has only the company's technical document. "
                 "GPT models answered {{v:n.test_emails}} natural test emails in {{v:n.configurations}} configurations; an "
                 "automated reviewer and deterministic checks judged every reply, and the hypotheses and the primary endpoint "
                 "({{v:primary.endpoint}}) were pre-registered on development data. {{v:text.verdict_line}} A pre-registered "
                 "addendum then compared the four models with the document only and with the whole structured layer: "
                 "{{s:add.E1.summary}} In an exploratory analysis of the same test results, defined after the confirmatory "
                 "analysis: {{v:text.main_message}}"),
    "introduction": ("Companies increasingly give a language model their technical documentation and let it answer customer "
                     "emails. This project tested whether structure added on top of that documentation (classification of "
                     "the email, a structured response layer and automated review) lets a lower-cost model replace a "
                     "stronger one. The pre-registered analysis and an exploratory analysis of the same test results are "
                     "reported apart."),
    "related_work": ("Large language models follow instructions given in the prompt [@brown2020fewshot; @ouyang2022instructgpt], "
                     "and retrieval-augmented generation grounds their answers in documents [@lewis2020rag; @gao2023ragsurvey; "
                     "@chen2024ragbench]. Language models are also used as judges of generated text, with known biases "
                     "[@zheng2023judge; @liu2023geval; @wang2023fair; @panickssery2024selfpref]. The study follows the "
                     "practice of pre-registration and non-inferiority testing [@nosek2018prereg; @piaggio2012consort]."),
    "discussion": ("The pre-registered hypothesis is not supported on defect-free replies: the persistent errors (wrong "
                   "handling and imprecise content) come from generation, so structure in the prompt does not remove them. "
                   "In the pre-registered addendum, {{s:add.E1.summary}} {{s:add.E2.summary}} In the exploratory analysis, "
                   "model generation mattered more than structure. Routing by classification did not pay at this layer size."),
    "conclusion": ("{{v:text.verdict_line}} In the pre-registered addendum, {{s:add.E1.summary}} The main message comes from "
                   "the exploratory analysis: {{v:text.main_message}} The refined hypothesis, for a new pre-registered "
                   "study, is: {{v:text.refined_hypothesis}}"),
}


# ------------------------------------------------------------------------------------------
# Phase 11: the pre-registered addendum (E1-E4) and the whole-layer configurations
# ------------------------------------------------------------------------------------------

EP_NAME = {"acceptable": "acceptable (usable) replies", "defect_free": "defect-free replies"}
MODEL_NAME = {"4.1m": "GPT-4.1 mini", "5.4m": "GPT-5.4 mini", "6L": "GPT-6 Luna", "6S": "GPT-6 Sol"}


def _pp_ci(ci) -> str:
    return f"95% CI {_pp(ci[0])} to {_pp(ci[1])}"


def _fmt_p(p) -> str:
    p = float(p)
    return "< 0.001" if p < 0.001 else f"= {p:.3f}"


def addendum_statement(t: dict) -> dict:
    """Rule-based sentence of one addendum test (the wording rules of the exploratory statements, labelled as a
    result of the pre-registered addendum)."""
    ep, grp = t["endpoint"], t["group"]
    head = f"Pre-registered addendum ({grp}), {EP_NAME[ep]}"
    if grp == "E4":
        sig = float(t["p_holm"]) < 0.05
        core = ("the layer's effect depends on the model" if sig else "the layer's effect does not differ significantly between "
                "the four models")
        text = (f"{head}: {core} (model x layer interaction, Wald {float(t['statistic']):.2f} with {int(t['df'])} df; "
                f"Holm-adjusted p {_fmt_p(t['p_holm'])}).")
        short = f"{core} on {EP_NAME[ep]} (pre-registered addendum)"
        return {"text": text, "short": short, "verdict": "interaction" if sig else "no_interaction", "a": None, "b": None}
    a, b = [x.strip() for x in t["contrast"].split(" vs ")]
    est, ci = float(t["estimate"]), t["ci"]
    if grp == "E2":
        ok = t["result"] == "non-inferior"
        core = (f"{a} is not worse than {b} at the {X.MINUS}5 pp margin" if ok else
                f"non-inferiority of {a} to {b} at the {X.MINUS}5 pp margin is not shown")
        tail = "for non-inferiority"
        verdict = "not_worse" if ok else "not_shown"
    else:
        better = t["result"] == "a better"
        worse = t["result"] == "b better"
        core = (f"{a} is better than {b}" if better else f"{a} is worse than {b}" if worse else
                f"{a} is not significantly different from {b}")
        tail = "for the difference"
        verdict = "better" if better else "worse" if worse else "not_different"
    text = f"{head}: {core} ({_pp(est)}, {_pp_ci(ci)}; Holm-adjusted p {_fmt_p(t['p_holm'])} {tail})."
    short = f"{core} on {EP_NAME[ep]} ({_pp(est)}; pre-registered addendum)"
    return {"text": text, "short": short, "verdict": verdict, "a": a, "b": b}


def add_phase11(v: dict, stm: dict, all_st: dict, x: dict) -> None:
    s = read_json(config.path("results", "phase11", "stats.json"))
    cons = read_json(config.path("results", "phase11", "consistency.json"))
    rel = read_json(config.path("results", "phase11", "reliability_test.json"))
    fam = {t["id"]: t for t in s["family"]}
    for tid, t in fam.items():
        st = addendum_statement(t)
        rec = {"text": st["text"], "short": st["short"], "verdict": st["verdict"], "exploratory": False,
               "a_cfg": st["a"].split("/")[0] if st["a"] else None, "b_cfg": st["b"].split("/")[0] if st["b"] else None}
        stm[f"add.{tid}"] = rec
        all_st[f"add.{tid}"] = rec
        v[f"add.{tid}.p"] = _val(f"p {_fmt_p(t['p_holm'])}", float(t["p_holm"]), f"Holm-adjusted p of the addendum test {tid}")
        if t.get("estimate") is not None:
            v[f"add.{tid}.estimate"] = _val(_pp(t["estimate"]), float(t["estimate"]), f"estimate of the addendum test {tid} ({t['contrast']}, {t['endpoint']})")
    e1 = [fam[f"E1-{m}-{ep}"] for m in MODEL_NAME for ep in ("acceptable", "defect_free")]
    acc_up = [t for t in e1 if t["endpoint"] == "acceptable" and t["result"] == "a better"]
    df_up = [t for t in e1 if t["endpoint"] == "defect_free" and t["result"] == "a better"]
    df_ns = [t for t in e1 if t["endpoint"] == "defect_free" and t["result"] != "a better"]

    def models(ts):
        names = [MODEL_NAME[t["id"].split("-")[1]] for t in ts]
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]

    def rng(ts):
        lo, hi = min(float(t["estimate"]) for t in ts), max(float(t["estimate"]) for t in ts)
        return f"{_pp(lo)} to {_pp(hi)}"

    parts = []
    if acc_up:
        parts.append(f"the whole layer gave significantly more acceptable replies for {models(acc_up)} ({rng(acc_up)})")
    if df_up:
        parts.append(f"significantly more defect-free replies for {models(df_up)} ({rng(df_up)})")
    if df_ns:
        parts.append(f"no significant change in defect-free replies for {models(df_ns)}")
    text = "Pre-registered addendum (E1): " + ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1] + "."
    rec = {"text": text, "short": text.rstrip("."), "verdict": "summary", "exploratory": False, "a_cfg": None, "b_cfg": None}
    stm["add.E1.summary"] = all_st["add.E1.summary"] = rec
    e2a, e2d = fam["E2-acceptable"], fam["E2-defect_free"]
    text = (f"Pre-registered addendum (E2): with the whole layer, GPT-6 Luna {'was not worse than' if e2a['result'] == 'non-inferior' else 'was not shown to be non-inferior to'} "
            f"GPT-6 Sol on acceptable replies ({_pp(e2a['estimate'])}, {_pp_ci(e2a['ci'])}), and "
            f"{'was not worse on' if e2d['result'] == 'non-inferior' else 'non-inferiority was not shown on'} defect-free replies "
            f"({_pp(e2d['estimate'])}, {_pp_ci(e2d['ci'])}), at the {X.MINUS}5 pp margin.")
    rec = {"text": text, "short": text.rstrip("."), "verdict": "summary", "exploratory": False, "a_cfg": None, "b_cfg": None}
    stm["add.E2.summary"] = all_st["add.E2.summary"] = rec
    v["add.n_tests"] = _val(str(s["n_tests"]), s["n_tests"], "tests in the family of the pre-registered addendum (Holm)")
    for r in s["secondary"]["cost"]["ratios"]:
        k = "f6s_f6l" if r["b"].startswith("F-6L") else "f6s_d6s"
        v[f"add.ratio.{k}"] = _val(f"{r['per_reply']:.1f}", r["per_reply"], f"ratio of the generation cost per reply {r['a']} / {r['b']} (common price basis)")
        v[f"add.ratio.{k}.acc"] = _val(f"{r['per_acceptable']:.1f}", r["per_acceptable"], f"ratio of the generation cost per acceptable reply {r['a']} / {r['b']}")
    for run, c in cons["runs"].items():
        k = X.slug(run)
        v[f"cons.{k}.sd"] = _val(f"{c['mean_sd_overall']:.3f}", c["mean_sd_overall"], f"mean per-email SD of overall over three generations of {X.label(run)}")
    v["rel11.kappa_self"] = _val(f"{rel['self_consistency']['kappa_overall']:.2f}", rel["self_consistency"]["kappa_overall"], "reviewer self-consistency on the Phase 11 replies (weighted kappa)")
    v["rel11.kappa_cross"] = _val(f"{rel['cross_judge']['kappa_overall']:.2f}", rel["cross_judge"]["kappa_overall"], "agreement of the primary and the secondary reviewer on the Phase 11 replies (weighted kappa)")
    for run in sorted(x["summary_stress"]):
        if run.startswith(("F-6L/", "F-6S/", "D-6S/", "D-6L/")):
            k = X.slug(run)
            v[f"stress.{k}.acceptable"] = _val(_pct(x["summary_stress"][run]["acceptable"]), x["summary_stress"][run]["acceptable"], f"acceptable rate of {X.label(run)} on the stress set")
            v[f"stress.{k}.defect_free"] = _val(_pct(x["summary_stress"][run]["defect_free"]), x["summary_stress"][run]["defect_free"], f"defect-free rate of {X.label(run)} on the stress set")
    setups = sorted({r.split("/")[0] for r in x["summary"]})
    v["n.setups"] = _val(str(len(setups)), len(setups), "configurations (model and knowledge) compared on the test set")
    tok = {t["run_name"]: t for t in x["tokens"]}
    f6s = next((r for r in tok if r.startswith("F-6S/")), None)
    if f6s:
        v["tokens.F6S.reasoning_max"] = _val(f"{tok[f6s]['tokens_reasoning_max']:,.0f}", tok[f6s]["tokens_reasoning_max"], "largest number of reasoning tokens of an F-6S reply", True)
    v["budget.openai_cap"] = _val("USD 30", 30, "OpenAI budget cap of the project, set by the author")
