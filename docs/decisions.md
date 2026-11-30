# Decisions

Decisions taken by the pipeline's pre-written rules, by phase. Generated from `results/phaseNN/decisions.json`.

## Phase 0

- every role resolved to its default model

## Phase 1

- taxonomy from grouping attempt 1 (22 themes)
- urgent rule: silver_explicit_urgency (high priority share 0.3896)
- non-informative raw tags: tech support, it, performance
- taxonomy rule: merge payments_refunds (jaccard 0.82)
- stress rewrites left out after regeneration: 6

## Phase 2

- company: Quillmere Digital Solutions
- technical document: 15 sections, 14742 tokens; regenerated sections: TD-01, TD-02, TD-03, TD-04, TD-05, TD-06, TD-07, TD-08, TD-09, TD-10, TD-11, TD-12, TD-13, TD-14, TD-15
- coverage of 50 dev-A emails: 1.000
- layer v1: 91 items, 7089 tokens (v1 limit 8175)
- items removed after the fix loops: 10
- applicability prompt selected: applicability_v1 (pass)

## Phase 3

- few-shot examples: 8 pool emails covering 22 tags
- prompt refinement round 1: models 4.1m, 5.4m, 6L, 6S -> classifier_v2
- prompt refinement round 2: models 4.1m, 5.4m, 6L, 6S -> classifier_v3
- selected prompt versions: 4.1m classifier_v2, 5.4m classifier_v3, 6L classifier_v3, 6S classifier_v2
- routers: A-4.1m union, A-5.4m union, A-6L union, A-6S llm
- determinism: lowest rate 0.500 (degraded)

## Phase 4

- pilot: 20 natural dev-A emails x 11 configurations (5 per configuration in standard processing)
- pilot round 1 with generator_base_v1: no template defect
- frozen generator prompts: generator_base_v1 + generator_arch_v1, generator_doc_v1, generator_full_v1, generator_nodoc_v1
- system errors: 3 of 2137 planned pairs (degraded)
- D-004-01 (taken by the run, pilot_r1 (technical validation of the responses)): The language check exists to catch replies written in another language, for which the probability of English is near 0; a threshold of 0.90 rejects valid English replies with many product names. The fix keeps the first, valid answer of the affected pair instead of a regenerated one.
- D-004-02 (taken by the run, dev_flex_6L): A refused request has no response; counting it as a system error keeps the pair in the plan and charges the failure to the configuration, as a deployed system would experience it. Re-sending the same email until it passes would select results, and dropping the email would make the paired comparisons unequal.
- D-004-03 (taken by the run, dev_b0_6L (GPT-6 Luna dev batch)): Both options give the same responses for the completed requests and send the unfinished ones with the same request, so the comparison is unaffected; waiting would hold Phases 5-10 for about 21 hours with the deadline at the end of December. The retry of the unfinished requests costs a few cents at most. The rule applies to every later batch of both providers.
- D-004-04 (taken by the run, dev_b1_6L (GPT-6 Luna dev retry batch)): The retry batch of the GPT-6 Luna dev runs had finished none of its 7 requests 50 minutes after submission, after the same model's batch queue reported 'server is overloaded' for 6 of them. The stall rule only covered a batch with at least 95% of its requests finished, and a request still without a provider result after the last batch pass stopped the responses tables with an error, so the phase could wait up to 24 hours and then stop. The fix sends the same requests (same cache keys) once more through the model's default processing mode, so the comparison is unaffected; recording the pairs as system errors without trying would lose 6 F-6L and 1 D-6L dev pairs for a provider-side reason. The extra requests cost a few cents. The cancellation keeps the 3-hour threshold of D-004-03.

## Phase 5

- reviewer selection: claude-sonnet-5-5 with reviewer_v1 (pass; first candidate meeting every target)
- study claude-haiku-5-5 reviewer_v1: below_floor (missed targets ['kappa_overall', 'agreement_acceptable', 'corrections_acceptable'])
- study claude-haiku-5-5 reviewer_v2: below_floor (missed targets ['kappa_overall', 'agreement_acceptable'])
- study claude-sonnet-5-5 reviewer_v1: pass (missed targets none)
- deterministic checks: rule version v3, excluded from JIS ['HC1']
- primary endpoint: defect_free (D-6L dev acceptable 0.907, defect_free 0.058)
- budget and power: n* = 481, test block 1 (261 emails), expansion none, reductions {'anthropic': [], 'openai': ['drop_D-6S-min']}
