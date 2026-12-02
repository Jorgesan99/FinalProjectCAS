# CAS Final Project — Action Plan: Phase Plans (Part 3, Phase 11)

Phase 11 completes the comparison of the four GPT models with the company document only and with the document plus the whole structured layer. Phases 0–5 are in `action-plan-phases.md` and Phases 6–10 in `action-plan-phases-2.md`. Conventions, the execution model, the memoria rules and autonomous decisions are in `action-plan.md`; the settings below extend its §2.4–§2.6 and §4, and the first Phase 11 run writes them into `action-plan.md` (in the Project and in `docs/`).

---

## Settings for Phase 11

### Configurations of the whole-layer comparison

| config_id | Model, effort | Technical document | Structured layer | Source |
|---|---|---|---|---|
| D-4.1m | GPT-4.1 mini, temp 0 | Whole | None | Phase 7 |
| D-5.4m | GPT-5.4 mini, min | Whole | None | Phase 7 |
| D-6L | GPT-6 Luna, min | Whole | None | Phase 7 |
| D-6S | GPT-6 Sol, default | Whole | None | Phase 7 |
| F-6L | GPT-6 Luna, min | Whole | Whole final layer | Phase 7 |
| **F-4.1m** | GPT-4.1 mini, temp 0 | Whole | Whole final layer | Phase 11 |
| **F-5.4m** | GPT-5.4 mini, min | Whole | Whole final layer | Phase 11 |
| **F-6S** | GPT-6 Sol, default | Whole | Whole final layer | Phase 11 |
| D-6S-min (secondary) | GPT-6 Sol, min | Whole | None | Phase 11, budget permitting |
| F-6S-min (secondary) | GPT-6 Sol, min | Whole | Whole final layer | Phase 11, budget permitting |

- Together they form a model × knowledge design: four models (two generations before GPT-6, and the low-cost and strong GPT-6 models), each with the document only and with the document plus the whole layer. D0-6L remains the reference without company knowledge.
- The architecture configurations (classification with a routed layer: A-4.1m, A-5.4m, A-6L) keep their place in the pre-registered analysis (H1–H5) and are not extended to other models: H4 showed that the whole layer gives more defect-free replies than routing, and with provider caching the whole layer is also cheaper at this layer size.
- Every new configuration receives exactly the F-6L prompt: `generator_base_v1` with `generator_full_v1`, the technical document and the final layer (`knowledge/final.json`), and the same output schema. Only the model and its reasoning effort differ.
- Processing: GPT-4.1 mini through the Batch API, as D-4.1m; GPT-5.4 mini and GPT-6 Sol through Flex with the paced rounds of §2.9, the Batch API as fallback. GPT-4.1 mini runs first (shutdown on 14 Jan 2027).

### Budget

- `openai_cap_usd: 30` in `configs/experiments.yaml`, set by the author (prepaid credit topped up accordingly). The Anthropic cap is unchanged.
- Projected OpenAI spend of Phase 11: about USD 5.5 for F-4.1m, F-5.4m and F-6S (316 test emails each, the F-6S consistency study, the dev pilot and retries) and about USD 1.5 for the two secondary configurations.
- The secondary configurations run only if the projection made after the pilot, including them, stays within 80% of the OpenAI cap (USD 24 in total spend). A projection of the main configurations above the cap, or a provider response for missing credit, is a money stop.

### Cost of a configuration

- The cost of a configuration is its **GPT generation cost**: the OpenAI API cost of the calls that produce its replies (generation, plus classification for the A configurations), per reply and per acceptable reply, at the common price basis (standard list prices with the measured cached share) and as actually spent, reported with the tokens per reply (input, cached, output, reasoning).
- The presentation, speaker notes, question bank, demo script, dashboard and the main text of the report use only this cost. The calls of the evaluation (Claude reviewer, corrections, utility tasks) are project costs and never part of a configuration's cost.
- The cost model of Phase 8 (review and correction time) is part of the pre-registered analysis, because the H1 verdict rule refers to it: it stays in the report's methodology and appendix and in memoria section 10, labelled as the pre-registered cost model, and is used for no other comparison.
- The exploratory cost contrasts of Phase 10 are computed on the generation cost. The refined hypothesis (`exploratory.refined_hypothesis`) reads: "Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower generation cost."

---

## Phase 11 — Whole-layer comparison across the four models

**Objective:** complete the model × knowledge comparison on the same locked test emails, under a pre-registered addendum written before the new replies are generated, and bring the exploratory analysis, dashboard, report, memoria, presentation and package up to date. `configs/analysis_plan.yaml`, the verdicts H1–H7 and the outputs of Phases 0–9 do not change.

