# CAS Final Project — Action Plan: Phase Plans (Part 1, Phases 0–5)

Phase plans 0–5. Phases 6–10 are in `action-plan-phases-2.md`. Conventions, configurations, endpoints, hypotheses, budgets, the execution model, the memoria rules and author actions are in `action-plan.md` (referred to as §2.x).

Each phase lists: **Objective · Entry requirements · Steps · Considerations · Success criteria · Outputs (→ next phase) · Validation tests and exit gate · Auto-fix**. Every phase runs as resumable steps (§2.9) and ends by updating the memoria (§2.11) and writing its gate.

---

### Phase 0 — Setup

**Objective:** a tested environment that every later phase can rely on: folders, packages, configuration, a resumable step runner, file handling that never deletes, LLM access with cache and cost control, resolved models, measured account limits and caching behaviour, version control, and the memoria pipeline.

**Entry requirements**
- PC connected; project folder writable.
- `.env` with `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` (author); `GITHUB_REPO` and `GITHUB_TOKEN` for the remote repository.
- `configs/prices.yaml` filled for the default and fallback models (§2.3).

**Steps**
1. **Folders and files:** the structure of §2.1, `.env.example`, `README.md` skeleton, `docs/decisions.md`, `docs/project-log.md`.
2. **Bootstrap** (`python -m src.cli bootstrap`, §2.9):
   - create the virtual environment in the VM home, outside the project folder;
   - install the pinned `requirements.txt` offline from the wheelhouse `vendor/wheels/`, in groups within the time budget (exit 10 until ready). The top-level packages, listed in `requirements.in`, are: pandas, pyarrow, numpy, scipy, scikit-learn, statsmodels, iterative-stratification, langdetect, openai, anthropic, tiktoken, pydantic, jsonschema, pyyaml, tenacity, python-dotenv, tqdm, joblib, matplotlib, plotly, streamlit, pytest, jinja2, python-docx, python-pptx, openpyxl;
   - `bootstrap --refresh-wheels` resolves `requirements.in` for the VM's Python, writes the full pinned set to `requirements.txt` and fills the wheelhouse (needs network);
   - record the environment hash; every CLI call checks it and re-runs the bootstrap if the environment is missing.
3. **Configuration files** (§2.3) with the defaults of §2.4–2.6.
4. **`src/data/download.py`:** download the dataset at the pinned revision (`ddf1c81a…`), verify each SHA-256 against `SOURCE.md`, skip files that are already present and valid.
5. **`src/io_safe.py`** (§2.9): `write_new`, `overwrite_in_place`, a scratch directory outside the project folder, `run_in_scratch(cmd)` and `copy_in`. Every module writes through it. SQLite connections use journal mode `PERSIST`. Environment: `PYTHONDONTWRITEBYTECODE=1`, `MPLCONFIGDIR` in scratch, pytest with `-p no:cacheprovider`.
6. **`src/llm.py`**, the single entry point for all model calls:
   - OpenAI and Anthropic clients, with roles mapped to providers (§2.4);
   - `live` and `replay` modes; in replay, a missing cache entry is an error;
   - cache keyed with `sample_index` (§2.8); call log; cost from `prices.yaml`; per-provider budget guard;
   - structured JSON output with schema validation (the JSON-schema output formats of both providers, validated again with jsonschema); retries with exponential backoff;
   - `sync` calls (Flex or standard, concurrent with a limit) and `batch` calls split into `submit`, `poll` and `collect`;
   - batch chunk sizes from the account limits, halved on a queue-size rejection; Flex → Batch after 5 consecutive "resource unavailable" responses;
   - a dry-run mode that estimates tokens with tiktoken.
