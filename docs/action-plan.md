# CAS Final Project — Action Plan

**Project:** Generative AI Architecture for Classifying and Responding to Business Emails
**Author:** Jorge de Santiago · CAS in Artificial Intelligence (Lugano)
**Date:** 2026-12-02
**Deadline:** end of December 2026
**Based on:** the Final Project Proposal (`CAS Project Jorge de Santiago.pdf`) and the decisions recorded in the project log.

This document holds the principles, global conventions, configurations, hypotheses, budget rules, execution model, memoria rules, autonomous decisions, risks and author actions. The detailed phase plans are in `action-plan-phases.md` (Phases 0–5), `action-plan-phases-2.md` (Phases 6–10) and `action-plan-phases-3.md` (Phase 11).

---

## 1. How the project runs

0. **Everything is executable and reproducible.** Every result comes from a function in `src/`, run through the CLI (`python -m src.cli run <phase>` or `run-all`). Nothing is computed by hand or in a chat, including every LLM-based step (taxonomy, company documents, scoring, revisions, findings, report, presentation material). A third party can verify everything offline with `--mode replay`, or re-run it with their own keys with `--mode live`.
1. **External inputs:** the API keys and the GitHub token, the credit, and the author actions in §6. The author decides only on money and credentials; nothing else is waited for.
2. **Execution model (§2.9):** each phase is a sequence of resumable steps. One `run` call advances as far as a time limit allows and exits with a status: done, call again, or waiting for a batch. An interrupted run resumes where it stopped. Nothing depends on a long-lived process. A scheduled task drives the runs.
3. **Decisions are encoded as rules,** with a default and a fallback in `configs/`. Decisions that depend on measurements (reviewer, router, primary endpoint, test size) are taken by pre-written rules on development data, before the test set is opened. A situation that no rule settles is decided by the run itself (§2.12).
4. **Quality gates replace approvals.** Each phase ends with its validation tests and writes `results/gates/phaseNN.json` (`status: pass | degraded | fail`, measured values, thresholds). A phase starts only if every earlier gate is `pass` or `degraded`.
5. **Automatic recovery and decisions.** A failing gate runs its bounded auto-fix loop. A statistical quality target that is missed above its minimum floor gives `degraded`: the run continues and the report states the limitation. Every case that the auto-fix and gate rules do not resolve (a result below its floor, a technical test still failing after its auto-fix, the reviewer below the reliability floors, a threshold, specification or technical choice that no rule covers) is decided by the run through the autonomous decision procedure (§2.12), and the phase continues in the same run. Execution stops and waits for the author only for money and credentials:
   - a missing, invalid or expired API key or GitHub token;
   - missing credit, or an organisation verification required by a provider;
   - a credit top-up required by the budget decision (Phase 5) or by a reduction ladder;
   - a decision whose viable options all need a budget cap raised or spending beyond a cap.

   Each stop writes the reason and the exact author action to the log.
6. **Documentation is automatic.** Each phase appends a log entry (work done, key numbers, decisions taken by rule and by the run).
7. **Every phase updates the project memoria** (§2.11) before its gate.

---

## 2. Global conventions

### 2.1 Folder structure

```
CAS Final Project/
├── data/raw/customer-support-tickets/   # original files + SOURCE.md (read-only)
├── data/interim/                         # cleaned English emails
├── data/processed/                       # taxonomy, gold and situation labels, splits, stress sets, manifests
├── data/human_ratings/                   # optional: the author's blind ratings (Excel)
├── knowledge/                            # company_profile.md, technical_doc.md, technical_facts.json, frozen.json,
│                                         # response_layer_vN.json/.md, layer_index.json, layer_index_vN.json,
│                                         # applicability_*.parquet, final.json, CHANGELOG.md
├── prompts/                              # versioned templates (classifier, generator_*, reviewer, reviser, applicability, …)
├── configs/                              # models, prices, experiments, situations, cost_model, analysis_plan
├── src/                                  # code: one package per phase (analysis/ holds the exploratory analysis) + llm.py,
│                                         # runner.py, io_safe.py, guards.py, cli.py,
│                                         # env.py (virtual environment), gitsync.py (version control)
├── tests/                                # pytest suites per phase
├── results/                              # outputs per phase, results.sqlite, state/, logs/, cache/, gates/, manifests/
├── dashboard/                            # static HTML + Streamlit app
├── report/                               # figures, analysis tables, final report, references.bib
│   ├── sections/                         # framing sections drafted by the utility model (placeholders only)
│   ├── templates/                        # report-only templates (hypotheses, methodology)
│   └── memoria/                          # templates/, sections.yaml, reference.docx, built/
├── presentation/                         # slide content, deck, speaker notes, question bank, demo script
├── docs/                                 # this plan, decisions.md, project-log.md (copy of the daily log)
├── vendor/wheels/                        # wheelhouse of the pinned packages (offline installs)
├── vcs/                                  # repo.bundle: the git repository (its database lives in the VM)
├── _to_delete/                           # files moved aside for the author to empty (runs never delete)
├── _replay/                              # clean copies of the package for the end-to-end replay check
├── CAS-final-project.zip                 # the shareable package (Phase 10)
├── .env.example / .env                   # keys and GitHub settings (.env written by the author only)
├── .gitignore
├── requirements.in / requirements.txt    # top-level packages / full pinned set
└── README.md
```

### 2.2 Identifiers

| ID | Format | Example |
|---|---|---|
| `ticket_id` | `T` + 6 digits, from the original row order | `T004217` |
| `tag_id` / `code` | snake_case theme name / 2–6 capital letters, unique | `billing_payment` / `BILL` |
| `situation_id` / `code` | `urgent`, `other_department`, `aggressive_tone` / `URG`, `DEPT`, `AGGR` | `aggressive_tone` / `AGGR` |
| `query_type` | `procedure_policy`, `technical`, `general_info` | `technical` |
| `td_section` | `TD-NN` (frozen) | `TD-07` |
| `item_id` | `QA-<TAG>-NN`, `GL-NN`, `GL-<TAG>-NN`, `GL-<SIT>-NN`, `FM-NN` (stable across layer versions) | `GL-AGGR-02` |
| `layer_version` | `v1`, `v2`, …; a routing change on top of a version adds `r` | `v2r` |
| `config_id` | `<mode>-<model>`: D0 no company knowledge, D document only, A architecture, F whole layer without classification | `A-6L` |
| `sample_index` | 0 for the normal call; 1, 2, … for deliberate repetitions | `1` |
| `prompt_version` | template file name | `generator_arch_v1` |
| `run_id` | `<phase>-<UTC timestamp>-<short hash>` | `p4-20261202T1030-a91c` |

