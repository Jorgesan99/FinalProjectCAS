# CAS Final Project — Methodological Review of the Project Plan

**Reviewed:** Final Project Proposal (`CAS Project Jorge de Santiago.pdf`) and action plan v2.3 (`action-plan.md`, `action-plan-phases.md`)
**Date:** 2026-11-24
**Question:** Is the analysis correct, can it give promising results, and will those results actually answer the hypothesis?

> **Status (2026-11-24): addressed in action plan v2.4.**
> - **C1 and C4** are resolved by the author's redesign rather than by the fixes proposed below. A technical document is given to every configuration, so the document-only baseline already gives the strong model the company's knowledge (F-6S is no longer needed). The structured response layer is the component under test. The reviewer never sees the layer and judges every layer version against the same document, so H3 is no longer by construction.
> - **Adopted:** C2 (consistency as H6); C3 (reviewer independent of the layer, deterministic fact checks, optional human calibration sample, honest reframing); I1 (cost model with review time, common price basis, reasoning effort per configuration, fixed costs, break-even layer size); I3 (query types, mixed model, mutually exclusive value classes); I4 (non-inferiority margin of −5 pp); I5 (automatic sending per query type with a combined signal); I6 (reviewer gets the whole document, no reference answer, no gold tags); I7 (dev-B of 200 and a bootstrap stopping rule); I8 (same output schema, with `items_applied` only as part of the architecture).
> - **Sample size:** at the author's request, a 30% test hold-out in nested blocks and an expansion ladder (≥ 25 up to ≥ 100 emails per tag).
> - **Not adopted:** queue accuracy as a reference label; the minimum viable experiment is reflected only in the order in which expansion items and the Streamlit app are dropped.

---

## 1. Verdict

- **The idea is sound and relevant.** Comparing complete system configurations rather than models is the right framing, and the business question (can structure replace model power?) is current and useful.
- **The control machinery is strong**, stronger than most CAS projects: independent dev and test sets, a locked test set, a pre-registered analysis, paired statistics, a reviewer reliability study and rule-level error attribution.
- **As designed, however, the central comparison does not test the hypothesis.** The direct configurations are scored against company rules they are never shown, so the architecture wins by construction, whatever the model. The results will look promising, but they will mostly measure "having the information vs not having it", not "architecture vs model power". An examiner is likely to notice.
- **Two parts of the hypothesis are not measured:** consistency, and human review (replaced by an automated reviewer that is also part of the treatment).
- **Several secondary analyses are underpowered** as specified: per-tag value classes, tag combinations, automatic sending and the revision stopping rule.
- **All of this is fixable within the timeline and budget**, mostly by changing configurations, prompts and metrics, not infrastructure. With the changes in §8 the project gives an informative answer whichever way the results go, which is what makes a result credible.

---

## 2. What is already solid

- System-level comparison on the same emails (paired design).
- Leakage controls: 20% test pool held out before the taxonomy is built; dev-A / dev-B; test lock with an access log; generality tests on new rules.
- Pre-registered hypotheses H1–H5 with Holm correction and bootstrap confidence intervals.
- Generator (GPT) and judge (Claude) from different model families: no self-preference.
- The perturbation test gives model-independent ground truth for the judge's defect detection.
- Stable rule IDs and error attribution (classification / knowledge / generation): a direct answer to "where persistent errors occur".
- Cost per acceptable response as the quality–cost metric.
- Replay mode: every reported number can be re-derived.

---

## 3. Critical issues (they decide whether the hypothesis is really tested)

### C1. The direct baseline cannot succeed, so H1 and H2 are true by construction

**What happens**
- The company is fictional. Its policies (deadlines, channels, amounts, escalation rules) exist only in the knowledge document.
- D configurations never see it but are reviewed against it (rule accuracy, critical violations). Any concrete company detail they give is, by definition, invented (`hallucination` / `wrong_policy`).
- `acceptable` requires no critical violation and no hallucination. A D response can therefore only be vague (incomplete) or specific (invented). Expect D acceptable rates near the floor for every model, including GPT-6 Sol.

**Consequences**
- **H2 (A vs D)** will show a large effect, but it measures the value of the information, which nobody disputes.
- **H1 (A-small vs D-6S)** compares a small model *with* the information to a large model *without* it. A win says nothing about whether architecture can replace model power: no model, however strong, can know a fictional policy.
- **H5 (generation effect vs architecture effect)** is distorted: the floor effect in D hides real differences between GPT generations.
- Cost per acceptable response for D tends to infinity when acceptable ≈ 0, so the cost comparison loses meaning.

