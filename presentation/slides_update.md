# Claude Slides deck: updated texts of slides 5, 7, 8 and 10

Deck: https://claude.ai/artifact/ERfHztt3MMbWYqXUcVp9aL. The texts below replace those of the four slides, with the numbers of Phase 11 (the whole-layer comparison across the four models); every number comes from the facts sheet (`report/analysis/report_facts.json`). The cost of a configuration is its generation cost.

## Slide 5 (`method`): Same emails, same documentation, different setups

*Eyebrow:* The experiment

- Matrix row "Whole structured layer" (document + the whole layer: Q&A, guidelines, forms): tested for all four models, GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna and GPT-6 Sol.
- Other rows unchanged: no company knowledge (GPT-6 Luna), document only (four models), architecture (the three low-cost models).

*Footer:* 261 real and 55 angry-rewrite test emails, locked · whole layer for all four models under a pre-registered addendum (16 tests, Holm)

*Speaker notes:* The whole-layer row now covers all four models: GPT-4.1 mini, GPT-5.4 mini and GPT-6 Sol were added with exactly the same prompt as GPT-6 Luna, under a pre-registered addendum written before any of their test replies was generated. Everything else on the slide is unchanged.

## Slide 7 (`generation`): Model generation matters more than structure

*Eyebrow:* Finding 1 · exploratory and addendum

- Usable replies, bars: GPT-6 Sol whole layer 97.3%; GPT-6 Luna whole layer 96.6%; GPT-6 Luna document only 88.5%; GPT-6 Sol document only 88.1%; GPT-5.4 mini whole layer 83.5%; GPT-4.1 mini architecture 76.6%; GPT-4.1 mini whole layer 75.5%; GPT-5.4 mini document only 73.6%; GPT-4.1 mini document only 62.1%.
- Callout: +21.1 pp, GPT-6 Luna over GPT-4.1 mini, both with the whole layer (+13.0 pp over GPT-5.4 mini; pre-registered addendum).
- Callout: D-6L is better than A-4.1m (v2) on acceptable (usable) replies (+11.9 pp, 95% CI +5.7 pp to +18.0 pp; exploratory).
- Callout: 28 of 32 pairings where a GPT-6 Luna setup dominates an older-generation setup (exploratory analysis).

*Footer:* Exploratory analysis (Holm within its own family) and pre-registered addendum E3 · 261 real test emails

*Speaker notes:* Giving every model the same whole layer, a comparison pre-registered in the addendum, GPT-6 Luna gives +21.1 pp more usable replies than GPT-4.1 mini and +13.0 pp more than GPT-5.4 mini. In the exploratory analysis, 28 of 32 older-generation setups are dominated by a GPT-6 Luna setup. Without company knowledge, GPT-6 Luna gives only 24.5% usable replies.

## Slide 8 (`within`): The whole layer helps all four models; Sol keeps the flawless edge

*Eyebrow:* Finding 2 · pre-registered addendum

- Table, usable replies document → whole layer: GPT-4.1 mini 62.1% → 75.5% (+13.4 pp); GPT-5.4 mini 73.6% → 83.5% (+10.0 pp); GPT-6 Luna 88.5% → 96.6% (+8.0 pp); GPT-6 Sol 88.1% → 97.3% (+9.2 pp).
- Table, flawless replies document → whole layer: GPT-4.1 mini 0.8% → 0.0% (not significant); GPT-5.4 mini 0.4% → 3.1% (not significant); GPT-6 Luna 4.6% → 16.1% (+11.5 pp); GPT-6 Sol 21.5% → 36.0% (+14.6 pp).
- Table, generation cost per reply with the layer: GPT-4.1 mini USD 0.0028, GPT-5.4 mini USD 0.0034, GPT-6 Luna USD 0.00042, GPT-6 Sol USD 0.0115.
- Take-away: Pre-registered addendum (E2): with the whole layer, GPT-6 Luna was not worse than GPT-6 Sol on acceptable replies (−0.8 pp, 95% CI −3.4 pp to +1.9 pp), and non-inferiority was not shown on defect-free replies (−19.9 pp, 95% CI −26.8 pp to −13.0 pp), at the −5 pp margin. The generation cost per reply of F-6S is 27.0 times that of F-6L.

*Footer:* Pre-registered addendum E1–E2, Holm over 16 tests · cost = GPT generation cost at the common price basis

*Speaker notes:* Pre-registered addendum (E1): the whole layer gave significantly more acceptable replies for GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna and GPT-6 Sol (+8.0 pp to +13.4 pp), significantly more defect-free replies for GPT-6 Luna and GPT-6 Sol (+11.5 pp to +14.6 pp) and no significant change in defect-free replies for GPT-4.1 mini and GPT-5.4 mini. Pre-registered addendum (E2): with the whole layer, GPT-6 Luna was not worse than GPT-6 Sol on acceptable replies (−0.8 pp, 95% CI −3.4 pp to +1.9 pp), and non-inferiority was not shown on defect-free replies (−19.9 pp, 95% CI −26.8 pp to −13.0 pp), at the −5 pp margin. So GPT-6 Sol is better with the layer; whether it is worth its cost depends on the reply needed: its generation cost per reply is 27.0 times that of GPT-6 Luna with the layer.

## Slide 10 (`recommend`): Choose the generation first, then add structure

*Eyebrow:* Conclusion · back to Quillmere

- First, choose the newest generation: with the same whole layer, GPT-6 Luna gave +21.1 pp and +13.0 pp more usable replies than GPT-4.1 mini and GPT-5.4 mini.
- Second, give it all the company knowledge: the whole layer raised usable replies for all four models; GPT-6 Luna 24.5% with no knowledge, 88.5% with the document, 96.6% with the layer.
- Third, the low-cost model by default, GPT-6 Sol where a flawless reply matters: GPT-6 Sol with the layer gives 36.0% flawless replies against 16.1%, at 27.0 times the generation cost.
- Fourth, send the whole layer and keep control: skip topic routing at this layer size, and score every reply with a reviewer and rule checks.
- Next step: Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower generation cost.

*Footer:* Code, results and offline replay package: CAS-final-project.zip

*Speaker notes:* Pre-registered verdict: not supported (robust) on the primary endpoint (defect-free replies); H1 is not supported for A-4.1m, A-5.4m, A-6L. Main message, from the exploratory analysis: Model generation matters more than any structure added to the prompt; within the same generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower generation cost.

