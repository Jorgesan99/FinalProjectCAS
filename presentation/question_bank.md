# Question bank

38 questions an examiner is likely to ask, with a short answer, its numbers and where the slides or the dashboard show it. Exploratory results are labelled as such.

## Motivation

*Why the question matters: documentation given to an AI assistant, cheaper models, company structure.*

**Q1. Why does this question matter for a company that wants to answer customer emails with AI?**

A company that gives its documentation to an AI assistant wants to know whether it must pay for the strongest model. If a lower-cost model with well-structured company guidance gives usable replies, the saving is large at high email volume. The study tests this on a simulated company, Quillmere Digital Solutions, with a pre-registered design, so the answer does not depend on what the author hoped to find.

*Where:* slide 1 (Problem and question), slide 2 (The answer); dashboard view: Overview

**Q2. What exactly is the structured response layer, and why add it to the technical document?**

The layer is a set of question-and-answer entries, guidelines and forms. The final version has 91 items and 7,468 tokens. It adds no facts beyond the technical document, which has 14,742 tokens. Its purpose is to tell the model how to handle a situation, such as an urgent case or a request for another department. The idea comes from company structure, and the study tests whether it helps a cheaper model.

*Where:* slide 3 (Data and the simulated company), slide 4 (System and configurations); dashboard view: Layer evolution

**Q3. Why compare a lower-cost model against a stronger one instead of just using the strongest?**

Price per reply differs between models, and the cheaper model is attractive only if quality holds. The pre-registered hypothesis H1 asked for non-inferiority on the primary endpoint, defect-free replies, with a margin of −5 pp, at a lower cost per acceptable reply. The study makes the trade-off measurable with a total cost that includes review and correction time, not only the API price.

*Where:* slide 1 (Problem and question), slide 2 (The answer), slide 12 (Business implications); dashboard view: Cost vs quality

## Data

*Data and synthetic emails: the dataset, cleaning, tags, situations, stress sets, the simulated company.*

**Q4. Which data did you use, and how did you prepare it?**

I used the public Customer Support Tickets dataset, which contains synthetic English helpdesk emails under a CC BY-NC license. After filtering and deduplication, 15,726 clean emails remained. Tags were grouped into a taxonomy of 3 tags, and situations were added: urgent, other department and aggressive tone. The data are synthetic, so they only approximate real customer mail.

*Where:* slide 3 (Data and the simulated company); dashboard view: By query type, situation and tag

**Q5. How large were the development and test sets, and what are the stress emails?**

There were 400 development emails, used to design the layer and to fix the primary endpoint, the test size and the hypotheses before the test set was opened. The test set has 261 natural emails. In addition, 55 stress emails were rewritten with an aggressive tone, the only place where that situation appears. The test set was run on 12 configuration-layer runs.

*Where:* slide 3 (Data and the simulated company), slide 5 (Evaluation); dashboard view: Overview

**Q6. Why simulate a company, and who is Quillmere Digital Solutions?**

Quillmere Digital Solutions is an invented company created so that the technical document and the response layer have a known content against which replies can be judged. Real company knowledge would not be shareable and could not be checked cleanly. The cost is realism: the company, its document and its emails are all synthetic, so results may not transfer directly to a real helpdesk.

*Where:* slide 3 (Data and the simulated company), slide 11 (Limitations); dashboard view: Covered vs not covered

## Design

*Design choices: GPT models under test and Claude as judge, automated evaluation in place of manual review, the technical document given to the baseline, reasoning effort per configuration.*

**Q7. Why did you use an automated reviewer instead of manual human review?**

Manual review of every reply of every configuration was not feasible within the project. The reviewer is Claude Sonnet 5.5, a program with a frozen rubric that judges facts only against the technical document. It never sees the layer, the tags or the configuration. Deterministic checks give a judge-independent score as a second view. This differs from the proposal, and the reliability study status is pass, but it remains a limitation.

*Where:* slide 5 (Evaluation), slide 11 (Limitations); dashboard view: Consistency

**Q8. Why did you give the technical document to the main baseline?**

A baseline without any company knowledge would almost surely lose, and it would not isolate the effect of the support architecture. So the main baselines receive the whole technical document. The proposal's original comparison survives as a reference, D0-6L, with no company knowledge. Its acceptable share is 24.5%, which shows how much the document alone adds.

*Where:* slide 4 (System and configurations); dashboard view: Overview

