# CAS Final Project — Daily Log

**Project:** Generative AI Architecture for Classifying and Responding to Business Emails
**Programme:** CAS in Artificial Intelligence (Lugano)
**Author:** Jorge de Santiago

This log records, day by day, the work done, progress made and key points. It is the raw material for the final report.

---

## Project summary (reference)

- **Hypothesis:** The usefulness and efficiency of a business AI solution do not depend only on model power. An architecture with specific knowledge, classification and human review can give more consistent responses and a better quality/cost balance.
- **Prototype:** Processes English business emails from a public support dataset (Tobi-Bueck/customer-support-tickets), assigns multiple thematic tags and situation labels per message, and drafts responses with GPT models for a simulated company.
- **Comparison:** every configuration receives the same technical document of the company. The document-only baseline (D) is compared with the architecture (A: classification + routed structured response layer) and with the whole layer without classification (F), across three small GPT models; GPT-6 Sol with the document only is the strong comparator; a configuration without company knowledge (D0-6L) keeps the proposal's original comparison as a reference.
- **Components:** data preparation · technical document and structured response layer · classification of topics and situations · response generation · automated evaluation (a Claude reviewer program and deterministic checks, in place of manual human review) · layer revision loop · analysis · dashboard · report, memoria and presentation.
- **Evaluation:** dev-A / dev-B for revisions and measurement; locked test set in nested blocks; primary endpoint and test size chosen on dev data by pre-written rules; pre-registered hypotheses H1–H7 with Holm correction; judge-independent checks; cost per acceptable response with a cost model that includes review time.
- **Assessment:** the grade is based on the live presentation, with questions from the examiners; the CAS has no rules restricting the use of AI to design, build or write the project.
- **Expected deliverables:** reproducible prototype, prepared dataset, documented knowledge base, evaluation dashboard, report and memoria, presentation deck with speaker notes, question bank and demo script.
- **Business implications (theoretical):** automatic sending when the system is confident; an orchestrator with several knowledge sources and APIs; information control based on the sender.

---

## Log

### 2026-10-20 (Tue)

**Done**
- Uploaded the final project proposal (PDF) to the project.
- Set the working language: user may write in English or Spanish; all responses and report documents are in English.
- Created this daily log.

**Progress**
- Project scope, hypothesis, objectives, components and evaluation methodology are defined in the proposal.

**Key points**
- The central idea is to compare *system architectures*, not models in isolation.
- Overfitting is controlled by keeping the test set separate from knowledge-document revisions.
- Cost will be estimated from token usage.

**Open questions / decisions pending**
- Choice of public email dataset.
- Choice of language model(s) and tooling for the prototype and dashboard.

### 2026-11-23 (Mon)