**Fixes**
1. **Add F-6S**: GPT-6 Sol with the whole final knowledge document in the prompt and no classification step. This is what a company would do without an architecture: give its policy document to a strong model. **A-small vs F-6S, at equal knowledge, is the real test of the hypothesis.** Fund it by dropping the optional A-6S (and A-5.4m if needed).
2. **Make the direct baseline fair.** Same output schema as the other configurations, plus an explicit instruction not to state company-specific policies, deadlines or contact details it has not been given, and to say that the team will confirm them instead. A strong, well-prompted baseline is what makes a win credible.
3. **Split the scoring into two layers** and report both:
   - *Knowledge-independent quality:* every request addressed, correct general guidance, safety, no fabricated specifics, tone and structure. Applies to every configuration.
   - *Policy compliance:* the rule-based score, meaningful only where knowledge was provided.
   - Two flags: `acceptable_general` and `acceptable_policy`. H5 uses the first; H1–H4 report both.

### C2. "Consistency" is in the hypothesis but is not measured

The hypothesis claims "more consistent responses". The plan measures the reviewer's consistency, not the system's.

**Fix** (cheap, and fair to D because it penalises contradictions, not missing knowledge):
- **Run-to-run consistency:** 50 test emails × 2 extra generations for the main configurations. Measure the standard deviation of `overall`, agreement on `acceptable`, and agreement of the key facts stated (deadlines, amounts, channels, escalation yes/no).
- **Cross-email consistency:** per tag, extract the policy facts stated across all responses (utility model or regex) and count the distinct values per fact type. A model that tells one customer "5 days" and another "14 days" shows exactly the inconsistency the hypothesis is about.
- Add it to the pre-registered analysis as **H6**.

### C3. Human review was removed, and the reviewer is both the instrument and part of the treatment

- The hypothesis names human review as a component of the architecture. In the plan, the human is replaced by an LLM reviewer, and the same reviewer's feedback drives the knowledge revision loop.
- The loop therefore optimises the knowledge for this judge: Claude drafts the rules, Claude revises them and Claude scores compliance with them. dev-B protects against overfitting to the emails, not against overfitting to the judge. Part of any H3 gain may be the judge agreeing with itself.
- The perturbation test shows that gross injected defects are detected. It does not show that the judge ranks natural, mostly good responses as a person would, and that is where the differences between configurations will be.

**Fixes**
1. **Reformulate honestly:** "human review" becomes "a review-and-revision loop, automated in this prototype", and the report says that it simulates the human role.
2. **Human calibration sample** (strongly recommended, about 1.5 hours): the author rates 60 responses, stratified by configuration and blind to it, with the same rubric. Report weighted kappa and agreement on `acceptable` with the LLM reviewer. It is the only manual task proposed, and it answers the first question an examiner will ask: how do you know the judge is right? If it is impossible, state the limitation explicitly.
3. **Promote the deterministic rule checks** (regex rules, ≥ 30% of the rules) to a headline, judge-independent metric, and report H3 with them as well.
4. **Model human review in the business analysis** (see I1): the share of emails that still need a person, and what that costs.

### C4. H3 (final vs v1 knowledge) is partly measured by construction

- On test, every configuration is reviewed against the final knowledge, so responses generated with v1 are penalised for not following rules that were only added later.
- Most revisions add rules, so a gain appears even if the model behaves identically.

**Fix:** thanks to the stable rule IDs, report H3 on three measures that do not favour the newer version:
- rule accuracy on the rules active in both v1 and the final version;
- the knowledge-independent quality layer (C1);
- the deterministic checks.

Keep the full-rule result too, labelled "compliance with the current policy".

---

## 4. Important issues

### I1. The cost measure misses the cost that matters

- API cost per email will be somewhere between a fraction of a cent and a few cents. A person reviewing or correcting a draft costs in the order of a franc or more per email. Comparing token costs alone turns the "quality–cost balance" into a comparison of rounding errors.
- **Add a simple cost model**, with the assumptions as parameters and a sensitivity analysis:
  `cost per email = API cost + (1 − auto-send share) × review time × hourly rate + (1 − acceptable rate) × correction time × hourly rate`.
  This links the human-review part of the hypothesis to cost and makes the result meaningful for a business.
- **Common price basis:** Flex applies to some models and Batch to others, and caching discounts differ. Compare configurations at the same nominal tier (e.g. standard list price, with and without caching) and report actual spend separately.
- **Reasoning effort is part of the configuration.** Running GPT-6 Sol at minimum reasoning effort under-represents "model power". Fix the effort explicitly per configuration and, if the budget allows, also run the strong-model configuration at its default effort.
- **Fixed vs variable cost:** building and revising the knowledge, and the evaluation itself, are fixed costs. Report them separately, amortised per 1,000 emails.