**Q9. Did you compare GPT-6 Luna and GPT-6 Sol at the same reasoning effort?**

No. Reasoning effort was fixed per configuration before the test: minimum for the small models and default for GPT-6 Sol. So the comparison is between each model as it would be deployed, not at identical effort. In the exploratory token analysis, GPT-6 Sol used a mean of 171 reasoning tokens per reply, with a maximum of 457, while GPT-6 Luna used 0. A matched-effort comparison is a limitation and a task for future work.

*Where:* slide 4 (System and configurations), slide 11 (Limitations); dashboard view: Within-generation comparison (exploratory)

**Q10. Which configurations did you test and what does each one isolate?**

D0-6L is the reference without company knowledge. D-m gives model m the technical document only. A-m adds classification of topics and situations and a routed structured layer. F-6L gives GPT-6 Luna the whole layer with no classification, which isolates routing. D-6S is GPT-6 Sol, the stronger and more expensive model, with the document only. The small models are GPT-4.1 mini, GPT-5.4 mini and GPT-6 Luna.

*Where:* slide 4 (System and configurations); dashboard view: Overview

## Validity

*Validity: judge reliability, ceiling effects, overfitting to development data, statistics.*

**Q11. How reliable is your automated reviewer?**

On the test set the reviewer's self-consistency, as weighted kappa, was 0.78, and on development data 0.75. Agreement with a secondary reviewer, Claude Opus 5.5, was 0.72. The reliability study status is pass. These are good but not perfect, and a model judge can still carry biases that a human panel would not.

*Where:* slide 5 (Evaluation); dashboard view: Consistency

**Q12. Could the judge favour one model family, and how did you address that?**

Judge self-preference and verbosity bias are documented risks. The reviewer is from a different family than the GPT models under test, which is the standard precaution. In addition, the judge-independent score from deterministic checks does not depend on any language model, and the report discloses where the two views disagree. This reduces the risk but does not remove it.

*Where:* slide 5 (Evaluation), slide 11 (Limitations); dashboard view: Consistency

**Q13. Is there a risk of overfitting to the development data?**

The layer was revised on development data only, and the primary endpoint, test size and hypotheses were fixed before the test set was opened. The test set then served as a clean check. The pre-registered revision test H3 gave an estimate of +3.1 pp on the primary endpoint, with the verdict not supported (robust). So the revision did not show a confirmed gain on unseen emails.

*Where:* slide 5 (Evaluation), slide 6 (Pre-registered test); dashboard view: Layer evolution

**Q14. Do many exploratory comparisons not inflate false positives?**

They would if left uncorrected. The exploratory family has 252 tests and I applied Holm correction within that family. This controls errors inside the family, but the family was defined after the test results were known, so the choice of comparisons is itself data-driven. That is why every exploratory result is labelled exploratory, is not confirmatory, and never changes a pre-registered verdict. It needs a new pre-registered study.

*Where:* slide 7 (Finding 1: model generation matters more than structure), slide 11 (Limitations), slide 13 (Conclusion and refined hypothesis); dashboard view: Within-generation comparison (exploratory)

**Q15. Is there a ceiling or floor effect in your endpoints?**

Yes, on both sides. On acceptable replies the stronger configurations are close to the top, for example 96.6% for F-6L, which leaves little room to separate them. On the primary endpoint, defect-free replies, the rates are low, for example 5.4% for A-6L (v2), because the reviewer finds some small error in almost every reply. Neither end separates configurations as well as I would like, so I show several endpoints and the judge-independent score.

*Where:* slide 5 (Evaluation), slide 6 (Pre-registered test), slide 11 (Limitations); dashboard view: Overview

## Preregistration

*The pre-registered results and the exploratory analysis, and how they are kept apart.*

**Q16. Why is the pre-registered hypothesis not supported?**

Pre-registered verdict: not supported (robust) on the primary endpoint (defect-free replies); H1 is not supported for A-4.1m, A-5.4m, A-6L. For H1 the non-inferiority margin was −5 pp, and the estimate for A-6L was −16.1 pp, far below the margin. The primary endpoint is strict: a reply must have no error at all. Even though A-6L (v2) reached 92.7% acceptable replies, its defect-free share was 5.4%, against 21.5% for D-6S. The same verdict holds for the other small models.

*Where:* slide 6 (Pre-registered test); dashboard view: Verdicts

**Q17. Was the within-generation claim your hypothesis from the start?**

