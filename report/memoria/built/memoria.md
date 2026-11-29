---
title: "Generative AI Architecture for Classifying and Responding to Business Emails"
subtitle: "Project memoria (technical documentation)"
author: "Jorge de Santiago - CAS in Artificial Intelligence (Lugano)"
---


# 1. Overview

## Problem and hypothesis

Companies increasingly give a language model their internal documentation and let it answer customer emails. This project tests whether the usefulness and efficiency of such a solution depend only on the power of the model, or whether an architecture around a cheaper model can match a stronger one. The architecture combines specific knowledge (a structured response layer on top of the company's technical document), the classification of each email into topics and situations, and an evaluation and revision loop.

The primary hypothesis (H1) states that, where a model-power gap exists, a small GPT model with the architecture is non-inferior to the strong GPT model that only has the company's technical document, at a lower cost per acceptable response. Six further hypotheses cover the value of the structured layer over the document alone (H2), the effect of revising the layer from detected errors (H3), the value of classification-based routing (H4), the reduction of the dependence on model power (H5), the consistency of responses (H6) and where the architecture helps most (H7).

## Architecture

Every configuration receives the same base prompt and the same frozen technical document of a simulated company (except the reference configuration D0-6L, which receives only the company profile). The architecture configurations (A) add the classification of the email into taxonomy tags and situations, and the sections of the structured response layer routed by that classification, together with the layer's global items. The whole-layer configuration (F) receives the full layer without classification. Responses are judged by an automated reviewer program run by a Claude model, which sees only the email, the technical document, the rubric and the response, and by deterministic checks that do not depend on any judge.

## Configurations

| Configuration | Role | Reasoning effort | Technical document | Classification | Structured layer |
|---|---|---|---|---|---|
| D0-6L | gen_small_gpt6 (gpt-6-luna) | minimum | no | no | none |
| D-4.1m | gen_small_gpt4 (gpt-4.1-mini-2025-04-14) | minimum | yes | no | none |
| D-5.4m | gen_small_gpt5 (gpt-5.4-mini-2026-03-17) | minimum | yes | no | none |
| D-6L | gen_small_gpt6 (gpt-6-luna) | minimum | yes | no | none |
| D-6S | gen_strong (gpt-6-sol) | default | yes | no | none |
| D-6S-min | gen_strong (gpt-6-sol) | minimum | yes | no | none |
| A-4.1m | gen_small_gpt4 (gpt-4.1-mini-2025-04-14) | minimum | yes | yes | routed |
| A-5.4m | gen_small_gpt5 (gpt-5.4-mini-2026-03-17) | minimum | yes | yes | routed |
| A-6L | gen_small_gpt6 (gpt-6-luna) | minimum | yes | yes | routed |
| F-6L | gen_small_gpt6 (gpt-6-luna) | minimum | yes | no | whole |
| A-6S | gen_strong (gpt-6-sol) | default | yes | yes | routed |

The small models are GPT-4.1 mini, GPT-5.4 mini and GPT-6 Luna, and the strong model is GPT-6 Sol; the role column shows the snapshot resolved in Phase 0. The generators are all OpenAI GPT models and every evaluation and utility task uses Anthropic Claude models, so no generator is judged by its own model family.

## How to run the project

All commands run from the project folder in the Linux shell of the PC:

| Command | Purpose |
|---|---|
| `python3 -B -m src.cli bootstrap` | build the virtual environment offline from `vendor/wheels/` |
| `python3 -B -m src.cli run <phase>` | advance a phase for at most 150 seconds |
| `python3 -B -m src.cli status` | current phase, gates, steps and spend |
| `python3 -B -m src.cli validate <phase> --mode replay` | re-run a phase's validation offline from the cache |
| `python3 -B -m src.cli run-all --mode replay` | reproduce every phase offline |
| `python3 -B -m src.cli git-sync` | commit and push the project history |

`run` exits with 0 when the phase is done and its gate is written, 10 when it should be called again, 20 when it is waiting for provider batches, and 1 when it failed after its automatic fixes.


# 2. Environment and reproducibility

## Objective

Phase 0 builds an environment that every later phase can rely on: the folder structure, a pinned Python environment, the configuration files, a single wrapper for every model call with a response cache and cost control, a resumable step runner, file handling that never deletes, the resolved models with their account limits, the measured prompt-caching behaviour, and the pipeline that builds this memoria.

## Execution environment

The code runs in the Linux shell of the author's PC (Python 3.10.12), against the project folder. The virtual environment lives in the VM home, outside the project folder, and is rebuilt at the start of each session from a wheelhouse of the 26 top-level packages and their pinned dependencies (`requirements.txt`, `vendor/wheels/`), installed offline. The environment hash is `dafe2271e8d7bd6f`; every CLI call checks it and rebuilds the environment if it is missing.

Each shell call lasts at most 180 seconds and a process started in the background does not outlive its call, so every long job is split into resumable steps: one `run` call advances a phase for at most 150 seconds and exits with a status. A scheduled task calls the CLI every 120 minutes; each scheduled run verifies the completed phases, continues the phase in progress or starts the next one, builds this memoria and commits the changes.

## Execution model

Each phase is an ordered list of named steps with declared inputs, outputs and dependencies. A step is `local` (pure code), `sync_llm` (Flex or standard calls, concurrent with a limit of 4, checkpointed) or `batch_llm` (OpenAI Batch API or Anthropic Message Batches, as submit, poll and collect). The state of every step is stored in `results/state/phaseNN.json`; a completed step is skipped, a partial step resumes from its checkpoint, and a submitted batch is never re-submitted, only polled and collected. A batch rejected for queue size is halved and re-submitted (at most 4 times); after 5 consecutive "resource unavailable" responses in Flex, a step switches to the Batch API.

## File handling

Outputs are new files or files overwritten in place: nothing is deleted, renamed over or moved inside the project folder. SQLite databases use journal mode PERSIST, and the tools that create lock or temporary files (pandoc, LibreOffice, pytest, matplotlib) run in a scratch directory outside the project folder, with their results copied in.

## Model wrapper, roles and providers

Every model call goes through `src/llm.py`. Generation and classification (the system under test) go to OpenAI GPT models; review and utility tasks go to Anthropic Claude models. Phase 0 resolved each role in table order, with distinct models for the generation roles:

| Role | Provider | Resolved model | Candidates |
|---|---|---|---|
| gen_small_gpt4 | openai | gpt-4.1-mini-2025-04-14 | gpt-4.1-mini, gpt-4o-mini |
| gen_small_gpt5 | openai | gpt-5.4-mini-2026-03-17 | gpt-5.4-mini, gpt-5.1, gpt-5.6-luna |
| gen_small_gpt6 | openai | gpt-6-luna | gpt-6-luna, gpt-5.6-luna |
| gen_strong | openai | gpt-6-sol | gpt-6-sol, gpt-6.1-sol |
| classification | openai | per configuration | per configuration |
| utility | anthropic | claude-sonnet-5-5 | claude-sonnet-5-5, claude-opus-5-5 |
| bulk_label | anthropic | claude-haiku-5-5 | claude-haiku-5-5, claude-sonnet-5-5 |
| reviewer | anthropic | claude-haiku-5-5 | claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5 |
| reviewer_secondary | anthropic | claude-opus-5-5 | claude-opus-5-5, claude-sonnet-5-5 |

Every role resolved to its default model.

Each resolved model answered a minimal structured call (prompt `ping_v1`). The account limits were read from the rate-limit headers of those responses:

| Model | Requests per minute | Tokens per minute |
|---|---|---|
| claude-haiku-5-5 | 4000 | 2400000 |
| claude-opus-5-5 | 4000 | 2400000 |
| claude-sonnet-5-5 | 4000 | 2400000 |
| gpt-4.1-mini | 5000 | 2000000 |
| gpt-5.4-mini | 5000 | 2000000 |
| gpt-6-luna | 5000 | 2000000 |
| gpt-6-sol | 5000 | 1000000 |

Flex processing support of the resolved OpenAI models: gpt-4.1-mini-2025-04-14 not supported; gpt-5.4-mini-2026-03-17 supported; gpt-6-luna supported; gpt-6-sol supported. Models without Flex use the Batch API for non-interactive calls.

## Prompt caching

The static part of every prompt comes first, so repeated prefixes are served from the providers' prompt caches. For each processing mode, three requests sharing a prefix of about 2000 tokens measured the share of input tokens read from the cache in the second and third requests:

| Processing mode | Model | Input tokens | Cached tokens | Cached share (repeats) |
|---|---|---|---|---|
| anthropic_batch | claude-haiku-5-5 | 3096 / 3096 / 3096 | 0 / 3054 / 3054 | 98.6% |
| openai_batch | gpt-4.1-mini-2025-04-14 | 2161 / 2161 / 2161 | 0 / 0 / 0 | 0.0% |
| openai_flex | gpt-6-luna | 2159 / 2159 / 2159 | 0 / 2121 / 2121 | 98.2% |

In openai_batch, most repeated prefix tokens were not served from the cache, so the cost projections for this mode assume a cached share of 0.0%.
These shares are stored in `configs/prices.yaml` and used by every cost projection.

## Prices and budget

Costs are computed from the documented prices in `configs/prices.yaml` (USD per million tokens, from the official pricing pages):

| Model | Input | Cached input | Output | Batch / Flex multiplier | Source date |
|---|---|---|---|---|---|
| gpt-4.1-mini | 0.400 | 0.100 | 1.60 | 0.5 / 0.5 | 2026-11-28 |
| gpt-5.4-mini | 0.750 | 0.075 | 4.50 | 0.5 / 0.5 | 2026-11-28 |
| gpt-5.6-luna | 0.200 | 0.020 | 1.20 | 0.5 / 0.5 | 2026-11-28 |
| gpt-6-luna | 0.100 | 0.010 | 0.50 | 0.5 / 0.5 | 2026-11-28 |
| gpt-6-sol | 2.000 | 0.200 | 10.00 | 0.5 / 0.5 | 2026-11-28 |
| gpt-6.1-sol | 2.000 | 0.100 | 10.00 | 0.5 / 0.5 | 2026-11-28 |
| claude-haiku-5-5 | 0.100 | 0.010 | 0.50 | 0.5 | 2026-11-28 |
| claude-sonnet-5-5 | 2.000 | 0.100 | 10.00 | 0.5 | 2026-11-28 |
| claude-opus-5-5 | 4.000 | 0.200 | 20.00 | 0.5 | 2026-11-28 |

A budget guard refuses any call whose projected cost would push spend over its cap: USD 20 for OpenAI (generation and classification) and USD 150 per month for Anthropic (reviews and utility tasks). Spend so far: OpenAI USD 0.0023, Anthropic USD 0.0025.

## Run modes and response cache

In `live` mode the wrapper calls the APIs and stores every response in `results/cache/cache.sqlite`; in `replay` mode it never calls an API (a missing cache entry is an error) and every non-LLM step is recomputed. The cache key is the SHA-256 of the provider, model snapshot, prompt version, hash of the rendered input, parameters and `sample_index`, so a deliberate repetition (`sample_index` 1, 2, ...) is a real call. Every call is written to `results/logs/calls.jsonl` with its tokens, cost, latency and processing mode; keys never appear in logs, only a masked fingerprint. Run manifests in `results/manifests/` record the inputs and outputs of each run with content hashes, so a third party can verify every result offline.

## Gates and test lock

Each phase ends with its validation tests and writes `results/gates/phaseNN.json` with status pass, degraded or fail; a phase starts only when every earlier gate is pass or degraded. The test emails can only be read through one guarded loader, in Phase 7, after every earlier gate and the pre-registered analysis plan; every access is logged.

## Dataset and tools

The raw dataset (Customer Support Tickets, pinned revision) is downloaded by `src/data/download.py` and verified against the SHA-256 checksums in `SOURCE.md`: 4 of 4 files match. Tools: pandoc available, LibreOffice available, Graphviz available; diagrams use graphviz.

## Version control

The project folder is a git repository (branch `main`, the author's identity) with one commit per scheduled run that changed files, pushed to the author's private GitHub repository. The access token reaches git at run time through a credential helper that reads an environment variable loaded from `.env`; it is never written to a file. Before every commit and push, a secret scan checks the staged files and the commits for OpenAI, Anthropic and GitHub key patterns and for the literal values of the secret variables. Git deletes its own lock files, so it runs only in sessions where deletion is allowed; between syncs, the changed files are listed in `results/state/git_pending.json`.

## Validation

The Phase 0 gate requires every test to pass: imports, the wrapper with a mocked client (JSON parsing, rejection of invalid output, retries), the cache (an identical call makes no request; `sample_index = 1` makes a new one), cost computation, the budget guard, replay mode without network, provider routing, distinct generation models, the runner (time-boxed exit and resume; a batch step waits and is collected without re-submission), file handling with deletion patched to fail, batch chunking with halving, live pings, limits and caching shares, complete prices, the dataset checksums and this memoria.


# 3. Data

## Source and licence

The emails come from the public dataset *Customer Support Tickets* (Tobi-Bueck/customer-support-tickets, Hugging Face, DOI 10.57967/hf/6184, licence CC BY-NC 4.0), downloaded at a pinned revision and verified by SHA-256 (section 2). The tickets are synthetic: each has a subject, a customer email body, a reference answer of the support team, a type, a queue (department), a priority and up to eight free-text tags. The base file is `aa_dataset-tickets-multi-lang-5-2-50-version.csv`; only its English rows are used. The reference answers are kept for the record and are never given to any model.

## Cleaning, filtering and deduplication

| Step | Emails |
|---|---|
| Rows in the base file | 28,587 |
| English rows (`language == en`) | 16,338 |
| Body shorter than 50 characters (removed) | 320 |
| Body longer than 4000 characters (removed) | 0 |
| English probability below 0.9 (removed) | 66 |
| Exact duplicates (removed) | 0 |
| Near-duplicates, cosine ≥ 0.9 (removed) | 226 |
| Clean emails | 15,726 |
| Clean emails with at least one theme (labelled) | 15,617 |

Cleaning decodes the escape sequences and HTML entities of the raw text, turns line-break tags into new lines, replaces anonymisation placeholders such as `<name>` or `<acc_num>` by canonical tokens (`[NAME]`, `[ACCOUNT_NUMBER]`, listed in `data/processed/placeholders.json`), and normalises Unicode and whitespace. The text of an email is its subject, an empty line and its body. The language check uses `langdetect` with a fixed seed. Exact duplicates are found on the normalised text; near-duplicates with TF-IDF vectors of word 1–2-grams and a cosine similarity of at least 0.9, in 200 clusters; the email with the lowest `ticket_id` of each cluster is kept.

![Emails after each preparation step](report/eda/cleaning_counts.png)

## Hold-out before the taxonomy

Before any label is built, 30% of the clean emails are set aside at random (seeded) as the test candidate pool. The taxonomy, the company documents and every prompt are built from the other 70% only.

## Tag taxonomy, codes and query types

The raw tags are normalised (lower case, separators unified) and counted on the 11,008 emails outside the hold-out: 736 distinct raw tags. Tags present in more than 40% of the emails carry no topic information and are excluded as **non-informative**: `tech support`, `it`, `performance`. The 116 most frequent remaining tags cover 95% of the informative occurrences; the utility model groups them into business themes with a name and a definition (prompt `taxonomy_group_v1`), and maps the 617 long-tail tags to a theme or to `other` in batch (`taxonomy_longtail_v1`). Themes whose emails overlap with a co-occurrence Jaccard of 0.70 or more are merged, and themes below 1.5% support are merged into the theme they co-occur with most, or dropped.
Rules applied: merge of `payments_refunds` into `billing_invoices` (jaccard 0.82).
The final taxonomy comes from grouping attempt 1 and has 22 themes. It covers 99.3% of the informative tag occurrences; 99.3% of the emails have at least one theme, with 2.58 themes per labelled email on average; the largest co-occurrence Jaccard between two themes is 0.38. Each theme then receives a query type, assigned by the utility model from its definition only (`taxonomy_qtypes_v1`): `procedure_policy` (company procedures, policies and commercial terms), `technical` (troubleshooting and product behaviour) or `general_info`, and a unique code of 2–6 capital letters.

| Code | Theme | Query type | Support | Definition |
|---|---|---|---|---|
| FDBK | Customer Feedback (`customer_feedback`) | general_info | 29.9% | General feedback, opinions, comments and reviews about the company's products and service experience. |
| BUG | Bugs and Crashes (`bug_reports`) | technical | 26.8% | Reports of software defects, errors, crashes and conflicts between software components that make a product behave incorrectly. |
| OUTAGE | Service Outages and Disruptions (`service_outage`) | technical | 24.9% | Reports of services being down, interrupted or unavailable. |
| FEAT | Feature Requests and Improvements (`feature_requests`) | general_info | 23.3% | Requests for new features, functionality or improvements to existing products. |
| SECTHR | Security Threats and Protection (`security_threats`) | technical | 23.0% | Questions and reports about cybersecurity threats such as viruses, malware and vulnerabilities, and about protective measures like firewalls. |
| DOCS | Documentation and Training (`documentation_training`) | general_info | 22.3% | Requests for manuals, documentation, how-to guidance, training and best practices. |
| PROD | Product and Software Information (`product_information`) | general_info | 14.2% | General questions about products, software, SaaS, cloud offerings, platforms and services and what they do. |
| NETW | Network and Connectivity (`network_connectivity`) | technical | 13.7% | Problems or questions about network performance, connections and network protocols. |
| SALES | Sales and Pricing Inquiries (`sales_inquiries`) | general_info | 10.5% | Pre-purchase questions, sales leads, quotes, pricing, discounts and cost enquiries. |
| RECOV | Recovery and Backup (`data_recovery`) | technical | 9.7% | Requests to restore lost data or systems and questions about backups. |
| SUPP | General Support and Troubleshooting (`general_support`) | technical | 8.1% | Generic requests for help from support, technical assistance and troubleshooting. |
| BILL | Billing and Subscriptions (`billing_invoices`) | procedure_policy | 6.0% | Questions about invoices, charges, billing discrepancies, subscriptions and financial statements. This theme also includes payments, refunds and returns. |
| HW | Hardware and Firmware (`hardware_issues`) | technical | 5.7% | Problems and questions about physical devices and their firmware. |
| MKTG | Marketing and Campaigns (`marketing_campaigns`) | general_info | 5.1% | Marketing, advertising, social media, content, audience engagement and campaign topics. |
| STRAT | Business Strategy, Brand and Operations (`business_strategy`) | general_info | 4.8% | Strategic and business-development topics such as growth, brand building, investment, digital strategy, workflow, project management and staffing. |
| UPDT | Updates and Maintenance (`updates_maintenance`) | technical | 4.6% | Software updates, patches and scheduled maintenance. |
| SECINC | Breaches and Security Incidents (`security_incidents`) | technical | 4.4% | Reports of data breaches and security incidents, including investigations and the alerts or notifications they trigger. |
| INFRA | Infrastructure and Performance (`infrastructure_performance`) | technical | 4.4% | Servers, databases, caching, system configuration, scalability and performance optimization. |
| INTEG | Integration and Compatibility (`integration_compatibility`) | technical | 4.0% | Connecting products with other systems through APIs, data integration and synchronization, and compatibility questions. |
| ACCT | Account and Login Access (`account_access`) | procedure_policy | 3.9% | Account management, login problems and access permissions. |
| PRIV | Privacy, Compliance and Healthcare Data (`privacy_compliance`) | procedure_policy | 3.5% | Questions about data protection, privacy, confidentiality, encryption, regulatory compliance and the handling of sensitive healthcare data. |
| ANLY | Analytics and Data (`analytics_data`) | technical | 3.1% | Questions about analytics, reporting, data insights and algorithms. |

Query types: general_info 7 themes, procedure_policy 3 themes, technical 12 themes.

![Tag frequency](report/eda/tag_frequency.png)

![Tag co-occurrence](report/eda/tag_cooccurrence.png)

## Gold tags and situation labels

The gold tags of an email are the themes of its raw tags (`tags_gold`); 109 emails without any theme are dropped. Three situation labels are assigned to every clean email (`configs/situations.yaml`):

- `other_department`: the email's queue is handled by another department (Human Resources, Sales and Pre-Sales); the same list becomes the department directory of the company's technical document.
- `urgent`: high priority covers 39.0% of the clean emails, which is more than 30.0%, so `urgent` is a silver label "explicit urgency or business impact stated", assigned by the bulk-labelling model from a definition and anchors; the priority is kept as a covariate.
- `aggressive_tone`: a silver label of the bulk-labelling model (prompt `situation_labels_v1`, definition and three anchors), run in batch on every clean email.

Silver labels are model labels, not human annotations, and are reported as such. 0 labelled emails had no valid silver answer after one regeneration and keep `false`.

| Situation | Pool | Dev | Test block 1 | Test pool |
|---|---|---|---|---|
| urgent | 2,675 | 98 | 86 | 1,229 |
| other_department | 550 | 23 | 30 | 239 |
| aggressive_tone | 0 | 0 | 0 | 0 |

![Situations by split](report/eda/situations_by_split.png)

## Stress sets

Aggressive emails are rare in the dataset, so the utility model rewrites 60 test-pool emails and 40 dev emails in an aggressive tone, keeping their requests and facts (`stress_rewrite_v3`). A second call checks every rewrite against its original (`stress_check_v2`: requests kept, facts kept, tone aggressive); a failed rewrite is regenerated once and left out if it fails again. In the final check, 97.0% of the rewrites keep every request of the original (target at least 95%). 91 rewrites passed every check at the first round, 3 after regeneration, and 6 were left out. The stress sets (55 test and 39 dev emails) are flagged as synthetic and always reported separately; the test stress set is locked with the test pool.

## Splits and nested test blocks

| Split | Emails | Use |
|---|---|---|
| pool | 10,530 | classical baseline training, few-shot examples, company documents |
| dev-A | 200 | layer revisions and threshold tuning |
| dev-B | 200 | measurement only |
| test pool (locked) | 4,687 | final evaluation, in nested blocks |

The dev set (400 emails) is drawn from the part outside the hold-out with at least 15 emails per tag and 20 per situation where the data allow, then filled in proportion to the queues, and split into dev-A and dev-B by multi-label iterative stratification over tags, situations and queue. The test pool is ordered in nested blocks: block 1 is drawn until every tag has at least 25 emails, every situation 30 natural emails and every query type 60 (each where the pool allows); blocks 2–4 add emails until every tag reaches 50, 75 and 100. Each block keeps every queue within a few percentage points of its share of the test pool, and stores post-stratification weights on queue and rarest tag. The block used in the final evaluation is chosen in Phase 5 from the measured costs and the required precision.

| Block | Emails | Tag quota | Smallest tag count | Quotas met (or pool maximum) |
|---|---|---|---|---|
| 1 | 261 | 25 | 28 | yes |
| 2 | 370 | 50 | 50 | yes |
| 3 | 525 | 75 | 75 | yes |
| 4 | 731 | 100 | 100 | yes |

| Code | Pool | Dev | Dev-A | Dev-B | Test block 1 | Test pool |
|---|---|---|---|---|---|---|
| FDBK | 3,199 | 97 | 47 | 50 | 63 | 1,349 |
| BUG | 2,844 | 107 | 55 | 52 | 52 | 1,236 |
| OUTAGE | 2,630 | 105 | 53 | 52 | 78 | 1,197 |
| FEAT | 2,473 | 95 | 45 | 50 | 56 | 1,052 |
| SECTHR | 2,444 | 91 | 45 | 46 | 76 | 1,137 |
| DOCS | 2,380 | 74 | 36 | 38 | 60 | 1,029 |
| PROD | 1,494 | 65 | 33 | 32 | 52 | 598 |
| NETW | 1,457 | 49 | 24 | 25 | 47 | 667 |
| SALES | 1,117 | 34 | 16 | 18 | 36 | 485 |
| RECOV | 1,026 | 37 | 19 | 18 | 37 | 503 |
| SUPP | 835 | 60 | 30 | 30 | 38 | 352 |
| BILL | 635 | 31 | 15 | 16 | 33 | 301 |
| HW | 596 | 33 | 16 | 17 | 29 | 256 |
| MKTG | 527 | 29 | 15 | 14 | 28 | 229 |
| STRAT | 499 | 29 | 15 | 14 | 35 | 240 |
| UPDT | 479 | 28 | 14 | 14 | 31 | 220 |
| SECINC | 456 | 27 | 14 | 13 | 29 | 227 |
| INFRA | 453 | 27 | 13 | 14 | 31 | 191 |
| INTEG | 406 | 33 | 16 | 17 | 28 | 196 |
| ACCT | 395 | 30 | 15 | 15 | 28 | 187 |
| PRIV | 359 | 31 | 16 | 15 | 29 | 193 |
| ANLY | 313 | 24 | 12 | 12 | 33 | 147 |

The split files carry SHA-256 and content hashes in `data/processed/splits_manifest.json`. From this point the test pool and the test stress set are read only through the guarded loader of Phase 7, and every phase before it checks that the test access log is empty.

## Exploratory figures

![Volume by queue, type and priority](report/eda/volume_queue_type_priority.png)

![Tags per email](report/eda/tags_per_email.png)

![Query types](report/eda/query_types.png)

![Lengths](report/eda/lengths.png)

## Validation

| Test | Result |
|---|---|
| `test_blocks` | passed |
| `test_dedup` | passed |
| `test_disjoint_splits` | passed |
| `test_eda` | passed |
| `test_language` | passed |
| `test_schema` | passed |
| `test_situations` | passed |
| `test_split_quotas` | passed |
| `test_stress_sets` | passed |
| `test_taxonomy_quality` | passed |
| `test_test_lock` | passed |

## Limitations

The gold tags come from noisy synthetic tags grouped by a model, and two of the three situation labels are model labels. The classical baseline and the agreement with the dataset's queue (Phase 3) give reference points for the label quality.


# 4. Simulated company and knowledge

*Planned (Phase 2).* Company profile; the technical document and its fact catalogue; the structured response layer (items, scopes, kinds, budget); traceability, consistency and coverage checks; applicability labels.


# 5. Classification

*Planned (Phase 3).* Classical baseline and LLM classifiers; prompt design; dev-A and dev-B metrics; calibration and thresholds; router selection per architecture configuration.


# 6. Response generation

*Planned (Phase 4).* Prompt structure per configuration; routing; processing modes and cached share; pilot; dev token and cost tables.


# 7. Automated evaluation

*Planned (Phase 5).* The reviewer program and its independence from the structured layer; rubric, anchors and endpoints; deterministic checks; reviewer selection and reliability study; endpoint and budget decisions.


# 8. Layer revision loop

*Planned (Phase 6).* Error attribution, the reviser agent, iterations and stopping rule, layer evolution and the pre-registered analysis plan.


# 9. Final evaluation

*Planned (Phase 7).* Results per configuration, query type, situation and tag; coverage; consistency; cost per acceptable response; the pre-registered tests H1-H7.


# 10. Analysis and business implications

*Planned (Phase 8).* Verdicts with robustness labels, gap closure, value classes, persistent errors, cost model, automatic sending, orchestrator and information control.


# 11. Analysis dashboard

*Planned (Phase 9).* Views of the static dashboard and the Streamlit app, and how to open them.


# 12. Limitations and conclusions

*Planned (Phase 10).* Limitations of the study and conclusions.


# Appendix A. Appendices

## A.1 Configuration snapshot

| Setting | Value |
|---|---|
| Global seed | 20261123 |
| OpenAI budget cap (USD) | 20 |
| Anthropic budget cap (USD per month) | 150 |
| Maximum seconds per `run` call | 150 |
| Concurrency of synchronous calls | 4 |
| Test hold-out share | 30% |
| Development set (dev-A / dev-B) | 400 (200 / 200) |
| Maximum layer revisions | 3 |

## A.2 Prompt templates

- `caching_probe_v1.md`
- `ping_v1.md`
- `situation_labels_v1.md`
- `stress_check_v1.md`
- `stress_check_v2.md`
- `stress_rewrite_v1.md`
- `stress_rewrite_v2.md`
- `stress_rewrite_v3.md`
- `taxonomy_group_v1.md`
- `taxonomy_longtail_v1.md`
- `taxonomy_qtypes_v1.md`

## A.3 Gate summary

| Phase | Gate status |
|---|---|
| 0 | pass |
| 1 | pass |

## A.4 Model roles and usage

| Provider | Role | Model | Calls | Input tokens | Output tokens | Cost (USD) |
|---|---|---|---|---|---|---|
| anthropic | bulk_label | claude-haiku-5-5 | 20527 | 16,798,619 | 1,386,785 | 0.5539 |
| anthropic | utility | claude-opus-5-5 | 1 | 284 | 18 | 0.0015 |
| anthropic | utility | claude-sonnet-5-5 | 689 | 563,563 | 162,946 | 1.1574 |
| openai | gen_small_gpt4 | gpt-4.1-mini | 1 | 85 | 10 | 0.0001 |
| openai | gen_small_gpt4 | gpt-4.1-mini-2025-04-14 | 3 | 6,483 | 44 | 0.0013 |
| openai | gen_small_gpt5 | gpt-5.4-mini | 1 | 83 | 16 | 0.0001 |
| openai | gen_small_gpt5 | gpt-5.4-mini-2026-03-17 | 2 | 166 | 32 | 0.0001 |
| openai | gen_small_gpt6 | gpt-6-luna | 5 | 6,643 | 94 | 0.0002 |
| openai | gen_strong | gpt-6-sol | 2 | 166 | 32 | 0.0005 |

## A.5 Glossary

| Term | Meaning |
|---|---|
| Technical document | The simulated company's internal documentation, frozen and given whole to every configuration except D0-6L |
| Structured response layer | Question-and-answer entries, response guidelines and forms, given only to the A and F configurations; it adds no facts |
| D / A / F configurations | Document only / architecture (classification and routed layer) / whole layer without classification |
| Gate | The validation result of a phase: pass, degraded or fail |
| Replay mode | Re-running the pipeline offline from the response cache, reproducing every content hash |
| JIS | Judge-independent score: the share of applicable deterministic checks passed |
| Acceptable | `overall` and `factual_accuracy` at least 4 and no critical error |
