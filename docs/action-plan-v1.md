# CAS Final Project — Action Plan

**Project:** Generative AI Architecture for Classifying and Responding to Business Emails
**Author:** Jorge de Santiago · CAS in Artificial Intelligence (Lugano)
**Version:** 1.0 · 2026-11-23
**Based on:** Final Project Proposal (`CAS Project Jorge de Santiago.pdf`). The CAS project guide was not available when this plan was written; the plan will be aligned with it (report format, required sections, deadlines) once it is added.

---

## 1. Guiding principles

1. **Everything is automated.** The author has no time for manual review or other long manual work. Every step, including what the proposal calls "human evaluation", is done by a program. The author's role is limited to short decisions (approve, choose, sign off) of a few minutes each.
2. **The human reviewer becomes an automated review agent.** The 1–5 rating, error log and corrected response from the proposal are produced by a separate LLM "reviewer" with a fixed rubric. This is documented as a design decision and as a limitation in the report, and its reliability is measured (Phase 5).
3. **Small and cheap by design.** Only a sample of emails is used for LLM experiments, models are called through an API (no local GPU models), results are stored in light files (CSV/Parquet + SQLite), and API responses are cached so nothing is paid for twice.
4. **Reproducible.** Fixed random seeds, a fixed dataset revision, versioned prompts and knowledge documents, a configuration file per experiment, and a log of every model call (model, tokens, cost, time).
5. **No overfitting to the test set.** The test set is frozen early and used only once, at the end. The knowledge document is revised only from development-set errors.
6. **Compare architectures, not models.** The key comparison is a *small model inside a structured architecture* versus *a model alone*, including a larger model alone.

---

## 2. Project folder structure (on the local PC)

```
CAS Final Project/
├── data/
│   ├── raw/                 # original dataset, never edited (done)
│   ├── interim/             # cleaned, deduplicated English emails
│   └── processed/           # final dev/test splits + tag taxonomy
├── knowledge/               # simulated company profile, knowledge_v1.md, v2, ..., CHANGELOG.md
├── prompts/                 # versioned prompt templates (classifier, generator, reviewer, reviser)
├── configs/                 # experiment configurations (models, sample sizes, seeds)
├── src/                     # Python code, one module per phase
├── results/                 # run outputs, results.sqlite, cost logs, cache
├── dashboard/               # Streamlit app
├── report/                  # figures, tables, report drafts
├── docs/                    # this plan, decisions log
├── .env                     # API key (created by the author, never shared or committed)
├── requirements.txt
└── README.md                # how to reproduce every step
```

---

## 3. Phases and steps

### Phase 0 — Setup (prerequisite)

| # | Step | Output |
|---|---|---|
| 0.1 | Create the folder structure above. | Folders |
| 0.2 | Set up the Python environment and `requirements.txt` (pandas, scikit-learn, LLM client SDK, streamlit, plotly, pyyaml, tiktoken or equivalent). | Working environment |
| 0.3 | Choose the LLM provider and models: one **small model** (generator/classifier), one **larger model** (comparison baseline), and a **reviewer model** from a different model family where possible (reduces self-preference bias). | Decision recorded in `docs/decisions.md` |
| 0.4 | The author puts the API key in `.env` (Claude does not handle keys). Check that the API is reachable from where the scripts will run. | Connectivity test passed |
| 0.5 | Build a shared LLM wrapper: retries, response cache, JSON output validation, and a call log with tokens and estimated cost. | `src/llm.py` |
| 0.6 | Initialise a git repository for version control (requires allowing file deletion in the project folder, as git needs it). | Versioned project |

### Phase 1 — Data preparation

| # | Step | Output |
|---|---|---|
| 1.1 | Select the base file (proposed: `aa_dataset-tickets-multi-lang-5-2-50-version.csv`) and keep English rows only (16,338). | Filtered dataset |
| 1.2 | Cleaning: strip HTML/escape characters, fix whitespace and encoding, detect placeholders (e.g. `<name>`), drop empty or very short bodies, check that rows are really English. | `data/interim/clean.parquet` |
| 1.3 | Deduplication: exact duplicates (subject + body hash) and near-duplicates (TF-IDF cosine similarity above a threshold). | Deduplication report (counts) |
| 1.4 | Normalisation: consistent casing for labels, a single `text` field (subject + body), unique ticket IDs. | Normalised dataset |
| 1.5 | Exploratory data analysis for the report: volume by queue, type, priority; tag frequencies; tags per email; text length; answer length. | Figures + tables in `report/` |
| 1.6 | **Tag taxonomy.** The 8 free-text tag columns contain many variants. Automatically build a fixed set of ~15–25 thematic tags: frequency analysis, merging of synonyms (embedding similarity + LLM-assisted grouping), mapping every original tag to a taxonomy tag or "other". Author approves the final list (≈10 min). | `data/processed/taxonomy.json` + mapping table |
| 1.7 | Gold multi-label annotations: map each email's original tags to the taxonomy. These are the reference labels for classification. | Labelled dataset |
| 1.8 | Sampling and split, stratified by queue and tag coverage: **development set ≈ 300 emails**, **test set ≈ 400 emails**, plus a larger pool for the cheap classical baseline. Fixed seed. | `dev.parquet`, `test.parquet` |
| 1.9 | Freeze the test set: store its SHA-256 hash; no script reads it until Phase 7. | Frozen test set |

