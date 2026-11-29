# CAS Final Project — Action Plan: Phase Plans (Part 2, Phases 6–10)

Phase plans 6–10. Phases 0–5 are in `action-plan-phases.md`. Conventions, configurations, endpoints, hypotheses, budgets, the execution model, the memoria rules and author actions are in `action-plan.md` (§2.x).

Each phase lists: **Objective · Entry requirements · Steps · Considerations · Success criteria · Outputs (→ next phase) · Validation tests and exit gate · Auto-fix**.

---

### Phase 6 — Structured layer revision loop (development set only)

**Objective:** improve the structured layer from errors observed on dev-A, measure each version on dev-B, freeze the best version without touching the test set, and write the pre-registered analysis plan. The technical document never changes.

**Entry requirements**
- Gate 5 = pass or degraded.
- Dev reviews and deterministic checks for A-6L and F-6L with layer v1; `response_layer_v1.json`; `technical_doc.md`; `applicability_dev_v1.parquet`; predictions, thresholds and routers; `endpoint_decision.json`; `budget_decision.json`.

**Steps (iteration k = 1…K, with K from the budget decision, at most 3)**
1. **Error analysis on dev-A** (A-6L at v_k; F-6L at v1 in the first iteration):
   - cluster errors first by error category × situation, then by tag and query type; a cluster needs at least 3 dev-A examples;
   - attribute each error to a cause, using the applicability labels:
     - **classification:** an applicable item (by gold tag or situation) was not routed (A only);
     - **layer:** no applicable item, or an ambiguous one;
     - **generation:** an applicable item was in the prompt but not followed;
     - **document:** the needed fact is not in the technical document. It is recorded as a document gap; the layer may only tell the model to escalate or to say that the team will confirm.
2. **Reviser agent** (utility model):
   - **input:** layer v_k, the technical document, the remaining token budget per section, and the top error clusters, each with ≤ 3 dev-A examples (email, response, review, corrected response);
   - **output:** a structured change list (add / modify / deprecate an item), each change linked to an error cluster, with a justification;
   - **constraints:** ≤ 15 changes per iteration; within the token budget (Phase 2, step 5); every new or changed item applies to ≥ 3 dev-A emails according to the applicability labeller; no item specific to one email; no new facts (every fact comes from the technical document).
3. **Apply** changes programmatically (atomic per change) → `response_layer_v{k+1}.json/.md`; append them to `CHANGELOG.md`; run every Phase 2 layer test, including traceability and budget.
4. **Applicability labels** for the new and changed items on all dev emails (unchanged items keep their labels).
5. **Generation and review** of A-6L on all dev emails with v{k+1} (Phase 4 pipeline, Phase 5 reviewer and checks).
6. **Stopping rule** (on the primary endpoint of `endpoint_decision.json`):
   - **accept** v{k+1} if:
     - on dev-A, the primary endpoint improves by ≥ 3 pp **or** mean `overall` improves by ≥ 0.10; **and**
     - on dev-B, the one-sided 90% bootstrap lower bound of the change is above −3 pp for the primary endpoint and above −0.05 for mean `overall`; **and**
     - the dev-B unsupported-claim rate does not increase;
   - **stop** at the first rejected version or after K iterations;
   - **final version** = the accepted version with the best dev-B primary endpoint (ties → the shorter layer);
   - if no version is accepted, the final version is v1, H3 is reported as not testable (no revision met the stopping rule), and Phase 7 runs each A configuration once with v1.