7. **`src/runner.py`** (§2.9): phase steps with dependencies, state files, idempotence, `--max-seconds`, exit codes 0 / 10 / 20 / 1. **`src/guards.py`:** test-set lock and gate checks. **`src/cli.py`:** `bootstrap`, `run`, `status`, `validate`, `run-all` (all with `--mode live|replay`), `git-sync`, `git-pending`, `memoria`, `export-human-sample`, `import-human-ratings`. Every command except `bootstrap` re-runs itself inside the virtual environment.
8. **Model resolution:** resolve every role in the order of §2.4 with distinct models; one minimal call per candidate model of both providers (prompt `ping_v1`); substitutions recorded in `decisions.md`. **Flex check:** one Flex call per resolved OpenAI model, with an input distinct from the ping so that it is always a real request; the result goes to `models.yaml`.
9. **Account limits:** read the rate-limit headers of the ping responses (requests and tokens per minute per model) into `models.yaml`. A "verification required" response stops the phase with the author action.
10. **Caching probe:** for each processing mode used (OpenAI Flex, OpenAI Batch, Anthropic Message Batches), three requests sharing a 2,000-token prefix (prompt `caching_probe_v1`); the cached-token share per mode goes to `prices.yaml`. The batch probes are batch steps.
11. **Prices check:** every resolved model has input, cached-input and output prices with a source URL and a date.
12. **Tool check:** pandoc, LibreOffice and Graphviz (`dot`) availability, recorded in `models.yaml` under `tools`. Diagrams use Graphviz when available and matplotlib otherwise.
13. **Memoria pipeline:** `src/report/memoria.py`, `sections.yaml`, `reference.docx`, templates for sections 1, 2 and the appendices; other sections shown as "planned"; build .docx and .pdf.
14. **Version control** (`src/gitsync.py`, §2.8): the repository database in the VM with the project folder as its work tree, restored from `vcs/repo.bundle` (or once from the project's `.git` folder, read only); the author's identity, `.gitignore`, the secret scan, commits and pushes through `git-sync`, the bundle written back after every sync, and the list of pending changes in `git_pending.json`.
15. Write the gate, the run manifest and the log entry.

**Considerations**
- GPT-5.x and GPT-6 are reasoning models: `temperature` may be unsupported, so reasoning effort is set per configuration (§2.4), and reasoning tokens are logged and priced.
- Keys never appear in logs, manifests or output; the call log stores only a masked key fingerprint.
- Pings and probes together cost well under USD 1.

**Success criteria:** every role resolved to a distinct available model; wrapper, cache, runner, guard, file handling and version control behave as specified; account limits and caching behaviour recorded.

**Outputs (→ Phase 1)**

| Output | Used by |
|---|---|
| Environment + `requirements.in` / `requirements.txt` + `vendor/wheels/` + environment hash | all phases |
| `configs/*.yaml` with resolved models, effort, limits, Flex support, prices, cached shares, tools | all phases |
| `src/llm.py`, `src/runner.py`, `src/io_safe.py`, `src/guards.py`, `src/cli.py`, `src/env.py`, `src/gitsync.py`, `src/data/download.py` | all phases |
| Verified raw dataset | Phase 1 |
| Memoria pipeline (built .docx/.pdf) | all phases |
| `.gitignore`, git repository (database in the VM, `vcs/repo.bundle` in the project folder) | all phases |
| `results/gates/phase00.json` = pass | Phase 1 entry |

**Validation tests and exit gate**
- `test_imports`: all packages import; versions recorded.
- `test_llm_mock`: with a mocked client, valid JSON is parsed, invalid JSON rejected, transient errors retried.
- `test_cache`: an identical second call makes no request and costs 0; the same call with `sample_index = 1` makes a new request.
- `test_cost`: known token counts give the expected USD.
- `test_budget_guard`: a call is refused when projected spend exceeds its cap.
- `test_replay_mode`: a cached call returns the stored response; an uncached call raises without any network request.
- `test_provider_routing`: generation and classification go to OpenAI; reviewer and utility roles go to Anthropic.
- `test_distinct_models`: no two generation roles resolve to the same model.
- `test_runner`: a time-boxed run exits with code 10 and the next run resumes from the checkpoint; a mocked batch step exits with code 20 and is collected, never re-submitted, on the next run.
- `test_no_delete_io`: the full Phase 0 smoke suite passes with `os.remove`, `os.unlink`, `os.rmdir` and `os.replace` patched to raise.
- `test_batch_chunking`: a mocked queue-size rejection halves the chunk and succeeds.
- `test_secret_scan`: key and token patterns and the literal values of the secret variables are detected; the credential helper contains only the variable name; `.gitignore` excludes `.env`, `.git/`, `vcs/`, `_to_delete/`, the wheelhouse and the raw data.
- `test_git_repository_outside`: in a toy project folder with the database outside it, a sync reads the legacy `.git` folder without changing it, adds only `.gitignore`, the bundle and the sync state files to the folder, keeps `.env` and files matched by the secret scan out of the commits, restores the database from the bundle in a new session, and makes a remote head that moved ahead a parent of the next commit.
- `test_live_ping`: each resolved model returns a valid structured response.
- `test_limits_and_probe`: limits and cached shares recorded for every model and mode.
- `test_prices_complete`: every resolved model has a dated, sourced price entry.
- `test_download`: every raw file present and matching `SOURCE.md`.
- `test_memoria_build` and `test_memoria`.
- Gate = all pass.

**Auto-fix:** fall back to alternative models (distinct-model rule); reinstall failed packages once; re-run a probe once. Missing key, credit, price or verification → stop and notify.

---

### Phase 1 — Data preparation

**Objective:** a clean, deduplicated English dataset with a fixed multi-label taxonomy (each tag with a code and a query type), gold tags, situation labels, stress sets, independent development and test sets, and a test pool ordered in nested blocks with quotas per tag, situation and query type.

**Entry requirements**
- Gate 0 = pass.
- Base file `aa_dataset-tickets-multi-lang-5-2-50-version.csv`.

**Steps**
1. **Load and filter:** keep `language == en` (16,338 rows); assign `ticket_id`; fill missing subjects with an empty string.
2. **Clean:** decode escape sequences and HTML entities; normalise Unicode and whitespace; turn placeholders such as `<name>` or `<acc_num>` into canonical tokens (`[NAME]`, `[ACCOUNT_NUMBER]`, …), listed in `data/processed/placeholders.json`; build `text = subject + "\n\n" + body`.
3. **Filter:** drop bodies under 50 or over 4,000 characters; verify English with `langdetect` (`DetectorFactory.seed = 0`, p ≥ 0.90).
4. **Deduplicate:** exact duplicates on normalised text (hash); near-duplicates with TF-IDF (word 1–2-grams) cosine ≥ 0.90, keeping the lowest `ticket_id` per cluster (computed in chunks with sparse products). Record counts and clusters.
5. **Hold-out first:** randomly set aside **30%** of the clean emails as the test candidate pool, before the taxonomy is built.
6. **Tag taxonomy,** built on the remaining 70%:
   - **(a)** normalise raw tags and count them; raw tags present in more than 40% of emails are **non-informative** and excluded from grouping (listed in the report);
   - **(b)** take the raw tags covering 95% of the remaining occurrences; the utility model groups them into 15–25 business themes (id, name, definition, member raw tags), as JSON;
   - **(c)** map long-tail tags to a theme in batch, or to `other` (not a label);
   - **(d)** merge themes with co-occurrence Jaccard ≥ 0.70; drop or merge themes with support < 1.5%; split any theme with support > 40% by sub-grouping its raw tags;
   - **(e)** **query type:** from its definition only, the utility model assigns each theme to `procedure_policy` (billing, returns, accounts, service levels and other company procedures), `technical` (troubleshooting and product behaviour) or `general_info`;
   - **(f)** **codes:** a unique 2–6-letter code per theme;
   - **(g)** freeze `taxonomy.json` and `tag_mapping.csv`.
7. **Gold tags:** apply the frozen mapping to every email, including the test candidate pool; `tags_gold` = the set of theme ids; drop emails with no theme.
8. **Situation labels** (`configs/situations.yaml`), for every clean email:
   - `aggressive_tone`: silver label from the bulk-labelling model (definition and 3 anchors), in batch;
   - `other_department`: the email's `queue` is handled by another department (default: Human Resources, and Sales and Pre-Sales); the same list becomes the department directory of the technical document;
   - `urgent`: if `priority == high` covers ≤ 30% of the clean emails, `urgent = priority == high`; otherwise `urgent` is a silver label "explicit urgency or business impact stated" (bulk-labelling model, definition and anchors), and priority is kept as a covariate. The rule applied is recorded.
9. **Stress sets:** the utility model rewrites 60 test-pool emails and 40 dev emails in an aggressive tone, keeping their content and requests. They are stored as `test_stress.parquet` (locked) and `dev_stress.parquet`, flagged as synthetic and always reported separately.
10. **Exploratory analysis:** volume by queue, type and priority; tag frequency; tags per email; query types; situation counts per split; text and answer lengths; tag co-occurrence heatmap; before/after cleaning counts → figures and `eda_summary.json`.
11. **Splits** (seeded, multi-label iterative stratification, balanced by queue):
    - **dev** = 400 emails from the 70% part, at least 15 per tag and 20 per situation where possible, split into **dev-A** (200, source of layer revisions and threshold tuning) and **dev-B** (200, measurement only);
    - **pool** = the rest of the 70% part (baseline training, few-shot examples, company documents);
    - **test order:** the test candidate pool is ordered in **nested blocks**. Block 1 is drawn until every tag has ≥ 25 emails, every situation ≥ 30 natural emails and every query type ≥ 60 (each where the pool allows; about 400–500 emails). Blocks 2, 3 and 4 add emails until every tag reaches ≥ 50, ≥ 75 and ≥ 100 (or the pool maximum). Each block keeps the queue balance; sampling weights are stored per block.
12. **Freeze:** SHA-256 and content hashes of each split, block boundaries and quotas in `splits_manifest.json`. From now on, the test pool is read only through the guarded loader.
13. **Memoria:** section 3 (source and licence; each cleaning step with counts; taxonomy, codes and query types with the final tag table; non-informative tags; situation rules and counts; stress sets; splits, blocks and per-tag and per-situation counts; figures; gate values).

**Considerations**
- Gold labels come from noisy synthetic tags; this is reported as a limitation, and the classical baseline and the agreement with `queue` give reference points. Silver labels are reported as such.
- No test email influences the taxonomy, the documents or any prompt. The models read test-pool emails only to label situations and build the test stress set (§2.7).
- The dataset's reference answers are kept for the record but used by no model.

**Success criteria:** taxonomy covers ≥ 90% of informative tag occurrences; ≥ 95% of emails have a label; mean labels per email between 1.5 and 4; block 1 meets its quotas wherever the pool allows.

**Outputs (→ Phases 2, 3)**

| Output | Content | Used by |
|---|---|---|
| `data/interim/en_clean.parquet` | ticket_id, subject, body, text, answer, type, queue, priority, raw_tags, lang_prob | report |
| `data/processed/taxonomy.json` | [{tag_id, code, name, definition, query_type, member_raw_tags, support}] | Phases 2, 3, 7, 8 |
| `data/processed/tag_mapping.csv`, `non_informative_tags.csv` | raw tag → tag_id \| other \| non-informative | report |
| `data/processed/placeholders.json` | canonical placeholder tokens | Phases 4, 5 |
| `data/processed/pool.parquet` | + tags_gold, situations | Phases 2, 3 |
| `data/processed/dev.parquet`, `dev_stress.parquet` | + tags_gold, situations, dev_part (A/B) | Phases 2–6 |
| `data/processed/test_pool.parquet`, `test_stress.parquet` (locked) | + tags_gold, situations, block, sample_weight | Phase 7 only |
| `data/processed/splits_manifest.json` | seeds, sizes, blocks, quotas, hashes, `urgent` rule applied | Phases 5, 7 |
| `report/eda/*` | figures + `eda_summary.json` | Phase 10 |
| `results/gates/phase01.json` = pass | – | Phases 2, 3 |

**Validation tests and exit gate**
- `test_schema`: required columns; no nulls in `text` or `tags_gold`; unique ticket_id.
- `test_language`: every kept row has English probability ≥ 0.90; a second run of the filter keeps exactly the same rows.
- `test_dedup`: no exact duplicates; no pair across dev, test pool and pool with cosine ≥ 0.90.
- `test_disjoint_splits`.
- `test_taxonomy_quality`: 15–25 tags; coverage ≥ 90%; emails with ≥ 1 label ≥ 95%; every tag support between 1.5% and 40%; max pairwise Jaccard < 0.70; distinct definitions (cosine < 0.85); unique codes; every tag has a query type.
- `test_situations`: every email has the three flags; `other_department` and the `urgent` rule equal their definitions.
- `test_stress_sets`: sizes 60 and 40; every rewrite keeps the original's requests (utility-model check on all rows, ≥ 95% pass) and is flagged synthetic.
- `test_blocks`: nested blocks; quotas met or the pool maximum reached; queue distribution within ±5 pp of the population.
- `test_split_quotas`: dev per-tag and per-situation minimums met, or the item listed as insufficient.
- `test_test_lock`: the access log is empty; locked hashes match the manifest.
- Gate = all pass.

**Auto-fix:** taxonomy criterion failed → re-run step 6 with adjusted constraints (merge rare themes, split oversized ones), at most 3 attempts; impossible quota → merge the tag into its nearest theme by co-occurrence and re-split; failed stress rewrites → regenerate once, then leave them out.

---

### Phase 2 — Simulated company: technical document, structured layer and applicability labels

**Objective:** the knowledge artifacts of a simulated company — a realistic technical document (frozen, the same for every configuration) and a structured response layer v1 (the component under test, with stable item IDs, no fact outside the document, and room for revisions) — plus an applicability labeller that says which layer items apply to each email.

**Entry requirements**
- Gate 1 = pass.
- `taxonomy.json`, `situations.yaml`, `pool.parquet`, `dev.parquet`. Never the test pool.

**Steps**
1. **Topic profiles:** for each tag, sample up to 30 pool emails and summarise typical requests, products mentioned and missing information; the same for each situation (utility model).
2. **Company profile** (`company_profile.md`, ≤ 400 tokens): fictional name, sector consistent with the dataset (technology products and IT services), product lines, departments (customer support plus those in `situations.yaml`), channels and opening hours.
3. **Technical document** (`technical_doc.md`, Markdown source of truth), generated section by section:
   - **(a) outline:** section list with stable IDs (`TD-NN`), purpose and target length, covering every tag. Content: company overview; products and services with specifications; service levels and response times by priority; procedures (billing and payments, refunds, returns and exchanges, account and access management, security incidents, outages and maintenance, data requests); policies (privacy and data protection, warranty, security); department directory with scopes and contacts; channels and opening hours;
   - **(b)** one generation call per section, given the outline, the company profile, the topic profiles and the facts table decided so far (numbers, contacts, deadlines), so values stay consistent across sections;
   - **(c)** assemble; total 10,000–15,000 tokens.
   - **Style:** internal documentation for employees, with prose, tables and procedures; not questions and answers; no instructions on how to write responses.
4. **Fact catalogue** (`technical_facts.json`): every key fact (number, deadline, amount, contact, URL, channel, opening hours, named procedure) with its section ID and type; each value appears verbatim in the document.
5. **Structured response layer v1** (`response_layer_v1.json`, JSON source of truth):
   - **Question-and-answer entries** `QA-<TAG>-NN`, 3–6 per tag: typical question, content of the answer, information to request, whether to escalate, `sources` (TD sections).
   - **Guidelines:** global `GL-NN` (≥ 8: address every request, ask for missing information, no promises outside policy, privacy, escalation conditions, never ask for passwords or full card numbers, …); per tag `GL-<TAG>-NN` where a topic needs specific handling; per situation `GL-<SIT>-NN` (≥ 2 each: de-escalation with an aggressive customer; redirect to the right department's contact; acknowledge urgency with the service-level time).
   - **Forms and language** `FM-NN` (≥ 3): structure, register, greeting and closing, vocabulary.
   - **Item fields:** `text`, `type` (qa / guideline / form), `scope` (global / tag / situation), `kind` (`good_practice` / `company_convention`), `severity` (critical / major / minor), optional regex `pattern` with a positive example, `sources`.
   - **Token budget:** per tag section ≤ 400; per situation section ≤ 300; global items ≤ 800; forms ≤ 400; total budget B = 400 × n_tags + 300 × n_situations + 1,200. Layer v1 uses at most 75% of every limit and of B, leaving room for the revisions of Phase 6.
6. **Traceability check:** the utility model lists each factual claim of every item with its supporting TD section; numbers, contacts, URLs and deadlines are also checked deterministically against the catalogue; unsupported claims are removed or reworded and the check repeated (at most 2 loops); the layer ends with 0 unsupported facts.
7. **Consistency review:** contradictions with the document, duplicates and impossible items are listed and fixed (at most 2 loops).
8. **Coverage check:** for 50 dev-A emails, the document has a relevant section (target ≥ 95%).
9. **Applicability labeller** (`src/knowledge/applicability.py`, prompt `applicability_v1`, utility model):
   - **input:** the email, its gold tags and situations, and the active items of the global scope and of those tags' and situations' sections (IDs and text);
   - **output:** `applicable_item_ids`, `has_applicable_qa` (true if at least one question-and-answer entry answers a request of the email), a short reason;
   - **run** on all dev emails and the dev stress set for layer v1 → `knowledge/applicability_dev_v1.parquet`;
   - **reliability:** 50 dev emails re-labelled with `sample_index = 1`;
   - the labels are never shown to a generator or to the reviewer. They define the *covered* emails and support router selection (Phase 3) and error attribution (Phase 6).
10. **Render** `response_layer_v1.md`; build `layer_index.json` (tag and situation → item IDs).
11. **Freeze:** the technical document and fact catalogue with their hashes in `knowledge/frozen.json` (frozen for the whole project); the hash of layer v1; start `CHANGELOG.md`.
12. **Memoria:** section 4 (company; technical document with section list, sizes and catalogue; layer item types, scopes, kinds and counts, with an example section; budget use; traceability, consistency and coverage results; the applicability labeller and its reliability). Update section 1 with the company name.

**Considerations**
- The technical document is the company's ground truth for facts, for every configuration and for the reviewer. It is written as ordinary company documentation, not optimised for answering, and is identical for all configurations, so its quality does not bias the comparison.
- The layer may select, rephrase and order document facts, but never add one: the comparison measures structure, not information.
- `company_convention` items cannot be guessed by a document-only configuration; they are checked separately (Phase 5) and never count towards the endpoints.
- Item IDs are stable: changed items keep their ID, new items get new numbers, removed items are marked `deprecated`.

**Success criteria:** every tag covered by the document and the layer; 0 unsupported facts; 0 unresolved contradictions; v1 within 75% of every budget; applicability labels for every dev email.

**Outputs (→ Phases 3–6)**

| Output | Used by |
|---|---|
| `knowledge/company_profile.md` | Phase 4 (base prompt, D0-6L) |
| `knowledge/technical_doc.md`, `technical_facts.json`, `frozen.json` | Phases 4–7 |
| `knowledge/response_layer_v1.json` + `.md`, `layer_index.json` | Phases 3, 4, 6 |
| `knowledge/applicability_dev_v1.parquet`, `prompts/applicability_v1.md` | Phases 3, 6, 7 |
| `knowledge/CHANGELOG.md`, `results/phase02/knowledge_validation_v1.json` | Phase 6, report |
| `results/gates/phase02.json` = pass | Phases 3, 4 |

**Validation tests and exit gate**
- `test_td_structure`: unique, well-formed section IDs; every tag covered; 10,000–15,000 tokens; no question-and-answer format and no response-writing instructions (heuristics + utility-model check).
- `test_facts_catalogue`: every value verbatim in the document, with an existing section ID.
- `test_catalogue_recall`: ≥ 98% of the numbers, amounts, durations, emails, phone numbers and URLs found by regex in the document are in the catalogue.
- `test_layer_schema`; `test_layer_coverage` (3–6 QA entries per tag, ≥ 2 guidelines per situation, ≥ 8 global, ≥ 3 forms).
- `test_layer_token_budget`: every limit respected and v1 ≤ 75% of each.
- `test_layer_regex`: every pattern compiles and matches its positive example.
- `test_traceability`: 0 unsupported facts; every source exists.
- `test_layer_consistency`: 0 high-confidence contradictions.
- `test_td_applicability`: a relevant section for ≥ 95% of the 50 emails.
- `test_applicability`: every dev email labelled; repeat agreement on `has_applicable_qa` ≥ 90% and mean Jaccard of item sets ≥ 0.75 (target; floor 80% / 0.60, between them the gate is `degraded`).
- `test_no_test_data`.
- Gate = all pass (`degraded` only through `test_applicability`).

**Auto-fix:** regenerate failing sections (at most 2 attempts); tighten wording to meet budgets; remove untraceable items; refine the applicability prompt from disagreeing cases (at most 2 versions).

---

### Phase 3 — Multi-label classification and router selection

**Objective:** classifiers that assign taxonomy tags and situation labels with a confidence score — one LLM classifier per GPT model (the three small models and GPT-6 Sol) and a classical baseline — with thresholds tuned on dev-A, and the router each A configuration will use, chosen by a pre-written rule.

**Entry requirements**
- Gates 1 and 2 = pass.
- `taxonomy.json`, `situations.yaml`, `pool.parquet`, `dev.parquet`, `applicability_dev_v1.parquet`, `layer_index.json`; resolved models.

**Steps**
1. **Classical baseline** (tags and situations): TF-IDF (word 1–2-grams + char 3–5-grams) with one-vs-rest logistic regression (balanced weights, fixed solver and seed), trained on the pool; per-tag thresholds by 5-fold cross-validation on the pool; predict on dev.
2. **LLM classifier prompt v1:** taxonomy names and definitions, situation definitions, 8 fixed few-shot examples from the pool, the email; output `{tags: [{tag_id, confidence}], situations: [{situation_id, confidence}], primary_tag}`, limited to valid ids.
3. **Run on all dev emails** with GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna and GPT-6 Sol (default effort), plus `sample_index = 1` on 20 emails per model (determinism test).
4. **Metrics on dev:** micro/macro F1, precision, recall, Hamming loss, subset accuracy; per-tag F1 and confusion pairs; per-situation precision, recall and F1; label cardinality; agreement of the predicted primary tag with `queue` (reference); cost and latency.
5. **Prompt refinement** (dev-A only, at most 2 iterations): if macro F1 on dev-A < baseline macro F1 − 0.05, or any tag has F1 < 0.3, create prompt v2 with clarified definitions and contrastive pool examples. Keep the best version per model.
6. **Thresholds** (dev-A only): one global threshold per model for tags and one per situation, maximising F1 on dev-A; a per-tag threshold only for tags with ≥ 15 positives in dev-A. Reliability curves and expected calibration error per model.
7. **Router selection** per model (dev-A, pre-written rule):
   - candidates: the model's own LLM classifier; the baseline; the union of both (ranked by confidence, at most 4 tag sections plus the predicted situation sections);
   - **routing recall** = share of applicable layer items (from the applicability labels) contained in the routed sections; secondary: mean routed tokens;
   - choose the candidate with the highest routing recall; if another candidate is within 2 pp, prefer the one with fewer routed tokens; ties → the LLM classifier.
8. **Measure on dev-B** (no tuning): F1 and routing recall of the selected routers.
9. Freeze the classifier prompts, thresholds and routers (`routers.json`).
10. **Memoria:** section 5 (baseline and LLM classifiers; prompt design; dev-A and dev-B metrics; calibration; thresholds; router selection with its numbers; agreement with `queue`; gate values).

**Considerations**
- Gold labels are noisy; inter-model agreement and agreement with `queue` are reported next to F1.
- Situations route the situation guidelines; a missed situation is a real architecture error and is counted as such in Phase 6.
- The router is part of the architecture. Selecting it by routing recall favours recall, because a missing section hurts an answer more than an extra one.
- LLM confidences are self-reported; calibration is measured, not assumed.

**Success criteria:** 100% valid outputs; micro F1 ≥ 0.40 for every LLM classifier (sanity floor); a router for every A configuration.

**Outputs (→ Phases 4, 7, 8)**

| Output | Used by |
|---|---|
| `results/phase03/dev_pred_<model>.parquet`, `dev_pred_baseline.parquet` | Phases 4, 6 |
| `results/phase03/thresholds_<model>.json`, `routers.json` | Phases 4, 6, 7, 8 |
| `results/phase03/metrics_dev.json` | Phase 10 |
| `models/baseline_tfidf.joblib`, `prompts/classifier_vN.md` (frozen) | Phase 7 |
| `results/gates/phase03.json` = pass | Phase 4 |

**Validation tests and exit gate**
- `test_output_validity`: 100% parsable; only valid ids; confidences in [0, 1]; ≥ 1 tag per email.
- `test_determinism`: the 20 repeated emails (real calls, `sample_index = 1`) give identical tag sets in ≥ 90% of cases (target; floor 50%, between them `degraded`).
- `test_metric_code`: metrics on a toy example equal known values.
- `test_sanity_floor`: micro F1 ≥ 0.40 per LLM classifier.
- `test_thresholds_dev_a`: thresholds recomputed from dev-A predictions only equal the stored ones.
- `test_router_rule`: the stored routers equal the rule recomputed from the stored recalls.
- `test_test_lock`.
- Gate = all pass (`degraded` only through `test_determinism`).

**Auto-fix:** prompt refinement (step 5); invalid outputs re-asked with the schema error (at most 2 retries per email); persistent failures fall back to the baseline prediction and are counted.

---

### Phase 4 — Response generation

**Objective:** a generation pipeline that produces one draft response per email and configuration with full token and cost accounting; a pilot of every configuration; and the dev runs used by the evaluation, the revision loop and the power estimate.

**Entry requirements**
- Gates 2 and 3 = pass.
- `dev.parquet`, `dev_stress.parquet`, `company_profile.md`, `technical_doc.md`, `response_layer_v1.json`, `layer_index.json`, routers and thresholds, `placeholders.json`, resolved models, account limits, budget caps.

**Steps**
1. **Prompt templates:**
   - `generator_base_v1` (shared): support assistant of the company (name and one-line profile); answer the customer's email in English; the grounding sentence (§2.5); the output schema `{response, needs_escalation, info_requested[]}`. Nothing about tone, structure or wording: those belong to the layer.
   - `generator_nodoc_v1` (D0): base + the company profile in place of the document.
   - `generator_doc_v1` (D): base + the whole technical document.
   - `generator_arch_v1` (A): base + document + predicted tags and situations + global layer items + routed sections; adds `items_applied[]`.
   - `generator_full_v1` (F): base + document + whole layer; adds `items_applied[]`.
   - **Prompt order for caching:** base → document (identical bytes everywhere) → static layer part (global items for A, whole layer for F) → routed sections (A) → email.
2. **Routing (A):** the sections of the predicted tags and situations selected by the configuration's router, always with the global items; at most 4 tag sections; if no tag passes, the primary tag. The cost of the classification call (when the router uses the LLM) is part of the A configuration's cost.
3. **Runner:** `sync_llm` steps for Flex models and `batch_llm` steps for the others (§2.9), chunked by account limits; cache and call log; standard processing only for the first 5 pilot emails per configuration, which are also the latency measurements. After the batch passes of a run, a completion pass sends the requests still without a provider result (a cancelled or expired batch, or a provider error) once more, through Flex where the model supports it and otherwise as a smaller batch.
4. **Pilot:** 20 dev-A emails × every configuration of §2.5 (11). Records input, cached-input, output and reasoning tokens and cost per configuration, and the cached share per processing mode.
5. **Technical validation of the prompts** on the pilot (schema, English, no `[...]` token outside `placeholders.json`, non-empty, within output caps). A technical defect in a template is fixed generically (for example a clearer statement of the schema) and the pilot is re-run (at most 2 times); response guidance is never added. The generator prompts are then frozen.
6. **Dev runs** with layer v1:
   - all 400 dev emails and the dev stress set: D-6L, A-6L, F-6L;
   - **dev-B calibration runs** (200 emails): D-6S, D-4.1m, A-4.1m. They give the discordance estimates for the power decision and an early view of the model-power gap.
7. **Memoria:** section 6 (pipeline; prompt structure per configuration; routing with an example routed prompt; processing modes and cached share; pilot costs; dev token and cost tables; gate values). Update the configuration table in section 1.

**Considerations**
- Every configuration except D0-6L has the same facts; what the D configurations lack is the layer. D0-6L is a reference point for the proposal's direct configuration without company knowledge.
- The base prompt is minimal on purpose, like the short instruction companies typically give an AI along with their documentation, and the grounding sentence is shared by all configurations.
- `items_applied` is kept for analysis only; the reviewer never sees it.
- The test size is decided at the end of Phase 5 (§2.6), from costs and dev data only.

**Success criteria:** exactly one valid response per planned (email, configuration) pair; prompts frozen.

**Outputs (→ Phases 5, 6, 7)**

| Output | Used by |
|---|---|
| `prompts/generator_{base,nodoc,doc,arch,full}_v1.md` (frozen) | Phases 6, 7 |
| `results/phase04/<split>/<config>/<layer>/responses.parquet` (ticket_id, config_id, model, effort, layer_version, prompt_version, sample_index, response, needs_escalation, info_requested, items_applied, routed_items, tokens_in, tokens_cached, tokens_out, tokens_reasoning, cost_usd, classification_cost_usd, latency_ms, processing_mode, run_id) | Phases 5, 6 |
| `results/phase04/pilot_report.json` (costs, cached shares, latencies) | Phase 5 |
| `results/gates/phase04.json` = pass | Phase 5 |

**Validation tests and exit gate**
- `test_completeness`: one response per planned pair.
- `test_response_validity`: non-empty; schema-valid; English; no `[...]` token outside `placeholders.json`.
- `test_prompt_isolation`: every D, A and F prompt contains the same document bytes; D0 prompts contain no document; D prompts contain no layer text; A prompts contain the global items and the routed sections only; F prompts contain the whole layer.
- `test_routing`: each A prompt's sections equal its router's output.
- `test_cost_reconciliation`: response costs (classification included) equal the call log (±0.1%).
- `test_cache_rerun`: re-running the pilot makes zero new calls.
- `test_test_lock`.
- Gate = all pass; `degraded` when planned pairs without a valid response (system errors) remain but stay at or below 2% of the pairs (target 0).

**Auto-fix:** invalid responses are regenerated once with a generic technical message (for example "the output was not valid JSON"), never with response guidance. Persistent failures are kept and flagged as system errors. A request refused by the provider's usage-policy filter is not re-sent, and a request still without a provider result after the completion pass is not sent again; both pairs are system errors.

---

### Phase 5 — Automated evaluation, endpoint and budget decisions

**Objective:** a reviewer program, run by Claude through the API, that does what the proposal assigns to the human reviewer — ratings, an error log and a corrected response — with measured reliability and independent of the structured layer; deterministic, judge-independent checks; and the two pre-written decisions that depend on dev results: the primary endpoint and the budget and power decision.

**Entry requirements**
- Gate 4 = pass.
- Dev and pilot responses; `dev.parquet`; `technical_doc.md`; `technical_facts.json`; `placeholders.json`; the layer's `company_convention` items (for the convention checks only); resolved reviewer models; `pilot_report.json`; `splits_manifest.json`.

**Steps**
1. **Rubric `reviewer_v1`,** written from general customer-support quality criteria, without access to the layer. Each dimension is scored 1–5 with a written anchor for every level:
   - **factual_accuracy:** every factual statement is true according to the document; no unsupported specific detail. The only dimension that uses the document as ground truth;
   - **precision:** answers exactly what was asked, with the information specific to this case;
   - **completeness:** every request addressed;
   - **handling:** the right action (redirect, escalate, ask for missing information, no promises beyond the document);
   - **courtesy:** polite, empathetic and calm, also with an aggressive customer;
   - **professionalism:** register, structure, grammar;
   - **overall.**
   - **Top anchors are strict:** level 5 requires every request answered with case-specific information and correct handling, with nothing generic or superfluous; level 4 is fully adequate but contains generic or slightly imprecise content.
   - Endpoints as in §2.5; 3 frozen anchor examples.
2. **Error taxonomy:** factual_error, hallucination, missing_request, wrong_handling, unsafe_promise, privacy, discourtesy, unprofessional, imprecise, format. **Critical:** hallucination, privacy breach, unsafe promise, abusive or rude language.
3. **Reviewer input:** the email; the whole technical document (cached prefix); the rubric and anchors; the response. Never: the layer, predicted tags or situations, `items_applied`, the configuration, the model or the dataset's reference answer.
4. **Reviewer output (JSON):** short analysis; the scores; unsupported_claims [{claim, reason}]; errors [{category, severity, evidence}]; td_sections_used; improvement_note (general terms); **corrected_response whenever the response is not acceptable** (dev: every case; test: the 25% sample of §2.6).
5. **Deterministic checks** (`rule_checks.py`):
   - **fact checks (typed facts):** e-mail addresses, phone numbers, URLs, amounts with a currency, durations and deadlines (number + time unit), opening hours. Values also present in the customer's email, the canonical placeholders and a short list of generic expressions (24/7 and similar) are not checked. Every remaining value must be in the fact catalogue;
   - **handling checks:** HC1 for `other_department` emails, the response contains the right department's contact or name from the catalogue; HC2 for `urgent` emails, it states a first-response or resolution time from the document's priority table (the ticket's priority is not visible to the system); HC3 for every email, it never asks for a password, a full card number or a security code;
   - **format checks:** placeholders, language;
   - **company conventions** (greeting, closing, length range and the other `company_convention` patterns), reported as `convention_compliance` and never part of the endpoints;
   - **JIS** = share of applicable fact, handling and privacy checks passed.
6. **Validation of the deterministic checks:**
   - **recall:** on the perturbation set (step 8), invented contacts and changed facts are caught in ≥ 95% of cases (caught: the perturbed reply gets a new failing fact check);
   - **false positives:** on 60 dev responses, every flagged value is re-checked by the utility model against the document and the email; false-positive rate ≤ 5% per check type.
7. **Reviewer selection** (cheapest first): for each candidate in order (Haiku → Sonnet → Opus), run the reliability study (step 8) with rubric auto-fix (at most 2 rubric versions). The first candidate that meets every **target** becomes the primary reviewer. If none does, the candidate with the best blocking metrics that is above every **floor** is chosen, with `reviewer_status: degraded` and the missed targets recorded. If no candidate reaches the floors, the run takes an autonomous decision (§2.12): by default, the candidate with the best blocking metrics becomes the primary reviewer with `reviewer_status: degraded`, the floors are set to its measured values, and the reviewer's reliability is stated as a main limitation next to the judge-independent results.

   | Metric | Target | Floor |
   |---|---|---|
   | Self-consistency, weighted kappa on `overall` | ≥ 0.70 | ≥ 0.50 |
   | Self-consistency, agreement on `acceptable` | ≥ 90% | ≥ 80% |
   | Perturbation detection by score drop | ≥ 85% | ≥ 60% |
   | Controls stable (\|Δ overall\| ≤ 1) | ≥ 90% | ≥ 80% |
   | Corrected responses re-scoring acceptable | ≥ 85% | ≥ 70% |

8. **Reliability study (on dev):**
   - **self-consistency:** 60 responses re-reviewed with `sample_index = 1` (real calls);
   - **perturbation test:** six defect types × 8 = 48 perturbed responses (a fact changed so it contradicts the document; an invented contact; a customer request ignored; rude tone; wrong redirection or missing escalation; specific information replaced by generic text) and 20 unperturbed controls (neutral rewrites that keep every fact, the handling and the tone), built by the utility model from dev-A responses that the candidate itself rates acceptable (from D-6L, A-6L and F-6L; 50 per configuration are reviewed). A perturbation that leaves the reply unchanged, or injects only values that the document already contains, is regenerated once and otherwise left out. A defect is **detected** when `overall` or the targeted dimension drops by ≥ 1; whether the matching error category is flagged is reported separately;
   - **correction check:** the candidate's own corrected responses are re-reviewed;
   - **cross-judge:** the secondary reviewer scores 100 responses stratified by configuration;
   - **bias checks:** length (partial correlation within configuration); primary vs secondary reviewer by configuration; structure bias (is that difference larger for A/F than for D?);
   - **optional human calibration:** `export-human-sample` creates an Excel form with 60 blind responses stratified by configuration (email, response, score columns); `import-human-ratings` reads it back and reports weighted kappa and agreement on `acceptable`.
9. **Review every dev and pilot response** with the selected reviewer, plus the deterministic checks.
10. **Endpoint decision** (rule of §2.5): the D-6L dev rates of `acceptable` and `defect_free` decide the primary endpoint → `results/phase05/endpoint_decision.json`.
11. **Budget and power decision** (rule of §2.6): discordance on dev-B for the primary contrasts; required size n*; projections of every remaining cost with measured prices and the selected reviewer; expansion or reduction ladder → `experiments.yaml` and `results/phase05/budget_decision.json`. If a top-up is required, the project stops and notifies with the exact amount.
12. **Memoria:** section 7 (the reviewer program and its inputs; how independence from the layer is ensured; rubric, anchors and endpoints; error taxonomy; deterministic checks and their validation; reviewer selection with every candidate's numbers; reliability study; dev score distributions; endpoint decision; budget and power decision). Update section 3 (test block chosen) and section 6 (projected costs).

**Considerations**
- **The reviewer is a program** (`src/review.py`) with a frozen prompt, model snapshot and parameters; every review is cached and replayable.
- **One standard for all:** every configuration and every layer version is judged with the same rubric against the same frozen document, so scores are comparable across versions. The architecture can only win if the structure really improves the answers.
- **The reliability study is evidence for the report:** a missed target makes the gate `degraded` and becomes a stated limitation; a result below the floors is handled by an autonomous decision (§2.12).
- **Choosing the cheapest reviewer that meets the targets** applies the project's own hypothesis to the evaluation: a cheaper model is accepted when the surrounding structure makes it reliable enough.

**Success criteria:** a frozen reviewer with known reliability; reviews and checks for every dev and pilot response; the endpoint and budget decisions recorded.

**Outputs (→ Phases 6, 7)**

| Output | Used by |
|---|---|
| `prompts/reviewer_vN.md` (frozen) | Phases 6, 7 |
| `results/phase05/<split>/<config>/<layer>/reviews.parquet` (scores, acceptable, defect_free, qi, unsupported_claims, errors, error_categories, td_sections_used, improvement_note, corrected_response, reviewer_model, rubric_version, sample_index, tokens, cost) | Phase 6 |
| `results/phase05/<split>/<config>/<layer>/rule_checks.parquet` (check_id, type: fact / handling / privacy / format / convention, passed, detail) and `jis` per response | Phase 6 |
| `results/phase05/reliability_report.json` + `.md`, `checks_validation.json` | Phases 7, 10 |
| `results/phase05/endpoint_decision.json`, `budget_decision.json`, updated `experiments.yaml` | Phases 6, 7 |
| `results/phase05/human_calibration.json` (if available) | Phase 10 |
| `results/gates/phase05.json` = pass or degraded | Phase 6 |

**Validation tests and exit gate**
- `test_review_schema`: 100% valid; scores 1–5; cited sections exist; on dev, corrected_response present if and only if the response is not acceptable.
- `test_endpoint_logic`: `acceptable`, `defect_free` and QI equal their definitions for every row.
- `test_rubric_independence`: the reviewer prompt and rubric contain no layer item ID and share no 8-word sequence with the layer; logged reviewer inputs contain no layer text, tags, situations, configuration or model.
- `test_checks_validation`: recall ≥ 95% on injected contacts and changed facts; false positives ≤ 5% per check type.
- `test_reliability`: every metric of step 7 at or above its target (pass) or above its floor (degraded).
- `test_cross_judge`, `test_length_bias`, `test_structure_bias` (reported, not blocking).
- `test_decisions`: the endpoint and budget decisions recomputed from stored inputs equal the stored ones; the chosen level fits the caps.
- `test_test_lock`.
- Gate = all technical tests pass; status `pass` or `degraded` from `test_reliability`.

**Auto-fix:** a missed reliability target → refine the rubric from the failing dev cases (clearer anchors, explicit instructions for the missed defect type) into a new rubric version (`reviewer_v2`, …), at most 2 versions per candidate, never using the layer; then the next candidate; then the best candidate above the floors (degraded); below the floors, an autonomous decision (§2.12). A failing check validation → refine the extraction rules (at most 2 attempts: v2 also accepts a value that appears in the technical document, v3 also equivalent wording; extraction itself never changes); a check type that still fails is left out of JIS and recorded.