### 2.3 Configuration files

- `models.yaml`: model ID per role, fallback list, resolved snapshot, reasoning effort per configuration, Flex support, the account limits read in Phase 0 and the available tools.
- `prices.yaml`: USD per 1M tokens (input, cached input, output) and the batch/flex discount for every resolved model. It is a documented input, filled from the official pricing pages with URL and date, plus the caching behaviour per processing mode measured in Phase 0.
- `experiments.yaml`: seeds, budget caps, execution limits, concurrency, iteration limits, gate targets and floors, ladder levels, the settings of the revision loop (clusters, change limits, stopping rule) and of the analysis (the USD–CHF exchange rate with its date and source, automatic-sending grid, persistent-error rule, fixed-cost categories, findings drafting), of the dashboard (overview intervals, calibration bins, case-explorer selection, the app's smoke-test timeout) and of Phase 10 (`exploratory`: seed, resamples, Holm α, margins, the compared configurations, the main message and the refined hypothesis; `report`: drafting prompt, attempts and the framing sections with their word ranges; `presentation`: notes and question-bank prompts, question-bank size, talk and demo length; `package`: the zip's exclusions and the replay-check directory). The test block and the expansion items are written by the Phase 5 decision.
- `situations.yaml`: situation definitions, anchors, short codes, the `urgent` rule and the queues handled by other departments.
- `cost_model.yaml`: review and correction minutes and hourly rate, each with a range (Phase 8).
- `analysis_plan.yaml`: the pre-registration, written at the end of Phase 6.

Values measured by the pipeline (resolved models, limits, Flex support, tools, cached shares) are written into a generated block at the end of `models.yaml` and `prices.yaml`; the hand-written part above it is never rewritten.

### 2.4 Models and roles

**System under test: OpenAI GPT models only**

