# Question bank

37 questions an examiner is likely to ask, with a short answer, its numbers and where the slides or the dashboard show it. Exploratory results are labelled as such.

## Motivation

*Why the question matters: documentation given to an AI assistant, cheaper models, company structure.*

**Q1. Why does this question matter for a company?**

Companies increasingly hand their technical documentation to an AI assistant that drafts replies to customer emails. The strongest model is expensive, so a cheaper model plus company structure (question-and-answer entries, guidelines, forms) is attractive if quality holds. The study tests this on the simulated company Quillmere Digital Solutions: can a lower-cost model with a support architecture match a stronger model that only has the technical document? The answer decides whether to spend on model power or on organizing company knowledge.

*Where:* slide 1 (Bigger model or better structure?), slide 3 (Why this project: three reasons), slide 4 (A fictional company that takes the newest model without any architecture); dashboard view: Overview

**Q2. Why not simply use the strongest model everywhere?**

Because reply volume multiplies cost. The stronger model, GPT-6 Sol with the document only, is the reference configuration, and its generation cost per reply is USD 0.0077. The pre-registered hypothesis H1 asked whether a small model with the architecture could match it on flawless replies at a lower cost, and it was not supported. So the strongest model is not automatically wasteful. The real question is what its extra cost buys.

*Where:* slide 3 (Why this project: three reasons), slide 4 (A fictional company that takes the newest model without any architecture), slide 6 (Pre-registered result (unchanged)); dashboard view: Cost vs quality

## Data

*Data and synthetic emails: the dataset, cleaning, tags, situations, stress sets, the simulated company.*

**Q3. What data did you use, and how was it prepared?**

The dataset is the public Customer Support Tickets set of English synthetic helpdesk emails. After filtering and deduplication, 15,726 clean emails remained. Tags were grouped into a taxonomy of 3 tags, plus the situations urgent, other department and aggressive tone. I kept 400 development emails for choosing the endpoint and revising the layer, and 261 natural test emails, plus a stress set, for the confirmatory test.

*Where:* slide 2 (The project: what it does and its key figures), slide 5 (Method: models × knowledge, two measures and an independent judge); dashboard view: Overview

**Q4. Why a simulated company, and what does the structured layer add?**

A real company would raise confidentiality problems and could not be shared for reproduction, so I built Quillmere Digital Solutions. Every configuration with company knowledge receives its technical document whole, 14,742 tokens. The structured response layer (question-and-answer entries, guidelines, forms) adds no facts: its final version has 91 items and 7,468 tokens. It only organizes what the document already says, so any gain comes from structure, not new knowledge.

*Where:* slide 4 (A fictional company that takes the newest model without any architecture), slide 5 (Method: models × knowledge, two measures and an independent judge); dashboard view: Layer evolution

**Q5. What are the stress emails and what do they show?**

They are 55 emails rewritten in an aggressive tone, the only place where that situation appears. F-6L reached 96.4% acceptable replies and 10.9% defect-free replies on this set. Because the set is small, I read it as a check that an aggressive tone does not break the replies, not as a precise estimate of any difference between configurations.

*Where:* slide 2 (The project: what it does and its key figures), slide 5 (Method: models × knowledge, two measures and an independent judge); dashboard view: By query type, situation and tag

## Design

*Design choices: GPT models under test and Claude as judge, automated evaluation in place of manual review, the technical document given to the baseline, the whole layer for four models, reasoning effort per configuration.*

**Q6. Did you compare GPT-6 Luna and GPT-6 Sol at the same reasoning effort?**

No. Reasoning effort was fixed per configuration before the test: minimum for the small models and the default for GPT-6 Sol. In the exploratory token analysis the mean reasoning tokens per reply were 0 for F-6L and 273 for F-6S (exploratory). So any Luna versus Sol contrast mixes model power with reasoning effort. I chose this because it mirrors how each model would be deployed, but it is a limitation: it does not isolate the model.

*Where:* slide 5 (Method: models × knowledge, two measures and an independent judge); dashboard view: Cost vs quality

**Q7. Why did you use an automated reviewer instead of manual human review?**

It is a deviation from the proposal, made so that every reply of every configuration could be judged under one frozen rubric. The reviewer is Claude Sonnet 5.5. It judges facts only against the technical document and never sees the layer, tags or configuration. Deterministic checks add a judge-independent score. Its self-consistency on the test set was a weighted kappa of 0.78, and agreement with the secondary reviewer was 0.72. The price is that it is not a human, so borderline cases may be judged differently.

