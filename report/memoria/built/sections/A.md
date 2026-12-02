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