### Phase 2 — Simulated company and business knowledge

| # | Step | Output |
|---|---|---|
| 2.1 | Define the simulated company to fit the dataset (e.g. a technology/IT services provider with technical support, billing, returns, outages, sales and HR enquiries). | `knowledge/company_profile.md` |
| 2.2 | Generate knowledge document **v1** automatically from the development set's topic profile: short, consistent policies, procedures and standard solutions, organised **by taxonomy tag/queue**. Every rule gets an ID (e.g. `R-BILL-03`) so compliance can be checked rule by rule. Examples: refund windows, SLA by priority, escalation paths, security/data-privacy rules, outage communication, what must never be promised. | `knowledge/knowledge_v1.md` |
| 2.3 | Automatic consistency check of v1 (contradictions, missing tags, duplicate rules), then author sign-off (≈15 min skim). | Approved v1 |
| 2.4 | Start `knowledge/CHANGELOG.md` to record every later revision and its reason. | Changelog |

### Phase 3 — Multi-label classification

| # | Step | Output |
|---|---|---|
| 3.1 | **Classical baseline:** TF-IDF + one-vs-rest logistic regression (very cheap; shows what is possible without an LLM). | Baseline model + scores |
| 3.2 | **LLM classifier (small model):** zero/few-shot prompt with the taxonomy and definitions, JSON output with tags and a confidence per tag. | `src/classify.py` |
| 3.3 | Optional: same classifier with the larger model, to measure what model power adds to classification. | Comparison |
| 3.4 | Evaluate on the development set: micro/macro F1, precision, recall, Hamming loss, per-tag F1, confusion between tags. Tune the prompt on development only. | Classification report (dev) |
| 3.5 | Calibrate confidence thresholds per tag (used later for the "automatic sending" scenario). | Thresholds file |

### Phase 4 — Response generation (system configurations)

Configurations compared on the same emails:

| ID | Configuration | Classification | Knowledge | Model |
|---|---|---|---|---|
| C0 | Direct, small model | No | None | Small |
| C1 | Direct, large model | No | None | Large |
| C2 | Full knowledge | Yes (tags in prompt) | Whole document | Small |
| C3 | Routed knowledge | Yes | Only the sections for the predicted tags | Small |
| C4 *(optional)* | Routed knowledge, large model | Yes | Routed sections | Large (upper bound) |

| # | Step | Output |
|---|---|---|
| 4.1 | Prompt templates per configuration (same tone and format instructions for all, only the knowledge/classification parts differ). | `prompts/` |
| 4.2 | Knowledge routing: select document sections from predicted tags (C3). | `src/retrieve.py` |
| 4.3 | Generation pipeline: batch processing, caching, logging of input/output tokens and cost per email and configuration. | `src/generate.py` |
| 4.4 | **Pilot run on 20 development emails** with all configurations: check outputs, measure tokens and compute a reliable budget estimate for the full experiment before spending more. | Pilot report + budget |

### Phase 5 — Automated evaluation (replaces manual human review)

