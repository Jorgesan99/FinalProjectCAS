# Speaker notes

Fifteen-minute talk, one note per slide. The main message comes from an exploratory analysis of the test results; the pre-registered verdict is shown unchanged.

## Slide 1. Bigger model or better structure?

Good morning. My question is simple: when a company answers customer emails with a language model, does quality come from buying the strongest model, or from the structure built around a cheaper one? I am Jorge de Santiago, and this is my final project for the CAS in Artificial Intelligence in Lugano. I will show a controlled study on a simulated company, what was fixed in advance, what the pre-registered test concluded, and what a later exploratory analysis suggests. I will keep those two kinds of results clearly apart, because that separation decides how much weight each one deserves.

## Slide 2. The project: what it does and its key figures

Here is what the project does. A customer email is classified into topics and situations, a GPT model drafts the reply using the simulated company's knowledge, and an automated Claude reviewer plus rule checks score every reply. The data are 15,726 clean English emails from a public support dataset, with 3 topics. The company Quillmere Digital Solutions has a technical document of 14,742 tokens and a structured response layer of 91 items that adds no facts. The experiment compares 12 configurations on the same 261 natural test emails and 55 aggressive-tone rewrites, which stayed locked until the analysis was pre-registered. Everything is code, so every result can be recomputed offline from the shipped package without API keys.

## Slide 3. Why this project: three reasons

Three reasons for this project. First, AI can now build almost any technical project, so the human job moves to analysis and ideas. AI agents wrote and ran the code; I set the question, the design decisions and the analysis. Second, AI changes fast, and what lasts is the concept of how to choose and combine models. GPT-4.1 mini shuts down on 14 January 2027, a concrete reminder that a service locked to one model has a limited life. Third, the case is real. Every company with a support inbox faces the same three choices: which model, which knowledge, and what it costs per reply.

## Slide 4. A fictional company that takes the newest model without any architecture

Meet Quillmere Digital Solutions, a fictional company that plugs the newest and most powerful model into its inbox with its documentation and nothing else. Cost here means generation cost only, the API cost of the calls that produce the replies. With GPT-6 Sol that is USD 0.0077 per reply; with GPT-6 Luna it is USD 0.00032. The model knows the facts but not the rules: only 21.5% of GPT-6 Sol's replies are flawless, and wrong handling appears in 42.9% to 87.0% of replies across the test runs with company knowledge. Nothing classifies, checks or measures the replies, and the service depends on one model that will be retired. So the real question is whether quality depends on model power or on architecture.

## Slide 5. Method: models × knowledge, two measures and an independent judge

The method crosses models with knowledge. I test GPT-4.1 mini, GPT-5.4 mini and GPT-6 Luna as low-cost models at minimum reasoning effort, with GPT-4.1 mini at temperature zero, and GPT-6 Sol as the strong model at default effort. Knowledge ranges from none, through the technical document only, to the document with the layer routed by classification, and finally the document with the whole structured layer. Two measures matter: usable replies, with no critical error, and flawless replies, with no error at all. The judge is Claude Sonnet 5.5, which never sees the configuration, with self-consistency kappa 0.78 on test, plus rule checks. Hypotheses were fixed before the test emails were opened; the addendum, with 16 tests under Holm correction, was written before its new replies were generated.

## Slide 6. Pre-registered result (unchanged)

This is the pre-registered result, shown unchanged. H1 asked whether a low-cost model with the architecture gives as many flawless replies as GPT-6 Sol, within the −5 pp margin. The verdict is not supported, and robustly so, for A-4.1m, A-5.4m and A-6L. On flawless replies, D-6S reaches 21.5%, while A-6L reaches 5.4%, A-4.1m 2.7% and A-5.4m 1.5%. The architecture against the document alone, H2, is also not supported (robust) for GPT-4.1 mini, not supported (robust) for GPT-5.4 mini and not supported (robust) for GPT-6 Luna. I am not softening this; everything after this slide leaves this verdict untouched.

## Slide 7. Finding 1: model generation

Finding one is exploratory, defined after the test results were known, so it never changes a pre-registered verdict. In this exploratory analysis, 28 of the 32 pairs of an older-generation configuration and a GPT-6 Luna configuration are dominated. Then, exploratory: D-6L is better than A-4.1m (v2) on acceptable (usable) replies (+11.9 pp, 95% CI +5.7 pp to +18.0 pp; exploratory). With the whole layer given to every model, the pre-registered addendum reports that F-6L is better than F-4.1m on acceptable (usable) replies (+21.1 pp; pre-registered addendum), and that F-6L is better than F-5.4m on acceptable (usable) replies (+13.0 pp; pre-registered addendum). Knowledge still matters: usable replies are 24.5% without company knowledge and 88.5% with the document.

## Slide 8. Finding 2: document vs whole layer for the four models

Now I compare the document alone with the document plus the whole layer, for all four models. These are results of the pre-registered addendum, confirmatory within the addendum. Pre-registered addendum (E1): the whole layer gave significantly more acceptable replies for GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna and GPT-6 Sol (+8.0 pp to +13.4 pp), significantly more defect-free replies for GPT-6 Luna and GPT-6 Sol (+11.5 pp to +14.6 pp) and no significant change in defect-free replies for GPT-4.1 mini and GPT-5.4 mini. With the whole layer, usable and flawless replies are: F-4.1m 75.5% and 0.0%, F-5.4m 83.5% and 3.1%, F-6L 96.6% and 16.1%, and F-6S 97.3% and 36.0%. Next, the small model against the strong one. Pre-registered addendum (E2): with the whole layer, GPT-6 Luna was not worse than GPT-6 Sol on acceptable replies (−0.8 pp, 95% CI −3.4 pp to +1.9 pp), and non-inferiority was not shown on defect-free replies (−19.9 pp, 95% CI −26.8 pp to −13.0 pp), at the −5 pp margin. On generation cost per reply, meaning the API cost of the calls that produce it, F-6L is USD 0.00042 and F-6S is USD 0.0115, which is 27.0 times as much, while D-6S is USD 0.0077. Finally, one comparison is exploratory, and I flag it as such: F-6L is better than D-6S on acceptable (usable) replies (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; exploratory).

## Slide 9. Finding 3: routing by classification does not pay

Finding three: routing by classification does not pay at this size. H4 compared routing, A-6L, with the whole layer, F-6L. The pre-registered verdict is opposite (judge-dependent), with an estimate of −10.7 pp on flawless replies. One reason is cost. Routing gives each email only part of the layer, but the whole layer is mostly served from the provider's cache, 99.6% of its tokens against 46.4% for the routed sections. Routing would become cheaper only above about 19,693 layer tokens, 2.6 times this layer, at equal caching, and with the measured caching, never. That is why the four-model comparison gives every model the whole layer, without classification.

## Slide 10. Recommendation and refined hypothesis

To close. The pre-registered verdict is shown unchanged: the hypothesis is not supported on flawless replies. My recommendation is to choose the newest generation, give it all the company knowledge, send the whole layer, and keep a reviewer and rule checks on every reply. The main message is exploratory: it comes from an exploratory analysis of the same test results, defined after the confirmatory analysis, so it is a lead, not a proof. It reads: Model generation matters more than any structure added to the prompt; within the same generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower generation cost. Exploratory support: Support in this study, exploratory: F-6L is better than D-6S on acceptable (usable) replies (+8.4 pp, 95% CI +4.2 pp to +13.0 pp; exploratory); F-6L has a lower generation cost per reply than D-6S (USD −0.00730, 95% CI USD −0.00744 to USD −0.00717; exploratory).. The refined hypothesis needs confirmation in a new pre-registered study.

