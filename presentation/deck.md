# Generative AI Architecture for Classifying and Responding to Business Emails

Final presentation · CAS in Artificial Intelligence (Lugano) · Jorge de Santiago

## Slide 1. Problem and question

- Companies often give an AI assistant their technical documentation and let it answer customer emails.
- Question: can company structure (classification of the email, a structured response layer, automated review) let a cheaper model replace a stronger one?
- Prototype: 261 natural test emails of a public support dataset, a simulated company, GPT models under test and an automated Claude reviewer.

**Speaker notes.** Many companies give an AI assistant their technical documentation and let it answer customer emails. My question was whether adding company structure could let a cheaper model replace a stronger one. By structure I mean classifying the email, a structured response layer, and an automated review of the replies. To test this I built a prototype. It uses 261 natural test emails from a public support dataset, a simulated company, several GPT models under test, and an automated Claude reviewer. The stronger model is the benchmark, and the cheaper model has to match it. I will first give you the answer and say clearly what kind of evidence it rests on. Then I will go back through the data, the method, the pre-registered test and the findings.

## Slide 2. The answer *(exploratory analysis)*

- Main message (exploratory analysis): Model generation matters more than any structure added to the prompt; within the same generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost.
- Usable replies: F-6L 96.6%, D-6S 88.1%; F-6L is better than D-6S on acceptable (usable) replies (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; exploratory).
- Total cost per email: F-6L CHF 0.949, D-6S CHF 1.236; F-6L has a lower total cost per email than D-6S (CHF −0.287, 95% CI CHF −0.428 to CHF −0.147; exploratory).
- Usable replies: D-6L 88.5%, A-4.1m with the architecture 76.6%; D-6L is better than A-4.1m (v2) on acceptable (usable) replies (+11.9 pp, 95% CI +5.7 pp to +18.0 pp; exploratory).
- Pre-registered verdict: not supported (robust) on the primary endpoint (defect-free replies); H1 is not supported for A-4.1m, A-5.4m, A-6L.

**Speaker notes.** Let me give the answer, and be precise about its status. The main message comes from an exploratory analysis of the same test results. I defined that analysis after the confirmatory analysis, so it suggests and does not confirm. The pre-registered verdict is shown unchanged on the slide: it is not supported. Now the message itself: Model generation matters more than any structure added to the prompt; within the same generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost. On usable replies, F-6L reaches 96.6% and D-6S reaches 88.1%; F-6L is better than D-6S on acceptable (usable) replies (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; exploratory). On total cost per email, F-6L is at CHF 0.949 and D-6S at CHF 1.236; F-6L has a lower total cost per email than D-6S (CHF −0.287, 95% CI CHF −0.428 to CHF −0.147; exploratory). Across generations, D-6L is better than A-4.1m (v2) on acceptable (usable) replies (+11.9 pp, 95% CI +5.7 pp to +18.0 pp; exploratory).

## Slide 3. Data and the simulated company

- Customer Support Tickets dataset (CC BY-NC 4.0): 15,726 clean English emails, 3 tags, situations urgent, other department and aggressive tone (stress rewrites).
- Simulated company Quillmere Digital Solutions: a technical document of 14,742 tokens, frozen and identical for every configuration.
- Structured response layer (final version v2): 91 items, 7,468 tokens of question-and-answer entries, guidelines and forms; it adds no facts.
- Development set of 400 emails for every rule and revision; a locked test set opened once.

**Speaker notes.** The data come from the public Customer Support Tickets dataset, licensed for non-commercial use. After filtering and deduplication I had 15,726 clean English emails, grouped under 3 tags. I also marked three situations: urgent, other department, and aggressive tone. The aggressive tone exists only in rewritten stress emails. The simulated company is Quillmere Digital Solutions. Its technical document has 14,742 tokens and is frozen, identical for every configuration. On top of it sits a structured response layer, final version v2, with 91 items and 7,468 tokens. It holds question-and-answer entries, guidelines and forms, and it adds no new facts. I used a development set of 400 emails for every rule and every revision. The test set was locked and opened once.

## Slide 4. System and configurations