*Where:* slide 5 (Method: models × knowledge, two measures and an independent judge); dashboard view: Consistency

**Q8. Why was the technical document given to the main baseline?**

Without company knowledge any model fails on company-specific facts, so a baseline without the document would make the architecture look good for trivial reasons. The main baseline therefore receives the whole technical document. D0-6L, GPT-6 Luna without company knowledge, stays as a reference and reaches only 24.5% acceptable replies. This differs from the proposal and makes the test stricter for the architecture.

*Where:* slide 5 (Method: models × knowledge, two measures and an independent judge); dashboard view: Overview

**Q9. Why was routing left out of the four-model comparison?**

The addendum asked a narrow question after the main results: does the whole layer help each model? Routing had already been tested in the main study. There, routing against the whole layer (H4) had the verdict opposite (judge-dependent), with an estimate of −10.7 pp on the primary endpoint. Adding routing would also need a classification call for every model and would enlarge the family of 16 tests. So the routing result comes only from the main study, not from all four models.

*Where:* slide 8 (Finding 2: document vs whole layer for the four models), slide 9 (Finding 3: routing by classification does not pay); dashboard view: Document vs whole layer (four models)

**Q10. Why did the addendum test the whole layer on four models?**

After the main results, the open question was whether the layer's effect depends on the model. The pre-registered addendum was written before any reply of the new configurations was generated. It ran four models with the document only (D) and with the whole layer (F) on the same test emails, in 16 tests with Holm correction. E1 tests the layer's effect on each model, E2 non-inferiority of F-6L to F-6S, E3 F-6L against the other small models, and E4 the model by layer interaction.

*Where:* slide 5 (Method: models × knowledge, two measures and an independent judge), slide 8 (Finding 2: document vs whole layer for the four models); dashboard view: Document vs whole layer (four models)

## Validity

*Validity: judge reliability, ceiling effects, overfitting to development data, statistics, the addendum written after the main results.*

**Q11. How reliable is the automated reviewer?**

The reliability study status is pass. Self-consistency was a weighted kappa of 0.75 on development data and 0.78 on the test set, and agreement with the secondary reviewer was 0.72. On a later set of replies it was lower, 0.67 for self-consistency and 0.42 across reviewers. So absolute rates depend on the judge, which is why the verdict of H4 is labelled judge-dependent and why deterministic checks run alongside.

*Where:* slide 5 (Method: models × knowledge, two measures and an independent judge), slide 9 (Finding 3: routing by classification does not pay); dashboard view: Consistency

**Q12. Could ceiling effects or overfitting to the development data explain the results?**

Acceptable replies sit close to the ceiling for several configurations, which is why defect-free was fixed as the primary endpoint on development data: D-6L reached 90.8% acceptable there, above the rule. The layer was revised on development data only, and the endpoint, test size, hypotheses and tests were fixed before the test set was opened. The residual risk is that development has only 400 emails, and that defect-free is a harsh endpoint with low rates.

*Where:* slide 5 (Method: models × knowledge, two measures and an independent judge), slide 6 (Pre-registered result (unchanged)); dashboard view: Verdicts

**Q13. Do many exploratory comparisons not inflate false positives?**

They would if left uncorrected. The exploratory family has 342 tests, and Holm correction is applied within that family, which controls false positives inside it. But the family was defined after the test results were known, so the choice of comparisons is itself data-driven, and Holm does not repair that. Therefore these results stay exploratory, never change a pre-registered verdict, and only generate a refined hypothesis for a new study.

*Where:* slide 7 (Finding 1: model generation), slide 10 (Recommendation and refined hypothesis); dashboard view: Within-generation comparison (exploratory)

**Q14. The addendum was written after the main results; does that weaken it?**

Yes, partly. It was registered before any reply of the new configurations existed, so its tests and Holm correction over 16 tests are fixed in advance and confirmatory within the addendum. But the questions were chosen knowing the main results, so the addendum is not independent of them. That is why its results are always named as results of the pre-registered addendum and are not folded into the main verdict.

*Where:* slide 6 (Pre-registered result (unchanged)), slide 8 (Finding 2: document vs whole layer for the four models); dashboard view: Document vs whole layer (four models)

## Preregistration

*The pre-registered results, the pre-registered addendum and the exploratory analysis, and how they are kept apart.*

**Q15. Was the within-generation claim your hypothesis from the start?**