7. **Routing adjustment** (its own version step): if classification-caused errors exceed 40% of the errors after the last accepted version, the thresholds are re-tuned on dev-A and the result is evaluated as version `v{k}r` with the same stopping rule and the layer unchanged. At most once.
8. **Evolution data:** the reviewer never sees the layer and always judges against the same document, so the scores of all versions are directly comparable. `evolution_dev.parquet` collects them per version, with the deterministic checks and JIS.
9. **Final files:** `knowledge/final.json` (final layer version and hash, routing version, reference to `frozen.json`).
10. **Pre-registration:** `configs/analysis_plan.yaml`, written before any test access, contains:
    - the configurations and layer versions to run on test, the test block and expansion items (from `budget_decision.json`), and the expected precision;
    - the primary endpoint, the secondary endpoints and the margins (−5 pp, or −0.15 QI);
    - the confirmatory family of §2.5 (10 tests, or 9 without H3), with tests, α = 0.05 and Holm correction;
    - the H1 verdict rule, the gap-closure ratio, the overall verdict rule and the robustness label;
    - the GEE specification for H5 and H7;
    - the definitions of query types, situations and covered emails;
    - the value-class rules, the cost-model parameters and the automatic-sending rule of Phase 8;
    - the reviewer model and its status (pass or degraded).