- Model generations and tiers: GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna (lower cost) and GPT-6 Sol (stronger, more expensive).
- Reasoning effort fixed before the test: minimum for the small models (GPT-4.1 mini at temperature 0), default for GPT-6 Sol.
- D: technical document only. F: document and the whole structured layer. A: classification of topics and situations, then the document and the routed layer sections.
- D0-6L: no company knowledge (the proposal's direct configuration, as a reference).

![System and configurations](../report/figures/architecture_system.png)

**Speaker notes.** Here are the models and the configurations. There are three lower-cost models: GPT-4.1 mini, GPT-5.4 mini and GPT-6 Luna. The stronger and more expensive one is GPT-6 Sol. I fixed the reasoning effort for each configuration before the test: minimum for the small models, with GPT-4.1 mini at temperature zero, and default for GPT-6 Sol. There are three ways to build the prompt. In D, the model gets only the technical document. In F, it gets the document and the whole structured layer. In A, the email is first classified by topic and situation, and the model then gets the document and only the routed layer sections. Finally, D0-6L has no company knowledge at all. It is the proposal's original direct configuration, kept as a reference.

## Slide 5. Evaluation

- Automated reviewer Claude Sonnet 5.5: frozen rubric, facts judged only against the technical document; it never sees the layer, the tags or the configuration (status pass).
- Reliability: self-consistency kappa 0.75 on development data and 0.78 on test; agreement with Claude Opus 5.5 kappa 0.72.
- Endpoints: acceptable (a usable reply), defect-free (a flawless reply), quality index; judge-independent score from deterministic checks.

**Speaker notes.** Every reply was judged by an automated reviewer, Claude Sonnet 5.5. It is a program with a frozen rubric. It judges facts only against the technical document, and it never sees the layer, the tags or the configuration. Its status in the reliability study is pass. Self-consistency, measured by weighted kappa, is 0.75 on development data and 0.78 on the test set. Agreement with a second reviewer, Claude Opus 5.5, is 0.72. I used several endpoints. Acceptable means a usable reply. Defect-free means a flawless reply with no error at all. There is also a quality index. Finally, a judge-independent score comes from deterministic checks, so I do not rely on the reviewer alone.

## Slide 6. Pre-registered test

- Pre-registered hypothesis H1: a small model with the architecture is non-inferior to D-6S (margin −5 pp) at a lower cost per acceptable reply.
- Primary endpoint chosen by rule on development data: defect-free replies.
- Pre-registered verdict: not supported (robust) on the primary endpoint (defect-free replies); H1 is not supported for A-4.1m, A-5.4m, A-6L.
- Where the gap lies, flawless replies: D-6S 21.5%; A-6L 5.4%, A-4.1m 2.7%, A-5.4m 1.5%.

![Pre-registered test](../report/figures/phase09_verdicts.png)

**Speaker notes.** This slide is the confirmatory part. Hypothesis H1 said that a small model with the architecture is non-inferior to D-6S, with a margin of −5 pp, at a lower cost per acceptable reply. The primary endpoint was chosen by a rule on development data, and it is defect-free replies. The result is stated plainly: Pre-registered verdict: not supported (robust) on the primary endpoint (defect-free replies); H1 is not supported for A-4.1m, A-5.4m, A-6L. The estimates on the primary endpoint were −18.8 pp for A-4.1m, −19.9 pp for A-5.4m and −16.1 pp for A-6L. Non-inferiority was not shown, so H1 fails. The gap lies in flawless replies. D-6S reaches 21.5%, while A-6L reaches 5.4%, A-4.1m 2.7% and A-5.4m 1.5%. This verdict stands as registered.

## Slide 7. Finding 1: model generation matters more than structure *(exploratory analysis)*

- Exploratory analysis: 20 of the 24 pairs of an older-generation configuration and a GPT-6 Luna configuration are dominated (better on no endpoint, higher total cost).
- D-6L is better than A-4.1m (v2) on acceptable (usable) replies (+11.9 pp, 95% CI +5.7 pp to +18.0 pp; exploratory).
- D-6L is better than A-5.4m (v2) on acceptable (usable) replies (+15.7 pp, 95% CI +9.6 pp to +21.8 pp; exploratory).

![Finding 1: model generation matters more than structure](../report/figures/p10_generation.png)

**Speaker notes.** Now the exploratory findings, defined after the test results were known. The first is that model generation matters more than structure added to the prompt. Of the 24 pairs of an older-generation configuration and a GPT-6 Luna configuration, 20 are dominated. That means the older one is better on no endpoint and has a higher total cost. This is exploratory. To make it concrete, on usable replies: D-6L is better than A-4.1m (v2) on acceptable (usable) replies (+11.9 pp, 95% CI +5.7 pp to +18.0 pp; exploratory). And for the other older small model: D-6L is better than A-5.4m (v2) on acceptable (usable) replies (+15.7 pp, 95% CI +9.6 pp to +21.8 pp; exploratory). So the architecture did not rescue the older generations.

## Slide 8. Finding 2: within GPT-6, the lower-cost model with the whole layer *(exploratory analysis)*

- Exploratory analysis within the GPT-6 generation:
- F-6L is better than D-6S on acceptable (usable) replies (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; exploratory).
- F-6L is not significantly different from D-6S, non-inferiority not shown on defect-free replies (−5.4 pp, 95% CI −11.9 pp to +1.1 pp; exploratory).
- Gap closure on flawless replies: F-6L closes 0.68 of the D-6L to D-6S gap (exploratory).

![Finding 2: within GPT-6, the lower-cost model with the whole layer](../report/figures/p10_within_gpt6.png)

**Speaker notes.** The second finding is also exploratory. I look within the GPT-6 generation only, so the comparison is fair on generation. Here is what the analysis says about the lower-cost model with the whole layer against the stronger model. On usable replies: F-6L is better than D-6S on acceptable (usable) replies (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; exploratory). On flawless replies: F-6L is not significantly different from D-6S, non-inferiority not shown on defect-free replies (−5.4 pp, 95% CI −11.9 pp to +1.1 pp; exploratory). I will not read more into that second line than it says. I can also express it as gap closure. On flawless replies, F-6L closes 0.68 of the gap between D-6L and D-6S. Again, this is exploratory, and a new pre-registered study must test it.

## Slide 9. Finding 3: tokens and cost *(exploratory analysis)*

- Exploratory analysis: every reply reads about 15,079 input tokens (the technical document), mostly cached.
- Output tokens: D-6L 285, D-6S 423, of which 171 reasoning tokens on average (at most 457).
- API cost per reply: D-6L USD 0.00015, F-6L USD 0.00020, D-6S USD 0.00417.
- Review and correction time dominate the total: F-6L CHF 0.949 vs D-6S CHF 1.236 per email; F-6L has a lower total cost per email than D-6S (CHF −0.287, 95% CI CHF −0.428 to CHF −0.147; exploratory).

![Finding 3: tokens and cost](../report/figures/p10_tokens.png)

**Speaker notes.** The third finding is about tokens and cost, and it is exploratory too. Every reply reads about 15,079 input tokens, which is essentially the technical document, mostly cached. For output, D-6L writes 285 tokens and D-6S writes 423. For D-6S, 171 of them are reasoning tokens on average, and at most 457. The API cost per reply is USD 0.00015 for D-6L, USD 0.00020 for F-6L and USD 0.00417 for D-6S. These amounts are tiny. Review and correction time dominate the total. F-6L is at CHF 0.949 per email and D-6S at CHF 1.236; F-6L has a lower total cost per email than D-6S (CHF −0.287, 95% CI CHF −0.428 to CHF −0.147; exploratory).

## Slide 10. Finding 4: routing by classification does not pay at this layer size

- H4: routing (A-6L) against the whole layer (F-6L), opposite (judge-dependent): −10.7 pp on flawless replies.
- Break-even: routing would become cheaper only above about 19,693 layer tokens at the common cached share; with the measured caching it never does.
- Layer revision (H3): not supported (robust). Consistency (H6): not supported (robust).

**Speaker notes.** The fourth finding is that routing by classification does not pay at this layer size. Hypothesis H4 compared routing, A-6L, with the whole layer, F-6L. The pre-registered verdict is opposite (judge-dependent), with an estimate of −10.7 pp on flawless replies. Opposite means the effect went against routing, and it depended on the judge. On cost, routing would become cheaper only above about 19,693 layer tokens, at the common cached share. That is 2.6 times the final layer. With the measured caching, the whole layer is cached at 99.6% against 46.4% for the routed sections, so it never gets there. For the layer revision, H3, the verdict is not supported (robust). For consistency, H6, it is not supported (robust).

## Slide 11. Limitations

- The exploratory analysis was defined after the test results were known: it suggests, it does not confirm.
- Reasoning effort is not matched between GPT-6 Luna (minimum) and GPT-6 Sol (default).
- Synthetic data and a simulated company; an automated reviewer without a human calibration sample.
- One test run; GPT-4.1 mini shuts down on 14 January 2027.

**Speaker notes.** Here are the limitations. First, the exploratory analysis was defined after I knew the test results. It suggests and does not confirm, and it never changes a pre-registered verdict. Second, reasoning effort is not matched between GPT-6 Luna, at minimum, and GPT-6 Sol, at default. I fixed these settings before the test, but any comparison between the two carries this caveat. Third, the data are synthetic and the company is simulated, and the reviewer is automated. It has no human calibration sample, even though its agreement figures are good. Fourth, there is one test run only. Last, GPT-4.1 mini shuts down on 14 January 2027, which limits that configuration's practical relevance.

## Slide 12. Business implications

- Run the lower-cost model with the whole structured layer: F-6L has the lowest total cost per email under the cost model (CHF 0.949).
- Automatic sending: none under the pre-registered rule; in the exploratory variant, 55.1% of the technical emails would be sent, 98.8% of them acceptable (exploratory).
- Next steps: an orchestrator over several knowledge sources, and information control based on the sender.

![Business implications](../report/figures/architecture_orchestrator.png)

**Speaker notes.** What does this mean for a business? The suggestion, from exploratory evidence, is to run the lower-cost model with the whole structured layer. F-6L has the lowest total cost per email under my cost model, at CHF 0.949. This holds only under the assumptions of that model. On automatic sending, the answer under the pre-registered rule is none. In an exploratory variant, 55.1% of the technical emails would be sent automatically, and 98.8% of them are acceptable. I stress that this is exploratory and based on synthetic data. Replies should still be reviewed by people. The next steps are an orchestrator over several knowledge sources, and information control based on the sender.

## Slide 13. Conclusion and refined hypothesis

- Pre-registered verdict: not supported (robust) on the primary endpoint (defect-free replies); H1 is not supported for A-4.1m, A-5.4m, A-6L.
- Main message, from the exploratory analysis: Model generation matters more than any structure added to the prompt; within the same generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost.
- Refined hypothesis, for confirmation in a new pre-registered study: Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost.
- Support in this study, exploratory: F-6L is better than D-6S on acceptable (usable) replies (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; exploratory); F-6L has a lower total cost per email than D-6S (CHF −0.287, 95% CI CHF −0.428 to CHF −0.147; exploratory).

**Speaker notes.** To conclude, I separate what is confirmed from what is suggested. The pre-registered verdict is shown unchanged: Pre-registered verdict: not supported (robust) on the primary endpoint (defect-free replies); H1 is not supported for A-4.1m, A-5.4m, A-6L. The main message comes from an exploratory analysis of the same test results, defined after the confirmatory analysis, so it is a suggestion. It reads: Model generation matters more than any structure added to the prompt; within the same generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost. That leads to a refined hypothesis, to be confirmed in a new pre-registered study: Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost. The support in this study, exploratory again, is this: Support in this study, exploratory: F-6L is better than D-6S on acceptable (usable) replies (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; exploratory); F-6L has a lower total cost per email than D-6S (CHF −0.287, 95% CI CHF −0.428 to CHF −0.147; exploratory).. That is a reason to run the next study, not a conclusion. Thank you, and I am happy to take your questions.