**Entry requirements**
- Gates 0–10 = pass or degraded; replay validation of Phases 0–10 passes.
- `openai_cap_usd: 30` in `configs/experiments.yaml`, recorded as an `author_decision` event in `results/logs/runner.jsonl` and in `docs/decisions.md`.
- Frozen: generator prompts, technical document and fact catalogue, final layer, `reviewer_v1` and rubric, rule checks v3, the primary reviewer (Claude Sonnet 5.5) and the secondary reviewer (Claude Opus 5.5).

**Steps**
1. **Settings:** the new configurations in `configs/experiments.yaml` (block `extension`, with the reasoning effort of each configuration and the secondary configurations flagged); the settings section above written into `action-plan.md` (§2.4 models, §2.5 configurations, §2.6 budget, §4 phase chain).
2. **Pilot on dev** (no test access): the 20 natural dev-A pilot emails of Phase 4, for F-4.1m, F-5.4m, F-6S, D-6S-min and F-6S-min.
   - Technical validation as in Phase 4 (schema, empty reply, language, placeholders); the frozen templates are never edited, and a template defect is an autonomous decision.
   - Tokens and generation cost per reply; reviews by the frozen reviewer (descriptive only).
3. **Budget projection** from the pilot costs: every test run (316 emails per configuration), the F-6S consistency study and 10% retries; the decision on the secondary configurations by the 80% rule; written to `results/phase11/budget.json`.
4. **Pre-registered addendum** `configs/analysis_plan_addendum.yaml`, written before any test generation of the new configurations, with its `written` time and content hash in the manifest. It states that it was written after the Phase 7 results were known and leaves `analysis_plan.yaml` unchanged. Contents:
   - test block 1 (the same 261 natural test emails and 55 stress emails), the configurations of the whole-layer comparison and the layer version;
   - endpoints: `acceptable` and `defect_free` (co-primary within the addendum), QI and JIS; the generation cost as defined above;
   - **addendum family** (Holm, α = 0.05, 16 tests):
     - **E1, the layer's effect on each model** (8 tests): F-m vs D-m for m ∈ {4.1m, 5.4m, 6L, 6S}; exact McNemar, two-sided; on `acceptable` and on `defect_free`;
     - **E2, whether the stronger model is worth it with the layer** (2 tests): non-inferiority of F-6L to F-6S at a margin of −5 pp; one-sided paired bootstrap (10,000 resamples by ticket); on `acceptable` and on `defect_free`;
     - **E3, model generation with the layer** (4 tests): F-6L vs F-4.1m and F-6L vs F-5.4m; exact McNemar, two-sided; on `acceptable` and on `defect_free`;
     - **E4, whether the layer's effect depends on the model** (2 tests): model × layer interaction across the four models in a GEE logistic model clustered by ticket (exchangeable correlation), Wald test with 3 df; on `acceptable` and on `defect_free`. With an empty model × layer cell, the bootstrap Wald test on the risk-difference scale, as in Phase 7;
   - **secondary analyses** (outside the family): QI and JIS for the E1–E3 contrasts; generation cost per reply and per acceptable reply with bootstrap CIs, and the ratios F-6S / F-6L and F-6S / D-6S; tokens and reasoning tokens per reply; consistency of F-6S (`sample_index` 1 and 2 on the 50 consistency emails of Phase 7) against D-6S and F-6L; results by query type and situation; the stress set reported separately; the reasoning effort of GPT-6 Sol (D-6S vs D-6S-min, F-6S vs F-6S-min), when the secondary configurations run;
   - statements: the rule-based wording of Phase 10, step 1.