### I2. A vs F (H4): at this knowledge size, routing probably does not save cost

- The knowledge document is capped at 6,000 tokens. In F the whole document is a static prefix, which prompt caching bills at a fraction of the price. In A the routed sections change from email to email (uncached), and A adds a classification call.
- F may therefore be as cheap as A or cheaper, and better in quality (no routing errors). That is a legitimate finding, but it contradicts the project's narrative unless it is anticipated.
- **Recommendations**
  - Check whether caching discounts apply in the Flex/Batch modes used, and measure the actual cached-token share in the pilot.
  - Compute the **break-even knowledge size** at which routing starts to pay off, from measured prices and classification cost (no extra runs). Real company knowledge bases are much larger than 6,000 tokens.
  - Optional extension: an A/F pair with an enlarged knowledge base (e.g. 40–60k tokens with realistic additional sections).
  - Justify classification by what it enables beyond prompt building: analytics by tag in the dashboard, routing to departments and automatic-sending decisions.

### I3. Per-tag and combination analyses are underpowered

- With at least 15 test emails per tag, the 95% CI of a per-tag rate is about ±25 pp. The "benefits" class (≥ 10 pp with a CI that excludes 0) will rarely be reached, and most tags will fall into "limited" by default. Tag combinations with n ≥ 10 are noisier still.
- The class rules overlap ("limited" = 0–10 pp; "not worth its cost" = < 5 pp with higher cost) and do not cover negative effects.
- **Recommendations**
  - **Pre-define two or three query types by knowledge dependence**, from the taxonomy definitions and before the test set is opened: *policy-dependent* (billing, returns, service levels, account procedures), *technical troubleshooting* and *general information*. Pre-register a sharp prediction: the architecture effect is largest for policy-dependent queries, and the model-power effect is largest for technical ones. This gives a falsifiable answer to the objective "identify types of queries where the architecture adds value".
  - Test it with a mixed-effects logistic regression (`acceptable ~ configuration × query_type + (1 | ticket)`); keep per-tag results as exploratory.
  - Make the value classes mutually exclusive and add "harmful" (CI entirely below 0).

### I4. H1 needs a non-inferiority margin

- "Difference ≥ 0 within CI" is ambiguous, and not finding a difference does not prove equivalence.
- Pre-register a non-inferiority margin, e.g. −5 pp on `acceptable`. With 400 paired emails and about 20% discordant pairs, the 95% CI of the difference is about ±4.5 pp, so a 5-pp margin is testable; with 30% discordance it becomes borderline (about ±5.5 pp). Re-check with the pilot's discordance.

### I5. Automatic sending will probably give near-zero coverage

- "Wilson lower bound of the acceptable rate ≥ 90% per tag on dev" needs at least 35 acceptable responses out of 35 above the threshold within a tag (about 55 with one failure). Most tags will have fewer dev emails than that, so coverage will be close to 0.
- The gating signal is classification confidence, which says how sure the model is about the topic, not whether the answer is right.
- **Recommendations:** one global threshold (or one per query type) instead of one per tag; a larger calibration set (dev runs on GPT-6 Luna are cheap); and a combined signal: classification confidence + `needs_escalation = false` + all deterministic checks passed.

### I6. Reviewer grounding

- The reviewer receives the sections of the **gold** tags. Gold labels come from noisy synthetic tags, and when they are wrong a correct response is judged against the wrong rules. As the document is ≤ 6,000 tokens, give the reviewer the **whole** knowledge document and ask it to name the applicable rules (logged, so this can be analysed too).
- The reviewer also sees the dataset's reference answer. Those answers do not follow the company's knowledge (different channels and procedures), which can pull the judge against compliant responses. Drop it, or replace it with a list of the customer's requests extracted from the email in a separate step.

### I7. The revision stopping rule acts on noise

- dev-A gains are in-sample (revisions are derived from dev-A), so the "+3 pp on dev-A" condition will almost always pass. The real filter is "not more than 1 pp worse on dev-B", but with 100 emails the CI of a dev-B difference is about ±9 pp.
- Increase dev-B to 200 (GPT-6 Luna dev runs are cheap), base the decision on the dev-B difference and its CI, and include the knowledge-independent layer and the deterministic checks in the decision.

### I8. Prompt asymmetry

- A and F return `rules_applied`, `needs_escalation` and `info_requested`; D returns only the response. Being asked to think about escalation and missing information can improve a response regardless of knowledge. Use the same output schema everywhere, so the only difference between D and A/F is the knowledge.

---