| Role | Default | Fallbacks |
|---|---|---|
| Small model, GPT-4 generation | `gpt-4.1-mini` | `gpt-4o-mini` |
| Small model, GPT-5 generation | `gpt-5.4-mini` | `gpt-5.1` → `gpt-5.6-luna` |
| Small model, GPT-6 generation | `gpt-6-luna` | `gpt-5.6-luna` |
| Strong model | `gpt-6-sol` (pinned snapshot) | `gpt-6.1-sol` |
| Classification in A configurations | the router selected in Phase 3 (the configuration's own model, the classical baseline or their union) | the baseline |

- **Distinct models.** Roles are resolved in table order; a fallback already assigned to another generation role is skipped. If a role cannot be filled with a distinct model, its D/A pair is dropped and recorded; H5 then uses the remaining small models (at least two are required, otherwise H5 is reported as not testable).
- **Reasoning effort.** The small models run at their minimum reasoning effort (GPT-4.1 mini at temperature 0), as part of the low-cost design. GPT-6 Sol runs at its default effort in D-6S, A-6S and F-6S, as a company would use it, and at minimum effort in D-6S-min and F-6S-min.

**Evaluation and utility tasks: Anthropic Claude models only (through the API)**

| Role | Default | Fallback |
|---|---|---|
| Utility model: taxonomy, query types, technical document, structured layer, fact extraction, traceability and consistency reviews, applicability labels, reviser agent, perturbations, stress sets, findings, report and presentation drafts | `claude-sonnet-5-5` | `claude-opus-5-5` |
| Bulk labelling (`aggressive_tone`, explicit urgency if needed) | `claude-haiku-5-5` | `claude-sonnet-5-5` |
| Primary reviewer | selected in Phase 5: the first of `claude-haiku-5-5` → `claude-sonnet-5-5` → `claude-opus-5-5` that meets the reliability targets; otherwise the best one above the floors (degraded) | below the floors: autonomous decision (§2.12) |
| Secondary reviewer | `claude-opus-5-5` (or `claude-sonnet-5-5` if Opus is the primary) | the next model |

The generators are all GPT models and the judge is a Claude model, so no generator is judged by its own family and every GPT model is judged by the same outside standard. The reviewer receives the technical document and never the structured layer.

**Lifecycle constraints:** original GPT-4 was retired on 23 Oct 2026; GPT-4o/4.1 (and minis) shut down on 14 Jan 2027; original GPT-5/5-mini/5-nano shut down on 11 Dec 2026 and are not used.

### 2.5 Configurations, endpoints and hypotheses

**Configurations**

| config_id | Model, effort | Technical document | Classification and routing | Structured layer | Runs on |
|---|---|---|---|---|---|
| D0-6L | GPT-6 Luna, min | No (company profile only) | No | None | pilot, test (anchor) |
| D-4.1m | GPT-4.1 mini, temp 0 | Whole | No | None | pilot, dev-B, test |
| D-5.4m | GPT-5.4 mini, min | Whole | No | None | pilot, test |
| D-6L | GPT-6 Luna, min | Whole | No | None | pilot, dev, test |
| D-6S | GPT-6 Sol, default | Whole | No | None | pilot, dev-B, test |
| D-6S-min | GPT-6 Sol, min | Whole | No | None | pilot, test (Phase 11, secondary, budget permitting) |
| A-4.1m | GPT-4.1 mini, temp 0 | Whole | Yes (selected router) | Global items + routed sections | pilot, dev-B (v1), test (v1, final) |
| A-5.4m | GPT-5.4 mini, min | Whole | Yes | Global items + routed sections | pilot, test (v1, final) |
| A-6L | GPT-6 Luna, min | Whole | Yes | Global items + routed sections | pilot, dev (every version), test (v1, final) |
| F-6L | GPT-6 Luna, min | Whole | No | Whole layer | pilot, dev (v1), test (final) |
| A-6S | GPT-6 Sol, default | Whole | Yes | Global items + routed sections | pilot; test through the expansion ladder |
| F-4.1m | GPT-4.1 mini, temp 0 | Whole | No | Whole layer | Phase 11: pilot, test (final) |
| F-5.4m | GPT-5.4 mini, min | Whole | No | Whole layer | Phase 11: pilot, test (final) |
| F-6S | GPT-6 Sol, default | Whole | No | Whole layer | Phase 11: pilot, test (final), consistency |
| F-6S-min | GPT-6 Sol, min | Whole | No | Whole layer | Phase 11: pilot, test (final; secondary, budget permitting) |

**What each comparison answers**
- **D vs A for each small model:** the value of the structured layer and the architecture over the company document alone.
- **A-small vs D-6S:** the hypothesis itself — can a cheap model with the architecture match a strong model that has only the company's document?
- **Spread between models, with and without the architecture:** does the architecture reduce the dependence on model power?
- **A-6L vs F-6L:** is classification-based routing worth it?
- **Layer v1 vs final:** the effect of revising the layer from detected errors.
- **Repeated generations:** consistency. **Query types and situations:** where the architecture adds value.
- **D0-6L:** the proposal's direct configuration without company knowledge, as a reference point.
- **Whole-layer comparison (Phase 11):** D-m vs F-m for the four models (GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna, GPT-6 Sol) on the same test emails, a model × knowledge design: the layer's effect on each model, whether the stronger model is worth it with the layer (F-6L vs F-6S), model generation with the layer, and whether the layer's effect depends on the model. It is analysed under the pre-registered addendum `configs/analysis_plan_addendum.yaml` (16 tests, Holm), written after the Phase 7 results were known and before any test generation of the new configurations; `analysis_plan.yaml` and H1–H7 are unchanged. Routing (A) is not extended to other models.

**Identical in every configuration:**
- the base prompt: support assistant of the company (name and one-line profile), answer the customer's email in English, plus one grounding sentence: "Base your answer on the company documentation and do not state company-specific details that it does not contain." D0-6L receives the company profile in place of the documentation;
- the output schema `{response, needs_escalation, info_requested[]}`; A and F also return `items_applied[]`, for analysis only.

**Endpoints**
- `acceptable` = `overall` ≥ 4 **and** `factual_accuracy` ≥ 4 **and** no critical error.
- `defect_free` = acceptable **and** no error of any category or severity (company conventions excluded).
- **Quality index (QI)** = mean of the six dimension scores (1–5).
- **Primary endpoint,** chosen at the end of Phase 5 on dev data, before any test access: the first of `acceptable`, `defect_free` whose D-6L dev rate is ≤ 85%. If both are above 85%, QI is primary, with a non-inferiority margin of −0.15 points. The other two endpoints are always reported as key secondary endpoints.
- **Judge-independent score (JIS)** = share of applicable deterministic checks passed: facts, handling (department contact, service-level time) and privacy (Phase 5).
- **Robustness label:** a confirmatory result is *robust* if the JIS difference for the same contrast is not significantly in the opposite direction; otherwise it is *judge-dependent*.

**Hypotheses**

| | Hypothesis | Main comparison |
|---|---|---|
| **H1** (primary) | Where a model-power gap exists, a small model with the architecture is non-inferior to the strong model with the document only, at a lower cost per acceptable response | A-m vs D-6S, for each small model m |
| H2 | The architecture improves quality over the document alone | A-m vs D-m |
| H3 | Revising the layer from errors improves quality | A-6L final vs v1 |
| H4 | Routing by classification is worth it | A-6L vs F-6L |
| H5 | The architecture reduces the dependence on model power | Model × configuration interaction across the small models |
| H6 | The architecture gives more consistent responses | A-6L vs D-6L over repeated generations |
| H7 (secondary) | The architecture helps most where structure matters | Effect by query type and situation |

**Confirmatory family (Holm, α = 0.05): 10 tests on the primary endpoint**
1–3. **H1:** non-inferiority of A-m vs D-6S for m ∈ {4.1m, 5.4m, 6L}; one-sided, margin −5 pp (or −0.15 QI); p-value from the paired bootstrap.
4–6. **H2:** superiority of A-m vs D-m; McNemar (Wilcoxon signed-rank for QI).
7. **H3:** A-6L final vs v1; McNemar. Not part of the family if no layer revision is accepted (the family then has 9 tests).
8. **H4:** A-6L vs F-6L, two-sided McNemar.
9. **H5:** model × configuration interaction for the three small models: Wald test (2 df) in a GEE logistic model clustered by ticket.
10. **H6:** per-email standard deviation of `overall` over three generations, A-6L vs D-6L; Wilcoxon signed-rank.

**Pre-registered secondary analyses (outside the family):** H7; H1 for F-6L; H3 for A-4.1m and A-5.4m (transfer to other models); cross-email consistency; D-6S-min comparisons; the D0-6L anchor; the stress sets; every secondary endpoint.

**H1 verdict per small model m** (applied in Phase 8):
- **supported:** the non-inferiority test passes after Holm, **and** a gap exists without the architecture (the lower 95% bound of D-m − D-6S is ≤ −margin, so D-m alone is not non-inferior), **and** the cost per acceptable response of A-m is lower than that of D-6S under the base cost model;
- **not informative (no model-power gap):** the test passes, but D-m alone is also non-inferior;
- **not supported:** the test fails.

The **gap-closure ratio** G_m = (A-m − D-m) / (D-6S − D-m), with a bootstrap CI, is reported wherever the gap's lower bound is above 0. It shows how much of the model-power gap the architecture recovers.

**Overall verdict on the hypothesis:**
- **supported:** H1 supported for at least one small model **and** (H5 or H6 significant);
- **partly supported:** otherwise, if H1 is supported for at least one model, or H2 is significant for at least one model, or H6 is significant;
- **not supported:** otherwise.

Each verdict carries its robustness label.

**Cost of a configuration:** its GPT generation cost: the OpenAI API cost of the calls that produce its replies (generation, plus classification for the A configurations), per reply and per acceptable reply, at the common price basis (standard list prices with the measured cached share) and as actually spent, reported with the tokens per reply (input, cached, output, reasoning). The presentation, speaker notes, question bank, demo script, dashboard and the main text of the report use only this cost; the calls of the evaluation (Claude reviewer, corrections, utility tasks) are project costs. The cost model with review and correction time (Phase 8) belongs to the pre-registered analysis, because the H1 verdict rule refers to it, and is used for no other comparison.

### 2.6 Budget, power and sample size

- **Caps** (`experiments.yaml`): `openai_cap_usd: 30` (generation and classification, in total); `anthropic_cap_usd_per_month: 150` (reviews and utility tasks, within the USD 200 monthly API credit of the Claude Ultra plan). The wrapper refuses any call that would push projected spend over a cap.
- **Cost-saving defaults:**
  - Flex processing where supported, the Batch API otherwise; Anthropic Message Batches;
  - standard processing only for pings, probes and the first 5 pilot emails per configuration (the latency measurements);
  - prompt caching, with the static part of every prompt first;
  - output caps per role;
  - the cheapest reviewer that meets the targets;
  - corrected responses for every non-acceptable dev response, and for a 25% sample of non-acceptable test responses.
- **Caching probe (Phase 0):** for each processing mode used, three requests share a 2,000-token prefix; the cached-token share is stored in `prices.yaml` and used by every projection.
- **Price basis for comparisons:** standard list prices with caching applied identically to all configurations; actual spend reported separately.
- **Decision point: end of Phase 5.** The step `budget_power_decision` uses the measured cost per call by configuration and role (pilot and dev), the selected reviewer's measured cost per review, the measured cached share, and the discordance between paired configurations on dev-B. It projects every remaining cost: Phase 6 at the maximum number of iterations, every Phase 7 run for each test block, the consistency study, reliability checks, applicability labelling and Phase 8–10 drafting.
- **Power target:** for each primary H1/H2 contrast c with dev-B data (A-4.1m vs D-6S, A-6L vs D-6S, A-4.1m vs D-4.1m, A-6L vs D-6L), estimate the discordant share d_c on the primary endpoint. The required test size is n_c = ⌈(1.96 · √d_c / 0.04)²⌉, which gives a 95% CI half-width of 4 pp for a paired difference; n* = max n_c. For QI, the same rule uses the dev-B standard deviation of paired differences with a half-width of 0.10.
- **Expansion ladder,** applied while the projection stays within 80% of each cap:
  1. the smallest nested test block with at least n* emails;
  2. A-6S;
  3. each next larger block (up to block 4).
- If n* exceeds the largest affordable block, the largest affordable block is used and its expected half-width is written to the analysis plan.
- **Phase 11 projection:** after the Phase 11 pilot, every test run of the new configurations (316 emails each), the F-6S consistency study and 10% retries are projected from the pilot's generation cost per reply; the secondary configurations (D-6S-min, F-6S-min) run only if the projection including them stays within 80% of the OpenAI cap. A projection of the main configurations above the cap is a money stop.
- **Reduction ladders,** if even block 1 does not fit:
  - **OpenAI:** (1) drop D-6S-min; (2) consistency subset 50 → 30 emails; (3) layer iterations 3 → 2; (4) drop the GPT-5.4 mini pair (H5 then uses two small models); (5) stop and ask for a top-up of the exact projected amount.
  - **Anthropic:** (1) corrected-response sample on test 25% → 10%; (2) secondary-reviewer subset 50 → 30 per configuration; (3) test self-consistency 5% → 3%; (4) stop and notify.
- The test set never goes below block 1. The decisions are written to `experiments.yaml` and `results/phase05/budget_decision.json`, copied into the analysis plan, and never changed after test access.
- **Precision per tag** (95% CI of a rate near 50%): about ±20 pp at 25 emails, ±14 pp at 50, ±11 pp at 75 and ±10 pp at 100. Overall paired results are much more precise.

### 2.7 Test-set lock

- **Locked files,** written once in Phase 1 with their SHA-256 in `splits_manifest.json`: `test_pool.parquet` (30% hold-out with gold tags, situation labels and the nested block order) and `test_stress.parquet`.
- **One loader** (`src/guards.py`) returns test emails only to Phase 7, when every gate 0–6 is `pass` or `degraded` and `analysis_plan.yaml` fixes the block, and to Phase 11, when every gate 0–10 is `pass` or `degraded` and the pre-registered addendum `analysis_plan_addendum.yaml` exists; it then returns only the emails of that block.
- **Access log:** every access is appended to `results/logs/test_access.jsonl`; the validation of the phases asserts that no access precedes its pre-registration: the log is empty, or every entry comes from Phase 7 and is later than the `written` time of `analysis_plan.yaml`, or from Phase 11 and is later than the `written` time of `analysis_plan_addendum.yaml`.
- **Labelling exception (Phase 1 only):** the utility and bulk-labelling models read test-pool emails only to produce their situation labels and the test stress set, which are stored in the locked files.

### 2.8 Reproducibility, logging and writing conventions

- **Seeds:** global seed 20261123; per-step seeds derived from it. `langdetect` uses `DetectorFactory.seed = 0`.
- **Prompt versions:** prompts are files; a used prompt is never edited, a new version is created.
- **Response cache** (`results/cache/cache.sqlite`):
  - key = SHA-256 of (provider, model snapshot, prompt version, hash of the rendered input, parameters, `sample_index`). A deliberate repetition uses `sample_index` 1, 2, … and is therefore a real call;
  - stored: the request hash, template and variable references, the response, token usage and status. Rendered prompts are rebuilt from the templates and inputs, which keeps the shipped cache small;
  - SQLite journal mode `PERSIST`.
- **Call log** (`results/logs/calls.jsonl`): run_id, model, role, `sample_index`, tokens in / cached / out / reasoning, cost, latency, processing mode, status.
- **Run manifests** (`results/manifests/<run_id>.json`): inputs and outputs with content hashes, config snapshot, package versions. Wall-clock timestamps live only in logs, never in hashed content.
- **Content hashes:** tables are hashed as canonical sorted CSV of their content; JSON and Markdown as canonical text; figures by the hash of the data they plot plus an existence check; .docx, .pptx and .pdf by a successful build and their extracted text.
- **Run modes:** `live` calls the APIs and stores every response in the cache; `replay` never calls an API (a missing cache entry is an error), recomputes every non-LLM step, and must reproduce every content hash in the manifests. A live re-run by a third party gives new LLM outputs, with numbers expected to differ within the reported intervals; GPT-4.1 mini can only be re-run live before 14 Jan 2027.
- **Writing conventions:** code, comments, commit messages, prompts, documents and the memoria describe the design as it is. They do not refer to earlier plan versions or reviews.
- **Daily log:** `docs/project-log.md` is a copy of the daily log.

**Version control (git)**
- **Repository outside the project folder.** The repository database lives in the Linux VM (`~/cas-git`, or the VM's `/tmp` under the same free-space rule as the virtual environment), and the project folder is its work tree (`git --git-dir=<database> --work-tree=<project folder>`). Git creates and deletes its lock and temporary files only in the VM, so nothing is ever deleted in the project folder and no deletion permission is needed.
- **Restore at the start of each sync.** The VM home is erased after each session, so `git-sync` first restores the database from the bundle `vcs/repo.bundle` in the project folder (when there is no bundle yet, once from the `.git` folder in the project folder, read only) and sets the index to the last commit with `git read-tree HEAD`, which does not write to the work tree. Commands that write to or delete from the work tree (checkout, reset --hard, merge, pull, stash, clean, rm) are never used: commits are built from the index with `write-tree` and `commit-tree`.
- Branch `main`, with the repository-local identity `user.name = Jorge de Santiago`, `user.email = jorgedesan99@gmail.com`.
- **One commit per run that changed files,** made by `python -m src.cli git-sync`, with a message that describes the work done in plain terms (phase, what was built or run, gate status). A commit records the current state of the project folder; when the remote branch has moved ahead, its head is a parent of the new commit.
- **Remote:** the author's private GitHub repository. Its `owner/name` comes from the environment variable `GITHUB_REPO` and the access token from `GITHUB_TOKEN`, both loaded from `.env` like the API keys. The push gives the token to git at run time through a credential helper that reads the environment variable; the token is never written to the git config, a remote URL, a log or any file, and never printed. The remote URL is `https://github.com/<owner/name>.git`.
- **Bundle:** after the commit (and the push, if it succeeded), a full bundle of the repository (`git bundle create … --all`) is written in the VM and copied over `vcs/repo.bundle` (overwrite in place). Commits that could not be pushed are kept there and pushed by a later run.
- If `GITHUB_REPO` or `GITHUB_TOKEN` is missing, or the push fails, the author is notified once.
- **`.gitignore`** excludes `.env`, `.git/`, `vcs/`, `_to_delete/`, the virtual environment, `vendor/wheels/`, `data/raw/` (re-created by the download script; `SOURCE.md` is kept), the scratch directory, the scheduler's per-run state files and any file larger than 90 MB (such files travel in the shareable zip and are listed in the README).
- **Secret scan:** before every commit, the staged files, and before every push, the commits to be pushed, are scanned for OpenAI, Anthropic and GitHub key and token patterns and for the literal values of the secret environment variables. A matching file is left out of the commit and added to `.gitignore`; if the commits to push still match, nothing is pushed. The author is notified with the file paths only.
- The `.git` folder in the project folder is left as it is and never written to. After each sync, the files changed since the last commit are listed in `results/state/git_pending.json`. The run manifests are the primary traceability.

### 2.9 Execution model and environment

**Environment**
- Scripts run in the Linux shell of the Claude desktop app's VM on the author's PC, against the project folder (Python 3.10; OpenAI, Anthropic, PyPI, GitHub and Hugging Face reachable). The VM does not see Windows environment variables, so `.env` in the project folder is how the keys reach the code: the program loads it into environment variables at start. `.env` is never opened, printed, copied or logged by anything other than that loader.
- **Shell-call limit:** each shell call lasts at most 180 seconds, and a process started in the background does not outlive its call. Long work is therefore split into resumable, time-boxed calls; no single call blocks for longer than about 150 seconds.
- **Virtual environment:** the VM home is erased after each session, so the virtual environment lives there (`~/venvs/cas`), outside the project folder (in a per-user directory under the VM's `/tmp` when the home filesystem has less than 2.5 GB free; the scratch directory follows the same rule, and every tool's temporary files go to the scratch directory), and is rebuilt at the start of each run from the wheelhouse of the pinned packages kept in the project folder (`vendor/wheels/`), installed offline. `python -m src.cli bootstrap` installs the packages in groups within its time budget and returns 10 ("call again") until the environment is ready (a full rebuild takes about 30 seconds). `bootstrap --refresh-wheels` resolves `requirements.in` for the VM's Python, pins the full set in `requirements.txt` and fills the wheelhouse (needs network). The environment hash covers `requirements.txt` and the Python version; every CLI call checks it, rebuilds the environment if it is missing, and re-runs itself inside it.

**Steps and state**
- Each phase is an ordered list of named steps (`src/phases/phaseNN.py`). Each step declares its inputs, outputs, dependencies and kind:
  - `local`: pure code;
  - `sync_llm`: Flex or standard calls, concurrent with a limit, checkpointed every 25 items;
  - `batch_llm`: OpenAI Batch or Anthropic Message Batches, with submit → poll → collect.
- `results/state/phaseNN.json` records each step's status (`pending`, `running`, `waiting_batch`, `done`, `failed`, `stopped`), batch IDs, checkpoints and attempt counts.
- Steps are idempotent: a completed step is skipped; a partially completed `sync_llm` step resumes from its checkpoint; a submitted batch is never re-submitted, only polled (at most once per call).

**The `run` command**
- `python -m src.cli run <phase> --max-seconds 150` advances steps until the phase is done, the time limit is reached, or every remaining step waits for a batch.
- Exit codes: `0` done (gate written); `10` in progress, call again; `20` waiting for batches, call again later; `1` failed after auto-fix or stopped (reason and author action in the state file and the log).

**Driver: the scheduled task**
- A scheduled task on the author's PC runs every hour, with access to the project folder only. Each run:
  1. **Lock:** reads `results/state/run_lock.json`. Another run is active, and this run exits at once without changing anything, if the lock is not marked finished and its `heartbeat` is less than 25 minutes old (or, without a `heartbeat`, it started less than 4 hours ago). Otherwise the run writes its `run_id`, start time, `heartbeat` and `finished: false`; it refreshes the heartbeat at least every 10 minutes and stops at once, without saving, if it finds another `run_id` in the lock.
  2. **Environment:** rebuilds the virtual environment if it is missing (`bootstrap`).
  3. **Status:** determines the current phase from `results/gates/` and `results/state/`, and reads the latest log entries.
  4. **Verify:** runs `validate <phase> --mode replay` for every completed phase and checks its outputs; a problem is repaired within the auto-fix rules or by an autonomous decision (§2.12) and logged, and no new phase starts in that run.
  5. **Advance one phase:** continues the phase in progress (calling `run` until exit code 0, 20 or 1), or implements and runs the next phase; never more than one new phase per run. Exit code 1 with a money or credential cause is a stop (§1, item 5); with any other cause the run takes an autonomous decision (§2.12), applies it and calls `run` again.
  6. **Save:** builds the memoria, appends a dated entry to the daily log (in the Project and in `docs/project-log.md`), runs `git-sync`, and marks the lock finished.
  7. **Notify:** sends the author a short message only when a phase is completed, the project stops for money or credentials, or such an author action is needed (at most once a day for the same pending action). The message lists the autonomous decisions taken since the previous message, one line each.
- The PC must be on with the Claude app open while runs are due.

**File handling** (deletion in the connected folder requires a per-session permission, so no run needs it)
- Outputs are new files or files overwritten in place; nothing is deleted or renamed over inside the project folder.
- A file that must be removed (an obsolete output, or a file that a tool expects to replace) is moved with `mv` into `_to_delete/` at the project root, keeping its relative path and adding the date to its name if a file of that name is already there. Each move is logged, and the author empties `_to_delete/` whenever convenient.
- All SQLite databases use journal mode `PERSIST`.
- Tools that create lock or temporary files (LibreOffice, pandoc, pytest, matplotlib, git) run in a scratch directory outside the project folder (`~/.cas_scratch`); their results are copied in. `PYTHONDONTWRITEBYTECODE=1` (the CLI runs with `python -B`); pytest runs with `-p no:cacheprovider`; `MPLCONFIGDIR` points to the scratch directory.

**Account limits**
- Phase 0 reads the rate-limit headers of the ping responses (requests and tokens per minute) and stores them in `models.yaml`.
- Batches are submitted in chunks sized from those limits. If the provider rejects a batch for queue size, the chunk is halved and re-submitted (at most 4 halvings).
- After 5 consecutive "resource unavailable" responses in Flex, the step switches to the Batch API.
- A batch still in progress 3 hours after submission, with at least 95% of its requests finished or none finished, is cancelled; its completed requests are collected, and the requests without a result go to the step's next pass with the same request. When none had finished, the model's batch queue is not processing, so for a model with Flex support the next pass is the completion pass in Flex, and a smaller batch takes whatever is still missing.
- In the generation of the revision loop (Phase 6), "resource unavailable" responses in Flex pause the pass for 60 seconds; the requests still without a provider result are then sent again at a lower concurrency (12 concurrent calls), for at most 8 such rounds, before a batch takes whatever is still missing (the Batch API after the main Flex pass, the smaller batch after the completion pass). A request with a provider result is never sent again.
- If a model requires organisation verification, the plan stops and notifies the author (§6).

**Dashboard delivery:** a static HTML file that opens with a double click; no Python needed on Windows.

### 2.10 Order of work and date constraint

- Phases run in order 0 → 11. Phase 3 needs Gates 1 and 2 (router selection uses the applicability labels).
- GPT-4.1 mini shuts down on 14 Jan 2027. Its runs happen in Phase 4 (pilot, dev-B) and first in Phase 7, before any other configuration. The report notes that these runs cannot be repeated after that date.

### 2.11 Project memoria (living technical document)

**Purpose.** A single document, in English, that explains every part of the project. Each part's section covers its objective, method (inputs, outputs, parameters, decisions), results, validation (gate tests and values) and limitations. It is a reference, not a diary: chronology stays in the daily log.

**Files**

| File | Content |
|---|---|
| `report/memoria/sections.yaml` | Section order, title, owning phase(s), template and data sources |
| `report/memoria/templates/NN_<part>.md.j2` | Versioned Jinja2 templates; each phase writes its own template with its code |
| `report/memoria/reference.docx` | Word style template |
| `report/memoria/built/memoria.md` | Rendered Markdown (content-hashed) |
| `report/memoria/built/sections/`, `snapshot.json`, `index.json` | Rendered sections, the log-derived values frozen at render time (gate table, usage, spend), and the phase that last rendered each section |
| `report/memoria/built/CAS_project_memoria.docx` and `.pdf` | Built documents |

**Sections and the phases that write them**

| # | Section | Created by | Updated by |
|---|---|---|---|
| 1 | Overview: problem, hypothesis, architecture diagram, configurations, how to run the project | 0 | 2, 5, 7 |
| 2 | Environment and reproducibility: wrapper, providers and roles, execution model, run modes, cache, budget guard, gates, autonomous decisions, test lock, version control | 0 | every phase |
| 3 | Data: source, cleaning, deduplication, taxonomy and query types, gold and situation labels, stress sets, nested test blocks, splits, exploratory figures | 1 | 5 (test block chosen) |
| 4 | Simulated company: profile, technical document and fact catalogue, structured layer, traceability, applicability labels | 2 | 6 (layer versions) |
| 5 | Classification: baseline, LLM classifiers, metrics, calibration, thresholds, router selection | 3 | 7 (test results) |
| 6 | Response generation: prompts and configurations, routing, pilot, measured costs | 4 | 5 (budget decision), 7 (test cost) |
| 7 | Automated evaluation: reviewer program, rubric and endpoints, deterministic checks, reviewer selection, reliability study, endpoint decision, budget and power decision | 5 | 7 (test reliability), 10 (human calibration, if any) |
| 8 | Layer revision loop: error attribution, reviser agent, iterations, stopping rule, evolution, pre-registration | 6 | — |
| 9 | Final evaluation: results per configuration, query type, situation and tag, coverage, consistency, cost, statistics, H1–H7; whole-layer comparison across the four models (pre-registered addendum) | 7 | 11 |
| 10 | Analysis and business implications: verdicts, gap closure, value classes, persistent errors, cost model, automatic sending, orchestrator, information control | 8 | — |
| 11 | Analysis dashboard: views and how to open it | 9 | — |
| 12 | Limitations and conclusions | 10 | 11 |
| A | Appendices: configuration snapshot, prompt list, gate summary table, glossary, model roles and usage | 0 | every phase (gate table), 10 (model usage) |

**How an update works.** `src/report/memoria.py` exposes `update(phase)` and `build()`, called by the CLI at the end of every phase.
- `update(phase)` renders the sections owned or updated by that phase from their templates and result files.
- `build()` assembles all sections: Word with pandoc and `reference.docx`; PDF from the Word file with LibreOffice headless (both run in the scratch directory and their outputs are copied in).
- Sections of phases not yet run appear as a short "planned" summary taken from this plan.
- Phase 0 builds the pipeline, the style template, sections 1–2 and the appendices; every later phase adds its own templates.

**Rules**
- No number is typed by hand: every value, table and figure comes from a result file through a placeholder.
- Interpretive sentences come from rules in the templates, so the text cannot contradict the data.
- LLM-written passages (the findings in section 10) pass the numeric traceability check.
- **Common gate test `test_memoria`:** the phase's sections exist, have no unresolved placeholders, reference only existing figures and tables, and their numbers equal the result files (each section re-rendered from its sources and the frozen snapshot must equal the built text); the .docx and .pdf build; the gate table includes the phase.

### 2.12 Autonomous decisions

**Scope.** Every decision on results, thresholds, specifications and technical matters that the phase rules do not settle is taken by the run itself, without waiting for the author:
- a quality result below its floor, so that a gate would be `fail`;
- a technical test still failing after its auto-fix;
- the reviewer below the reliability floors (Phase 5);
- an unforeseen condition in the data, a model or the environment (for example a model unavailable with no fallback left, a group with too few emails, a rule that cannot be applied as written);
- a stop raised by phase code for any cause other than money or credentials.

Money and credentials stay with the author (§1, item 5): keys, tokens, credit, top-ups, organisation verification and any increase of a budget cap. Every autonomous decision stays within the caps, and the budget guard remains in force.

**Procedure**
1. **Diagnose** the cause from the measured values, the state file and the logs: a code defect, a property of the data or the models, or a rule that is too strict for this data.
2. **List the options,** considered in this order:
   - (a) fix the code defect, always first when the cause is a defect;
   - (b) one more bounded repair within the phase's design (for example one more prompt version tuned on dev-A), at most two extra attempts;
   - (c) accept the result as `degraded`: the floor in `configs/experiments.yaml` is set to the measured value (rounded down to two decimals) and the limitation is stated;
   - (d) adapt the specification (an alternative method or metric, or a reduced scope such as a configuration, a tag or a secondary analysis left out) when keeping the result as it is would make a later phase invalid.
3. **Choose** by these criteria, in order: the validity of the comparison and of the hypothesis tests; the deadline (end of December 2026) and the GPT-4.1 shutdown; spending within the caps; the smallest change.
4. **Apply** the choice through code and configuration, never by editing a result file by hand. The step that computed the result and every later step of the phase whose outputs depend on it are reset to `pending` in the state file, so that every stored output agrees with the new configuration, and the phase continues in the same run. A gate that is `degraded` through a decision records the decision ID.
5. **Record** each decision in `results/logs/decisions.jsonl` (ID, time, phase, step, trigger with the measured values, options considered, choice, reason, files changed, steps reset). `docs/decisions.md` lists it with the decisions taken by rule; the daily log entry has it under "Decisions taken by the run"; the memoria section of the phase states it as a limitation or a deviation; and the next notification lists it. The author can reverse a decision with an instruction at any time; a decision is never waited for.

**Reviewer below the floors (Phase 5).** By default, the candidate with the best blocking metrics becomes the primary reviewer with `reviewer_status: degraded`; the floors are set to its measured values and the missed floors are recorded; the report states the reviewer's reliability as a main limitation and presents the judge-independent results next to every confirmatory result.

**Integrity rules** (never changed by an autonomous decision)
- The test-set lock (§2.7): no decision uses test data, and every threshold or rule is set on development data.
- After `analysis_plan.yaml` is written (Phase 6), its pre-registered elements are not changed; a change that cannot be avoided is recorded as a deviation from the analysis plan and reported as such.
- The validity conditions: the same technical document for every configuration; the structured layer adds no facts; the reviewer never sees the layer, the tags, the situations, the configuration or the model; GPT models only under test, Claude models only for evaluation and utility tasks.
- A used prompt version is never edited; a new version is created.
- No result is obtained by repeating calls or re-drawing samples until it passes. A floor is lowered at most once per gate test, to the measured value, and only with the limitation stated.
- The budget caps and the budget guard.

**Phase code.** Phase code encodes technical decision points as rules (a `degraded` status with a stated limitation, or a fallback) and raises a stop only for money and credentials. A stop raised by the code of an earlier phase for any other cause is handled as a decision point of this section.

---

## 3. Phase plans

See `action-plan-phases.md` (Phases 0–5), `action-plan-phases-2.md` (Phases 6–10) and `action-plan-phases-3.md` (Phase 11). Each phase lists: **Objective · Entry requirements · Steps · Considerations · Success criteria · Outputs · Validation tests and exit gate · Auto-fix**.

---

## 4. Phase chain (outputs = next requirements)

| Phase | Key outputs | Required by |
|---|---|---|
| 0 Setup | environment, configs, `llm.py`, runner, file handling, guards, git, resolved models, account limits, caching probe, memoria pipeline | 1–10 |
| 1 Data | taxonomy (with codes and query types), gold tags, situation labels, stress sets, pool / dev (A/B) / test pool in nested blocks (locked), manifest, exploratory analysis | 2, 3, 4, 7 |
| 2 Company knowledge | profile, technical document + fact catalogue (frozen), layer v1, layer index, applicability labels on dev, changelog | 3, 4, 5, 6 |
| 3 Classification | dev predictions (four LLMs + baseline), thresholds (dev-A), router per model, frozen classifier prompt | 4, 7, 8 |
| 4 Generation | frozen generator prompts, pilot report, dev responses (dev and dev-B calibration runs) | 5, 6, 7 |
| 5 Evaluation | frozen reviewer, rubric and checks, reliability report, dev reviews, primary endpoint, budget and power decision | 6, 7, 10 |
| 6 Revision loop | layer versions, final layer, evolution data, analysis plan | 7, 9, 10 |
| 7 Test evaluation | test results, consistency, metrics, statistics, `results.sqlite` with every input | 8, 9, 10 |
| 8 Analysis | verdicts, gap closure, value classes, cost model, automatic sending, diagrams, findings | 9, 10 |
| 9 Dashboard | static HTML, Streamlit app, figures | 10 |
| 10 Report and presentation | report (.docx/.pdf), final memoria, presentation deck, speaker notes, question bank, demo script, reproducibility package | 11 |
| 11 Whole-layer comparison | pilot of the new configurations, budget projection, pre-registered addendum, test results of F-4.1m, F-5.4m and F-6S (and the secondary configurations), addendum family, `p11_*` tables, rebuilt exploratory analysis, dashboard, report, memoria, 10-slide presentation and package | — |

---

## 5. Main risks and mitigations

| Risk | Mitigation |
|---|---|
| Modern models with the document are already very good, leaving little room for differences | Primary endpoint chosen on dev; strict top anchors in the rubric; situation and query-type quotas; stress sets; test size from a power target; convention compliance reported |
| H1 passes simply because model power does not matter on this task | Model-power-gap condition in the H1 verdict; gap-closure ratio |
| The strong baseline is seen as handicapped | GPT-6 Sol at default effort; grounding sentence shared by all configurations |
| The automated reviewer is unreliable or biased | Reliability targets and floors; perturbation test with six defect types; self-consistency with real repetitions; cross-judge; length and structure bias checks; judge-independent checks with a robustness label; optional human calibration |
| Long runs are interrupted | Resumable steps, time-boxed `run`, batches polled and never re-submitted |
| A result or technical problem that no rule covers would hold the project | Autonomous decisions (§2.12) within the integrity rules and the budget caps; each decision recorded, stated in the memoria, listed in the notifications and reversible by the author |
| Shell calls are limited to 180 seconds and background processes end with their call | Every job split into time-boxed resumable calls; environment rebuilt offline from the wheelhouse in about 30 seconds |
| Files cannot be deleted in the connected folder | Code that never deletes; tools run in a scratch directory; the git database lives in the VM and travels as a bundle; obsolete files are moved into `_to_delete/` |
| A secret reaches the git history | Token passed at run time by a credential helper; `.env` ignored; secret scan of staged files and of the commits before every push |
| Account limits slow down large prompts | Limits read in Phase 0; batch chunking with halving; Flex → Batch fallback |
| A model is unavailable or retired | Fallbacks with distinct-model resolution; GPT-4.1 runs first; substitutions logged |
| The layer brings in facts the document lacks | Traceability test on every layer version |
| Too few situation emails | Situation quotas in the test blocks; stress sets reported separately |
| Costs exceed the budget | Caching probe; decision with measured costs; reduction ladders; hard guard; a top-up request as the only budget stop |
| Overfitting to development data | dev-A / dev-B; thresholds on dev-A; generality tests; test lock; pre-registration |
| Noisy synthetic labels | Classical baseline; agreement with `queue`; router chosen by routing recall; limitation reported |
| A third party cannot reproduce the results | Replay mode with the shipped cache and content hashes |
| Anthropic monthly credit used up | Per-month cap; cheapest reviewer meeting the targets; Message Batches; reduction ladder |
| Live questions in the presentation go beyond the slides | Question bank with answers traceable to the results; case explorer and static dashboard for the live demo |

---

## 6. Author actions

**Necessary**

| Action | When |
|---|---|
| OpenAI: create an API key, load the prepaid credit (no automatic recharge), write the key in `.env`; complete organisation verification if a model requires it | Before Phase 0 completes |
| Anthropic: claim the Ultra plan's monthly API credit in the Claude Console, create a key, write it in `.env` | Before Phase 0 completes |
| Keep the PC on with the Claude app open while phases run | During runs |
| Top up the OpenAI credit if, and only if, the Phase 5 budget decision asks for it (it states the exact amount) | After Phase 5 |
| Rehearse with the deck, speaker notes and question bank, and give the presentation | After Phase 10 |

**Recommended**

| Action | When |
|---|---|
| Create a private GitHub repository and a fine-grained access token limited to it, and write `GITHUB_REPO` and `GITHUB_TOKEN` in `.env` | Before the first push |
| Tell the CAS supervisor about the two methodological choices that differ from the proposal: an automated reviewer in place of manual human evaluation, and the company document given to the main baseline (D0-6L keeps the proposal's comparison as a reference) | Before Phase 7 |

**Optional (never waited for)**

| Action | When |
|---|---|
| Empty `_to_delete/` when a notification says that it holds files | Any time |
| Read the autonomous decisions listed in the notifications, and reverse any of them with an instruction | Any time |
| Rate the blind calibration sample (40–60 responses, Excel form, about 1 hour) | After Phase 5, before Phase 10 |
| Confirm or change the cost-model assumptions | Before Phase 8 |
| Add the CAS project guide (structure, length or presentation format) to the project | Any time before Phase 10 |