5. **Test access:** `src/guards.py` releases block 1 and the test stress set to Phase 11 once gates 0–10 pass and the addendum exists; every access is logged in `results/logs/test_access.jsonl`. The test-lock assertion accepts entries from Phase 7 written after `analysis_plan.yaml` and entries from Phase 11 written after the addendum. Phases 0–10 replay validation passes after the change.
6. **Generation:** GPT-4.1 mini first, then GPT-5.4 mini and GPT-6 Sol; paced Flex rounds, the stall rule, the completion pass and the last batch pass of §2.9. Usage-policy refusals and requests without a provider result are system errors and count as not acceptable.
7. **Consistency study:** F-6S on the 50 consistency emails of Phase 7, with `sample_index` 1 and 2 (real calls).
8. **Reviews and checks:** the frozen reviewer through Message Batches; a separate correction call for a 25% random sample of the non-acceptable replies whose review has no corrected response; rule checks v3 and JIS; self-consistency on 5% of the replies; the secondary reviewer on 50 natural test replies per new configuration; structure and length bias checks.
9. **Metrics and statistics** for every configuration of the whole-layer comparison (the Phase 7 configurations read from `results.sqlite`), with the methods of Phase 7: every endpoint, results by query type and situation, consistency, tokens, generation cost per reply and per acceptable reply; the addendum family with Holm; the GEE models; effect sizes; the same contrasts on JIS for the robustness label.
10. **Database:** Phase 11 writes its own tables `p11_*` (responses, reviews, rule checks, consistency, metrics, statistics, tokens, generation cost) in `results/results.sqlite`; the Phase 7–10 tables are unchanged.
11. **Exploratory analysis:** step 1 of Phase 10 is run again with the generation cost in place of the total cost per email; the model-generation table and the within-GPT-6 comparison include the whole-layer configurations; statements, figures and `p10_*` tables are rebuilt as shared outputs, verified against the manifest of the latest phase that built them.
12. **Dashboard:** the view **Document vs whole layer (four models)**: the 2 × 4 grid of `acceptable` and `defect_free` with CIs, QI, JIS and the generation cost per reply and per acceptable reply. The new configurations join the overview, model gap, consistency, errors, cost vs quality and case-explorer views. Every cost shown is the generation cost; the pre-registered cost model appears only as a note in the Verdicts view. The numbers of the existing configurations stay as in Phase 9.
13. **Report and memoria:**
    - memoria section 9 gains the part **Whole-layer comparison across the four models (pre-registered addendum)**, and report chapter 8 a section 8.3 with the same content;
    - the framing sections (abstract, discussion, conclusion) are redrafted by the utility model from the updated statements;
    - every cost sentence uses the generation cost;
    - limitations: the addendum was written after the main test results were known; the layer was revised on GPT-6 Luna's errors only; reasoning effort differs between the low-cost models and GPT-6 Sol.
14. **Presentation:** `presentation/deck.md`, `deck.pptx` and `deck.pdf`, the speaker notes, the question bank and the demo script follow the author's 10-slide structure, with costs as generation cost only:
    1. Title: "Bigger model or better structure?"
    2. The project: what it does and its key figures
    3. The author's three reasons for choosing the project
    4. A fictional company that takes the newest model without any architecture, and its problems
    5. Method: models × knowledge, the two measures and the independent judge
    6. Pre-registered result (unchanged)
    7. Finding 1: model generation
    8. Finding 2: document vs whole layer for the four models, with GPT-6 Luna vs GPT-6 Sol
    9. Finding 3: routing by classification does not pay
    10. Recommendation and refined hypothesis

    The question bank adds: "Is GPT-6 Sol better with the layer, and is it worth its cost?", "Why was routing left out of the four-model comparison?" and "Why do you report only the generation cost?". The Claude Slides deck (https://claude.ai/artifact/ERfHztt3MMbWYqXUcVp9aL) is updated with the new numbers (slides 5, 7, 8 and 10) when the run has the Artifact tools; otherwise the run writes the updated slide texts to `presentation/slides_update.md` and says so in its notification.
15. **Package:** README (Phase 11 command, run time and cost), `CAS-final-project.zip` rebuilt, and the replay check in a clean copy (`validate <phase> --mode replay` for Phases 0–11: every content hash reproduced, zero provider requests).
16. **Memoria** build and gate.

**Validation tests and exit gate**
- `test_addendum_before_generation`: the addendum precedes the first Phase 11 test call; its hash equals the manifest; `analysis_plan.yaml` and `verdicts.json` equal their manifests.
- `test_same_block`: the emails used equal block 1 and the stress set of Phase 7.
- `test_frozen_inputs`: prompts, document, final layer, reviewer, rubric and checks equal their frozen hashes; every new configuration's rendered prompt equals F-6L's for the same email.
- `test_gpt41_first_p11`, `test_completeness`, `test_review_schema`, `test_endpoint_logic`, `test_rubric_independence`, `test_consistency_real_calls`.
- `test_stats_reproducible`; `test_addendum_adherence`: every comparison of the addendum is computed, and no other comparison is labelled confirmatory.
- `test_generation_cost_only`: every cost in the deck, notes, question bank, demo script, dashboard cost views and the report's main text equals a generation-cost table value; review-time costs appear only in the pre-registered cost-model sections.
- `test_cost_reconciliation`: database totals equal the call log.
- `test_earlier_phases_unchanged`: replay validation of Phases 0–10 passes, with shared outputs verified against the latest phase that rebuilt them.
- `test_exploratory_labels`, `test_statement_wording`, `test_presentation` (10 slides in the order above, notes on every slide, every number traceable), `test_package`, `test_test_lock`, `test_memoria`.
- Gate = all pass (`degraded` under the usual rules).

**Auto-fix:** as in Phase 7 for model calls, and as in Phase 10 for drafted texts and slides.