11. **Memoria:** section 8 (error attribution and the reviser agent; each iteration's changes, summarised from the changelog; document gaps; dev-A and dev-B metrics per version with the evolution chart; the stopping decision; the pre-registered analysis). Update section 4 (layer versions, final item counts, budget use).

**Considerations**
- Revisions use dev-A only; dev-B is an internal hold-out that detects overfitting before the test. With 200 dev-B emails the CI of a difference is about ±6 pp, which is why the rule uses a bootstrap bound.
- The reviser learns from the reviewer's feedback, while the rubric stays general and independent of the layer, and the deterministic checks give a judge-independent signal on every version.
- The loop runs on GPT-6 Luna only. The other small models receive v1 and the final version on the test set, which also tests whether the revisions transfer to other models.

**Success criteria:** at least one evaluated revision; a frozen final version (possibly v1); a changelog linking every change to its errors; the analysis plan written.

**Outputs (→ Phase 7)**

| Output | Used by |
|---|---|
| `knowledge/response_layer_vN.json/.md` (all versions), `knowledge/final.json`, `knowledge/applicability_dev_vN.parquet` | Phase 7 |
| `knowledge/CHANGELOG.md` | Phase 10 |
| `results/phase06/iteration_k/` (error analysis, attribution, document gaps, change list, dev metrics) | Phases 8, 10 |
| `results/phase06/evolution_dev.parquet` | Phase 7 (loaded into the database) |
| Updated thresholds (if changed) | Phase 7 |
| `configs/analysis_plan.yaml` | Phase 7 |
| `results/gates/phase06.json` = pass | Phase 7 |

**Validation tests and exit gate**
- `test_layer_versions_valid`: every version passes the Phase 2 layer tests, including the token budget.
- `test_no_new_facts`: 0 unsupported facts in every version.
- `test_document_frozen`: document and catalogue hashes equal `frozen.json`.
- `test_changelog_matches_diff`.
- `test_change_traceability`: every change links to a dev-A error cluster.
- `test_generality`: each new or changed item applies to ≥ 3 dev-A emails; no item shares an 8-word sequence with any dev email.
- `test_stopping_rule`: the final version follows the rule recomputed from the stored metrics.
- `test_preregistration`: `analysis_plan.yaml` exists, contains every element of step 10, and precedes any test access (the access log is empty).
- Gate = all pass.

**Auto-fix:** rejected changes are dropped individually; a version that fails the layer tests is regenerated once with the failing test's message, otherwise the iteration counts as rejected.

---

### Phase 7 — Final evaluation on the test set (run once)

**Objective:** an unbiased comparison of every configuration on unseen emails, with confidence intervals, the pre-registered tests, a consistency study and judge-independent results.

**Entry requirements**
- Gates 0–6 = pass or degraded.
- Test pool hash equals the manifest; the block is fixed in `analysis_plan.yaml`.
- Frozen prompts, rubric, routers, thresholds, document, layer v1 and final.
- Remaining budget ≥ projected Phase 7 cost.

**Steps**
1. Unlock the test block and the test stress set through the guard (logged).
2. **GPT-4.1 first** (§2.10): steps 3–5 run for D-4.1m and A-4.1m before any other configuration.
3. **Applicability labels** for every test email, for layer v1 and the final layer (utility model).
4. **Classification:** the baseline and the LLM classifiers needed by the routers of the A configurations (and the GPT-6 Sol classifier if A-6S is in the plan) → test predictions and metrics.
5. **Generation:** every configuration and layer version in the analysis plan, on all test emails and the stress set: D0-6L, D-4.1m, D-5.4m, D-6L, D-6S, D-6S-min; A-4.1m, A-5.4m and A-6L with v1 and the final layer (once if the final layer is v1); F-6L with the final layer; the expansion items. Flex or Batch for every run.
6. **Consistency study:** 50 test emails, stratified by query type and situation, × 2 extra generations (`sample_index` 1 and 2) for D-6L, A-6L, F-6L and D-6S.
7. **Review** every response with the frozen reviewer, plus the deterministic checks and JIS. Corrected responses for a 25% random sample of non-acceptable responses.
8. **Reliability on test:** self-consistency on 5% of responses (`sample_index = 1`); the secondary reviewer on 50 responses per configuration; per-configuration and structure bias checks.
9. **Metrics per configuration:**
   - every endpoint, mean score per dimension, error rates by category, JIS;
   - results by query type and situation (primary), by tag (exploratory) and by tag combination (n ≥ 10, exploratory);
   - covered vs not covered emails (applicability labels of the layer each configuration received);
   - convention compliance (reported separately);
   - **consistency:** run-to-run (per-email standard deviation of `overall`, agreement on the primary endpoint, agreement on the key facts stated and on the handling) and cross-email (distinct values stated per fact type within a tag; statements contradicting the document);
   - tokens, API cost per email at the common price basis (classification included for A) and actual spend, **cost per acceptable response**; latency from the standard-processing pilot calls;
   - overall metrics raw and reweighted by the block sampling weights.
10. **Statistics** (as pre-registered):
    - 95% bootstrap confidence intervals (10,000 resamples, paired by ticket);
    - non-inferiority p-values from the paired bootstrap; McNemar for binary endpoints; Wilcoxon signed-rank for QI and consistency;
    - **GEE** logistic models clustered by ticket (statsmodels, exchangeable correlation): `primary ~ model × configuration` for H5, and `primary ~ configuration × query_type (+ situation)` for H7;
    - Holm correction over the confirmatory family; effect sizes;
    - the same contrasts on JIS, for the robustness labels;
    - the gap-closure ratios with bootstrap CIs.
11. **Consolidate** into `results/results.sqlite`, with every input that the later phases need: emails, predictions, responses, reviews, rule checks, consistency, runs, calls, layer versions, evolution data, thresholds, routers, analysis plan, cost model and metrics.
12. **Memoria:** section 9 (results per configuration, query type, situation and tag, with CIs; covered vs not covered; consistency; cost per acceptable response; every pre-registered test). Update sections 5 (test classification), 6 (test tokens and cost) and 7 (test reliability).

**Considerations**
- Runs once. A technical failure that forces a re-run reuses cached successful calls and is recorded as a deviation in the log and the report.
- Stress-set results are always reported separately.
- The report notes that the GPT-4.1 runs cannot be repeated after 14 Jan 2027.

**Success criteria:** complete, valid results for every planned (email, configuration, layer) triple; every pre-registered test computed.

**Outputs (→ Phases 8, 9)**

| Output | Used by |
|---|---|
| `results/phase07/test/...` (applicability, predictions, responses, reviews, checks) | Phases 8, 9 |
| `results/phase07/metrics_by_{config,query_type,situation,tag,combo,coverage}.csv`, `classification_test.json`, `consistency.json` | Phases 8, 9, 10 |
| `results/phase07/stats.json` (CIs, p-values, adjusted p-values, effect sizes, GEE estimates, gap-closure ratios, JIS contrasts) | Phases 8, 10 |
| `results/phase07/reliability_test.json` | Phase 10 |
| `results/results.sqlite` (all tables of step 11) | Phases 8, 9 |
| `results/gates/phase07.json` = pass | Phase 8 |

**Validation tests and exit gate**
- `test_hash_check`: test pool hash equals the manifest before and after the run.
- `test_block_frozen`: the emails used equal the block in `analysis_plan.yaml`.
- `test_gpt41_first`: every GPT-4.1 call precedes every other test generation call.
- `test_completeness`: every planned triple has a response and a review.
- `test_review_schema`, `test_endpoint_logic`, `test_rubric_independence` on test reviews.
- `test_consistency_real_calls`: the repeated generations are distinct network calls (distinct cache keys).
- `test_stats_reproducible`: re-running the statistics with the same seed gives identical results.
- `test_cost_reconciliation`: database totals equal the call log.
- `test_sqlite_integrity`: foreign keys valid; no NaN in metric columns; every input of step 11 present.
- `test_plan_adherence`: every comparison in the analysis plan is in `stats.json`, and no unplanned comparison is labelled confirmatory.
- Gate = all pass.

**Auto-fix:** failed calls are retried; stragglers are re-submitted as a smaller batch; pairs still incomplete after 3 attempts are recorded as system failures (counted as not acceptable).

---

### Phase 8 — Analysis and business implications

**Objective:** answer the research questions and the hypothesis with evidence, following the pre-registered rules, and develop the business implications of the proposal.

**Entry requirements**
- Gate 7 = pass.
- `results.sqlite` (with the analysis plan, cost model, thresholds and dev results).

**Steps**
1. **Hypothesis verdicts** (rules of §2.5, as written in the analysis plan):
   - H1 per small model: supported / not informative (no model-power gap) / not supported; the gap-closure ratio with its CI; F-6L vs D-6S as a secondary comparison;
   - H2–H7 from their pre-registered tests;
   - the overall verdict (supported / partly supported / not supported);
   - the robustness label (robust / judge-dependent) for every confirmatory result.
2. **Three levels of company knowledge:** D0-6L against D-6L and A-6L shows the step from no company knowledge to the document, and from the document to the architecture (descriptive).
3. **Where the architecture adds value,** by query type and situation (primary) and by tag (exploratory). Each group gets exactly one class, checked in this order:
   1. **harmful:** the upper CI bound of the effect is below 0;
   2. **benefits:** effect ≥ 10 pp and lower CI bound above 0;
   3. **not worth its cost:** effect < 5 pp and a higher cost per acceptable response;
   4. **limited:** every other case.
4. **Persistent errors:** error categories and unsupported claims that remain across layer versions and configurations, with their likely causes (Phase 6 attribution) and the document gaps.
5. **Cost model** (`cost_model.yaml`):
   - cost per email = API cost + (1 − automatic-sending share) × review minutes × hourly rate + (1 − acceptable rate) × correction minutes × hourly rate;
   - defaults, each stated as an assumption with its range: review 1 minute (0.5–3), correction 4 minutes (2–10), hourly rate CHF 50 (30–90);
   - sensitivity analysis over the ranges;
   - fixed costs (building the document and the layer, revisions, evaluation), amortised per 1,000 emails;
   - the **break-even layer size** at which routing (A) becomes cheaper than sending the whole layer (F), from measured prices, cached shares and classification cost.
6. **Automatic sending** (scope: A-6L, the configuration with dev data for every layer version):
   - signal: routing confidence ≥ threshold **and** `needs_escalation = false` **and** every deterministic check passed;
   - one threshold per query type, chosen on dev as the lowest at which the Wilson lower bound of the primary-endpoint rate is ≥ 90% (if none reaches it, that query type is never sent automatically);
   - on test: coverage, the observed rate on automatically sent emails, and the review time saved in the cost model.
7. **Theoretical sections:** an orchestrator with several knowledge sources (customer and booking databases, the documents, external APIs) and information control based on the sender, each with an architecture diagram (Graphviz when available, matplotlib otherwise; the diagram source is kept).
8. **Findings text:** the utility model drafts the findings from the result tables only; a numeric checker verifies that every number in the text exists in the tables.
9. **Load** every output of this phase into `results.sqlite`.
10. **Memoria:** section 10 (verdicts with robustness labels; gap closure; the three levels of company knowledge; value classes; persistent errors and document gaps; cost model and sensitivity; automatic sending; orchestrator and information-control designs with diagrams).

**Considerations**
- Findings follow the statistics: "no significant difference" is never written as an improvement, and non-inferiority never as superiority. A "not informative" H1 is reported as a finding about the task (model power does not matter there), not as support for the hypothesis.
- Results describe this synthetic dataset and simulated company; external validity is a stated limitation.
- The cost conclusions depend on the assumed review times and rates; the sensitivity analysis shows how.

**Success criteria:** every research question of the proposal has an evidence-based answer; every number in the text is traceable.

**Outputs (→ Phases 9, 10)**

| Output | Used by |
|---|---|
| `report/analysis/findings.md` | Phase 10 |
| `report/analysis/verdicts.json`, `value_classes.csv`, `persistent_errors.csv`, `cost_model_results.csv`, `auto_send.csv` (also in `results.sqlite`) | Phases 9, 10 |
| `report/figures/architecture_*` (source + PNG) | Phase 10 |
| `results/gates/phase08.json` = pass | Phase 9 |

**Validation tests and exit gate**
- `test_numbers_traceable`: 100% of numbers in the findings match a table value (after rounding).
- `test_questions_answered`: hypothesis, value by query type, persistent errors, consistency, reliability–cost trade-offs, automatic sending, orchestrator and information control each have a section.
- `test_verdict_rules`: every verdict equals its rule recomputed from `stats.json`.
- `test_value_classes_exclusive`: one class per group, equal to the rule.
- `test_cost_model`: results recomputed from stored inputs match exactly.
- `test_auto_send_no_leak`: thresholds come from dev data only.
- `test_diagrams`: every diagram exists and is non-empty.
- Gate = all pass.

**Auto-fix:** sections with untraceable numbers are regenerated with the checker's list (at most 2 attempts); persistent mismatches are replaced by table references; a diagram that fails with Graphviz is drawn with matplotlib.

---

### Phase 9 — Analysis dashboard

**Objective:** a simple interface showing the metrics promised in the proposal — by tag and tag combination, case volume, acceptance, evolution across layer versions and cost — plus the views the hypotheses and the analysis need, usable for the live demo.

**Entry requirements**
- Gate 8 = pass.
- `results.sqlite` (the only data source).

**Steps**
1. **Static dashboard:** `dashboard/static_dashboard.html`, self-contained (Plotly embedded, works offline), with these views:
   - **Overview:** configuration table and bars with CIs for every endpoint, mean per dimension, JIS, cost per email and per acceptable response;
   - **Verdicts:** H1–H7, the overall verdict and robustness labels; gap-closure ratios;
   - **By query type, situation and tag:** heatmaps of configurations × groups with value classes; combination table with n;
   - **Covered vs not covered;**
   - **Model gap:** each model with the document only and with the architecture (H5), with the D0-6L reference;
   - **Consistency** (H6);
   - **Volume:** emails per tag, query type, situation, queue and priority;
   - **Errors:** error categories, most frequent unsupported claims, convention compliance;
   - **Layer evolution:** dev metrics per version; test v1 vs final;
   - **Classification:** per-tag and per-situation F1 by model; calibration; router selection;
   - **Cost vs quality:** scatter with the Pareto front; cost-model sensitivity;
   - **Automatic sending** (A-6L): coverage and rate per query type;
   - **Case explorer:** a selection of test emails with gold and predicted labels, the responses of each configuration side by side, the reviews, unsupported claims and corrected responses.
2. **Streamlit app** `dashboard/app.py`: the same views with sidebar filters (configuration, layer version, split, query type, situation, tag, queue, priority), cost-model sliders, an automatic-sending threshold simulator and the full case explorer.
3. **Report figures** exported as PNG with matplotlib to `report/figures/`.
4. **Memoria:** section 11 (purpose of each view, a static figure of the main views, how to open the HTML and the app). Embed the figures in the sections that use them.

**Considerations**
- The dashboard reads only from `results.sqlite`, so every number matches the report.
- The static HTML alone delivers the proposal's "simple interface" and works without Python; the Streamlit app adds interactivity.

**Success criteria:** every static view renders with real data; the numbers equal the Phase 7 and Phase 8 tables.

**Outputs (→ Phase 10)**

| Output | Used by |
|---|---|
| `dashboard/static_dashboard.html`, `dashboard/app.py` | deliverable, Phase 10, live demo |
| `report/figures/*.png` | Phase 10 |
| `results/gates/phase09.json` = pass | Phase 10 |

**Validation tests and exit gate**
- `test_static_html` (blocking): the file exists, opens offline (no external script URLs) and contains every view.
- `test_numbers_match` (blocking): the overview values equal `metrics_by_config.csv` and `verdicts.json`.
- `test_figures` (blocking): every figure listed in the report plan exists and is non-empty.
- `test_app_smoke` (reported): Streamlit `AppTest` runs every page without exceptions.
- Gate = the blocking tests pass.

**Auto-fix:** fix and re-run failing views (code-level); no model calls.

---

### Phase 10 — Report, presentation and deliverables

**Objective:** a complete final report, the material for the live presentation (where the project is assessed) and a reproducible package that delivers everything promised in the proposal.

**Entry requirements**
- Gates 8 and 9 = pass.
- Project log, action plan, every phase output, the CAS guide if available.

**Steps**
1. **Report structure** (default, or the CAS guide's):
   1. Abstract
   2. Introduction and motivation
   3. Related work (LLMs in customer support, retrieval-augmented generation, LLM-as-a-judge)
   4. Hypothesis and objectives
   5. Data
   6. System architecture
   7. Methodology (splits and blocks; configurations; the technical document and the structured layer; the methodological choices that differ from the proposal and their reasons; automated evaluation and judge-independent checks; endpoint and sample-size rules; revision loop; statistics)
   8. Results
   9. Discussion
   10. Limitations
   11. Business implications
   12. Conclusion
   13. References
   14. Appendices (prompts, rubric, technical document, final layer, changelog, reliability study, human calibration if available, model roles and usage, reproducibility instructions)
2. **Build on the memoria:**
   - the technical content (data, architecture, methodology, results, business implications, limitations) comes from the memoria sections, so it is not written twice;
   - `src/report/draft.py` (utility model) drafts the framing sections (abstract, introduction, related work, discussion, conclusion) from the memoria, the log and the findings; each is a versioned Markdown file in `report/sections/`;
   - numbers, tables and figures are placeholders filled by `build_report.py` from the result files;
   - **model roles and usage** (appendix): built from the call log by role — generation under test, classification, evaluation, utility tasks, drafting;
   - **memoria:** section 12 (limitations and conclusions) and the final build, delivered on its own as the technical documentation.
3. **References:** the dataset (DOI 10.57967/hf/6184, licence CC BY-NC 4.0); model documentation with access dates; methodological sources, in a versioned `report/references.bib`. A script checks that every citation key used exists, and tries to resolve every DOI or URL (unresolved items are listed in the log).
4. **Assemble** the report into Word (.docx) and PDF with figures, tables and captions (`src/report/build_report.py`, run in the scratch directory, outputs copied in).
5. **Presentation material** (`src/report/presentation.py`, utility model for the drafts; every number through placeholders):
   - **slide content** `presentation/deck.md`, about 13 slides for a 15-minute talk (adjusted to the CAS guide if it sets a length): problem and hypothesis; data; architecture; configurations; evaluation method and reviewer reliability; H1 verdict and gap closure; quality by model with and without the architecture; consistency; where the architecture helps; cost per acceptable response; limitations; business implications; conclusion;
   - **deck** `presentation/deck.pptx` built with python-pptx from the slide content and the report figures, with speaker notes on every slide, and a PDF copy (LibreOffice in the scratch directory);
   - **speaker notes** `presentation/speaker_notes.md`;
   - **question bank** `presentation/question_bank.md`: 30–40 questions an examiner is likely to ask live, grouped by theme — motivation; data and synthetic emails; design choices (GPT models under test and Claude as judge, automated evaluation in place of manual review, the document given to the baseline, the strong model's settings); validity (judge reliability, ceiling, overfitting, statistics); results; cost; limitations; business use; future work. Each has a short answer with its numbers and the slide or dashboard view that shows it;
   - **demo script** `presentation/demo_script.md`: a 3–5-minute walk-through of the static dashboard and the case explorer, with three pre-selected test emails (one where the architecture helps, one where it makes no difference, one with an aggressive customer or a request for another department).
6. **Reproducibility package:**
   - README with one command per phase and `run-all`, in `replay` and `live` mode, with the expected run time and cost of a live run;
   - pinned requirements, configs, seeds and the manifests with content hashes;
   - the API response cache (responses and request hashes);
   - environment details and known limits (GPT-4.1 shutdown).
7. **End-to-end replay check:** `run-all --mode replay` in a clean copy, with a fresh virtual environment and no keys. It must reproduce every content hash in the manifests (data, tables, statistics, report and presentation numbers, rendered memoria) and make zero requests to the model providers.
8. **Package for sharing:** a zip of the project without `.env`, the virtual environment, `.git/` and `_to_delete/`, with the processed data, the download script and the history bundle `vcs/repo.bundle` (the licence allows non-commercial redistribution with attribution). `git-sync` commits and pushes the history first.
9. **Deliverables checklist** against the proposal: reproducible prototype, prepared dataset, documented knowledge base, evaluation dashboard, report and presentation.

**Considerations**
- The report and the presentation are in English.
- The automated reviewer is presented as a design decision, with its reliability evidence, its status (pass or degraded), the judge-independent results and the human calibration if available.
- The methodological choices that differ from the proposal (automated evaluation; the company document given to the main baseline, with D0-6L as the proposal's reference comparison) are explained in the methodology, in the deck and in the question bank.
- The question bank prepares the author for the live questions, which are part of the assessment.

**Success criteria:** report complete and internally consistent; presentation material complete with traceable numbers; the package re-runs from the README; every deliverable present.

**Outputs (final)**

| Output |
|---|
| `report/final_report.docx` and `.pdf` |
| `report/memoria/built/CAS_project_memoria.docx` and `.pdf` |
| `presentation/deck.pptx` and `.pdf`, `deck.md`, `speaker_notes.md`, `question_bank.md`, `demo_script.md` |
| `README.md`, `requirements.txt`, `configs/`, `results/manifests/`, `results/cache/` |
| `CAS-final-project.zip`, the git history (GitHub repository and `vcs/repo.bundle`) |
| Deliverables: prototype (`src/`), dataset (`data/processed/`), knowledge base (`knowledge/`), dashboard (`dashboard/`) |
| `results/gates/phase10.json` = pass |

**Validation tests and exit gate**
- `test_report_sections`: every section exists and is non-empty; figure and table references resolve.
- `test_report_numbers`: the numeric traceability check passes on the whole report.
- `test_references`: every citation in the text is in the reference list and vice versa; dataset licence and DOI present.
- `test_presentation`: the deck builds (.pptx and .pdf); every slide has speaker notes; every figure used exists; every number in the deck, the notes and the question bank matches a table value; the question bank covers every theme of step 5; the three demo emails exist in the case explorer.
- `test_replay_end_to_end`: 100% of the content hashes reproduced; zero provider requests.
- `test_package`: no `.env`, no keys (secret scan), no virtual environment; README commands run.
- `test_deliverables`: every checklist item exists at its path.
- `test_length`: within the CAS guide's limits, if a guide is provided.
- Gate = all pass.

**Auto-fix:** regenerate failing sections or slides with the failing test's message; fix broken references; if a length limit is exceeded, shorten the framing sections first and move detail to the appendices.
