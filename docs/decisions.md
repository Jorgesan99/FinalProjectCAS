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