No. The pre-registered hypothesis was H1, and it is not supported. The within-generation claim came from the exploratory analysis, which was defined after the test results were known. It is exploratory and not confirmatory. The refined hypothesis is: Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost. It is meant for a new pre-registered study, and it never changes the verdicts of the first one.

*Where:* slide 6 (Pre-registered test), slide 7 (Finding 1: model generation matters more than structure), slide 13 (Conclusion and refined hypothesis); dashboard view: Verdicts

**Q18. What was fixed before the test set was opened?**

The primary endpoint, defect-free replies, the test size, the hypotheses H1 to H7 and their statistical tests were fixed on development data and pre-registered. The rule for choosing the endpoint was that D-6L on development data exceeded a threshold of acceptable replies, and it reached 90.8%, so the stricter endpoint was chosen. Reasoning effort per configuration was also fixed beforehand.

*Where:* slide 5 (Evaluation), slide 6 (Pre-registered test); dashboard view: Verdicts

**Q19. How do you keep confirmatory and exploratory results apart?**

Confirmatory results are the pre-registered tests, summarised in the overall verdict, not supported (robust). The exploratory analysis compares model generations, the GPT-6 configurations, and tokens and cost. It has its own Holm family and is labelled exploratory on slides and in the dashboard. It can suggest a new hypothesis, but it can never overturn a pre-registered verdict.

*Where:* slide 6 (Pre-registered test), slide 7 (Finding 1: model generation matters more than structure), slide 13 (Conclusion and refined hypothesis); dashboard view: Within-generation comparison (exploratory)

## Results

*Results: configurations, endpoints, hypotheses H1-H7.*

**Q20. What were the main results on the primary endpoint?**

On defect-free replies of the natural test emails, the values were 21.5% for D-6S, 4.6% for D-6L, 5.4% for A-6L (v2) and 16.1% for F-6L. The pre-registered H1 test is not supported for the small models with the architecture, and the overall verdict is not supported (robust). Usable replies tell a more favourable story, but that is a secondary endpoint.

*Where:* slide 6 (Pre-registered test); dashboard view: Verdicts

**Q21. Is GPT-6 Luna better than GPT-6 Sol?**

Not as a general claim. These are exploratory comparisons. On usable replies: Exploratory analysis, acceptable (usable) replies: D-6L is not significantly different from D-6S, non-inferiority not shown (+0.4 pp, 95% CI −5.0 pp to +6.1 pp; Holm-adjusted p = 1.000 for the difference, p = 0.546 for non-inferiority at −5 pp). On defect-free replies: Exploratory analysis, defect-free replies: D-6L is worse than D-6S (−16.9 pp, 95% CI −22.6 pp to −11.1 pp; Holm-adjusted p < 0.001 for the difference, p = 1.000 for non-inferiority at −5 pp). On quality: Exploratory analysis, quality index (QI): D-6L is worse than D-6S (−0.11, 95% CI −0.16 to −0.05; Holm-adjusted p = 0.001 for the difference, p = 0.836 for non-inferiority at −0.15). With the whole layer: Exploratory analysis, acceptable (usable) replies: F-6L is better than D-6S (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; Holm-adjusted p = 0.017 for the difference, p = 0.017 for non-inferiority at −5 pp). None of this is confirmatory, and none changes the pre-registered verdict.

*Where:* slide 8 (Finding 2: within GPT-6, the lower-cost model with the whole layer); dashboard view: Within-generation comparison (exploratory)

**Q22. Why is the whole layer better than classification with a routed layer?**

The pre-registered test H4 compared routing, A-6L, with the whole layer, F-6L. The estimate on the primary endpoint was −10.7 pp, and the verdict is opposite (judge-dependent), so the direction was opposite to the expectation, and it depends on the judge. A plausible reason is that routing can withhold relevant guidance when classification errs, while the whole layer, with 7,468 tokens, always gives the model all of it. This explanation is a hypothesis, not a result.

*Where:* slide 10 (Finding 4: routing by classification does not pay at this layer size); dashboard view: Classification

**Q23. Does model generation matter more than the architecture?**