No. The pre-registered hypothesis H1 concerned a small model with the architecture against D-6S on defect-free replies, and its overall verdict is not supported (robust). The within-generation idea comes from the exploratory analysis, defined after the test results were known, so it is exploratory and not a confirmed result. It is carried forward as a refined hypothesis for a new pre-registered study: Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower generation cost.

*Where:* slide 6 (Pre-registered result (unchanged)), slide 7 (Finding 1: model generation), slide 10 (Recommendation and refined hypothesis); dashboard view: Within-generation comparison (exploratory)

**Q16. Why is the pre-registered hypothesis not supported?**

H1 required non-inferiority to D-6S on the primary endpoint, defect-free replies, at a margin of −5 pp, with a lower cost per acceptable reply. The estimates were −18.8 pp for A-4.1m, −19.9 pp for A-5.4m and −16.1 pp for A-6L, all far below the margin, and each verdict is not supported (robust). H2, architecture against document only, was also not supported (robust), with an estimate of +0.8 pp for GPT-6 Luna.

*Where:* slide 6 (Pre-registered result (unchanged)); dashboard view: Verdicts

**Q17. How do you keep pre-registered, addendum and exploratory results apart?**

They are three labelled layers. The main test carries the verdict line: Pre-registered verdict: not supported (robust) on the primary endpoint (defect-free replies); H1 is not supported for A-4.1m, A-5.4m, A-6L. The pre-registered addendum is confirmatory within itself and is always named as such. The exploratory analysis was defined after the results, uses Holm correction within its own family, and never changes a verdict. Every statement in the talk carries its label, and the dashboard has separate views for the four-model addendum and for the exploratory within-generation comparison.

*Where:* slide 6 (Pre-registered result (unchanged)), slide 7 (Finding 1: model generation), slide 8 (Finding 2: document vs whole layer for the four models); dashboard view: Verdicts

## Results

*Results: configurations, endpoints, hypotheses H1-H7 and the addendum tests E1-E4.*

**Q18. Is GPT-6 Luna better than GPT-6 Sol?**

Not overall. In the pre-registered addendum, with the whole layer, F-6L is not worse than F-6S at the −5 pp margin on acceptable (usable) replies (−0.8 pp; pre-registered addendum). On flawless replies, non-inferiority of F-6L to F-6S at the −5 pp margin is not shown on defect-free replies (−19.9 pp; pre-registered addendum). So Luna is not shown to be worse on usable replies, which is non-inferiority and not superiority, and it is clearly behind on flawless replies.

*Where:* slide 8 (Finding 2: document vs whole layer for the four models); dashboard view: Document vs whole layer (four models)

**Q19. What does the pre-registered addendum show about the layer's effect on each model?**

Pre-registered addendum (E1): the whole layer gave significantly more acceptable replies for GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna and GPT-6 Sol (+8.0 pp to +13.4 pp), significantly more defect-free replies for GPT-6 Luna and GPT-6 Sol (+11.5 pp to +14.6 pp) and no significant change in defect-free replies for GPT-4.1 mini and GPT-5.4 mini. The gain in usable replies is consistent across models. For flawless replies it is not: for GPT-4.1 mini and GPT-5.4 mini a change that is not significant is not an improvement, so I do not claim one there.

*Where:* slide 8 (Finding 2: document vs whole layer for the four models); dashboard view: Document vs whole layer (four models)

**Q20. Is GPT-6 Sol better with the layer, and is it worth its cost?**

On quality, yes, in the pre-registered addendum: F-6S is better than D-6S on acceptable (usable) replies (+9.2 pp; pre-registered addendum), and F-6S is better than D-6S on defect-free replies (+14.6 pp; pre-registered addendum). On cost, F-6S has a generation cost of USD 0.0115 per reply, which is 27.0 times that of F-6L (pre-registered addendum). Whether that is worth it depends on how much a flawless reply matters to the company; the study does not settle that.

*Where:* slide 8 (Finding 2: document vs whole layer for the four models); dashboard view: Document vs whole layer (four models)

**Q21. Why is the whole layer better than classification with a routed layer?**

In the main test, H4 (routing A-6L against the whole layer F-6L on defect-free replies) gave an estimate of −10.7 pp and the verdict opposite (judge-dependent): the direction was opposite to the hypothesis, but it depends on the judge, so I hold it with caution. A plausible reason, not tested directly, is that classification errors withhold needed guidance. The whole layer of 7,468 tokens is also cheap thanks to caching: 99.6% cached against 46.4% for the routed layer.

*Where:* slide 9 (Finding 3: routing by classification does not pay); dashboard view: Classification

**Q22. Does the layer reduce dependence on model power?**