**Done**
- Connected the working session to the local development PC (Windows, "asus-tuf-pc") through the Claude desktop app.
- Granted access to the Documents folder and created the project workspace: `C:\Users\jorge\Documents\CAS Final Project`.
- Confirmed the dataset choice: **Customer Support Tickets** (`Tobi-Bueck/customer-support-tickets`, Hugging Face), previously reviewed and analysed by the author.
- Downloaded all raw files at a fixed revision (commit `ddf1c81a`) to `data/raw/customer-support-tickets/` and recorded provenance, licence, row counts and SHA-256 checksums in `SOURCE.md`.
- Wrote the **action plan** (v1.0) for the whole project: `docs/action-plan.md` on the PC and `claude/action-plan.md` in the project documents. It has 11 phases: setup, data preparation, simulated company and knowledge, classification, generation, automated evaluation, knowledge revision loop, final test evaluation, dashboard, analysis, report.
- Evening: reviewed LLM provider options and the current OpenAI model lifecycle to choose the models for the experiment.
- Late evening: wrote the **detailed, self-sufficient action plan v2.0**, which replaces v1.0. v1.0 is kept as `docs/action-plan-v1.md` on the PC. For every phase it defines entry requirements, steps, considerations, success criteria, outputs (each matching the next phase's requirements) and automated validation tests with an exit gate.

**Dataset facts**
- Synthetic helpdesk tickets with customer email (`subject`, `body`) and a support reply (`answer`); English and German; licence CC BY-NC 4.0.
- Largest version (`aa_dataset-tickets-multi-lang-5-2-50-version.csv`): 28,587 tickets, of which 16,338 in English.
- Labels: `type` (4 values), `queue` (10 departments), `priority` (3 levels) and up to 8 free-text tags per ticket (`tag_1`–`tag_8`).
- Older version (`dataset-tickets-multi-lang-4-20k.csv`): 20,000 tickets, 11,923 in English, same structure without `version`. A third file is German only and has no tags or answers.

**Key points**
- Decision: all project files and code are created and stored on the local PC, in the project workspace folder.
- Rationale for the dataset: it is the closest public match to the target scenario — real-looking business support emails with multiple tags per message and a reference answer, which supports both multi-label classification and response generation.
- Raw files are kept unmodified; cleaned and split data will go in `data/processed/` for reproducibility.
- The non-commercial licence suits academic use; it must be cited in the report.
- **Key design decision — full automation:** the author has no time for manual review, so every step is automated. The "human evaluation" from the proposal (1–5 rating, error log, corrected response) is performed by an automated LLM reviewer agent with a fixed rubric, from a different model family than the generator where possible. Its reliability will be measured (self-consistency, agreement with a second reviewer model, bias checks) and stated as a limitation in the report.
- A classical TF-IDF + logistic regression baseline is added for classification, to show the cost/benefit of using an LLM for tagging.
- The CAS project guide was not found in the project or on the PC; a standard academic report structure is used unless a guide is added.

**Decisions confirmed (evening)**
- **Deadline:** around the end of December 2026 (no exact date yet), so roughly five weeks of work remain.
- **Base file confirmed:** `aa_dataset-tickets-multi-lang-5-2-50-version.csv`, English rows only.

**Model selection — findings**
- The author prefers OpenAI GPT models over Claude for generation: Claude performs so well that it would leave little room to measure the effect of the architecture (ceiling effect). Goal: compare model generations (GPT-4, GPT-5, GPT-6).
- OpenAI model lifecycle as of November 2026:
  - Original GPT-4 was removed from the API on 23 Oct 2026.
  - GPT-4o, GPT-4o mini, GPT-4.1 and GPT-4.1 mini shut down on 14 Jan 2027: usable before the deadline, but they cannot be re-run after that date (to note as a reproducibility limitation).
  - Original GPT-5, GPT-5 mini and GPT-5 nano shut down on 11 Dec 2026, which is before the deadline, so they are excluded. Later GPT-5.x models (e.g. GPT-5.4 mini, GPT-5.5) remain active.
  - GPT-6 family: Luna (low cost), Sol (balanced), Astra (frontier).
- Access: a personal OpenAI API account with prepaid credit (API billing is separate from ChatGPT subscriptions). The company Azure (Microsoft Foundry) is an alternative only with the employer's permission.

**Action plan v2.0 — key design decisions**
- **Self-sufficient execution:** the only author input is the API keys (written by the author in `.env`). All former approvals (taxonomy, knowledge v1, budget) are replaced by automated quality gates. Each phase writes `results/gates/phaseNN.json`, and the next phase starts only if all earlier gates passed. Failed gates trigger bounded auto-fix loops; only a persistent failure notifies the author.
- **Configurations:**
  - Direct (D): GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna, GPT-6 Sol.
  - Architecture (A: same-model classification + knowledge routed by predicted tags): GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna.
  - Full knowledge (F): GPT-6 Luna.
  - Optional: A-6S.
  - The knowledge revision loop runs on GPT-6 Luna only, to save cost.
- **Pre-registered hypotheses (H1–H5):** small model + architecture vs GPT-6 Sol alone; A vs D per model; final vs v1 knowledge; routed vs full knowledge; generation effect vs architecture effect.
- **Reviewer reliability without humans:** perturbation test (known defects injected into good responses), self-consistency, correction re-scoring and cross-judge agreement. *(Reviewer model choice superseded on 2026-11-24, see below.)*
- **Overfitting controls:**
  - 20% test candidate pool held out before building the tag taxonomy;
  - dev split into dev-A (200, source of revisions) and dev-B (100, measurement only);
  - generality tests on new rules; test-set lock with an access log;
  - analysis plan written before the test is opened.
- **Knowledge document:** JSON as the source of truth with stable rule IDs (`G-NN`, `R-<TAG>-NN`), types, severities and optional regex checks; token budget ≤ 6,000 tokens.
- **Timeline:**
  - Week 1 (24–30 Nov): Phases 0–2.
  - Week 2: Phases 3–5.
  - Week 3: Phase 6.
  - Week 4: Phases 7–8.
  - Week 5 (22–31 Dec): Phases 9–10 and buffer.
  - All GPT-4.1 runs finish before 21 Dec.
- **Environment check:** from the PC's Linux shell, the OpenAI and Anthropic APIs, PyPI and Hugging Face are reachable; about 94 GB of disk space is free. The virtual environment is kept outside the project folder.

### 2026-11-24 (Tue)

**Done**
- Reviewed how OpenAI API billing works and every available way to lower the API cost.
- Updated the action plan to **v2.1 (minimum budget)**, **v2.2 (fully executable project)** and **v2.3 (project memoria)**, on the PC (`docs/action-plan.md`) and in the project documents.
  - In the project, the plan is now split in two: `claude/action-plan.md` holds the principles, conventions, budgets, memoria rules, risks and author actions; `claude/action-plan-phases.md` holds the detailed phase plans.
- Checked the PC's tools for document generation: pandoc and LibreOffice are installed in the Linux shell, so Word and PDF files can be built automatically.
- Carried out a **methodological review** of the proposal and plan v2.3: whether the design can give results that actually answer the hypothesis. Full review in `claude/plan-review.md`.
- Discussed the review with the author, who redesigned the knowledge component in two steps (a two-document split, then a technical document plus a structured response layer) and asked for a scalable sample size (see "Decisions by the author after the review").
- Wrote **action plan v2.4** with the confirmed design (see "Decisions (plan v2.4)"). The phase plans grew too long for one document, so they are now split in two: `claude/action-plan-phases.md` (Phases 0–5) and `claude/action-plan-phases-2.md` (Phases 6–10); `claude/action-plan.md` keeps the principles and conventions.

**Findings on API billing (November 2026)**
- The OpenAI API has no subscription: it is billed per token (input, cached input, output), from prepaid credit. Credits expire after one year and are non-refundable; the minimum automatic recharge is USD 5.
- A ChatGPT subscription does not fund the API.
  - Plus and Go include no API credit.
  - Since 28 Oct 2026, ChatGPT Pro (USD 100/200/500 per month) and Business seats include monthly API credits equal to their price tier; free trials do not qualify.
  - One month of Pro 100 would therefore give USD 100 of credit for USD 100, which is more than this project needs. Buying prepaid credit directly is cheaper.
- OpenAI's complimentary daily tokens for organisations that share API data are most likely not available: the data-sharing setting is not offered to organisations based in the EU, Switzerland or the UK.
- Discounts that do apply:
  - Batch API: 50% off, results within 24 h.
  - Flex processing: Batch prices with a normal request flow; beta, limited models (including GPT-6 Luna).
  - Prompt caching: up to 90% off repeated input.
- Anthropic: since 7 Oct 2026, Claude Max includes USD 100 and Ultra USD 200 of monthly API credit (claimed by linking a Claude Console organization); Pro includes none. The author has Claude Ultra.

**Decisions (plan v2.1, minimum budget)**
- Flex processing (or Batch API where Flex is not supported) is the default for all non-interactive calls.
- Prompts are ordered with the static part first, to benefit from caching.
- The reviewer is chosen by a gate, cheapest first: the first candidate that passes the blocking reliability tests becomes the primary reviewer. This applies the project's hypothesis to the evaluation too: a cheaper model is accepted when the surrounding structure makes it reliable enough.
- Corrected responses: generated for all non-acceptable dev responses, but only for a 25% sample of non-acceptable test responses.
- Reduction ladder: drop A-6S → smaller cross-judge subset → 2 knowledge iterations → test 300.

**Decisions (plan v2.2, fully executable project) — supersede the v2.1 reviewer and budget choices**
- **Everything is code and can be re-run.** No step of the project is done by hand or in a chat; every result, including taxonomy building, knowledge drafting and revision, scoring and the report, comes from a function run through the project's CLI. Aim: a complete project that shows every step from start to end, which anyone can run and check.
- **Model roles split by provider:**
  - OpenAI GPT models only for the system under test: response generation, plus the classification step inside the architecture configurations (part of the system being evaluated).
  - Anthropic Claude models, called through the API, for every evaluation and utility task: reviewer, secondary reviewer, taxonomy grouping, knowledge drafting and revision, perturbation generation, findings and report drafting. Covered by the Ultra plan's monthly API credit.
- **Reviewer:** selected by gate among `claude-haiku-5-5` → `claude-sonnet-5-5` → `claude-opus-5-5`; secondary reviewer `claude-opus-5-5`. Because no GPT model judges GPT output, there is no self-preference bias.
- **Two run modes:** `live` (calls the APIs and caches every response) and `replay` (re-runs the whole pipeline offline from the shipped cache and must reproduce every output hash). A third party can verify every number without API keys.
- The manual dataset download of 2026-11-23 becomes a script (`src/data/download.py`) with checksum verification.
- **Git history** from the first step (one permission prompt to allow file deletion, needed by git); the daily log is also copied to `docs/project-log.md` in the project folder.
- Report numbers, tables and figures are filled in by `build_report.py` from the result files, never typed by hand; references are kept in `report/references.bib` and checked automatically.
- **Budgets:** OpenAI cap USD 20 (projected USD 10–15, generation and classification only); Anthropic cap USD 150 per month, within the USD 200 monthly credit.

**Decisions (plan v2.3, project memoria)**
- **Every phase creates or updates the project memoria:** a Word (.docx) and PDF document that explains how each part of the project works (objective, method, inputs and outputs, decisions, results, validation, limitations).
  - It is organised by part, not by date: chronology stays in this log.
  - Anyone reading it should understand the whole project.
- **Twelve sections plus appendices,** each owned by the phase that creates it. Later phases update earlier sections where needed: Phase 6 updates the knowledge section with versions, and Phase 7 adds test results to the classification, generation and evaluation sections. Sections of phases not yet run appear as "planned", so the document is complete at every stage.
- **Generated by code** (`src/report/memoria.py`, `update(phase)` and `build()`, called by the CLI at the end of every phase):
  - versioned Jinja2 templates hold the explanatory text, written with each phase's code;
  - all numbers, tables and figures are filled from result files, and interpretive sentences come from rules;
  - Word is built with pandoc and a style template, PDF with LibreOffice headless.
- **Reproducibility:** the rendered Markdown is hashed in the manifests; the .docx/.pdf are checked by build success and content. A common gate test `test_memoria` is added to every phase, so a phase cannot pass with an outdated memoria.
- **Relation to the final report:** the memoria is the backbone of the final report. In Phase 10, its sections provide the technical content, and only the framing sections (abstract, introduction, related work, discussion, conclusion) are drafted separately. The final memoria is also delivered on its own as the technical documentation.

**Methodological review of the plan — key findings**
- **Overall:** the idea and the control machinery (splits, test lock, pre-registration, paired statistics, reviewer reliability study, rule-level error attribution) are solid, but as designed the central comparison does not test the hypothesis.
- **Circular baseline:** the direct configurations are judged against the company's rules without ever seeing them, so A beats D, and A-small beats D-6S, by construction. This measures access to information, not architecture versus model power.
- **Unmeasured parts of the hypothesis:** the consistency of the system's responses is not measured, and human review is replaced by an LLM reviewer that also drives the revision loop (risk of fitting the knowledge to the judge).
- **H3 partly by construction:** all test responses are judged against the final knowledge, so v1 responses are penalised for rules added later.
- **Underpowered analyses:** per-tag value classes (CI about ±25 pp at 15 emails per tag), automatic sending (a Wilson lower bound ≥ 90% per tag needs at least 35/35 acceptable) and the revision stopping rule (dev-B of 100 emails, CI about ±9 pp).
- **Routing vs caching:** with a 6,000-token knowledge document and prompt caching, the full-knowledge configuration (F) may cost as little as routed knowledge (A) while avoiding routing errors.
- **Cost:** API cost per email is negligible next to human review time; the quality–cost claim needs a cost model that includes review effort.
- **Main recommendations:**
  - add F-6S (GPT-6 Sol with the same final knowledge) as the real comparator for H1, dropping A-6S;
  - a fair direct prompt and the same output schema for all configurations;
  - two-layer scoring: knowledge-independent quality and policy compliance;
  - consistency as a new hypothesis H6;
  - H3 measured on rules shared by v1 and the final version, plus the deterministic checks;
  - a cost model with review time, a common price basis and reasoning effort fixed per configuration;
  - query types defined in advance by knowledge dependence, a non-inferiority margin for H1 and mutually exclusive value classes;
  - an optional human calibration sample of 60 responses (about 1.5 h).
- A sharper, falsifiable reformulation of the hypothesis is proposed in the review.

**Decisions by the author after the review**
- *First proposal (superseded later the same morning):* two documents, a question-and-answer knowledge base identical for every configuration and response guidelines as the component under test. The author dropped it because a shared question-and-answer document would make the answers of all models almost identical, whatever else is added.
- **Refined design: technical document vs structured response layer.** It replaces the single knowledge document of plan v2.3, and review recommendations 1 and 3 (the F-6S comparator and the two-layer scoring based on missing knowledge).
  - **Technical document (every configuration):** the company's formal documentation in Markdown, holding the technical knowledge its employees have (products, procedures, policies, contacts). It is written for people, not organised as questions and answers. Many companies give only such a document to an AI and let it look up the answer to each query. This is the baseline, and the practice the project questions: the document alone gives no response guidance and no control.
  - **Structured response layer (architecture configurations only):** question-and-answer entries ("if asked A, answer B"), response guidelines (for example, redirecting a request that belongs to another department, or staying courteous with an aggressive customer), response forms and language.
  - **Question tested:** does adding the structured layer on top of the same technical document improve response quality, and can it let a cheaper model match a stronger one?
- **Sample size:** more than 25 emails per tag. Start with a small sample to measure the real cost, then scale up as far as needed if the cost is low.

**Decisions (plan v2.4, confirmed by the author)**
- The author confirmed the design and accepted the three validity conditions. Plan v2.4 replaces v2.3 in `claude/action-plan.md`, `claude/action-plan-phases.md` and `claude/action-plan-phases-2.md`.
- **Knowledge component:**
  - **Technical document** (`technical_doc.md`): realistic company documentation organised by product and department, 10–15k tokens, generated from pool data only, frozen after Phase 2 and given whole to every configuration as a cached prefix. A fact catalogue extracted from it supports the deterministic checks.
  - **Structured response layer** (`response_layer_vN.json`): question-and-answer entries, response guidelines (global, per tag and per situation) and forms and language. Each item is either `good_practice` or `company_convention`. Only the architecture configurations receive it, and it is the only artifact the revision loop changes.
- **Validity condition 1:** the structured layer adds no facts; an automatic traceability test runs on every layer version.
- **Validity condition 2 — the reviewer:** a Claude program that judges truth only against the technical document, and also rates precision, courtesy, professionalism, completeness and handling with a general rubric written without the layer. It never sees the layer, the tags, the configuration or the dataset's reference answer. Company conventions are checked deterministically and reported separately.
- **Validity condition 3:** the document is realistic and given whole, so the document-only baseline is as strong as possible.
- **Configurations:** document-only (D: GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna, GPT-6 Sol); architecture (A: the three small models, with classification of topics and situations and the routed layer); whole layer (F: GPT-6 Luna); A-6S as an expansion item. The same base prompt and output schema for all.
- **Hypotheses H1–H7:** H1 non-inferiority of a small model with the architecture versus GPT-6 Sol with the document only (margin −5 pp), at a lower cost per acceptable response; H2 architecture vs document only; H3 layer revision; H4 routing; H5 shrinking of the gap between models; H6 consistency; H7 query types and situations (secondary).
- **Situations:** `urgent` (from priority), `other_department` (from queue), `aggressive_tone` (silver label); a stress set of rewritten emails if aggressive emails are rare.
- **Sample size:** 30% test hold-out ordered in nested blocks (≥ 25, 50, 75, 100 emails per tag); dev of 400 (dev-A 200, dev-B 200). After the pilot, an expansion ladder picks the largest affordable block, fixed before the test set is opened; a reduction ladder applies only if the base level does not fit.
- **Analysis:** cost model with review time and sensitivity, a common price basis, the break-even layer size for routing, automatic sending per query type with a combined signal, mutually exclusive value classes.
- **Deviation from the proposal:** the direct configuration now has the technical document; the report states this and its reason.
- `claude/plan-review.md` now opens with a status note listing which recommendations v2.4 adopted.

**Open questions / decisions pending**
- Author: OpenAI API key with USD 20 of prepaid credit (no automatic recharge).
- Author: claim the Ultra plan's API credit in the Claude Console and create an Anthropic API key.
- CAS project guide (optional).
- Optional: raise a budget cap after the pilot if a larger test block is wanted; rate the 60-response human calibration sample (about 1.5 h).

### 2026-11-28 (Sat)

**Done**
- Reviewed the whole action plan v2.4 (Phases 0–10) against the proposal, the earlier methodological review and this log, to check whether the work answers the premise and can give promising results for a CAS final project. Full review in `claude/plan-review-v2.4.md`.
- Checked the project folder on the PC: it contains only `data/` and `docs/`, so the Phase 0 code has not been started yet (the timeline placed Phases 0–2 in 24–30 Nov).
- Evening: reviewed every phase (0–10) for what only the author can do, problems between phases, possible improvements and risks to the whole project. Full review in `claude/phase-review-v2.4.md`.
- Night: wrote action plan v2.5, resolving every finding of both reviews. At the author's request the calendar is left out; only the GPT-4.1 shutdown constraint is kept.
- Later the same night, at the author's request, **rewrote the plan as a clean baseline** that describes the design directly, as if written from scratch: no version history, no resolution matrix and no references to the reviews (`claude/action-plan.md`, `claude/action-plan-phases.md`, `claude/action-plan-phases-2.md`). The review documents stay in the project as the record of the process.
- **Set up the automated execution** (see "Automated execution" below): API keys and GitHub settings in `.env`, a scheduled task that advances the project every two hours, and a private GitHub repository for the commits.

**Key findings (design review)**
- v2.4 tests the premise: every configuration has the same technical document and the layer adds no facts, so differences can only come from structure, classification and the review loop. The circularity of v2.3 is resolved.
- Most likely outcome: a nuanced, "partly supported" verdict. Clear gains for GPT-4.1 mini, for consistency (H6) and for procedure/policy and situation emails; small or null effects for the newest models and for the layer revision (H3); routing (A) probably no better than the whole layer (F) at this size. The strongest story is H5: the architecture reduces the dependence on model power.
- Remaining risks: ceiling effect; H1 passing without the architecture contributing; same-family judging; D-6S at minimum reasoning effort; no configuration without company knowledge; budget; schedule.

**Key findings (phase-by-phase review)**
- **Author actions:** API keys and credit (and OpenAI organisation verification if required); keeping the PC on; the presentation.
- **Three critical problems:** the response cache would serve deliberate repetitions from the cache; long batch runs do not fit one shell call; Phase 5 could stop the whole project.
- **Problems between phases:** ladder decided before the reviewer price was known; corrected-response rule; no coverage labels; layer budget without room for revisions; fact-check false positives; dashboard before the analysis; thresholds on the whole dev set; no A-6S thresholds; automatic sending only possible for A-6L.

**Decisions by the author (night)**
- **The same-family style effect is not a concern** (the structured layer is written by Claude and the responses are judged by Claude): no cross-family check with a GPT judge, and no stripping of greetings and closings before the review. The design keeps GPT models as the only systems under test and Claude as the only judge.
- **CAS rules:** there are no restrictions on using AI to design, build or write the project. The grade is based on the live presentation, with questions from the examiners, not on the written project itself. The report is therefore drafted automatically, and the presentation material becomes a main deliverable.
- **The plan is written as a clean design** without problem–solution references; code, comments, prompts and documents also describe the design directly (writing convention in §2.8 of the plan).

**Design in the current plan (main points)**
- **Execution model:** resumable steps with state files; time-boxed `run` calls that exit with done / call again / waiting for batches / failed; batches submitted once, then polled and collected.
- **File handling that never deletes** in the connected folder: outputs are new files or overwritten in place; SQLite in journal mode `PERSIST`; tools with lock or temporary files run in a scratch directory; git through `git-sync` in sessions with deletion permission, with run manifests as the primary traceability.
- **Cache** keyed with `sample_index`, so repetitions are real calls; it stores responses and request hashes.
- **Account limits and caching** read and measured in Phase 0; batch chunking with halving; Flex falls back to Batch.
- **Configurations:** D0-6L (no company knowledge, reference), D-4.1m, D-5.4m, D-6L, D-6S (GPT-6 Sol at default effort, the strong comparator), D-6S-min, A-4.1m, A-5.4m, A-6L, F-6L, and A-6S through the expansion ladder; a shared base prompt with one grounding sentence; dev-B calibration runs for D-6S, D-4.1m and A-4.1m.
- **Endpoints:** `acceptable`, `defect_free` and a quality index; the primary endpoint is chosen on dev data before the test; strict top anchors; six perturbation types; judge-independent fact, handling and privacy checks with a robustness label.
- **Reviewer selection** with targets and floors (degraded mode between them).
- **Hypotheses:** 10 confirmatory tests with Holm correction; H1 verdict with a model-power-gap condition and the gap-closure ratio; overall verdict rule; GEE clustered by ticket.
- **Sample size** decided at the end of Phase 5 from measured costs and dev-B discordance (95% CI half-width of 4 pp).
- **Knowledge and classification:** technical document section by section; fact catalogue recall ≥ 98%; layer budget scaled to the number of tags, v1 at ≤ 75%; applicability labeller; thresholds on dev-A; router per model chosen by routing recall.
- **Phases 8 and 9:** analysis before the dashboard; every input in `results.sqlite`.
- **Phase 10:** report drafted automatically; presentation deck (.pptx and PDF, about 13 slides with speaker notes), a question bank of 30–40 likely examiner questions with traceable answers, and a demo script for the static dashboard and case explorer.

**Automated execution (night)**
- **Credentials:** the author wrote the OpenAI and Anthropic API keys, the GitHub repository name and a GitHub access token in `.env` at the project root. The code runs in the Linux VM of the Claude desktop app, which does not see Windows environment variables and whose home is erased after each session, so `.env` in the project folder is how the keys reach the code: the program loads it into environment variables at start. `.env` is excluded from git and from the shareable package, and never opened, printed or logged by Claude.
- **Scheduled task "CAS Final Project: siguiente fase":** runs every two hours (at minute 8) on the author's PC, with automatic approval and access to the project folder only. Each run takes a lock, verifies the completed phases, continues the phase in progress or implements and runs the next one (at most one new phase per run), builds the memoria, appends to this log, commits and pushes, and notifies the author in Spanish only when a phase is completed, the project stops or an author action is needed. The plan's stop cases remain the only reasons to stop. It needs the PC on with the Claude app open.
- **Environment design for the runs** (to be written into the plan in Phase 0): each shell call in the VM lasts at most 180 seconds, so `run` is time-boxed to about 150 seconds per call; the virtual environment is rebuilt at the start of each run from a wheelhouse of the pinned packages kept in the project folder (`vendor/wheels/`).
- **Git:** a repository in the project folder with the author's identity (Jorge de Santiago, jorgedesan99@gmail.com); one commit per run that changes files; pushes to the author's private GitHub repository, with the token passed to git at run time from the environment and a secret scan before every push. `.gitignore` excludes `.env`, the virtual environment, the wheelhouse, the raw data and any file larger than 90 MB.

**Open questions / decisions pending**
- Recommended: tell the CAS supervisor about the methodological choices that differ from the proposal (automated evaluation; the company document given to the main baseline).
- Recommended: replace the two API keys that were shared in the chat with new ones.
- Optional: human calibration sample, cost-model assumptions, CAS guide (presentation length and format).

### 2026-11-28 (Sat) — scheduled run, 21:09 CET

**Done**
- First run of the scheduled task "CAS Final Project: siguiente fase". The four plan documents were read from the Project.
- The project folder was not connected to the run, so the run lock, the status check, Phase 0, the `docs/` copies, the memoria build and the git sync could not be done. Access to the folder was requested on the PC; the request was still waiting for approval at the end of the run (checked again after 15 minutes).
- Nothing was changed in the project folder. The `docs/project-log.md` copy is brought up to date by the next run that has access.

**Status**
- Phase reached: none completed; Phase 0 not started. No gate written.
- API spend: OpenAI USD 0; Anthropic USD 0 (no project calls yet).

**Author action**
- On the PC, approve the folder-access prompt of the Claude app for `C:\Users\jorge\Documents\CAS Final Project`. The approval applies to the current and every later run of the task. Notified on 2026-11-28 at 21:09 CET; later runs that find the same block send no further reminder today.

### 2026-11-29 (Sun) — scheduled run, 01:09 CET, continued at 11:48 CET

**Status found at the start**
- The project folder was connected. The run lock showed the previous run (started 2026-11-28, 23:10 CET) as not finished; it was older than 110 minutes, so this run took the lock.
- That run had built and completed **Phase 0** (gate `pass`, 23:38 CET), but it stopped before its save step: no log entry, no `docs/` copies, no git commit and no notification. This entry records its results.

**Phase 0 — Setup (completed by the previous run, verified by this one)**
- Environment, configuration files, LLM wrapper with cache and budget guard, resumable runner, file handling that never deletes, test-set guard, version-control module, dataset download check and memoria pipeline (sections 1, 2 and the appendices, Word and PDF).
- Roles resolved to their default models: GPT-4.1 mini (`gpt-4.1-mini-2025-04-14`), GPT-5.4 mini (`gpt-5.4-mini-2026-03-17`), GPT-6 Luna and GPT-6 Sol; Claude Sonnet 5.5 (utility), Claude Haiku 5.5 (bulk labelling, first reviewer candidate), Claude Opus 5.5 (secondary reviewer). A first model-resolution attempt reported no Anthropic model for the utility role; the automatic retry one minute later succeeded.
- Flex processing is supported by GPT-5.4 mini, GPT-6 Luna and GPT-6 Sol, not by GPT-4.1 mini (it uses the Batch API). Measured cached-token shares on a repeated 2,000-token prefix: OpenAI Flex 0.98, Anthropic Message Batches 0.99, OpenAI Batch 0.00. Account rate limits are recorded in `configs/models.yaml`.
- All 18 validation tests passed. This run rebuilt the virtual environment from the wheelhouse (88 packages, 37 s) and re-ran the Phase 0 validation in replay mode: 18/18 tests, manifest hashes unchanged.
- The `docs/` copies of the three plan documents were refreshed from the Project.

**Phase 1 — Data preparation (completed, gate `pass`)**
- Code: `src/data/prepare.py` (loading, cleaning, language filter, deduplication, hold-out, raw tag statistics), `src/data/taxonomy.py` (grouping, long-tail mapping, merge rules, quality criteria, codes), `src/data/splits.py` (dev quotas, dev-A/dev-B, nested test blocks, block weights), `src/data/eda.py` (figures), `src/phases/phase01.py` (44 resumable steps), versioned prompts, 12 validation tests and the memoria template of section 3.
- Shared execution code added for this and later phases: batch tasks submitted chunk by chunk with the chunk list saved after each submission (a time limit never causes a re-submission), followed by a retry step for failed items with a larger output cap; a minimum remaining time for long local steps (tests, memoria, gate), so that no shell call exceeds its limit; batch results cached and logged once per chunk; prompt templates compiled once per process; table outputs hashed by content; memoria files verified against the manifest of the latest phase that rebuilt them.
- **Dry run:** before any live call, the whole of Phase 1 ran end to end in a scratch copy outside the project folder with a simulated provider (every step, the tests, the memoria and the gate). It revealed two defects, fixed before the live run: the re-check of a regenerated stress rewrite could be served from the cache, and the batch call log did not create its folder.
- **Cleaning:** 28,587 rows → 16,338 English → 320 bodies under 50 characters removed (none over 4,000) → 66 rows below English probability 0.90 removed → 0 exact and 226 near-duplicates (200 clusters, cosine ≥ 0.90) removed → **15,726 clean emails**. Placeholders turned into tokens: [PHONE_NUMBER] 180, [ACCOUNT_NUMBER] 39, [NAME] 8, [EMAIL] 2.
- **Hold-out:** 4,718 emails (30%) set aside as the test candidate pool before the taxonomy; the taxonomy uses the other 11,008.
- **Raw tags:** 736 distinct; non-informative (in more than 40% of the emails): `tech support`, `it`, `performance`; 116 head tags cover 95% of the informative occurrences; 617 long-tail tags.
- **Taxonomy:** grouping attempt 1 met every criterion (attempts 2 and 3 not needed). Claude Sonnet 5.5 proposed 23 themes; the merge rule joined `payments_refunds` into `billing_invoices` (co-occurrence Jaccard 0.82) → **22 themes**. Coverage of informative tag occurrences 99.3%; 99.3% of the emails have a theme; 2.58 themes per labelled email; largest Jaccard between themes 0.38; supports from 3.1% (analytics) to 29.9% (customer feedback). Query types: technical 12 themes, general_info 7, procedure_policy 3 (billing, account access, privacy and compliance). 109 emails without a theme dropped → 15,617 labelled.
- **Situations:** `urgent` = silver label "explicit urgency" (decision by rule, high priority 39.0% > 30%): 4,002 emails (25.6%); `other_department` (Human Resources, Sales and Pre-Sales): 812; `aggressive_tone`: **0 natural emails** — the synthetic emails are uniformly polite, so this situation exists only in the stress sets, as the plan foresees.
- **Situation labelling:** 10,929 of 15,726 first answers of Claude Haiku 5.5 were valid; 4,797 were cut at the 60-token output limit (the model used the budget before answering). The retry, with sample index 1 and a 1,024-token cap, labelled all 4,797. A first retry batch submitted with the old cap was cancelled before it was collected.
- **Stress sets:** the first two rewrite/check prompt pairs conflicted. The rewrite asked for demands and threats that the check then counted as new requests (97/100 failed), and the second rewrite still implied earlier contacts (75/100 passed). `stress_rewrite_v3` writes the email as the customer's first message about the matter and is checked with `stress_check_v2`: 91 passed at the first round, 3 after one regeneration, 6 left out; 97% of the rewrites keep every request of the original (target ≥ 95%). Final sets: **55 test and 39 dev** rewrites, flagged synthetic. The earlier rounds are kept in `results/phase01/work/*_prompt_v1_round.json` and `*_prompt_v2_round.json`.
- **Splits:** pool 10,530; dev 400 (dev-A 200, dev-B 200; at least 12 emails per tag in each half and 24 in the dev set, 98 urgent and 23 other-department); locked test pool 4,687 in four nested blocks of **261, 370, 525 and 731** emails (smallest tag count 28, 50, 75, 100; block 1 has 86 urgent and 30 other-department emails; every queue within 5 points of its share). The stratifier gave dev-A 202 emails at first; the split now moves the surplus to reach exactly 200/200, which changed 5 of the 40 dev stress candidates.
- **Exploratory analysis:** 8 figures and `report/eda/eda_summary.json`; memoria section 3 rendered and the memoria rebuilt (Word and PDF).
- **Validation:** 12/12 tests passed; gate `pass`. Replay validation of Phases 0 and 1: 18/18 and 12/12, manifests unchanged.

**Spend so far:** OpenAI USD 0.0023; Anthropic USD 1.71 (situation labels, taxonomy and the stress sets, including the superseded stress rounds).

**Git:** deletion was allowed in this session; first commit `8e3028c` ("Phase 0 setup and Phase 1 data preparation (gates pass)", 171 files) pushed to the private repository `Jorgesan99/FinalProjectCAS`; the secret scan flagged nothing; `.env`, the raw data and the wheelhouse are excluded.

**Interruption:** the connection to the PC dropped at 01:38 CET, after the first batches were submitted, and was restored at 11:48 CET at the author's request; the run then continued with the PC connected.

**Next:** Phase 2 — simulated company: company profile, technical document and fact catalogue, structured response layer v1, traceability and consistency checks, applicability labels on the dev set.

### 2026-11-29 (Sun) — scheduled run, 17:09 CET

**Status found at the start**
- The run lock showed the previous run (started 15:09 CET) as not finished and older than 110 minutes, so this run took the lock.
- That run had built and completed **Phase 2** (gate `pass`, 16:35 CET) but stopped before its save step: no log entry, no git commit and no notification. This entry records its results.
- The virtual environment was rebuilt from the wheelhouse (88 packages, 36 s). The VM home had less than 2.5 GB free, so the environment and the scratch directory live in the VM's `/tmp`, as described in §2.9 of the plan.
- Replay validation of the completed phases: Phase 0 18/18, Phase 1 12/12, Phase 2 14/14 tests passed, manifests unchanged; every required output present; the test access log is empty. The `docs/` copies of the plan documents matched the Project versions.

**Phase 2 — Simulated company and knowledge (completed by the previous run, verified by this one)**
- Company: **Quillmere Digital Solutions**, technology products and IT services (software, cloud and SaaS, hardware, networking and security).
- Technical document: 15 sections, 14,742 tokens (target 10,000–15,000); every section was regenerated once under the generation rules; a relevant section for 50/50 dev-A emails (coverage 100%).
- Fact catalogue: 324 facts (321 from the model extraction, 3 from patterns); recall of the values found by pattern in the document 100% (target ≥ 98%).
- Structured response layer v1: 91 items (66 question-and-answer entries, 21 guidelines, 4 forms; 78 good practice, 13 company conventions; 27 critical, 58 major, 6 minor), 7,089 tokens, within the v1 limit of 8,175 (75% of the total budget of 10,900). Traceability: 295 factual claims checked, 0 unsupported, 0 high-confidence contradictions after the fix loops; 10 items removed; repairs accepted in 5 tag sections (feature requests, general support, infrastructure and performance, sales inquiries, security incidents).
- Applicability labels for all 439 dev and dev stress emails with `applicability_v1` (no refinement needed): repeat agreement on `has_applicable_qa` 0.96 and mean Jaccard 0.959 on 50 repeated emails (targets 0.90 and 0.75); on average 12.5 applicable items of 22.2 candidates; 89.5% of the emails have an applicable question-and-answer entry.
- The gate step first failed twice on `test_memoria`; after the memoria was rebuilt the gate passed with 14/14 tests.
- Phase 2 spend: Anthropic about USD 10.20.

**Phase 3 — Multi-label classification and router selection (started; stopped at the validation tests)**
- Code: `src/classify/` (`baseline.py`, `llm_classifier.py`, `metrics.py`, `router.py`), `src/phases/phase03.py` (103 resumable steps), prompts `classifier_v1` and `classifier_refine_v1`, 9 validation tests, the memoria template of section 5 and a `classification` block in `configs/experiments.yaml`.
- **Dry run** in a scratch copy with a simulated provider before any live call: every step, the tests and the section 5 template ran end to end. It revealed that concurrent Flex calls used the response-cache connection from worker threads (now one shared connection under a lock) and that each request re-read the configuration file (now cached). In the live run, concurrent calls were limited to the default six worker threads; they now get one thread per concurrent call. These are shared changes in `src/llm.py` and `src/io_safe.py`; the Phase 0 replay validation still passes.
- **Classical baseline:** TF-IDF with 52,652 features (word 1–2-grams and character 3–5-grams) and one logistic regression per label, trained on the 10,530 pool emails; 5-fold cross-validated micro F1 0.734 and macro F1 0.665 on the pool. `aggressive_tone` has no pool positive and is never predicted by the baseline.
- **LLM classifiers:** 8 fixed few-shot pool examples covering all 22 tags (3 urgent, 2 other-department). Every answer was valid at the first attempt (no re-ask, no baseline fallback). GPT-4.1 mini used the Batch API (temperature 0); GPT-5.4 mini, GPT-6 Luna (minimum effort) and GPT-6 Sol (default effort) used Flex. GPT-5.4 mini received no cached input tokens in Flex (about 2,200 input tokens per call, 0 cached), unlike GPT-6 Luna and GPT-6 Sol (about 2,000–2,100 cached).
- **Prompt refinement (rule on dev-A):** with v1 every model was below the baseline's dev-A macro F1 (0.702) minus 0.05 (v1: 0.461–0.489) and had tags with F1 < 0.30, so two rounds ran. `classifier_v2` clarified 7 definitions (data recovery, general support, customer feedback, analytics, infrastructure and performance, product information, account access) and added 8 contrastive pool examples; `classifier_v3` clarified 5 definitions again (data recovery, general support, product information, infrastructure and performance, business strategy) and has 16 contrastive examples. Selected by dev-A macro F1: GPT-4.1 mini v2 (0.498), GPT-5.4 mini v3 (0.486), GPT-6 Luna v3 (0.508), GPT-6 Sol v2 (0.498).
- **Dev metrics with the final thresholds (tags, natural emails):** micro F1 dev-A / dev-B — baseline 0.720 / 0.726; GPT-4.1 mini 0.514 / 0.500; GPT-5.4 mini 0.501 / 0.472; GPT-6 Luna 0.553 / 0.509; GPT-6 Sol 0.546 / 0.499. All LLM classifiers are above the sanity floor of 0.40. The baseline, trained on the same noisy labels, matches the dataset's tagging conventions much better. Situations (F1 on the dev set): `urgent` 0.79–0.86 for the LLMs and 0.81 for the baseline; `other_department` 0.07–0.17 for the LLMs and 0.37 for the baseline; `aggressive_tone` 0.99–1.00 on the stress rewrites for the LLMs. Primary tag = queue agreement 34–36% for every classifier; expected calibration error 0.08 (baseline) to 0.12.
- **Routers (rule on dev-A):** A-4.1m, A-5.4m and A-6L use the union of the LLM classifier and the baseline (routing recall 0.974–0.977, against 0.939–0.952 for the LLM alone and 0.942 for the baseline); A-6S uses its own LLM classifier (recall 0.959; the union's 0.978 is within 2 points and needs more tokens). Dev-B routing recall: 0.976, 0.972, 0.974 and 0.948.
- **Stop:** `test_determinism` is below its floor. Over 20 dev emails classified again as real calls (`sample_index = 1`), the share of identical thresholded tag sets is 0.80 (GPT-4.1 mini), 0.50 (GPT-5.4 mini), 0.70 (GPT-6 Luna) and 0.65 (GPT-6 Sol), against a target of 0.90 and a floor of 0.75. In 22 of the 27 differing pairs exactly one tag is added or dropped. The Phase 3 auto-fix rules do not cover determinism, so the gate is not written and Phase 4 cannot start; the stop is recorded in `results/state/phase03.json`. Every other Phase 3 test passed (output validity, metric code, sanity floor, thresholds on dev-A, router rule, pool examples, test lock); the memoria step and the gate have not run.
- Phase 3 spend: OpenAI USD 3.62 (GPT-4.1 mini 0.77, GPT-5.4 mini 1.06, GPT-6 Luna 0.06, GPT-6 Sol 1.74; 1,098 calls per model) and Anthropic USD 0.02 (two refinement calls).

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150).

**Author action**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction. Notified on 2026-11-29 at 18:35 CET.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-29 (Sun) — scheduled run, 19:09 CET

**Status found at the start**
- The previous run (17:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261129T180906Z-c4d5ad79`). The lock now also carries a `heartbeat`, refreshed at least every 10 minutes; another run counts as active while its heartbeat is less than 25 minutes old.
- The virtual environment was rebuilt from the wheelhouse (88 packages, 35 s).
- Replay validation of the completed phases: Phase 0 18/18, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; the test access log is empty.
- Phase 3 is still stopped at `test_determinism`: `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The author was already notified today (18:35 CET), so no reminder was sent.

**Version control: repository database outside the project folder**
- `src/gitsync.py` kept the repository in a `.git` folder inside the project folder, where git needs deletion permission for its own lock files. It now follows the design of §2.8 of the plan:
  - the repository database lives in the VM (`config.git_dir()`; in this session under the VM's `/tmp`, because the home had less than 2.5 GB free), with the project folder as its work tree;
  - each sync restores the database from `vcs/repo.bundle`, or, when there is no bundle yet, once from the project's `.git` folder, read only; the index is set to the last commit with `git read-tree HEAD`;
  - commits are built with `write-tree`, `commit-tree` and `update-ref`, so no command writes to or deletes from the work tree; when the remote head has moved ahead, it becomes a parent of the new commit;
  - the secret scan and the credential helper are unchanged; after the commit and the push, a full bundle is written in the VM and copied over `vcs/repo.bundle`;
  - `.gitignore` now also excludes `.git/`, `vcs/` and `_to_delete/`; the old `.git` folder is left as it is and never written to.
- Phase 0 tests: `test_secret_scan` also checks the new `.gitignore` entries, and the new `test_git_repository_outside` checks the design in a toy project folder (the legacy `.git` folder unchanged; only `.gitignore`, the bundle and the sync state files added; `.env` and a file holding a token value kept out of the commits; restore from the bundle in a new session; a remote head that moved ahead becomes a second parent).
- Timing check on the real folder with a scratch database: restore from the `.git` folder 12.8 s, staging 3.1 s, bundle 0.3 s (60.6 MB); the `.git` folder was not modified.
- Phase 0 replay validation re-run after the change: 19/19 tests, manifest unchanged; Phases 1 and 2 again 12/12 and 14/14.
- Plan documents updated: folder structure (`vcs/`, `_to_delete/`), version control (§2.8), the driver (runs every hour with the heartbeat lock; `git-sync` in every run) and file handling with `_to_delete/` (§2.9), memoria section 2 rendered by every phase (§2.11), risks and author actions (§5, §6), Phase 0 step 14, outputs and tests, and the Phase 10 package. Also updated: `README.md`, `configs/experiments.yaml` (`scheduler_interval_minutes: 60`), the memoria section 2 template (version control, file handling, Phase 0 tests) and `report/memoria/sections.yaml` (section 2 is re-rendered by every phase). The new section 2 text enters the memoria with the next phase's memoria step, which keeps the Phase 2 manifest hashes valid.
- The memoria was rebuilt (Word and PDF); its content is unchanged.
- Git: this run's `git-sync` is the first under the new design; it restores the database from the project's `.git` folder, commits the changes above, pushes to `Jorgesan99/FinalProjectCAS` and writes `vcs/repo.bundle`.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-29 (Sun) — scheduled run, 20:08 CET

**Status found at the start**
- The previous run (19:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261129T190843Z-bc443ac5`).
- **Environment:** the VM's disks had too little free space for a new virtual environment (about 0.8 GB free in the home and 0.37 GB in `/tmp`, against about 0.95 GB needed), because `/tmp` still holds the directories of three earlier sessions of this task, which this session cannot remove. The environment built by the previous run in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`: the same `requirements.txt` and Python 3.10.12), so this run used it read-only through the `CAS_VENV` override of `src/config.py`, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; every required output present; the test access log is empty. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism`: `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The author was already notified today (18:35 CET), so no reminder was sent.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged.
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-29 (Sun) — scheduled run, 21:09 CET

**Status found at the start**
- The previous run (20:08 CET) had finished and saved normally, so this run took the lock (`run_id` `20261129T200928Z-0b070f38`).
- **Environment:** the VM again had too little free space for a new virtual environment (about 0.67 GB free in the home and 0.37 GB in `/tmp`). The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; every required output present; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism`: `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The author was already notified today (18:35 CET), so no reminder was sent.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (the rendered Markdown matches the hash in the Phase 2 manifest).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-29 (Sun) — scheduled run, 22:09 CET

**Status found at the start**
- The previous run (21:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261129T210936Z-09af621d`).
- **Environment:** the VM again had too little free space for a new virtual environment (about 0.55 GB free in the home and 0.37 GB in `/tmp`; the free space in the home has fallen from about 0.80 GB at 20:08 CET and 0.67 GB at 21:09 CET). The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; every required output present; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism`: `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The author was already notified today (18:35 CET), so no reminder was sent.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (the rendered Markdown matches the hash in the Phase 2 manifest).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-29 (Sun) — scheduled run, 23:09 CET

**Status found at the start**
- The previous run (22:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261129T220913Z-068431a7`).
- **Environment:** the VM again had too little free space for a new virtual environment (about 0.41 GB free in the home and 0.37 GB in `/tmp`). The free space in the home keeps falling (about 0.80 GB at 20:08 CET, 0.67 GB at 21:09 CET, 0.55 GB at 22:09 CET); this session's own home holds only about 11 MB, so the space is taken by other directories on the same VM disk, outside this task's reach. The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; every required output present; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism`: `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The author was already notified today (18:35 CET), so no reminder was sent.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (the rendered Markdown matches the hash in the Phase 2 manifest).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-30 (Mon) — scheduled run, 00:09 CET

**Status found at the start**
- The previous run (23:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261129T230919Z-233bee8b`).
- **Environment:** the VM again had too little free space for a new virtual environment (about 0.28 GB free in the home and 0.37 GB in `/tmp`). The free space in the home keeps falling (about 0.80 GB at 20:08 CET, 0.67 GB at 21:09 CET, 0.55 GB at 22:09 CET, 0.41 GB at 23:09 CET); it is taken by other directories on the same VM disk, outside this task's reach. The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; every required output present; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism`: `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The reminder for the same pending action is sent at most once every 24 hours; the last notification was sent on 2026-11-29 at 18:35 CET, so none was sent in this run. The next reminder is due from 2026-11-30 at 18:35 CET if the cause remains.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (the rendered Markdown matches the hash in the Phase 2 manifest).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared, to leave room on the VM disk for later runs.

**Key point**
- A git sync needs about 125 MB of temporary space in the VM (the restored database and the new bundle). If the free space on the VM disk keeps falling at about 0.13 GB per hour, the sync and the memoria build may no longer fit within a few hours. The project folder itself is not affected, and every output already saved there stays valid.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-30 (Mon) — scheduled run, 01:09 CET

**Status found at the start**
- The previous run (00:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T000920Z-ad2992e5`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.29 GB free in the home and 0.37 GB in `/tmp`). The free space in the home is about the same as at 00:09 CET (0.28 GB), so it has stopped falling for now. The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; every required output present; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism`: `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The last notification for this pending action was sent on 2026-11-29 at 18:35 CET, so none was sent in this run; the next reminder is due from 2026-11-30 at 18:35 CET if the cause remains.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (the rendered Markdown matches the hash in the Phase 2 manifest).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared, to leave room on the VM disk for later runs.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-30 (Mon) — scheduled run, 02:09 CET

**Status found at the start**
- The previous run (01:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T010917Z-1d931eb9`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.37 GB in `/tmp`), about the same as in the two previous runs. The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; every required output present; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism`: `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The last notification for this pending action was sent on 2026-11-29 at 18:35 CET, so none was sent in this run; the next reminder is due from 2026-11-30 at 18:35 CET if the cause remains.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (the rendered Markdown matches the hash in the Phase 2 manifest).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared, to leave room on the VM disk for later runs.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-30 (Mon) — scheduled run, 03:09 CET

**Status found at the start**
- The previous run (02:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T020904Z-3b87b592`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.37 GB in `/tmp`), the same as in the three previous runs. The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; every required output present; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism`: `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The last notification for this pending action was sent on 2026-11-29 at 18:35 CET, so none was sent in this run; the next reminder is due from 2026-11-30 at 18:35 CET if the cause remains.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (the rendered Markdown matches the hash in the Phase 2 manifest).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared, to leave room on the VM disk for later runs.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-30 (Mon) — scheduled run, 04:09 CET

**Status found at the start**
- The previous run (03:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T030936Z-f78f749a`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.36 GB in `/tmp`), the same as in the four previous runs. The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; every required output present; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism`: `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The last notification for this pending action was sent on 2026-11-29 at 18:35 CET, so none was sent in this run; the next reminder is due from 2026-11-30 at 18:35 CET if the cause remains.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (the rendered Markdown matches the hash in the Phase 2 manifest).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared, to leave room on the VM disk for later runs.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-30 (Mon) — scheduled run, 05:09 CET

**Status found at the start**
- The previous run (04:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T040911Z-f8ee7f23`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.36 GB in `/tmp`), the same as in the five previous runs. The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; gates 0–2 `pass`; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism`: `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The last notification for this pending action was sent on 2026-11-29 at 18:35 CET, so none was sent in this run; the next reminder is due from 2026-11-30 at 18:35 CET if the cause remains.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (the rendered Markdown matches the hash in the Phase 2 manifest).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared, to leave room on the VM disk for later runs.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-30 (Mon) — scheduled run, 06:09 CET

**Status found at the start**
- The previous run (05:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T050900Z-01bd27c8`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.36 GB in `/tmp`), the same as in the six previous runs. The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; gates 0–2 `pass`; every required output present; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism` (100 of 103 steps done): `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The last notification for this pending action was sent on 2026-11-29 at 18:35 CET, so none was sent in this run; the next reminder is due from 2026-11-30 at 18:35 CET if the cause remains.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (the rendered Markdown matches the hash in the Phase 2 manifest).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared, to leave room on the VM disk for later runs.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-30 (Mon) — scheduled run, 07:09 CET

**Status found at the start**
- The previous run (06:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T060929Z-3c9903b8`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.36 GB in `/tmp`), the same as in the seven previous runs. The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; gates 0–2 `pass`; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism` (100 of 103 steps done): `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The last notification for this pending action was sent on 2026-11-29 at 18:35 CET, so none was sent in this run; the next reminder is due from 2026-11-30 at 18:35 CET if the cause remains.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (the rendered Markdown matches the hash in the Phase 2 manifest).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared, to leave room on the VM disk for later runs.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-30 (Mon) — scheduled run, 08:09 CET

**Status found at the start**
- The previous run (07:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T070947Z-2e9b10d0`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.36 GB in `/tmp`), the same as in the eight previous runs. The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`). No code or configuration was changed.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; gates 0–2 `pass`; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- Phase 3 is still stopped at `test_determinism` (100 of 103 steps done): `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` is still 0.75, so the cause of the stop is not gone and the phase was not continued. The last notification for this pending action was sent on 2026-11-29 at 18:35 CET, so none was sent in this run; the next reminder is due from 2026-11-30 at 18:35 CET if the cause remains.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (the rendered Markdown matches the hash in the Phase 2 manifest).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the rebuilt memoria and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared, to leave room on the VM disk for later runs.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action (pending, notified on 2026-11-29 at 18:35 CET)**
- Decide how to treat classifier determinism. To accept it as a stated limitation, set `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` to 0.50 or lower: the Phase 3 gate then becomes `degraded` and the next run resets the stopped `tests` step and finishes the phase. Otherwise, give another instruction.

**Next:** Phase 3 memoria and gate once the determinism decision is taken; then Phase 4 — response generation.

### 2026-11-30 (Mon) — scheduled run, 09:09 CET

**Status found at the start**
- The previous run (08:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T080954Z-16a4a256`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.36 GB in `/tmp`). The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`).
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12 and Phase 2 14/14 tests passed, manifests unchanged; gates 0–2 `pass`; no test access recorded. The `docs/` copies of the plan documents match the Project versions.
- At the status check (09:10 CET), `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` was still 0.75, so Phase 3 stayed stopped and the run went on to its save step (memoria rebuilt with unchanged content; first `git-sync` of the run, commit `bb7a0d5`).

**Classifier determinism decision**
- At 09:12 CET, during the save step, the decision on classifier determinism was recorded in the project folder: `floor` under `gates: classifier_determinism` set from 0.75 to 0.50 in `configs/experiments.yaml`, an `author_decision` event in `results/logs/runner.jsonl` ("classifier determinism accepted as a stated limitation"), and the Phase 3 steps `determinism`, `freeze`, `summary` and `tests` reset to pending. Commit `bb7a0d5` already contains this change.
- The cause of the stop was gone, so this run re-opened its lock (same `run_id`, heartbeat refreshed) and continued Phase 3.

**Phase 3 — Multi-label classification and router selection (completed, gate `degraded`)**
- The remaining steps ran locally from the cached calls (no API call): determinism, freeze, summary, validation tests, memoria and gate.
- **Gate `degraded`:** 9/9 tests passed. Classifier determinism (identical thresholded tag sets over 20 repeated dev emails, real calls with `sample_index = 1`): GPT-4.1 mini 0.80, GPT-5.4 mini 0.50, GPT-6 Luna 0.70, GPT-6 Sol 0.65, below the target of 0.90 and at or above the floor of 0.50. It is a stated limitation of the classification step, recorded in the gate, in `docs/decisions.md` and in memoria section 5.
- **Dev metrics (whole dev set, natural emails, final thresholds):** micro F1 — baseline 0.723, GPT-4.1 mini 0.507, GPT-5.4 mini 0.486, GPT-6 Luna 0.531, GPT-6 Sol 0.522; macro F1 — baseline 0.699, GPT-4.1 mini 0.506, GPT-5.4 mini 0.495, GPT-6 Luna 0.518, GPT-6 Sol 0.517.
- **Frozen prompts and routers:** GPT-4.1 mini `classifier_v2`, GPT-5.4 mini `classifier_v3`, GPT-6 Luna `classifier_v3`, GPT-6 Sol `classifier_v2`; A-4.1m, A-5.4m and A-6L route with the union of the LLM classifier and the baseline, A-6S with its own LLM classifier. Routing recall dev-A / dev-B: A-4.1m 0.975 / 0.976, A-5.4m 0.974 / 0.972, A-6L 0.977 / 0.974, A-6S 0.959 / 0.948.
- **Memoria:** sections 2 (environment and reproducibility, now with the version-control design of §2.8), 5 (classification) and the appendices rendered; Word and PDF built.
- **Gate table of the memoria:** the appendix gate table first showed Phase 3 as `pass`, because the validation-test step recorded only pass or fail. `tests_step` in `src/phases/common.py` now takes an optional `gate_status` function, and `tests.json` records the status the gate will take when every test passes (`degraded` for a quality target missed above its floor); Phase 3 passes its determinism status. The `tests`, `memoria` and `gate` steps of Phase 3 were run again (event `repair` in `results/logs/runner.jsonl`): the table now shows Phase 3 as `degraded`, and the gate and manifest were rewritten (`p3-20261130T0816-c58f`).
- Replay validation after the phase: Phase 0 19/19, Phase 1 12/12, Phase 2 14/14 and Phase 3 9/9 tests passed, no manifest mismatch.

**Saved**
- Git: the second `git-sync` of this run commits the completed Phase 3, the code change and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared.

**Spend so far:** OpenAI USD 3.63 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No API calls in this run.

**Author action:** none pending. The author was notified that Phase 3 is complete.

**Next:** Phase 4 — response generation (generator prompts, pilot of the 11 configurations, dev runs and the dev-B calibration runs), implemented and run by the next run.

### 2026-11-30 (Mon) — author session, 09:10–09:25 CET

**Done**
- Investigated why the hourly runs had not advanced since 2026-11-29: Phase 3 was stopped at `test_determinism`, waiting for the author's decision on classifier determinism (notified on 2026-11-29 at 18:35 CET). Each run only verified Phases 0–2, rebuilt the memoria and committed, and sent no further notification.
- **Classifier determinism accepted as a stated limitation (author decision):** `floor` under `gates: classifier_determinism` in `configs/experiments.yaml` set from 0.75 to 0.50. `test_determinism` compares the status stored in `results/phase03/determinism.json` with the status recomputed from the configuration, so the steps `determinism`, `freeze`, `summary` and `tests` were also reset to pending in `results/state/phase03.json` (they are recomputed from cached calls, at no API cost), and the decision was recorded as an `author_decision` event in `results/logs/runner.jsonl`. The 09:09 run then completed Phase 3 with gate `degraded`.
- **Autonomous decisions (new execution rule, at the author's request):** the runs no longer wait for the author on results, thresholds, specifications or technical matters; they wait only for money and credentials.

**Decisions**
- The author decides only on money and credentials: API keys and the GitHub token, credit, top-ups, organisation verification, and any increase of a budget cap. A decision whose viable options all need a cap raised or spending beyond a cap is still a stop.
- Every other case that the phase rules do not settle (a result below its floor, a technical test still failing after its auto-fix, the reviewer below the reliability floors, an unforeseen condition, a stop raised by phase code for any other cause) is decided by the run under §2.12 of the plan:
  - options in order: fix a code defect; one more bounded repair within the phase's design (at most two extra attempts); accept the result as `degraded` with the floor set to the measured value and the limitation stated; adapt the specification when the result would otherwise invalidate a later phase;
  - criteria in order: validity of the comparison and the hypothesis tests; the deadline and the GPT-4.1 shutdown; spending within the caps; the smallest change;
  - applied through code and configuration, with the dependent steps reset, and recorded in `results/logs/decisions.jsonl`, the daily log ("Decisions taken by the run"), the memoria and the next notification; the author can reverse any decision with an instruction.
- **Integrity rules that no autonomous decision changes:** the test-set lock; the pre-registered analysis plan (an unavoidable change is a reported deviation); the validity conditions; frozen prompt versions; no result obtained by repeating calls or re-drawing samples until it passes (a floor is lowered at most once per gate test, to the measured value); the budget caps and the budget guard.
- Plan documents updated in the Project and in `docs/`: `action-plan.md` (§1 items 1, 3, 5 and 6; reviewer row of §2.4; driver steps 4, 5 and 7 of §2.9; new §2.12 "Autonomous decisions"; memoria section 2 scope; risks; optional author actions; date 2026-11-30) and `action-plan-phases.md` (Phase 3 determinism floor 50%; Phase 5 reviewer selection below the floors, considerations and auto-fix).
- The instructions of the scheduled task "CAS Final Project: siguiente fase" were updated to the same rules (re-signed on the PC): stop only for money and credentials, autonomous decision procedure, notifications list the decisions taken since the previous message, and the `docs/` fallback requires the plan dated 2026-11-30 or later.

**Open questions / decisions pending**
- None for the author. Next: Phase 4 — response generation, from the 10:08 CET run.

### 2026-11-30 (Mon) — scheduled run, 09:25 CET

**Status found at the start**
- The previous run (09:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T082528Z-976fe90b`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.29 GB free in the home and 0.35 GB in `/tmp`). The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`).
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12, Phase 2 14/14 and Phase 3 9/9 tests passed, manifests unchanged; gates 0–2 `pass`, gate 3 `degraded`; no test access recorded. The `docs/` copies of the plan documents match the Project versions. The same validation was repeated after the Phase 4 code was added, with the same result.

**Phase 4 — Response generation (started; waiting for one batch)**
- Code: `src/generate/generator.py` (prompt assembly per configuration, routed layer sections, output schema, technical validation of a response, generic fixes of the base prompt), `src/phases/phase04.py` (69 resumable steps), the prompts `generator_base_v1`, `generator_nodoc_v1`, `generator_doc_v1`, `generator_arch_v1` and `generator_full_v1`, 9 validation tests in `tests/phase04/`, the memoria template of section 6 (`06_generation.md.j2`), a pilot-cost column in the configuration table of section 1, and a `generation` block in `configs/experiments.yaml`.
- **Prompt structure:** the shared base prompt (company name and one-line profile, reply in English, the grounding sentence, the output fields) with identical bytes in every configuration, then the whole technical document (about 14,900 tokens), then for A the global guidelines and forms (system part) and the predicted topics and situations with the routed sections (user part, about 1,400 tokens), for F the whole layer (system part about 22,000 tokens); D0-6L receives the company profile (system part about 470 tokens). The system part is the same for every email of a configuration, so it is cached by the provider.
- **Routing:** the A configurations use the Phase 3 predictions and routers; on average 5.9–6.8 routed sections (3.4–3.7 tag sections) and 24–27 layer items per prompt; classification cost per email from USD 0.00006 (A-6L) to USD 0.0016 (A-6S).
- **Plan:** 20 natural dev-A pilot emails × 11 configurations (the first 5 per configuration in standard processing, the latency measurements); D-6L, A-6L and F-6L on all 439 dev and dev stress emails; the dev-B calibration runs D-6S, D-4.1m and A-4.1m on the 200 natural dev-B emails; 2,137 pairs in total, projected at USD 6.24.
- **Pilot:** 220/220 valid responses, all at the first answer once the language check was corrected (decision D-004-01); no template defect, so `generator_base_v1` and the four templates were frozen after one round. Cost per email (generation plus classification, at the processing mode used): D0-6L 0.00008, D-6L 0.00035, A-6L 0.00051, F-6L 0.00059, D-5.4m 0.00227, D-4.1m 0.00379, A-4.1m 0.00468, A-5.4m 0.00468, D-6S-min 0.00827, D-6S 0.00925, A-6S 0.01066 USD. Median latency of the standard calls 1.9–7.3 s. Cached share of input tokens: Flex 86%, standard 56%, Batch 0%.
- **Dev-B calibration runs (complete):** D-6S, D-4.1m and A-4.1m have 200/200 valid responses each. GPT-4.1 mini ran through the Batch API (USD 0.0032 per email for D-4.1m, 0.0044 for A-4.1m with classification). D-6S made 141 Flex calls, then met 5 consecutive "resource unavailable" responses and sent the remaining 59 requests to the Batch API, as designed (USD 0.0037 per email).
- **Dev runs with GPT-6 Luna (in progress):** 873 Flex calls, then the Flex step met 5 consecutive "resource unavailable" responses and sent the remaining 390 requests to the Batch API (submitted at 10:06 CET). At 10:39 CET the batch had 331 of 390 requests completed and 2 failed, so the phase exited with code 20 (waiting for batches). The next run collects it, re-submits any failed item, writes the responses tables, the pilot report and the summary, and runs the tests, the memoria and the gate.
- One GPT-6 Luna request was refused by OpenAI's usage-policy filter (D-6L on dev email T009229); it is recorded in `results/phase04/work/refusals.json` and the pair is a system error (decision D-004-02).

**Decisions taken by rule**
- Phase 4 gate: the share of planned pairs without a valid response after the one regeneration has a target of 0 and a floor of 2%; between them the gate is `degraded` with the limitation stated.
- Pilot technical validation: no configuration had more than 10% of first answers with a schema, empty, language or placeholder problem, so no base-prompt fix and no pilot re-run.

**Decisions taken by the run**
- **D-004-01 (language check):** one English pilot reply (D-6S-min, T008674) had a langdetect probability of English of 0.857 and was rejected by the 0.90 threshold and regenerated; every other reply scored at least 0.99994. The check now accepts a reply when English is its most probable language (`generation.english_min_prob` 0.50), which keeps the first, valid answer of that pair. The data filter of Phase 1 keeps its own 0.90 threshold.
- **D-004-02 (usage-policy refusal):** a request refused by the provider has no response. The refusal is recorded by cache key and the pair counts as a system error of that configuration, without re-sending the request; dropping the email would make the paired comparisons unequal, and re-sending it until it passes would select results.

**Technical notes**
- The Flex concurrency of the generation steps was raised from 24 to 40 concurrent calls for the GPT-6 Luna dev runs (account limit 2 M tokens per minute); it has no effect on results.
- The first upload of the GPT-4.1 mini dev-B batch file failed with a connection error at the file upload (no batch was created); the step was retried and the batch submitted.

**Spend so far:** OpenAI USD 6.74 of the USD 20 cap (Phase 4 so far USD 3.11: GPT-4.1 mini 1.52, GPT-6 Sol 1.28, GPT-6 Luna 0.20, GPT-5.4 mini 0.12); Anthropic USD 11.93 this month (cap USD 150), no Anthropic calls in this run.

**Author action:** none.

**Next:** collect the GPT-6 Luna batch and finish Phase 4 (responses tables, pilot report, tests, memoria section 6, gate); then Phase 5 — automated evaluation, endpoint and budget decisions.

### 2026-11-30 (Mon) — scheduled run, 11:09 CET

**Status found at the start**
- The previous run (09:25 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T100909Z-e1948a21`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.34 GB in `/tmp`). The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`).
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12, Phase 2 14/14 and Phase 3 9/9 tests passed, manifests unchanged; gates 0–2 `pass`, gate 3 `degraded`; no test access recorded. The `docs/` copies of the plan documents match the Project versions.

**Phase 4 — Response generation (in progress; waiting for one batch)**
- 61 of 69 steps were done. The remaining steps are the GPT-6 Luna dev batch (`dev_b0_6L`), its retry pass for failed or invalid items (`dev_b1_6L`), then `collect`, `pilot_report`, `summary`, `tests`, `memoria` and `gate`.
- The GPT-6 Luna batch (390 requests, submitted at 10:06 CET) had 381 requests completed and 2 failed at 11:11 CET, and stayed at that count until 11:40 CET (status checked about every 3 minutes). `run 4` exited with code 20 (waiting for batches); the batch is never re-submitted, only polled.
- The next run collects it, sends the failed items through the retry pass, writes the responses tables, the pilot report and the summary, and runs the tests, memoria section 6 and the gate.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (rendered Markdown `c6006f15…`, the same as after Phase 3).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits this log entry and the rebuilt memoria, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared.

**Decisions taken by the run:** none.

**Spend so far:** OpenAI USD 6.74 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No model calls in this run (batch status checks only).

**Author action:** none.

**Next:** collect the GPT-6 Luna batch and finish Phase 4; then Phase 5 — automated evaluation, endpoint and budget decisions.

### 2026-11-30 (Mon) — scheduled run, 12:09 CET

**Status found at the start**
- The previous run (11:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T110948Z-04103505`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.34 GB in `/tmp`). The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`).
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12, Phase 2 14/14 and Phase 3 9/9 tests passed, manifests unchanged; gates 0–2 `pass`, gate 3 `degraded`; no test access recorded. The `docs/` copies of the plan documents match the Project versions.

**Phase 4 — Response generation (in progress; waiting for one batch)**
- 61 of 69 steps are done. The GPT-6 Luna dev batch (`dev_b0_6L`, 390 requests, submitted at 10:06 CET) still had 381 requests completed, 2 failed and 7 in progress at 12:13 CET, the same count as since 11:11 CET. Its 24-hour completion window ends on 2026-12-01 at 10:06 CET. `run 4` exited with code 20 (waiting for batches); the batch is never re-submitted, only polled.

**Repair (code defect found during verification)**
- An OpenAI batch that ends at its completion window (`expired`) or is cancelled keeps the requests it completed, in its output file, and lists the others in its error file. `batch_status` in `src/llm.py` treated both cases as a failed batch, so `batch_collect` would have skipped the completed requests and the retry pass would have sent them again. Such a batch now counts as ended: its completed requests are collected and cached, and the requests without a result go to the retry pass (`dev_b1_6L` for the current batch) with the same request. A batch that failed without any result is still a failed chunk.
- `test_batch_chunking` (Phase 0) now also checks the status mapping (expired or cancelled with result files → ended; failed or expired without result files → failed; in progress → pending). Replay validation after the change: Phase 0 19/19, Phases 1–3 12/12, 14/14 and 9/9, manifests unchanged.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (rendered Markdown `c6006f15…`).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the repair and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared.

**Decisions taken by the run:** none.

**Spend so far:** OpenAI USD 6.74 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No model calls in this run (batch status checks only).

**Author action:** none.

**Next:** collect the GPT-6 Luna batch (when it completes, or with its completed requests if it reaches the end of its window) and finish Phase 4; then Phase 5 — automated evaluation, endpoint and budget decisions.

### 2026-11-30 (Mon) — scheduled run, 13:10 CET

**Status found at the start**
- The previous run (12:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T121022Z-a83f4e5b`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.27 GB free in the home and 0.34 GB in `/tmp`). The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`).
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12, Phase 2 14/14 and Phase 3 9/9 tests passed, manifests unchanged; gates 0–2 `pass`, gate 3 `degraded`; no test access recorded. The `docs/` copies of the plan documents match the Project versions.

**Phase 4 — Response generation (in progress; waiting for the retry batch)**
- The GPT-6 Luna dev batch (`dev_b0_6L`, 390 requests, submitted at 10:06 CET) still had 381 requests completed, 2 failed and 7 in progress at 13:12 CET, the same count since 11:11 CET, 3.1 hours after submission. Under decision D-004-03 (below), a batch whose last requests stall is cancelled: the cancellation was requested at 13:15 CET and the batch ended at 13:25 CET with 382 requests completed, 2 failed and 6 cancelled.
- **Collect:** the 382 completed responses were cached and logged (USD 0.08). The 2 failed entries are usage-policy refusals of OpenAI (F-6L on dev emails T009067 and T016516), recorded and counted as system errors under decision D-004-02; Phase 4 now has 3 refused requests, all with GPT-6 Luna. The 6 cancelled entries (F-6L, reported by the provider as "server is overloaded") have no result.
- **Retry pass** (`dev_b1_6L`): 7 requests, the 6 F-6L requests without a result (the same requests) and 1 D-6L regeneration of an invalid first answer, submitted as a new batch at 13:28 CET. At 13:56 CET none had finished, so `run 4` exited with code 20 (waiting for batches). The remaining steps are `collect`, `pilot_report`, `summary`, `tests`, `memoria` and `gate`.

**Code changes**
- **Stall rule for batches** (D-004-03): `batch_progress` and `batch_cancel` for both providers in `src/llm.py`, and a rule in `batch_poll`: a batch still in progress `llm.batch_stall_hours` (3) hours after submission with at least `llm.batch_stall_finished_share` (0.95) of its requests finished is cancelled once; its completed requests are collected and the requests without a result go to the step's retry pass with the same request. Requests are never re-sent while a batch is running. `test_batch_chunking` (Phase 0) also checks the rule (a stalled batch is cancelled once; a recent or a still-progressing batch is left running). Phase 0 replay validation after the change: 19/19, manifest unchanged; Phase 3 again 9/9.
- **Refusals in the Phase 4 summary:** a refusal returned inside a batch is recorded by cache key only, so the summary now resolves its configuration and email from the attempt chains of the responses tables; memoria section 6 lists every refusal with its configuration and email.
- **Memoria section 2:** the stall rule enters the section 2 template (`02_environment.md.j2`, after the sentence on the switch from Flex to the Batch API) right before the Phase 4 memoria step, because section 2 is re-rendered by every phase and changing the template earlier makes the Phase 3 memoria check fail. Sentence: "A batch whose last requests stall (still in progress {{ experiments.llm.batch_stall_hours }} hours after submission with at least {{ (experiments.llm.batch_stall_finished_share * 100) | round | int }}% of its requests finished) is cancelled: its completed requests are collected, and the requests without a result go to the step's retry pass with the same request."

**Decisions taken by the run**
- **D-004-03 (stalled batch):** the GPT-6 Luna dev batch kept 7 of 390 requests in progress for more than 2 hours after every other request had finished, with its 24-hour window ending on 2026-12-01 at 10:06 CET. Options: (a) encode a stall rule (cancel at 3 hours with at least 95% finished, collect the completed requests, send the rest through the retry pass with the same request); (c) wait for the end of the window. Chosen (a): both give the same responses for the completed requests and the same requests for the rest, so the comparison is unaffected, while waiting would hold Phases 5–10 for about 21 hours; the retry costs a few cents. Recorded in `results/logs/decisions.jsonl`.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (rendered Markdown `c6006f15…`). Decision D-004-03 enters memoria section 6 with the Phase 4 memoria step.
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the code changes, the decision and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared.

**Spend so far:** OpenAI USD 6.81 of the USD 20 cap (Phase 4 so far USD 3.18); Anthropic USD 11.93 this month (cap USD 150). Model calls in this run: the collected results of the cancelled batch and the 7 requests of the retry batch (billed when collected).

**Author action:** none.

**Next:** collect the retry batch and finish Phase 4 (responses tables, pilot report, summary, tests, memoria section 6 with the section 2 sentence above, gate); then Phase 5 — automated evaluation, endpoint and budget decisions.

### 2026-11-30 (Mon) — scheduled run, 14:12 CET

**Status found at the start**
- The previous run (13:10 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T131214Z-6eff3d9e`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.34 GB in `/tmp`). The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`).
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12, Phase 2 14/14 and Phase 3 9/9 tests passed, manifests unchanged; gates 0–2 `pass`, gate 3 `degraded`; no test access recorded. The `docs/` copies of the plan documents matched the Project versions. After the code changes below, Phase 0 (19/19) and Phase 3 (9/9) were validated again, manifests unchanged.

**Phase 4 — Response generation (in progress; waiting for the retry batch)**
- The GPT-6 Luna retry batch (`dev_b1_6L`, 7 requests: 6 F-6L first answers and 1 D-6L regeneration, submitted at 13:27 CET) had finished none of its requests at 14:18 and 14:27 CET. `run 4` exited with code 20 (waiting for batches).
- Under decision D-004-04 (below), the batch is cancelled once it has been in progress for 3 hours without any finished request (from 16:28 CET), and its 7 requests then go through the new completion pass in Flex. The run at about 17:08 CET is the first that can do this, unless the batch finishes earlier; that run then writes the responses tables and finishes the phase.

**Code changes (D-004-04)**
- **Stall rule** (`_cancel_if_stalled` in `src/llm.py`): a batch still in progress `llm.batch_stall_hours` (3) after submission is cancelled when none of its requests has finished, as well as when at least 95% have finished. `test_batch_chunking` (Phase 0) checks both cases and the recent or still-progressing batches that are left running.
- **Completion pass** (`src/phases/phase04.py`): after the batch passes of every run, the step `<run>_complete_<model>` sends the requests still without a provider result (a cancelled or expired batch, or a provider error) once more through Flex, for models with Flex support; each request is sent at most once, and a regeneration that a completed first answer calls for is sent too. A smaller batch pass `<run>_b2_<model>` follows for the rest (models without Flex, or Flex unavailable). A request still without a result when the responses tables are written is recorded in `results/phase04/work/no_result.json`, and its pair is a system error (`no_result`), like a usage-policy refusal. Usage-policy refusals returned by the last batch pass are absorbed before the tables are written.
- The 30 new steps of the pilot rounds and of the GPT-4.1 mini and GPT-6 Sol dev runs completed at once without any request. A check with a simulated client selected exactly the 7 requests of the retry batch (the same cache keys).
- The Phase 4 tests accept `no_result` as a system-error category; the Phase 4 gate also lists the decisions taken by the run in `docs/decisions.md`.
- **Memoria:** the section 6 template describes the stall rule, the completion pass and any pairs without a result. The section 2 sentence on the stall rule is now in the template and is rendered from the Phase 4 memoria step on (`rendered_by_phase` ≥ 4), so the stored Phase 3 rendering stays valid and no manual template change is left for the run that reaches the memoria step.
- **Plan documents** updated in the Project and in `docs/`: `action-plan.md` (§2.9, account limits: the stall rule) and `action-plan-phases.md` (Phase 4: the completion pass in the runner step, the gate status with the system-error floor, the auto-fix for refusals and requests without a result).

**Decisions taken by the run**
- **D-004-04 (requests without a provider result):** the GPT-6 Luna retry batch had finished none of its 7 requests 50 minutes after submission, after the same model's batch queue had reported "server is overloaded" for 6 of them. The stall rule covered only a batch with at least 95% of its requests finished, and a request still without a result after the last batch pass stopped the responses tables with an error. Options: (a) fix the gap: cancel a batch without progress at 3 hours, send the remaining requests once more through Flex (otherwise as a smaller batch) and record a pair that still has no result as a system error; (c) record the 7 pairs as system errors at once; (d) wait for the end of the batch's 24-hour window. Chosen (a): the same requests (same cache keys) go through the model's default processing mode, so the comparison is unaffected, while (c) would lose 6 F-6L and 1 D-6L dev pairs for a provider-side reason and (d) could hold the project for up to 24 hours and then stop. Cost: a few cents. Recorded in `results/logs/decisions.jsonl`.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (rendered Markdown `c6006f15…`).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the code changes, the decision, the plan documents and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared.

**Spend so far:** OpenAI USD 6.81 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150). No model calls in this run (batch status checks only).

**Author action:** none.

**Next:** cancel the retry batch at its stall limit (or collect it if it finishes), send its requests through the completion pass, and finish Phase 4 (responses tables, pilot report, summary, tests, memoria section 6, gate); then Phase 5 — automated evaluation, endpoint and budget decisions.

### 2026-11-30 (Mon) — scheduled run, 15:11 CET

**Status found at the start**
- The previous run (14:12 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T141128Z-b5b38483`).
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.34 GB in `/tmp`). The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`).
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12, Phase 2 14/14 and Phase 3 9/9 tests passed, manifests unchanged; gates 0–2 `pass`, gate 3 `degraded`; no test access recorded. The `docs/` copies of the plan documents match the Project versions.

**Phase 4 — Response generation (completed, gate `degraded`)**
- **Retry batch:** the GPT-6 Luna retry batch (`dev_b1_6L`, 7 requests, submitted at 13:27 CET) had finished none of its requests at 15:13 CET. The run kept its lock (heartbeat refreshed at least every 10 minutes) and polled the batch about every 8 minutes; the scheduled run due at 16:08 CET found the lock active and exited. At 16:29 CET, 3.0 hours after submission, the stall rule cancelled the batch ("stalled: 0/7 requests finished 3.0 h after submission"); it ended at 16:44 CET without any result.
- **Completion pass** (`dev_complete_6L`): the 7 requests (6 F-6L first answers and 1 D-6L regeneration, the same requests) were sent once through Flex at 16:45 CET and all 7 returned in 17–23 s (USD 0.0030). The smaller batch pass `dev_b2_6L` had nothing left to send. No pair is without a provider result, so `no_result.json` was not written.
- **Shell-call limit:** one shell call of this run was cut at its 180-second limit about 23 seconds after the completion pass had started its Flex calls (the call began with a pause before `run`). No reply had been received, cached or logged, and the step's checkpoint had not been written, so the next call sent the same 7 requests again; any reply to the interrupted sends was never received and is not used.
- **Code defect fixed:** `step_collect` in `src/phases/phase04.py` called `write_parquet` with its arguments in the wrong order (path, table), and the `collect` step failed twice with an `AttributeError`. The call now passes (table, path); the step was reset to pending (event `repair` in `results/logs/runner.jsonl`) and then wrote every responses table.
- **Gate `degraded`:** 2,137 planned pairs, 2,134 valid responses; 3 system errors, all usage-policy refusals (D-6L on T009229, F-6L on T009067 and T016516), share 0.14%, between the target of 0 and the floor of 2%. 9/9 tests passed (completeness, response validity, prompt isolation, routing, cost reconciliation, cache re-run, frozen prompts, test lock, memoria). Replay validation of Phase 4 after the gate: 9/9, no manifest mismatch.
- **Dev runs with GPT-6 Luna** (439 dev and dev stress emails each): D-6L 438 valid, USD 0.00016 per email, cached share 98.6%, 5 regenerations after a schema problem; A-6L 439 valid, USD 0.00025 per email, cached share 92.3%, 3 regenerations (2 schema, 1 truncated); F-6L 437 valid, USD 0.00022 per email, cached share 98.3%. Mean input tokens per email: D-6L 15,160, A-6L 17,070, F-6L 22,085.
- **Dev-B calibration runs** (200 natural dev-B emails each, all valid): D-6S USD 0.0037 per email (cached share 99.0%), D-4.1m USD 0.0032 and A-4.1m USD 0.0036 (Batch API, no cached input).
- **Pilot** (unchanged from the 09:25 CET entry): 220/220 valid; cached share by processing mode Flex 86%, standard 56%, Batch 0%; median latency of the standard calls 1.9–7.3 s.
- **Memoria:** sections 1 (configuration table with the pilot cost per email), 2 (with the stall rule), 6 (response generation, with the refusals and decisions D-004-01 to D-004-04) and the appendices rendered; Word and PDF built.
- Phase 4 spend: OpenAI USD 3.19; no Anthropic calls.

**Decisions taken by rule**
- Phase 4 gate `degraded`: system errors 0.14% of the planned pairs, between the target of 0 and the floor of 2%.
- Stall rule of §2.9 applied to the retry batch (no request finished 3 hours after submission), followed by the completion pass in Flex.

**Decisions taken by the run:** none in this run (D-004-01 to D-004-04 were taken by earlier runs and are listed in `docs/decisions.md` and memoria section 6).

**Saved**
- The memoria was built by the Phase 4 memoria step (Word and PDF).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the completed Phase 4, the code fix and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back. The git database and the scratch directory in the VM home are then cleared.

**Spend so far:** OpenAI USD 6.82 of the USD 20 cap; Anthropic USD 11.93 this month (cap USD 150).

**Author action:** none. The author was notified that Phase 4 is complete.

**Next:** Phase 5 — automated evaluation (reviewer program, rubric, deterministic checks, reviewer selection and reliability study, dev reviews), the primary-endpoint decision and the budget and power decision, implemented and run by the next run.

### 2026-11-30 (Mon) — scheduled run, 17:10 CET

**Status found at the start**
- The previous run (15:11 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T161038Z-658a7af9`); its heartbeat was refreshed at least every 10 minutes throughout the run.
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.33 GB in `/tmp`). The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`).
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12, Phase 2 14/14, Phase 3 9/9 and Phase 4 9/9 tests passed, manifests unchanged; gates 0–2 `pass`, gates 3 and 4 `degraded`; no test access recorded. The `docs/` copies of the plan documents matched the Project versions.

**Phase 5 — Automated evaluation, endpoint and budget decisions (completed, gate `pass`)**
- **Code:** `src/evaluate/` (`reviewer.py`: the reviewer program, schema, endpoints and rubric versions; `rule_checks.py`: deterministic checks and JIS; `reliability.py`: perturbation types, weighted kappa, status against targets and floors, bias statistics; `decisions.py`: the endpoint and the budget and power decisions as pure functions), `src/phases/phase05.py` (98 resumable steps), the prompts `reviewer_v1`, `reviewer_correct_v1`, `perturb_v1` and `check_verify_v1`, 11 validation tests in `tests/phase05/`, the memoria template of section 7 (`07_evaluation.md.j2`), a "Test block chosen" paragraph in section 3 and a "Projected costs" table in section 6 (both rendered from the Phase 5 memoria step on), and a `review` block in `configs/experiments.yaml` (reviewer output cap 4,000 tokens).
- **Reviewer program:** the reviewer receives the customer's email, the whole technical document (cached system prefix), the rubric with anchors and the reply; never the layer, tags, situations, `items_applied`, configuration, model or reference answer. Rubric: six dimensions plus overall, strict top anchors, three anchor examples, the ten error categories (hallucination, privacy and unsafe promise always critical, applied in code). Endpoints are computed in code. Independence check: no layer item ID and no 8-word sequence shared with the layer (0 shared). Every call is an Anthropic Message Batch.
- **Reviewer selection** (reliability sample: 50 dev-A responses each of D-6L, A-6L and F-6L; 60 re-reviewed with `sample_index` = 1; six perturbation types × 8 plus 20 neutral rewrites as controls, written by Claude Sonnet 5.5; up to 40 corrected responses re-reviewed):
  - Claude Haiku 5.5 with `reviewer_v1`: kappa on overall 0.478, agreement on acceptable 86.7%, perturbation detection 97.9% (47), controls stable 100%, corrections acceptable 81.0% → below the kappa floor. A refined rubric `reviewer_v2` (instructions for consistent anchoring and for corrected responses, generated from fixed text blocks, never from the layer) gave kappa 0.273 and agreement 73.3% → below the floors again.
  - **Claude Sonnet 5.5 with `reviewer_v1`: kappa 0.747, agreement 98.3%, perturbation detection 100% (47), controls 100% (20), corrections 100% (15) → every target met; primary reviewer, status `pass`.** Claude Opus 5.5 was not needed as a candidate and is the secondary reviewer.
- **Dev reviews:** all 2,134 valid pilot and dev responses reviewed (2,074 distinct requests; 0 invalid after the batch passes); every non-acceptable review came with its corrected response, so no correction call was needed. The 3 refused pairs of Phase 4 are system errors (not acceptable).
- **Cross-judge** (Claude Opus 5.5, 100 dev responses stratified by configuration): weighted kappa 0.667, agreement on acceptable 91.0%, mean difference of overall +0.02. Structure bias: mean difference −0.07 for A/F and +0.09 for D (Mann-Whitney p = 0.066, not significant). Length bias: within-configuration r = −0.046 (n = 1,797).
- **Deterministic checks:** fact checks never failed on real replies except one URL at rule v1 (a false positive); recall on the 43 injected contacts and changed facts 100% at every rule version. False positives on 60 dev replies with flagged checks (re-checked by Claude Sonnet 5.5): HC1 (department named or contact given for `other_department` emails) 18 of 20 flags were false alarms (90%) at every version, so **HC1 is left out of JIS** by rule; HC2 (service-level time for `urgent` emails) 0 of 42. Rule version v3 is used. Pass rates on dev: HC2 32.2%, conventions greeting 75.8%, closing 83.4%, length 99.1%.
- **Dev scores (natural emails, acceptable / defect-free / QI / JIS):** D-6L 90.8% / 5.8% / 4.42 / 94.1%; A-6L 89.2% / 2.8% / 4.36 / 99.7%; F-6L 85.8% / 4.8% / 4.36 / 98.2%; dev-B: D-6S 89.5% / 17.0% / 4.46 / 92.5%; A-4.1m 78.5% / 0.0% / 4.19 / 95.4%; D-4.1m 69.5% / 0.0% / 4.13 / 88.7%. Pilot (20 emails each): D0-6L 20% acceptable, D-4.1m 50%, A-4.1m 90%. Most frequent error categories over the dev runs: wrong_handling 1,304 and imprecise 1,239 (mostly minor), unprofessional 223, missing_request 83, factual_error 50, hallucination 15.
- **Endpoint decision (rule of §2.5):** D-6L has 90.75% acceptable (above 85%) and 5.75% defect-free, so the **primary endpoint is `defect_free`** (margin −5 pp); acceptable and QI are key secondary endpoints.
- **Budget and power decision (rule of §2.6):** dev-B discordance on defect_free: A-6L vs D-6S 20.0%, A-4.1m vs D-6S 17.0%, A-6L vs D-6L 8.5%, A-4.1m vs D-4.1m 0% → n* = 481. Projections from measured costs (Sonnet review USD 0.0090, Opus review USD 0.0171, applicability USD 0.0059 per email and layer): blocks 3, 2 and 1 exceed 80% of the OpenAI cap (USD 24.59, 20.05 and 16.85 against 16.00); the OpenAI reduction ladder's first step (drop D-6S-min) makes block 1 fit. **Decision: test block 1 (261 emails + 55 stress emails), configurations D0-6L, D-4.1m, D-5.4m, D-6L, D-6S, A-4.1m, A-5.4m, A-6L, F-6L; no expansion item; D-6S-min dropped.** Expected 95% half-widths: A-6L vs D-6S 5.4 pp, A-4.1m vs D-6S 5.0 pp, A-6L vs D-6L 3.5 pp. Projected totals: OpenAI USD 15.13 (limit 16.00); Anthropic USD 114.81 counted against this month (limit 120.00). Written to `configs/experiments.yaml` (`test` block) and `results/phase05/budget_decision.json`.
- **Validation:** 11/11 tests passed (review schema, endpoint logic, rubric independence with every reviewer request rebuilt from its template, check validation, reliability recomputed from the cache, cross-judge, length and structure bias, decisions recomputed from stored inputs, test lock, memoria). Replay validation of Phase 5 after the gate: 11/11, no manifest mismatch; Phases 3 and 4 again 9/9.
- Phase 5 spend: Anthropic USD 23.10 (Claude Sonnet 5.5 20.97: 2,216 reviews, 190 perturbations, 60 verifications; Claude Opus 5.5 1.71; Claude Haiku 5.5 0.41); no OpenAI calls.

**Key points**
- The judge rates almost every reply with at least one minor problem, so `acceptable` is near its ceiling for the GPT-6 models while `defect_free` separates GPT-6 Sol (17%) from the small models (0–6%). By the pre-written rule, the confirmatory tests use `defect_free`.
- Early view on dev data: the architecture lifts GPT-4.1 mini on `acceptable` (78.5% vs 69.5% on dev-B) and lifts JIS for every model (stated service-level times and conventions), but gives no gain for GPT-6 Luna on `acceptable` (89.2% vs 90.8%).

**Decisions taken by rule**
- Reviewer: Claude Sonnet 5.5 with `reviewer_v1`, the first candidate meeting every target (Haiku with `reviewer_v1` and `reviewer_v2` below the floors).
- Deterministic checks: rule version v3; HC1 left out of JIS (false-positive rate 90% after the refinements).
- Primary endpoint `defect_free`; test block 1 with D-6S-min dropped (OpenAI reduction ladder, step 1); A-6S not added.

**Decisions taken by the run:** none.

**Technical notes**
- The validity rule of a perturbation with an injected value was set, before any study metric was computed, to reject only an injected value whose typed values are all in the documentation (a changed opening time such as 08:00 to 20:00 CET keeps one documented endpoint and is a valid defect). The plan text of Phase 5 states this rule.
- Building the 2,074 review requests took over a minute because every request re-read two configuration files; the configuration is now read once per process (about 5 s). One `run` call was cut at its time limit during the submission of the review batches; the Anthropic batch list confirmed that every created batch was recorded in the state file (no duplicate submission).
- The memoria template of section 7 lacked a paragraph break between the structure-bias and length-bias paragraphs; the template was fixed and the `memoria` and `gate` steps re-run (event `repair` in `results/logs/runner.jsonl`).
- Plan document `action-plan-phases.md` (Phase 5) updated in the Project and in `docs/`: HC2 checks a first-response or resolution time of the document's priority table (the ticket's priority is not visible to the system); recall counts a new failing fact check; controls are neutral rewrites; perturbations that leave the reply unchanged or inject only documented values are regenerated once; the rule versions of the fact checks; refined rubric versions are numbered from `reviewer_v2`.

**Saved**
- The memoria was built by the Phase 5 memoria step (Word and PDF; sections 1, 2, 3, 6, 7 and the appendices rendered).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the completed Phase 5 and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back.

**Spend so far:** OpenAI USD 6.82 of the USD 20 cap; Anthropic USD 35.03 this month (cap USD 150).

**Author action:** none. The author was notified that Phase 5 is complete.

**Next:** Phase 6 — layer revision loop on dev-A with GPT-6 Luna (error attribution, reviser agent, at most 3 iterations, stopping rule on `defect_free`) and the pre-registered analysis plan, implemented and run by the next run.

### 2026-11-30 (Mon) — scheduled run, 20:09 CET

**Status found at the start**
- The previous run (17:10 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T190928Z-3eb71912`); its heartbeat was refreshed at least every 10 minutes.
- **Environment:** the VM still has too little free space for a new virtual environment (about 0.28 GB free in the home and 0.33 GB in `/tmp`). The environment built by an earlier session in `/tmp` is still present and ready, with the same environment hash (`dafe2271e8d7bd6f`), so this run used it read-only through the `CAS_VENV` override, with the scratch directory and the git database in the VM home (`CAS_SCRATCH`, `CAS_GIT_DIR`).
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12, Phase 2 14/14, Phase 3 9/9, Phase 4 9/9 and Phase 5 11/11 tests passed, manifests unchanged; gates 0–2 and 5 `pass`, gates 3 and 4 `degraded`; no test access recorded. The `docs/` copies of the plan documents matched the Project versions. After the code changes below, Phases 0, 2 and 5 were validated again (19/19, 14/14, 11/11, manifests unchanged).

**Phase 6 — Structured layer revision loop (started; waiting for one OpenAI batch)**
- **Code:** `src/knowledge/revision.py` (error units, attribution, clusters, change application and validation, version diff, stopping rule with the paired bootstrap, final-version rule), `src/phases/phase06.py` (122 resumable steps: per iteration the error analysis, the reviser with one regeneration attempt, the change checks, generation, reviews and the stopping rule; then the routing check, the evolution data, `knowledge/final.json`, the changelog, `configs/analysis_plan.yaml`, the summary, tests, memoria and gate), the prompt `reviser_v1`, 12 validation tests in `tests/phase06/`, the memoria template of section 8 (`08_revision.md.j2`), a "Layer versions" part of section 4 (rendered from the Phase 6 memoria step on), and a `revision` block in `configs/experiments.yaml`. The phase is registered in `src/phases/__init__.py`.
- **Shared change:** `knowledge/CHANGELOG.md` joins the memoria as a shared output in `src/phases/common.py` (a file that a later phase rewrites is verified against the manifest of the latest phase that wrote it), because the revision loop extends the changelog that Phase 2 started. It is written in the `final` step, just before the Phase 6 gate.
- **Performance fix:** `RV()` and `LC()` in `phase06.py` read `experiments.yaml` once per process, and the A-6L routing is read once; building the 439 generation requests went from about 48 s to 8 s.
- **Iteration 1, error analysis (dev-A, A-6L and F-6L at v1):** 724 error units (imprecise 325, wrong_handling 315, unprofessional 40, factual_error 23, missing_request 14, discourtesy 5, unsafe_promise 1, format 1). Attribution: generation 82.9%, classification 11.7%, layer 4.3%, document gap 1.1%. 119 clusters with at least 3 dev-A emails; the top 10 (all without a special situation) are wrong_handling and imprecise errors in the topics security threats, customer feedback, feature requests, bugs, service outages and documentation.
- **Reviser (Claude Sonnet 5.5, Message Batches):** 14 changes proposed (13 modifications, 1 addition); all passed the deterministic checks; the traceability check flagged one unsupported claim in each of 4 changes (FM-05 added, QA-SECTHR-04, QA-OUTAGE-03, QA-BUG-01), which were dropped; the consistency review found no high-confidence issue. The applicability labeller ran on all 439 dev emails for the 10 remaining changed items: each applies to 6–219 dev-A emails (minimum 3), so all 10 survive. **Layer v2:** 10 modified items (GL-06, GL-07, FM-03, QA-SECTHR-01, QA-BUG-04, QA-OUTAGE-01, QA-FDBK-01, QA-FDBK-04, QA-FEAT-01, QA-DOCS-01), 7,468 tokens (v1 7,089; budget 10,900). Three clusters were reported by the reviser as document gaps.
- **Generation of A-6L with v2:** Flex met 5 consecutive "resource unavailable" responses at once, so the generation step switched to the Batch API, as designed: 405 requests submitted at 20:47 CET (34 answers arrived through Flex before the switch). At 21:09 CET none had finished, so `run 6` exits with code 20 (waiting for batches). The stall rule cancels the batch if nothing has finished 3 hours after submission; the completion pass then sends the same requests through Flex.

**Plan documents** updated in the Project and in `docs/`: `action-plan-phases-2.md` (Phase 6: the attribution order, the cluster rule, the reviser prompt, the change rules including the 8-word check against the reviewer's rubric and the section limits after a dropped change, the applicability labels of a new version, the evaluation through the Phase 4 pipeline with cache reuse, the details of the stopping rule, the evolution figure, the outputs and the validation tests) and `action-plan.md` (§2.1 folder structure with `layer_index_vN.json`; §2.3 the revision settings in `experiments.yaml`).

**Decisions taken by rule**
- Four changes of the first change list were dropped by the traceability check; ten changes form layer v2 (no regeneration of the change list was needed).
- Flex → Batch switch for the A-6L generation after 5 consecutive "resource unavailable" responses.

**Decisions taken by the run:** none.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (section 8 is still shown as planned until the Phase 6 memoria step).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the Phase 6 code and the first iteration's outputs with this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back.

**Spend so far:** OpenAI USD 6.83 of the USD 20 cap; Anthropic USD 36.57 this month (cap USD 150). Phase 6 so far: OpenAI USD 0.01, Anthropic USD 1.54.

**Author action:** none.

**Next:** collect the A-6L v2 batch (or cancel it at its stall limit and complete it through Flex), review the v2 replies, apply the stopping rule, and continue the loop (at most 3 iterations); then the routing check, the final version, the analysis plan, the memoria section 8 and the gate.

### 2026-11-30 (Mon) — scheduled run, 22:09 CET

**Status found at the start**
- The previous run (20:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T210957Z-221bd3bf`); its heartbeat was refreshed at least every 10 minutes.
- **Environment:** the VM had been restarted, so `/tmp` was empty and the environment of the earlier sessions was gone. With about 0.27 GB free in the VM home and 3.3 GB in `/tmp`, `bootstrap` rebuilt the virtual environment in the per-user directory under `/tmp` from the wheelhouse, as §2.9 describes (88 packages, 40 s; environment hash `dafe2271e8d7bd6f`, unchanged). The scratch directory and the git database follow the same rule.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12, Phase 2 14/14, Phase 3 9/9, Phase 4 9/9 and Phase 5 11/11 tests passed, manifests unchanged; gates 0–2 and 5 `pass`, gates 3 and 4 `degraded`; no test access recorded. The `docs/` copies of the plan documents matched the Project versions. After the code changes below, Phases 0 and 5 were validated again (19/19 and 11/11, manifests unchanged).

**Phase 6 — Structured layer revision loop (in progress; waiting for one OpenAI batch)**
- 25 of 122 steps are done. The A-6L generation batch with layer v2 (`it1_gen_b0`, 405 requests, submitted at 20:47 CET) had finished none of its requests at 22:18 CET, 1.5 hours after submission. `run 6` exited with code 20 (waiting for batches); the batch is never re-submitted, only polled.
- Under the stall rule, the batch is cancelled once it has been in progress for 3 hours without any finished request (from 23:47 CET). Under decision D-006-01 (below), its 405 requests then go straight to the completion pass in Flex. The run at about 00:09 CET is the first that can do this, unless the batch finishes earlier; it then writes the v2 responses and submits the reviews.

**Code changes (D-006-01)**
- `_cancel_if_stalled` in `src/llm.py` records in the batch chunk how many requests had finished when the batch was cancelled (`finished_at_cancel`); `test_batch_chunking` (Phase 0) checks it.
- `src/phases/phase06.py`: the generation batch pass `it{k}_gen_b1` submits nothing when every chunk of `it{k}_gen_b0` was cancelled before any request finished and the model supports Flex. Those requests go to the completion pass `it{k}_gen_complete` in Flex (each request at most once), and the last batch pass `it{k}_gen_b2` takes whatever is still missing.
- The Phase 6 summary, the gate and `docs/decisions.md` list the decisions taken by the run; memoria section 8 lists them under the limitations.
- Memoria section 2: a sentence on the completion pass after a batch that never started, rendered from the Phase 6 memoria step on (`rendered_by_phase` ≥ 6), so the stored Phase 5 rendering stays valid.
- Plan document `action-plan.md` (§2.9, account limits) updated in the Project and in `docs/`.

**Decisions taken by the run**
- **D-006-01 (batch queue not processing):** the OpenAI batch queue for GPT-6 Luna has processed no request since the afternoon: the Phase 4 retry batch finished none of its 7 requests in 3 hours (cancelled at 16:29 CET), and `it1_gen_b0` had finished none of its 405 requests after 1.5 hours. Under the stall rule as written, the requests of a cancelled batch go to the next batch pass (`it1_gen_b1`), which would be expected to stall in the same way. Options: (a) when a generation batch is cancelled before any request finished, skip the next batch pass for a model with Flex support and send the same requests through the completion pass in Flex, with the last batch pass as the fallback; (c) keep the rule and submit a second batch of 405 requests, waiting up to 3 more hours before the completion pass. Chosen (a): the same requests (same cache keys, model and parameters) reach the model through Flex at the same price, so the comparison between layer versions is unaffected, while (c) would add about 3 hours to every revision iteration while the batch queue is not processing. The 3-hour stall limit is unchanged. Recorded in `results/logs/decisions.jsonl`.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged (rendered Markdown `ba1f2472…`; section 8 is still shown as planned until the Phase 6 memoria step).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the code changes, the decision, the plan document and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back.

**Spend so far:** OpenAI USD 6.83 of the USD 20 cap; Anthropic USD 36.57 this month (cap USD 150). Phase 6 so far: OpenAI USD 0.01, Anthropic USD 1.54. No model calls in this run (batch status checks only).

**Author action:** none.

**Next:** cancel the A-6L v2 batch at its stall limit (or collect it if it finishes), send its requests through the completion pass in Flex, review the v2 replies, apply the stopping rule and continue the loop (at most 3 iterations); then the routing check, the final version, the analysis plan, memoria section 8 and the gate.

### 2026-11-30 (Mon) — scheduled run, 23:09 CET

**Status found at the start**
- The previous run (22:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261130T220906Z-ae668291`); its heartbeat was refreshed at least every 10 minutes. The run kept the lock until about 01:40 CET; scheduled runs due in that time exit at once when they find an active lock.
- **Environment:** the VM session was new, so `bootstrap` rebuilt the virtual environment in the per-user directory under `/tmp` from the wheelhouse (88 packages, 34 s; about 0.27 GB free in the VM home and 2.3 GB in `/tmp`).
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12, Phase 2 14/14, Phase 3 9/9, Phase 4 9/9 and Phase 5 11/11 tests passed, manifests unchanged; gates 0–2 and 5 `pass`, gates 3 and 4 `degraded`; no test access recorded. The `docs/` copies of the plan documents matched the Project versions.

**Phase 6 — Structured layer revision loop (completed, gate `pass`)**
- **Iteration 1, generation of A-6L with layer v2:** the batch `it1_gen_b0` (405 requests, submitted at 20:47 CET) had finished none of its requests when the stall rule cancelled it at 23:47 CET, 3.0 hours after submission (it ended at 23:58 CET). Under D-006-01 its requests went to the completion pass in Flex: 25 valid replies arrived, then 5 consecutive "resource unavailable" responses at 40 concurrent calls ended the pass, and the first upload of the last batch pass (`it1_gen_b2`) failed with a connection error (no batch was created). Under decision D-006-02 (below), the completion pass was run again with paced Flex rounds: 389 requests (first answers and regenerations) were sent at 12 concurrent calls between 00:03 and 00:18 CET, without a single "resource unavailable" round, and the last batch pass had nothing left to send. 439/439 valid v2 replies.
- **Reviews:** Claude Sonnet 5.5 with `reviewer_v1`, one Message Batch per version (439 requests for v2, 437 for v3, about 9 minutes each); every non-acceptable review came with its corrected response.
- **Stopping rule for v2** (primary endpoint `defect_free`, natural dev emails): dev-A 1.5% → 6.5% (+5.0 pp; mean `overall` +0.08); dev-B 4.0% → 9.5% (change +5.5 pp, one-sided 90% bootstrap lower bound +2.5 pp; mean `overall` +0.115, lower bound +0.07); dev-B unsupported-claim rate 2.0% → 0.0%. **v2 accepted.** Also on dev-B: acceptable 87.0% → 93.5%, mean `overall` 3.91 → 4.02; convention compliance 99.3% → 88.0% (conventions are reported separately and are not part of the endpoints).
- **Iteration 2:** 313 error units on dev-A for A-6L at v2 (724 in iteration 1, from A-6L and F-6L at v1), attributed to generation 67.4%, classification 26.2%, layer 4.2% and document gaps 2.2%; 90 clusters. Ten changes passed every check (rule checks, traceability, consistency, at least 3 applicable dev-A emails) → **layer v3**: 3 items added (FM-05, GL-09, QA-BUG-05) and 7 modified (FM-03, GL-02, GL-URG-01, QA-DOCS-02, QA-FEAT-02, QA-OUTAGE-01, QA-SECTHR-04); 8,007 tokens (v2 7,468; v1 7,089; budget 10,900).
- **Generation of v3:** under decision D-006-03 (below), the main Flex pass started at 40 concurrent calls, met one "resource unavailable" round, paused 60 s and continued at 12 concurrent calls (00:59–01:16 CET); no batch was needed. 437 valid replies and 2 system errors on dev-A emails (one of them a usage-policy refusal).
- **Stopping rule for v3:** dev-A 6.5% → 7.5% (+1.0 pp; mean `overall` +0.02), below both acceptance thresholds (+3 pp or +0.10); dev-B 9.5% → 13.5% (lower bound +0.5 pp); dev-B unsupported-claim rate 0.0% → 0.5%, an increase. **v3 rejected**, so the loop stopped after 2 of at most 3 iterations.
- **Final version: v2** (`knowledge/final.json`), the only accepted version; H3 is testable, so the confirmatory family has 10 tests.
- **Routing check:** classification-caused errors are 26.2% of the dev-A errors of A-6L at the final version, below the 40% trigger, so the thresholds were not re-tuned and the Phase 3 routers stay.
- **Pre-registration:** `configs/analysis_plan.yaml` was written before any test access (the access log is empty): test block 1 (261 emails and 55 stress emails; n* = 481 is not affordable); configurations D0-6L, D-4.1m, D-5.4m, D-6L, D-6S, A-4.1m, A-5.4m and A-6L with layers v1 and v2, F-6L with v2; primary endpoint `defect_free` with a −5 pp margin; 10 confirmatory tests with Holm correction; the verdict rules, the GEE specifications, the definitions, the value classes, the cost model, the automatic-sending rule and the reviewer (Claude Sonnet 5.5, status `pass`).
- Evolution data `results/phase06/evolution_dev.parquet` and figure `report/figures/phase06_evolution.png`; layers v2 and v3 with their indexes, rendered Markdown and applicability labels; `knowledge/CHANGELOG.md` with every change and its error clusters.
- **Gate `pass`:** 12/12 tests (layer versions valid, no new facts, document frozen, changelog matches diff, change traceability, generality, version runs, stopping rule, routing check, pre-registration, test lock, memoria). Replay validation after the gate: Phase 6 12/12 and Phases 0–5 again, no manifest mismatch.
- **Memoria:** sections 2, 4 (layer versions), 8 (layer revision loop, with the decisions of the run under the limitations) and the appendices rendered by the Phase 6 memoria step; Word and PDF built.
- Phase 6 spend: OpenAI USD 0.22; Anthropic USD 10.98.

**Code changes**
- `gen_sync` in `src/phases/phase06.py` (D-006-02 and D-006-03): in both Flex passes of the revision loop's generation, "resource unavailable" responses pause the pass for `revision.flex_retry_pause_seconds` (60); the requests still without a provider result are then sent again at `revision.flex_retry_concurrency` (12) concurrent calls, for at most `revision.flex_retry_rounds` (8) such rounds, before a batch takes what is still missing. A request with a provider result is never sent again. The settings are in `configs/experiments.yaml`.
- Memoria section 2: a sentence on the paced Flex rounds, rendered from the Phase 6 memoria step on, so the stored Phase 5 rendering stays valid.
- **Defect fixed:** the Phase 6 memoria step failed twice because the status column of the layer-versions table in section 4 read the version of every iteration, including iteration 3, which did not run. The template (`04_knowledge.md.j2`) now reads only the iterations that ran; the memoria step was reset (event `repair` in `results/logs/runner.jsonl`) and then built.
- Plan document `action-plan.md` (§2.9, account limits) updated in the Project and in `docs/`.

**Decisions taken by rule**
- Stall rule: `it1_gen_b0` cancelled 3.0 hours after submission with no request finished; under D-006-01 its requests went to the completion pass in Flex.
- Stopping rule: v2 accepted, v3 rejected; final version v2 (best dev-B primary endpoint among accepted versions); no routing adjustment (26.2% < 40%).

**Decisions taken by the run**
- **D-006-02 (Flex at reduced concurrency in the completion pass):** Flex answered, but not at 40 concurrent calls: 25 requests of the completion pass returned valid replies before 5 consecutive "resource unavailable" responses ended it, while the GPT-6 Luna batch queue had not finished a request in about 13 hours. Options: (b) pause 60 s and send the requests still without a result again at 12 concurrent calls, for at most 8 rounds, before the last batch pass; (c) hand the 380 remaining requests to the last batch pass at once and wait up to 3 hours for the stall rule. Chosen (b): the same requests (same cache keys, model, parameters and price) reach the model, so the comparison between layer versions is unaffected, and the batch remains the fallback. Result: 389 requests answered in 15 minutes. The completion pass and the last batch pass were reset to pending.
- **D-006-03 (the same pacing in the main Flex pass):** in iteration 1 the main Flex pass switched to the Batch API after 34 replies and the batch then waited 3 hours without finishing a request. Options: (b) apply the paced rounds of D-006-02 to the main Flex pass too, before its switch to the Batch API; (c) keep the immediate switch. Chosen (b), for the same reasons; the settings of D-006-02 were renamed `revision.flex_retry_*` because they now cover both passes. Result: the v3 generation finished through Flex in 17 minutes. No step was reset.
- Both are recorded in `results/logs/decisions.jsonl`, `docs/decisions.md` and memoria section 8.

**Key points**
- Early view on dev data: with the final layer v2, GPT-6 Luna with the architecture reaches 9.5% defect-free and 93.5% acceptable on dev-B (v1: 4.0% and 87.0%), against 17.0% and 89.5% for GPT-6 Sol with the document only (D-6S, Phase 5). The confirmatory comparison is made on the test set in Phase 7.
- v3 had the higher dev-B defect-free rate (13.5%) but missed the dev-A acceptance threshold and raised the unsupported-claim rate; under the pre-written rule, dev-B is a hold-out that can only veto a version, so v2 stays final.
- The GPT-6 Luna batch queue has finished no request since about 11:00 CET, while Flex at 12 concurrent calls worked throughout the run. Phase 7 runs every configuration in Flex or Batch, so its generation needs the same pacing.

**Saved**
- The memoria was built by the Phase 6 memoria step (Word and PDF).
- Git: the first `git-sync` of this run restored the database from `vcs/repo.bundle` and committed the completed Phase 6, the code changes, the decisions, the plan document and this log entry (commit `698de84`, pushed to `Jorgesan99/FinalProjectCAS`). Its secret scan flagged three files and left them out of the commit: `results/cache/cache.sqlite`, `results/phase06/work/it2_a0_appl.json` and `results/phase06/work/it2_a0_final.json`. The match was a false positive: the OpenAI key pattern `sk-…` matched inside the ordinary phrase "ask-for-missing-information" in a reviser output; no value of a secret environment variable was found in any of the three files.
- **Repair (code defect):** the key and token patterns in `src/config.py` now require a token boundary before the prefix, so hyphenated words such as "ask-…" or "task-…" no longer match, while keys in assignments, in quotes or after a space still do; `test_secret_scan` (Phase 0) checks both cases (Phase 0 replay validation 19/19, manifest unchanged). The three entries were removed from `.gitignore`, and a second `git-sync` committed and pushed the three files with the fix and this note, then wrote the bundle back.

**Spend so far:** OpenAI USD 7.04 of the USD 20 cap; Anthropic USD 46.01 in total since the start of the project (cap USD 150 per month). This run: OpenAI USD 0.21 (864 Flex calls), Anthropic USD 9.44 (1,328 batch requests).

**Author action:** none. The author was notified that Phase 6 is complete.

**Next:** Phase 7 — final evaluation on the test set (block 1, run once; GPT-4.1 mini first), implemented and run by the next run.

### 2026-12-01 (Tue) — scheduled run, 02:09 CET

**Status found at the start**
- The previous run (23:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261201T010905Z-8086092d`); its heartbeat was refreshed at least every 10 minutes. The connection to the PC dropped once at about 03:15 CET and came back with the same VM session; the run continued under the same lock.
- **Environment:** the VM had about 0.27 GB free in the home and 1.1 GB in `/tmp`. The environment built by the previous session under `/tmp` was present and ready (environment hash `dafe2271e8d7bd6f`), so this run used it read-only through `CAS_VENV`, with the scratch directory and the git database in this session's directory under `/tmp`.
- Replay validation of the completed phases: Phase 0 19/19, Phase 1 12/12, Phase 2 14/14, Phase 3 9/9, Phase 4 9/9, Phase 5 11/11 and Phase 6 12/12 tests passed, manifests unchanged; no test access recorded. The `docs/` copies of the plan documents matched the Project versions.

**Phase 7 — Final evaluation on the test set (completed, gate `pass`)**
- **Code:** `src/phases/phase07.py` (69 resumable steps: unlock, baseline, applicability labels for v1 and v2, the classifiers and routing of the A configurations, generation chains per model with paced Flex passes, batch passes and a completion pass, responses, reviews, corrections, reliability requests, reviews and checks, metrics, classification, consistency, reliability, pre-registered statistics, `results/results.sqlite`, summary, tests, memoria, gate), 14 validation tests in `tests/phase07/`, the memoria template of section 9 (`09_final_evaluation.md.j2`) and test-set parts of sections 5 (classification), 6 (tokens and cost) and 7 (reviewer reliability), rendered from the Phase 7 memoria step on. The phase is registered in `src/phases/__init__.py`.
- Before any test call, every request builder was checked on development emails: the Phase 7 generation, classification, applicability and review requests have exactly the cache keys of the frozen Phase 2–6 requests.
- **Test set:** the guard released block 1 (261 natural emails) and the test stress set (55 emails) after gates 0–6 and the analysis plan; two reads logged in `results/logs/test_access.jsonl`; the locked-file hashes are unchanged before and after the run.
- **GPT-4.1 mini first:** its classifier (Batch API, 316/316 valid) and its 948 generations (D-4.1m, A-4.1m v1 and v2; one batch, all valid at the first answer) ran before any other test generation (`test_gpt41_first`).
- **Generation:** 12 configuration–layer runs × 316 emails and the consistency study (50 natural emails stratified by query type × situation, sample indices 1 and 2 for D-6L, A-6L v2, F-6L v2 and D-6S). GPT-6 Luna, GPT-5.4 mini and GPT-6 Sol ran in Flex; every Flex pass met "resource unavailable" responses and continued in paced rounds at 12 concurrent calls; no batch was needed after the GPT-4.1 runs. 4 requests of GPT-6 Luna were refused by OpenAI's usage-policy filter (D-6L ×2, A-6L v2, F-6L v2; system errors, counted as not acceptable); no request is without a provider result.
- **Reviews:** 4,185 reviews by Claude Sonnet 5.5 (`reviewer_v1`, Message Batches; 2 re-asked with a larger output cap), the correction calls for the 25% sample of the non-acceptable replies without an inline correction, 189 self-consistency re-reviews and 450 secondary reviews by Claude Opus 5.5.
- **Results on the natural test emails** (acceptable / defect-free / QI / JIS): D-6S 88.1% / 21.5% / 4.50 / 90.0%; F-6L 96.6% / 16.1% / 4.49 / 97.7%; A-6L v2 92.7% / 5.4% / 4.38 / 99.6% (v1 87.4% / 2.3%); D-6L 88.5% / 4.6% / 4.39 / 91.3%; A-4.1m v2 76.6% / 2.7% / 4.16 / 95.0% (v1 67.4% / 0.0%); D-4.1m 62.1% / 0.8% / 4.09 / 84.6%; A-5.4m v2 72.8% / 1.5% / 4.15 / 94.9% (v1 65.1% / 0.4%); D-5.4m 73.6% / 0.4% / 4.19 / 86.0%; D0-6L 24.5% / 0.0% / 3.73 / 85.2%.
- **Confirmatory tests** (primary endpoint `defect_free`, Holm over 10 tests):
  - H1 (A-m with the final layer vs D-6S, margin −5 pp): non-inferiority not shown for any small model (A-4.1m −18.8 pp [−24.1, −13.8]; A-5.4m −19.9 pp [−24.9, −14.6]; A-6L −16.1 pp [−21.5, −11.1]; Holm p 1.0). A model-power gap exists for all three (D-m − D-6S between −16.9 and −21.1 pp); gap closure 0.09 (4.1m), 0.05 (5.4m) and 0.05 (6L), CIs including 0.
  - H2 (A-m vs D-m): +1.9 pp (4.1m), +1.1 pp (5.4m), +0.8 pp (6L); not significant.
  - H3 (A-6L v2 vs v1): +3.1 pp [0.0, +6.1], raw p 0.096, Holm 0.87; not significant.
  - H4 (A-6L vs F-6L): −10.7 pp [−15.3, −6.1], Holm p 0.0002: the whole layer without classification is significantly better than routing on `defect_free`; judge-dependent (JIS +1.9 pp in favour of A-6L).
  - H5 (model × architecture, GEE logistic, estimable): Wald 2.50 (2 df), p 0.29; spread between the small models 4.2 pp with the document only and 3.8 pp with the architecture.
  - H6 (per-email SD of overall over three generations, A-6L vs D-6L): 0.208 vs 0.135, p 0.20; not significant.
- **Secondary results** (not confirmatory): on `acceptable` the architecture lifts GPT-4.1 mini by +14.6 pp [+8.0, +21.1] and the layer revision lifts every small model (+9.2, +7.7 and +5.4 pp); F-6L exceeds D-6S on `acceptable` (+8.4 pp [+4.2, +13.0]) and A-6L is level with it (+4.6 pp [−0.4, +9.6]); JIS is higher with the architecture for every model (+8 to +10 pp); without company knowledge (D0-6L) only 24.5% of the replies are acceptable. F-6L non-inferiority vs D-6S on `defect_free`: −5.4 pp [−11.9, +1.1], p 0.52.
- **Reliability on test:** self-consistency weighted kappa 0.78, agreement on acceptable 92.1%; secondary reviewer kappa 0.72, agreement 92.2%, mean difference +0.07; structure bias −0.07 (p 0.10); length bias r −0.01.
- **Classification on test:** micro F1 baseline 0.714, GPT-4.1 mini 0.507, GPT-5.4 mini 0.508, GPT-6 Luna 0.542; routing recall 0.969–0.975.
- **Outputs:** responses, reviews, rule checks and JIS per run under `results/phase07/test/`, metrics tables by configuration, query type, situation, tag, combination and coverage, `effects_by_group.csv`, `classification_test.json`, `consistency.json`, `reliability_test.json`, `stats.json`, `summary.json` and `results/results.sqlite` (every table that Phases 8–10 need, including the development results).
- **Validation:** 14/14 tests passed (hash check, block frozen, GPT-4.1 first, completeness, review schema, endpoint logic, rubric independence, checks recomputed, consistency real calls, statistics reproducible, cost reconciliation, SQLite integrity, plan adherence, memoria); gate `pass`. Replay validation afterwards: Phase 0 20/20 (with the new recovery test), Phases 1–6 12/12, 14/14, 9/9, 9/9, 11/11, 12/12, Phase 7 14/14; no manifest mismatch.
- Phase 7 spend: OpenAI USD 7.68 (GPT-4.1 mini 3.58, GPT-5.4 mini 2.06, GPT-6 Sol 1.68, GPT-6 Luna 0.37); Anthropic USD 55.49 (Claude Sonnet 5.5 47.72, Claude Opus 5.5 7.77).

**Decisions taken by rule**
- Analysis plan applied as pre-registered: H3 in the family (v2 accepted in Phase 6), 10 tests; H5 by GEE (no empty model × architecture cell, so no fallback was needed); corrected responses for a 25% sample of the non-acceptable replies without one.

**Decisions taken by the run**
- **D-007-01 (test-lock assertion after Phase 7):** the validation of Phases 1–6 asserted an empty test-access log, which every replay would fail once Phase 7 had read the test set, and the guard read the block from a `test` key while the analysis plan stores it under `test_set`. Chosen (a): the guard reads `test_set.block`, and the lock assertion verifies that no access precedes the pre-registration (every entry from Phase 7, later than the plan's `written` time). The guarantee is kept and every phase stays verifiable; no result changes. Plan §2.7 updated.
- **D-007-02 (interrupted cache write):** a shell call was cut at its time limit while the review results were being cached; the hot journal could not be rolled back in the project folder (SQLite deletes it afterwards). Chosen (a): roll back in scratch, empty the journal in place and copy the recovered cache over the original (`recover_hot_journal` in `src/io_safe.py`, used automatically by `sqlite_connect`; Phase 0 test `test_sqlite_hot_journal_recovery`); the finished review batches were collected again at no cost. `reviews_write` now writes run by run with a checkpoint.
- Both are in `results/logs/decisions.jsonl`, `docs/decisions.md` and memoria section 9.

**Technical notes**
- Code defects fixed during the run: `outputs()` of Phase 7 referenced an undefined constant (the gate step was run again); the first upload of two batch files failed with a connection error and was retried by the step.
- **Git:** the first `git-sync` of the run built a commit containing `results/cache/cache.sqlite` at 110 MB: the file had been committed before it passed 90 MB, so its `.gitignore` entry did not drop it, and GitHub refused the push (100 MB limit). The unpushed commit was discarded in the VM's git database (the work tree was not touched), `commit()` in `src/gitsync.py` now removes from the index every file larger than 90 MB, and the second `git-sync` committed and pushed `7d66552`. The response cache now travels in the shareable zip, as the plan foresees for files over 90 MB. Phase 0 replay validation after the change: 20/20.
- Plan documents updated in the Project and in `docs/`: `action-plan.md` (§2.7 access log; date 2026-12-01) and `action-plan-phases-2.md` (Phase 7: consistency stratification, corrected-response rule, secondary-reviewer sample, common price basis, coverage of configurations without a layer, the GEE fallback for an empty cell, the JIS analogues for H5 and H6).

**Key points**
- The pre-registered hypothesis is not supported on the primary endpoint: on `defect_free` GPT-6 Sol with the document only (21.5%) stays well ahead of every small model with the architecture (1.5–5.4%), and the architecture's gains over the document alone are small and not significant. The Phase 8 verdict rules will classify H1 as not supported for all three small models.
- The structure does matter on the other measures: higher `acceptable` rates (significant for GPT-4.1 mini), consistently higher judge-independent scores, gains from the layer revision, and the whole layer (F-6L) at 96.6% acceptable, above GPT-6 Sol. Routing by classification (A) is worse than giving the whole layer (F) on the primary endpoint.

**Saved**
- The memoria was built by the Phase 7 memoria step (Word and PDF; sections 1, 2, 5, 6, 7, 9 and the appendices rendered).
- Git: commit `7d66552` ("Phase 7: final evaluation on the test set (gate pass)") pushed to `Jorgesan99/FinalProjectCAS`; `vcs/repo.bundle` written back. The final lines of this entry reach the repository with the next run's commit.

**Spend so far:** OpenAI USD 14.72 of the USD 20 cap; Anthropic USD 101.50 in total since the start of the project, of which USD 55.49 in December (cap USD 150 per month).

**Author action:** none. The author was notified that Phase 7 is complete.

**Next:** Phase 8 — analysis and business implications (verdicts with robustness labels, gap closure, value classes, persistent errors, cost model, automatic sending, orchestrator and information-control designs, findings), implemented and run by the next run.

### 2026-12-01 (Tue) — scheduled run, 05:08 CET

**Status found at the start**
- The previous run (02:09 CET) had finished and saved normally, so this run took the lock (`run_id` `20261201T040840Z-d2824ac9`); its heartbeat was refreshed at least every 10 minutes.
- **Environment:** the VM had about 0.27 GB free in the home and 0.49 GB in `/tmp`. The environment built by an earlier session under `/tmp` was present and ready (environment hash `dafe2271e8d7bd6f`), so this run used it read-only through `CAS_VENV`, with the scratch directory and the git database in this session's directory under `/tmp`.
- Replay validation of the completed phases: Phase 0 20/20, Phase 1 12/12, Phase 2 14/14, Phase 3 9/9, Phase 4 9/9, Phase 5 11/11, Phase 6 12/12 and Phase 7 14/14 tests passed, manifests unchanged. The `docs/` copies of the plan documents matched the Project versions.

**Phase 8 — Analysis and business implications (completed, gate `pass`)**
- **Code:** `src/phases/phase08.py` (23 resumable steps: automatic sending, cost model, verdicts, knowledge levels, value classes, persistent errors, diagrams, findings input, three findings attempts with their numeric checks, findings, results.sqlite, summary, tests, memoria, gate), `src/report/numcheck.py` (numeric traceability checker, reusable in Phase 10), the prompt `findings_v1`, 12 validation tests in `tests/phase08/`, the memoria template of section 10 (`10_analysis.md.j2`) and an `analysis` block in `configs/experiments.yaml` (exchange rate, automatic-sending grid, persistent-error rule, fixed-cost categories, findings drafting). The phase is registered in `src/phases/__init__.py`.
- **Verdicts (rules of the analysis plan):** H1 not supported for GPT-4.1 mini, GPT-5.4 mini and GPT-6 Luna (non-inferiority fails after Holm; a model-power gap exists for all three, D-m − D-6S between −16.9 and −21.1 pp; gap closure 0.09, 0.05 and 0.05 with CIs including 0; only A-6L is cheaper than D-6S per acceptable response). H2-4.1m, H2-5.4m, H2-6L, H3, H5 and H6 not supported (no significant difference, robust); H4 *opposite* (the whole layer F-6L beats routing A-6L by 10.7 pp on `defect_free`, judge-dependent). **Overall verdict: not supported (robust).** Secondary: F-6L non-inferiority to D-6S not shown (−5.4 pp, p 0.52); H7 not significant (p 0.98).
- **Three levels of company knowledge (GPT-6 Luna, descriptive):** acceptable 24.5% without knowledge (D0-6L) → 88.5% with the document (D-6L) → 92.7% with the architecture (A-6L v2); `defect_free` 0.0% → 4.6% → 5.4%; JIS 85.2% → 91.3% → 99.6%. Document vs no knowledge +64.0 pp acceptable; architecture vs document +4.2 pp (not significant), JIS +8.3 pp.
- **Value classes** (effect on `defect_free`, pooled over the small models): query types — procedure/policy *not worth its cost* (+1.8 pp), technical and general information *limited*; situations — urgent *not worth its cost*, none, other department and aggressive tone (stress set) *limited*; tags (exploratory) — security incidents *benefits* (+16.1 pp [+8.0, +25.3]), 13 limited, 8 not worth their cost, none harmful.
- **Persistent errors:** `wrong_handling` (42.9–87.0% of the replies across the test runs with company knowledge) and `imprecise` (34.9–82.0%) persist across every configuration and every dev version of A-6L; their likely cause in the Phase 6 attribution is generation (331 of 415 and 383 of 496 units). No typed value failed the fact checks on test; 15 error units were attributed to the document and the reviser named 6 document gaps.
- **Cost model** (review 1 min, correction 4 min, CHF 50/h; 0.8402 CHF per USD, 30 Nov 2026): API cost is at most CHF 0.0065 per email (D-6S) against CHF 0.833 of review time, so the ranking follows the acceptable rate. Base cost per email: F-6L CHF 0.949, A-6L v2 1.076, D-6L 1.217, D-6S 1.236, … D0-6L 3.349; the ranking is the same in every sensitivity scenario. Fixed one-off API spend amortised over 1,000 emails: CHF 0.024 (D) to 0.040 (A) per email. **Break-even layer size:** at the common cached share, routing becomes cheaper than the whole layer above about 19,700 delivered layer tokens (2.6 times the final layer); with the measured cached shares (the whole layer 99.6% cached, the routed sections 46%), routing never becomes cheaper.
- **Automatic sending (A-6L):** under the pre-registered rule on `defect_free` no query type reaches the Wilson bound of 90% on dev, so nothing is sent (coverage 0%). Exploratory rule on `acceptable`: technical emails at a routing confidence ≥ 0.80 (dev Wilson bound 90.4%) — on test 55.1% of the technical emails (31.0% of all) would be sent, 98.8% of them acceptable; A-6L's cost per email would fall to CHF 0.818.
- **Designs:** orchestrator with several knowledge sources and information control based on the sender, with Graphviz diagrams (`report/figures/architecture_{system,orchestrator,information_control}.dot/.png`).
- **Findings:** Claude Sonnet 5.5 drafted seven sections from `report/analysis/findings_input.json`; the first answer of each attempt was cut at the 9,000-token output cap and the batch retry (four times the cap) returned a valid draft; every number passed the numeric check at the first draft, so no regeneration or replacement was needed. One repair before the final draft: the findings tables now name the document-gap counts explicitly (error units attributed to the document vs gaps named by the reviser), because the first draft had confused the two; the findings steps were reset and drafted again.
- **Outputs:** `report/analysis/` (`verdicts.json`, `value_classes.csv`, `persistent_errors.csv`, `cost_model_results.csv`, `auto_send.csv`, `knowledge_levels.csv`, `designs.json`, `findings_input.json`, `findings.md`, `findings.json`), `results/phase08/` and nine `p8_*` tables in `results/results.sqlite`.
- **Validation:** 12/12 tests (numbers traceable, questions answered, verdict rules, value classes exclusive, cost model, automatic sending without leak, persistent errors, diagrams, findings cached, SQLite, test lock, memoria); gate `pass`. Replay validation afterwards: Phases 0–8 all pass, no manifest mismatch.
- **Memoria:** sections 2, 10 and the appendices rendered; Word and PDF built.
- Phase 8 spend: Anthropic USD 0.30 (four findings calls); no OpenAI calls.

**Decisions taken by rule**
- Verdicts, value classes, persistent errors and automatic sending exactly as pre-registered in `configs/analysis_plan.yaml`; the automatic-sending thresholds were chosen on the 400 natural dev emails only.

**Decisions taken by the run**
- **D-008-01 (cost per acceptable response):** under the cost model every reply that is not acceptable is corrected by a person, so the cost per acceptable response is the cost per email (the API cost per acceptable reply is reported next to it); dividing by the acceptable rate would charge the correction twice, and the API cost alone would ignore the review time. No H1 verdict depends on it (the non-inferiority test fails for every small model).
- **D-008-02 (exchange rate):** the Phase 6 validation recomputes the pre-registered analysis plan from `cost_model.yaml` and failed once the exchange rate was written there; the rate (0.8402 CHF per USD, 30 Nov 2026, with its source) now lives in `experiments.yaml` (`analysis.exchange_rate`) and `cost_model.yaml` keeps its pre-registered content. Values unchanged; Phase 6 validation passes again.
- Both are in `results/logs/decisions.jsonl`, `docs/decisions.md` and memoria section 10.

**Plan documents** updated in the Project and in `docs/`: `action-plan-phases-2.md` (Phase 8: routing confidence, cost per acceptable response, exchange rate, sensitivity scenarios, fixed-cost families, break-even on both cached-share bases, persistent-error rule, exploratory automatic-sending variant, findings sections and checker, outputs and tests) and `action-plan.md` (§2.3: the analysis settings in `experiments.yaml`).

**Key points**
- The pre-registered hypothesis is not supported: on `defect_free`, GPT-6 Sol with the document only stays clearly ahead of every small model with the architecture, and the architecture's gains over the document alone are not significant. The architecture does raise the judge-independent score for every model, and the whole layer (F-6L) is the cheapest configuration once review and correction time are counted.
- Routing by classification is both worse than the whole layer (H4) and, with provider caching as measured, never cheaper at any layer size.

**Saved**
- The memoria was built by the Phase 8 memoria step (Word and PDF).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the completed Phase 8 and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back.

**Spend so far:** OpenAI USD 14.72 of the USD 20 cap; Anthropic USD 101.80 in total since the start of the project, of which USD 55.79 in December (cap USD 150 per month).

**Author action:** none. The author was notified that Phase 8 is complete.

**Next:** Phase 9 — analysis dashboard (static HTML and Streamlit app reading `results.sqlite`, report figures), implemented and run by the next run.

### 2026-12-01 (Tue) — author session, 05:57–06:50 CET

**Done**
- Reviewed the Phase 7 and Phase 8 results with the author. The pre-registered verdict is "not supported (robust)" on the primary endpoint `defect_free`. The robustness label means only that the judge-independent score does not point significantly in the other direction.
- Read the token usage stored for every reply. The `responses` table holds the input, cached, output and reasoning tokens taken from the provider's usage object.
  - Natural test emails, document-only configurations, mean per reply: about 15,000 input tokens for every model (the technical document).
  - Output tokens: 223 for GPT-4.1 mini, 272 for GPT-5.4 mini, 286 for GPT-6 Luna and 423 for GPT-6 Sol. Of GPT-6 Sol's output, 171 are reasoning tokens on average (at most 446).
  - GPT-4.1 mini, GPT-5.4 mini and GPT-6 Luna (minimum effort) produced no reasoning tokens.
  - API cost per reply: GPT-6 Luna USD 0.00015, GPT-5.4 mini 0.0014, GPT-4.1 mini 0.0032 (Batch API, no cached input), GPT-6 Sol 0.0042. Input caching decides most of the API cost.
- Exploratory check of the stored test reviews, to be reproduced by code in Phase 10:
  - on `acceptable`, D-6L 88.5% vs D-6S 88.1%, so there is no model-power gap;
  - on `defect_free`, D-6L 4.6% vs D-6S 21.5%;
  - F-6L vs D-6L on `defect_free`: +11.5 pp [+6.1, +16.9] (exact McNemar p < 0.001); gap-closure ratio of F-6L 0.68 [0.39, 1.10];
  - F-6L vs D-6S (Phase 7 secondary contrasts): acceptable +8.4 pp [+4.2, +13.0]; QI −0.02 [−0.07, +0.04]; JIS +7.6 pp; `defect_free` −5.4 pp [−11.9, +1.1];
  - total cost per email under the base cost model: F-6L CHF 0.949, D-6S CHF 1.236.

**Decisions by the author**
- **Main message of the presentation and the report:**
  - model generation matters more than any structure added to the prompt: GPT-6 Luna with company knowledge is better and cheaper than GPT-4.1 mini and GPT-5.4 mini in every configuration;
  - within the same generation, the lower-cost model (GPT-6 Luna, minimum reasoning effort) with the whole structured layer gives at least as many usable replies as GPT-6 Sol with the document only, at a lower total cost, while GPT-6 Sol keeps more flawless replies;
  - routing by classification does not pay at this layer size.
- **How the message is presented:**
  - the pre-registered hypothesis and its verdict are stated first and unchanged;
  - the main message is presented as an exploratory analysis of the same test results;
  - the refined hypothesis is the project's conclusion, for a new pre-registered study: "Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost."
- **Phase 10 plan rewritten accordingly** (`action-plan-phases-2.md`, in the Project and in `docs/`):
  - an exploratory-analysis step computed by code, with rule-based wording and Holm correction within its own family;
  - a within-generation view in the dashboard;
  - report results split into pre-registered and exploratory parts; memoria sections 10 and 12;
  - a 13-slide deck that opens with the main message;
  - required examiner questions: whether this was the hypothesis from the start, reasoning effort, tokens and cost, GPT-6 Luna vs GPT-6 Sol, whole layer vs routing, multiple comparisons;
  - a demo script with emails chosen by rule.

  `analysis_plan.yaml`, the verdicts and every Phase 0–8 output are unchanged.
- The Phase 10 section as agreed is also kept in `docs/phase10-design.md`. The run that starts Phase 10 checks that the Phase 10 section of `action-plan-phases-2.md` contains the exploratory-analysis step and the 13-slide structure of that file. If it does not, the run restores the section from `docs/phase10-design.md` before implementing the phase.

**Author action:** none.

**Next:** finish Phase 9 (in progress in the 06:08 CET run); then Phase 10 with this design.

### 2026-12-01 (Tue) — scheduled run, 06:08 CET

**Status found at the start**
- The previous run (05:08 CET) had finished and saved normally, so this run took the lock (`run_id` `20261201T050849Z-cc18d2b8`); its heartbeat was refreshed at least every 10 minutes.
- **Environment:** the VM had about 0.27 GB free in the home and 0.21 GB in `/tmp`. The environment built by an earlier session under `/tmp` was present and ready (environment hash `dafe2271e8d7bd6f`), so this run used it read-only through `CAS_VENV`, with the scratch directory under `/tmp` and the git database in the VM home.
- Replay validation of the completed phases: Phase 0 20/20, Phase 1 12/12, Phase 2 14/14, Phase 3 9/9, Phase 4 9/9, Phase 5 11/11, Phase 6 12/12, Phase 7 14/14 and Phase 8 12/12 tests passed, manifests unchanged. The plan documents were read from the Project and matched the `docs/` copies. After the Phase 9 changes every phase (0–9) was validated again, with the same result.
- An author session ran at the same time (05:57–06:50 CET) and rewrote the Phase 10 plan (entry above). It changed `docs/action-plan-phases-2.md` and wrote `docs/phase10-design.md` while this run was implementing Phase 9; this run kept those changes and aligned the demo emails of the case explorer with the new Phase 10 rule (see below).

**Phase 9 — Analysis dashboard (completed, gate `pass`)**
- **Code:** `src/dashboard/` (`data.py`: the data of every view, read only from `results/results.sqlite`; `plots.py`: the Plotly figures shared by the static page and the app; `static.py`: the offline HTML page; `figures.py`: the report figures), `dashboard/app.py` (Streamlit), `src/phases/phase09.py` (7 steps: view data, figures, HTML, summary, tests, memoria, gate), 6 validation tests in `tests/phase09/`, the memoria template of section 11 (`11_dashboard.md.j2`), figure blocks in sections 5, 9 and 10 (rendered from the Phase 9 memoria step on), a `dashboard` block in `configs/experiments.yaml` and the CLI command `python3 -B -m src.cli dashboard`. The phase is registered in `src/phases/__init__.py`. No model was called.
- **One data source:** every number of the dashboard comes from `results/results.sqlite` through `src/dashboard/data.py`, stored as `results/phase09/views.json`. The per-email aggregation that the app uses for its filters reproduces `metrics_by_config` exactly (largest difference below 1e-15), and the recomputed automatic-sending signal reproduces the Phase 8 flags under both rules.
- **Static dashboard:** `dashboard/static_dashboard.html`, 7.3 MB, 13 views (overview, verdicts, groups, coverage, model gap, consistency, volume, errors, layer evolution, classification, cost vs quality, automatic sending, case explorer) with 41 Plotly figures; Plotly.js 4.1.1 embedded, no external resource. Opened offline in a headless browser: every figure rendered, no script error and no network request.
- **Overview intervals:** Wilson 95% intervals for the rates and mean ± 1.96·SE for QI and JIS, per configuration; the paired intervals of the comparisons stay in the Verdicts view.
- **Calibration on test** (new in the Classification view): expected calibration error of the tag confidences — baseline 0.063, GPT-4.1 mini 0.199, GPT-6 Luna 0.235, GPT-5.4 mini 0.292.
- **Case explorer:** 48 test emails chosen by a seeded rule (seed 20261132): 4 where GPT-6 Luna with the whole layer (F-6L) is acceptable and GPT-6 Sol with the document only (D-6S) is not (29 such emails in the test data), 3 where both are acceptable (223), 3 where the architecture helps A-6L against D-6L (24), 3 with no difference for any small model (94), 2 where the architecture hurts (13), 5 aggressive-tone rewrites (55), 4 requests for another department (30) and 24 by query type × situation. **Demo emails for Phase 10** (the first selected email of each rule of the new demo script): `T012668` (F-6L acceptable, D-6S not), `T018030` (both acceptable), `ST017458` (aggressive tone).
- **Streamlit app:** the same views with eight filters, cost-model sliders, an automatic-sending threshold simulator (descriptive on test) and a case explorer over all 316 test emails; the smoke test (`AppTest`, every view and the stress-set split) passed.
- **Report figures:** 13 PNGs (`report/figures/phase09_*.png`), each hashed by the data it plots (`results/phase09/figures.json`), embedded in memoria sections 5, 9, 10 and 11.
- **Validation:** 6/6 tests (static HTML rebuilt byte for byte from `views.json`, numbers match, figures, app smoke test (reported), test lock, memoria); gate `pass`. Replay validation of Phase 9 afterwards: 6/6, no manifest mismatch.
- **Memoria:** sections 2, 5, 9, 10, 11 and the appendices rendered; Word and PDF built.
- Phase 9 spend: none.

**Decisions taken by rule**
- Case-explorer selection, overview intervals and the reported (non-blocking) Streamlit smoke test, as written in the Phase 9 plan and in `configs/experiments.yaml` (`dashboard`).
- The demo emails follow the rule of the Phase 10 demo script agreed in the author session (F-6L acceptable and D-6S not; both acceptable; an aggressive customer or another department), so Phase 10 can take them from the unchanged Phase 9 case explorer.

**Decisions taken by the run:** none.

**Plan documents** updated in the Project and in `docs/`: `action-plan-phases-2.md` (Phase 9 as built: the view-data module, the case-explorer rule and the Phase 10 demo emails, the app command, the report figures, outputs and tests; the Phase 10 section written by the author session is unchanged) and `action-plan.md` (§2.3: the dashboard settings in `experiments.yaml`). `README.md`: the dashboard command and how to open the static page.

**Saved**
- The memoria was built by the Phase 9 memoria step and rebuilt in the save step (Word and PDF, same content).
- Git: this run's `git-sync` restores the database from `vcs/repo.bundle`, commits the completed Phase 9, the plan documents and this log entry, pushes to `Jorgesan99/FinalProjectCAS` and writes the bundle back.

**Spend so far:** OpenAI USD 14.72 of the USD 20 cap; Anthropic USD 101.80 in total since the start of the project, of which USD 55.79 in December (cap USD 150 per month). No model calls in this run.

**Author action:** none. The author was notified that Phase 9 is complete.

**Next:** Phase 10 — report, presentation and deliverables, with the design agreed in the author session (exploratory analysis, within-generation dashboard view, report, 13-slide deck, speaker notes, question bank, demo script, reproducibility package), implemented and run by the next run.


### 2026-12-01 (Tue) — author session, 06:50 CET (scheduled task instructions)

**Done**
- The instructions of the scheduled task "CAS Final Project: siguiente fase" were updated and re-signed on the PC, with two additions:
  - **Phase 10 check:** before implementing Phase 10, a run compares the Phase 10 section of `claude/action-plan-phases-2.md` with `docs/phase10-design.md` (the design agreed with the author earlier today). If they differ, the run restores the section from the file, in the Project and in `docs/`, and notes it in the log.
  - **Pending log entries:** before a run adds its own log entry, it adds every entry of a `docs/log-pending-*.md` file whose heading the log does not yet contain, in date order, and then moves that file into `_to_delete/`. An author session uses these files when the whole log is too large to be rewritten in the Project from that session.
- This entry reached the log through `docs/log-pending-2026-12-01-author.md`.

**Author action:** none.

### 2026-12-01 (Tue) — scheduled run, 07:08 CET

**Status found at the start**
- The previous run (06:08 CET) had finished and saved normally, so this run took the lock (`run_id` `20261201T060850Z-4b94ab5b`); its heartbeat was refreshed at least every 10 minutes.
- **Environment:** about 0.27 GB free in the VM home and 0.20 GB in `/tmp`. The environment built by an earlier session under `/tmp` was present and ready (environment hash `dafe2271e8d7bd6f`), so this run used it read-only through `CAS_VENV`, with the scratch directory under `/tmp` and the git database in the VM home.
- Replay validation of the completed phases: Phase 0 20/20, Phase 1 12/12, Phase 2 14/14, Phase 3 9/9, Phase 4 9/9, Phase 5 11/11, Phase 6 12/12, Phase 7 14/14, Phase 8 12/12 and Phase 9 6/6 tests passed, manifests unchanged.
- The plan documents in the Project matched the `docs/` copies, and the Phase 10 section of `action-plan-phases-2.md` matched `docs/phase10-design.md` (the design agreed with the author), so the phase was implemented as written there.
- The pending author entry of 06:50 CET (`docs/log-pending-2026-12-01-author.md`) was added to the log above and the file was moved to `_to_delete/docs/`.

**Phase 10 — Report, presentation and deliverables (completed, gate `pass`)**
- **Code:** `src/analysis/exploratory.py` (exploratory analysis), `src/dashboard/exploratory_view.py` (the new dashboard view), `src/report/draft.py` (facts sheet, drafting, fallback texts), `src/report/textcheck.py` (placeholders, numbers, labels and wording of drafted texts), `src/report/references.py`, `src/report/build_report.py`, `src/report/presentation.py`, `src/report/package.py` (README table, replay check, zip, deliverables), `src/phases/phase10.py` (27 resumable steps), 14 validation tests in `tests/phase10/`, the prompts `report_draft_v1`, `speaker_notes_v1` and `question_bank_v1`, `report/references.bib` (26 entries), the report templates `report/templates/04_hypotheses.md.j2` and `07_methodology.md.j2`, the memoria templates `10x_exploratory.md.j2` (the exploratory part of section 10) and `12_conclusions.md.j2`, and the blocks `exploratory`, `report`, `presentation` and `package` in `configs/experiments.yaml`. Shared changes: the static page takes an optional extra view (Phase 9 pages without it are unchanged), the dashboard files are shared outputs verified against the latest phase that built them, `content_hash` reads the text of a `.pptx`, `.gitignore` excludes `_replay/` and the zip, and `validate` counts a skipped test as not failed.
- **Exploratory analysis** (natural test emails, labelled exploratory everywhere; `analysis_plan.yaml`, the verdicts and the Phase 6–8 outputs unchanged): 140 contrasts, 252 tests in the Holm family (140 difference tests, 112 non-inferiority tests); rule-based statements: 111 better, 17 not worse, 8 worse, 4 not significantly different.
  - Model generation: 20 of the 24 pairs of an older-generation configuration and a GPT-6 Luna configuration are dominated. D-6L vs A-4.1m (final layer): acceptable better (+11.9 pp), defect-free not worse (+1.9 pp).
  - Within GPT-6: F-6L vs D-6S — acceptable better (+8.4 pp, 95% CI +4.2 to +13.0), defect-free not significantly different, non-inferiority not shown (−5.4 pp), QI not worse (−0.02), JIS better (+7.6 pp), total cost per email lower (CHF −0.287, 95% CI −0.428 to −0.147). D-6L vs D-6S: acceptable not significantly different (+0.4 pp), defect-free worse (−16.9 pp). F-6L vs D-6L: defect-free better (+11.5 pp). A-6L (final) vs D-6S: acceptable not worse (+4.6 pp), defect-free worse (−16.1 pp).
  - Gap closure by F-6L: 0.68 of the D-6L to D-6S gap on defect-free replies (95% CI 0.38 to 1.09) and 0.87 on QI; no gap to close on acceptable, JIS or cost.
  - Tokens: about 15,079 input tokens per reply with the document (22,564 with the whole layer); output D-6L 285, D-6S 423, of which 171 reasoning tokens on average (at most 457); API cost per reply D-6L USD 0.00015, F-6L 0.00020, D-6S 0.00417. Total cost ratio F-6L / D-6S 0.77 (95% CI 0.68 to 0.87); API cost ratio 0.055.
  - Refined hypothesis: supported in this study (exploratory), for a new pre-registered study.
  - Outputs: `report/analysis/exploratory.json`, `exploratory_contrasts.csv`, `generation_dominance.csv`, `tokens_by_config.csv`, `exploratory_statements.json`, the figures `report/figures/p10_generation.png`, `p10_within_gpt6.png`, `p10_tokens.png`, and seven `p10_*` tables in `results/results.sqlite`.
- **Dashboard:** the view "Within-generation comparison (exploratory)" in `dashboard/static_dashboard.html` and `dashboard/app.py`, read only from the `p10_*` tables; every Phase 9 view unchanged.
- **Drafts by the utility model** (Claude Sonnet 5.5, Message Batches, placeholders only): the five framing sections of the report, the 13 speaker notes and the question bank. The report and question-bank drafts were cut at their first output cap and re-asked with a larger cap; one regeneration was needed for the discussion (a number written without a placeholder) and for the question bank (a missing required question, an unknown placeholder); no fallback text was used. Question bank: 38 questions over the 10 themes, with the 7 required questions.
- **References:** 24 of the 26 entries cited (numeric citations); all 26 DOIs and URLs resolved.
- **Report** `report/final_report.docx` / `.pdf` / `.md`: 14 chapters, about 52,900 words with the appendices (rubric, technical document, final layer, changelog, reliability study, model roles and usage, tokens per reply, reproducibility). The technical chapters are the memoria sections rendered with a frozen snapshot; the exploratory part is chapter 8.2.
- **Memoria:** section 10 gained the part "Exploratory analysis" and section 12 "Limitations and conclusions" was written; Word and PDF built.
- **Presentation:** `presentation/deck.md`, `deck.pptx` and `deck.pdf` (13 slides, notes on every slide, the exploratory label on slides 2 and 7–9, the pre-registered verdict on slides 2, 6 and 13), `speaker_notes.md`, `question_bank.md` and `demo_script.md` with the demo emails `T012668` (F-6L acceptable, D-6S not), `T018030` (both acceptable) and `ST017458` (aggressive tone).
- **End-to-end replay check** (adapted by decision D-010-01, below): a clean copy of the package in `_replay/a1/` (no keys, no git history), every phase validated offline: 300 of 300 content hashes reproduced, 0 provider requests, about 6 minutes.
- **Package:** `README.md` with the live-run time and cost per phase and one command per phase; `CAS-final-project.zip` (232 MB, 1,100 files; without `.env`, `.git/`, `_to_delete/`, `_replay/`, the wheelhouse and the raw data; with `vcs/repo.bundle` and the response cache).
- **Validation:** 14 tests (13 passed; `test_length` skipped, since no CAS guide is in the project); gate `pass`. Replay validation of Phases 9 and 10 afterwards: 6/6 and 14/14, no manifest mismatch.
- Phase 10 spend: Anthropic USD 0.82; no OpenAI calls.

**Decisions taken by rule**
- Exploratory wording by the fixed statement rules; the drafted texts checked for placeholders, numbers, labels and wording, with at most two regenerations of the failing parts.
- Demo emails: the first selected email of each rule of the Phase 9 case explorer.

**Decisions taken by the run**
- **D-010-01 (end-to-end replay check):** a trial of `run-all --mode replay` in a clean copy stopped at its first Phase 0 step: the GPT-4.1 mini Flex check had ended with a provider error, and provider errors are not stored in the response cache, so replay cannot repeat that call; the same holds for every request that failed at the provider (usage-policy refusals, cancelled batches), and a re-execution writes new run ids and processing modes into the response tables, so a full re-execution cannot reproduce the manifest hashes by construction. Options: (a) make every provider failure replayable and drop run metadata from the hashed tables (a redesign of the cache and of the tables of Phases 0–9); (b) one more repair of the Phase 0 path only; (c) accept the measured share (about 0%) as the floor; (d) adapt the check: validate every phase offline in a clean copy of the package (`validate <phase> --mode replay`, which recomputes each phase's outputs from the cache and its inputs and compares them with the manifest hashes) and run the Phase 10 tests there. Chosen (d): it keeps the purpose of the check (a third party verifies every result offline from the package, without keys or provider requests), changes no result and costs nothing. The README now gives `validate --mode replay` as the verification command. Recorded in `results/logs/decisions.jsonl` and memoria section 12.

**Technical notes**
- Repairs during the run (events `repair` in `results/logs/runner.jsonl`): the slide check counted the licence version "4.0" and "temperature 0" as result numbers; the prompt templates needed their placeholder examples escaped from Jinja (fixed before any request); the replay check first counted the copied call log as its own requests; the wording test read memoria sections of earlier phases that cannot hold exploratory results; the first `git-sync` of the package step ran out of space in the VM while writing the bundle, and the VM scratch files of this run were cleared before the step was run again.
- Two trial copies of the replay check and two superseded state files were moved to `_to_delete/` (`_to_delete/_replay/a1`, `_to_delete/_replay/a1-20261201`, `_to_delete/results/phase10/replay.json`, `_to_delete/results/phase10/replay-20261201.json`, `_to_delete/results/phase10/work/replay_calls.json`), and the merged pending log file to `_to_delete/docs/log-pending-2026-12-01-author.md`. The clean copy of the check stays in `_replay/a1/` (excluded from git and the zip).
- Plan document `action-plan.md` updated in the Project and in `docs/` (§2.1 folder structure: `report/sections/`, `report/templates/`, `_replay/`, the zip, `src/analysis/`; §2.3 the Phase 10 blocks of `experiments.yaml`). The Phase 10 section of `action-plan-phases-2.md` is the agreed design and is unchanged; D-010-01 is recorded as a deviation from its step 9.

**Saved**
- The memoria was built by the Phase 10 memoria step and rebuilt in the save step (Word and PDF).
- Git: the package step's `git-sync` committed and pushed `335e5e0`, `915f17f` and `f49f53c` to `Jorgesan99/FinalProjectCAS` before the zip; this run's final `git-sync` commits the gate, the log entry and the README, pushes and writes `vcs/repo.bundle`.

**Spend so far:** OpenAI USD 14.72 of the USD 20 cap; Anthropic USD 102.62 in total since the start of the project, of which about USD 56.6 in December (cap USD 150 per month).

**Author action:** none required. Optional: empty `_to_delete/` and `_replay/` when convenient; rehearse with `presentation/deck.pptx`, `speaker_notes.md`, `question_bank.md` and `demo_script.md`.

**Next:** the project is complete; later runs only check that nothing changed.

### 2026-12-02 (Wed) — author session, 08:58–11:35 CET

*Pending entry for `claude/project-log.md`, written from a session without the project folder; the next scheduled run adds it to the log.*

**Done**
- Redesigned the presentation as a Claude Slides deck, downloadable as PowerPoint (.pptx) or PDF: "Bigger Model or Better Structure? — CAS Final Project" (https://claude.ai/artifact/ERfHztt3MMbWYqXUcVp9aL). Ten slides instead of thirteen, with speaker notes on every slide: title; the project; the author's three reasons for choosing it; a fictional company (Quillmere) that takes the newest model without any architecture; method; pre-registered result; finding 1 (model generation); finding 2 (within GPT-6, F-6L vs D-6S); finding 3 (routing, H4); recommendation and refined hypothesis. Every number comes from the Phase 7, 8 and 10 results.
- The deck's cost lines were changed to the GPT generation cost only (API cost per reply); the total cost per email with review time was removed from the deck.
- Reviewed why GPT-6 Sol was never run with the structured layer: in the design, GPT-6 Sol with the document only was the strong comparator, and A-6S was an expansion item that the Phase 5 budget decision did not reach. Without GPT-6 Sol with the whole layer, the within-GPT-6 comparison changes the model and the knowledge at the same time.
- Wrote `claude/action-plan-phases-3.md` (Phase 11: whole-layer comparison across the four models) and updated the scheduled task "CAS Final Project: siguiente fase" so that it implements and runs Phase 11 after Phase 10.

**Decisions by the author**
- Opening order of the presentation: the project, then three reasons (AI can now build any technical project, so our job is the analysis and the ideas; AI changes fast, and what stays is the concept of models; the case applies to a real company), then the fictional company, then the results. Fewer slides, with clear results. Tool: Claude Slides.
- **Phase 11:** complete the model × knowledge design with the document only and with the whole structured layer for the four models: new configurations F-4.1m, F-5.4m and F-6S on the same test block, with D-6S-min and F-6S-min as secondary configurations if the budget allows. Routing (A) is not extended to other models, because the whole layer gave more defect-free replies and is cheaper with caching (H4).
- **Cost reporting:** the cost of a configuration is its GPT generation cost only. Review and correction time and the cost of the Claude evaluation are never presented as the cost of a configuration; the pre-registered cost model stays only where the H1 verdict rule needs it.
- **Budget:** OpenAI cap raised from USD 20 to USD 30; the author tops up the prepaid credit accordingly. Projected Phase 11 OpenAI spend: about USD 5.5, plus about USD 1.5 for the secondary configurations.

**Author action**
- Top up USD 10 of OpenAI prepaid credit (without automatic recharge), and keep the PC on with the Claude app open so the scheduled task can run Phase 11.

### 2026-12-02 (Wed) — scheduled run, 20:09 CET

**Status found at the start**
- The previous run (08:09 CET) had finished normally, so this run took the lock (`run_id` `20261202T190924Z-7ba29c5b`); its heartbeat was refreshed at least every 10 minutes.
- **Environment:** `bootstrap` rebuilt the virtual environment under the VM's `/tmp` from the wheelhouse (88 packages, 29 s; about 0.14 GB free in the VM home and 3.4 GB in `/tmp`).
- Replay validation of Phases 0–10: 20, 12, 14, 9, 9, 11, 12, 14, 12, 6 and 14 tests passed, no manifest mismatch. Gates 0–10 `pass` or `degraded`; Phase 11 not started.
- The pending author entry of 08:58–11:35 CET (`claude/log-pending-2026-12-02-author.md`) was added above, and the Project document was then deleted. `claude/action-plan-phases-3.md` was copied to `docs/`.

**Phase 11 — Whole-layer comparison across the four models (started; experiment complete, deliverables pending)**
- **Settings (step 1):** `budget.openai_cap_usd: 30` in `configs/experiments.yaml`, recorded as an `author_decision` event in `results/logs/runner.jsonl` and in `docs/decisions.md`; a new `extension` block (the five new configurations with their reasoning effort and the secondary ones flagged, the Phase 7 configurations, the model pairs, the effort pairs, the pilot configurations, the consistency study, the 80% rule, 10% retries, the −5 pp margin, α, resamples and the refined hypothesis with the generation cost). `action-plan.md` (Project and `docs/`) gained the Phase 11 settings: §2.4 reasoning effort of F-6S and F-6S-min, §2.5 the new configurations, the whole-layer comparison and the cost of a configuration, §2.6 the cap and the Phase 11 projection, §2.7 the loader and the access log for Phase 11, §2.10, §2.11 (sections 9 and 12 updated by Phase 11), §3 and §4.
- **Code:** `src/phases/phase11.py` (56 resumable steps for the experiment: entry checks with the frozen hashes, pilot chains per model, pilot responses with the technical validation, pilot reviews, pilot report, budget, addendum, unlock, generation chains with GPT-4.1 mini first, responses, reviews, corrections, reliability, reviews and checks, metrics, consistency, reliability on test, statistics, `p11_*` tables), a placeholder step `deliverables` for steps 11–16 (`src/phases/phase11_deliverables.py`), 14 validation tests in `tests/phase11/test_phase11.py`, and the phase registered in `src/phases/__init__.py`. Every new configuration's request is built by the Phase 4 generator with exactly the F-6L prompt; only the model and its effort differ (checked before any call: same system and user text as F-6L).
- **Guard (step 5):** `src/guards.py` serves Phase 7 (gates 0–6 and the analysis plan) and Phase 11 (gates 0–10 and the addendum); the test-lock assertion accepts Phase 7 entries after `analysis_plan.yaml` and Phase 11 entries after the addendum. `current_phase`, `status`, the commit message, `record_decisions` and the shared-output check now cover Phase 11.
- **Pilot (dev-A, 20 natural emails × 5 configurations):** 100/100 valid at the first answer; no template defect (0% schema, empty, language or placeholder problems). D-6S-min's 20 replies came from the Phase 4 cache (identical requests). Generation cost per reply at the test processing mode: F-4.1m USD 0.0047 (Batch, no cached input), F-5.4m 0.0021, F-6S 0.0173 (only 40% of the input cached in the pilot; 273 reasoning tokens per reply on test), D-6S-min 0.0062, F-6S-min 0.0049. Reviews (descriptive): acceptable F-4.1m 80%, F-5.4m 95%, F-6S 100%, D-6S-min 85%, F-6S-min 100%.
- **Budget (step 3, rule of the plan):** OpenAI spent USD 15.30 before the test runs; projected main configurations USD 10.29 (total 25.58, within the USD 30 cap); with the secondary configurations USD 29.44, above 80% of the cap (USD 24.00), so **D-6S-min and F-6S-min were not run**. Written to `results/phase11/budget.json`.
- **Addendum (step 4):** `configs/analysis_plan_addendum.yaml` written at 19:45:54 UTC, before any test call of the new configurations (hash in `results/phase11/addendum.json`): block 1 (261 natural and 55 stress emails), layer v2, the 16 tests E1–E4 with Holm, the secondary analyses, the robustness rule and the limitations. `analysis_plan.yaml` and `verdicts.json` unchanged.
- **Test access (step 5):** two guard reads by Phase 11 (test pool block 1 and the test stress set), after the addendum; the emails equal the Phase 7 block.
- **Generation (steps 6–7):** GPT-4.1 mini first (one batch, 316/316 valid at the first answer), then GPT-5.4 mini and GPT-6 Sol in Flex with paced rounds after "resource unavailable" responses (no batch needed); F-6S consistency study on the 50 Phase 7 consistency emails with sample indices 1 and 2. 948 test replies and 100 consistency replies, all valid; no refusal and no request without a result.
- **Reviews and checks (step 8):** 1,048 reviews by Claude Sonnet 5.5 (`reviewer_v1`, Message Batches), all valid at the first pass; every non-acceptable review carried its corrected response, so the 25% correction sample needed no call; rule checks v3 and JIS; self-consistency on 47 replies (weighted kappa 0.67, agreement on acceptable 95.7%); the secondary reviewer (Claude Opus 5.5) on 150 replies (kappa 0.42, agreement on acceptable 89.3%, mean difference −0.07); structure bias −0.08 (p 0.09), length bias r 0.03.
- **Results on the natural test emails** (acceptable / defect-free / QI / JIS; generation cost per reply at the common price basis): D-4.1m 62.1% / 0.8% / 4.09 / 84.6% (USD 0.0019) → F-4.1m 75.5% / 0.0% / 4.15 / 88.5% (0.0028); D-5.4m 73.6% / 0.4% / 4.19 / 86.0% (0.0025) → F-5.4m 83.5% / 3.1% / 4.26 / 90.2% (0.0034); D-6L 88.5% / 4.6% / 4.39 / 91.3% (0.0003) → F-6L 96.6% / 16.1% / 4.49 / 97.7% (0.0004); D-6S 88.1% / 21.5% / 4.50 / 90.0% (0.0077) → **F-6S 97.3% / 36.0% / 4.64 / 99.3% (0.0115)**. Stress set (acceptable / defect-free): F-6S 96.4% / 30.9%, F-6L 96.4% / 10.9%.
- **Addendum family (Holm over 16 tests):**
  - E1 (the layer's effect): significant on `acceptable` for all four models (+13.4 pp for GPT-4.1 mini, +10.0 for GPT-5.4 mini, +8.0 for GPT-6 Luna, +9.2 for GPT-6 Sol); on `defect_free` significant for GPT-6 Luna (+11.5 pp) and GPT-6 Sol (+14.6 pp, 95% CI +7.7 to +21.5), not for GPT-4.1 mini (−0.8 pp) and GPT-5.4 mini (+2.7 pp, Holm p 0.16).
  - E2 (F-6L vs F-6S, margin −5 pp): non-inferior on `acceptable` (−0.8 pp, 95% CI −3.4 to +1.9, Holm p 0.008; judge-dependent: F-6S has the higher JIS); non-inferiority not shown on `defect_free` (−19.9 pp, 95% CI −26.8 to −13.0).
  - E3 (model generation with the layer): F-6L better than F-4.1m and F-5.4m on both endpoints (+13.0 to +21.1 pp; Holm p < 0.001).
  - E4 (model × layer interaction): not significant on `acceptable` (GEE Wald 7.66, 3 df, Holm p 0.16); significant on `defect_free` (bootstrap Wald 39.0, 3 df, Holm p < 0.001), estimated with the addendum's fallback because F-4.1m has no defect-free reply (recorded as a deviation from the planned GEE).
- **Secondary results:** generation cost ratio F-6S / F-6L 27.0 per reply (95% CI 26.5 to 27.6) and 26.8 per acceptable reply; F-6S / D-6S 1.48 per reply and 1.34 per acceptable reply (common price basis). Tokens per reply: about 22,600 input with the layer (15,000 without), output F-6S 621 (273 reasoning, at most 993) against D-6S 423 (171 reasoning). Consistency over three generations (mean per-email SD of `overall`): F-6S 0.277, D-6S 0.274, F-6L 0.224; no significant difference.
- **Database:** 16 `p11_*` tables in `results/results.sqlite` (responses, reviews, rule checks, JIS, consistency, pilot, metrics, statistics, secondary contrasts, effects by group, tokens, generation cost, cost ratios, documents); the Phase 7–10 tables are unchanged.
- **Validation so far:** the 14 Phase 11 tests written for the experiment pass (addendum before generation, same block, frozen inputs and identical prompts, GPT-4.1 mini first, completeness, review schema, endpoint logic, rubric independence, consistency real calls, statistics reproducible, addendum adherence, cost reconciliation, SQLite tables, test lock).

**Code changes for the earlier phases' validation**
- `tests/phase07/test_phase07.py` (`test_hash_check`): the access log may now also hold Phase 11 entries; the Phase 7 entries are checked as before.
- `src/report/memoria.py` (`check`): a section that a later phase in progress re-renders is verified by that phase; `report/memoria/sections.yaml`: sections 9, 10 and 12 are updated by Phase 11. Section 2 had become "stale" for Phase 10 only because the cap is now 30.
- `tests/phase10/test_phase10.py` (`test_report_sections`): skipped once Phase 11 has started, because Phase 11 rebuilds the report (its usage appendix is read live from the call log). Replay validation after these changes: Phases 0, 1, 2, 3, 6, 7, 8, 9 and 10 pass.

**Decisions taken by rule**
- Pilot technical validation: no template defect; templates unchanged.
- Budget rule: the secondary configurations (D-6S-min, F-6S-min) were not run (projection USD 29.44 above 80% of the cap).
- E4 on `defect_free`: the addendum's bootstrap fallback (an empty model × layer cell).

**Decisions taken by the run:** none.

**Saved**
- The memoria was rebuilt (Word and PDF); its content is unchanged until the Phase 11 memoria step.
- Git: this run's `git-sync` commits Phase 11 so far, pushes to `Jorgesan99/FinalProjectCAS` and writes `vcs/repo.bundle`.

**Spend so far:** OpenAI USD 19.64 of the USD 30 cap (Phase 11: USD 4.93 — GPT-6 Sol 2.76, GPT-4.1 mini 1.58, GPT-5.4 mini 0.59); Anthropic USD 73.79 in December (cap USD 150 per month; Phase 11: USD 13.34), USD 115.96 since the start of the project.

**Author action:** none.

**Next:** Phase 11 deliverables (steps 11–16 of `claude/action-plan-phases-3.md`), implemented by the next run in `src/phases/phase11_deliverables.py` in place of the placeholder step `deliverables` (which exits with "call again" until then): the exploratory analysis with the generation cost and the whole-layer configurations (`p10_*` tables, statements and figures rebuilt as shared outputs), the dashboard view "Document vs whole layer (four models)", memoria section 9 part and report section 8.3, the redrafted framing sections, the 10-slide presentation with notes, question bank and demo script, the Claude Slides deck update (slides 5, 7, 8 and 10), the README, zip and replay check for Phases 0–11, the remaining tests (generation cost only, earlier phases unchanged, exploratory labels, statement wording, presentation, package, memoria) and the gate. Phase 10 tests on outputs that Phase 11 rebuilds are to be deferred to Phase 11 in the same way as `test_report_sections`.

### 2026-12-02 (Wed) — scheduled run, 22:09 CET

**Status found at the start**
- The previous run (20:09 CET) had finished normally, so this run took the lock (`run_id` `20261202T210905Z-1d3aa1c6`); its heartbeat was refreshed at least every 10 minutes.
- **Environment:** about 0.14 GB free in the VM home and 2.2 GB in `/tmp`. The environment built by the previous session under `/tmp` was present and ready (environment hash `dafe2271e8d7bd6f`), so this run used it read-only through `CAS_VENV`, with the scratch directory and the git database in this session's directory under `/tmp`. Processes started in the background did not survive the end of a shell call in this session, so every validation and `run` call was made in the foreground within the 180-second limit.
- Replay validation of Phases 0–10: 20, 12, 14, 9, 9, 11, 12, 14, 12, 6 and 14 tests passed, no manifest mismatch. The `docs/` copies of the plan documents matched the Project versions (plan dated 2026-12-02, with the Phase 11 settings); no pending log files.
- Phase 11 was in progress: the experiment was complete and the placeholder step `deliverables` was waiting for steps 11–16.

**Phase 11 — Whole-layer comparison across the four models (completed, gate `pass`)**
- **Code (steps 11–16):** `src/phases/phase11_deliverables.py` (29 resumable steps in place of the placeholder: exploratory analysis, dashboard, facts and slides, the Claude Slides texts, three drafting rounds by Message Batches, final drafts, references, memoria data, report and PDF, presentation and PDF, replay check in a clean copy, README, summary, tests, memoria, package, gate); `src/dashboard/extension.py` (the Phase 9 views with the new configurations and the generation cost only, and the view "Document vs whole layer (four models)"); `src/report/deck11.py` (the author's 10-slide structure, the required questions, the themes, the demo script, the whole-layer figure and the texts for the Claude Slides deck); the prompts `report_draft_v2`, `speaker_notes_v2` and `question_bank_v2` (generation cost only; addendum results named as such); 14 tests in `tests/phase11/test_outputs_p11.py`. Shared changes: `src/analysis/exploratory.py` reads the `p11_*` tables and uses the generation cost per reply in place of the total cost per email; `src/report/draft.py` (generation-cost values, the addendum's values and rule-based statements, framing briefs and fallbacks); `src/report/textcheck.py` (addendum statements are not exploratory; E1–E4 count as confirmatory marks); `src/report/build_report.py` (section 8.3, Appendix K, phase-specific snapshot); `src/report/package.py` (replay groups for Phase 11, README rows 0–11); `src/dashboard/static.py` and `plots.py` (several extra views; generation-cost layout when the views carry it); `src/phases/common.py` (Phase 11's shared outputs, verified by its own tests while it is in progress and against its manifest afterwards); memoria templates of sections 9, 10 (the heading "Pre-registered cost model (H1 verdict rule)"), 10x and 12, and `report/memoria/sections.yaml`; `dashboard/app.py`.
- **Exploratory analysis (rebuilt, generation cost):** 190 contrasts, 342 tests in the Holm family (150 better, 25 not worse, 13 worse, 2 not significantly different); 28 of the 32 pairs of an older-generation configuration (now with F-4.1m and F-5.4m) and a GPT-6 Luna configuration are dominated. Within GPT-6: F-6L vs F-6S — acceptable not worse (−0.8 pp), defect-free worse (−19.9 pp), generation cost per reply lower; F-6S vs D-6S better on every quality endpoint, higher generation cost (+USD 0.0037). Refined hypothesis (generation cost): supported in this study (exploratory). The `p10_*` tables, statements and figures were rebuilt as shared outputs; new figure `report/figures/p11_whole_layer.png`.
- **Dashboard:** `dashboard/static_dashboard.html` (7.8 MB, 15 configuration–layer runs) — F-4.1m, F-5.4m and F-6S join the overview, model gap, consistency, errors, cost vs quality and case-explorer views (the same case emails as in Phase 9, now with every configuration's reply); every cost shown is the generation cost; the pre-registered cost model is a note in the Verdicts view; the view "Document vs whole layer (four models)" shows the 2 × 4 grid with 95% intervals, QI, JIS, the generation cost per reply and per acceptable reply and the tests E1–E4. The numbers of the Phase 7 configurations are unchanged. The Streamlit app reads the same views.
- **Drafts (Claude Sonnet 5.5, Message Batches):** the first round had problems in 2 report sections, 3 notes and the question bank (cost wording, a missing required question, a short note); the second round fixed all of them; no fallback text was used. Question bank: 37 questions over 10 themes, with the 10 required questions (including "Is GPT-6 Sol better with the layer, and is it worth its cost?", "Why was routing left out of the four-model comparison?" and "Why do you report only the generation cost?").
- **Report** `report/final_report.md` / `.docx` / `.pdf`: about 55,800 words; new section 8.3 "Whole-layer comparison across the four models (pre-registered addendum)"; the framing sections redrafted; every cost in the main text is a generation cost, and the parts of the Phase 8 analysis that use review and correction time are in Appendix K "Pre-registered cost model (Phase 8)"; references: 23 of 26 entries cited, all resolved.
- **Presentation:** `presentation/deck.md`, `deck.pptx` and `deck.pdf` with the author's 10 slides (1 "Bigger model or better structure?" … 10 "Recommendation and refined hypothesis"), speaker notes on every slide, the exploratory label on slides 7, 8 and 10 and the pre-registered verdict on slides 6 and 10; `speaker_notes.md`, `question_bank.md` and `demo_script.md` (demo emails `T012668`, `T018030`, `ST017458`, now with the F-6S outcome). Costs are generation costs only.
- **Claude Slides deck:** the updated slides 5, 7, 8 and 10 were prepared, but publishing them to https://claude.ai/artifact/ERfHztt3MMbWYqXUcVp9aL was refused by this session's permission check, so, as the plan foresees, the updated slide texts and notes are in `presentation/slides_update.md` (every number from the facts sheet).
- **Memoria:** section 9 gained the part "Whole-layer comparison across the four models (pre-registered addendum)" (design, pilot and budget, results per configuration and on the stress set, the 16 tests, the E4 deviation, cost ratios, tokens, consistency, reviewer reliability, limitations); section 10 labels the pre-registered cost model; section 12 has the addendum's limitations and conclusion; sections 2 and A re-rendered; Word and PDF built.
- **End-to-end replay check** (clean copy `_replay/a2/`, no keys): Phases 0–10 validated offline and both Phase 11 test groups passed; 304 of 304 content hashes reproduced, 0 provider requests, about 7 minutes.
- **Package:** `README.md` (Phase 11 row of the live-run table; `validate 11` and `run 11` commands); `CAS-final-project.zip` rebuilt (248 MB, 1,201 files). Git: `git-sync` of the package step committed and pushed `801e6b5` to `Jorgesan99/FinalProjectCAS`.
- **Validation:** 28/28 tests (14 experiment tests and 14 deliverable tests: exploratory recompute, labels, statement wording, dashboard, report sections, report numbers, references, presentation, generation cost only, earlier phases unchanged, end-to-end replay, package, deliverables, memoria); gate `pass`. After the gate: `validate 11` 28/28 with no manifest mismatch, and Phases 0, 7, 8, 9 and 10 validated again.
- As the plan specifies, the Phase 10 tests on outputs that Phase 11 rebuilds (exploratory analysis, labels, wording, dashboard, report numbers, references, presentation, replay, package, deliverables) and the Phase 9 test of the static page now defer to the Phase 11 tests once Phase 11 has started.

**Main numbers of the four-model comparison** (natural test emails; acceptable / defect-free; generation cost per reply at the common price basis): D-4.1m 62.1% / 0.8% (USD 0.0019) → F-4.1m 75.5% / 0.0% (USD 0.0028); D-5.4m 73.6% / 0.4% (USD 0.0025) → F-5.4m 83.5% / 3.1% (USD 0.0034); D-6L 88.5% / 4.6% (USD 0.00032) → F-6L 96.6% / 16.1% (USD 0.00042); D-6S 88.1% / 21.5% (USD 0.0077) → F-6S 97.3% / 36.0% (USD 0.0115). Addendum (Holm over 16 tests): the layer raised acceptable replies for all four models (+8.0 to +13.4 pp) and defect-free replies for GPT-6 Luna (+11.5 pp) and GPT-6 Sol (+14.6 pp); F-6L non-inferior to F-6S on acceptable (−0.8 pp), not on defect-free (−19.9 pp); F-6S costs 27.0 times F-6L per reply.

**Decisions taken by rule**
- Drafts: one regeneration of the failing parts, no fallback. Claude Slides deck: the slide texts written to `presentation/slides_update.md` because the publish could not be done (plan rule for a run without the Artifact publish).

**Decisions taken by the run:** none.

**Technical notes**
- Repairs during the run: the static page is built from the stored views (as its test rebuilds it); the figure legends were moved off the data points; the numbering of the slide-update texts written in words; the cost-wording check of the drafts counts cost amounts with review time (CHF, total cost), not the mention of the pre-registered cost model; the addendum's ratio and deviation sentences in memoria section 9 name the pre-registered addendum (statement-wording rule) — the report was rebuilt and a new replay copy prepared (event `repair` in `results/logs/runner.jsonl`).
- Moved to `_to_delete/`: the first replay copy of this run (`_to_delete/_replay/a2`) and its state file (`_to_delete/results/phase11/replay.json`). `_to_delete/` and `_replay/` can be emptied whenever convenient.

**Spend so far:** OpenAI USD 19.64 of the USD 30 cap (no OpenAI calls in this run); Anthropic USD 0.57 in this run (drafting), USD 74.36 in December (cap USD 150 per month), USD 116.53 since the start of the project.

**Author action:** none required. Optional: bring the four updated slides of `presentation/slides_update.md` into the Claude Slides deck (or allow the publish in a session); empty `_to_delete/` and `_replay/` when convenient; rehearse with `presentation/deck.pptx`, `speaker_notes.md`, `question_bank.md` and `demo_script.md`.

**Next:** the project is complete; later runs only check that nothing changed.

### 2026-12-04 (Fri) — author session, 14:24–14:35 CET

**Done**
- Updated the Claude Slides deck "Bigger Model or Better Structure? — CAS Final Project" (https://claude.ai/artifact/ERfHztt3MMbWYqXUcVp9aL) with the Phase 11 results. Source: `presentation/slides_update.md` and the facts sheet `report/analysis/report_facts.json`; every number on the changed slides was checked against the facts sheet. The deck keeps its 10 slides; the speaker notes of every changed slide were rewritten.
  - Slide 2 (the project): 12 setups compared (model × knowledge), 5,233 test replies scored by the reviewer (4,185 in Phase 7 and 1,048 in Phase 11), 304 of 304 outputs reproduced offline.
  - Slide 5 (method): the whole-layer row is tested for all four models; the GPT-4.1 mini, GPT-5.4 mini and GPT-6 Sol cells are marked "Addendum" (second pre-registered plan, 16 tests).
  - Slide 7 (finding 1, model generation): a model × setup grid of usable replies (document only, architecture, whole layer), with GPT-6 Luna's document-only cell (88.5%) highlighted as above every older-generation setup; callouts +21.1 pp (F-6L vs F-4.1m, addendum E3; +13.0 pp vs F-5.4m), 28 of 32 dominated pairs, +11.9 pp (D-6L vs A-4.1m, exploratory).
  - Slide 8 (finding 2), new title "The layer lifts every model; Sol stays more flawless": usable and flawless replies, document → whole layer, for the four models (E1), with the generation cost per reply with the layer; E2 (usable −0.8 pp, not worse; flawless −19.9 pp, non-inferiority not shown) and the generation-cost ratio F-6S / F-6L of 27.0. Costs are generation costs at the common price basis, in place of the as-spent costs of the previous version.
  - Slide 9 (routing): a speaker-note sentence on why routing was left out of the four-model comparison.
  - Slide 10 (recommendation): generation first (+21.1 pp with the same layer); all the company knowledge; the low-cost model by default and GPT-6 Sol where a flawless reply matters (36.0% vs 16.1%, at 27.0 times the generation cost); the whole layer and control. The refined hypothesis is unchanged.
- Slides 1, 3, 4 and 6 are unchanged; the pre-registered verdict on slide 6 stays as it was.
- `presentation/deck.pptx`, `deck.pdf` and `slides_update.md` on the PC were not changed.

**Author action (optional)**
- Download the updated deck as .pptx or PDF from the Slides page (Share › Export) and keep a copy in `presentation/`.

### 2026-12-04 (Fri) — scheduled run, 15:10 CET

**Status found at the start**
- The previous run (14:10 CET) had finished normally, so this run took the lock (`run_id` `20261204T141000Z-51153ea2`).
- **Environment:** about 0.08 GB free in the VM home and 2.0 GB in `/tmp`. The environment built by an earlier session under `/tmp` was present and ready (environment hash `dafe2271e8d7bd6f`), so this run used it read-only through `CAS_VENV`, with the scratch directory and the git database in this session's directory under `/tmp`.
- Gates 0–11 `pass` or `degraded` (gates 3 and 4 `degraded`): the project is complete, so this run only checked that nothing changed.
- **Check:** the git database was restored from `vcs/repo.bundle` (head `fd56246`, equal to `origin/main`); the work tree equals the last commit, apart from the pending author log file `docs/log-pending-2026-12-04-author.md`. The `docs/` copies of the four plan documents match the Project versions (plan dated 2026-12-02).
- The pending author entry of 14:24–14:35 CET (the Claude Slides deck updated with the Phase 11 results) was added to the log above, and the file was moved to `_to_delete/docs/log-pending-2026-12-04-author.md`.

**Saved**
- No output or input of the memoria changed, so it was not rebuilt.
- Git: this run's `git-sync` commits the two log entries, pushes to `Jorgesan99/FinalProjectCAS` and writes `vcs/repo.bundle`.

**Decisions taken by the run:** none.

**Spend so far:** OpenAI USD 19.64 of the USD 30 cap; Anthropic USD 74.36 in December (cap USD 150 per month), USD 116.53 since the start of the project. No model calls in this run.

**Author action:** none required. Optional: download the updated Claude Slides deck as .pptx or PDF and keep a copy in `presentation/` (from the author session); empty `_to_delete/` and `_replay/` when convenient.

**Next:** the project is complete; later runs only check that nothing changed.

### 2026-12-04 (Fri) — author session, 16:05 CET

**Done**
- Added slide 10 "1,000 emails a day: $13 a month with Luna, $344 with Sol" to the Claude Slides deck (https://claude.ai/artifact/ERfHztt3MMbWYqXUcVp9aL), before the recommendation slide, which becomes slide 11. The deck now has 11 slides.
  - It shows the GPT generation cost of D-6L, F-6L, D-6S and F-6S for a company with 10, 100 and 1,000 emails a day, per day and per month (30 days), with each setup's usable and flawless rates on the natural test emails.
  - Source: the generation cost per reply at the common price basis (standard OpenAI list prices with the cached share measured in Phase 0), from `p11_generation_cost` in `results/results.sqlite`: D-6L USD 0.000317, F-6L 0.000424, D-6S 0.00773, F-6S 0.0115. At 1,000 emails a day: USD 9.52, 13, 232 and 344 a month; F-6S costs USD 331 a month more than F-6L.
  - Speaker notes: the cost excludes review, evaluation and building the knowledge; without prompt caching (emails too far apart for the cache to stay warm), the cost per reply is about 4.5–6 times higher (standard prices and the mean tokens per reply).

**Author action:** none.

### 2026-12-04 (Fri) — scheduled run, 16:09 CET

**Status found at the start**
- The previous run (15:10 CET) had finished normally, so this run took the lock (`run_id` `20261204T150953Z-d7b39de6`).
- **Environment:** about 0.08 GB free in the VM home and 2.0 GB in `/tmp`. The environment built by an earlier session under `/tmp` was present and ready (environment hash `dafe2271e8d7bd6f`), so this run used it read-only through `CAS_VENV`, with the scratch directory and the git database in this session's directory under `/tmp`.
- Gates 0–11 `pass` or `degraded` (gates 3 and 4 `degraded`): the project is complete, so this run only checked that nothing changed.
- **Check:** the git database was restored from `vcs/repo.bundle` (head `8a56507`, the commit of the previous run); the work tree equals the last commit, apart from the pending author log file `docs/log-pending-2026-12-04-author-cost.md`. The `docs/` copies of the four plan documents match the Project versions (plan dated 2026-12-02).
- The pending author entry of 16:05 CET (slide 10 on the monthly generation cost added to the Claude Slides deck) was added to the log above, and the file was moved to `_to_delete/docs/log-pending-2026-12-04-author-cost.md`.

**Saved**
- No output or input of the memoria changed, so it was not rebuilt.
- Git: this run's `git-sync` commits the two log entries, pushes to `Jorgesan99/FinalProjectCAS` and writes `vcs/repo.bundle`.

**Decisions taken by the run:** none.

**Spend so far:** OpenAI USD 19.64 of the USD 30 cap; Anthropic USD 74.36 in December (cap USD 150 per month), USD 116.53 since the start of the project. No model calls in this run.

**Author action:** none required. Optional: empty `_to_delete/` and `_replay/` when convenient.

**Next:** the project is complete; later runs only check that nothing changed.

### 2026-12-04 (Fri) — author session, 16:11 CET

**Done**
- At the author's request, the cost slide (slide 10) now shows 100, 1,000 and 10,000 emails a day in place of 10, 100 and 1,000, so the difference between the setups shows better. New title: "10,000 emails a day: $127 a month with Luna, $3,436 with Sol".
  - Per month (30 days) at 10,000 emails a day: D-6L USD 95, F-6L 127, D-6S 2,318, F-6S 3,436; F-6S costs USD 3,309 a month more than F-6L.
  - Same source and basis as the 16:05 entry (generation cost per reply at the common price basis). Speaker notes: without prompt caching, 100 emails a day would cost about USD 7 a month with F-6L and about USD 155 with F-6S.

**Author action:** none.

### 2026-12-04 (Fri) — author session, 16:51–17:15 CET

**Done**
- At the author's request, a live demo page for the presentation: one email at a time, with live synchronous API calls (no Batch, no Flex, no cache).
  - **New email** draws a random English test email (261 natural test emails and 55 stress-set emails, from `results/results.sqlite`); an email can also be opened by its key (for example the demo-script emails `T012668`, `T018030`, `ST017458`).
  - Two drop-down menus: the model (GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna, GPT-6 Sol) and the architecture (document only D; document + classification and routed layer A; document + whole layer F). 11 configurations are offered: every D and F, and A with the three models that have an A run on the test emails (no A-6S). A and F use the final layer (`v2`).
  - **Generate answer** sends the configuration's request to OpenAI and shows the reply with its fields, time, tokens and cost, and the prompt GPT received. **Review answer** sends the reply to the frozen reviewer (`claude-sonnet-5-5`, rubric `reviewer_v1`) and shows the seven scores (six dimensions and overall), the errors, the unsupported claims, the endpoints computed in code (acceptable, defect-free, QI), the analysis and the corrected reply. An expander shows the same email and configuration in the test run; a table compares the replies generated for the current email.
- **Same requests as the test run:** the page uses the pipeline's own code (`generator.request` with the frozen base prompt, the configuration's effort, output cap and schema, the technical check with one regeneration; `reviewer.review_request`, `normalise` and `endpoints`). For A, the routing is the one stored for the email in the test run. Only the processing mode (standard) and the absence of the cache differ.
- **Checks (offline, no API call):** 16 tests in `tests/live_demo/` pass in the project environment and in a clean environment with only the demo's packages. The demo's generation requests have the cache keys of the stored first-attempt replies for all 11 configurations (40 emails each), its review requests the keys of the stored reviews (60 replies), the page runs end to end with the stored replies in place of the API, no key appears on the page, and the cache, the call log and `results.sqlite` are unchanged. A rendered preview with the stored replies of `T012668` (D-6S not acceptable, F-6L acceptable) looked as intended.
- **Files (new):** `dashboard/live_demo.py` (page), `src/demo/live.py` (logic), `dashboard/live_demo_requirements.txt`, `run_live_demo.bat` (Windows launcher: own virtual environment in `%LOCALAPPDATA%\cas-live-demo`, page at `http://localhost:8502`), `dashboard/LIVE_DEMO.md` (use, launch, cost per press), `tests/live_demo/test_live_demo.py`. No existing file, result, table or report was changed; `README.md` is unchanged because Phase 11 checks its hash.
- **Cost per press** (standard prices, no prompt cache): generation about USD 0.002 (GPT-6 Luna) to 0.05 (GPT-6 Sol with the whole layer); review about USD 0.09, or about 0.02 within 5 minutes of the previous review. The demo's spend is outside the project's budget accounting.

**Author action:** run `run_live_demo.bat` once before the presentation (the first run installs the packages; it needs Python 3.10 or newer on Windows). Optional: delete `_to_delete/live-demo-preview.tar.gz` (a copy used to render the preview).

### 2026-12-04 (Fri) — scheduled run, 17:09 CET

**Done**
- Run lock taken (`20261204T160931Z-fa369168`). The VM's disk was full, so the bootstrap of a new virtual environment failed with "No space left on device"; this run removed its own partial environment (in the VM, outside the project folder) and used the existing ready environment (hash `dafe2271e8d7bd6f`) read-only through `CAS_VENV`.
- Gates 0–11 `pass` or `degraded` (gates 3 and 4 `degraded`): the project is complete, so this run only checked that nothing changed. The `docs/` copies of the four plan documents match the Project versions.
- The pending author entries of 16:11 CET (slide 10 at 100, 1,000 and 10,000 emails a day) and 16:51–17:15 CET (live demo page) were added to the log above, and their files were moved to `_to_delete/docs/`.

**Saved**
- No output or input of the memoria changed, so it was not rebuilt.
- Git: commit `b498440` (the log entries and the author's live demo files; it also picked up `report/~$nal_report.docx`, the lock file Word creates while the report is open) and a second commit with this entry were written to `vcs/repo.bundle`. The push failed: this session's VM network refuses `github.com` (HTTP 403 from the proxy), so the commits stay in the bundle and a later run pushes them.

**Decisions taken by the run:** none.

**Spend so far:** OpenAI USD 19.64 of the USD 30 cap; Anthropic USD 74.36 in December (cap USD 150 per month), USD 116.53 since the start of the project. No model calls in this run.

**Author action:** none required. Optional: empty `_to_delete/` and `_replay/` when convenient.

**Next:** the project is complete; later runs only check that nothing changed.

### 2026-12-04 (Fri) — author session, 17:24–17:50 CET

**Done**
- At the author's request, the live demo is now one standalone HTML page, `dashboard/live_demo.html`, in place of the Streamlit page: the Windows launcher failed because the Microsoft Store Python redirects the virtual environment into its sandbox, and the author chose a page that needs no Python. It opens with a double click and calls the OpenAI and Anthropic APIs directly from the browser (synchronous standard requests; the Anthropic call carries the header `anthropic-dangerous-direct-browser-access`).
  - Same interface: New email (random test email, or one opened by its key), the model and architecture menus, Generate answer, Review answer (seven scores, errors, unsupported claims, acceptable, defect-free, QI, analysis and corrected reply), the outcome of the same email and configuration in the test run, and a table of the replies to the current email.
  - **API keys:** as the author asked, two constants in a marked section **API KEYS** at the very top of the file, with placeholders; the author pastes the keys there. The page is listed in `.gitignore` (generated section, kept by `git-sync`), and the builder keeps an existing keys section when it rebuilds the page.
- **Same requests as the test run:** `src/demo/build_html.py` builds the page with the pipeline's own code and embeds the 316 test emails, the request body of every configuration without the messages (`OpenAIAdapter.body`), the system prompt of each architecture, the user templates and layer sections from which the page assembles each email's prompt, the routing of the A configurations, the reviewer's parameters (`AnthropicAdapter.params`) and user template, the canonical placeholders, the standard prices and the stored test-run outcomes (872 KB). The page's HTML, CSS and JavaScript are in `src/demo/live_demo_template.html`.
- **Checks (offline, no API call):** 17 tests in `tests/live_demo/` pass. They run the page's JavaScript with Node: its request bodies equal the pipeline's for all 316 emails × 11 configurations, 55 regenerations and 80 stored reviews; its technical check, review parsing, endpoints and cost agree with the pipeline's functions. The demo's Python requests have the cache keys of the stored replies and reviews; the page has the keys section with placeholders and no key; a rebuild keeps the keys; the page is in `.gitignore`. The page was also run in Chrome with the API calls answered by the stored replies of `T012668` (F-6L acceptable): every step worked, the headers were right, the keys never appeared on the page and there were no script errors.
- **Files:** new `src/demo/build_html.py`, `src/demo/live_demo_template.html`, `dashboard/live_demo.html` (ignored by git); updated `src/demo/live.py` (data and requests only), `dashboard/LIVE_DEMO.md`, `tests/live_demo/test_live_demo.py`, `.gitignore` (one line). The Streamlit page, its requirements and the launcher were moved to `_to_delete/live-demo-streamlit/`.

**Author action:** paste the two keys in the API KEYS section at the top of `dashboard/live_demo.html` (with Notepad) and open the page with a double click. Optional: empty `_to_delete/` (`live-demo-streamlit/`, `live-demo-preview.tar.gz`).

### 2026-12-04 (Fri) — author session, live demo simplified

**Done**
- At the author's request, the live demo page `dashboard/live_demo.html` (template `src/demo/live_demo_template.html`) is simpler for the presentation: no option to open a specific email by its key, no email keys or configuration codes, no help captions or tooltips, no reviewer analysis, improvement note or corrected reply, and no mentions of project phases.
- The requests to OpenAI and Anthropic, the technical check and the scoring are unchanged (the page's request code is untouched); `dashboard/LIVE_DEMO.md` describes the shorter page. No result, table or report changed.

### 2026-12-04 (Fri) — scheduled run, 18:09 CET

**Done**
- Run lock taken (`20261204T170920Z-6c0ed46b`). The existing ready virtual environment (hash `dafe2271e8d7bd6f`) was used read-only through `CAS_VENV`, because the VM's disk has little free space.
- Gates 0–11 `pass` or `degraded` (gates 3 and 4 `degraded`): the project is complete, so this run only checked that nothing changed. The `docs/` copies of the four plan documents match the Project versions.
- The pending author entries of 17:24–17:50 CET (live demo as a standalone HTML page) and of the simplified live demo were added to the log above, and their files were moved to `_to_delete/docs/`.

**Saved**
- No output or input of the memoria changed, so it was not rebuilt.
- Git: this run's `git-sync` commits the log entries and the author's live demo changes (`dashboard/live_demo.html`, which holds the API keys section, is excluded by `.gitignore`) and writes `vcs/repo.bundle`; the push result is recorded in `results/state/git_sync.json`.

**Decisions taken by the run:** none.

**Spend so far:** OpenAI USD 19.64 of the USD 30 cap; Anthropic USD 74.36 in December (cap USD 150 per month), USD 116.53 since the start of the project. No model calls in this run.

**Author action:** none required. Optional: empty `_to_delete/` and `_replay/` when convenient.

**Next:** the project is complete; later runs only check that nothing changed.