In this study, yes, as an exploratory finding. For usable replies: Exploratory analysis, acceptable (usable) replies: D-6L is better than A-4.1m (v2) (+11.9 pp, 95% CI +5.7 pp to +18.0 pp; Holm-adjusted p = 0.017 for the difference, p = 0.017 for non-inferiority at −5 pp). And: Exploratory analysis, acceptable (usable) replies: D-6L is better than A-5.4m (v2) (+15.7 pp, 95% CI +9.6 pp to +21.8 pp; Holm-adjusted p < 0.001 for the difference, p = 0.017 for non-inferiority at −5 pp). A newer generation without structure beat older generations with the architecture. It was not a pre-registered test, so it points to a direction and does not prove a rule.

*Where:* slide 7 (Finding 1: model generation matters more than structure); dashboard view: Model gap

**Q24. How much of the gap between GPT-6 Luna and GPT-6 Sol does the support close?**

This is exploratory. On defect-free replies: Exploratory analysis, defect-free replies: F-6L closes 0.68 of the gap between D-6L and D-6S (95% CI 0.38 to 1.09). On quality: Exploratory analysis, quality index (QI): F-6L closes 0.87 of the gap between D-6L and D-6S (95% CI 0.52 to 1.56). For the routed layer: Exploratory analysis, defect-free replies: A-6L (v2) closes 0.05 of the gap between D-6L and D-6S (95% CI −0.23 to 0.25). And: Exploratory analysis, quality index (QI): A-6L (v2) closes −0.14 of the gap between D-6L and D-6S (95% CI −0.77 to 0.20). The wide intervals mean the estimates are imprecise, and on some endpoints there is no gap to close at all.

*Where:* slide 8 (Finding 2: within GPT-6, the lower-cost model with the whole layer); dashboard view: Model gap

**Q25. What did the other pre-registered hypotheses show, H2, H3, H5 and H6?**

H2 compared the architecture with document only, with estimates of +1.9 pp, +1.1 pp and +0.8 pp for the three small models, and a verdict of not supported (robust) for GPT-6 Luna. H3, the layer revision, gave +3.1 pp, and H5, reduced dependence on model power, gave +0.4 pp, with the verdict not supported (robust). H6, consistency, gave +0.07 with the verdict not supported (robust). None were supported on the primary endpoint.

*Where:* slide 6 (Pre-registered test); dashboard view: Verdicts

## Tokens cost

*Tokens and cost: tokens per reply, reasoning, caching, API cost and total cost with review time.*

**Q26. How many tokens does each reply use, and what decides the cost?**

These token figures are exploratory. A D-6L reply uses a mean of 15,079 input tokens and 285 output tokens, and an F-6L reply 22,564 input tokens and 325 output tokens. D-6S adds a mean of 171 reasoning tokens. Cost is decided less by tokens than by human time: total cost adds review and correction time to the API price, so API cost is a tiny share. For the whole layer versus the stronger model: Exploratory analysis, total cost per email: F-6L has a lower total cost per email than D-6S (CHF −0.287, 95% CI CHF −0.428 to CHF −0.147; Holm-adjusted p = 0.017 for the difference).

*Where:* slide 9 (Finding 3: tokens and cost); dashboard view: Cost vs quality

**Q27. When does routing become cheaper than giving the whole layer?**

Only when the layer is large enough. At the common cached share, the break-even size is 19,693 tokens delivered, about 2.6 times the final layer. Our final layer has 7,468 tokens, so routing does not pay at this size. The measured cached share was 99.6% for the whole layer in F-6L prompts and 46.4% for the routed layer sections in A-6L prompts.

*Where:* slide 10 (Finding 4: routing by classification does not pay at this layer size); dashboard view: Volume

**Q28. How is total cost per email computed?**

The cost model adds three parts: the API cost of the reply, a fixed review time for every reply, and a correction time for every non-acceptable reply, all priced at an hourly rate for staff time. Because human time dominates, quality drives cost. For GPT-6 Luna with the whole layer the total was CHF 0.949 per email, and the exploratory API price was USD 0.00020 per reply. The cost figures depend on the assumed review and correction times.

*Where:* slide 9 (Finding 3: tokens and cost); dashboard view: Cost vs quality

**Q29. How much did the project itself spend on API calls?**

The whole project spent USD 101.80 on the Anthropic API, mostly for the reviewer, and USD 14.72 on the OpenAI API for the models under test. Processing modes and caching discounts were used to keep the bill low. The point is that evaluating replies costs more than generating them, which is also a warning for any company that wants to monitor quality at scale.

*Where:* slide 9 (Finding 3: tokens and cost), slide 12 (Business implications); dashboard view: Volume

## Limitations

*Limitations of the study.*

**Q30. What are the main limitations of the study?**

