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
   - every error that the reviewer logged for a dev-A reply (natural and stress) is one error unit, with its category, severity, evidence and the email's situations, gold tags and query types;
   - cluster the units first by error category × situation (the email's first situation in the order aggressive tone, other department, urgent, or `none`), then by tag; a cluster needs at least 3 distinct dev-A emails; a tag sub-cluster that qualifies is kept, and a category × situation cluster is kept on its own when none of its tag sub-clusters qualifies; clusters are ranked by the summed severity weight of their emails (critical 3, major 2, minor 1) and the top 10 go to the reviser;
   - attribute each unit to one cause, using the applicability labels of the layer version the configuration received (global guidelines and forms are in every prompt and do not decide the attribution), in this order:
     - **document:** the reviewer's evidence states that the documentation lacks the needed information. It is recorded as a document gap; the layer may only tell the model to escalate or to say that the team will confirm;
     - **classification:** an applicable topic or situation item was not routed (A only);
     - **generation:** every applicable topic or situation item was in the prompt but the reply still has the error;
     - **layer:** no topic or situation item applies.
2. **Reviser agent** (utility model, prompt `reviser_v1`, Message Batches):
   - **input:** layer v_k, the technical document, the tokens used and left per section, and the top error clusters, each with ≤ 3 dev-A examples (email, response, review findings, corrected response);
   - **output:** a structured change list (add / modify / deprecate an item), each change linked to error clusters, with a justification, and the clusters it considers document gaps;
   - **constraints:** ≤ 15 changes per iteration; within the token budget (Phase 2, step 5; revisions may use the whole budget); every new or changed item applies to ≥ 3 dev-A emails according to the applicability labeller; no item specific to one email; no new facts (every fact comes from the technical document).
3. **Apply** changes programmatically, one at a time and atomically: a change is rejected with its reason when it breaks a rule (known action, section and item; one change per item; section count limits; section and total token budget; every typed value written as in the fact catalogue; sources that exist; no 8-word sequence shared with a dev email or with the reviewer's rubric). The new and changed items then pass the traceability check (`layer_trace_v1`) and the whole candidate layer the consistency review (`layer_consistency_v1`); a change with an unsupported claim or in a high-confidence contradiction or duplicate is dropped. A dropped change that leaves its section outside a count or token limit drops the last accepted change of that section too. The surviving version is written as `response_layer_v{k+1}.json/.md` and `layer_index_v{k+1}.json`; every change is listed in `CHANGELOG.md` with its clusters.
4. **Applicability labels** for the new and changed items on every dev email whose sections hold them (the Phase 2 labelling prompt with these items as candidates); a new or changed item that applies to fewer than 3 dev-A emails is dropped. Unchanged items keep their labels; `has_applicable_qa` of the new version is true when an applicable question-and-answer entry exists.
5. **Generation and review** of A-6L on all dev emails with v{k+1} (Phase 4 pipeline with the same base prompt, document, routing and schema; a request whose prompt equals that of an earlier version is served from the cache), then the Phase 5 reviewer, corrected responses and deterministic checks.
6. **Stopping rule** (on the primary endpoint of `endpoint_decision.json`, natural dev emails; a system error counts as not acceptable; mean `overall` is compared on the emails with a valid reply in both versions):
   - **accept** v{k+1} if:
     - on dev-A, the primary endpoint improves by ≥ 3 pp **or** mean `overall` improves by ≥ 0.10; **and**
     - on dev-B, the one-sided 90% bootstrap lower bound of the change (10,000 resamples paired by email) is above −3 pp for the primary endpoint and above −0.05 for mean `overall`; **and**
     - the dev-B unsupported-claim rate (share of valid replies with at least one unsupported claim) does not increase;
   - **stop** at the first rejected version or after K iterations;
   - **final version** = the accepted version with the best dev-B primary endpoint (ties → the shorter layer);
   - if no version is accepted, the final version is v1, H3 is reported as not testable (no revision met the stopping rule), and Phase 7 runs each A configuration once with v1.
7. **Routing adjustment** (its own version step): if classification-caused errors exceed 40% of the dev-A errors of A-6L at the final version (attribution of step 1), the thresholds are re-tuned on dev-A and the result is evaluated as version `v{k}r` with the same stopping rule and the layer unchanged. At most once.
8. **Evolution data:** the reviewer never sees the layer and always judges against the same document, so the scores of all versions are directly comparable. `evolution_dev.parquet` collects them per version, with the deterministic checks and JIS; `report/figures/phase06_evolution.png` plots the primary endpoint and the acceptable rate per version.
9. **Final files:** `knowledge/final.json` (final layer version and hash, routing version, reference to `frozen.json`).
10. **Pre-registration:** `configs/analysis_plan.yaml`, written before any test access, contains:
    - the configurations and layer versions to run on test, the test block and expansion items (from `budget_decision.json`), and the expected precision;
    - the primary endpoint, the secondary endpoints and the margins (−5 pp, or −0.15 QI);
    - the confirmatory family of §2.5 (10 tests, or 9 without H3), with tests, α = 0.05 and Holm correction;
    - the H1 verdict rule, the gap-closure ratio, the overall verdict rule and the robustness label;
    - the GEE specification for H5 and H7;
    - the definitions of query types (an email's query type: procedure_policy if any gold tag is procedure_policy, else technical if any is technical, else general_info), situations and covered emails;
    - the value-class rules, the cost-model parameters and the automatic-sending rule of Phase 8;
    - the reviewer model and its status (pass or degraded).
11. **Memoria:** section 8 (error attribution and the reviser agent; each iteration's changes, summarised from the changelog; document gaps; dev-A and dev-B metrics per version with the evolution chart; the stopping decision; the pre-registered analysis). Update section 4 (layer versions, final item counts, budget use).

**Considerations**
- Revisions use dev-A only; dev-B is an internal hold-out that detects overfitting before the test. With 200 dev-B emails the CI of a difference is about ±6 pp, which is why the rule uses a bootstrap bound.
- The reviser learns from the reviewer's feedback, while the rubric stays general and independent of the layer (no layer item shares an 8-word sequence with it), and the deterministic checks give a judge-independent signal on every version.
- The loop runs on GPT-6 Luna only. The other small models receive v1 and the final version on the test set, which also tests whether the revisions transfer to other models.

**Success criteria:** at least one evaluated revision; a frozen final version (possibly v1); a changelog linking every change to its errors; the analysis plan written.

**Outputs (→ Phase 7)**

| Output | Used by |
|---|---|
| `knowledge/response_layer_vN.json/.md`, `knowledge/layer_index_vN.json` (all versions), `knowledge/final.json`, `knowledge/applicability_dev_vN.parquet` | Phase 7 |
| `knowledge/CHANGELOG.md` | Phase 10 |
| `results/phase06/iteration_k/` (errors, attribution, clusters and document gaps; change lists; decision; dev metrics) | Phases 8, 10 |
| `results/phase06/dev/A-6L/vN/` (responses, reviews, rule checks, JIS of every evaluated version) | Phases 7, 8 |
| `results/phase06/evolution_dev.parquet`, `report/figures/phase06_evolution.png` | Phase 7 (loaded into the database), Phase 9 |
| Updated thresholds (if changed) | Phase 7 |
| `configs/analysis_plan.yaml` | Phase 7 |
| `results/gates/phase06.json` = pass | Phase 7 |

**Validation tests and exit gate**
- `test_layer_versions_valid`: every version passes the Phase 2 layer tests, including the token budget; identifiers are stable; the index, the rendered Markdown and the applicability labels agree with the version.
- `test_no_new_facts`: 0 unsupported facts in every version; every new or changed item has a stored traceability result.
- `test_document_frozen`: document and catalogue hashes equal `frozen.json`.
- `test_changelog_matches_diff`.
- `test_change_traceability`: the error units and clusters recompute from the stored reviews; every change links to a dev-A error cluster.
- `test_generality`: each new or changed item applies to ≥ 3 dev-A emails; no item shares an 8-word sequence with any dev email or with the reviewer's rubric.
- `test_version_runs`: the responses and reviews of every evaluated version follow from the response cache and the frozen pipeline.
- `test_stopping_rule`: every decision and the final version follow the rule recomputed from the stored reviews.
- `test_routing_check`: the classification-caused share recomputes from the stored reviews and stays at or below the trigger.
- `test_preregistration`: `analysis_plan.yaml` exists, contains every element of step 10, equals the plan recomputed from its inputs, and precedes any test access (the access log is empty).
- `test_test_lock`, `test_memoria`.
- Gate = all pass.

**Auto-fix:** rejected changes are dropped individually; when no change of a list survives, the reviser is asked once more with the rejection reasons, otherwise the iteration counts as rejected.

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
6. **Consistency study:** 50 natural test emails, stratified by query type × situation (proportional allocation with largest remainders, at least one email per stratum), × 2 extra generations (`sample_index` 1 and 2) for D-6L, A-6L and F-6L (final layer) and D-6S.
7. **Review** every response with the frozen reviewer, plus the deterministic checks and JIS. The reviewer returns a corrected response with most non-acceptable reviews; a separate correction call is made for a 25% random sample of the non-acceptable responses whose review has none.
8. **Reliability on test:** self-consistency on 5% of the responses (`sample_index = 1`); the secondary reviewer on 50 natural test responses per configuration (the final layer for the architecture configurations); per-configuration, structure and length bias checks.
9. **Metrics per configuration:**
   - every endpoint, mean score per dimension, error rates by category, JIS;
   - results by query type and situation (primary), by tag (exploratory) and by tag combination (n ≥ 10, exploratory);
   - covered vs not covered emails (applicability labels of the layer each configuration received; the final layer's labels for the configurations without a layer);
   - convention compliance (reported separately);
   - **consistency:** run-to-run (per-email standard deviation of `overall`, agreement on the primary endpoint, agreement on the key facts stated and on the handling) and cross-email (distinct values stated per fact type within a tag; statements contradicting the document);
   - tokens, API cost per email at the common price basis (standard list prices, with the cached share measured for Flex in Phase 0 applied to the input tokens of every configuration; classification included for A) and actual spend, **cost per acceptable response**; latency from the standard-processing pilot calls;
   - overall metrics raw and reweighted by the block sampling weights.
10. **Statistics** (as pre-registered):
    - 95% bootstrap confidence intervals (10,000 resamples, paired by ticket);
    - non-inferiority p-values from the paired bootstrap; McNemar for binary endpoints; Wilcoxon signed-rank for QI and consistency;
    - **GEE** logistic models clustered by ticket (statsmodels, exchangeable correlation): `primary ~ model × configuration` for H5, and `primary ~ configuration × query_type (+ situation)` for H7. When a model × configuration cell has no event (or only events), the logistic interaction is not estimable; H5 then uses a bootstrap Wald test of the same interaction on the risk-difference scale (2 df), recorded as a deviation from the analysis plan, and H7 is reported descriptively;
    - Holm correction over the confirmatory family; effect sizes;
    - the same contrasts on JIS, for the robustness labels (for H5 the reduction of the spread between the three small models, D spread minus A spread; for H6 the per-email standard deviation of JIS);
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
- `results.sqlite` and the Phase 7 results it holds (metrics, statistics, consistency, reliability), with the analysis plan, the cost model, the thresholds, the routers and the dev results.

**Steps**
1. **Automatic sending** (scope: A-6L, the configuration with dev data for every layer version):
   - signal: routing confidence (the highest classifier confidence among the routed topics) ≥ threshold **and** `needs_escalation = false` **and** every deterministic check counted in JIS and every format check passed;
   - one threshold per query type, chosen on the natural dev emails of A-6L with the final layer as the lowest of 0.00, 0.05, …, 1.00 at which the Wilson lower bound (95%) of the primary-endpoint rate among the emails that would be sent is ≥ 90% (if none reaches it, that query type is never sent automatically);
   - on test: coverage, the observed primary-endpoint and acceptable rates on the automatically sent emails, and the automatic-sending share used by the cost model;
   - the same rule on `acceptable` is reported as an exploratory variant.
2. **Cost model** (`cost_model.yaml`, assumptions pre-registered in the analysis plan):
   - cost per email = API cost + (1 − automatic-sending share) × review minutes × hourly rate + (1 − acceptable rate) × correction minutes × hourly rate;
   - API cost at the common price basis of Phase 7 (classification included), converted to CHF with the exchange rate written in `experiments.yaml` (`analysis.exchange_rate`, with its date and source; `cost_model.yaml` keeps the pre-registered assumptions unchanged);
   - every reply that is not acceptable is corrected by a person, so each email ends with one acceptable reply and the **cost per acceptable response** under the cost model is the cost per email (the API cost per acceptable reply is reported next to it);
   - defaults, each stated as an assumption with its range: review 1 minute (0.5–3), correction 4 minutes (2–10), hourly rate CHF 50 (30–90);
   - sensitivity analysis: each assumption at both ends of its range, then all low and all high; the cheapest configuration and the rank range per configuration;
   - fixed costs: the one-off API spend of the project by category (document, layer, classification, revisions, evaluation; categories by phase and prompt in `experiments.yaml`), amortised per 1,000 emails for each configuration family (D0: evaluation; D: document and evaluation; A: every category; F: every category but classification);
   - the **break-even layer size** at which routing (A) becomes cheaper than sending the whole layer (F), from the measured tokens of D-6L, A-6L and F-6L with the final layer (the layer tokens F delivers, the share A routes), the model's prices, the classification cost of A and the output difference: once at the common cached share, and once with the cached shares measured for the layer part of each configuration.
3. **Hypothesis verdicts** (rules of §2.5, as written in the analysis plan):
   - H1 per small model: supported / not informative (no model-power gap) / not supported, with the gap-closure ratio and its CI; a test that passes with a model-power gap but without a lower cost per acceptable response is not supported; F-6L vs D-6S as a secondary comparison;
   - H2–H6 from their pre-registered tests: supported (significant after Holm in the hypothesised direction), opposite (significant in the other direction), not supported; H7 as a secondary result;
   - the overall verdict (supported / partly supported / not supported);
   - the robustness label (robust / judge-dependent) for every confirmatory result; the overall verdict is judge-dependent when any test it rests on (H1, H2, H5, H6) is.
4. **Three levels of company knowledge:** D0-6L against D-6L and A-6L with the final layer shows the step from no company knowledge to the document, and from the document to the architecture, on every endpoint and JIS (descriptive, from the Phase 7 secondary contrasts).
5. **Where the architecture adds value,** by query type and situation (primary) and by tag (exploratory), per small model and pooled. Each group gets exactly one class, checked in this order:
   1. **harmful:** the upper CI bound of the effect is below 0;
   2. **benefits:** effect ≥ 10 pp and lower CI bound above 0;
   3. **not worth its cost:** effect < 5 pp and a higher cost per acceptable response under the base cost model (pooled: the mean over the three small models);
   4. **limited:** every other case.
6. **Persistent errors:** an error category is persistent when its rate is at least 5% in every test run with company knowledge and in every dev version of A-6L; its likely cause is the most frequent cause in the Phase 6 attribution. Typed values that fail the fact checks are counted across runs (persistent when found in at least 3 runs). The document gaps are the error units attributed to the document and the gaps named by the reviser agent.
7. **Theoretical sections:** an orchestrator with several knowledge sources (customer and booking databases, the documents, external APIs) and information control based on the sender, each with an architecture diagram (Graphviz when available, matplotlib otherwise; the diagram source is kept), plus a diagram of the architecture tested in the project. The design text is written from rules on the verdicts (for example the choice between routing and the whole layer follows H4 and the break-even size).
8. **Findings text:** the utility model (prompt `findings_v1`, Message Batches) drafts seven sections (hypothesis and verdicts; three levels of company knowledge; where the architecture adds value; persistent errors and document gaps; consistency; reliability and cost trade-offs; automatic sending) from the result tables only (`report/analysis/findings_input.json`). A numeric checker (`src/report/numcheck.py`) verifies that every number in the text matches a table value after rounding (a proportion may be written as a percentage, a difference as percentage points; identifiers such as model names, configuration ids and hypothesis ids are not numbers). The two design sections complete `findings.md`.
9. **Load** every output of this phase into `results.sqlite` (tables `p8_*`).
10. **Memoria:** section 10 (verdicts with robustness labels; gap closure; the three levels of company knowledge; value classes; persistent errors and document gaps; cost model, sensitivity, fixed costs and break-even size; automatic sending; orchestrator and information-control designs with diagrams; the checked findings).

**Considerations**
- Findings follow the statistics: "no significant difference" is never written as an improvement, and non-inferiority never as superiority. A "not informative" H1 is reported as a finding about the task (model power does not matter there), not as support for the hypothesis.
- Results describe this synthetic dataset and simulated company; external validity is a stated limitation.
- The cost conclusions depend on the assumed review times and rates; the sensitivity analysis shows how.

**Success criteria:** every research question of the proposal has an evidence-based answer; every number in the text is traceable.

**Outputs (→ Phases 9, 10)**

| Output | Used by |
|---|---|
| `report/analysis/findings.md`, `findings.json`, `findings_input.json` | Phase 10 |
| `report/analysis/verdicts.json`, `value_classes.csv`, `persistent_errors.csv`, `cost_model_results.csv`, `auto_send.csv`, `knowledge_levels.csv`, `designs.json` (also in `results.sqlite`) | Phases 9, 10 |
| `results/phase08/` (automatic-sending flags and dev curves, cost-model summary with break-even and fixed costs, knowledge levels, document gaps, summary) | Phases 9, 10 |
| `report/figures/architecture_*` (source + PNG) | Phase 10 |
| `results/gates/phase08.json` = pass | Phase 9 |

**Validation tests and exit gate**
- `test_numbers_traceable`: 100% of numbers in the findings match a table value (after rounding); the findings input equals the tables recomputed from the stored results.
- `test_questions_answered`: hypothesis, three levels of knowledge, value by query type, persistent errors, consistency, reliability–cost trade-offs, automatic sending, orchestrator and information control each have a section; the hypothesis section states the overall verdict.
- `test_verdict_rules`: every verdict equals its rule recomputed from `stats.json` and the cost model.
- `test_value_classes_exclusive`: one class per group, equal to the rule.
- `test_cost_model`: results recomputed from stored inputs match exactly.
- `test_auto_send_no_leak`: thresholds come from natural dev emails only and recompute exactly.
- `test_persistent_errors`: the table recomputes from the stored reviews, checks and attribution.
- `test_diagrams`: every diagram exists, is non-empty and matches its source.
- `test_findings_cached`: the findings request is in the response cache (replayable).
- `test_sqlite_phase08`, `test_test_lock`, `test_memoria`.
- Gate = all pass.

**Auto-fix:** sections with untraceable numbers are regenerated with the checker's list (at most 2 attempts); persistent mismatches are replaced by table references; a diagram that fails with Graphviz is drawn with matplotlib.

---

### Phase 9 — Analysis dashboard

**Objective:** a simple interface showing the metrics promised in the proposal — by tag and tag combination, case volume, acceptance, evolution across layer versions and cost — plus the views the hypotheses and the analysis need, usable for the live demo.

**Entry requirements**
- Gate 8 = pass.
- `results.sqlite` (the only data source).

**Steps**
1. **View data** (`src/dashboard/data.py`): one module computes every number the dashboard shows from `results/results.sqlite` (read-only connection), and the static page, the Streamlit app and the report figures all take their values from it. The data of every view are stored in `results/phase09/views.json`. The overview shows a 95% interval per configuration: Wilson score intervals for the rates, and mean ± z·SD/√n over the valid replies for QI and JIS (`dashboard.ci_z` in `experiments.yaml`); the paired intervals of the comparisons stay in the Verdicts view.
2. **Static dashboard:** `dashboard/static_dashboard.html`, built from `views.json` (`src/dashboard/static.py`). It is self-contained and works offline: Plotly.js is embedded once, every view's data is embedded as a JSON block, the figures are Plotly specifications (`src/dashboard/plots.py`, shared with the app), and the page loads no external script, style sheet or font. Views:
   - **Overview:** configuration table and bars with intervals for every endpoint, mean per dimension, JIS, API cost per email and per acceptable response, cost per email under the cost model; natural test emails and stress set;
   - **Verdicts:** H1–H7, the overall verdict and robustness labels; the confirmatory estimates with their CIs; the model-power gap and gap-closure ratios;
   - **By query type, situation and tag:** heatmaps of configurations × groups for the primary endpoint and for acceptable; the value classes; combination table with n;
   - **Covered vs not covered;**
   - **Model gap:** each small model with the document only and with the architecture (layer v1 and final), with D-6S, F-6L and the D0-6L reference (H5);
   - **Consistency** (H6) and cross-email consistency;
   - **Volume:** test emails per tag, query type, situation, queue and priority (natural block and stress set);
   - **Errors:** error categories per configuration and by severity, the most frequent unsupported claims, convention compliance;
   - **Layer evolution:** dev metrics of A-6L per version (dev-A, dev-B); test v1 vs final;
   - **Classification:** per-tag and per-situation F1 by classifier on test; calibration of the tag confidences (reliability bins, ECE); routers and routing recall;
   - **Cost vs quality:** API cost per email against the primary endpoint and acceptable, with the Pareto front; cost-model sensitivity and the one-off spend by category;
   - **Automatic sending** (A-6L, final layer): the thresholds chosen on dev, coverage and rates on test per query type, and the test rates over the threshold grid (descriptive);
   - **Case explorer:** a selection of test emails with gold and predicted labels, the routed sections, the responses of each configuration side by side, the reviews, unsupported claims and corrected responses.
3. **Case-explorer selection** (`dashboard.cases` in `experiments.yaml`): the test emails are put in a fixed random order (seed = global seed + offset); the first emails in that order are taken from each category — GPT-6 Luna with the whole layer (F-6L, final layer) acceptable and GPT-6 Sol with the document only (D-6S) not; F-6L and D-6S both acceptable; the architecture helps (A-6L final acceptable, D-6L not); no difference (every small model has the same outcome with and without the architecture); the architecture hurts; aggressive-tone rewrites (stress set); requests for another department — then natural emails per query type × situation stratum, up to `max_cases`. The first selected email of the first two categories and of the aggressive-tone category are the demo emails of Phase 10.
4. **Streamlit app** `dashboard/app.py`, started with `python3 -B -m src.cli dashboard`: the same views with sidebar filters (configuration, layer version, split, query type, situation, tag, queue, priority); the overview and the group heatmaps are recomputed from the per-email results of the selected emails (without filters they equal the Phase 7 metrics); cost-model sliders; an automatic-sending threshold simulator (descriptive on test; the thresholds stay those chosen on dev); and the case explorer over every test email.
5. **Report figures** exported as PNG with matplotlib (`src/dashboard/figures.py`) to `report/figures/phase09_*.png`: one list of figures, each with its title and the memoria sections that embed it, drawn from the view data only. A figure's content hash is the hash of the data it plots (`results/phase09/figures.json`).
6. **Memoria:** section 11 (purpose of each view, the case-explorer rule and the demo emails, the report figures with a static figure of the main views, how to open the HTML and the app). The figures are embedded in the sections that use them (5, 9 and 10), from the Phase 9 memoria step on.

**Considerations**
- The dashboard reads only from `results.sqlite`, so every number matches the report.
- The static HTML alone delivers the proposal's "simple interface" and works without Python; the Streamlit app adds interactivity.
- No model is called in this phase.

**Success criteria:** every static view renders with real data; the numbers equal the Phase 7 and Phase 8 tables.

**Outputs (→ Phase 10)**

| Output | Used by |
|---|---|
| `dashboard/static_dashboard.html`, `dashboard/app.py` | deliverable, Phase 10, live demo |
| `src/dashboard/` (view data, Plotly figures, static page, report figures) | Phase 10 (within-generation view) |
| `results/phase09/views.json`, `figures.json`, `summary.json` | Phase 10 |
| `report/figures/phase09_*.png` | Phase 10 |
| `results/gates/phase09.json` = pass | Phase 10 |

**Validation tests and exit gate**
- `test_static_html` (blocking): the page rebuilt from `views.json` has the same bytes; no external resource (no `src` attribute, only in-page links); Plotly embedded; every view present with its figures and its data block.
- `test_numbers_match` (blocking): `views.json` equals the views rebuilt from `results.sqlite`; the overview values equal `metrics_by_config.csv`, and so does the per-email aggregation used by the app; the verdicts equal `verdicts.json`; the cost per email equals `cost_model_results.csv`; the automatic-sending signal reproduces the Phase 8 flags.
- `test_figures` (blocking): every figure of the list exists, is a non-empty PNG and was drawn from the current view data; the earlier report figures exist.
- `test_app_smoke` (reported): Streamlit `AppTest` runs every view (and the stress-set split) without exceptions.
- `test_test_lock`, `test_memoria`.
- Gate = the blocking tests pass.

**Auto-fix:** fix and re-run failing views (code-level); no model calls.

---

### Phase 10 — Report, presentation and deliverables

**Objective:** a complete final report, the material for the live presentation (where the project is assessed) and a reproducible package that delivers everything promised in the proposal. The report and the presentation carry one main message, built on the pre-registered results and on an exploratory analysis of the same test results:
- model generation matters more than any structure added to the prompt;
- within the same generation, a lower-cost model with the whole structured layer gives at least as many usable replies as the stronger model with the document only, at a lower total cost, while the stronger model keeps more flawless replies;
- routing by classification does not pay at this layer size.

The wording of every exploratory result comes from the rule-based statements of step 1.

**Entry requirements**
- Gates 8 and 9 = pass.
- `results.sqlite` with the Phase 7 and Phase 8 tables; the project log, the action plan, every phase output, the CAS guide if available.

**Steps**
1. **Exploratory analysis** (`src/analysis/exploratory.py`; no model calls). This step adds comparisons of the test results that are not in `configs/analysis_plan.yaml`. They are computed after the confirmatory analysis and labelled *exploratory* in every table, figure, report section, slide, speaker note and answer that uses them. They never change a pre-registered verdict, and `analysis_plan.yaml`, `verdicts.json` and every Phase 7–8 output stay unchanged.
   - **Data and methods:**
     - natural test emails, with the stress set reported separately;
     - the layer versions of the confirmatory analysis (the final layer for A); system errors count as not acceptable;
     - the Phase 7 methods: paired bootstrap by ticket (10,000 resamples, fixed seed) for differences and ratios; exact McNemar for `acceptable` and `defect_free`; Wilcoxon signed-rank for QI and JIS;
     - non-inferiority at the pre-registered margins (−5 pp; −0.15 QI);
     - Holm correction within the exploratory family, with raw and adjusted p-values reported.
   - **Model generation:**
     - every GPT-6 Luna configuration with company knowledge (D-6L, A-6L v1 and final, F-6L) against every GPT-4.1 mini and GPT-5.4 mini configuration, on `acceptable`, `defect_free`, QI, JIS and the total cost per email under the base cost model;
     - dominance table: a pair is *dominated* when the older-generation configuration is better on no endpoint and costs more;
     - family contrasts: D-6L vs A-4.1m (final) and D-6L vs A-5.4m (final), on `acceptable` and `defect_free`. These compare GPT-6 Luna without the layer with the older models with the architecture.
   - **Within the GPT-6 generation,** on every endpoint:
     - D-6L vs D-6S: the model-power gap without the layer;
     - F-6L vs D-6L: the effect of the whole layer;
     - F-6L vs D-6S: superiority and non-inferiority;
     - A-6L (final) vs D-6S: non-inferiority;
     - the gap-closure ratio of F-6L and of A-6L (final), with bootstrap CI, on every endpoint where the lower bound of the gap D-6S − D-6L is above 0. Elsewhere the table states that there is no gap to close.
   - **Tokens and reasoning,** per configuration, from the `responses` table:
     - the reasoning effort;
     - mean input, cached, output and reasoning tokens per reply, and the visible output (output minus reasoning);
     - API cost per reply, as spent and at the common price basis.
   - **Cost:**
     - API cost and total cost per email of F-6L, A-6L (final), D-6L and D-6S, under the base cost model and the Phase 8 sensitivity scenarios (rank range);
     - the ratios F-6L / D-6S of API cost and of total cost.
   - **Statements:** `exploratory_statements.json` turns every contrast into one sentence by fixed rules:
     - *better* when superiority is significant after Holm;
     - *not worse than* when non-inferiority holds at its margin without significant superiority;
     - *not significantly different, non-inferiority not shown* when neither holds and the difference is not significant;
     - *worse* when the difference is significant in the other direction.

     These sentences, with their numbers, are the only wording of exploratory results allowed in the report, the memoria, the deck, the speaker notes and the question bank.
   - **Refined hypothesis:** the text in `configs/experiments.yaml` (`exploratory.refined_hypothesis`): "Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost."
     - It is presented as the conclusion of the exploratory analysis and as the hypothesis for a new pre-registered study, never as the hypothesis tested in Phase 7.
     - Its support line is generated from the statements of F-6L vs D-6S on `acceptable` and on total cost per email.
   - **Outputs:**
     - `report/analysis/exploratory.json`, `exploratory_contrasts.csv`, `generation_dominance.csv`, `tokens_by_config.csv` and `exploratory_statements.json`;
     - tables `p10_exploratory_contrasts`, `p10_generation_dominance` and `p10_tokens` in `results.sqlite`;
     - figure `report/figures/p10_generation.png`: acceptable and defect-free rate against total cost per email, one point per configuration, coloured by model generation;
     - figure `p10_within_gpt6.png`: D-6L, A-6L (final), F-6L and D-6S on the four endpoints, with CIs;
     - figure `p10_tokens.png`: tokens per reply by configuration, with the reasoning tokens shown apart.
2. **Dashboard view:** the Phase 9 builder adds the view **Within-generation comparison (exploratory)** to `dashboard/static_dashboard.html` and `dashboard/app.py`.
   - It holds the two comparison figures of step 1 in interactive form, the dominance table, the tokens table and the statements, and reads only the `p10_*` tables.
   - The dashboard files are shared outputs, verified against the manifest of the latest phase that built them, as for the memoria. Every Phase 9 view stays unchanged.
3. **Report structure** (default, or the CAS guide's):
   1. Abstract: the question, the method, the pre-registered verdict and the main exploratory finding, labelled as such, in that order
   2. Introduction and motivation
   3. Related work (LLMs in customer support, retrieval-augmented generation, LLM-as-a-judge)
   4. Hypothesis and objectives: the pre-registered hypotheses H1–H7, as written before the test
   5. Data
   6. System architecture
   7. Methodology:
      - splits and blocks; configurations; reasoning effort per configuration;
      - the technical document and the structured layer;
      - the methodological choices that differ from the proposal, and their reasons;
      - automated evaluation and judge-independent checks;
      - endpoint and sample-size rules; the revision loop; statistics;
      - the exploratory analysis, and how it is kept apart from the confirmatory one
   8. Results:
      - 8.1 pre-registered results: every confirmatory test and the overall verdict;
      - 8.2 exploratory analysis: model generation; within GPT-6; tokens and cost
   9. Discussion:
      - why the pre-registered hypothesis is not supported on flawless replies (the persistent errors come from generation);
      - why model generation dominates;
      - how much of the within-generation gap the whole layer closes;
      - why routing does not pay at this layer size;
      - what the results mean for a company
   10. Limitations:
       - the exploratory analysis was defined after the test results were known;
       - reasoning effort is not matched between GPT-6 Luna and GPT-6 Sol;
       - synthetic data and a simulated company;
       - the automated reviewer;
       - one test run;
       - the GPT-4.1 shutdown
   11. Business implications
   12. Conclusion: the pre-registered verdict, the main message and the refined hypothesis
   13. References
   14. Appendices: prompts, rubric, technical document, final layer, changelog, reliability study, human calibration if available, model roles and usage, tokens per reply, reproducibility instructions
4. **Build on the memoria:**
   - the technical content (data, architecture, methodology, results, business implications, limitations) comes from the memoria sections, so it is not written twice;
   - `src/report/draft.py` (utility model) drafts the framing sections (abstract, introduction, related work, discussion, conclusion) from the memoria, the log, the findings and the exploratory statements; each is a versioned Markdown file in `report/sections/`;
   - numbers, tables and figures are placeholders filled by `build_report.py` from the result files;
   - **model roles and usage** (appendix): built from the call log by role (generation under test, classification, evaluation, utility tasks, drafting);
   - **memoria:**
     - section 10 gains the part **Exploratory analysis**, rendered from the Phase 10 memoria step on: method, the exploratory family, the statements, the three figures and the refined hypothesis;
     - section 12 (limitations and conclusions) holds the pre-registered verdict, the main message, the refined hypothesis and the limitations of step 3;
     - the final build is delivered on its own as the technical documentation.
5. **References:**
   - the dataset (DOI 10.57967/hf/6184, licence CC BY-NC 4.0), model documentation with access dates and methodological sources, in a versioned `report/references.bib`;
   - a script checks that every citation key used exists and tries to resolve every DOI or URL; unresolved items are listed in the log.
6. **Assemble** the report into Word (.docx) and PDF with figures, tables and captions (`src/report/build_report.py`, run in the scratch directory, outputs copied in).
7. **Presentation material** (`src/report/presentation.py`, utility model for the drafts; every number through placeholders):
   - **Main message** (the opening of the talk and slide 2): "Model generation matters more than any structure added to the prompt; within the same generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost." Under it:
     - three headline numbers from the statements: usable replies of GPT-6 Luna with the whole layer vs GPT-6 Sol; total cost per email of the same pair; usable replies of GPT-6 Luna without the layer vs GPT-4.1 mini with the architecture;
     - one line with the pre-registered verdict.
   - **Slide content** `presentation/deck.md`: 13 slides for a 15-minute talk, adjusted to the CAS guide if it sets a length:
     1. Problem and question: can company structure let a cheaper model replace a stronger one?
     2. The answer: the main message, the exploratory label and the pre-registered verdict line
     3. Data and the simulated company
     4. System and configurations: model generations and tiers, reasoning effort, document only, whole layer, classification with a routed layer
     5. Evaluation: the automated reviewer and its reliability, judge-independent checks, endpoints
     6. Pre-registered test: the hypothesis as written before the test, the strict endpoint chosen by rule, the verdict (not supported) and where the gap lies (flawless replies)
     7. Finding 1: model generation matters more than structure (`p10_generation.png`, dominance)
     8. Finding 2: within GPT-6, GPT-6 Luna with the whole layer vs GPT-6 Sol (`p10_within_gpt6.png`, gap closure)
     9. Finding 3: tokens and cost (tokens and reasoning per reply, API cost, total cost with review time, sensitivity; `p10_tokens.png`)
     10. Finding 4: routing by classification does not pay at this layer size (H4, break-even size); the layer revision and consistency in one line each
     11. Limitations
     12. Business implications: the lower-cost model with the whole layer; automatic sending; orchestrator; information control
     13. Conclusion and refined hypothesis, for confirmation in a new pre-registered study

     Slides 2 and 7–9 carry the label "exploratory analysis". Slides 6 and 13 both state the pre-registered verdict.
   - **Deck** `presentation/deck.pptx`, built with python-pptx from the slide content and the report figures, with speaker notes on every slide, and a PDF copy (LibreOffice in the scratch directory).
   - **Speaker notes** `presentation/speaker_notes.md`. The notes of slides 2 and 13 explain that the main message comes from an exploratory analysis of the same test results, and that the pre-registered verdict is shown unchanged.
   - **Question bank** `presentation/question_bank.md`: 30–40 questions an examiner is likely to ask live, each with a short answer, its numbers and the slide or dashboard view that shows it.
     - Themes: motivation; data and synthetic emails; design choices (GPT models under test and Claude as judge, automated evaluation in place of manual review, the document given to the baseline, reasoning effort per configuration); validity (judge reliability, ceiling, overfitting, statistics); pre-registered results and the exploratory analysis; results; tokens and cost; limitations; business use; future work.
     - It always includes: "Was the within-generation claim your hypothesis from the start?"; "Why is the pre-registered hypothesis not supported?"; "Did you compare GPT-6 Luna and GPT-6 Sol at the same reasoning effort?"; "How many tokens does each reply use, and what decides the cost?"; "Is GPT-6 Luna better than GPT-6 Sol?"; "Why is the whole layer better than classification with a routed layer?"; "Do many exploratory comparisons not inflate false positives?".
   - **Demo script** `presentation/demo_script.md`: a 3–5-minute walk-through of the static dashboard (overview, the within-generation view, cost vs quality) and the case explorer, with three test emails chosen by rule:
     - one where GPT-6 Luna with the whole layer is acceptable and GPT-6 Sol is not;
     - one where both are acceptable;
     - one with an aggressive customer or a request for another department.
8. **Reproducibility package:**
   - README with one command per phase and `run-all`, in `replay` and `live` mode, with the expected run time and cost of a live run;
   - pinned requirements, configs, seeds and the manifests with content hashes;
   - the API response cache (responses and request hashes);
   - environment details and known limits (GPT-4.1 shutdown).
9. **End-to-end replay check:** `run-all --mode replay` in a clean copy, with a fresh virtual environment and no keys. It must reproduce every content hash in the manifests (data, tables, statistics, exploratory analysis, report and presentation numbers, rendered memoria) and make zero requests to the model providers.
10. **Package for sharing:** a zip of the project without `.env`, the virtual environment, `.git/` and `_to_delete/`, with the processed data, the download script and the history bundle `vcs/repo.bundle` (the licence allows non-commercial redistribution with attribution). `git-sync` commits and pushes the history first.
11. **Deliverables checklist** against the proposal: reproducible prototype, prepared dataset, documented knowledge base, evaluation dashboard, report and presentation.

**Considerations**
- The report and the presentation are in English.
- The pre-registered hypothesis, the confirmatory tests and the overall verdict are reported exactly as computed in Phases 7 and 8. The main message comes from the exploratory analysis of the same test results. It is labelled as exploratory wherever it appears and is never described as the hypothesis tested in Phase 7.
- Exploratory wording follows the statements: "better" only for significant superiority, "at least as many" or "not worse than" only where non-inferiority holds. A difference that is not significant is never written as equality.
- Reasoning effort was fixed per configuration before the test (minimum for the small models, default for GPT-6 Sol). The methodology, the deck and the question bank state this, with the reasoning tokens per reply.
- The automated reviewer is presented as a design decision, with its reliability evidence, its status (pass or degraded), the judge-independent results and the human calibration if available.
- The methodological choices that differ from the proposal (automated evaluation; the company document given to the main baseline, with D0-6L as the proposal's reference comparison) are explained in the methodology, in the deck and in the question bank.
- The question bank prepares the author for the live questions, which are part of the assessment.

**Success criteria:** report complete and internally consistent; the exploratory analysis reproducible and labelled; presentation material complete, with the main message and traceable numbers; the package re-runs from the README; every deliverable present.

**Outputs (final)**

| Output |
|---|
| `report/final_report.docx` and `.pdf` |
| `report/memoria/built/CAS_project_memoria.docx` and `.pdf` |
| `report/analysis/exploratory.json`, `exploratory_contrasts.csv`, `generation_dominance.csv`, `tokens_by_config.csv`, `exploratory_statements.json`; `report/figures/p10_*.png`; tables `p10_*` in `results.sqlite` |
| `dashboard/static_dashboard.html` and `dashboard/app.py` with the within-generation view |
| `presentation/deck.pptx` and `.pdf`, `deck.md`, `speaker_notes.md`, `question_bank.md`, `demo_script.md` |
| `README.md`, `requirements.txt`, `configs/`, `results/manifests/`, `results/cache/` |
| `CAS-final-project.zip`, the git history (GitHub repository and `vcs/repo.bundle`) |
| Deliverables: prototype (`src/`), dataset (`data/processed/`), knowledge base (`knowledge/`), dashboard (`dashboard/`) |
| `results/gates/phase10.json` = pass |

**Validation tests and exit gate**
- `test_exploratory`: every exploratory table, statement and figure recomputes from `results.sqlite` with the same seed; the Holm adjustment covers the whole exploratory family; `analysis_plan.yaml`, `verdicts.json` and the Phase 7–8 outputs equal their manifests.
- `test_exploratory_labels`: every report section, slide, speaker note and question-bank answer that uses an exploratory number carries the exploratory label; no exploratory result is labelled confirmatory.
- `test_statement_wording`: every sentence about an exploratory contrast in the report, the memoria, the deck, the notes and the question bank matches its rule-based statement.
- `test_dashboard_exploratory`: the within-generation view exists in the static HTML (offline) and in the app; its numbers equal the `p10_*` tables; every Phase 9 view and its numbers are unchanged.
- `test_report_sections`: every section exists and is non-empty; figure and table references resolve.
- `test_report_numbers`: the numeric traceability check passes on the whole report.
- `test_references`: every citation in the text is in the reference list and vice versa; dataset licence and DOI present.
- `test_presentation`:
  - the deck builds (.pptx and .pdf) with 13 slides in the order of step 7;
  - slide 2 holds the main message with the exploratory label and the pre-registered verdict line; slides 6 and 13 state the overall verdict;
  - every slide has speaker notes; every figure used exists;
  - every number in the deck, the notes and the question bank matches a table value;
  - the question bank covers every theme of step 7 and contains its required questions;
  - the three demo emails exist in the case explorer and meet their selection rules.
- `test_replay_end_to_end`: 100% of the content hashes reproduced; zero provider requests.
- `test_package`: no `.env`, no keys (secret scan), no virtual environment; README commands run.
- `test_deliverables`: every checklist item exists at its path.
- `test_length`: within the CAS guide's limits, if a guide is provided.
- `test_memoria`.
- Gate = all pass.

**Auto-fix:** regenerate failing sections or slides with the failing test's message (a wording failure is regenerated with the statement to use); fix broken references; if a length limit is exceeded, shorten the framing sections first and move detail to the appendices.
