# Demo script

A 3–5-minute walk-through of the static dashboard (`dashboard/static_dashboard.html`, opens offline with a double click) and its case explorer. The three test emails were chosen by rule from the case explorer of Phase 9 (the first selected email of each rule).

1. **Overview (about 1 minute).** Open the page and show the Overview view: the acceptable and defect-free rates of every configuration with their 95% intervals, and the generation cost per reply.
2. **Document vs whole layer (about 1 minute).** Open the view *Document vs whole layer (four models)*: the 2 × 4 grid of usable and flawless replies, then the addendum's tests E1–E4 and the generation cost per reply.
3. **Within-generation comparison (about 30 seconds).** Open the view *Within-generation comparison (exploratory)*: say that it is exploratory and read the statement for F-6L against D-6S on acceptable replies.
4. **Case explorer (2 to 2.5 minutes).** Select the three emails below, in this order; for each, show the email and the replies of F-6L, F-6S and D-6S side by side with their reviews.

### Email 1: `T012668` — Concerns Regarding the Efficiency of the Data Analysis Software

- Rule: GPT-6 Luna with the whole layer (F-6L) acceptable, GPT-6 Sol with the document only (D-6S) not.
- Split: test; query type: technical; situation: urgent.
- F-6L: acceptable yes, defect-free no; F-6S: acceptable yes, defect-free no; D-6S: acceptable no, defect-free no.
- What to point out: the layer's guidance on handling (what to ask for, when to escalate) that D-6S misses; one email is an example, not evidence

### Email 2: `T018030` — Support for Data Security Solutions in Healthcare

- Rule: F-6L and D-6S both acceptable.
- Split: test; query type: procedure_policy; situation: none.
- F-6L: acceptable yes, defect-free no; F-6S: acceptable yes, defect-free no; D-6S: acceptable yes, defect-free no.
- What to point out: both replies are usable; compare their length and the reviewer's remaining minor findings

### Email 3: `ST017458` — Unacceptable Connection Problems with Your SaaS Platform

- Rule: an aggressive customer (rewrite of the test stress set).
- Split: test_stress; query type: technical; situation: aggressive_tone.
- F-6L: acceptable yes, defect-free no; F-6S: acceptable yes, defect-free no; D-6S: acceptable yes, defect-free no.
- What to point out: the de-escalation guideline of the layer and the courtesy scores

5. **Close (about 20 seconds).** Return to the Verdicts view and repeat the pre-registered verdict, then the addendum's result and the main message as an exploratory finding.