On the primary endpoint, H5 had the verdict not supported (robust), with an estimate of +0.4 pp. The pre-registered addendum adds: the layer's effect does not differ significantly between the four models on acceptable (usable) replies (pre-registered addendum); and the layer's effect depends on the model on defect-free replies (pre-registered addendum). So for usable replies there is no evidence that the layer's effect depends on the model, while for flawless replies it does, with significant gains for GPT-6 Luna and GPT-6 Sol only.

*Where:* slide 8 (Finding 2: document vs whole layer for the four models); dashboard view: Document vs whole layer (four models)

**Q23. Which errors persist whatever the configuration?**

Two kinds persist on every configuration: wrong handling and imprecise content. Among test runs with company knowledge, wrong handling appears in 42.9% to 87.0% of flagged errors, and imprecise content in 34.9% to 82.0%. They are mostly attributed to generation: the model had the right guidance in the prompt but still erred. That limits what any prompt structure can fix.

*Where:* slide 6 (Pre-registered result (unchanged)), slide 10 (Recommendation and refined hypothesis); dashboard view: Errors

**Q24. Does the model generation matter more than the structure?**

The evidence points that way but is partly exploratory. In the exploratory analysis, 28 older-generation configurations are dominated by a GPT-6 Luna configuration, from 32 pairs compared (exploratory). In the pre-registered addendum, F-6L is better than F-4.1m on acceptable (usable) replies (+21.1 pp; pre-registered addendum), and F-6L is better than F-5.4m on acceptable (usable) replies (+13.0 pp; pre-registered addendum). The generation effect is therefore partly confirmed by the addendum, but the broader claim is exploratory.

*Where:* slide 7 (Finding 1: model generation); dashboard view: Within-generation comparison (exploratory)

## Tokens cost

*Tokens and cost: tokens per reply, reasoning, caching and the generation cost of a configuration.*

**Q25. How many tokens does each reply use, and what decides the cost?**

Input dominates. The mean input per F-6L reply is 22,564 tokens against 325 output tokens and 0 reasoning tokens (exploratory token counts). The prompt carries the document of 14,742 tokens and the layer. The cost is decided by the model's price, the cached share of the input, and output plus reasoning tokens: F-6S averages 273 reasoning tokens (exploratory). Generation cost per reply for F-6L is USD 0.00042.

*Where:* slide 7 (Finding 1: model generation), slide 9 (Finding 3: routing by classification does not pay); dashboard view: Cost vs quality

**Q26. Why do you report only the generation cost?**

Because that is what a configuration costs to run: the API cost of the GPT calls that produce its replies, plus classification for the A configurations, at a common price basis of standard list prices with the measured cached share. Review and correction time and the cost of the Claude evaluation are excluded by design. The evaluation is a research instrument, not part of any configuration. Project spend was USD 19.64 on OpenAI, under the USD 30 cap.

*Where:* slide 5 (Method: models × knowledge, two measures and an independent judge), slide 7 (Finding 1: model generation); dashboard view: Cost vs quality

**Q27. Why does the whole layer stay cheap despite longer prompts?**

Caching. The whole layer is identical in every prompt, so 99.6% of it is served from cache, against 46.4% for the routed sections. F-6L costs USD 0.00042 per reply and USD 0.00044 per acceptable reply. Routing only becomes cheaper above 19,693 layer tokens, which is 2.6 times the final layer. Exploratory: F-6L has a higher generation cost per reply than D-6L (USD +0.00011, 95% CI USD +0.00010 to USD +0.00012; exploratory).

*Where:* slide 9 (Finding 3: routing by classification does not pay); dashboard view: Cost vs quality

**Q28. How much cheaper is a small model with the layer than the stronger model?**

The exploratory analysis reports it as follows. Support in this study, exploratory: F-6L is better than D-6S on acceptable (usable) replies (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; exploratory); F-6L has a lower generation cost per reply than D-6S (USD −0.00730, 95% CI USD −0.00744 to USD −0.00717; exploratory). Both results are exploratory, so they are not a confirmed finding. Reasoning effort also differs between the two configurations, so the contrast does not isolate model power.

*Where:* slide 7 (Finding 1: model generation), slide 10 (Recommendation and refined hypothesis); dashboard view: Within-generation comparison (exploratory)

## Limitations

*Limitations of the study.*

**Q29. What are the main limitations of the study?**