The emails and the company are synthetic. The reviewer is automated rather than human, and it judges facts only against the technical document. Reasoning effort was not matched between GPT-6 Luna and GPT-6 Sol. The primary endpoint is strict and shows low rates. The exploratory analysis was defined after the results were known. I do not claim that the findings transfer to a real helpdesk.

*Where:* slide 11 (Limitations); dashboard view: Overview

**Q31. Which errors persist in every configuration?**

Wrong handling and imprecise content remain in every configuration. Wrong handling ranged from 42.9% to 87.0% of errors and imprecise content from 34.9% to 82.0%, with the minimum taken over runs with company knowledge. They are attributed mostly to generation: the model had the right guidance in the prompt but still made the error. So more structure in the prompt does not remove them.

*Where:* slide 11 (Limitations); dashboard view: Errors

**Q32. Can defect-free replies be trusted to say something about real quality?**

They are a very strict measure, so the pre-registered verdict rests on a demanding bar. Almost every configuration shows low rates, and the judge may flag minor imprecision. A defect-free reply is flawless, whereas an acceptable reply is usable. For a company, both matter. I therefore report acceptable replies, the quality index and the judge-independent score alongside the primary endpoint.

*Where:* slide 5 (Evaluation), slide 6 (Pre-registered test), slide 11 (Limitations); dashboard view: Overview

## Business

*Business use: which configuration a company should run, automatic sending, orchestrator, information control.*

**Q33. Which configuration should a company run?**

This is a suggestion from exploratory evidence, not a confirmed result. Support in this study, exploratory: F-6L is better than D-6S on acceptable (usable) replies (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; exploratory); F-6L has a lower total cost per email than D-6S (CHF −0.287, 95% CI CHF −0.428 to CHF −0.147; exploratory). A company could therefore consider GPT-6 Luna with the whole layer, but with human review of replies, because defect-free replies stay rare. This should be confirmed in a new pre-registered study on real company mail before any investment.

*Where:* slide 8 (Finding 2: within GPT-6, the lower-cost model with the whole layer), slide 12 (Business implications); dashboard view: Cost vs quality

**Q34. Could replies be sent automatically without human review?**

Only in part, and this is exploratory. Under an exploratory rule on acceptable replies for A-6L, the share of technical test emails sent automatically was 55.1%, and the acceptable rate of those emails was 98.8%. The rule was defined after seeing results. The remaining emails would go to a person, and a real deployment would need its own validation.

*Where:* slide 12 (Business implications); dashboard view: Automatic sending

**Q35. What does model lifecycle mean for a company using these models?**

Models are retired on a schedule. GPT-4.1 mini will be shut down on 14 January 2027, which shows that a company must be able to re-evaluate and switch models. Our finding that a newer generation matters is exploratory, but it fits this practice: a company should keep the evaluation set and the pipeline reusable rather than tie its design to one model.

*Where:* slide 12 (Business implications); dashboard view: Within-generation comparison (exploratory)

**Q36. Is the classification step worth keeping in production?**

At this layer size, no evidence supports it for GPT-6 Luna. The pre-registered H4 estimate on the primary endpoint was −10.7 pp, with the verdict opposite (judge-dependent). Classification may still help with other tasks, such as routing an email to the right department or controlling which information a model sees. A larger layer could change the picture, since the break-even size is 19,693 tokens.

*Where:* slide 10 (Finding 4: routing by classification does not pay at this layer size), slide 12 (Business implications); dashboard view: Classification

## Future

*Future work, including the new pre-registered study.*

**Q37. What would the new pre-registered study look like?**

It would test the refined hypothesis: Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost. It would fix the endpoint and the margin before any data are seen, match reasoning effort between models, use human reviewers on a sample, and ideally use real company emails. The exploratory finding is only the motivation, not evidence for the hypothesis.

*Where:* slide 13 (Conclusion and refined hypothesis); dashboard view: Within-generation comparison (exploratory)

**Q38. What would you improve first if you had more time?**

First, add manual review on a sample to calibrate the automated reviewer. Second, run GPT-6 Luna and GPT-6 Sol at matched reasoning effort. Third, test larger layers, where routing may pay off beyond the break-even size of 19,693 tokens. Fourth, address the persistent errors of wrong handling and imprecise content, which stay in every configuration.

*Where:* slide 11 (Limitations), slide 13 (Conclusion and refined hypothesis); dashboard view: Errors