## 5. Minor points

- The knowledge is revised on GPT-6 Luna only, so the gains may transfer less to GPT-4.1 mini and GPT-5.4 mini. Report this as a transfer test, not only as a limitation.
- The cross-judge (Opus vs Haiku or Sonnet) is same-family, so agreement will be optimistic. The human sample (C3) is the real external check.
- The classification sanity floor (micro F1 ≥ 0.40) is low. Also report accuracy on `queue`, a cleaner single label in the dataset, as a reference.
- Synthetic emails may be more uniform and easier than real ones; external validity is already listed as a limitation.
- **Scope risk:** 11 phases, quality gates, replay mode, an automatically built memoria, a Streamlit app and a static HTML dashboard, in five weeks. Define a minimum viable experiment that answers the hypothesis on its own (D-6L, A-6L, F-6L, D-6S, F-6S, plus the GPT-4.1 mini pair, which must run before 14 Jan 2027) and treat everything else as extensions to drop first. The static HTML dashboard alone satisfies the proposal's "simple interface".

---

## 6. Expected results

| Hypothesis | As designed | With the changes |
|---|---|---|
| H1 small model + architecture vs strong model | Almost certainly "supported", but uninformative: D-6S has no knowledge | Genuinely open. F-6S is likely a few points better; the question is whether the gap stays within the margin, and which option wins once review cost is included |
| H2 A vs D per model | Large effect, by construction | Large effect on policy compliance, small on general quality: a clean decomposition of the value of knowledge |
| H3 final vs v1 knowledge | Positive, partly by construction and judge-fitting | Probably a modest gain of a few points; may not reach significance with 400 emails |
| H4 routed vs full knowledge | F probably ≥ A in quality, at similar or lower cost | Same, plus the break-even knowledge size: an expected finding instead of a surprise |
| H5 generation vs architecture | Hidden by the floor effect in D | Generation effect visible on general quality; architecture effect dominant on policy-dependent queries |
| H6 consistency (new) | Not measured | Likely the clearest win for the architecture, and fair to every configuration |
| Automatic sending | Coverage close to 0 | Moderate coverage with a pooled threshold and a combined signal |

The changes make some results less spectacular, but they turn them into evidence. A project that shows where the architecture helps and where a strong model is still better is a stronger final project than one that wins every comparison by design.

---

## 7. Proposed reformulation of the hypothesis

> In customer support, where correct answers depend on company-specific knowledge, a low-cost model inside a structured architecture (multi-label classification, organised knowledge and an error-driven review loop) gives responses that are (a) non-inferior in acceptable-response rate, within a pre-set margin, to a frontier model that receives the same knowledge without that structure, (b) more consistent across repeated and similar queries, and (c) cheaper per acceptable response once review effort is costed. The benefit is expected to be largest for policy-dependent queries and smallest for generic technical ones.

Mapping: (a) → H1 with F-6S; (b) → H6; (c) → cost model (I1); the last sentence → the query-type interaction (I3). H2–H5 remain as secondary analyses.

---

## 8. Prioritised changes

| # | Change | Effect on validity | Effort / cost |
|---|---|---|---|
| 1 | Add F-6S; drop A-6S (and A-5.4m if needed) | Makes H1 a real test | One Sol configuration on test, priced by the pilot |
| 2 | Fair direct prompt and the same output schema for all configurations | Removes the straw-man criticism | Prompt change only |
| 3 | Two-layer scoring and two acceptability flags | Fixes H2, H5 and cost per acceptable response | Rubric change, no extra calls |
| 4 | Consistency measures (H6) | Tests a claim of the hypothesis | About 500 extra generations, mostly cheap |
| 5 | H3 on shared rules and deterministic checks | Removes the by-construction gain | Analysis only |
| 6 | Human calibration sample (60 responses) | Validates the judge against a person | About 1.5 h of the author's time (optional) |
| 7 | Cost model with review time; common price basis; reasoning effort per configuration | Makes the quality–cost claim meaningful | Analysis only |
| 8 | Query types with a mixed model; non-inferiority margin; exclusive value classes | Gives the query-type objective a testable answer | Analysis only |
| 9 | Reviewer gets the whole knowledge document, no reference answer | Removes noise from gold tags and reference answers | Prompt change; slightly more input tokens (cached) |
| 10 | dev-B of 200; pooled auto-send threshold with a combined signal | Makes the revision loop and auto-send analysis informative | Cheap GPT-6 Luna runs |

Changes 1–5 are the minimum for the results to answer the hypothesis. All of them fit into a plan v2.4 before the Phase 0 code is written, because they change configurations, prompts and analysis, not the infrastructure.