| # | Step | Output |
|---|---|---|
| 5.1 | Evaluation rubric: **rule accuracy** (compliance with knowledge rules, cited by rule ID), **writing quality** (clarity, tone, completeness, structure), **overall score 1–5**, **acceptable** = overall ≥ 4 and no critical rule violation. | `prompts/reviewer_v1.md` |
| 5.2 | **Error taxonomy** for the error log: wrong policy, invented information (hallucination), missing step, wrong escalation, wrong tone, unsafe promise, ignores part of the request, formatting. | Error categories |
| 5.3 | Automated reviewer agent: receives the email, the knowledge document (as the company ground truth), the dataset reference answer (for content coverage only) and the response; returns scores, error list and a **corrected response** when the score < 4. Blind to the configuration; temperature 0; JSON output. | `src/review.py` |
| 5.4 | Deterministic checks alongside the reviewer: placeholders left in text, wrong language, length limits, forbidden phrases/promises defined in the knowledge document. | Rule-check results |
| 5.5 | **Reliability of the reviewer** (needed to justify replacing humans): re-score a subset to measure self-consistency; score a subset with a second reviewer model and measure agreement (Cohen's kappa / Spearman); check for position and length bias. | Reliability report |
| 5.6 | *Optional, only if 15 minutes are ever available:* the author rates 20–30 responses to compare against the reviewer. If not done, it is stated as a limitation. | Optional validation |

### Phase 6 — Knowledge revision loop (development set only)

| # | Step | Output |
|---|---|---|
| 6.1 | Run C2/C3 (and C0/C1 as reference) on the development set with knowledge v1; review automatically. | Dev results v1 |
| 6.2 | Automatic error analysis: group errors by tag, tag combination, rule ID and error category; find gaps and ambiguous rules. | Error analysis report |
| 6.3 | Automated reviser: proposes precise changes to the knowledge document (add, clarify or fix rules) based only on development errors. Changes are applied automatically and recorded in the changelog. | `knowledge_v2.md`, changelog entry |
| 6.4 | Re-run on the development set with v2, compare with v1. Repeat up to **3 iterations** or until improvement stops (e.g. < 2 points in acceptance rate). | v1 → v2 → v3 evolution |
| 6.5 | Freeze the final knowledge version. | Final knowledge document |

### Phase 7 — Final evaluation on the test set (run once)

| # | Step | Output |
|---|---|---|
| 7.1 | Verify the test set hash, then run classification and all configurations on the test set with the frozen final knowledge, and also with v1 (to measure the effect of revision on unseen emails). | Test results |
| 7.2 | Automated review of all test responses with the same reviewer version. | Scores, errors, corrections |
| 7.3 | Metrics per configuration: mean score, % acceptable, rule accuracy, writing quality, error rates by category, results by tag and tag combination, tokens and **cost per email and per acceptable response**, latency. | Results tables |
| 7.4 | Statistics: bootstrap 95% confidence intervals; paired tests between configurations on the same emails (Wilcoxon for scores, McNemar for acceptable/not acceptable). | Significance results |

### Phase 8 — Analysis dashboard

| # | Step | Output |
|---|---|---|
| 8.1 | Streamlit app reading `results.sqlite`: filters by configuration, knowledge version and dataset split. | `dashboard/app.py` |
| 8.2 | Views: metrics by tag and tag combination, case volume, acceptance rate, score distributions, error categories, evolution across knowledge versions, cost vs quality, classification performance per tag. | Dashboard |
| 8.3 | Email drill-down: email, predicted tags, each configuration's response, reviewer scores, errors and corrected response. | Case viewer |
| 8.4 | Export key charts as images for the report. | `report/figures/` |

### Phase 9 — Analysis and business implications

| # | Step | Output |
|---|---|---|
| 9.1 | Answer the research questions: which query types benefit from knowledge and feedback, where the architecture does not justify its cost, where errors persist. | Findings |
| 9.2 | Test the hypothesis directly: small model + architecture (C2/C3) vs large model alone (C1) on quality **and** cost. | Hypothesis verdict |
| 9.3 | Automatic-sending simulation: for each tag, at what confidence threshold would responses be safe to send without review, and what share of emails that covers. | Auto-send analysis |
| 9.4 | Theoretical sections: orchestrator with several knowledge sources and APIs; information control based on the sender. | Report text |

### Phase 10 — Report and deliverables

| # | Step | Output |
|---|---|---|
| 10.1 | Report draft built from the daily log and results: introduction, related work, hypothesis, data, architecture, methodology, results, discussion, limitations (synthetic dataset, automated reviewer, sample size), business implications, conclusion. Adapt to the CAS guide format. | Report |
| 10.2 | Reproducibility package: README with one command per phase, configs, seeds, requirements, dataset provenance (`SOURCE.md`). | Reproducible prototype |
| 10.3 | Final deliverables check against the proposal: prototype, prepared dataset, documented knowledge base, evaluation dashboard. | Checklist |
| 10.4 | Presentation slides and dashboard demo (if required by the CAS guide). | Presentation |

---

## 4. Author's time (manual work kept to a minimum)

| When | Task | Time |
|---|---|---|
| Phase 0 | Choose provider/models and budget; add API key to `.env` | ~15 min |
| Phase 1 | Approve the tag taxonomy | ~10 min |
| Phase 2 | Skim and approve knowledge v1 | ~15 min |
| Phase 4 | Approve the budget after the pilot | ~5 min |
| Phase 10 | Read and adjust the report | as needed |

Everything else runs automatically.

---

## 5. Main risks and mitigations

| Risk | Mitigation |
|---|---|
| The automated reviewer is biased or unreliable | Different model family from the generator, fixed rubric, blind scoring, self-consistency and cross-reviewer agreement measured; limitation stated |
| Synthetic dataset: reference answers do not follow the simulated company's policies | Knowledge document is the ground truth for rule accuracy; reference answers used only for content coverage |
| Direct configurations cannot know company rules | Intended: this is exactly what the experiment measures; writing quality is reported separately for a fair comparison |
| API cost grows | Samples kept small, response caching, routed knowledge, pilot-based budget before full runs |
| API not reachable from the automation environment | Connectivity test in Phase 0; fallback to running scripts in the author's own Python |
| Overfitting the knowledge document | Revisions from development errors only; test set frozen and hashed |

---

## 6. Decisions pending

1. LLM provider and the three models (small, large, reviewer), plus maximum budget.
2. CAS project guide and deadline (to align report format and schedule).
3. Confirm base file: largest version, English only.
