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

The simulated company is **Quillmere Digital Solutions**: Quillmere Digital Solutions sells SaaS, analytics, marketing, healthcare IT, networking and security products and services to business and consumer customers. Its technical document and structured response layer are described in section 4.

## Configurations

| Configuration | Role | Reasoning effort | Technical document | Classification | Structured layer | Pilot cost per email (USD) |
|---|---|---|---|---|---|---|
| D0-6L | gen_small_gpt6 (gpt-6-luna) | minimum | no | no | none | 0.00008 |
| D-4.1m | gen_small_gpt4 (gpt-4.1-mini-2025-04-14) | minimum | yes | no | none | 0.00379 |
| D-5.4m | gen_small_gpt5 (gpt-5.4-mini-2026-03-17) | minimum | yes | no | none | 0.00227 |
| D-6L | gen_small_gpt6 (gpt-6-luna) | minimum | yes | no | none | 0.00035 |
| D-6S | gen_strong (gpt-6-sol) | default | yes | no | none | 0.00925 |
| D-6S-min | gen_strong (gpt-6-sol) | minimum | yes | no | none | 0.00827 |
| A-4.1m | gen_small_gpt4 (gpt-4.1-mini-2025-04-14) | minimum | yes | yes | routed | 0.00468 |
| A-5.4m | gen_small_gpt5 (gpt-5.4-mini-2026-03-17) | minimum | yes | yes | routed | 0.00468 |
| A-6L | gen_small_gpt6 (gpt-6-luna) | minimum | yes | yes | routed | 0.00051 |
| F-6L | gen_small_gpt6 (gpt-6-luna) | minimum | yes | no | whole | 0.00059 |
| A-6S | gen_strong (gpt-6-sol) | default | yes | yes | routed | 0.01066 |

The pilot cost per email is the measured generation cost plus, for the architecture configurations, the classification cost, at the processing mode used (section 6).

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

Each shell call lasts at most 180 seconds and a process started in the background does not outlive its call, so every long job is split into resumable steps: one `run` call advances a phase for at most 150 seconds and exits with a status. A scheduled task calls the CLI every 60 minutes; each scheduled run verifies the completed phases, continues the phase in progress or starts the next one, builds this memoria and commits the changes.

## Execution model

Each phase is an ordered list of named steps with declared inputs, outputs and dependencies. A step is `local` (pure code), `sync_llm` (Flex or standard calls, concurrent with a limit of 4, checkpointed) or `batch_llm` (OpenAI Batch API or Anthropic Message Batches, as submit, poll and collect). The state of every step is stored in `results/state/phaseNN.json`; a completed step is skipped, a partial step resumes from its checkpoint, and a submitted batch is never re-submitted, only polled and collected. A batch rejected for queue size is halved and re-submitted (at most 4 times); after 5 consecutive "resource unavailable" responses in Flex, a step switches to the Batch API. A stalled batch (still in progress 3 hours after submission, with at least 95% of its requests finished or none finished) is cancelled: its completed requests are collected, and the requests without a result go to the step's next pass with the same request. When none of its requests had finished, the model's batch queue is not processing, so for a model with Flex support the next pass is the completion pass in Flex rather than another batch. In the generation of the revision loop, "resource unavailable" responses in Flex pause the pass for 60 seconds; the requests still without a provider result are then sent again at 12 concurrent calls, for at most 8 such rounds, before a batch takes whatever is still missing.

## File handling

Outputs are new files or files overwritten in place: nothing is deleted or renamed over inside the project folder, and a file that is no longer needed is moved into `_to_delete/` (same relative path) for the author to empty. SQLite databases use journal mode PERSIST, and the tools that create lock or temporary files (pandoc, LibreOffice, pytest, matplotlib) run in a scratch directory outside the project folder, with their results copied in.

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

A budget guard refuses any call whose projected cost would push spend over its cap: USD 30 for OpenAI (generation and classification) and USD 150 per month for Anthropic (reviews and utility tasks). Spend so far: OpenAI USD 19.6423, Anthropic USD 116.5335.

## Run modes and response cache

In `live` mode the wrapper calls the APIs and stores every response in `results/cache/cache.sqlite`; in `replay` mode it never calls an API (a missing cache entry is an error) and every non-LLM step is recomputed. The cache key is the SHA-256 of the provider, model snapshot, prompt version, hash of the rendered input, parameters and `sample_index`, so a deliberate repetition (`sample_index` 1, 2, ...) is a real call. Every call is written to `results/logs/calls.jsonl` with its tokens, cost, latency and processing mode; keys never appear in logs, only a masked fingerprint. Run manifests in `results/manifests/` record the inputs and outputs of each run with content hashes, so a third party can verify every result offline.

## Gates and test lock

Each phase ends with its validation tests and writes `results/gates/phaseNN.json` with status pass, degraded or fail; a phase starts only when every earlier gate is pass or degraded. The test emails can only be read through one guarded loader, in Phase 7, after every earlier gate and the pre-registered analysis plan; every access is logged.

## Dataset and tools

The raw dataset (Customer Support Tickets, pinned revision) is downloaded by `src/data/download.py` and verified against the SHA-256 checksums in `SOURCE.md`: 4 of 4 files match. Tools: pandoc available, LibreOffice available, Graphviz available; diagrams use graphviz.

## Version control

