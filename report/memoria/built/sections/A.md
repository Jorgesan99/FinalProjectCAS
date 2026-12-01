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
- `report_draft_v1.md`
- `reviewer_correct_v1.md`
- `reviewer_v1.md`
- `reviewer_v2.md`
- `reviser_v1.md`
- `situation_labels_v1.md`
- `speaker_notes_v1.md`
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

## A.4 Model roles and usage

| Provider | Role | Model | Calls | Input tokens | Output tokens | Cost (USD) |
|---|---|---|---|---|---|---|
| anthropic | bulk_label | claude-haiku-5-5 | 20527 | 16,798,619 | 1,386,785 | 0.5539 |
| anthropic | reviewer | claude-haiku-5-5 | 620 | 17,527,905 | 1,221,856 | 0.4134 |
| anthropic | reviewer | claude-sonnet-5-5 | 7468 | 210,497,063 | 11,405,402 | 71.1202 |
| anthropic | reviewer_secondary | claude-opus-5-5 | 550 | 15,481,493 | 734,233 | 9.4845 |
| anthropic | utility | claude-opus-5-5 | 1 | 284 | 18 | 0.0015 |
| anthropic | utility | claude-sonnet-5-5 | 3574 | 19,648,639 | 1,920,621 | 21.0451 |
| openai | classification | gpt-4.1-mini-2025-04-14 | 1414 | 4,489,118 | 142,898 | 1.0121 |
| openai | classification | gpt-5.4-mini-2026-03-17 | 1414 | 4,959,515 | 157,733 | 1.4101 |
| openai | classification | gpt-6-luna | 1414 | 4,959,515 | 171,244 | 0.0745 |
| openai | classification | gpt-6-sol | 1098 | 3,397,592 | 253,538 | 1.7393 |
| openai | gen_small_gpt4 | gpt-4.1-mini | 1 | 85 | 10 | 0.0001 |
| openai | gen_small_gpt4 | gpt-4.1-mini-2025-04-14 | 1391 | 22,680,117 | 374,934 | 4.8534 |
| openai | gen_small_gpt5 | gpt-5.4-mini | 1 | 83 | 16 | 0.0001 |
| openai | gen_small_gpt5 | gpt-5.4-mini-2026-03-17 | 990 | 16,203,603 | 307,329 | 1.8225 |
| openai | gen_small_gpt6 | gpt-6-luna | 4142 | 68,054,108 | 1,385,492 | 0.8490 |
| openai | gen_strong | gpt-6-sol | 681 | 10,238,682 | 287,371 | 2.9547 |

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