The data are synthetic emails for one simulated company with one technical document. The test has 261 natural emails, so intervals are wide. The reviewer is automated, not human, and its agreement is moderate. Reasoning effort was not matched between Luna and Sol. The addendum was written after the main results. Even the best configuration reaches only 36.0% defect-free replies.

*Where:* slide 5 (Method: models × knowledge, two measures and an independent judge), slide 6 (Pre-registered result (unchanged)), slide 10 (Recommendation and refined hypothesis); dashboard view: Overview

**Q30. Would the findings hold with a real company's documentation?**

I cannot say. The simulated company has a document of 14,742 tokens and a layer that adds no facts. Real documents are messier, longer and sometimes contradictory, and real emails carry attachments and history. The relative ranking of models might survive, but the size of the layer's effect and the routing break-even of 19,693 tokens would need to be re-measured.

*Where:* slide 4 (A fictional company that takes the newest model without any architecture), slide 10 (Recommendation and refined hypothesis); dashboard view: Covered vs not covered

**Q31. Is defect-free too strict an endpoint?**

It is harsh by design: a reply with any error counts as failing, so rates are low. D-6S reaches 21.5%, F-6L 16.1% and F-6S 36.0%. It was fixed as the primary endpoint on development data by a rule, because acceptable rates were already high. The drawback is that it hides how many replies are usable, which is why I always report acceptable replies alongside it.

*Where:* slide 5 (Method: models × knowledge, two measures and an independent judge), slide 6 (Pre-registered result (unchanged)); dashboard view: Verdicts

## Business

*Business use: which configuration a company should run, automatic sending, orchestrator, information control.*

**Q32. Which configuration should a company run?**

The study gives no single winner. For usable replies at low generation cost, F-6L has the most support, but that support is exploratory: F-6L is better than D-6S on acceptable (usable) replies (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; exploratory). If flawless replies matter most, the pre-registered addendum says non-inferiority of F-6L to F-6S at the −5 pp margin is not shown on defect-free replies (−19.9 pp; pre-registered addendum), so F-6S gives more flawless replies at a higher cost. In both cases keep a human in the loop for replies that are not flawless.

*Where:* slide 10 (Recommendation and refined hypothesis); dashboard view: Cost vs quality

**Q33. Can replies be sent automatically?**

Only cautiously. Under an exploratory rule on acceptable replies with A-6L, 55.1% of technical test emails would be sent automatically, and 98.8% of those were acceptable (exploratory). Acceptable means usable, not flawless, so some errors still go out. The rule was defined after the results, so it needs validating in a new study and monitoring in production.

*Where:* slide 10 (Recommendation and refined hypothesis); dashboard view: Automatic sending

**Q34. Is an orchestrator with classification worth building, and what about information control?**

Not for cost or quality here: routing had the verdict opposite (judge-dependent) in the main study. It could still matter for information control, because a routed layer shows the model only the relevant sections, while the whole layer of 7,468 tokens reaches every reply. Routing becomes cheaper only above 19,693 layer tokens, 2.6 times the final layer. Confidentiality needs were not tested.

*Where:* slide 9 (Finding 3: routing by classification does not pay), slide 10 (Recommendation and refined hypothesis); dashboard view: Classification

**Q35. What does the shutdown of GPT-4.1 mini mean for the results?**

GPT-4.1 mini is scheduled to shut down on 14 January 2027, so its configurations are a record of an older generation, not a production option. This fits the generation finding: in the pre-registered addendum, F-6L is better than F-4.1m on acceptable (usable) replies (+21.1 pp; pre-registered addendum). The practical lesson is to plan model migrations and re-run the evaluation on each new model before switching.

*Where:* slide 7 (Finding 1: model generation), slide 10 (Recommendation and refined hypothesis); dashboard view: Within-generation comparison (exploratory)

## Future

*Future work, including the new pre-registered study.*

**Q36. What will the new pre-registered study test?**

It will test the refined hypothesis, which comes from the exploratory analysis and is not yet confirmed: Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower generation cost. Endpoints, margin, test size and analysis will be fixed before any reply is generated, so the claim is confirmatory this time, with its verdict independent of the earlier results.

*Where:* slide 10 (Recommendation and refined hypothesis); dashboard view: Within-generation comparison (exploratory)

**Q37. What would you change in a next study?**

I would match reasoning effort between the models compared, add a sample of human review next to the automated reviewer, and use real company documentation. I would also test routing again with a layer well above the break-even of 19,693 tokens, and report usable and flawless replies together, since the gap between the two endpoints drives most of the story.

*Where:* slide 10 (Recommendation and refined hypothesis); dashboard view: Overview

