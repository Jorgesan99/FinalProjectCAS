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

## Phase 6

- revision loop: 2 of at most 3 iterations; stop: iteration 2 was rejected by the stopping rule
- iteration 1: v2 from v1 with 10 changes; accepted by the stopping rule (dev-A defect_free gain +0.050, mean overall gain +0.080; dev-B lower bound +0.025; unsupported-claim rate 0.020 -> 0.000)
- iteration 2: v3 from v2 with 10 changes; rejected by the stopping rule (dev-A defect_free gain +0.010, mean overall gain +0.020; dev-B lower bound +0.005; unsupported-claim rate 0.000 -> 0.005)
- final layer version: v2 (H3 testable)
- routing adjustment: not needed (classification-caused share of dev-A errors 0.262 <= 0.4)
- analysis plan: 10 confirmatory tests, test block 1
- D-006-01 (taken by the run, it1_gen_b1 (GPT-6 Luna generation batch pass after it1_gen_b0)): The same requests (same cache keys, model and parameters) reach the model through Flex at the same price, so the comparison between layer versions is unaffected; keeping the rule would add about 3 hours to every revision iteration while the GPT-6 Luna batch queue is not processing, and a second batch remains the fallback when Flex is unavailable. The stall limit itself (3 hours) is unchanged.
- D-006-02 (taken by the run, it1_gen_complete (GPT-6 Luna completion pass in Flex)): Flex is answering, but not at 40 concurrent calls: 25 of the first requests of the completion pass returned valid replies before 5 consecutive 'resource unavailable' responses ended the pass, while the batch queue of the same model has not processed a request in about 13 hours (Phase 4 retry batch and it1_gen_b0, both cancelled by the stall rule with 0 requests finished). The same requests (same cache keys, model, parameters and price) reach the model through Flex, so the comparison between layer versions is unaffected; handing them to another batch would most likely add 3 hours to this iteration and to every later one. A request with a provider result is never sent again, and the last batch pass remains the fallback.
- D-006-03 (taken by the run, it2_gen_flex (GPT-6 Luna main Flex pass of iteration 2)): In iteration 1 the main Flex pass switched to the Batch API after 34 replies, and the batch then sat for 3 hours without finishing a request before the stall rule cancelled it; the completion pass of D-006-02 then sent all 389 remaining requests through Flex at 12 concurrent calls in about 14 minutes without a single 'resource unavailable' round. Applying the same pacing to the main pass of iterations 2 and 3 avoids an expected 3-hour wait per iteration while the GPT-6 Luna batch queue is not processing. The requests, cache keys, model, parameters and price are the same, so the comparison between layer versions is unaffected; the Batch API remains the fallback.

## Phase 7

- test block 1: 261 emails and 55 stress emails; 12 configuration-layer runs; final layer v2
- H1-4.1m: non-inferiority not shown (Holm-adjusted p 1.0000; robust)
- H1-5.4m: non-inferiority not shown (Holm-adjusted p 1.0000; robust)
- H1-6L: non-inferiority not shown (Holm-adjusted p 1.0000; robust)
- H2-4.1m: no significant difference (Holm-adjusted p 1.0000; robust)
- H2-5.4m: no significant difference (Holm-adjusted p 1.0000; robust)
- H2-6L: no significant difference (Holm-adjusted p 1.0000; robust)
- H3: no significant difference (Holm-adjusted p 0.8663; robust)
- H4: a worse (Holm-adjusted p 0.0002; judge-dependent)
- H5: no significant interaction (Holm-adjusted p 1.0000; robust)
- H6: no significant difference (Holm-adjusted p 1.0000; robust)
- D-007-01 (taken by the run, unlock): The lock assertion is meant to prove that Phases 1-6 never saw the test set; after Phase 7 the stricter check would fail for a legitimate access. The new check keeps that guarantee (Phase 7 only, after the pre-registration) and keeps every earlier phase verifiable in replay mode. No result changes.
- D-007-02 (taken by the run, reviews): The rollback is the one SQLite performs itself; the recovered cache passed the integrity check with every earlier entry (43,445 rows), and the review batches had already finished, so collecting them again costs nothing, while re-submitting would pay for the same 4,185 reviews twice.

## Phase 8

- overall verdict on the hypothesis: not supported (robust)
- H1-4.1m: not supported (the non-inferiority test fails after the Holm correction)
- H1-5.4m: not supported (the non-inferiority test fails after the Holm correction)
- H1-6L: not supported (the non-inferiority test fails after the Holm correction)
- H2-4.1m: not supported (robust)
- H2-5.4m: not supported (robust)
- H2-6L: not supported (robust)
- H3: not supported (robust)
- H4: opposite (judge-dependent)
- H5: not supported (robust)
- H6: not supported (robust)
- automatic sending (A-6L): thresholds per query type chosen on natural dev emails with the rule of the analysis plan: procedure_policy never, technical never, general_info never
- D-008-01 (taken by the run, cost_model): Under the cost model the correction makes every reply acceptable, so the cost of one acceptable reply is the cost per email; (b) would charge the correction twice and (c) would ignore the review time the plan's cost model exists to include. No H1 verdict depends on the choice: the non-inferiority test fails for every small model.
- D-008-02 (taken by the run, cost_model): The pre-registered assumptions stay byte-identical and the Phase 6 check keeps its full strength; the exchange rate is a documented input, not a pre-registered element, and its value is unchanged.

## Phase 9

- static dashboard: 13 views, 41 Plotly figures, 48 test emails in the case explorer (seed 20261132); demo emails aggressive_tone ST017458, both_acceptable T018030, whole_layer_beats_strong T012668
- report figures: 13 PNGs drawn from the dashboard's view data
- Streamlit smoke test (reported): test_app_smoke passed

## Phase 10

- exploratory analysis: 252 tests with Holm within the family; 20 of 24 older-generation pairs dominated; refined hypothesis supported in this study (exploratory)
- drafts by the utility model: fallbacks used for none
- end-to-end replay: 300 of 300 content hashes reproduced, 0 provider requests
- D-010-01 (taken by the run, replay_run): It keeps what the check is for (a third party verifies every result offline from the package, without keys and without any provider request) and is the verification path the project already uses in every run; it changes no result and no pre-registered element, costs nothing and fits the deadline, while (a) would change the frozen tables of every phase. The README now gives `validate --mode replay` as the verification command; `run-all --mode replay` remains a re-execution, not a verification.

## Phase 11

- addendum: 16 tests with Holm, written before any test generation of the new configurations
- budget rule: secondary configurations not run (projection USD 29.44 against 80% of the USD 30 cap)
- exploratory analysis rebuilt with the generation cost: 342 tests with Holm
- drafts by the utility model: fallbacks used for none
- end-to-end replay: 304 of 304 content hashes reproduced, 0 provider requests