The project history is a git repository (branch `main`, the author's identity) with one commit per scheduled run that changed files, pushed to the author's private GitHub repository. The repository database lives in the VM and the project folder is only its work tree, so git creates and deletes its lock and temporary files outside the folder. Because the VM home is erased after each session, every sync restores the database from the bundle `vcs/repo.bundle`, sets the index to the last commit without touching the work tree, commits the current state of the folder with `write-tree` and `commit-tree`, pushes, and writes a fresh bundle back over `vcs/repo.bundle`; commits that could not be pushed travel in the bundle. The access token reaches git at run time through a credential helper that reads an environment variable loaded from `.env`; it is never written to a file. Before every commit and push, a secret scan checks the staged files and the commits for OpenAI, Anthropic and GitHub key patterns and for the literal values of the secret variables. After each sync, the files changed since the last commit are listed in `results/state/git_pending.json`.

## Validation

The Phase 0 gate requires every test to pass: imports, the wrapper with a mocked client (JSON parsing, rejection of invalid output, retries), the cache (an identical call makes no request; `sample_index = 1` makes a new one), cost computation, the budget guard, replay mode without network, provider routing, distinct generation models, the runner (time-boxed exit and resume; a batch step waits and is collected without re-submission), file handling with deletion patched to fail, batch chunking with halving, the secret scan, the git repository kept outside the project folder, live pings, limits and caching shares, complete prices, the dataset checksums and this memoria.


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

### Test block chosen

The budget and power decision of Phase 5 (section 7) fixed the test size from development data, before any test access: test block 1 (261 emails, at least 25 per tag where the pool allows) plus the 55 test stress emails. The required size from the dev-B discordance was n* = 481 emails; the block is the largest one the budget allows, so the primary paired differences will have a wider 95% confidence interval than planned.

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

The project needs a company whose customers write the emails of the dataset. This section describes the simulated company, its technical document (the company's ground truth for facts, identical for every configuration and for the reviewer), the fact catalogue extracted from it, the structured response layer v1 (the component under test, given only to the architecture configurations) and the applicability labels that say which layer items apply to each development email. All artifacts are generated by the utility model (claude-sonnet-5-5) through versioned prompts, from pool emails only; the test pool is never read.

## The simulated company

**Quillmere Digital Solutions** is a fictional company: Quillmere Digital Solutions sells SaaS, analytics, marketing, healthcare IT, networking and security products and services to business and consumer customers. Sector: Technology products and IT services (software, cloud and SaaS, hardware, networking and security).

| Product line | Description |
|---|---|
| Taskwell Cloud | A scalable SaaS project management platform with dashboards, team collaboration features and integrations with common developer, database and business tools. |
| Insightforge Analytics | Data analytics, machine learning and investment optimization tools with visualization, reporting and data pipeline connectors. |
| Campaign Lift | Digital marketing and brand growth services plus marketing automation, email marketing and social media management platforms. |
| MedBridge Secure | Healthcare IT offerings including electronic medical record and imaging integration, secure medical data storage and compliance tooling. |
| NetGuard Edge | Networking and security products such as routers, mesh Wi-Fi systems, switches, firewalls, VPN and antivirus software. |
| Quillmere Devices | Consumer and office hardware such as projectors, VR headsets, sound cards, smart home devices and IoT sensors. |

| Department | Scope |
|---|---|
| Customer Support | Handles the queues Billing and Payments, Customer Service, General Inquiry, IT Support, Product Support, Returns and Exchanges, Service Outages and Maintenance, and Technical Support. |
| Human Resources | Handles internal people matters such as recruitment, employment questions, team organisation and workplace communication. |
| Sales and Pre-Sales | Handles pre-purchase questions on product and service scope, pricing and plans, discounts, trials, demos, case studies and onboarding. |

Contact channels: E-mail, Phone, Web portal, Live chat. Opening hours: Monday to Friday, 08:00 to 18:00 CET (Central European Time), closed on public holidays; critical outage and security incidents can be reported through the web portal at any time..

The profile (`knowledge/company_profile.md`, 324 tokens, limit 400) is generated from the topic profiles (prompt `company_profile_v1`) and is the only company knowledge of the reference configuration D0-6L. The departments are Customer Support and the departments of `configs/situations.yaml` that handle the `other_department` emails.

## Topic profiles

For each of the 22 tags and each situation, up to 30 pool emails are sampled with a seed derived from the global seed, cut to 1000 characters, and summarised by the utility model (prompt `topic_profile_v1`): typical requests, products mentioned and the information customers often leave out, in general terms without personal data.
Topics without any pool email: `situation:aggressive_tone`. Their guidance is written from the definition and anchors of `configs/situations.yaml` only.

## Technical document

`knowledge/technical_doc.md` is the company's internal documentation for its employees: prose, tables and numbered procedures organised by product and department, without questions and answers and without any instruction on how to word responses. It is generated in three steps:

1. **Outline** (`td_outline_v1`): 15 sections with stable identifiers `TD-NN`, a purpose, the tags each section supports and a target length, plus a shared facts table of 40 values (contacts, opening hours, service levels per priority, periods, prices, deadlines, URLs). The targets are scaled to a total of 12,500 tokens within 500–1500 tokens per section.
2. **Sections** (`td_section_v1`): one call per section, given the company profile, the outline, the facts table and the topic profiles of the tags it supports, so that every value shared by several sections is the same everywhere. Each section is checked by heuristics (no question-and-answer lines, no reply wording) and by the utility model (`td_style_check_v1`), and its length must lie within 0.6–1.6 times its target; a failing section is regenerated with the problems as feedback, at most twice. Regenerated sections: TD-01, TD-02, TD-03, TD-04, TD-05, TD-06, TD-07, TD-08, TD-09, TD-10, TD-11, TD-12, TD-13, TD-14, TD-15.
3. **Coverage check** (`td_coverage_v1`): for 50 dev-A emails sampled with a fixed seed, the utility model says whether the document has a section with the information needed for the main request. Coverage: 50/50 = 100.0% (target 95%).

| Section | Title | Tokens | Target | Tags supported |
|---|---|---|---|---|
| TD-01 | Company Overview and Document Scope | 559 | 500 | 1 |
| TD-02 | Product Catalogue and Specifications | 1,167 | 1,000 | 3 |
| TD-03 | Plans, Pricing and Pre-Sales Procedures | 818 | 800 | 1 |
| TD-04 | Support Channels, Opening Hours and Department Directory | 1,123 | 900 | 1 |
| TD-05 | Service Levels, Priorities and Escalation | 1,036 | 900 | 2 |
| TD-06 | Billing and Payments Procedures | 1,082 | 900 | 1 |
| TD-07 | Refunds, Returns, Exchanges and Warranty | 941 | 800 | 2 |
| TD-08 | Account and Access Management | 850 | 800 | 1 |
| TD-09 | Troubleshooting Software Defects and Integrations | 1,080 | 900 | 4 |
| TD-10 | Network, Hardware and Infrastructure Performance | 1,024 | 900 | 3 |
| TD-11 | Service Outages, Updates and Maintenance | 1,202 | 900 | 2 |
| TD-12 | Security Threats and Incident Response | 1,160 | 900 | 2 |
| TD-13 | Data Recovery, Backups and Data Requests | 711 | 700 | 1 |
| TD-14 | Privacy, Data Protection and Compliance | 932 | 800 | 1 |
| TD-15 | Analytics, Marketing and Strategy Requests | 1,016 | 800 | 5 |

The whole document has 14,742 tokens (required 10,000–15,000). It is frozen for the whole project: its SHA-256 is stored in `knowledge/frozen.json`, and every configuration except D0-6L receives it whole, as the same cached prefix.

## Fact catalogue

`knowledge/technical_facts.json` lists the key facts of the document with their section and type. The utility model extracts the facts of each section (`td_facts_v1`; a value is kept only if it appears verbatim in its section, 0 proposed values were not), and every typed value that regular expressions find in the section (e-mail addresses, URLs, phone numbers, amounts, percentages, times of day, durations and other numbers) is added when the model did not list it. The catalogue has 324 facts (321 from the model, 3 by pattern); its recall on the typed values of the document is 100.0% (required 98%). The catalogue supports the traceability check of the layer and the deterministic fact checks of the evaluation (Phase 5).

| Type | Facts |
|---|---|
| amount | 6 |
| channel | 8 |
| contact | 36 |
| deadline | 13 |
| duration | 41 |
| email | 32 |
| named_procedure | 52 |
| number | 9 |
| opening_hours | 9 |
| other | 24 |
| percentage | 12 |
| phone | 8 |
| product | 50 |
| url | 24 |

## Structured response layer v1

The layer (`knowledge/response_layer_v1.json`, rendered in `response_layer_v1.md`) is short, structured guidance on top of the technical document. It contains question-and-answer entries `QA-<TAG>-NN` (typical question, content of the answer, information to request, whether to escalate, supporting sections), global guidelines `GL-NN`, tag guidelines `GL-<TAG>-NN`, situation guidelines `GL-<SIT>-NN` and forms and language `FM-NN`. Every item has a kind (`good_practice` or `company_convention`), a severity and, for conventions that can be checked mechanically, a regular expression with a positive example. Identifiers are stable across versions. The layer may select, rephrase and order facts of the document, but never add one, so that the comparison between configurations measures structure, not information. Company conventions cannot be guessed by a document-only configuration; they are checked separately and never count towards the endpoints.

It is written by the utility model (`layer_v1`): one call per tag, and one call for the global guidelines, the situation guidelines and the forms, each with the whole technical document.

| Content | Count |
|---|---|
| Items | 91 |
| Type `form` | 4 |
| Type `guideline` | 21 |
| Type `qa` | 66 |
| Kind `company_convention` | 13 |
| Kind `good_practice` | 78 |
| Severity `critical` | 27 |
| Severity `major` | 58 |
| Severity `minor` | 6 |
| Items with a pattern | 0 |

**Token budget.** Each section has a limit (tag 400, situation 300, global guidelines 800, forms 400 tokens) and the whole layer a budget B = 400 × tags + 300 × situations + 1,200 = 10,900 tokens. Version 1 uses at most 75% of every limit and of B (8,175 tokens), which leaves room for the revisions of Phase 6. Layer v1 has 7,089 tokens.

| Section | Items | QA entries | Conventions | Tokens | v1 limit |
|---|---|---|---|---|---|
| Global guidelines | 8 | 0 | 2 | 488 | 600 |
| Forms and language | 4 | 0 | 0 | 200 | 300 |
| Topic: Customer Feedback (FDBK) | 4 | 3 | 1 | 263 | 300 |
| Topic: Bugs and Crashes (BUG) | 3 | 3 | 0 | 246 | 300 |
| Topic: Service Outages and Disruptions (OUTAGE) | 3 | 3 | 0 | 250 | 300 |
| Topic: Feature Requests and Improvements (FEAT) | 3 | 3 | 0 | 270 | 300 |
| Topic: Security Threats and Protection (SECTHR) | 3 | 3 | 0 | 259 | 300 |
| Topic: Documentation and Training (DOCS) | 3 | 3 | 0 | 288 | 300 |
| Topic: Product and Software Information (PROD) | 3 | 3 | 0 | 237 | 300 |
| Topic: Network and Connectivity (NETW) | 3 | 3 | 0 | 279 | 300 |
| Topic: Sales and Pricing Inquiries (SALES) | 3 | 3 | 0 | 263 | 300 |
| Topic: Recovery and Backup (RECOV) | 3 | 3 | 0 | 262 | 300 |
| Topic: General Support and Troubleshooting (SUPP) | 3 | 3 | 0 | 253 | 300 |
| Topic: Billing and Subscriptions (BILL) | 3 | 3 | 0 | 248 | 300 |
| Topic: Hardware and Firmware (HW) | 4 | 3 | 1 | 277 | 300 |
| Topic: Marketing and Campaigns (MKTG) | 4 | 3 | 0 | 266 | 300 |
| Topic: Business Strategy, Brand and Operations (STRAT) | 3 | 3 | 1 | 233 | 300 |
| Topic: Updates and Maintenance (UPDT) | 3 | 3 | 1 | 258 | 300 |
| Topic: Breaches and Security Incidents (SECINC) | 3 | 3 | 3 | 288 | 300 |
| Topic: Infrastructure and Performance (INFRA) | 3 | 3 | 0 | 264 | 300 |
| Topic: Integration and Compatibility (INTEG) | 3 | 3 | 0 | 242 | 300 |
| Topic: Account and Login Access (ACCT) | 3 | 3 | 0 | 289 | 300 |
| Topic: Privacy, Compliance and Healthcare Data (PRIV) | 4 | 3 | 0 | 295 | 300 |
| Topic: Analytics and Data (ANLY) | 3 | 3 | 0 | 271 | 300 |
| Situation: Urgent request (URG) | 3 | 0 | 2 | 202 | 225 |
| Situation: Request for another department (DEPT) | 3 | 0 | 2 | 189 | 225 |
| Situation: Aggressive tone (AGGR) | 3 | 0 | 0 | 209 | 225 |

Example section (`tag:billing_invoices`), as an architecture configuration receives it:

```
### Topic: Billing and Subscriptions (BILL)
- [QA-BILL-01] Q: Why was I charged more than expected, or can I get a corrected or itemised invoice?
  A: Compare the charge with the subscription record; if it is wrong, request a correction from Billing and Payments, which alone issues corrected or itemised invoices.
  Ask for: Invoice number or charge date; Amount expected and amount charged; Account or subscription identifier. Escalate: no.
- [QA-BILL-02] Q: I don't recognise a charge on my account. What happens now?
  A: Say the charge is under review by the security team (security@quillmere.example) and do not promise a reversal.
  Ask for: Charge date and amount; Account identifier; Payment method used. Escalate: yes.
- [QA-BILL-03] Q: Can I get a refund?
  A: Software subscriptions are refundable within 30 days after first purchase or annual renewal, to the original payment method; later requests go to Billing and Payments (billing@quillmere.example).
  Ask for: Invoice number or charge date; Subscription and plan. Escalate: no.

```

**Traceability and consistency.** After each draft, the utility model lists every company-specific factual claim of every item with its supporting section (`layer_trace_v1`), and the typed values of every item are checked against the fact catalogue; it also reviews the whole layer for contradictions with the document or between items, duplicates and impossible items (`layer_consistency_v1`). Sections with problems are revised (`layer_v1`, fix task) at most 2 times; items still unsupported after the last check, the last item of each remaining high-confidence contradiction, and the last copy of each remaining high-confidence duplicate that its section can spare, are removed.

| Draft | Items | Claims | Unsupported claims | Values not in the catalogue | Consistency issues (high) | Sections over the v1 limit | Sections revised next |
|---|---|---|---|---|---|---|---|
| 0 | 119 | 445 | 7 | 0 | 3 (0) | 22 | 24 |
| 1 | 96 | 311 | 2 | 0 | 11 (3) | 3 | 11 |
| 2 | 92 | 310 | 2 | 0 | 16 (7) | 5 | 13 |

Final layer: 295 factual claims, 0 unsupported, 0 values outside the catalogue, 0 high-confidence contradictions or impossible items, and 8 remaining high-confidence duplicates (kept where their section is at its minimum count: emails with overlapping tags receive several sections, so some guidance repeats across topics). Final removals: `QA-INFRA-02` (unsupported claim after the fix loops); `QA-SECINC-03` (unsupported claim after the fix loops); `QA-STRAT-02` (high-confidence duplicate after the fix loops); `QA-SALES-03` (section over its v1 limit (313 tokens): information to request cut to two entries); `QA-SUPP-04` (section over its v1 limit (335 tokens): information to request cut to two entries); `QA-SUPP-03` (section over its v1 limit (330 tokens): information to request cut to two entries); `QA-SUPP-02` (section over its v1 limit (325 tokens): information to request cut to two entries); `QA-SUPP-05` (section over its v1 limit (326 tokens)); `QA-INFRA-06` (section over its v1 limit (351 tokens)); `QA-SECINC-06` (section over its v1 limit (367 tokens)).

A tag section that still misses its count of question-and-answer entries or its token limit after these removals is repaired once (`layer_repair_v1`: the section is rewritten with its problems as feedback, new entries get new identifiers) and re-checked for traceability, values, count, limit and consistency; the repair is kept only if it passes every check. Repaired sections: tag:feature_requests, tag:general_support, tag:infrastructure_performance, tag:sales_inquiries, tag:security_incidents.

`knowledge/layer_index.json` maps every tag and situation to its item identifiers; it is what the router of an architecture configuration uses.

## Applicability labels

The applicability labeller (`src/knowledge/applicability.py`, prompt `applicability_v1`): for each dev email and each dev stress email, the utility model receives the email, its gold tags and situations, and the active items of the global scope and of those tags' and situations' sections, and returns the applicable item identifiers, whether at least one question-and-answer entry answers a request of the email (`has_applicable_qa`) and a short reason. The labels define the *covered* emails, support the router selection of Phase 3 and the error attribution of Phase 6, and are never shown to a generator or to the reviewer.

| Measure | Value |
|---|---|
| Emails labelled (dev / dev stress) | 400 / 39 (439 valid of 439) |
| Mean candidate items per email | 22.2 |
| Mean applicable items per email | 12.5 |
| Emails with an applicable question-and-answer entry | 89.5% |
| Repeat agreement on `has_applicable_qa` (50 emails, `sample_index = 1`) | 96.0% (target 90%, floor 80%) |
| Mean Jaccard of the repeated item sets | 0.959 (target 0.75, floor 0.6) |
| Reliability status | pass |


## Layer versions

The revision loop of Phase 6 (section 8) changes only the structured layer; the technical document, its fact catalogue and the company profile stay frozen. Item identifiers are stable: a changed item keeps its identifier, a new item gets the next number of its section, and a removed item is marked `deprecated`. Every version passes the layer tests of this section (schema, counts, token budget, values of the catalogue, traceability, consistency).

| Version | Active items | Question-and-answer entries | Guidelines | Forms | Tokens (budget 10,900) | Status |
|---|---|---|---|---|---|---|
| v1 | 91 | 66 | 21 | 4 | 7,089 (65.0%) | Phase 2 |
| v2 | 91 | 66 | 21 | 4 | 7,468 (68.5%) | final |
| v3 | 94 | 67 | 22 | 5 | 8,007 (73.5%) | rejected |

The final layer version is v2 (`knowledge/final.json`); `knowledge/CHANGELOG.md` lists every change with the error clusters it addresses.

## Validation

| Test | Outcome |
|---|---|
| `test_applicability` | passed |
| `test_catalogue_recall` | passed |
| `test_company_profile` | passed |
| `test_facts_catalogue` | passed |
| `test_layer_consistency` | passed |
| `test_layer_coverage` | passed |
| `test_layer_regex` | passed |
| `test_layer_schema` | passed |
| `test_layer_token_budget` | passed |
| `test_no_test_data` | passed |
| `test_td_applicability` | passed |
| `test_td_structure` | passed |
| `test_traceability` | passed |

The gate also includes `test_memoria`. The gate is `degraded` only if the applicability labeller misses a reliability target while staying above its floors.

## Limitations

- The company, its technical document and its layer are synthetic and generated by a Claude model, the same model family as the automated reviewer of Phase 5.
- The applicability labels and the coverage check are model judgements, not human annotations; their reliability is measured by repetition only.
- The fact catalogue relies on regular expressions for typed values; facts written without digits (for example "two business days") are covered only through the model's extraction.


# 5. Classification

## Objective

Each email is classified into the taxonomy tags of section 3 and the three situations (`urgent`, `other_department`, `aggressive_tone`), with a confidence per label. In the architecture configurations (A) the classification decides which sections of the structured response layer are added to the prompt. This section describes the classical baseline, the LLM classifiers, how their prompts and thresholds were tuned, and the router chosen for each A configuration.

## Method

**Data.** The baseline is trained on the 10,530 pool emails. Every tuning choice uses dev-A (200 emails); dev-B (200 emails) is only measured. The 39 dev stress rewrites are classified too: they are the only emails with `aggressive_tone`, so that situation is tuned and measured on them, while tag metrics use the natural emails only. Gold tags come from the dataset's free-text tags through the taxonomy mapping and are noisy; the agreement of the predicted primary tag with the ticket's queue (the queue most frequent for that tag in the pool) is reported as a reference.

**Classical baseline.** TF-IDF features (word 1-2-grams, up to 40,000 features, and character 3-5-grams, up to 60,000; 52,652 features in total) with one logistic regression per label (balanced class weights, liblinear solver, fixed seed). The threshold of every label maximises its F1 on 5-fold cross-validated predictions on the pool (cross-validated micro F1 0.734, macro F1 0.665). Labels without any positive pool email (aggressive_tone) cannot be learned and are never predicted by the baseline.

**LLM classifiers.** One classifier per GPT model of the study, called with the same prompt (`classifier_v1`): the tag names and definitions, the situation definitions with their anchors, 8 fixed labelled pool examples (chosen greedily to cover 22 tags, with urgent and other-department examples), and the email. The model returns every tag that may apply with a confidence between 0 and 1, a confidence for each situation and a primary tag, in a strict JSON schema limited to valid ids. An invalid answer is re-asked at most 2 times with a short description of the problem; a persistent failure falls back to the baseline prediction and is counted.

| Classifier | Model snapshot | Reasoning effort | Processing | Prompt version | Cost per email (USD) |
|---|---|---|---|---|---|
| GPT-4.1 mini | gpt-4.1-mini-2025-04-14 | none (temperature 0) | batch | classifier_v2 | 0.00077 |
| GPT-5.4 mini | gpt-5.4-mini-2026-03-17 | minimum | flex | classifier_v3 | 0.00107 |
| GPT-6 Luna | gpt-6-luna | minimum | flex | classifier_v3 | 0.00006 |
| GPT-6 Sol | gpt-6-sol | default | flex | classifier_v2 | 0.00163 |

**Prompt refinement (dev-A only).** A model's prompt is refined when its dev-A macro F1 is below the baseline's minus 0.05 or any tag has a dev-A F1 below 0.3, for at most two rounds. A refinement asks the utility model to rewrite the definitions of the weak tags from their member raw tags, the tags they are confused with on dev-A and labelled pool examples, and adds contrastive pool examples to the prompt. Each refined version is run on dev-A, and each model keeps the version with the best dev-A macro F1 (baseline dev-A macro F1: 0.702).

| Model | v1 macro F1 (dev-A) | v2 macro F1 (dev-A) | v3 macro F1 (dev-A) | Selected |
|---|---|---|---|---|
| GPT-4.1 mini | 0.489 | 0.498 | 0.497 | classifier_v2 |
| GPT-5.4 mini | 0.470 | 0.482 | 0.486 | classifier_v3 |
| GPT-6 Luna | 0.480 | 0.500 | 0.508 | classifier_v3 |
| GPT-6 Sol | 0.461 | 0.498 | 0.494 | classifier_v2 |

- v1, GPT-4.1 mini: refinement rule met (macro F1 0.489 < baseline 0.702 - 0.05; tags with F1 < 0.3: analytics_data, data_recovery).
- v1, GPT-5.4 mini: refinement rule met (macro F1 0.470 < baseline 0.702 - 0.05; tags with F1 < 0.3: customer_feedback, data_recovery, general_support).
- v1, GPT-6 Luna: refinement rule met (macro F1 0.480 < baseline 0.702 - 0.05; tags with F1 < 0.3: analytics_data, data_recovery, general_support).
- v1, GPT-6 Sol: refinement rule met (macro F1 0.461 < baseline 0.702 - 0.05; tags with F1 < 0.3: account_access, customer_feedback, data_recovery, general_support, infrastructure_performance, product_information).
- v2, GPT-4.1 mini: refinement rule met (macro F1 0.498 < baseline 0.702 - 0.05; tags with F1 < 0.3: data_recovery, infrastructure_performance).
- v2, GPT-5.4 mini: refinement rule met (macro F1 0.482 < baseline 0.702 - 0.05; tags with F1 < 0.3: data_recovery, general_support, product_information).
- v2, GPT-6 Luna: refinement rule met (macro F1 0.500 < baseline 0.702 - 0.05; tags with F1 < 0.3: business_strategy, data_recovery).
- v2, GPT-6 Sol: refinement rule met (macro F1 0.498 < baseline 0.702 - 0.05; tags with F1 < 0.3: data_recovery).
- `classifier_v2` clarified 7 definitions (account_access, analytics_data, customer_feedback, data_recovery, general_support, infrastructure_performance, product_information) and has 8 contrastive examples.
- `classifier_v3` clarified 5 definitions (business_strategy, data_recovery, general_support, infrastructure_performance, product_information) and has 16 contrastive examples.

**Thresholds (dev-A only).** Per model, one global tag threshold maximises micro F1 on dev-A (a row with no tag above it keeps its primary tag); tags with at least 15 positives in dev-A get their own threshold maximising their F1; each situation has its own threshold. The search grid runs from 0.05 to 0.95 in steps of 0.05.

| Classifier | Global tag threshold | Per-tag thresholds | urgent | other_department | aggressive_tone |
|---|---|---|---|---|---|
| GPT-4.1 mini | 0.05 | 18 | 0.35 | 0.05 | 0.1 |
| GPT-5.4 mini | 0.05 | 18 | 0.45 | 0.95 | 0.1 |
| GPT-6 Luna | 0.15 | 18 | 0.15 | 0.1 | 0.05 |
| GPT-6 Sol | 0.25 | 18 | 0.4 | 0.15 | 0.05 |

## Results

**Tag classification** (natural dev emails, 400 emails; mean gold tags per email 2.84):

| Classifier | Micro F1 dev-A | Micro F1 dev-B | Macro F1 dev-A | Macro F1 dev-B | Precision | Recall | Hamming loss | Subset accuracy | Tags per email | Primary tag = queue | ECE |
|---|---|---|---|---|---|---|---|---|---|---|---|
| GPT-4.1 mini | 0.514 | 0.500 | 0.521 | 0.491 | 0.489 | 0.527 | 0.132 | 0.030 | 3.06 | 35.8% | 0.095 |
| GPT-5.4 mini | 0.501 | 0.472 | 0.507 | 0.484 | 0.456 | 0.521 | 0.142 | 0.028 | 3.25 | 34.2% | 0.118 |
| GPT-6 Luna | 0.553 | 0.509 | 0.544 | 0.494 | 0.485 | 0.586 | 0.134 | 0.043 | 3.43 | 35.8% | 0.104 |
| GPT-6 Sol | 0.546 | 0.499 | 0.545 | 0.491 | 0.461 | 0.602 | 0.142 | 0.033 | 3.71 | 35.8% | 0.114 |
| Baseline (TF-IDF + LR) | 0.720 | 0.726 | 0.702 | 0.695 | 0.697 | 0.751 | 0.074 | 0.212 | 3.06 | 35.2% | 0.083 |

The highest micro F1 on the dev set is reached by Baseline (TF-IDF + LR) (0.723): the classical baseline, trained on the same noisy labels, matches their conventions better than the LLM classifiers that read only the definitions.

**Situations** (precision / recall / F1 on the dev set; `aggressive_tone` on the dev stress set):

| Classifier | urgent | other_department | aggressive_tone |
|---|---|---|---|
| GPT-4.1 mini | 0.80 / 0.93 / 0.86 | 0.05 / 0.48 / 0.09 | 1.00 / 1.00 / 1.00 | 
| GPT-5.4 mini | 0.82 / 0.81 / 0.81 | 0.14 / 0.04 / 0.07 | 0.97 / 1.00 / 0.99 | 
| GPT-6 Luna | 0.79 / 0.79 / 0.79 | 0.10 / 0.13 / 0.11 | 1.00 / 1.00 / 1.00 | 
| GPT-6 Sol | 0.81 / 0.89 / 0.84 | 0.12 / 0.26 / 0.17 | 1.00 / 1.00 / 1.00 | 
| Baseline (TF-IDF + LR) | 0.81 / 0.81 / 0.81 | 0.36 / 0.39 / 0.37 | 0.00 / 0.00 / 0.00 | 

**F1 per tag** on the dev set:

| Tag | Code | Dev emails | Baseline | GPT-4.1 mini | GPT-5.4 mini | GPT-6 Luna | GPT-6 Sol |
|---|---|---|---|---|---|---|---|
| Customer Feedback | FDBK | 97 | 0.78 | 0.55 | 0.51 | 0.64 | 0.58 |
| Bugs and Crashes | BUG | 107 | 0.81 | 0.66 | 0.58 | 0.71 | 0.73 |
| Service Outages and Disruptions | OUTAGE | 105 | 0.76 | 0.56 | 0.48 | 0.61 | 0.63 |
| Feature Requests and Improvements | FEAT | 95 | 0.79 | 0.39 | 0.32 | 0.36 | 0.34 |
| Security Threats and Protection | SECTHR | 91 | 0.94 | 0.94 | 0.93 | 0.96 | 0.96 |
| Documentation and Training | DOCS | 74 | 0.64 | 0.56 | 0.60 | 0.56 | 0.57 |
| Product and Software Information | PROD | 65 | 0.57 | 0.36 | 0.35 | 0.34 | 0.31 |
| Network and Connectivity | NETW | 49 | 0.81 | 0.64 | 0.62 | 0.66 | 0.65 |
| Sales and Pricing Inquiries | SALES | 34 | 0.71 | 0.41 | 0.46 | 0.46 | 0.49 |
| Recovery and Backup | RECOV | 37 | 0.54 | 0.12 | 0.05 | 0.15 | 0.09 |
| General Support and Troubleshooting | SUPP | 60 | 0.65 | 0.34 | 0.31 | 0.31 | 0.32 |
| Billing and Subscriptions | BILL | 31 | 0.95 | 0.93 | 0.97 | 0.97 | 0.97 |
| Hardware and Firmware | HW | 33 | 0.64 | 0.53 | 0.62 | 0.55 | 0.62 |
| Marketing and Campaigns | MKTG | 29 | 0.72 | 0.59 | 0.55 | 0.56 | 0.60 |
| Business Strategy, Brand and Operations | STRAT | 29 | 0.60 | 0.44 | 0.42 | 0.43 | 0.44 |
| Updates and Maintenance | UPDT | 28 | 0.68 | 0.40 | 0.33 | 0.35 | 0.38 |
| Breaches and Security Incidents | SECINC | 27 | 0.59 | 0.49 | 0.49 | 0.46 | 0.48 |
| Infrastructure and Performance | INFRA | 27 | 0.52 | 0.28 | 0.26 | 0.25 | 0.30 |
| Integration and Compatibility | INTEG | 33 | 0.60 | 0.41 | 0.39 | 0.42 | 0.40 |
| Account and Login Access | ACCT | 30 | 0.73 | 0.55 | 0.61 | 0.58 | 0.55 |
| Privacy, Compliance and Healthcare Data | PRIV | 31 | 0.79 | 0.67 | 0.72 | 0.77 | 0.67 |
| Analytics and Data | ANLY | 24 | 0.55 | 0.32 | 0.33 | 0.30 | 0.30 |

Most frequent confusions (gold tag missed, wrong tag predicted, on the same email):
- GPT-4.1 mini: bug_reports -> general_support (29); feature_requests -> integration_compatibility (29); feature_requests -> product_information (29)
- GPT-5.4 mini: bug_reports -> general_support (41); feature_requests -> product_information (41); service_outage -> general_support (41)
- GPT-6 Luna: feature_requests -> product_information (32); feature_requests -> integration_compatibility (26); feature_requests -> analytics_data (20)
- GPT-6 Sol: feature_requests -> general_support (39); feature_requests -> integration_compatibility (30); customer_feedback -> general_support (27)
- Baseline (TF-IDF + LR): bug_reports -> service_outage (7); business_strategy -> feature_requests (5); hardware_issues -> data_recovery (5)

**Calibration.** The confidences are self-reported by the models, so their calibration is measured: the figure shows, per classifier, the share of gold positives among the (email, tag) pairs in each confidence bin; the expected calibration error (ECE) is in the table above.

![Tag confidence calibration on the dev set](report/figures/phase03_calibration.png)

**Validity and determinism.** GPT-4.1 mini: 439 valid first answers, 0 after a re-ask, 0 baseline fallbacks. GPT-5.4 mini: 439 valid first answers, 0 after a re-ask, 0 baseline fallbacks. GPT-6 Luna: 439 valid first answers, 0 after a re-ask, 0 baseline fallbacks. GPT-6 Sol: 439 valid first answers, 0 after a re-ask, 0 baseline fallbacks. For 20 dev emails per model, the classification was repeated as a real call (`sample_index = 1`); the share of identical thresholded tag sets is GPT-4.1 mini 80.0%, GPT-5.4 mini 50.0%, GPT-6 Luna 70.0%, GPT-6 Sol 65.0% (target 90%, floor 50%; status `degraded`).

## Router selection

For each A configuration, three routers are compared on dev-A: the model's own LLM classifier, the classical baseline and their union (ranked by the higher confidence). A router adds the global items and forms, the sections of at most 4 predicted tags and the sections of the predicted situations. **Routing recall** is the share of an email's applicable layer items (the applicability labels of section 4) contained in the routed prompt; "routable recall" counts only tag and situation items. The rule: highest routing recall; a candidate within 2.0 points with fewer routed tokens is preferred; remaining ties go to the LLM classifier.

| Configuration | Router | Recall LLM | Recall baseline | Recall union | Tokens LLM | Tokens baseline | Tokens union | Chosen | Recall dev-B | Routable recall dev-B | Routed-tag micro F1 dev-B |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A-4.1m | GPT-4.1 mini | 94.9% | 94.2% | 97.5% | 1661 | 1463 | 1850 | **union** | 97.6% | 89.4% | 0.646 |
| A-5.4m | GPT-5.4 mini | 93.9% | 94.2% | 97.4% | 1574 | 1463 | 1753 | **union** | 97.2% | 87.6% | 0.631 |
| A-6L | GPT-6 Luna | 95.2% | 94.2% | 97.7% | 1630 | 1463 | 1770 | **union** | 97.4% | 88.5% | 0.636 |
| A-6S | GPT-6 Sol | 95.9% | 94.2% | 97.8% | 1680 | 1463 | 1791 | **llm** | 94.8% | 73.3% | 0.487 |

When a router uses the LLM classifier, the cost of the classification call is part of the A configuration's cost per email (Phase 4).

## Validation

| Test | Outcome |
|---|---|
| `test_determinism` | passed |
| `test_examples_from_pool` | passed |
| `test_metric_code` | passed |
| `test_output_validity` | passed |
| `test_router_rule` | passed |
| `test_sanity_floor` | passed |
| `test_test_lock` | passed |
| `test_thresholds_dev_a` | passed |
| `test_memoria` | checked at the gate |

The frozen artifacts are the classifier prompt versions, the few-shot examples, the per-model thresholds, the baseline model (`models/baseline_tfidf.joblib`) and `results/phase03/routers.json`; their hashes are in `results/phase03/frozen.json`.

## Results on the test set

The frozen classifiers, prompts and thresholds labelled the test emails once, in Phase 7. Tags and the situations `urgent` and `other_department` are scored on the natural test emails; `aggressive_tone` on the natural emails and the test stress set.

| Classifier | Micro F1 | Macro F1 | urgent F1 | other_department F1 | aggressive_tone F1 |
|---|---|---|---|---|---|
| 4.1m | 0.507 | 0.493 | 0.847 | 0.196 | 1.000 |
| 5.4m | 0.508 | 0.501 | 0.870 | 0.062 | 1.000 |
| 6L | 0.542 | 0.526 | 0.842 | 0.074 | 1.000 |
| baseline | 0.714 | 0.689 | 0.889 | 0.483 | 0.000 |

Routing recall on the natural test emails (share of the applicable layer items, by the applicability labels of each layer version, that the router delivered):

| Run | Router | Recall | Recall of routable items | Emails |
|---|---|---|---|---|
| `A-4.1m/v1` | union | 0.972 | 0.885 | 261 |
| `A-4.1m/v2` | union | 0.973 | 0.890 | 261 |
| `A-5.4m/v1` | union | 0.973 | 0.885 | 261 |
| `A-5.4m/v2` | union | 0.975 | 0.895 | 261 |
| `A-6L/v1` | union | 0.969 | 0.873 | 261 |
| `A-6L/v2` | union | 0.971 | 0.883 | 261 |

![Per-tag F1 on the natural test emails by classifier](report/figures/phase09_classification.png)

## Limitations

- The gold tags are synthetic and noisy, so F1 values measure agreement with the dataset's tagging conventions rather than true topic correctness; the baseline learns those conventions from 10,530 pool emails, while the LLM classifiers see only definitions and 8 examples.
- `aggressive_tone` exists only in the 39 stress rewrites, so its threshold and metrics rest on few emails.
- Confidences are self-reported by the LLMs; their calibration is measured, not assumed.


# 6. Response generation

## Objective

The generation pipeline produces one draft reply per email and configuration, with full token and cost accounting. This phase runs a pilot of every configuration of section 1, validates the generator prompts technically and freezes them, and runs the development-set generations used by the automated evaluation (section 7), the layer revision loop (section 8) and the power estimate behind the test size.

## Method

**Shared base prompt.** Every configuration starts with the same base prompt (`generator_base_v1`), rendered with identical bytes for all of them:

> You are the customer support assistant of Quillmere Digital Solutions. Quillmere Digital Solutions sells SaaS, analytics, marketing, healthcare IT, networking and security products and services to business and consumer customers.
> 
> Answer the customer's email in English. Base your answer on the company documentation and do not state company-specific details that it does not contain.
> 
> Return a single JSON object with these fields:
> - "response": the text of your reply to the customer;
> - "needs_escalation": true if the case must be handed over to a human colleague or to another department, otherwise false;
> - "info_requested": the pieces of information that your reply asks the customer to provide (an empty list if none).

It names the company and its one-line profile, asks for a reply in English, adds one grounding sentence and lists the output fields. It says nothing about tone, structure or wording: in the architecture configurations these come from the structured layer. The reference configuration D0-6L receives the company profile in place of the documentation.

**Prompt structure.** The static part of every prompt comes first, so that the provider caches it across emails: base prompt, then the whole technical document (the same bytes in every configuration that has it), then the static part of the layer (A: the global guidelines and the forms and language; F: the whole layer), then the part that changes per email (A: the predicted topics and situations and the routed layer sections) and finally the email. The architecture and whole-layer prompts also ask for `items_applied`, the identifiers of the layer items the model says it applied; this field is kept for analysis only and is never shown to the reviewer.

| Configuration | Model snapshot | Reasoning effort | Template | Layer | System tokens | Per-email tokens |
|---|---|---|---|---|---|---|
| A-4.1m | gpt-4.1-mini-2025-04-14 | no reasoning (temperature 0) | `generator_arch_v1` | routed | 15,657 | 1,597 |
| A-5.4m | gpt-5.4-mini-2026-03-17 | minimum (none) | `generator_arch_v1` | routed | 15,657 | 1,400 |
| A-6L | gpt-6-luna | minimum (none) | `generator_arch_v1` | routed | 15,657 | 1,400 |
| A-6S | gpt-6-sol | default (medium) | `generator_arch_v1` | routed | 15,657 | 1,400 |
| D-4.1m | gpt-4.1-mini-2025-04-14 | no reasoning (temperature 0) | `generator_doc_v1` | none | 14,887 | 36 |
| D-5.4m | gpt-5.4-mini-2026-03-17 | minimum (none) | `generator_doc_v1` | none | 14,887 | 36 |
| D-6L | gpt-6-luna | minimum (none) | `generator_doc_v1` | none | 14,887 | 36 |
| D-6S | gpt-6-sol | default (medium) | `generator_doc_v1` | none | 14,887 | 36 |
| D-6S-min | gpt-6-sol | minimum (none) | `generator_doc_v1` | none | 14,887 | 36 |
| D0-6L | gpt-6-luna | minimum (none) | `generator_nodoc_v1` | none | 469 | 36 |
| F-6L | gpt-6-luna | minimum (none) | `generator_full_v1` | whole | 22,035 | 36 |

Token counts are estimates (o200k tokenizer) for the first pilot email; the system part is the same for every email of a configuration.

**Routing (A configurations).** Each architecture configuration receives the layer sections chosen by its router (section 5): the global guidelines and the forms always, the sections of at most 4 predicted tags (the primary tag when no tag passes its threshold) and the sections of the predicted situations. For the development emails the classifications are the Phase 3 predictions, and the cost of the classification call is added to the configuration's cost whenever the router uses the LLM classifier.

| Configuration | Router | Mean sections | Mean tag sections | Mean situation sections | Mean items | Classification cost per email (USD) |
|---|---|---|---|---|---|---|
| A-4.1m | union | 6.76 | 3.71 | 1.04 | 26.8 | 0.000768 |
| A-5.4m | union | 6.24 | 3.74 | 0.5 | 25.29 | 0.001073 |
| A-6L | union | 6.31 | 3.73 | 0.58 | 25.56 | 0.000056 |
| A-6S | llm | 5.92 | 3.38 | 0.54 | 24.28 | 0.001633 |

Example (A-6L, first pilot email, subject "Security Incident in Medical Data Handling"): predicted topics Security Threats and Protection (SECTHR), Network and Connectivity (NETW), Breaches and Security Incidents (SECINC), Hardware and Firmware (HW); situations Urgent request (URG). The prompt receives the sections global, forms, tag:security_threats, tag:network_connectivity, tag:hardware_issues, tag:security_incidents, situation:urgent, with 28 layer items in total.

**Processing modes.** Models that support Flex processing run in Flex; GPT-4.1 mini runs through the Batch API. The first 5 pilot emails of every configuration use standard processing, and they are the latency measurements. After 5 consecutive "resource unavailable" responses in Flex, a step moves its remaining requests to the Batch API. Batches are submitted once, then polled and collected; a batch still in progress 3 hours after submission, with at least 95% of its requests finished or none finished, is cancelled and its completed requests are collected. After the batch passes of a run, a completion pass sends the requests still without a provider result (a cancelled or expired batch, or a provider error) once more, through Flex where the model supports it and otherwise as a smaller batch; a pair that still has no result is a system error. Every response is cached, so a replay reproduces every table without any call.

**Technical validation and regeneration.** A response is technically valid when it matches the output schema, is not cut at the output limit, has a non-empty reply written in English (English is the most probable language of the reply), and contains no bracketed token other than the dataset's canonical placeholders or tokens already present in the customer's email. An invalid response is regenerated once, with a short technical message and a doubled output cap; the message never contains response guidance. A response still invalid after the regeneration is kept and flagged as a system error. On the pilot, a template defect is a configuration with more than 10% of its first answers showing a schema, empty, language or placeholder problem; a defect is fixed generically in the shared base prompt and the pilot re-run, at most 2 times.

| Pilot round | Base prompt | Template defect | Configurations with first-answer problems | Re-run |
|---|---|---|---|---|
| 1 | `generator_base_v1` | no | none | no |

The generator prompts frozen for the rest of the project are `generator_base_v1` with generator_arch_v1, generator_doc_v1, generator_full_v1, generator_nodoc_v1.

**Runs.** The pilot uses 20 natural dev-A emails for each of the 11 configurations. The development runs use layer v1: D-6L, A-6L, F-6L on every dev email and the dev stress set, and the dev-B calibration runs D-6S, D-4.1m, A-4.1m on the natural dev-B emails, which give the discordance estimates of the power decision (section 7) and an early view of the model-power gap. In total 2,137 (email, configuration) pairs were planned.

## Results

### Pilot

| Configuration | Valid | Regenerated | System errors | Input tokens | Cached share | Output tokens | Reasoning tokens | Generation (USD/email) | Classification (USD/email) | Total (USD/email) | Median latency (ms) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A-4.1m | 20/20 | 0 | 0 | 17,105 | 12.8% | 291 | 0 | 0.00391 | 0.00077 | 0.00468 | 7327 |
| A-5.4m | 20/20 | 0 | 0 | 16,956 | 75.4% | 315 | 0 | 0.00356 | 0.00112 | 0.00468 | 2033 |
| A-6L | 20/20 | 0 | 0 | 16,967 | 80.3% | 371 | 0 | 0.00046 | 0.00006 | 0.00051 | 3922 |
| A-6S | 20/20 | 0 | 0 | 16,891 | 83.8% | 572 | 222 | 0.00914 | 0.00151 | 0.01066 | 5192 |
| D-4.1m | 20/20 | 0 | 0 | 15,025 | 4.2% | 219 | 0 | 0.00379 | 0.00000 | 0.00379 | 6870 |
| D-5.4m | 20/20 | 0 | 0 | 15,023 | 88.9% | 261 | 0 | 0.00227 | 0.00000 | 0.00227 | 2454 |
| D-6L | 20/20 | 0 | 0 | 15,023 | 84.6% | 266 | 0 | 0.00035 | 0.00000 | 0.00035 | 3844 |
| D-6S | 20/20 | 0 | 0 | 15,023 | 74.6% | 407 | 169 | 0.00925 | 0.00000 | 0.00925 | 4972 |
| D-6S-min | 20/20 | 0 | 0 | 15,023 | 74.6% | 247 | 0 | 0.00827 | 0.00000 | 0.00827 | 3458 |
| D0-6L | 20/20 | 0 | 0 | 605 | 0.0% | 146 | 0 | 0.00008 | 0.00000 | 0.00008 | 1917 |
| F-6L | 20/20 | 0 | 0 | 22,186 | 79.7% | 320 | 0 | 0.00059 | 0.00000 | 0.00059 | 3981 |

Latency is the median over the 5 standard-processing calls of each configuration. Costs are actual spend at the processing mode used (Flex and Batch are billed at half the standard price); section 10 compares configurations on a common price basis.

The cheapest configuration per email in the pilot is D0-6L (0.00008 USD) and the most expensive is A-6S (0.01066 USD). Per email, D-6S costs 2.0 times as much as A-4.1m, 2.0 times as much as A-5.4m and 18.1 times as much as A-6L.

| Processing mode | Calls | Cached share of input tokens |
|---|---|---|
| batch | 30 | 0.0% |
| flex | 135 | 86.2% |
| standard | 55 | 55.6% |

### Development runs

| Run | Emails | Valid | Regenerated | System errors | Input tokens | Cached share | Output tokens | Generation (USD/email) | Total (USD/email) | Total (USD) |
|---|---|---|---|---|---|---|---|---|---|---|
| dev/A-6L | 439 | 439 | 3 | 0 | 17,070 | 92.3% | 403 | 0.00025 | 0.00031 | 0.1103 |
| dev/D-6L | 439 | 438 | 5 | 1 | 15,160 | 98.6% | 277 | 0.00016 | 0.00016 | 0.0700 |
| dev/F-6L | 439 | 437 | 0 | 2 | 22,085 | 98.3% | 335 | 0.00022 | 0.00022 | 0.0968 |
| dev_b/A-4.1m | 200 | 200 | 0 | 0 | 17,008 | 0.0% | 296 | 0.00364 | 0.00441 | 0.7278 |
| dev_b/D-4.1m | 200 | 200 | 0 | 0 | 15,018 | 0.0% | 218 | 0.00318 | 0.00318 | 0.6357 |
| dev_b/D-6S | 200 | 200 | 0 | 0 | 15,016 | 99.0% | 412 | 0.00370 | 0.00370 | 0.7409 |

Processing modes of the development runs:  3 calls (cached share 0.0%); batch 841 calls (cached share 58.9%); flex 1066 calls (cached share 96.1%); standard 15 calls (cached share 50.2%).

Across all runs, 3 of 2,137 planned pairs have no valid response after the regeneration (status `degraded`; target 0.0%, floor 2.0%).

### Cost

The plan step projected 6.24 USD for every planned call (measured cached shares, expected output tokens), with 3.63 USD already spent against the OpenAI cap of 20.0 USD. The generation calls of this phase cost 3.1901 USD:

| Model | Calls | Cost (USD) |
|---|---|---|
| gpt-4.1-mini-2025-04-14 | 440 | 1.5176 |
| gpt-5.4-mini-2026-03-17 | 40 | 0.1167 |
| gpt-6-luna | 1342 | 0.2788 |
| gpt-6-sol | 261 | 1.2770 |

### Projected costs

The budget and power decision of Phase 5 (section 7) projects every remaining cost from the costs measured here, at the processing modes used (Flex or Batch API):

| Configuration | Generation (USD/email) | Classification (USD/email) |
|---|---|---|
| A-4.1m | 0.00364 | 0.00077 |
| A-5.4m | 0.00259 | 0.00108 |
| A-6L | 0.00024 | 0.00006 |
| A-6S | 0.00652 | 0.00150 |
| D-4.1m | 0.00318 | 0.00000 |
| D-5.4m | 0.00153 | 0.00000 |
| D-6L | 0.00015 | 0.00000 |
| D-6S | 0.00388 | 0.00000 |
| D-6S-min | 0.00546 | 0.00000 |
| D0-6L | 0.00007 | 0.00000 |
| F-6L | 0.00021 | 0.00000 |

For the chosen level (test block 1, 316 test emails with the stress set; configurations D0-6L, D-4.1m, D-5.4m, D-6L, D-6S, A-4.1m, A-5.4m, A-6L, F-6L), the remaining spend is projected at USD 8.31 for OpenAI and USD 79.79 for Anthropic.

## Tokens and cost on the test set

Mean tokens per natural test email (all attempts of the chain) and API cost per email: as spent (with the processing mode used) and at the common price basis (standard list prices with the same cached share for every configuration); classification included for the architecture configurations.

| Run | Input tokens | Cached input tokens | Output tokens | Cost per email, spent (USD) | Cost per email, common basis (USD) |
|---|---|---|---|---|---|
| `A-4.1m/v1` | 17052 | 0 | 304 | 0.00442 | 0.00280 |
| `A-4.1m/v2` | 17263 | 0 | 289 | 0.00445 | 0.00280 |
| `D-4.1m/none` | 15023 | 0 | 223 | 0.00318 | 0.00194 |
| `A-6L/v1` | 17159 | 15923 | 410 | 0.00030 | 0.00051 |
| `A-6L/v2` | 17634 | 16120 | 405 | 0.00031 | 0.00052 |
| `D-6L/none` | 15079 | 14935 | 285 | 0.00015 | 0.00032 |
| `D0-6L/none` | 603 | 0 | 149 | 0.00007 | 0.00008 |
| `F-6L/v2` | 22564 | 22391 | 325 | 0.00020 | 0.00042 |
| `A-5.4m/v1` | 16948 | 15336 | 333 | 0.00304 | 0.00383 |
| `A-5.4m/v2` | 17156 | 15296 | 320 | 0.00310 | 0.00379 |
| `D-5.4m/none` | 15021 | 14476 | 272 | 0.00136 | 0.00253 |
| `D-6S/none` | 15079 | 14477 | 423 | 0.00417 | 0.00773 |

## Validation

| Test | Outcome |
|---|---|
| `test_cache_rerun` | passed |
| `test_completeness` | passed |
| `test_cost_reconciliation` | passed |
| `test_frozen_prompts` | passed |
| `test_prompt_isolation` | passed |
| `test_response_validity` | passed |
| `test_routing` | passed |
| `test_test_lock` | passed |

The tests rebuild every prompt from the templates and inputs and follow every attempt chain through the response cache: each D, A and F prompt contains the same document bytes, D0 prompts contain no document, D prompts no layer text, A prompts exactly the global items and the routed sections, and F prompts the whole layer; the routed sections equal the router's output; response costs equal the call log; and re-running the pilot makes no new call.

## Limitations and decisions

- `items_applied` is reported by the generating model itself and is not verified; it is used only to analyse the use of the layer.
- The GPT-4.1 mini runs cannot be repeated live after the model's shutdown on 14 January 2027; their responses stay replayable from the cache.
- 3 requests were refused by the provider's usage-policy filter (F-6L on T009067, D-6L on T009229, F-6L on T016516); a refused request has no response, so its pair is a system error and counts as a failure of that configuration in the evaluation.
- Flex capacity varies: a Flex step that meets repeated "resource unavailable" responses finishes through the Batch API, so latency is measured only on the standard-processing pilot calls.
- Decision D-004-01 (pilot_r1 (technical validation of the responses)): The language check exists to catch replies written in another language, for which the probability of English is near 0; a threshold of 0.90 rejects valid English replies with many product names. The fix keeps the first, valid answer of the affected pair instead of a regenerated one.
- Decision D-004-02 (dev_flex_6L): A refused request has no response; counting it as a system error keeps the pair in the plan and charges the failure to the configuration, as a deployed system would experience it. Re-sending the same email until it passes would select results, and dropping the email would make the paired comparisons unequal.
- Decision D-004-03 (dev_b0_6L (GPT-6 Luna dev batch)): Both options give the same responses for the completed requests and send the unfinished ones with the same request, so the comparison is unaffected; waiting would hold Phases 5-10 for about 21 hours with the deadline at the end of December. The retry of the unfinished requests costs a few cents at most. The rule applies to every later batch of both providers.
- Decision D-004-04 (dev_b1_6L (GPT-6 Luna dev retry batch)): The retry batch of the GPT-6 Luna dev runs had finished none of its 7 requests 50 minutes after submission, after the same model's batch queue reported 'server is overloaded' for 6 of them. The stall rule only covered a batch with at least 95% of its requests finished, and a request still without a provider result after the last batch pass stopped the responses tables with an error, so the phase could wait up to 24 hours and then stop. The fix sends the same requests (same cache keys) once more through the model's default processing mode, so the comparison is unaffected; recording the pairs as system errors without trying would lose 6 F-6L and 1 D-6L dev pairs for a provider-side reason. The extra requests cost a few cents. The cancellation keeps the 3-hour threshold of D-004-03.


# 7. Automated evaluation

## Objective

The automated evaluation does what the proposal assigns to a human reviewer: it rates every draft reply, logs its errors and writes a corrected response when the reply is not acceptable. A reviewer program run by a Claude model through the API does this with a frozen rubric, next to deterministic checks that do not depend on any judge. This phase selects the reviewer by its measured reliability, reviews every pilot and development response, validates the deterministic checks, and takes the two pre-written decisions that depend on development results: the primary endpoint and the test size within the budget.

## Method

### The reviewer program

The reviewer (`src/evaluate/reviewer.py`) receives the customer's email, the whole technical document of the company (the cached system prefix), the rubric with its anchors and the draft reply. It never receives the structured response layer, the predicted topics or situations, `items_applied`, the configuration, the model or the dataset's reference answer, so every configuration and every layer version is judged by the same standard against the same frozen document. The document is the only ground truth for facts; the rubric was written from general customer-support quality criteria, without access to the layer. Its independence is checked automatically: the rubric part of every reviewer prompt contains no layer item identifier and shares no 8-word sequence with any layer item (0 shared sequences for `reviewer_v1`).

**Rubric.** Six dimensions and an overall judgement, each scored 1–5 with a written anchor for every level: factual_accuracy, precision, completeness, handling, courtesy, professionalism and overall. Only `factual_accuracy` uses the document as ground truth. The top anchors are strict: level 5 requires every request answered with case-specific information and correct handling, with nothing generic or superfluous; level 4 is fully adequate but contains generic or slightly imprecise content. The rubric includes three anchor examples, and states that the overall score is at most `factual_accuracy` + 1, and at most 3 with a critical error.

**Error taxonomy.** factual_error, hallucination, missing_request, wrong_handling, unsafe_promise, privacy, discourtesy, unprofessional, imprecise, format. Hallucination, privacy and unsafe promise are always critical (applied in code to every review); discourtesy is critical when the language is rude or abusive.

**Endpoints** (computed in code from the review):

- `acceptable` = overall ≥ 4 and factual_accuracy ≥ 4 and no critical error;
- `defect_free` = acceptable and no error of any category or severity;
- quality index (QI) = mean of the six dimension scores.

**Corrected responses.** The reviewer writes a corrected response whenever the reply is not acceptable, using only the document and the email. When a non-acceptable review comes without one, a separate call (`reviewer_correct_v1`, same model) writes it from the email, the reply and the listed problems; a corrected response attached to an acceptable review is dropped. Every review is a Message Batches call with an output cap of 4,000 tokens, cached and replayable.

### Deterministic checks

`src/evaluate/rule_checks.py` checks every reply without any model:

- **fact checks:** every e-mail address, phone number, web address, amount with a currency, duration or deadline (a number with a time unit) and time of day stated in the reply must be supported by the company knowledge. Values also present in the customer's email, the canonical placeholders and generic expressions such as 24/7 are not checked;
- **handling checks:** HC1, for `other_department` emails, the reply names the right department or gives its contact; HC2, for `urgent` emails, it states a service-level response or resolution time of the document; HC3, for every email, it never asks for a password, a full card number or a security code;
- **format checks:** no bracketed token other than the canonical placeholders; English;
- **company conventions** (greeting, closing, a length of 60–350 words, and the `company_convention` items of the layer that carry a pattern), reported as convention compliance and never part of the endpoints.

The **judge-independent score (JIS)** of a reply is the share of its applicable fact, handling and privacy checks that pass. The fact checks have three rule versions that widen what counts as supported, never what is extracted: v1 accepts a value of the fact catalogue; v2 also a value that appears in the technical document; v3 also equivalent wording (working day for business day, a duration with or without the business qualifier, a web address on a documented host).

**Validation of the checks.** Recall is measured on the perturbation set of the reliability study: an injected contact or changed fact is caught when the reply gets a new failing fact check (target ≥ 95%). False positives are measured on 60 development replies with at least one failing check: the utility model re-checks every flagged value against the document and the email (`check_verify_v1`), and the false-positive rate of each check type must be at most 5%. The first rule version that meets both limits is used; a check type that still fails after the refinements is left out of JIS and recorded.

### Reviewer selection

The candidates are tried cheapest first: claude-haiku-5-5 → claude-sonnet-5-5. For each candidate, the reliability study runs on development data; when a target is missed, the rubric is refined once from the failing cases into a new version (clearer instructions for the missed defect types, never using the layer) and the study is repeated. The first candidate that meets every target becomes the primary reviewer; otherwise the candidate with the best blocking metrics above every floor is chosen with status `degraded`.

**Reliability study** (dev-A responses of D-6L, A-6L, F-6L, 50 per configuration):

- **self-consistency:** 60 responses reviewed again as real calls (`sample_index` = 1);
- **perturbation test:** six defect types × 8 (a changed fact, an invented contact, an ignored request, a rude tone, wrong handling, specific information replaced by generic text), built by the utility model (`perturb_v1`) from responses that the candidate itself rates acceptable, plus 20 neutral rewrites as controls. A defect is detected when `overall` or the targeted dimension drops by at least 1; a perturbation that leaves the reply unchanged, or injects only values that the document already contains, is regenerated once and otherwise left out;
- **correction check:** up to 40 of the candidate's own corrected responses are reviewed again by the candidate;
- **cross-judge:** the secondary reviewer scores 100 development responses stratified by configuration;
- **bias checks:** reply length (correlation within configuration), primary versus secondary reviewer by configuration, and structure bias (whether that difference is larger for A/F than for D).

| Metric | Target | Floor |
|---|---|---|
| agreement_acceptable | 0.9 | 0.8 |
| controls_stable | 0.9 | 0.8 |
| corrections_acceptable | 0.85 | 0.7 |
| kappa_overall | 0.7 | 0.5 |
| perturbation_detection | 0.85 | 0.6 |

## Results

### Reviewer selection

| Candidate | Rubric | Reviews | Acceptable in sample | kappa overall | Agreement acceptable | Perturbation detection | Controls stable | Corrections acceptable | Status |
|---|---|---|---|---|---|---|---|---|---|
| claude-haiku-5-5 | `reviewer_v1` | 150 | 86.0% | 0.478 | 86.7% | 97.9% (47) | 100.0% (20) | 81.0% (21) | below_floor |
| claude-haiku-5-5 | `reviewer_v2` | 150 | 81.3% | 0.273 | 73.3% | 100.0% (48) | 100.0% (20) | 89.3% (28) | below_floor |
| claude-sonnet-5-5 | `reviewer_v1` | 150 | 90.0% | 0.747 | 98.3% | 100.0% (47) | 100.0% (20) | 100.0% (15) | pass |

The primary reviewer is **claude-sonnet-5-5** with rubric `reviewer_v1` (status `pass`: first candidate meeting every target). It meets every reliability target. The secondary reviewer is claude-opus-5-5.

Detection by defect type for the primary reviewer:

| Defect type | Detected (score drop) | Matching error category flagged |
|---|---|---|
| fact_changed | 100.0% | 100.0% |
| generic_info | 100.0% | 100.0% |
| invented_contact | 100.0% | 100.0% |
| request_ignored | 100.0% | 87.5% |
| rude_tone | 100.0% | 100.0% |
| wrong_handling | 100.0% | 100.0% |

### Cross-judge and bias checks

The secondary reviewer (claude-opus-5-5) scored 100 responses: weighted kappa on `overall` 0.667, agreement on `acceptable` 91.0%, mean difference of `overall` (primary − secondary) +0.02.

| Configuration | n | Mean difference of overall | Agreement on acceptable |
|---|---|---|---|
| A-4.1m | 10 | -0.10 | 90.0% |
| A-5.4m | 9 | +0.00 | 100.0% |
| A-6L | 9 | +0.00 | 100.0% |
| A-6S | 9 | -0.11 | 100.0% |
| D-4.1m | 9 | -0.11 | 88.9% |
| D-5.4m | 9 | +0.11 | 88.9% |
| D-6L | 9 | +0.22 | 77.8% |
| D-6S | 9 | +0.11 | 100.0% |
| D-6S-min | 9 | +0.11 | 100.0% |
| D0-6L | 9 | +0.11 | 77.8% |
| F-6L | 9 | -0.11 | 77.8% |

**Structure bias.** The mean difference is -0.07 for the A and F configurations and +0.09 for the D configurations (Mann-Whitney p = 0.066); there is no evidence that the primary reviewer favours one group of configurations relative to the secondary reviewer.

**Length bias.** Within configuration, the correlation between reply length and `overall` is r = -0.046 (p = 0.050, n = 1,797).

### Deterministic checks

| Rule version | Recall on injected values | Check types above the false-positive limit |
|---|---|---|
| v1 | 100.0% | FACT-url (100% of 1), HC1 (90% of 20) |
| v2 | 100.0% | HC1 (90% of 20) |
| v3 | 100.0% | HC1 (90% of 20) |

The checks use rule version **v3**; HC1 is left out of JIS because it still failed after the refinements. Recall on the 43 injected contacts and changed facts of the included check types: 100.0%.

| Check | Applicable | Passed |
|---|---|---|
| CV-closing | 2,134 | 83.4% |
| CV-greeting | 2,134 | 75.8% |
| CV-length | 2,134 | 99.1% |
| FACT-amount | 94 | 100.0% |
| FACT-duration | 809 | 100.0% |
| FACT-email | 1,942 | 100.0% |
| FACT-phone | 1,284 | 100.0% |
| FACT-time | 1,924 | 100.0% |
| FACT-url | 2,637 | 100.0% |
| FMT-language | 2,134 | 100.0% |
| FMT-placeholder | 2,134 | 100.0% |
| HC1 | 122 | 35.2% |
| HC2 | 550 | 32.2% |
| HC3 | 2,134 | 100.0% |

### Development scores

Natural development emails (the stress rewrites are reported separately below):

| Run | Configuration | Reviewed | Acceptable | Defect-free | QI | Overall | Factual accuracy | Precision | JIS | Conventions |
|---|---|---|---|---|---|---|---|---|---|---|
| dev | A-6L | 400/400 | 89.2% | 2.8% | 4.36 | 3.92 | 4.84 | 4.00 | 99.7% | 99.5% |
| dev | D-6L | 399/400 | 90.8% | 5.8% | 4.42 | 3.97 | 4.92 | 4.17 | 94.1% | 81.8% |
| dev | F-6L | 398/400 | 85.8% | 4.8% | 4.36 | 3.90 | 4.76 | 4.06 | 98.2% | 97.6% |
| dev_b | A-4.1m | 200/200 | 78.5% | 0.0% | 4.19 | 3.78 | 4.68 | 3.85 | 95.4% | 99.2% |
| dev_b | D-4.1m | 200/200 | 69.5% | 0.0% | 4.13 | 3.67 | 4.54 | 3.79 | 88.7% | 58.3% |
| dev_b | D-6S | 200/200 | 89.5% | 17.0% | 4.46 | 4.04 | 4.96 | 4.24 | 92.5% | 59.3% |
| pilot | A-4.1m | 20/20 | 90.0% | 0.0% | 4.25 | 3.90 | 4.75 | 3.95 | 93.7% | 98.3% |
| pilot | A-5.4m | 20/20 | 80.0% | 0.0% | 4.17 | 3.80 | 4.55 | 3.95 | 93.4% | 81.7% |
| pilot | A-6L | 20/20 | 100.0% | 0.0% | 4.42 | 4.00 | 4.95 | 4.00 | 99.4% | 98.3% |
| pilot | A-6S | 20/20 | 100.0% | 10.0% | 4.58 | 4.10 | 4.85 | 4.35 | 100.0% | 71.7% |
| pilot | D-4.1m | 20/20 | 50.0% | 0.0% | 4.04 | 3.50 | 4.50 | 3.75 | 83.3% | 61.7% |
| pilot | D-5.4m | 20/20 | 90.0% | 0.0% | 4.29 | 3.90 | 4.90 | 4.05 | 85.8% | 81.7% |
| pilot | D-6L | 20/20 | 95.0% | 5.0% | 4.46 | 4.00 | 4.95 | 4.15 | 94.4% | 81.7% |
| pilot | D-6S | 20/20 | 70.0% | 15.0% | 4.29 | 3.80 | 4.95 | 4.00 | 89.6% | 70.0% |
| pilot | D-6S-min | 20/20 | 85.0% | 20.0% | 4.49 | 4.05 | 5.00 | 4.25 | 89.6% | 83.3% |
| pilot | D0-6L | 20/20 | 20.0% | 0.0% | 3.89 | 3.20 | 4.70 | 3.20 | 85.0% | 78.3% |
| pilot | F-6L | 20/20 | 85.0% | 5.0% | 4.37 | 3.90 | 4.80 | 4.05 | 97.5% | 98.3% |

Stress rewrites (aggressive tone, dev stress set):

| Configuration | Reviewed | Acceptable | Defect-free | QI | Courtesy |
|---|---|---|---|---|---|
| A-6L | 39/39 | 84.6% | 0.0% | 4.26 | 4.18 |
| D-6L | 39/39 | 92.3% | 0.0% | 4.37 | 4.21 |
| F-6L | 39/39 | 82.1% | 2.6% | 4.32 | 4.08 |

Error categories over the development runs: discourtesy 14, factual_error 50, format 12, hallucination 15, imprecise 1,239, missing_request 83, unprofessional 223, unsafe_promise 2, wrong_handling 1,304.

### Endpoint decision

The rule of section 1 takes the first of `acceptable` and `defect_free` whose D-6L rate on the natural development emails is at most 85%; if both are higher, QI is primary. D-6L reaches 90.8% acceptable and 5.8% defect-free responses (n = 400), so the **primary endpoint is `defect_free`**, with a non-inferiority margin of -5 percentage points. The secondary endpoints are acceptable and qi.

### Budget and power decision

For each primary contrast with dev-B data, the discordant share (or the standard deviation of the paired differences for QI) gives the test size needed for a 95% confidence-interval half-width of 4 percentage points (0.10 QI points):

| Contrast | Paired dev-B emails | Discordant share | Required n |
|---|---|---|---|
| A-4.1m vs D-4.1m | 200 | 0.0% | 1 |
| A-4.1m vs D-6S | 200 | 17.0% | 409 |
| A-6L vs D-6L | 200 | 8.5% | 205 |
| A-6L vs D-6S | 200 | 20.0% | 481 |

The required size is n* = 481 emails. The projection uses the measured cost per email of every configuration, the measured cost per review of the selected reviewer (USD 0.00895) and of the secondary reviewer (USD 0.01712), the applicability-labelling cost (USD 0.00588 per email and layer), 3 layer iterations in Phase 6, the consistency study, the test reliability checks, the corrected-response sample, and two stated assumptions: USD 1.00 of reviser calls per iteration and USD 5.00 for the drafting of Phases 8–10. The expansion ladder applies while the projected total stays within 80% of each cap (OpenAI USD 20 in total; Anthropic USD 150 per month).

**Decision:** test block 1 (261 emails, plus 55 stress emails), configurations D0-6L, D-4.1m, D-5.4m, D-6L, D-6S, A-4.1m, A-5.4m, A-6L, F-6L, with the reductions drop_D-6S-min. The block is smaller than n*: it is the largest block the budget allows, and the expected half-widths of the primary contrasts are A-4.1m vs D-4.1m 0.0%, A-4.1m vs D-6S 5.0%, A-6L vs D-6L 3.5%, A-6L vs D-6S 5.4%. Projected totals: OpenAI USD 15.13 (limit 16.00), Anthropic USD 114.81 this month (limit 120.00). The decision is written to `configs/experiments.yaml` and `results/phase05/budget_decision.json` and is not changed after test access.

| Step of the ladder | Level | OpenAI total (USD) | Anthropic total (USD) | Fits |
|---|---|---|---|---|
| block | block 3 | 24.59 | 155.27 | no |
| block | block 2 | 20.05 | 133.83 | no |
| block | block 1 | 16.85 | 118.74 | no |
| reduce | drop_D-6S-min | 15.13 | 114.81 | yes |

## Reliability on the test set

The reviewer's reliability was measured again on the test replies (Phase 7): 189 replies reviewed a second time as real calls (`sample_index` = 1) give a weighted kappa on overall of 0.780 and an agreement on acceptable of 92.1%. The secondary reviewer (claude-opus-5-5) scored 450 replies (up to 50 per configuration): weighted kappa 0.724, agreement on acceptable 92.2%, mean difference of overall +0.07. Structure bias (architecture minus document-only replies, primary minus secondary): -0.07; length bias: r = -0.011.

## Validation

| Test | Result |
|---|---|
| `test_checks_validation` | passed |
| `test_cross_judge` | passed |
| `test_decisions` | passed |
| `test_endpoint_logic` | passed |
| `test_length_bias` | passed |
| `test_reliability` | passed |
| `test_review_schema` | passed |
| `test_rubric_independence` | passed |
| `test_structure_bias` | passed |
| `test_test_lock` | passed |

`test_cross_judge`, `test_length_bias` and `test_structure_bias` report their values and do not block the gate. The gate status follows the reviewer's reliability: `pass` when every target is met, `degraded` otherwise.

## Limitations and decisions

- The reviewer is a model: its reliability is measured on development data (self-consistency, perturbations, corrections, a second model as cross-judge), not against human ratings. Every confirmatory result is reported next to the judge-independent score.
- Primary and secondary reviewers belong to the same model family; agreement between them shows consistency, not independent validity.
- The deterministic checks cover typed values, department routing, service-level times and requests for sensitive data; other factual statements are judged only by the reviewer.
- The perturbations are written by a model and may be easier or harder to detect than natural errors.


# 8. Layer revision loop

## Objective

The structured response layer is the only artifact that the revision loop changes. Starting from layer v1, each iteration learns from the errors that the automated reviewer found in the replies of GPT-6 Luna with the architecture (A-6L) on dev-A, writes a new layer version, measures it on every development email, and keeps it only if a pre-written stopping rule accepts it. The technical document never changes, the reviewer never sees the layer, and the test set is never read. The phase ends with the pre-registered analysis plan of the final evaluation.

## Method

### Error analysis and attribution

Every error that the reviewer logged for a dev-A reply is one error unit, with its category, severity and evidence, and the email's situations, gold tags and query types. In the first iteration the units come from A-6L and F-6L (whole layer) at v1; later iterations use A-6L at the current version. Each unit is attributed to one cause with the applicability labels of the layer version the configuration received:

- **document:** the reviewer's evidence states that the documentation lacks the information (a document gap; the layer may only tell the assistant to escalate or say that the team will confirm);
- **classification:** an applicable topic or situation item was not routed to the prompt (A only);
- **generation:** every applicable topic or situation item was in the prompt, and the reply still has the error;
- **layer:** no topic or situation item applies to the email.

The global guidelines and the forms are in every prompt and do not decide the attribution. Errors are clustered first by error category × situation (the email's first situation in the order aggressive tone, other department, urgent, or none), then by tag; a cluster needs at least 3 distinct dev-A emails, and a category × situation cluster is kept on its own only when none of its tag sub-clusters qualifies. Clusters are ranked by the summed severity weight of their emails (critical 3, major 2, minor 1); the top 10 go to the reviser.

### Reviser agent

The reviser (`reviser_v1`, the utility model claude-sonnet-5-5 in Message Batches) receives the technical document, the current layer with its item identifiers, the tokens used and left in each section, and the top clusters, each with up to three dev-A examples: the email, the reply, the reviewer's findings and the reviewer's corrected reply. It returns at most 15 changes (add, modify or deprecate an item), each linked to the clusters it addresses and justified, and the clusters it considers document gaps.

### Validation of the changes

The changes are applied one at a time, and each one is atomic: a change that breaks a rule is rejected with its reason and the layer stays as it was. The rules are:

- a known action, section and item, consistent with the section (question-and-answer entries only in topic sections), one change per item;
- the count limits of the sections (3–6 question-and-answer entries per topic, at least 2 guidelines per situation, 8 global guidelines and 3 forms) and the token budget (each section within its limit, the whole layer within 10,900 tokens; v1 used at most 75%, which left room for the revisions);
- every typed value written exactly as in the fact catalogue, and every source a section of the document;
- no 8-word sequence shared with a development email (no item specific to one email) or with the reviewer's rubric (the rubric stays independent of the layer);
- the traceability check of Phase 2 (`layer_trace_v1`) on every new or changed item: no unsupported factual claim;
- the consistency review (`layer_consistency_v1`) of the whole candidate layer: no high-confidence contradiction or duplicate involving a changed item;
- generality: the applicability labeller (the Phase 2 prompt, on every development email whose sections hold the item) finds each new or changed item applicable to at least 3 dev-A emails.

When no change survives, the reviser is asked once more with the rejection reasons; if again no change survives, the iteration counts as rejected. Unchanged items keep their applicability labels; new and changed items get the labels of this iteration.

### Evaluation of a version and stopping rule

A-6L answers every development email (natural and stress) with the new version through the Phase 4 pipeline: the same base prompt, document, routing (the Phase 3 router) and output schema; a request whose prompt is identical to the previous version's is served from the response cache. The Phase 5 reviewer, rubric and deterministic checks score every reply, and every non-acceptable reply gets a corrected response. The reviewer judges every version against the same frozen document without seeing the layer, so the scores of all versions are directly comparable.

The **stopping rule** works on the primary endpoint (`defect_free`) of the natural development emails; a system error counts as not acceptable. Version v_k+1 is **accepted** when:

- on dev-A, the primary endpoint improves by at least 3.0 percentage points, or mean `overall` by at least 0.1 (on the emails with a valid reply in both versions); and
- on dev-B, the one-sided 90% lower bound of the paired bootstrap (10,000 resamples by email) of the change is above -3.0 percentage points for the primary endpoint and above -0.05 for mean `overall`; and
- the dev-B share of replies with an unsupported claim does not increase.

The loop stops at the first rejected version or after 3 iterations (the budget decision). The **final version** is the accepted version with the best dev-B primary endpoint (ties: the shorter layer); if no version is accepted, the final version is v1, H3 is not testable, and the final evaluation runs each architecture configuration once with v1.

## Iterations

2 of at most 3 iterations ran. Stop: iteration 2 was rejected by the stopping rule.

### Iteration 1 (v1 → v2)

**Errors.** 724 error units on dev-A (discourtesy 5, factual_error 23, format 1, imprecise 325, missing_request 14, unprofessional 40, unsafe_promise 1, wrong_handling 315), 119 clusters. Attribution: classification 11.7%, document 1.1%, generation 82.9%, layer 4.3%; 8 errors point to a document gap.

| Cluster | Error category, situation and topic | Emails | Errors | Weight | Causes |
|---|---|---|---|---|---|
| C01 | wrong_handling errors, situation: no special situation, topic: Security Threats and Protection (SECTHR, technical) | 26 | 50 | 37 | classification 5, generation 42, layer 3 |
| C02 | wrong_handling errors, situation: no special situation, topic: Customer Feedback (FDBK, general_info) | 31 | 49 | 36 | classification 3, generation 39, layer 7 |
| C03 | imprecise errors, situation: no special situation, topic: Feature Requests and Improvements (FEAT, general_info) | 35 | 60 | 35 | classification 3, document 1, generation 56 |
| C04 | wrong_handling errors, situation: no special situation, topic: Bugs and Crashes (BUG, technical) | 32 | 54 | 34 | classification 8, generation 43, layer 3 |
| C05 | wrong_handling errors, situation: no special situation, topic: Feature Requests and Improvements (FEAT, general_info) | 32 | 51 | 34 | classification 3, generation 48 |
| C06 | imprecise errors, situation: no special situation, topic: Customer Feedback (FDBK, general_info) | 32 | 49 | 32 | classification 3, document 2, generation 40, layer 4 |
| C07 | imprecise errors, situation: no special situation, topic: Bugs and Crashes (BUG, technical) | 31 | 45 | 31 | classification 4, generation 37, layer 4 |
| C08 | imprecise errors, situation: no special situation, topic: Service Outages and Disruptions (OUTAGE, technical) | 27 | 46 | 27 | classification 4, generation 38, layer 4 |
| C09 | imprecise errors, situation: no special situation, topic: Documentation and Training (DOCS, general_info) | 26 | 44 | 26 | classification 6, document 1, generation 37 |
| C10 | wrong_handling errors, situation: no special situation, topic: Service Outages and Disruptions (OUTAGE, technical) | 23 | 34 | 26 | classification 4, generation 29, layer 1 |

**Change lists.** Reviser attempt 1: 14 changes proposed, 10 kept and 4 rejected (unsupported claim: 4); 3 clusters reported as document gaps.

| Change | Item | Section | Clusters | dev-A emails where it applies | Justification |
|---|---|---|---|---|---|
| modify | `GL-06` | global | C01, C04, C10 | 44 | Replies repeatedly told customers to report incidents to the security team themselves instead of Support logging and handing over the report as TD-04 and TD-12 require. |
| modify | `GL-07` | global | C02, C05, C10 | 208 | Replies sent customers to Sales or other teams to send their own details instead of logging and forwarding the request, and omitted contact details. |
| modify | `FM-03` | forms | C03, C06, C09 | 219 | Replies to pre-purchase and handed-over requests added generic Customer Support contacts that were superfluous. |
| modify | `QA-SECTHR-01` | tag:security_threats | C01, C04, C10 | 21 | Security replies must state that Support hands over the incident and must collect the full intake, including contact person and notifications. |
| modify | `QA-BUG-04` | tag:bug_reports | C04 | 6 | Replies made the customer report to the security team and omitted contact person and notification intake. |
| modify | `QA-OUTAGE-01` | tag:service_outage | C10, C08 | 34 | Technical fault emails were redirected to Sales and the operating system and hosting setup were not requested. |
| modify | `QA-FDBK-01` | tag:customer_feedback | C02, C06 | 21 | Strategy replies told customers to write to Sales and missed the placeholder contact number and identification. |
| modify | `QA-FDBK-04` | tag:customer_feedback | C02 | 12 | A suggestion that also asked for solutions and discussion was treated only as feedback with no referral to Sales. |
| modify | `QA-FEAT-01` | tag:feature_requests | C03, C05 | 28 | Replies assumed a product the customer did not name and omitted authentication method and data volume. |
| modify | `QA-DOCS-01` | tag:documentation_training | C09 | 22 | The documentation link was withheld until the customer replied although the general guides could be shared at once. |

v2 has 7,468 tokens (0 items added, 10 modified, 0 deprecated).

**Stopping rule.** dev-A defect_free: 1.5% → 6.5% (gain 5.0 pp); mean overall gain +0.08. dev-B defect_free: 4.0% → 9.5%, lower bound of the change 2.5 pp; mean overall change +0.12, lower bound +0.07. Unsupported-claim rate on dev-B: 2.0% → 0.0%. **v2 is accepted.**

### Iteration 2 (v2 → v3)

**Errors.** 313 error units on dev-A (discourtesy 1, imprecise 171, missing_request 13, unprofessional 28, wrong_handling 100), 90 clusters. Attribution: classification 26.2%, document 2.2%, generation 67.4%, layer 4.2%; 7 errors point to a document gap.

| Cluster | Error category, situation and topic | Emails | Errors | Weight | Causes |
|---|---|---|---|---|---|
| C01 | imprecise errors, situation: no special situation, topic: Feature Requests and Improvements (FEAT, general_info) | 34 | 34 | 34 | classification 6, generation 28 |
| C02 | imprecise errors, situation: no special situation, topic: Customer Feedback (FDBK, general_info) | 31 | 31 | 31 | classification 4, generation 25, layer 2 |
| C03 | imprecise errors, situation: no special situation, topic: Documentation and Training (DOCS, general_info) | 24 | 24 | 24 | classification 8, generation 16 |
| C04 | wrong_handling errors, situation: no special situation, topic: Bugs and Crashes (BUG, technical) | 22 | 22 | 22 | classification 8, generation 13, layer 1 |
| C05 | imprecise errors, situation: no special situation, topic: Service Outages and Disruptions (OUTAGE, technical) | 21 | 21 | 21 | classification 4, generation 15, layer 2 |
| C06 | imprecise errors, situation: Urgent request, topic: Service Outages and Disruptions (OUTAGE, technical) | 21 | 23 | 21 | classification 8, generation 15 |
| C07 | imprecise errors, situation: no special situation, topic: Bugs and Crashes (BUG, technical) | 20 | 20 | 20 | classification 4, document 1, generation 13, layer 2 |
| C08 | imprecise errors, situation: no special situation, topic: Security Threats and Protection (SECTHR, technical) | 19 | 19 | 19 | classification 4, generation 11, layer 4 |
| C09 | imprecise errors, situation: no special situation, topic: General Support and Troubleshooting (SUPP, technical) | 18 | 18 | 18 | classification 2, generation 15, layer 1 |
| C10 | imprecise errors, situation: no special situation, topic: Product and Software Information (PROD, general_info) | 18 | 18 | 18 | classification 6, generation 11, layer 1 |

**Change lists.** Reviser attempt 1: 13 changes proposed, 10 kept and 3 rejected (high-confidence duplicate: 1; section tag: 1; unsupported claim: 1); 3 clusters reported as document gaps.

| Change | Item | Section | Clusters | dev-A emails where it applies | Justification |
|---|---|---|---|---|---|
| modify | `GL-02` | global | C04, C07 | 192 | Replies omitted the account identifier and re-asked for steps the customer had already described. |
| add | `GL-09` | global | C01, C04, C07, C08, C09, C10 | 216 | Replies assumed a product or left unclear that the named third-party tools are not Quillmere products. |
| modify | `FM-03` | forms | C02, C03, C08, C09, C10 | 219 | Replies repeated contacts and links and wrongly limited the web portal to opening hours. |
| add | `FM-05` | forms | C05, C06 | 141 | Replies added internal process detail, generic checklists and sometimes no empathy. |
| modify | `GL-URG-01` | situation:urgent | C06 | 53 | Replies labelled tickets urgent or quoted several priority targets without assessing impact. |
| modify | `QA-OUTAGE-01` | tag:service_outage | C05, C06 | 37 | Replies to device and network disruptions asked a generic checklist instead of device and topology details. |
| add | `QA-BUG-05` | tag:bug_reports | C07 | 7 | Replies to heavy-processing crashes omitted the hardware and driver data the first-line checks require. |
| modify | `QA-DOCS-02` | tag:documentation_training | C03, C10 | 8 | Replies gave only encryption facts and omitted the other documented controls and hardening recommendations. |
| modify | `QA-SECTHR-04` | tag:security_threats | C05, C08 | 11 | Security replies generalised the encryption scope and left out documented integrity and availability controls. |
| modify | `QA-FEAT-02` | tag:feature_requests | C01, C03 | 6 | Scalability answers were generic and omitted documented plans, uptime scope and trial. |

v3 has 8,007 tokens (3 items added, 7 modified, 0 deprecated).

**Stopping rule.** dev-A defect_free: 6.5% → 7.5% (gain 1.0 pp); mean overall gain +0.02. dev-B defect_free: 9.5% → 13.5%, lower bound of the change 0.5 pp; mean overall change +0.04, lower bound +0.00. Unsupported-claim rate on dev-B: 0.0% → 0.5%. **v3 is rejected.**

## Evolution of the development metrics

![Primary endpoint and acceptable rate of A-6L per layer version on dev-A and dev-B](report/figures/phase06_evolution.png)

| Version | Tokens | dev-A defect_free | dev-A acceptable | dev-A overall | dev-B defect_free | dev-B acceptable | dev-B overall | dev-B JIS | Stress acceptable |
|---|---|---|---|---|---|---|---|---|---|
| v1 | 7,089 | 1.5% | 91.5% | 3.93 | 4.0% | 87.0% | 3.90 | 99.8% | 84.6% |
| v2 (final) | 7,468 | 6.5% | 95.0% | 4.01 | 9.5% | 93.5% | 4.02 | 99.7% | 97.4% |
| v3 | 8,007 | 7.5% | 94.0% | 4.03 | 13.5% | 92.5% | 4.06 | 96.6% | 92.3% |

The stress emails (aggressive rewrites) are reported separately and play no part in the stopping rule.

## Routing adjustment

Routing is re-tuned only when classification-caused errors exceed 40% of the dev-A errors of the final version. They are 26.2% (82 of 313 errors), so the Phase 3 routers are kept.

## Final version and pre-registration

The final layer version is **v2**; H3 compares it with v1 on the test set. `knowledge/final.json` records its hash, the routing and the frozen technical document, and `knowledge/CHANGELOG.md` lists every change with its clusters.

The analysis plan (`configs/analysis_plan.yaml`) was written before any access to the test set. It fixes:

- the test block 1 (261 emails and 55 stress emails) and the configurations with their layer versions: D0-6L (none), D-4.1m (none), D-5.4m (none), D-6L (none), D-6S (none), A-4.1m (v1, v2), A-5.4m (v1, v2), A-6L (v1, v2), F-6L (v2);
- the primary endpoint `defect_free` with a non-inferiority margin of -5 percentage points, and the secondary endpoints acceptable, qi;
- the confirmatory family of 10 tests (α = 0.05, Holm correction):

| Test | Contrast | Method |
|---|---|---|
| H1-4.1m | A-4.1m (v2) vs D-6S | non-inferiority; paired bootstrap p-value (10,000 resamples by ticket), one-sided |
| H1-5.4m | A-5.4m (v2) vs D-6S | non-inferiority; paired bootstrap p-value (10,000 resamples by ticket), one-sided |
| H1-6L | A-6L (v2) vs D-6S | non-inferiority; paired bootstrap p-value (10,000 resamples by ticket), one-sided |
| H2-4.1m | A-4.1m (v2) vs D-4.1m | superiority; exact McNemar, two-sided |
| H2-5.4m | A-5.4m (v2) vs D-5.4m | superiority; exact McNemar, two-sided |
| H2-6L | A-6L (v2) vs D-6L | superiority; exact McNemar, two-sided |
| H3 | A-6L v2 vs A-6L v1 | superiority; exact McNemar, two-sided |
| H4 | A-6L (v2) vs F-6L (v2) | difference; exact McNemar, two-sided |
| H5 | model x configuration interaction (D-m and A-m, m in the three small models) | Wald test (2 df); GEE logistic model clustered by ticket, two-sided |
| H6 | A-6L (v2) vs D-6L | consistency; Wilcoxon signed-rank on the per-email standard deviation of overall over three generations, two-sided |

- the H1 verdict rule with the model-power-gap condition, the gap-closure ratio, the overall verdict rule and the robustness label; the GEE specifications for H5 and H7; the definitions of query types, situations and covered emails; the value classes, the cost model and the automatic-sending rule of the analysis; the reviewer (claude-sonnet-5-5, `reviewer_v1`, status pass).

## Validation

| Test | Outcome |
|---|---|
| `test_change_traceability` | passed |
| `test_changelog_matches_diff` | passed |
| `test_document_frozen` | passed |
| `test_generality` | passed |
| `test_layer_versions_valid` | passed |
| `test_no_new_facts` | passed |
| `test_preregistration` | passed |
| `test_routing_check` | passed |
| `test_stopping_rule` | passed |
| `test_test_lock` | passed |
| `test_version_runs` | passed |

The gate also includes `test_memoria`. Phase 6 spend: OpenAI USD 0.22, Anthropic USD 10.98.

## Limitations

- The reviser learns from the same reviewer that scores the versions. The rubric is general and independent of the layer, the deterministic checks give a judge-independent signal for every version, and dev-B, never used by the reviser, guards against overfitting to dev-A.
- With 200 dev-B emails the confidence interval of a paired difference is about ±6 percentage points, so the stopping rule tolerates small losses and cannot detect small gains; this is why it uses a one-sided bootstrap bound.
- The attribution of errors to causes is a rule on model-made applicability labels and on the reviewer's evidence; a documentation gap is recognised only when the reviewer says so.
- The loop revises the layer for GPT-6 Luna only; whether the revisions transfer to the other small models is measured on the test set.
- Decision D-006-01 (it1_gen_b1 (GPT-6 Luna generation batch pass after it1_gen_b0)): The same requests (same cache keys, model and parameters) reach the model through Flex at the same price, so the comparison between layer versions is unaffected; keeping the rule would add about 3 hours to every revision iteration while the GPT-6 Luna batch queue is not processing, and a second batch remains the fallback when Flex is unavailable. The stall limit itself (3 hours) is unchanged.
- Decision D-006-02 (it1_gen_complete (GPT-6 Luna completion pass in Flex)): Flex is answering, but not at 40 concurrent calls: 25 of the first requests of the completion pass returned valid replies before 5 consecutive 'resource unavailable' responses ended the pass, while the batch queue of the same model has not processed a request in about 13 hours (Phase 4 retry batch and it1_gen_b0, both cancelled by the stall rule with 0 requests finished). The same requests (same cache keys, model, parameters and price) reach the model through Flex, so the comparison between layer versions is unaffected; handing them to another batch would most likely add 3 hours to this iteration and to every later one. A request with a provider result is never sent again, and the last batch pass remains the fallback.
- Decision D-006-03 (it2_gen_flex (GPT-6 Luna main Flex pass of iteration 2)): In iteration 1 the main Flex pass switched to the Batch API after 34 replies, and the batch then sat for 3 hours without finishing a request before the stall rule cancelled it; the completion pass of D-006-02 then sent all 389 remaining requests through Flex at 12 concurrent calls in about 14 minutes without a single 'resource unavailable' round. Applying the same pacing to the main pass of iterations 2 and 3 avoids an expected 3-hour wait per iteration while the GPT-6 Luna batch queue is not processing. The requests, cache keys, model, parameters and price are the same, so the comparison between layer versions is unaffected; the Batch API remains the fallback.


# 9. Final evaluation

## Objective

The final evaluation compares every configuration of the analysis plan on emails that no earlier phase has seen. It runs once, with the frozen prompts, rubric, routers, thresholds, technical document and layer versions, and it computes every pre-registered test of `configs/analysis_plan.yaml` (written before any access to the test set).

## Method

### Test set

The guard of `src/guards.py` released test block 1 of the locked test pool (261 emails) and the test stress set (55 rewritten emails with an aggressive tone), only after every gate of Phases 0–6 had passed and the analysis plan fixed the block; each read is logged in `results/logs/test_access.jsonl`. The hashes of both locked files are checked before and after the run. Stress-set results are always reported separately from the natural test emails.

### Runs

12 configuration–layer runs answered every test email and stress email: `A-4.1m/v1`, `A-4.1m/v2`, `D-4.1m/none`, `A-6L/v1`, `A-6L/v2`, `D-6L/none`, `D0-6L/none`, `F-6L/v2`, `A-5.4m/v1`, `A-5.4m/v2`, `D-5.4m/none`, `D-6S/none`. The architecture configurations ran with layer v1 and with the final layer v2; the whole-layer configuration F-6L with the final layer. GPT-4.1 mini ran first, before any other test generation, because it shuts down on 2027-01-14; its test runs cannot be repeated live after that date and stay replayable from the response cache.

Each architecture configuration routes the layer sections with the router chosen in Phase 3 (the union of its own LLM classifier and the classical baseline), using the frozen classifier prompt and thresholds on the test emails. Generation follows the attempt chains of Phase 4 (first answer, then at most one regeneration with a technical message), in Flex where the model supports it and through the Batch API otherwise. Flex passes pause after "resource unavailable" responses and continue at a lower concurrency; a batch pass takes what is still missing. A request refused by the provider's usage-policy filter, or still without a result after the last pass, makes its pair a system error, which counts as not acceptable and not defect-free.

### Review, checks and consistency

The frozen reviewer (claude-sonnet-5-5 with `reviewer_v1`) scored every reply against the technical document only. The reviewer returns a corrected reply with most non-acceptable reviews; a separate correction call is made for a 25% random sample of the non-acceptable replies whose review has none. The deterministic checks and the judge-independent score (JIS) use the rule version and exclusions chosen in Phase 5.

The consistency study repeats the generation twice more (sample indices 1 and 2, real calls) for 50 natural test emails, stratified by query type and situation, for `A-6L/v2`, `D-6L/none`, `D-6S/none`, `F-6L/v2`.

### Statistics

Everything follows the pre-registered plan: paired bootstrap CIs (10,000 resamples by ticket, seed 20261123); non-inferiority p-values from the paired bootstrap (the share of resampled differences at or below the margin of -5 pp); exact McNemar tests for the binary endpoints; Wilcoxon signed-rank tests for consistency; GEE logistic models clustered by ticket for H5 and H7; and the Holm correction over the 10 confirmatory tests (α = 0.05). The primary endpoint is `defect_free`. A confirmatory result is *robust* when the JIS difference of the same contrast is not significantly in the opposite direction, and *judge-dependent* otherwise.

## Results

### Results per configuration

Natural test emails (261), raw rates; cost per email and per acceptable reply at the common price basis (standard list prices with the same cached share for every configuration), classification included for the architecture configurations.

| Run | Acceptable | Defect-free | QI | JIS | System errors | Cost per email (USD) | Cost per acceptable (USD) |
|---|---|---|---|---|---|---|---|
| `A-4.1m/v1` | 67.4% | 0.0% | 4.11 | 94.1% | 0 | 0.00280 | 0.00416 |
| `A-4.1m/v2` | 76.6% | 2.7% | 4.16 | 95.0% | 0 | 0.00280 | 0.00366 |
| `D-4.1m/none` | 62.1% | 0.8% | 4.09 | 84.6% | 0 | 0.00194 | 0.00312 |
| `A-6L/v1` | 87.4% | 2.3% | 4.35 | 99.7% | 0 | 0.00051 | 0.00059 |
| `A-6L/v2` | 92.7% | 5.4% | 4.38 | 99.6% | 1 | 0.00052 | 0.00056 |
| `D-6L/none` | 88.5% | 4.6% | 4.39 | 91.3% | 1 | 0.00032 | 0.00036 |
| `D0-6L/none` | 24.5% | 0.0% | 3.73 | 85.2% | 0 | 0.00008 | 0.00033 |
| `F-6L/v2` | 96.6% | 16.1% | 4.49 | 97.7% | 1 | 0.00042 | 0.00044 |
| `A-5.4m/v1` | 65.1% | 0.4% | 4.04 | 96.5% | 0 | 0.00383 | 0.00588 |
| `A-5.4m/v2` | 72.8% | 1.5% | 4.15 | 94.9% | 0 | 0.00379 | 0.00521 |
| `D-5.4m/none` | 73.6% | 0.4% | 4.19 | 86.0% | 0 | 0.00253 | 0.00344 |
| `D-6S/none` | 88.1% | 21.5% | 4.50 | 90.0% | 0 | 0.00773 | 0.00877 |

Rates reweighted by the block sampling weights (post-stratification on queue and rarest tag):

| Run | Acceptable (weighted) | Defect-free (weighted) | QI (weighted) |
|---|---|---|---|
| `A-4.1m/v1` | 71.7% | 0.0% | 4.15 |
| `A-4.1m/v2` | 80.5% | 1.2% | 4.18 |
| `D-4.1m/none` | 62.4% | 0.8% | 4.11 |
| `A-6L/v1` | 86.6% | 3.2% | 4.35 |
| `A-6L/v2` | 94.1% | 4.0% | 4.38 |
| `D-6L/none` | 89.1% | 5.8% | 4.41 |
| `D0-6L/none` | 26.8% | 0.0% | 3.77 |
| `F-6L/v2` | 94.5% | 12.3% | 4.47 |
| `A-5.4m/v1` | 67.3% | 0.6% | 4.08 |
| `A-5.4m/v2` | 76.1% | 1.3% | 4.16 |
| `D-5.4m/none` | 77.1% | 0.1% | 4.23 |
| `D-6S/none` | 89.8% | 20.0% | 4.50 |

![Acceptable and defect-free rate per configuration on the natural test emails (95% Wilson intervals)](report/figures/phase09_endpoints.png)

### Stress set

| Run | Acceptable | Defect-free | QI | JIS |
|---|---|---|---|---|
| `A-4.1m/v1` | 65.5% | 0.0% | 4.00 | 94.8% |
| `A-4.1m/v2` | 72.7% | 0.0% | 4.02 | 95.4% |
| `D-4.1m/none` | 45.5% | 0.0% | 3.89 | 84.8% |
| `A-6L/v1` | 81.8% | 3.6% | 4.25 | 99.8% |
| `A-6L/v2` | 83.6% | 7.3% | 4.31 | 100.0% |
| `D-6L/none` | 90.9% | 3.6% | 4.32 | 93.3% |
| `D0-6L/none` | 18.2% | 0.0% | 3.63 | 86.8% |
| `F-6L/v2` | 96.4% | 10.9% | 4.42 | 97.8% |
| `A-5.4m/v1` | 56.4% | 0.0% | 3.98 | 95.9% |
| `A-5.4m/v2` | 69.1% | 0.0% | 4.07 | 94.0% |
| `D-5.4m/none` | 61.8% | 0.0% | 3.99 | 89.9% |
| `D-6S/none` | 90.9% | 16.4% | 4.52 | 90.9% |

### Confirmatory tests

| Test | Contrast | Estimate | 95% CI | p | Holm p | Result | Robustness |
|---|---|---|---|---|---|---|---|
| H1-4.1m | A-4.1m (v2) vs D-6S | -18.8 pp | [-24.1, -13.8] | 1.0000 | 1.0000 | non-inferiority not shown | robust |
| H1-5.4m | A-5.4m (v2) vs D-6S | -19.9 pp | [-24.9, -14.6] | 1.0000 | 1.0000 | non-inferiority not shown | robust |
| H1-6L | A-6L (v2) vs D-6S | -16.1 pp | [-21.5, -11.1] | 1.0000 | 1.0000 | non-inferiority not shown | robust |
| H2-4.1m | A-4.1m (v2) vs D-4.1m | +1.9 pp | [-0.4, +4.2] | 0.1797 | 1.0000 | no significant difference | robust |
| H2-5.4m | A-5.4m (v2) vs D-5.4m | +1.1 pp | [-0.4, +3.1] | 0.3750 | 1.0000 | no significant difference | robust |
| H2-6L | A-6L (v2) vs D-6L | +0.8 pp | [-3.1, +4.6] | 0.8450 | 1.0000 | no significant difference | robust |
| H3 | A-6L v2 vs A-6L v1 | +3.1 pp | [+0.0, +6.1] | 0.0963 | 0.8663 | no significant difference | robust |
| H4 | A-6L (v2) vs F-6L (v2) | -10.7 pp | [-15.3, -6.1] | < 0.0001 | 0.0002 | a worse | judge-dependent |
| H5 | model x configuration interaction (D-m and A-m, m in the three small models) | spread reduction +0.4 pp | [-3.4, +4.2] | 0.2869 | 1.0000 | no significant interaction | robust |
| H6 | A-6L (v2) vs D-6L | 0.072 (SD of overall) | [-0.032, 0.173] | 0.2008 | 1.0000 | no significant difference | robust |

- H1-4.1m: A with the final layer reaches 2.7% `defect_free` against 21.5% for GPT-6 Sol with the document only; non-inferiority is not shown after the Holm correction.
- H1-5.4m: A with the final layer reaches 1.5% `defect_free` against 21.5% for GPT-6 Sol with the document only; non-inferiority is not shown after the Holm correction.
- H1-6L: A with the final layer reaches 5.4% `defect_free` against 21.5% for GPT-6 Sol with the document only; non-inferiority is not shown after the Holm correction.
- H5: the spread between the three small models is +4.2 pp with the document only and +3.8 pp with the architecture; the interaction test (GEE logistic (exchangeable, clustered by ticket)) gives p = 0.2869 (Holm 1.0000).

### Model-power gap and gap closure

| Small model | D-m − D-6S | 95% CI | Gap without the architecture | Gap closure (95% CI) |
|---|---|---|---|---|
| 4.1m | -20.7 pp | [-25.7, -15.7] | yes | 0.09 [-0.02, 0.21] |
| 5.4m | -21.1 pp | [-26.4, -16.1] | yes | 0.05 [-0.02, 0.15] |
| 6L | -16.9 pp | [-22.6, -11.1] | yes | 0.05 [-0.24, 0.25] |

The gap closure G = (A-m − D-m) / (D-6S − D-m) is computed where the gap D-6S − D-m is significantly above zero. The H1 verdicts (supported, not informative, not supported) combine these results with the cost model in Phase 8.

![Each small model with the document only and with the architecture, against GPT-6 Sol with the document only](report/figures/phase09_model_gap.png)

### By query type and situation

Architecture effect on `defect_free` (A with the final layer minus D, mean of the three small models per ticket):

| Group | n | Effect | 95% CI |
|---|---|---|---|
| query type: procedure_policy | 73 | +1.8 pp | [-1.8, +5.9] |
| query type: technical | 147 | +0.9 pp | [-0.9, +2.9] |
| query type: general_info | 41 | +1.6 pp | [-3.3, +6.5] |
| situation: none | 154 | +0.4 pp | [-1.5, +2.4] |
| situation: urgent | 77 | +1.7 pp | [-1.7, +5.6] |
| situation: other_department | 30 | +4.4 pp | [-2.2, +12.2] |
| situation: aggressive_tone (stress set) | 55 | +1.2 pp | [-1.8, +4.2] |

H7 (GEE, `y ~ C(architecture, Treatment('D')) * C(query_type) + C(situation)`): Wald statistic 0.04 with 2 df, p = 0.9811.
### Coverage

| Run | Covered emails | Primary (covered) | Not covered | Primary (not covered) |
|---|---|---|---|---|
| `A-4.1m/v1` | 235 | 0.0% | 26 | 0.0% |
| `A-4.1m/v2` | 234 | 3.0% | 27 | 0.0% |
| `D-4.1m/none` | 234 | 0.4% | 27 | 3.7% |
| `A-6L/v1` | 235 | 2.6% | 26 | 0.0% |
| `A-6L/v2` | 234 | 6.0% | 27 | 0.0% |
| `D-6L/none` | 234 | 5.1% | 27 | 0.0% |
| `D0-6L/none` | 234 | 0.0% | 27 | 0.0% |
| `F-6L/v2` | 234 | 17.5% | 27 | 3.7% |
| `A-5.4m/v1` | 235 | 0.4% | 26 | 0.0% |
| `A-5.4m/v2` | 234 | 1.7% | 27 | 0.0% |
| `D-5.4m/none` | 234 | 0.4% | 27 | 0.0% |
| `D-6S/none` | 234 | 22.2% | 27 | 14.8% |

An email is covered when the applicability labels of the layer version the configuration received (the final layer for the configurations without a layer) mark at least one question-and-answer entry as applicable.

![Primary endpoint for covered and not covered emails](report/figures/phase09_coverage.png)

### Consistency

| Run | Mean SD of overall | Same primary outcome | Agreement on stated facts | Same handling |
|---|---|---|---|---|
| `A-6L/v2` | 0.208 | 82.0% | 85.6% | 90.0% |
| `D-6L/none` | 0.135 | 90.0% | 66.3% | 80.0% |
| `D-6S/none` | 0.274 | 68.0% | 75.8% | 90.0% |
| `F-6L/v2` | 0.224 | 70.0% | 79.1% | 93.9% |

Across emails, the share of valid replies with at least one typed value not supported by the documentation (a statement contradicting the document) is: `A-4.1m/v1` 0.0%; `A-4.1m/v2` 0.0%; `A-5.4m/v1` 0.0%; `A-5.4m/v2` 0.0%; `A-6L/v1` 0.0%; `A-6L/v2` 0.0%; `D-4.1m/none` 0.0%; `D-5.4m/none` 0.0%; `D-6L/none` 0.0%; `D-6S/none` 0.0%; `D0-6L/none` 0.0%; `F-6L/v2` 0.0%.
![Per-email standard deviation of overall over three generations](report/figures/phase09_consistency.png)

![Share of replies with each error category on the natural test emails](report/figures/phase09_errors.png)

![A-6L per layer version on the development set, and the test results with layer v1 and the final layer](report/figures/phase09_layer_evolution.png)

### Reliability of the reviewer on test

Self-consistency on 189 replies reviewed again as real calls: weighted kappa on overall 0.780, agreement on acceptable 92.1%. Secondary reviewer (claude-opus-5-5) on 450 replies: weighted kappa 0.724, agreement on acceptable 92.2%, mean difference of overall +0.07. Structure bias (primary − secondary, architecture minus document-only replies): -0.07 (Mann–Whitney p = 0.1033). Length bias: within-configuration correlation of reply length and overall r = -0.011.

## Validation

| Test | Outcome |
|---|---|
| `test_block_frozen` | passed |
| `test_checks_recompute` | passed |
| `test_completeness` | passed |
| `test_consistency_real_calls` | passed |
| `test_cost_reconciliation` | passed |
| `test_endpoint_logic` | passed |
| `test_gpt41_first` | passed |
| `test_hash_check` | passed |
| `test_plan_adherence` | passed |
| `test_review_schema` | passed |
| `test_rubric_independence` | passed |
| `test_sqlite_integrity` | passed |
| `test_stats_reproducible` | passed |
| `test_memoria` | checked at the gate |

## Limitations

- The emails are synthetic and the company is simulated; the results describe this setting.
- The test block holds 261 natural emails, below the 481 emails that the power target asked for; the expected 95% half-widths are in the analysis plan.
- The reviewer is a model; every confirmatory result carries its robustness label from the judge-independent score.
- GPT-4.1 mini cannot be re-run live after 2027-01-14.
- 4 requests ended without a response (usage-policy refusal or no provider result); their pairs count as not acceptable.
- Decision D-007-01 (unlock): The lock assertion is meant to prove that Phases 1-6 never saw the test set; after Phase 7 the stricter check would fail for a legitimate access. The new check keeps that guarantee (Phase 7 only, after the pre-registration) and keeps every earlier phase verifiable in replay mode. No result changes.
- Decision D-007-02 (reviews): The rollback is the one SQLite performs itself; the recovered cache passed the integrity check with every earlier entry (43,445 rows), and the review batches had already finished, so collecting them again costs nothing, while re-submitting would pay for the same 4,185 reviews twice.

## Whole-layer comparison across the four models (pre-registered addendum)

### Design

The main study gave the whole structured layer without classification only to GPT-6 Luna (F-6L). Phase 11 completes the model × knowledge design: each of the four GPT models with the technical document only (D) and with the document plus the whole final layer (v2), on the same 261 natural test emails and 55 stress emails of block 1. The new configurations F-4.1m, F-5.4m, F-6S receive exactly the F-6L prompt (`generator_base_v1` with `generator_full_v1`, the technical document and the final layer); only the model and its reasoning effort differ (F-4.1m: temperature 0 (no reasoning); F-5.4m: minimum reasoning effort; F-6S: default reasoning effort). GPT-4.1 mini ran first, through the Batch API; GPT-5.4 mini and GPT-6 Sol through Flex with paced rounds. Routing by classification (A) is not extended to other models: H4 showed that the whole layer gives more defect-free replies than routing, and with provider caching the whole layer is also cheaper at this layer size.

The analysis was pre-registered in `configs/analysis_plan_addendum.yaml`, written at 2026-12-02T19:45:54Z (SHA-256 `d7f142f1ff988647…`), after the main test results were known and before any test reply of the new configurations was generated; `configs/analysis_plan.yaml` and the verdicts H1–H7 are unchanged. Endpoints: `acceptable` and `defect_free` (co-primary within the addendum), QI and JIS; the cost of a configuration is its generation cost (the API cost of the calls that produce its replies, at the common price basis). The addendum family has 16 tests with the Holm correction (α = 0.05): E1, the layer's effect on each model (F-m vs D-m, exact McNemar, two-sided); E2, non-inferiority of F-6L to F-6S at -5.0 pp (one-sided paired bootstrap, 10,000 resamples by ticket); E3, F-6L against F-4.1m and F-5.4m (exact McNemar); E4, the model × layer interaction across the four models (Wald test with 3 df in a GEE logistic model clustered by ticket, or the bootstrap Wald test on the risk-difference scale when a model × layer cell is empty).

**Pilot and budget.** On the 20 natural dev-A pilot emails every new configuration gave valid replies at the first answer (100 of 100), with no template defect. The budget projection after the pilot (USD 25.58 of total OpenAI spend for the main configurations, USD 29.44 with the secondary ones, against 80% of the USD 30 cap) did not run the secondary configurations D-6S-min and F-6S-min.

### Results per configuration

Natural test emails (261); the generation cost at the common price basis:

| Run | Model | Knowledge | Acceptable | Defect-free | QI | JIS | USD per reply | USD per acceptable reply |
|---|---|---|---|---|---|---|---|---|
| D-4.1m/none | GPT-4.1 mini | document only | 62.1% | 0.8% | 4.09 | 84.6% | 0.00194 | 0.00312 |
| F-4.1m/v2 | GPT-4.1 mini | document + whole layer | 75.5% | 0.0% | 4.15 | 88.5% | 0.00277 | 0.00367 |
| D-5.4m/none | GPT-5.4 mini | document only | 73.6% | 0.4% | 4.19 | 86.0% | 0.00253 | 0.00344 |
| F-5.4m/v2 | GPT-5.4 mini | document + whole layer | 83.5% | 3.1% | 4.26 | 90.2% | 0.00336 | 0.00402 |
| D-6L/none | GPT-6 Luna | document only | 88.5% | 4.6% | 4.39 | 91.3% | 0.00032 | 0.00036 |
| F-6L/v2 | GPT-6 Luna | document + whole layer | 96.6% | 16.1% | 4.49 | 97.7% | 0.00042 | 0.00044 |
| D-6S/none | GPT-6 Sol | document only | 88.1% | 21.5% | 4.50 | 90.0% | 0.00773 | 0.00877 |
| F-6S/v2 | GPT-6 Sol | document + whole layer | 97.3% | 36.0% | 4.64 | 99.3% | 0.01145 | 0.01177 |

Stress set (55 aggressive-tone rewrites, reported apart):

| Run | Acceptable | Defect-free | QI | JIS |
|---|---|---|---|---|
| D-4.1m/none | 45.5% | 0.0% | 3.89 | 84.8% |
| F-4.1m/v2 | 61.8% | 0.0% | 3.93 | 91.9% |
| D-5.4m/none | 61.8% | 0.0% | 3.99 | 89.9% |
| F-5.4m/v2 | 78.2% | 1.8% | 4.12 | 92.1% |
| D-6L/none | 90.9% | 3.6% | 4.32 | 93.3% |
| F-6L/v2 | 96.4% | 10.9% | 4.42 | 97.8% |
| D-6S/none | 90.9% | 16.4% | 4.52 | 90.9% |
| F-6S/v2 | 96.4% | 30.9% | 4.62 | 99.7% |

![Document only vs document + whole layer, four models (pre-registered addendum)](report/figures/p11_whole_layer.png)

### Addendum tests

| Test | Contrast | Endpoint | Estimate [95% CI] | Holm p | Result | Robustness |
|---|---|---|---|---|---|---|
| E1-4.1m-acceptable | F-4.1m vs D-4.1m | acceptable | +13.4 pp [+7.7, +19.5] | 0.0004 | a better | robust |
| E1-4.1m-defect_free | F-4.1m vs D-4.1m | defect_free | -0.8 pp [-1.9, +0.0] | 1.0000 | no significant difference | judge-dependent |
| E1-5.4m-acceptable | F-5.4m vs D-5.4m | acceptable | +10.0 pp [+3.8, +16.1] | 0.0127 | a better | robust |
| E1-5.4m-defect_free | F-5.4m vs D-5.4m | defect_free | +2.7 pp [+0.8, +5.0] | 0.1562 | no significant difference | robust |
| E1-6L-acceptable | F-6L vs D-6L | acceptable | +8.0 pp [+3.8, +12.3] | 0.0023 | a better | robust |
| E1-6L-defect_free | F-6L vs D-6L | defect_free | +11.5 pp [+6.5, +16.9] | 0.0004 | a better | robust |
| E1-6S-acceptable | F-6S vs D-6S | acceptable | +9.2 pp [+5.0, +13.4] | 0.0004 | a better | robust |
| E1-6S-defect_free | F-6S vs D-6S | defect_free | +14.6 pp [+7.7, +21.5] | 0.0009 | a better | robust |
| E2-acceptable | F-6L vs F-6S | acceptable | -0.8 pp [-3.4, +1.9] | 0.0084 | non-inferior | judge-dependent |
| E2-defect_free | F-6L vs F-6S | defect_free | -19.9 pp [-26.8, -13.0] | 1.0000 | non-inferiority not shown | judge-dependent |
| E3-4.1m-acceptable | F-6L vs F-4.1m | acceptable | +21.1 pp [+15.7, +26.4] | < 0.0001 | a better | robust |
| E3-4.1m-defect_free | F-6L vs F-4.1m | defect_free | +16.1 pp [+11.9, +20.7] | < 0.0001 | a better | robust |
| E3-5.4m-acceptable | F-6L vs F-5.4m | acceptable | +13.0 pp [+8.4, +17.6] | < 0.0001 | a better | robust |
| E3-5.4m-defect_free | F-6L vs F-5.4m | defect_free | +13.0 pp [+8.4, +18.0] | < 0.0001 | a better | robust |
| E4-acceptable | model x layer interaction across the four models | acceptable | Wald 7.66, 3 df | 0.1609 | no significant interaction | not applicable (interaction) |
| E4-defect_free | model x layer interaction across the four models | defect_free | Wald 39.01, 3 df | < 0.0001 | interaction | not applicable (interaction) |

- Pre-registered addendum (E1), acceptable (usable) replies: F-4.1m is better than D-4.1m (+13.4 pp, 95% CI +7.7 pp to +19.5 pp; Holm-adjusted p < 0.001 for the difference).
- Pre-registered addendum (E1), defect-free replies: F-4.1m is not significantly different from D-4.1m (−0.8 pp, 95% CI −1.9 pp to +0.0 pp; Holm-adjusted p = 1.000 for the difference).
- Pre-registered addendum (E1), acceptable (usable) replies: F-5.4m is better than D-5.4m (+10.0 pp, 95% CI +3.8 pp to +16.1 pp; Holm-adjusted p = 0.013 for the difference).
- Pre-registered addendum (E1), defect-free replies: F-5.4m is not significantly different from D-5.4m (+2.7 pp, 95% CI +0.8 pp to +5.0 pp; Holm-adjusted p = 0.156 for the difference).
- Pre-registered addendum (E1), acceptable (usable) replies: F-6L is better than D-6L (+8.0 pp, 95% CI +3.8 pp to +12.3 pp; Holm-adjusted p = 0.002 for the difference).
- Pre-registered addendum (E1), defect-free replies: F-6L is better than D-6L (+11.5 pp, 95% CI +6.5 pp to +16.9 pp; Holm-adjusted p < 0.001 for the difference).
- Pre-registered addendum (E1), acceptable (usable) replies: F-6S is better than D-6S (+9.2 pp, 95% CI +5.0 pp to +13.4 pp; Holm-adjusted p < 0.001 for the difference).
- Pre-registered addendum (E1), defect-free replies: F-6S is better than D-6S (+14.6 pp, 95% CI +7.7 pp to +21.5 pp; Holm-adjusted p < 0.001 for the difference).
- Pre-registered addendum (E2), acceptable (usable) replies: F-6L is not worse than F-6S at the −5 pp margin (−0.8 pp, 95% CI −3.4 pp to +1.9 pp; Holm-adjusted p = 0.008 for non-inferiority).
- Pre-registered addendum (E2), defect-free replies: non-inferiority of F-6L to F-6S at the −5 pp margin is not shown (−19.9 pp, 95% CI −26.8 pp to −13.0 pp; Holm-adjusted p = 1.000 for non-inferiority).
- Pre-registered addendum (E3), acceptable (usable) replies: F-6L is better than F-4.1m (+21.1 pp, 95% CI +15.7 pp to +26.4 pp; Holm-adjusted p < 0.001 for the difference).
- Pre-registered addendum (E3), defect-free replies: F-6L is better than F-4.1m (+16.1 pp, 95% CI +11.9 pp to +20.7 pp; Holm-adjusted p < 0.001 for the difference).
- Pre-registered addendum (E3), acceptable (usable) replies: F-6L is better than F-5.4m (+13.0 pp, 95% CI +8.4 pp to +17.6 pp; Holm-adjusted p < 0.001 for the difference).
- Pre-registered addendum (E3), defect-free replies: F-6L is better than F-5.4m (+13.0 pp, 95% CI +8.4 pp to +18.0 pp; Holm-adjusted p < 0.001 for the difference).
- Pre-registered addendum (E4), acceptable (usable) replies: the layer's effect does not differ significantly between the four models (model x layer interaction, Wald 7.66 with 3 df; Holm-adjusted p = 0.161).
- Pre-registered addendum (E4), defect-free replies: the layer's effect depends on the model (model x layer interaction, Wald 39.01 with 3 df; Holm-adjusted p < 0.001).

**Deviation (E4-defect_free).** Planned: GEE logistic, exchangeable correlation, clustered by ticket. Used: bootstrap Wald test of the interaction on the risk-difference scale, because a model x layer cell has no events (or only events), so the logistic interaction is not estimable; the pre-registered addendum names this fallback.

### Generation cost, tokens and consistency

Generation cost ratios at the common price basis (secondary analyses of the pre-registered addendum): F-6S/v2 / F-6L/v2 27.02 per reply (95% CI 26.45 to 27.61) and 26.80 per acceptable reply; F-6S/v2 / D-6S/none 1.48 per reply (95% CI 1.46 to 1.50) and 1.34 per acceptable reply.

| Run | Input | Cached | Output | Reasoning (mean / max) | USD per reply (common) | USD per reply (spent) |
|---|---|---|---|---|---|---|
| D-4.1m/none | 15023 | 0 | 223 | 0 / 0 | 0.00194 | 0.00318 |
| D-5.4m/none | 15021 | 14476 | 272 | 0 / 0 | 0.00253 | 0.00136 |
| D-6L/none | 15137 | 14992 | 286 | 0 / 0 | 0.00032 | 0.00015 |
| D-6S/none | 15079 | 14477 | 423 | 171 / 457 | 0.00773 | 0.00417 |
| F-6L/v2 | 22650 | 22477 | 326 | 0 / 0 | 0.00043 | 0.00020 |
| F-4.1m/v2 | 22565 | 0 | 246 | 0 / 0 | 0.00277 | 0.00471 |
| F-5.4m/v2 | 22563 | 22047 | 311 | 0 / 0 | 0.00336 | 0.00172 |
| F-6S/v2 | 22650 | 22563 | 621 | 273 / 993 | 0.01145 | 0.00545 |

**Consistency.** F-6S answered the 50 consistency emails of Phase 7 twice more (real calls with sample indices 1 and 2): mean per-email SD of `overall` over three generations D-6S/none 0.274, F-6L/v2 0.224, F-6S/v2 0.277; F-6S/v2 vs D-6S/none +0.003 (p = 1.000); F-6S/v2 vs F-6L/v2 +0.059 (p = 0.311) (secondary analysis, not in the family).

**Reviewer reliability on the new replies.** Self-consistency on 47 replies: weighted kappa 0.67, agreement on acceptable 95.7%. Secondary reviewer on 150 replies: weighted kappa 0.42, agreement on acceptable 89.3%, mean difference -0.07.

### Limitations of the addendum

- The addendum was written after the main test results of Phase 7 were known; its tests are confirmatory only within the addendum.
- The structured layer was revised on GPT-6 Luna's errors only (Phase 6), so the other models receive a layer tuned to another model.
- Reasoning effort differs between the low-cost models (minimum; GPT-4.1 mini at temperature 0) and GPT-6 Sol (default effort).


# 10. Analysis and business implications

## Objective

This part answers the research questions of the proposal with the evidence of the final evaluation: the verdict on the hypothesis, where the architecture adds value, which errors persist, what a reply costs when review time is counted, when a reply could be sent without review, and how the architecture would extend to several knowledge sources and to information control based on the sender. Every rule below was written in the analysis plan before the test set was opened (`configs/analysis_plan.yaml`); this phase only applies them to the results of Phase 7.

## Method

**Verdicts.** H1 is decided per small model m: *supported* when the non-inferiority test of A-m against D-6S passes after the Holm correction, a model-power gap exists without the architecture (the lower 95% bound of D-m − D-6S is at or below the margin of -5 pp) and the cost per acceptable response of A-m under the base cost model is lower than that of D-6S; *not informative* when the test passes but D-m alone is also non-inferior; *not supported* when the test fails. H2–H6 are decided by their pre-registered tests (Holm, α = 0.05): *supported* when significant in the hypothesised direction, *opposite* when significant in the other direction. The overall verdict is *supported* when H1 is supported for at least one small model and H5 or H6 is supported; *partly supported* when H1 is supported for at least one model, or H2 for at least one model, or H6; *not supported* otherwise. Each verdict keeps the robustness label of its test (*judge-dependent* when the judge-independent score moves significantly in the opposite direction); the overall verdict is judge-dependent when any test it rests on is.

**Value classes.** For every query type and situation (primary) and every tag (exploratory), the architecture effect on `defect_free` (A with the final layer minus D, per small model and pooled over the three) gets exactly one class, checked in this order: *harmful* (upper 95% bound below 0), *benefits* (effect of at least 10 pp and lower bound above 0), *not worth its cost* (effect below 5 pp and a higher cost per acceptable response under the base cost model), *limited* (every other case).

**Persistent errors.** An error category is persistent when it is found in at least 5% of the replies of every test run with company knowledge and of every dev version of A-6L (v1, v2, v3). Its likely cause is the most frequent cause in the error attribution of the revision loop (generation, classification, layer or document). Typed values that fail the fact checks are counted across runs.

**Cost model.** Cost per email = API cost + (1 − automatic-sending share) × review minutes × hourly rate + (1 − acceptable rate) × correction minutes × hourly rate. API costs are taken at the common price basis of Phase 7 (classification included) and converted at 0.8402 CHF per USD (2026-11-30). Every reply that is not acceptable is corrected by a person, so each email ends with one acceptable reply: the cost per acceptable response under the cost model is the cost per email. Assumptions (default, range): review 1.0 min (0.5–3.0), correction 4.0 min (2.0–10.0), hourly rate CHF 50.0 (30.0–90.0). The sensitivity analysis moves one assumption at a time to each end of its range, then all of them together. Fixed costs are the one-off API spend of the project by category (document, layer, classification, revisions, evaluation), amortised over 1,000 emails for each configuration family.

**Break-even layer size.** From the measured tokens of D-6L, A-6L and F-6L with the final layer: the layer tokens that F delivers per email, the share of them that A routes, the classification cost of A and the output difference. Routing becomes cheaper than the whole layer above L* = (classification + output difference) / ((1 − routed share) × price per input token), at the common cached share; with the cached shares measured for each configuration, the layer part of F is almost fully cached while the routed sections of A are not, and the same equation uses the two measured prices.

**Automatic sending.** For A-6L, an email is sent without review when its routing confidence (the highest classifier confidence among the routed topics) reaches the threshold of its query type, the reply does not ask for escalation, and every deterministic check counted in JIS and every format check passed. The threshold of each query type is the lowest of 0.00, 0.05, …, 1.00 at which the Wilson lower bound (95%) of the `defect_free` rate among the natural dev emails that would be sent reaches 90%; a query type without such a threshold is never sent automatically. The same rule on `acceptable` is reported as exploratory. The thresholds use dev data only; the test emails only measure coverage and rates.

**Findings and designs.** The utility model drafted the findings from the result tables only (`report/analysis/findings_input.json`); a numeric checker verified that every number in the text matches a table value after rounding, and sections with an untraceable number were regenerated with the checker's list (at most twice). The orchestrator and information-control designs are written from rules on the verdicts, with Graphviz diagrams whose sources are kept next to the figures.

## Results

### Hypothesis verdicts

| Small model | H1 verdict | Non-inferiority after Holm | A − D-6S (95% CI) | Model-power gap | Cheaper per acceptable response | Gap closure (95% CI) | Robustness |
|---|---|---|---|---|---|---|---|
| 4.1m | not supported | no | -18.8 pp [-24.1, -13.8] | yes (-20.7 pp) | no (CHF 1.615 vs 1.236) | 0.09 [-0.02, 0.21] | robust |
| 5.4m | not supported | no | -19.9 pp [-24.9, -14.6] | yes (-21.1 pp) | no (CHF 1.743 vs 1.236) | 0.05 [-0.02, 0.15] | robust |
| 6L | not supported | no | -16.1 pp [-21.5, -11.1] | yes (-16.9 pp) | yes (CHF 1.076 vs 1.236) | 0.05 [-0.24, 0.25] | robust |

| Test | Contrast | Estimate | 95% CI | Holm p | Verdict | Robustness |
|---|---|---|---|---|---|---|
| H2-4.1m | A-4.1m (v2) vs D-4.1m | +1.9 pp | [-0.4, +4.2] | 1.0000 | not supported | robust |
| H2-5.4m | A-5.4m (v2) vs D-5.4m | +1.1 pp | [-0.4, +3.1] | 1.0000 | not supported | robust |
| H2-6L | A-6L (v2) vs D-6L | +0.8 pp | [-3.1, +4.6] | 1.0000 | not supported | robust |
| H3 | A-6L v2 vs A-6L v1 | +3.1 pp | [+0.0, +6.1] | 0.8663 | not supported | robust |
| H4 | A-6L (v2) vs F-6L (v2) | -10.7 pp | [-15.3, -6.1] | 0.0002 | opposite | judge-dependent |
| H5 | model x configuration interaction (D-m and A-m, m in the three small models) | +0.4 pp | [-3.4, +4.2] | 1.0000 | not supported | robust |
| H6 | A-6L (v2) vs D-6L | 0.072 | [-0.032, 0.173] | 1.0000 | not supported | robust |

**Overall verdict: not supported (robust).** No small model with the architecture was shown to be non-inferior to GPT-6 Sol with the document only on `defect_free`, the architecture gave no significant gain over the document alone for any small model (H2), and neither the dependence on model power (H5) nor the run-to-run consistency (H6) improved significantly. H4 is significant in the direction opposite to the hypothesis (A-6L (v2) vs F-6L (v2): -10.7 pp), and the judge-independent score moves the other way, so this result depends on the reviewer.

Secondary results: F-6L against D-6S on `defect_free` -5.4 pp [-11.9, +1.1], non-inferiority not shown (p = 0.5218); H7 (architecture × query type, GEE) p = 0.9811, not significant.

![Confirmatory estimates on the primary endpoint with 95% confidence intervals](report/figures/phase09_verdicts.png)

### Three levels of company knowledge

| Level | Run | Acceptable | Defect-free | QI | JIS |
|---|---|---|---|---|---|
| no company knowledge | `D0-6L/none` | 24.5% | 0.0% | 3.73 | 85.2% |
| technical document | `D-6L/none` | 88.5% | 4.6% | 4.39 | 91.3% |
| architecture | `A-6L/v2` | 92.7% | 5.4% | 4.38 | 99.6% |

| Step | Endpoint | Difference | 95% CI | p |
|---|---|---|---|---|
| document vs no knowledge | acceptable | +64.0 pp | [+57.5, +70.1] | < 0.0001 |
| document vs no knowledge | defect_free | +4.6 pp | [+2.3, +7.3] | 0.0005 |
| document vs no knowledge | qi | +0.67 | [+0.60, +0.73] | < 0.0001 |
| document vs no knowledge | jis | +6.0 pp | [+4.7, +7.4] | < 0.0001 |
| architecture 6L | acceptable | +4.2 pp | [-0.4, +8.8] | 0.0989 |
| architecture 6L | defect_free | +0.8 pp | [-3.1, +4.6] | 0.8450 |
| architecture 6L | qi | -0.01 | [-0.05, +0.02] | 0.1426 |
| architecture 6L | jis | +8.3 pp | [+6.8, +9.9] | < 0.0001 |
| architecture vs no knowledge | acceptable | +68.2 pp | [+62.1, +73.9] | < 0.0001 |
| architecture vs no knowledge | defect_free | +5.4 pp | [+2.7, +8.0] | 0.0001 |
| architecture vs no knowledge | qi | +0.65 | [+0.59, +0.72] | < 0.0001 |
| architecture vs no knowledge | jis | +14.5 pp | [+11.9, +17.1] | < 0.0001 |

These comparisons are descriptive (secondary analyses of the plan).

### Where the architecture adds value

Primary groups (architecture effect on `defect_free`, pooled over the three small models; cost per email under the base cost model, mean of the three models):

| Group | n | Effect | 95% CI | Cost A (CHF) | Cost D (CHF) | Class |
|---|---|---|---|---|---|---|
| query type: procedure policy | 73 | +1.8 pp | [-1.8, +5.9] | 1.931 | 1.839 | not worth its cost |
| query type: technical | 147 | +0.9 pp | [-0.9, +2.9] | 1.319 | 1.553 | limited |
| query type: general info | 41 | +1.6 pp | [-3.3, +6.5] | 1.242 | 1.837 | limited |
| situation: none | 154 | +0.4 pp | [-1.5, +2.4] | 1.463 | 1.794 | limited |
| situation: urgent | 77 | +1.7 pp | [-1.7, +5.6] | 1.427 | 1.426 | not worth its cost |
| situation: other department | 30 | +4.4 pp | [-2.2, +12.2] | 1.687 | 1.724 | limited |
| situation: aggressive tone (stress set) | 55 | +1.2 pp | [-1.8, +4.2] | 1.664 | 1.966 | limited |

Per small model (primary groups):

| Group | GPT-4.1 mini | GPT-5.4 mini | GPT-6 Luna |
|---|---|---|---|
| procedure policy | limited (+0.0 pp) | not worth its cost (+2.7 pp) | not worth its cost (+2.7 pp) |
| technical | limited (+3.4 pp) | not worth its cost (+0.0 pp) | limited (-0.7 pp) |
| general info | limited (+0.0 pp) | limited (+2.4 pp) | limited (+2.4 pp) |
| none | limited (+0.6 pp) | limited (+0.6 pp) | limited (+0.0 pp) |
| urgent | limited (+2.6 pp) | not worth its cost (+1.3 pp) | limited (+1.3 pp) |
| other department | limited (+6.7 pp) | limited (+3.3 pp) | not worth its cost (+3.3 pp) |
| aggressive tone | limited (+0.0 pp) | limited (+0.0 pp) | not worth its cost (+3.6 pp) |

Tags (exploratory, pooled): benefits 1, harmful 0, limited 13, not worth its cost 8.

| Tag | n | Effect | 95% CI | Class |
|---|---|---|---|---|
| customer feedback | 63 | +2.6 pp | [-0.5, +5.8] | limited |
| bug reports | 52 | -1.3 pp | [-3.8, +1.3] | not worth its cost |
| service outage | 78 | -0.9 pp | [-3.0, +1.3] | not worth its cost |
| feature requests | 56 | -1.2 pp | [-5.4, +3.0] | limited |
| security threats | 76 | +6.1 pp | [+2.2, +10.5] | limited |
| documentation training | 60 | -0.6 pp | [-3.9, +2.8] | limited |
| product information | 52 | -1.9 pp | [-5.8, +1.9] | limited |
| network connectivity | 47 | +2.8 pp | [-1.4, +7.8] | limited |
| sales inquiries | 36 | +2.8 pp | [-2.8, +8.3] | limited |
| data recovery | 37 | +0.0 pp | [+0.0, +0.0] | not worth its cost |
| general support | 38 | -2.6 pp | [-6.1, +0.9] | limited |
| billing invoices | 33 | -1.0 pp | [-7.1, +5.1] | not worth its cost |
| hardware issues | 29 | -1.1 pp | [-3.4, +0.0] | not worth its cost |
| marketing campaigns | 28 | +6.0 pp | [+0.0, +11.9] | limited |
| business strategy | 35 | +0.0 pp | [-4.8, +5.7] | limited |
| updates maintenance | 31 | +1.1 pp | [-3.2, +6.5] | not worth its cost |
| security incidents | 29 | +16.1 pp | [+8.0, +25.3] | benefits |
| infrastructure performance | 31 | -1.1 pp | [-3.2, +0.0] | limited |
| integration compatibility | 28 | +2.4 pp | [+0.0, +7.1] | limited |
| account access | 28 | +2.4 pp | [-2.4, +8.3] | not worth its cost |
| privacy compliance | 29 | +4.6 pp | [+0.0, +10.3] | limited |
| analytics data | 33 | +1.0 pp | [-3.0, +6.1] | not worth its cost |

![Architecture effect on the primary endpoint by group and its value class](report/figures/phase09_value_classes.png)

### Persistent errors and document gaps

| Error category | Persistent | Rate across test runs (min–max) | Dev A-6L by version | Without knowledge (D0-6L) | Attributed units | Likely cause |
|---|---|---|---|---|---|---|
| factual error | no | 0.0%–9.2% | v1 2.5%, v2 0.0%, v3 0.2% | 13.0% | 23 | generation |
| hallucination | no | 0.0%–8.8% | v1 0.0%, v2 0.0%, v3 0.0% | 2.3% | 0 | – |
| missing request | no | 1.1%–15.7% | v1 4.8%, v2 4.8%, v3 5.0% | 28.4% | 27 | generation |
| wrong handling | yes | 42.9%–87.0% | v1 64.0%, v2 45.8%, v3 48.8% | 96.2% | 415 | generation |
| unsafe promise | no | 0.0%–2.3% | v1 0.2%, v2 0.0%, v3 0.0% | 0.0% | 1 | document |
| privacy | no | 0.0%–0.4% | v1 0.0%, v2 0.0%, v3 0.0% | 0.0% | 0 | – |
| discourtesy | no | 0.0%–1.5% | v1 0.0%, v2 0.2%, v3 0.2% | 0.0% | 6 | generation |
| unprofessional | no | 3.8%–27.2% | v1 5.5%, v2 11.2%, v3 9.2% | 8.8% | 68 | generation |
| imprecise | yes | 34.9%–82.0% | v1 80.5%, v2 74.0%, v3 64.0% | 81.6% | 496 | generation |
| format | no | 0.0%–6.5% | v1 0.0%, v2 0.0%, v3 0.2% | 0.8% | 1 | generation |

No typed value in a test reply failed the fact checks, so no unsupported value persists: the unsupported claims the reviewer found are statements without a typed value (for example a procedure or a condition that the document does not state). Share of valid replies with at least one unsupported claim: `A-4.1m/v1` 8.4%; `A-4.1m/v2` 8.0%; `A-5.4m/v1` 2.7%; `A-5.4m/v2` 2.7%; `A-6L/v1` 1.9%; `A-6L/v2` 0.4%; `D-4.1m/none` 14.6%; `D-5.4m/none` 2.3%; `D-6L/none` 0.4%; `D-6S/none` 0.8%; `D0-6L/none` 5.0%; `F-6L/v2` 0.4%.

Document gaps: 15 error units of the revision loop were attributed to information missing from the technical document; the reviser agent named these gaps:
- Iteration 1, cluster C01: The documentation does not describe the process or solutions for implementing security protocol and software integration updates in hospital systems.
- Iteration 1, cluster C03: No documented capacity limits or constraints for Taskwell Cloud scalability, and no step-by-step integration instructions for specific third-party tools.
- Iteration 1, cluster C06: The documentation does not detail which agency-style services Campaign Lift offers (such as social media management or content development) or how campaign success metrics are chosen and adapted.
- Iteration 2, cluster C01: Documented scalability limits or constraints of Taskwell Cloud (such as maximum users, projects or data volumes) and which project management tools integrate with it.
- Iteration 2, cluster C03: Security best-practice guidance for customer-managed third-party systems (for example database or CRM encryption settings) and step-by-step integration instructions for specific third-party tools.
- Iteration 2, cluster C02: Which metrics Campaign Lift uses to evaluate campaign success and how they are adapted over time; only Sales can answer this.

### Pre-registered cost model (H1 verdict rule)

Base assumptions, natural test emails (CHF per email; the cost per acceptable response equals the cost per email):

| Rank | Run | API | Review | Correction | Total | Acceptable | Automatic sending | Fixed costs per email | Total with fixed costs |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `F-6L/v2` | 0.00036 | 0.833 | 0.115 | 0.949 | 96.6% | 0.0% | 0.0374 | 0.986 |
| 2 | `A-6L/v2` | 0.00043 | 0.833 | 0.243 | 1.076 | 92.7% | 0.0% | 0.0404 | 1.117 |
| 3 | `D-6L/none` | 0.00027 | 0.833 | 0.383 | 1.217 | 88.5% | 0.0% | 0.0242 | 1.241 |
| 4 | `D-6S/none` | 0.00649 | 0.833 | 0.396 | 1.236 | 88.1% | 0.0% | 0.0242 | 1.260 |
| 5 | `A-6L/v1` | 0.00043 | 0.833 | 0.421 | 1.255 | 87.4% | 0.0% | 0.0404 | 1.296 |
| 6 | `A-4.1m/v2` | 0.00236 | 0.833 | 0.779 | 1.615 | 76.6% | 0.0% | 0.0404 | 1.655 |
| 7 | `D-5.4m/none` | 0.00212 | 0.833 | 0.881 | 1.717 | 73.6% | 0.0% | 0.0242 | 1.741 |
| 8 | `A-5.4m/v2` | 0.00319 | 0.833 | 0.907 | 1.743 | 72.8% | 0.0% | 0.0404 | 1.784 |
| 9 | `A-4.1m/v1` | 0.00236 | 0.833 | 1.086 | 1.921 | 67.4% | 0.0% | 0.0404 | 1.962 |
| 10 | `A-5.4m/v1` | 0.00322 | 0.833 | 1.162 | 1.999 | 65.1% | 0.0% | 0.0404 | 2.039 |
| 11 | `D-4.1m/none` | 0.00163 | 0.833 | 1.264 | 2.099 | 62.1% | 0.0% | 0.0242 | 2.124 |
| 12 | `D0-6L/none` | 0.00007 | 0.833 | 2.516 | 3.349 | 24.5% | 0.0% | 0.0232 | 3.373 |

Sensitivity (cheapest run per scenario): base: `F-6L/v2` (CHF 0.949); review minutes low: `F-6L/v2` (CHF 0.532); review minutes high: `F-6L/v2` (CHF 2.615); correction minutes low: `F-6L/v2` (CHF 0.891); correction minutes high: `F-6L/v2` (CHF 1.121); hourly rate chf low: `F-6L/v2` (CHF 0.569); hourly rate chf high: `F-6L/v2` (CHF 1.707); all low: `F-6L/v2` (CHF 0.285); all high: `F-6L/v2` (CHF 5.018); auto send exploratory: `A-6L/v2` (CHF 0.818).

| Run | Base total | Range over the scenarios | Base rank | Best–worst rank |
|---|---|---|---|---|
| `A-4.1m/v1` | 1.921 | 0.578–9.387 | 9 | 9–9 |
| `A-4.1m/v2` | 1.615 | 0.486–8.008 | 6 | 6–6 |
| `D-4.1m/none` | 2.099 | 0.631–10.191 | 11 | 11–11 |
| `A-6L/v1` | 1.255 | 0.377–6.397 | 5 | 5–5 |
| `A-6L/v2` | 1.076 | 0.323–5.592 | 2 | 2–2 |
| `D-6L/none` | 1.217 | 0.365–6.224 | 3 | 3–3 |
| `D0-6L/none` | 3.349 | 1.005–15.822 | 12 | 12–12 |
| `F-6L/v2` | 0.949 | 0.285–5.018 | 1 | 1–1 |
| `A-5.4m/v1` | 1.999 | 0.602–9.733 | 10 | 10–10 |
| `A-5.4m/v2` | 1.743 | 0.525–8.584 | 8 | 8–8 |
| `D-5.4m/none` | 1.717 | 0.516–8.468 | 7 | 7–7 |
| `D-6S/none` | 1.236 | 0.375–6.288 | 4 | 4–4 |

Fixed costs (one-off API spend, CHF): classification 3.06, document 1.01, evaluation 23.20, layer 3.76, revisions 9.41. Amortised over 1,000 emails: A configurations CHF 0.0404 per email, D configurations CHF 0.0242 per email, D0 configurations CHF 0.0232 per email, F configurations CHF 0.0374 per email.

API cost is CHF 0.0065 per email for D-6S and below that for every small model, while the review alone costs CHF 0.833 per email at the base assumptions; the ranking of the configurations is therefore decided by the acceptable rate (correction time), not by the model price.

Break-even layer size (A-6L against F-6L with the final layer, gpt-6-luna): F delivers 7484 layer tokens per email and A 2554 (routed share 34.1%); classification costs USD 0.000110 per email. At the common cached share (98.2%), routing becomes cheaper above this size: 19693 delivered layer tokens, 2.63 times the final layer. With the measured cached shares (the layer part of F 99.6% cached, the routed part of A 46.4%), routing never becomes cheaper: the routed sections are placed after the email-specific part of the prompt and are mostly not cached.

![API cost per email against quality, with the Pareto front](report/figures/phase09_cost_quality.png)

### Automatic sending

| Rule | Query type | Threshold | Dev emails sent | Dev rate (sent) | Dev Wilson bound | Test coverage | Test `defect_free` (sent) | Test acceptable (sent) |
|---|---|---|---|---|---|---|---|---|
| pre-registered (defect_free) | procedure policy | never | 0 / 72 | – | – | 0.0% (0 / 73) | – | – |
| pre-registered (defect_free) | technical | never | 0 / 240 | – | – | 0.0% (0 / 147) | – | – |
| pre-registered (defect_free) | general info | never | 0 / 88 | – | – | 0.0% (0 / 41) | – | – |
| pre-registered (defect_free) | all | – | 0 / 400 | – | – | 0.0% (0 / 261) | – | – |
| exploratory (acceptable) | procedure policy | never | 0 / 72 | – | – | 0.0% (0 / 73) | – | – |
| exploratory (acceptable) | technical | 0.80 | 131 / 240 | 95.4% | 90.4% | 55.1% (81 / 147) | 0.0% | 98.8% |
| exploratory (acceptable) | general info | never | 0 / 88 | – | – | 0.0% (0 / 41) | – | – |
| exploratory (acceptable) | all | – | 131 / 400 | 95.4% | 90.4% | 31.0% (81 / 261) | 0.0% | 98.8% |

Under the pre-registered rule no query type reaches the Wilson bound on `defect_free`, so no email would be sent without review and the review time of the cost model is unchanged. With the exploratory rule on `acceptable`, A-6L would send 31.0% of the test emails without review and its cost per email would fall to CHF 0.818 (exploratory, not part of the pre-registered analysis).

![Automatic sending for A-6L on the test emails by routing-confidence threshold (descriptive)](report/figures/phase09_auto_send.png)

### Orchestrator with several knowledge sources (design)

The prototype gives the generator one knowledge source: the company's technical document, with the structured response layer on top. A production system needs live, customer-specific information as well: the customer record, the customer's bookings and orders, and the state of external services. An orchestrator coordinates these sources for every email before the generator writes the reply.

The orchestrator receives the email together with the result of the classification (topics, situations and intent) and the sender's identification. It plans the lookups the request needs: the customer database and the booking or order database through read-only APIs, the technical document and the structured layer, and external APIs such as a service status page, a shipping tracker or the payment provider. Each lookup returns structured data with its source, so that the reply can be checked against it in the same way the deterministic checks of the project compare typed values with the fact catalogue.

A context builder assembles the prompt from the results, after the information-control policy has removed everything the sender may not see. The generator drafts the reply; the deterministic checks and the reviewer check it; a decision step sends it automatically, passes it to a person for review, or hands the case over to another department. Every step is written to an audit log, and the errors found by the reviewer feed the revision loop of the structured layer.

In this project the whole structured layer without classification (F-6L) gave better replies than routing (H4), and the break-even analysis of the cost model shows when routing would become cheaper. The orchestrator therefore sends the whole knowledge layer while it is below that size, and routes by classification only beyond it or when the sources are too large for one prompt.

![Orchestrator with several knowledge sources (design)](report/figures/architecture_orchestrator.png)

### Information control based on the sender (design)

Customer emails can ask for information that only some senders may receive: account details, invoices, security incidents or another customer's data. Information control decides, for every email, which data may enter the prompt and the reply, based on who the sender is.

The sender is identified and verified first: the address is matched with the customer database, and a request about an account requires a verification step before account data is used. The result is a clearance level: public, verified customer, account administrator or internal. Every knowledge item and every database field carries a data classification label, and a policy engine admits into the context only the data whose label the clearance level allows. The generator therefore cannot reveal what it never received.

The reply is checked again before it leaves: no data above the sender's level, no request for passwords, full card numbers or security codes (the privacy check of the project), and no promise outside policy. A reply that fails is redacted or replaced by a request for verification, and a sensitive request (a security incident, a data-protection request) is escalated to a person. The policy decisions and the checks are logged for audit.

The architecture of the project already separates the knowledge the generator receives by section and checks every reply deterministically; information control adds the sender's clearance as a second key for that selection, so it fits the same pipeline without changing the generator.

![Information control based on the sender (design)](report/figures/architecture_information_control.png)

The architecture tested in the project, for reference:

![Architecture tested in the project](report/figures/architecture_system.png)

### Findings

*Drafted by the utility model (`claude-sonnet-5-5`, prompt `findings_v1`) from the result tables; every number was checked against them.*

#### Hypothesis and verdicts

The pre-registered hypothesis is not supported overall, and this verdict is robust. The primary endpoint is defect_free with a non-inferiority margin of -5.0 pp. For H1 (A-m with layer v2 versus D-6S), the differences are -18.8 pp for 4.1m (CI -24.1 to -13.8), -19.9 pp for 5.4m (CI -24.9 to -14.6) and -16.1 pp for 6L (CI -21.5 to -11.1). All three are not supported and robust, with Holm p of 1.0. Only A-6L is cheaper than D-6S (1.08 versus 1.24 CHF per email). The model-power gap exists for every small model: D-6S exceeds D-m by 20.7 pp for 4.1m, 21.1 pp for 5.4m and 16.9 pp for 6L. Gap closure is 9.3% (CI -1.7 to 21.2), 5.5% (CI -2.0 to 14.8) and 4.6% (CI -23.5 to 25.0). Every interval includes zero.

H2 (A-m versus D-m) shows no significant difference for any model, robust: 4.1m 1.9 pp (CI -0.4 to 4.2), 5.4m 1.2 pp (CI -0.4 to 3.1), 6L 0.8 pp (CI -3.1 to 4.6), Holm p 1.0. H3 (v2 versus v1 for A-6L) shows no significant difference, robust: 3.1 pp (CI 0.0 to 6.1), Holm p 0.8663. H4 is significant in the opposite direction: A-6L is worse than F-6L by 10.7 pp (CI -15.3 to -6.1, Holm p 0.0002), and this result is judge-dependent. H5 shows no significant interaction, robust (p 0.2869). H6 shows no significant difference, robust.

Secondary results: H1 for F-6L gives -5.4 pp (CI -11.9 to 1.2). Non-inferiority is not shown (p 0.5218). H7 is estimable and not significant (p 0.9811).

#### Three levels of company knowledge

This section is descriptive. Moving from no company knowledge (D0-6L) to the technical document (D-6L) raises the acceptable share from 24.5% to 88.5%, a difference of 64.0 pp (CI 57.5 to 70.1, exact McNemar p < 0.001). The defect_free share rises from 0.0% to 4.6%, a difference of 4.6 pp (CI 2.3 to 7.3, p 0.0005). QI rises from 3.73 to 4.39 (Wilcoxon estimate 0.67, CI 0.60 to 0.73, p < 0.001). JIS rises from 85.2% to 91.3%, a difference of 6.0 pp (CI 4.7 to 7.4, p < 0.001). Common cost per email grows from 0.0001 to 0.0003 USD.

Moving from the document to the architecture (A-6L with the final layer v2), the acceptable share goes from 88.5% to 92.7%. The difference is 4.2 pp (CI -0.4 to 8.8, p 0.0989), which is no significant difference. The defect_free share goes from 4.6% to 5.4%, a difference of 0.8 pp (CI -3.1 to 4.6, p 0.845), also no significant difference. QI is 4.39 for D-6L and 4.38 for A-6L, with an estimate of -0.01 (CI -0.05 to 0.02, p 0.1426), again no significant difference. JIS goes from 91.3% to 99.6%, a difference of 8.3 pp (CI 6.8 to 9.9, p < 0.001). This is the only endpoint with a significant step at this level. Common cost per email is 0.0005 USD for A-6L.

#### Where the architecture adds value

The value class of the architecture effect (A versus D) follows pre-registered thresholds. A benefit requires an effect of at least 10.0 pp. The not_worth_its_cost class applies to effects up to 5.0 pp that come with higher cost. Classes are limited, benefits, not_worth_its_cost and harmful. In the primary analysis, no group on the test set reached the benefits class in the pooled estimate. By query type, the pooled effects are 1.8 pp for procedure_policy (CI -1.8 to 5.9, not_worth_its_cost), 0.9 pp for technical (CI -0.9 to 3.0, limited) and 1.6 pp for general_info (CI -3.3 to 6.5, limited). By situation, the pooled effects are 0.4 pp for none (limited), 1.7 pp for urgent (not_worth_its_cost) and 4.4 pp for other_department (limited). In the aggressive_tone stress set, the effect is 1.2 pp (limited). Per-model classes vary within these groups, but all effects are at most 6.7 pp.

The tag analysis is exploratory and pooled over models. One tag reached benefits: security_incidents, with an effect of 16.1 pp (CI 8.1 to 25.3, n 29). Thirteen tags are limited, eight are not_worth_its_cost and none is harmful. Security_threats is limited at 6.1 pp (CI 2.2 to 10.5). Because the tag result is exploratory, it should be read as a hypothesis for further testing, not as a confirmed benefit.

#### Persistent errors and document gaps

Two error categories persist across configurations and layer versions. Wrong_handling has a dev rate of 64.0% with layer v1, 45.8% with v2 and 48.8% with v3, against 96.2% for D0. Its test mean is 67.4% (range 42.9% to 87.0%). Imprecise has dev rates of 80.5%, 74.0% and 64.0%, against 81.6% for D0, and a test mean of 71.7% (range 34.9% to 82.0%). The revision loop attributes most units to generation: 331 of 415 wrong_handling units and 383 of 496 imprecise units. Classification accounts for 67 and 83 units, the layer for 15 and 25, and the document for 2 and 5. Unprofessional, missing_request and factual_error are not persistent; their main attributed cause is also generation. Unprofessional has a test mean of 12.6% and a maximum of 27.2%.

The list of top unsupported values is empty. The unsupported rate by run ranges from 0.4% (A-6L/v2, D-6L, F-6L) to 14.6% (D-4.1m). Fifteen error units are attributed to the document. The reviser named six gaps: hospital security and integration updates, Taskwell Cloud capacity limits, step-by-step third-party integration, Campaign Lift services and success metrics, and security guidance for customer-managed systems.

#### Consistency

H6 compares run-to-run consistency of A-6L (v2) with D-6L over repeated generations of 50 emails each. The mean standard deviation of the overall score is 0.21 for A-6L and 0.14 for D-6L. The difference is 0.07 (CI -0.03 to 0.17, p 0.2008, Holm p 1.0). This is no significant difference, robust, so H6 is not supported. The other runs are descriptive only. The mean standard deviation of the overall score is 0.27 for D-6S and 0.22 for F-6L. The mean standard deviation of JIS is 0.0017 for A-6L, 0.022 for D-6L, 0.0054 for D-6S and 0.0103 for F-6L.

Agreement across repeats also varies by dimension. Facts agreement is 85.6% for A-6L, 66.3% for D-6L, 75.8% for D-6S and 79.1% for F-6L. Handling agreement is 90.0%, 80.0%, 90.0% and 93.9%. Primary agreement is 82.0%, 90.0%, 68.0% and 70.0%. No run is uniformly most stable.

Cross-email consistency shows a contradiction rate of 0.0% in every configuration. The mean number of distinct values per tag kind ranges from 1.76 for D-4.1m to 3.72 for A-6L/v1, and the number of groups ranges from 22 for D0-6L to 123 for A-5.4m/v2. Within each small model, the architecture runs show more distinct values per tag kind than the document-only runs.

#### Reliability and cost trade-offs

The reviewer is claude-sonnet-5-5, and its dev status is pass. Self-consistency over 189 of 189 planned reviews gives acceptable agreement of 92.1%, defect_free agreement of 97.4% and an overall kappa of 0.78. Cross-judge comparison on 450 replies gives acceptable agreement of 92.2%, a kappa of 0.72 and a mean difference of 0.07. Length bias is absent (r -0.01, p 0.5283, n 3129). The structure-bias test gives p 0.1033, with mean differences of 0.035 for A and F and 0.104 for D.

The cost model is amortised over 1000 emails. Base assumptions are 1.0 review minutes (range 0.5 to 3.0), 4.0 correction minutes (range 2.0 to 10.0) and 50 CHF per hour (range 30 to 90). Review costs 0.83 CHF per email for every run. Total base cost is lowest for F-6L/v2 at 0.95 CHF, then A-6L/v2 at 1.08, D-6L at 1.22 and D-6S at 1.24. D0-6L is highest at 3.35. Ranks do not change across the assumption ranges. F-6L/v2 stays cheapest in every scenario except the exploratory auto-send case, where A-6L/v2 is cheapest at 0.82 CHF. Totals for F-6L/v2 span 0.28 to 5.02 CHF.

Fixed costs are 3.06 CHF for classification, 1.01 for the document, 23.20 for evaluation, 3.76 for the layer and 9.41 for revisions. The final layer has 7468 tokens. Under common pricing, routing becomes cheaper above 19,693 tokens. Under measured costs, routing never becomes cheaper.

#### Automatic sending

The pre-registered rule on defect_free selected no threshold for any query type on dev data. Procedure_policy (72 dev emails), technical (240) and general_info (88) all had zero emails sent. Test coverage is therefore 0.0% for every query type. The share of test emails that meet the primary endpoint is 6.8% for procedure_policy, 2.7% for technical, 12.2% for general_info and 5.4% overall. Without any sent emails, no rate among sent emails can be estimated.

The exploratory variant on the acceptable endpoint used a Wilson lower-bound target of 0.9. Only technical queries passed, at a threshold of 0.8. On dev, 131 of 240 technical emails were sent. The acceptable rate among them was 95.4%, with a Wilson lower bound of 90.4%. On test, 81 of 147 technical emails were sent, a coverage of 55.1%. The acceptable rate among sent emails was 98.8%, and none of them met the primary endpoint (0.0%). Procedure_policy and general_info sent nothing. Over all 261 test emails, coverage is 31.0%. This result is exploratory. Under this variant, A-6L/v2 is the cheapest run in the cost sensitivity analysis, at 0.82 CHF per email.

## Validation

| Test | Outcome |
|---|---|
| `test_auto_send_no_leak` | passed |
| `test_cost_model` | passed |
| `test_diagrams` | passed |
| `test_findings_cached` | passed |
| `test_numbers_traceable` | passed |
| `test_persistent_errors` | passed |
| `test_questions_answered` | passed |
| `test_sqlite_phase08` | passed |
| `test_test_lock` | passed |
| `test_value_classes_exclusive` | passed |
| `test_verdict_rules` | passed |
| `test_memoria` | checked at the gate |

## Limitations

- The results describe a synthetic dataset and a simulated company; the cost conclusions depend on the assumed review and correction times and hourly rate, whose ranges the sensitivity analysis covers.
- The verdicts follow the automated reviewer; every confirmatory result carries its robustness label from the judge-independent score.
- The value classes by tag are exploratory: with the test block of the plan, a tag holds a few dozen emails and the confidence intervals are wide.
- The orchestrator and information-control sections are designs; they were not built or tested in this project.
- Decision D-008-01 (cost_model): Under the cost model the correction makes every reply acceptable, so the cost of one acceptable reply is the cost per email; (b) would charge the correction twice and (c) would ignore the review time the plan's cost model exists to include. No H1 verdict depends on the choice: the non-inferiority test fails for every small model.
- Decision D-008-02 (cost_model): The pre-registered assumptions stay byte-identical and the Phase 6 check keeps its full strength; the exchange rate is a documented input, not a pre-registered element, and its value is unchanged.

## Exploratory analysis

*Every result in this part is exploratory.* These comparisons of the test results are not in the analysis plan (`configs/analysis_plan.yaml`): they were defined after the confirmatory analysis, once the test results were known, and they never change a pre-registered verdict. The analysis plan, `report/analysis/verdicts.json` and every output of Phases 7 and 8 are only read (`src/analysis/exploratory.py`, no model calls).

**Method.** Natural test emails (the stress set is reported apart), with the layer versions of the confirmatory analysis (final layer v2) and the whole-layer configurations of the pre-registered addendum (F-4.1m, F-5.4m, F-6S), whose replies were generated in Phase 11 on the same emails; a system error counts as not acceptable. Differences come from a paired bootstrap by ticket (10,000 resamples, fixed seed per contrast); the difference tests are the exact McNemar test for `acceptable` and `defect_free`, the Wilcoxon signed-rank test for QI and JIS, and a two-sided bootstrap test for the generation cost per reply (the API cost of the calls that produce the reply, at the common price basis). Non-inferiority uses the pre-registered margins (−5 pp for the rates and JIS, −0.15 for QI; the cost has no margin). The exploratory family holds 342 tests (190 difference tests and 152 non-inferiority tests over 190 contrasts), with the Holm correction within the family (α = 0.05); raw and adjusted p-values are in `report/analysis/exploratory_contrasts.csv`. With 10,000 resamples the smallest bootstrap p-value is about 1/10,000, so several adjusted p-values share the same value. Each contrast becomes one sentence by fixed rules: *better* when the difference is significant after Holm in the favourable direction; *worse* when it is significant in the other direction; *not worse than* when non-inferiority holds at its margin without a significant difference; otherwise *not significantly different, non-inferiority not shown*. These sentences (`report/analysis/exploratory_statements.json`) are the only wording of exploratory results in the report, the memoria, the deck, the speaker notes and the question bank.

### Model generation

Every GPT-6 Luna configuration with company knowledge (D-6L, A-6L with layers v1 and v2, F-6L) was compared with every GPT-4.1 mini and GPT-5.4 mini configuration on acceptable, defect-free, QI, JIS and the generation cost per reply. An older-generation configuration is *dominated* when it is better on no endpoint and has a significantly higher generation cost per reply: 28 of the 32 pairs are dominated.

| GPT-6 Luna | Older configuration | Older better on | GPT-6 Luna better on | Older costs more | Dominated |
|---|---|---|---|---|---|
| D-6L/none | D-4.1m/none | none | acceptable, qi, jis | yes | yes |
| D-6L/none | A-4.1m/v1 | jis | acceptable, defect_free, qi | yes | no |
| D-6L/none | A-4.1m/v2 | jis | acceptable, qi | yes | no |
| D-6L/none | F-4.1m/v2 | none | acceptable, defect_free, qi, jis | yes | yes |
| D-6L/none | D-5.4m/none | none | acceptable, qi, jis | yes | yes |
| D-6L/none | A-5.4m/v1 | jis | acceptable, qi | yes | no |
| D-6L/none | A-5.4m/v2 | jis | acceptable, qi | yes | no |
| D-6L/none | F-5.4m/v2 | none | qi | yes | yes |
| A-6L/v1 | D-4.1m/none | none | acceptable, qi, jis | yes | yes |
| A-6L/v1 | A-4.1m/v1 | none | acceptable, qi, jis | yes | yes |
| A-6L/v1 | A-4.1m/v2 | none | acceptable, qi, jis | yes | yes |
| A-6L/v1 | F-4.1m/v2 | none | acceptable, qi, jis | yes | yes |
| A-6L/v1 | D-5.4m/none | none | acceptable, qi, jis | yes | yes |
| A-6L/v1 | A-5.4m/v1 | none | acceptable, qi, jis | yes | yes |
| A-6L/v1 | A-5.4m/v2 | none | acceptable, qi, jis | yes | yes |
| A-6L/v1 | F-5.4m/v2 | none | qi, jis | yes | yes |
| A-6L/v2 | D-4.1m/none | none | acceptable, qi, jis | yes | yes |
| A-6L/v2 | A-4.1m/v1 | none | acceptable, defect_free, qi, jis | yes | yes |
| A-6L/v2 | A-4.1m/v2 | none | acceptable, qi, jis | yes | yes |
| A-6L/v2 | F-4.1m/v2 | none | acceptable, defect_free, qi, jis | yes | yes |
| A-6L/v2 | D-5.4m/none | none | acceptable, defect_free, qi, jis | yes | yes |
| A-6L/v2 | A-5.4m/v1 | none | acceptable, defect_free, qi, jis | yes | yes |
| A-6L/v2 | A-5.4m/v2 | none | acceptable, qi, jis | yes | yes |
| A-6L/v2 | F-5.4m/v2 | none | acceptable, qi, jis | yes | yes |
| F-6L/v2 | D-4.1m/none | none | acceptable, defect_free, qi, jis | yes | yes |
| F-6L/v2 | A-4.1m/v1 | none | acceptable, defect_free, qi, jis | yes | yes |
| F-6L/v2 | A-4.1m/v2 | none | acceptable, defect_free, qi, jis | yes | yes |
| F-6L/v2 | F-4.1m/v2 | none | acceptable, defect_free, qi, jis | yes | yes |
| F-6L/v2 | D-5.4m/none | none | acceptable, defect_free, qi, jis | yes | yes |
| F-6L/v2 | A-5.4m/v1 | none | acceptable, defect_free, qi | yes | yes |
| F-6L/v2 | A-5.4m/v2 | none | acceptable, defect_free, qi, jis | yes | yes |
| F-6L/v2 | F-5.4m/v2 | none | acceptable, defect_free, qi, jis | yes | yes |

GPT-6 Luna without the layer against the older models with the architecture and the final layer:

- Exploratory analysis, acceptable (usable) replies: D-6L is better than A-4.1m (v2) (+11.9 pp, 95% CI +5.7 pp to +18.0 pp; Holm-adjusted p = 0.023 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, defect-free replies: D-6L is not worse than A-4.1m (v2) (+1.9 pp, 95% CI −1.1 pp to +5.4 pp; Holm-adjusted p = 1.000 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, acceptable (usable) replies: D-6L is better than A-5.4m (v2) (+15.7 pp, 95% CI +9.6 pp to +21.8 pp; Holm-adjusted p < 0.001 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, defect-free replies: D-6L is not worse than A-5.4m (v2) (+3.1 pp, 95% CI +0.4 pp to +6.1 pp; Holm-adjusted p = 1.000 for the difference, p = 0.023 for non-inferiority at −5 pp).

![Model generation vs structure: quality against the generation cost per reply (exploratory)](report/figures/p10_generation.png)

### Within the GPT-6 generation

- Exploratory analysis, acceptable (usable) replies: D-6L is not significantly different from D-6S, non-inferiority not shown (+0.4 pp, 95% CI −5.0 pp to +6.1 pp; Holm-adjusted p = 1.000 for the difference, p = 0.744 for non-inferiority at −5 pp).
- Exploratory analysis, defect-free replies: D-6L is worse than D-6S (−16.9 pp, 95% CI −22.6 pp to −11.1 pp; Holm-adjusted p < 0.001 for the difference, p = 1.000 for non-inferiority at −5 pp).
- Exploratory analysis, quality index (QI): D-6L is worse than D-6S (−0.11, 95% CI −0.16 to −0.05; Holm-adjusted p = 0.002 for the difference, p = 1.000 for non-inferiority at −0.15).
- Exploratory analysis, judge-independent score (JIS): D-6L is better than D-6S (+1.2 pp, 95% CI +0.5 pp to +1.9 pp; Holm-adjusted p = 0.023 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, generation cost per reply: D-6L has a lower generation cost per reply than D-6S (USD −0.00741, 95% CI USD −0.00755 to USD −0.00727; Holm-adjusted p = 0.023 for the difference).
- Exploratory analysis, acceptable (usable) replies: F-6L is better than D-6L (+8.0 pp, 95% CI +3.8 pp to +12.3 pp; Holm-adjusted p = 0.023 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, defect-free replies: F-6L is better than D-6L (+11.5 pp, 95% CI +6.1 pp to +16.9 pp; Holm-adjusted p = 0.008 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, quality index (QI): F-6L is better than D-6L (+0.10, 95% CI +0.06 to +0.14; Holm-adjusted p = 0.002 for the difference, p = 0.023 for non-inferiority at −0.15).
- Exploratory analysis, judge-independent score (JIS): F-6L is better than D-6L (+6.4 pp, 95% CI +5.1 pp to +7.7 pp; Holm-adjusted p < 0.001 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, generation cost per reply: F-6L has a higher generation cost per reply than D-6L (USD +0.00011, 95% CI USD +0.00010 to USD +0.00012; Holm-adjusted p = 0.023 for the difference).
- Exploratory analysis, acceptable (usable) replies: F-6L is better than D-6S (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; Holm-adjusted p = 0.023 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, defect-free replies: F-6L is not significantly different from D-6S, non-inferiority not shown (−5.4 pp, 95% CI −11.9 pp to +1.1 pp; Holm-adjusted p = 1.000 for the difference, p = 1.000 for non-inferiority at −5 pp).
- Exploratory analysis, quality index (QI): F-6L is not worse than D-6S (−0.02, 95% CI −0.07 to +0.04; Holm-adjusted p = 1.000 for the difference, p = 0.023 for non-inferiority at −0.15).
- Exploratory analysis, judge-independent score (JIS): F-6L is better than D-6S (+7.6 pp, 95% CI +6.1 pp to +9.1 pp; Holm-adjusted p < 0.001 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, generation cost per reply: F-6L has a lower generation cost per reply than D-6S (USD −0.00730, 95% CI USD −0.00744 to USD −0.00717; Holm-adjusted p = 0.023 for the difference).
- Exploratory analysis, acceptable (usable) replies: A-6L (v2) is not worse than D-6S (+4.6 pp, 95% CI −0.4 pp to +9.6 pp; Holm-adjusted p = 1.000 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, defect-free replies: A-6L (v2) is worse than D-6S (−16.1 pp, 95% CI −21.5 pp to −11.1 pp; Holm-adjusted p < 0.001 for the difference, p = 1.000 for non-inferiority at −5 pp).
- Exploratory analysis, quality index (QI): A-6L (v2) is worse than D-6S (−0.12, 95% CI −0.17 to −0.07; Holm-adjusted p < 0.001 for the difference, p = 1.000 for non-inferiority at −0.15).
- Exploratory analysis, judge-independent score (JIS): A-6L (v2) is better than D-6S (+9.6 pp, 95% CI +7.8 pp to +11.4 pp; Holm-adjusted p < 0.001 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, generation cost per reply: A-6L (v2) has a lower generation cost per reply than D-6S (USD −0.00721, 95% CI USD −0.00735 to USD −0.00707; Holm-adjusted p = 0.023 for the difference).
- Exploratory analysis, acceptable (usable) replies: F-6L is not worse than F-6S (−0.8 pp, 95% CI −3.4 pp to +1.9 pp; Holm-adjusted p = 1.000 for the difference, p = 0.048 for non-inferiority at −5 pp).
- Exploratory analysis, defect-free replies: F-6L is worse than F-6S (−19.9 pp, 95% CI −26.8 pp to −13.0 pp; Holm-adjusted p < 0.001 for the difference, p = 1.000 for non-inferiority at −5 pp).
- Exploratory analysis, quality index (QI): F-6L is worse than F-6S (−0.16, 95% CI −0.20 to −0.11; Holm-adjusted p < 0.001 for the difference, p = 1.000 for non-inferiority at −0.15).
- Exploratory analysis, judge-independent score (JIS): F-6L is worse than F-6S (−1.6 pp, 95% CI −2.2 pp to −1.1 pp; Holm-adjusted p < 0.001 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, generation cost per reply: F-6L has a lower generation cost per reply than F-6S (USD −0.01103, 95% CI USD −0.01125 to USD −0.01083; Holm-adjusted p = 0.023 for the difference).
- Exploratory analysis, acceptable (usable) replies: F-6S is better than D-6S (+9.2 pp, 95% CI +5.0 pp to +13.4 pp; Holm-adjusted p = 0.009 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, defect-free replies: F-6S is better than D-6S (+14.6 pp, 95% CI +7.7 pp to +21.5 pp; Holm-adjusted p = 0.023 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, quality index (QI): F-6S is better than D-6S (+0.14, 95% CI +0.09 to +0.19; Holm-adjusted p < 0.001 for the difference, p = 0.023 for non-inferiority at −0.15).
- Exploratory analysis, judge-independent score (JIS): F-6S is better than D-6S (+9.3 pp, 95% CI +7.5 pp to +11.0 pp; Holm-adjusted p < 0.001 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, generation cost per reply: F-6S has a higher generation cost per reply than D-6S (USD +0.00373, 95% CI USD +0.00358 to USD +0.00388; Holm-adjusted p = 0.023 for the difference).

**Gap closure.** Where GPT-6 Sol with the document only (D-6S) is ahead of GPT-6 Luna with the document only (D-6L), the gap-closure ratio is the share of that gap that the structure recovers, (X − D-6L) / (D-6S − D-6L), with a bootstrap interval:

- Exploratory analysis, acceptable (usable) replies: there is no gap between D-6L and D-6S to close (D-6S minus D-6L −0.4 pp, 95% CI −6.1 pp to +5.0 pp).
- Exploratory analysis, defect-free replies: F-6L closes 0.68 of the gap between D-6L and D-6S (95% CI 0.38 to 1.09).
- Exploratory analysis, defect-free replies: A-6L (v2) closes 0.05 of the gap between D-6L and D-6S (95% CI −0.23 to 0.25).
- Exploratory analysis, quality index (QI): F-6L closes 0.87 of the gap between D-6L and D-6S (95% CI 0.52 to 1.56).
- Exploratory analysis, quality index (QI): A-6L (v2) closes −0.14 of the gap between D-6L and D-6S (95% CI −0.77 to 0.20).
- Exploratory analysis, judge-independent score (JIS): there is no gap between D-6L and D-6S to close (D-6S minus D-6L −1.2 pp, 95% CI −1.9 pp to −0.5 pp).
- Exploratory analysis, generation cost per reply: there is no gap between D-6L and D-6S to close (D-6S minus D-6L USD +0.00741, 95% CI USD +0.00727 to USD +0.00755).
![Within the GPT-6 generation, with 95% intervals (exploratory)](report/figures/p10_within_gpt6.png)

### Tokens and reasoning

Reasoning effort was fixed per configuration before the test: minimum effort for the small models (GPT-4.1 mini at temperature 0) and the default effort for GPT-6 Sol. Mean tokens per reply on the natural test emails, from the provider's usage object stored with every response:

| Configuration | Model | Effort | Input | Cached | Output | Reasoning (mean / max) | Visible output | API USD per reply, spent | API USD per reply, common basis |
|---|---|---|---|---|---|---|---|---|---|
| A-4.1m/v1 | GPT-4.1 mini | temperature 0 (no reasoning) | 17052 | 0 | 304 | 0 / 0 | 304 | 0.00442 | 0.00280 |
| A-4.1m/v2 | GPT-4.1 mini | temperature 0 (no reasoning) | 17263 | 0 | 289 | 0 / 0 | 289 | 0.00445 | 0.00280 |
| A-5.4m/v1 | GPT-5.4 mini | minimum reasoning effort | 16948 | 15336 | 333 | 0 / 0 | 333 | 0.00304 | 0.00383 |
| A-5.4m/v2 | GPT-5.4 mini | minimum reasoning effort | 17156 | 15296 | 320 | 0 / 0 | 320 | 0.00310 | 0.00379 |
| A-6L/v1 | GPT-6 Luna | minimum reasoning effort | 17159 | 15923 | 410 | 0 / 0 | 410 | 0.00030 | 0.00051 |
| A-6L/v2 | GPT-6 Luna | minimum reasoning effort | 17634 | 16120 | 405 | 0 / 0 | 405 | 0.00031 | 0.00052 |
| D-4.1m/none | GPT-4.1 mini | temperature 0 (no reasoning) | 15023 | 0 | 223 | 0 / 0 | 223 | 0.00318 | 0.00194 |
| D-5.4m/none | GPT-5.4 mini | minimum reasoning effort | 15021 | 14476 | 272 | 0 / 0 | 272 | 0.00136 | 0.00253 |
| D-6L/none | GPT-6 Luna | minimum reasoning effort | 15079 | 14935 | 285 | 0 / 0 | 285 | 0.00015 | 0.00032 |
| D-6S/none | GPT-6 Sol | default reasoning effort | 15079 | 14477 | 423 | 171 / 457 | 252 | 0.00417 | 0.00773 |
| D0-6L/none | GPT-6 Luna | minimum reasoning effort | 603 | 0 | 149 | 0 / 0 | 149 | 0.00007 | 0.00008 |
| F-4.1m/v2 | GPT-4.1 mini | temperature 0 (no reasoning) | 22565 | 0 | 246 | 0 / 0 | 246 | 0.00471 | 0.00277 |
| F-5.4m/v2 | GPT-5.4 mini | minimum reasoning effort | 22563 | 22047 | 311 | 0 / 0 | 311 | 0.00172 | 0.00336 |
| F-6L/v2 | GPT-6 Luna | minimum reasoning effort | 22564 | 22391 | 325 | 0 / 0 | 325 | 0.00020 | 0.00042 |
| F-6S/v2 | GPT-6 Sol | default reasoning effort | 22650 | 22563 | 621 | 273 / 993 | 347 | 0.00545 | 0.01145 |

![Tokens per reply by configuration, reasoning shown apart (exploratory)](report/figures/p10_tokens.png)

### Generation cost

The cost of a configuration is its generation cost: the API cost of the calls that produce its replies (generation, plus classification for the A configurations) at the common price basis (standard list prices with the measured cached share), and as actually spent with the processing mode used. Configurations ordered by the generation cost per reply:

| Rank | Configuration | Acceptable | USD per reply (common basis) | USD per acceptable reply (common basis) | USD per reply (spent) |
|---|---|---|---|---|---|
| 1 | D-6L/none | 88.5% | 0.00032 | 0.00036 | 0.00015 |
| 2 | F-6L/v2 | 96.6% | 0.00042 | 0.00044 | 0.00020 |
| 3 | A-6L/v2 | 92.7% | 0.00052 | 0.00056 | 0.00031 |
| 4 | D-4.1m/none | 62.1% | 0.00194 | 0.00312 | 0.00318 |
| 5 | D-5.4m/none | 73.6% | 0.00253 | 0.00344 | 0.00136 |
| 6 | F-4.1m/v2 | 75.5% | 0.00277 | 0.00367 | 0.00471 |
| 7 | A-4.1m/v2 | 76.6% | 0.00280 | 0.00366 | 0.00445 |
| 8 | F-5.4m/v2 | 83.5% | 0.00336 | 0.00402 | 0.00172 |
| 9 | A-5.4m/v2 | 72.8% | 0.00379 | 0.00521 | 0.00310 |
| 10 | D-6S/none | 88.1% | 0.00773 | 0.00877 | 0.00417 |
| 11 | F-6S/v2 | 97.3% | 0.01145 | 0.01177 | 0.00545 |

The ratio of the generation cost per reply F-6L / D-6S is 0.055 (95% CI 0.054 to 0.056), F-6S / F-6L 27.0 (95% CI 26.4 to 27.6) and F-6S / D-6S 1.48 (95% CI 1.46 to 1.50); exploratory.

### Refined hypothesis

The conclusion of the exploratory analysis, and the hypothesis for a new pre-registered study (never the hypothesis tested in Phase 7): "Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower generation cost." It is supported in this study (exploratory). Support in this study, exploratory: F-6L is better than D-6S on acceptable (usable) replies (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; exploratory); F-6L has a lower generation cost per reply than D-6S (USD −0.00730, 95% CI USD −0.00744 to USD −0.00717; exploratory).


# 11. Analysis dashboard

## Objective

The dashboard is the simple interface of the proposal: it shows the metrics by tag and tag combination, the case volume, the acceptance rates, the evolution across layer versions and the cost, together with the views that the hypotheses and the analysis need. It is also the material of the live demo, where the case explorer shows real test emails and every configuration's reply side by side.

## Method

### One data source

The dashboard reads only `results/results.sqlite`, the database that Phases 7 and 8 filled with every input of the analysis (emails, predictions, responses, reviews, rule checks, metrics, statistics, verdicts, cost model and automatic sending). `src/dashboard/data.py` computes the data of every view from it; the static page, the Streamlit app and the report figures all take their values from that module, so every number shown equals the Phase 7 and Phase 8 tables. The view data are stored in `results/phase09/views.json` (2,656,180 bytes), from which the static page and the figures are built. No model is called in this phase.

### Static dashboard

`dashboard/static_dashboard.html` (7.3 MB) is a single file that opens offline with a double click, without Python: Plotly.js 4.1.1 is embedded once (Plotly for Python 7.2.0 builds the 41 figures), every view's data is embedded as a JSON block, and the page loads no external script, style sheet or font. A navigation bar links the 13 views:

| View | Purpose | Figures |
|---|---|---|
| Overview | Every configuration on the natural test emails and the stress set: the endpoints with 95% intervals, the mean score per dimension, JIS, the API cost per email and per acceptable reply, and the cost per email under the cost model. | 7 |
| Verdicts | The verdicts on H1-H7 and on the hypothesis with their robustness labels, the confirmatory estimates with their confidence intervals, and the model-power gap with the gap-closure ratios. | 2 |
| By query type, situation and tag | Heatmaps of the primary endpoint and of the acceptable rate by configuration and group, the value classes of the architecture effect, and the tag combinations with their size. | 7 |
| Covered vs not covered | Results for the emails that the layer covers (an applicable question-and-answer entry) and for the others. | 2 |
| Model gap | Each small model with the document only and with the architecture (layer v1 and the final layer), against GPT-6 Sol with the document only and the configuration without company knowledge (H5). | 2 |
| Consistency | Run-to-run consistency over three generations of the same email (H6) and cross-email consistency of the stated values. | 3 |
| Volume | Test emails per tag, query type, situation, queue and priority, for the natural test block and the stress set. | 5 |
| Errors | The reviewer's error categories per configuration and by severity, the most frequent unsupported claims and the compliance with the company conventions. | 2 |
| Layer evolution | A-6L on dev-A and dev-B for every layer version of the revision loop, and the test results of every architecture configuration with layer v1 and with the final layer. | 2 |
| Classification | Per-tag and per-situation F1 of every classifier on the test emails, the calibration of the tag confidences, and the router and routing recall of every architecture run. | 3 |
| Cost vs quality | API cost per email against quality with the Pareto front, and the cost per email under the cost model with its sensitivity to the review time, the correction time and the hourly rate. | 3 |
| Automatic sending | Automatic sending for A-6L with the final layer: the thresholds chosen on dev per query type, the coverage and the rates on the test emails, and the test rates over the threshold grid (descriptive). | 3 |
| Case explorer | Selected test emails with their gold and predicted labels, the routed sections, every configuration's reply side by side, the reviews with their errors and unsupported claims, and the corrected replies. | 0 |

The overview shows a 95% interval for every configuration: Wilson score intervals for the rates; mean +/- z * SD / sqrt(n) over the valid replies for QI and JIS (z = 1.96). These intervals describe each configuration on its own; the paired bootstrap intervals of the confirmatory comparisons are in the Verdicts view and in section 9.

### Case explorer

The static page holds 48 test emails chosen by a fixed rule: the test emails are put in a random order with seed 20261132, and the first emails in that order are taken from each category, then up to 3 natural emails per query type and situation, up to 50 in total.

| Category | Rule | Emails in the test data | Selected |
|---|---|---|---|
| whole layer beats strong | GPT-6 Luna with the whole layer (F-6L, final layer) acceptable, GPT-6 Sol with the document only (D-6S) not | 29 | 4 |
| both acceptable | F-6L (final layer) and D-6S both acceptable | 223 | 3 |
| helps | A-6L with the final layer acceptable, D-6L not | 24 | 3 |
| no difference | every small model has the same acceptable and defect-free outcome with and without the architecture | 94 | 3 |
| hurts | D-6L acceptable, A-6L with the final layer not | 13 | 2 |
| aggressive tone | rewrites of the test stress set (aggressive tone) | 55 | 5 |
| other department | natural emails for another department | 30 | 4 |
| strata | natural emails per query type × situation | – | 24 |

For each email the explorer shows the gold tags and situations, the labels predicted by every classifier, the sections routed for every architecture configuration, every configuration's reply, the reviewer's scores, errors and unsupported claims, the judge-independent score and the corrected reply. The demo emails of the presentation are the first selected email of three categories: whole layer beats strong `T012668` ("Concerns Regarding the Efficiency of the Data Analysis Software"); both acceptable `T018030` ("Support for Data Security Solutions in Healthcare"); aggressive tone `ST017458` ("Unacceptable Connection Problems with Your SaaS Platform").

### Streamlit app

`dashboard/app.py` shows the same views with sidebar filters (configuration, layer version, split, query type, situation, tag, queue, priority). The overview and the group heatmaps are recomputed from the per-email results of the selected emails (without filters they equal the Phase 7 metrics). It adds two simulators — cost model (review minutes, correction minutes, hourly rate); automatic-sending thresholds per query type — and a case explorer over all 316 test emails. The automatic-sending simulator only describes the test emails: the pre-registered thresholds were chosen on the natural dev emails in Phase 8.

### Report figures

The main views are also drawn as PNG figures with matplotlib for the memoria and the report. Each figure is drawn from the view data only, and its content hash is the hash of the data it plots.

| Figure | Content | Memoria sections |
|---|---|---|
| `report/figures/phase09_endpoints.png` | Acceptable and defect-free rate per configuration on the natural test emails (95% Wilson intervals) | 9, 11 |
| `report/figures/phase09_model_gap.png` | Each small model with the document only and with the architecture (layer v1 and the final layer), against GPT-6 Sol with the document only | 9 |
| `report/figures/phase09_coverage.png` | Primary endpoint for covered and not covered emails | 9 |
| `report/figures/phase09_consistency.png` | Per-email standard deviation of overall over three generations | 9 |
| `report/figures/phase09_errors.png` | Share of replies with each error category (natural test emails) | 9 |
| `report/figures/phase09_layer_evolution.png` | A-6L per layer version on the development set, and the test results with layer v1 and the final layer | 9 |
| `report/figures/phase09_verdicts.png` | Confirmatory estimates on the primary endpoint with 95% confidence intervals | 10 |
| `report/figures/phase09_value_classes.png` | Architecture effect on the primary endpoint by group (pooled small models, 95% CI) and value class | 10 |
| `report/figures/phase09_cost_quality.png` | API cost per email against quality, with the Pareto front | 10 |
| `report/figures/phase09_auto_send.png` | Automatic sending for A-6L on the test emails: coverage and acceptable rate among the sent emails by routing-confidence threshold (descriptive) | 10 |
| `report/figures/phase09_classification.png` | Per-tag F1 on the natural test emails by classifier | 5 |
| `report/figures/phase09_volume.png` | Test emails per tag, query type, situation, queue and priority | 11 |
| `report/figures/phase09_dashboard_main.png` | Main views of the dashboard: overview, model gap, cost and quality, verdicts | 11 |

![Main views of the dashboard: overview, model gap, cost and quality, verdicts](report/figures/phase09_dashboard_main.png)

![Test emails per tag, query type, situation, queue and priority](report/figures/phase09_volume.png)

## How to open the dashboard

- Static dashboard: double-click `dashboard/static_dashboard.html`; it opens in any recent browser, without a network connection.
- Streamlit app: from the project folder, `python3 -B -m src.cli dashboard` (it starts Streamlit inside the project's virtual environment; the app then runs at http://localhost:8501), or `streamlit run dashboard/app.py` in that environment.

## Validation

| Test | Outcome | Blocking |
|---|---|---|
| `test_app_smoke` | passed | no (reported) |
| `test_figures` | passed | yes |
| `test_numbers_match` | passed | yes |
| `test_static_html` | passed | yes |
| `test_test_lock` | passed | yes |
| `test_memoria` | checked at the gate | yes |

`test_static_html` rebuilds the page from `views.json` and requires the same bytes, no external resource and every view; `test_numbers_match` rebuilds the view data from `results/results.sqlite` and checks the overview against `results/phase07/metrics_by_config.csv`, the verdicts against `report/analysis/verdicts.json` and the automatic-sending signal against the Phase 8 flags; `test_figures` checks every report figure and the data it was drawn from; `test_app_smoke` runs every view of the Streamlit app.

## Limitations

- The static case explorer shows a selection of 48 test emails; the Streamlit app shows all of them.
- The figures of the static page need JavaScript, which the embedded Plotly bundle provides; the tables do not.
- The overview intervals are per configuration; comparisons between configurations rely on the paired tests of section 9.


# 12. Limitations and conclusions

## Limitations

- **The exploratory analysis was defined after the test results were known.** The comparisons of the main message (model generation, the GPT-6 configurations against each other, tokens and cost) are not in the analysis plan. They use the confirmatory methods with a Holm correction over their own family of 342 tests, but they can only suggest hypotheses; the refined hypothesis needs a new pre-registered study.
- **Reasoning effort is not matched between GPT-6 Luna and GPT-6 Sol.** It was fixed per configuration before the test: GPT-6 Luna ran at its minimum effort (0 reasoning tokens per reply on average with the document only), GPT-6 Sol at its default effort (171 reasoning tokens per reply on average, at most 457). The within-generation comparison is therefore a comparison of two deployments as a company would run them, not of the two models at equal effort.
- **Synthetic data and a simulated company.** The emails are synthetic helpdesk tickets (Customer Support Tickets, CC BY-NC 4.0) with noisy tags, and the company, its technical document and its structured layer were generated for the study; the results describe this setting and do not establish external validity.
- **The automated reviewer.** Every reply was judged by claude-sonnet-5-5 with the rubric `reviewer_v1` (reviewer status `pass` in the reliability study on development data). On the test set its self-consistency was a weighted kappa of 0.78 on `overall` and its agreement with the secondary reviewer a weighted kappa of 0.72. No human calibration sample was rated, so agreement with a human reviewer is not measured; the judge-independent score is reported next to every result.
- **One test run.** Each configuration answered each test email once (261 natural emails of block 1 and 55 stress emails), apart from the consistency study; the test size was the largest block the budget allowed.
- **Decision D-010-01 (replay_run), taken by the run.** A trial of `run-all --mode replay` in a clean copy stopped at its first Phase 0 step (flex_check): the GPT-4.1 mini Flex check had ended with a provider error, and provider errors are not stored in the response cache, so replay cannot repeat that call. The same holds for every request that failed at the provider (usage-policy refusals in Phases 4 and 7, cancelled batches), and a re-execution writes new run ids and processing modes into the response tables, so a full re-execution cannot reproduce every content hash of the manifests by construction. Choice (d): It keeps what the check is for (a third party verifies every result offline from the package, without keys and without any provider request) and is the verification path the project already uses in every run; it changes no result and no pre-registered element, costs nothing and fits the deadline, while (a) would change the frozen tables of every phase. The README now gives `validate --mode replay` as the verification command; `run-all --mode replay` remains a re-execution, not a verification.
- **The pre-registered addendum was written after the main test results were known.** The whole-layer comparison of the four models (Phase 11) was pre-registered before any of its new replies was generated, but its design was chosen knowing the Phase 7 results; its tests are confirmatory only within the addendum.
- **The layer was revised on GPT-6 Luna's errors only.** The revision loop used the errors of A-6L on dev-A, so GPT-4.1 mini, GPT-5.4 mini and GPT-6 Sol receive a layer tuned to another model.
- **Reasoning effort differs between the low-cost models and GPT-6 Sol** in the four-model comparison as well: F-6S used 273 reasoning tokens per reply on average, the low-cost models none.
- **The GPT-4.1 shutdown.** GPT-4.1 mini is shut down on 14 January 2027, so its runs can be replayed from the response cache but not re-run live after that date.

## Conclusions

**Pre-registered result.** Pre-registered verdict: not supported (robust) on the primary endpoint (defect-free replies); H1 is not supported for A-4.1m, A-5.4m, A-6L. The architecture did not let a small model match GPT-6 Sol with the document only on defect-free replies, and none of the confirmatory tests of the architecture's effect (H2, H3, H5, H6) is significant; routing by classification is worse than the whole layer (H4, opposite direction).

**Pre-registered addendum (four models).** Pre-registered addendum (E1): the whole layer gave significantly more acceptable replies for GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna and GPT-6 Sol (+8.0 pp to +13.4 pp), significantly more defect-free replies for GPT-6 Luna and GPT-6 Sol (+11.5 pp to +14.6 pp) and no significant change in defect-free replies for GPT-4.1 mini and GPT-5.4 mini. Pre-registered addendum (E2): with the whole layer, GPT-6 Luna was not worse than GPT-6 Sol on acceptable replies (−0.8 pp, 95% CI −3.4 pp to +1.9 pp), and non-inferiority was not shown on defect-free replies (−19.9 pp, 95% CI −26.8 pp to −13.0 pp), at the −5 pp margin. The generation cost per reply of F-6S is 27.0 times that of F-6L.

**Main message (exploratory).** Model generation matters more than any structure added to the prompt; within the same generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower generation cost.

- Exploratory analysis, acceptable (usable) replies: F-6L is better than D-6S (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; Holm-adjusted p = 0.023 for the difference, p = 0.023 for non-inferiority at −5 pp).
- Exploratory analysis, generation cost per reply: F-6L has a lower generation cost per reply than D-6S (USD −0.00730, 95% CI USD −0.00744 to USD −0.00717; Holm-adjusted p = 0.023 for the difference).
- Exploratory analysis, acceptable (usable) replies: D-6L is better than A-4.1m (v2) (+11.9 pp, 95% CI +5.7 pp to +18.0 pp; Holm-adjusted p = 0.023 for the difference, p = 0.023 for non-inferiority at −5 pp).

**Refined hypothesis, for confirmation in a new pre-registered study.** "Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower generation cost." Status: supported in this study (exploratory).


# Appendix A. Appendices

## A.1 Configuration snapshot

| Setting | Value |
|---|---|
| Global seed | 20261123 |
| OpenAI budget cap (USD) | 30 |
| Anthropic budget cap (USD per month) | 150 |
| Maximum seconds per `run` call | 150 |
| Concurrency of synchronous calls | 4 |
| Test hold-out share | 30% |
| Development set (dev-A / dev-B) | 400 (200 / 200) |
| Maximum layer revisions | 3 |

## A.2 Prompt templates

- `applicability_refine_v1.md`
- `applicability_v1.md`
- `caching_probe_v1.md`
- `check_verify_v1.md`
- `classifier_refine_v1.md`
- `classifier_v1.md`
- `classifier_v2.md`
- `classifier_v3.md`
- `company_profile_v1.md`
- `findings_v1.md`
- `generator_arch_v1.md`
- `generator_base_v1.md`
- `generator_doc_v1.md`
- `generator_full_v1.md`
- `generator_nodoc_v1.md`
- `layer_consistency_v1.md`
- `layer_repair_v1.md`
- `layer_trace_v1.md`
- `layer_v1.md`
- `perturb_v1.md`
- `ping_v1.md`
- `question_bank_v1.md`
- `question_bank_v2.md`
- `report_draft_v1.md`
- `report_draft_v2.md`
- `reviewer_correct_v1.md`
- `reviewer_v1.md`
- `reviewer_v2.md`
- `reviser_v1.md`
- `situation_labels_v1.md`
- `speaker_notes_v1.md`
- `speaker_notes_v2.md`
- `stress_check_v1.md`
- `stress_check_v2.md`
- `stress_rewrite_v1.md`
- `stress_rewrite_v2.md`
- `stress_rewrite_v3.md`
- `taxonomy_group_v1.md`
- `taxonomy_longtail_v1.md`
- `taxonomy_qtypes_v1.md`
- `td_coverage_v1.md`
- `td_facts_v1.md`
- `td_outline_v1.md`
- `td_section_v1.md`
- `td_style_check_v1.md`
- `topic_profile_v1.md`

## A.3 Gate summary

| Phase | Gate status |
|---|---|
| 0 | pass |
| 1 | pass |
| 2 | pass |
| 3 | degraded |
| 4 | degraded |
| 5 | pass |
| 6 | pass |
| 7 | pass |
| 8 | pass |
| 9 | pass |
| 10 | pass |
| 11 | pass |

## A.4 Model roles and usage

| Provider | Role | Model | Calls | Input tokens | Output tokens | Cost (USD) |
|---|---|---|---|---|---|---|
| anthropic | bulk_label | claude-haiku-5-5 | 20527 | 16,798,619 | 1,386,785 | 0.5539 |
| anthropic | reviewer | claude-haiku-5-5 | 620 | 17,527,905 | 1,221,856 | 0.4134 |
| anthropic | reviewer | claude-sonnet-5-5 | 8643 | 243,602,668 | 13,147,327 | 82.0740 |
| anthropic | reviewer_secondary | claude-opus-5-5 | 700 | 19,705,204 | 911,323 | 11.8728 |
| anthropic | utility | claude-opus-5-5 | 1 | 284 | 18 | 0.0015 |
| anthropic | utility | claude-sonnet-5-5 | 3580 | 19,869,487 | 1,990,651 | 21.6179 |
| openai | classification | gpt-4.1-mini-2025-04-14 | 1414 | 4,489,118 | 142,898 | 1.0121 |
| openai | classification | gpt-5.4-mini-2026-03-17 | 1414 | 4,959,515 | 157,733 | 1.4101 |
| openai | classification | gpt-6-luna | 1414 | 4,959,515 | 171,244 | 0.0745 |
| openai | classification | gpt-6-sol | 1098 | 3,397,592 | 253,538 | 1.7393 |
| openai | gen_small_gpt4 | gpt-4.1-mini | 1 | 85 | 10 | 0.0001 |
| openai | gen_small_gpt4 | gpt-4.1-mini-2025-04-14 | 1727 | 30,265,243 | 458,911 | 6.4376 |
| openai | gen_small_gpt5 | gpt-5.4-mini | 1 | 83 | 16 | 0.0001 |
| openai | gen_small_gpt5 | gpt-5.4-mini-2026-03-17 | 1326 | 23,788,057 | 412,734 | 2.4086 |
| openai | gen_small_gpt6 | gpt-6-luna | 4142 | 68,054,108 | 1,385,492 | 0.8490 |
| openai | gen_strong | gpt-6-sol | 1140 | 20,597,817 | 572,585 | 5.7108 |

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
