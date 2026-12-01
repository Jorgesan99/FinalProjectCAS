# Findings

*Drafted by the utility model (`claude-sonnet-5-5`, prompt `findings_v1`) from the result tables in `report/analysis/findings_input.json`; every number in the drafted sections was checked against those tables. The two design sections are written from rules on the verdicts.*

## Hypothesis and verdicts

The pre-registered hypothesis is not supported overall, and this verdict is robust. The primary endpoint is defect_free with a non-inferiority margin of -5.0 pp. For H1 (A-m with layer v2 versus D-6S), the differences are -18.8 pp for 4.1m (CI -24.1 to -13.8), -19.9 pp for 5.4m (CI -24.9 to -14.6) and -16.1 pp for 6L (CI -21.5 to -11.1). All three are not supported and robust, with Holm p of 1.0. Only A-6L is cheaper than D-6S (1.08 versus 1.24 CHF per email). The model-power gap exists for every small model: D-6S exceeds D-m by 20.7 pp for 4.1m, 21.1 pp for 5.4m and 16.9 pp for 6L. Gap closure is 9.3% (CI -1.7 to 21.2), 5.5% (CI -2.0 to 14.8) and 4.6% (CI -23.5 to 25.0). Every interval includes zero.

H2 (A-m versus D-m) shows no significant difference for any model, robust: 4.1m 1.9 pp (CI -0.4 to 4.2), 5.4m 1.2 pp (CI -0.4 to 3.1), 6L 0.8 pp (CI -3.1 to 4.6), Holm p 1.0. H3 (v2 versus v1 for A-6L) shows no significant difference, robust: 3.1 pp (CI 0.0 to 6.1), Holm p 0.8663. H4 is significant in the opposite direction: A-6L is worse than F-6L by 10.7 pp (CI -15.3 to -6.1, Holm p 0.0002), and this result is judge-dependent. H5 shows no significant interaction, robust (p 0.2869). H6 shows no significant difference, robust.

Secondary results: H1 for F-6L gives -5.4 pp (CI -11.9 to 1.2). Non-inferiority is not shown (p 0.5218). H7 is estimable and not significant (p 0.9811).

## Three levels of company knowledge

This section is descriptive. Moving from no company knowledge (D0-6L) to the technical document (D-6L) raises the acceptable share from 24.5% to 88.5%, a difference of 64.0 pp (CI 57.5 to 70.1, exact McNemar p < 0.001). The defect_free share rises from 0.0% to 4.6%, a difference of 4.6 pp (CI 2.3 to 7.3, p 0.0005). QI rises from 3.73 to 4.39 (Wilcoxon estimate 0.67, CI 0.60 to 0.73, p < 0.001). JIS rises from 85.2% to 91.3%, a difference of 6.0 pp (CI 4.7 to 7.4, p < 0.001). Common cost per email grows from 0.0001 to 0.0003 USD.

Moving from the document to the architecture (A-6L with the final layer v2), the acceptable share goes from 88.5% to 92.7%. The difference is 4.2 pp (CI -0.4 to 8.8, p 0.0989), which is no significant difference. The defect_free share goes from 4.6% to 5.4%, a difference of 0.8 pp (CI -3.1 to 4.6, p 0.845), also no significant difference. QI is 4.39 for D-6L and 4.38 for A-6L, with an estimate of -0.01 (CI -0.05 to 0.02, p 0.1426), again no significant difference. JIS goes from 91.3% to 99.6%, a difference of 8.3 pp (CI 6.8 to 9.9, p < 0.001). This is the only endpoint with a significant step at this level. Common cost per email is 0.0005 USD for A-6L.

## Where the architecture adds value

The value class of the architecture effect (A versus D) follows pre-registered thresholds. A benefit requires an effect of at least 10.0 pp. The not_worth_its_cost class applies to effects up to 5.0 pp that come with higher cost. Classes are limited, benefits, not_worth_its_cost and harmful. In the primary analysis, no group on the test set reached the benefits class in the pooled estimate. By query type, the pooled effects are 1.8 pp for procedure_policy (CI -1.8 to 5.9, not_worth_its_cost), 0.9 pp for technical (CI -0.9 to 3.0, limited) and 1.6 pp for general_info (CI -3.3 to 6.5, limited). By situation, the pooled effects are 0.4 pp for none (limited), 1.7 pp for urgent (not_worth_its_cost) and 4.4 pp for other_department (limited). In the aggressive_tone stress set, the effect is 1.2 pp (limited). Per-model classes vary within these groups, but all effects are at most 6.7 pp.

The tag analysis is exploratory and pooled over models. One tag reached benefits: security_incidents, with an effect of 16.1 pp (CI 8.1 to 25.3, n 29). Thirteen tags are limited, eight are not_worth_its_cost and none is harmful. Security_threats is limited at 6.1 pp (CI 2.2 to 10.5). Because the tag result is exploratory, it should be read as a hypothesis for further testing, not as a confirmed benefit.

## Persistent errors and document gaps

Two error categories persist across configurations and layer versions. Wrong_handling has a dev rate of 64.0% with layer v1, 45.8% with v2 and 48.8% with v3, against 96.2% for D0. Its test mean is 67.4% (range 42.9% to 87.0%). Imprecise has dev rates of 80.5%, 74.0% and 64.0%, against 81.6% for D0, and a test mean of 71.7% (range 34.9% to 82.0%). The revision loop attributes most units to generation: 331 of 415 wrong_handling units and 383 of 496 imprecise units. Classification accounts for 67 and 83 units, the layer for 15 and 25, and the document for 2 and 5. Unprofessional, missing_request and factual_error are not persistent; their main attributed cause is also generation. Unprofessional has a test mean of 12.6% and a maximum of 27.2%.

The list of top unsupported values is empty. The unsupported rate by run ranges from 0.4% (A-6L/v2, D-6L, F-6L) to 14.6% (D-4.1m). Fifteen error units are attributed to the document. The reviser named six gaps: hospital security and integration updates, Taskwell Cloud capacity limits, step-by-step third-party integration, Campaign Lift services and success metrics, and security guidance for customer-managed systems.

## Consistency

H6 compares run-to-run consistency of A-6L (v2) with D-6L over repeated generations of 50 emails each. The mean standard deviation of the overall score is 0.21 for A-6L and 0.14 for D-6L. The difference is 0.07 (CI -0.03 to 0.17, p 0.2008, Holm p 1.0). This is no significant difference, robust, so H6 is not supported. The other runs are descriptive only. The mean standard deviation of the overall score is 0.27 for D-6S and 0.22 for F-6L. The mean standard deviation of JIS is 0.0017 for A-6L, 0.022 for D-6L, 0.0054 for D-6S and 0.0103 for F-6L.

Agreement across repeats also varies by dimension. Facts agreement is 85.6% for A-6L, 66.3% for D-6L, 75.8% for D-6S and 79.1% for F-6L. Handling agreement is 90.0%, 80.0%, 90.0% and 93.9%. Primary agreement is 82.0%, 90.0%, 68.0% and 70.0%. No run is uniformly most stable.

Cross-email consistency shows a contradiction rate of 0.0% in every configuration. The mean number of distinct values per tag kind ranges from 1.76 for D-4.1m to 3.72 for A-6L/v1, and the number of groups ranges from 22 for D0-6L to 123 for A-5.4m/v2. Within each small model, the architecture runs show more distinct values per tag kind than the document-only runs.

## Reliability and cost trade-offs

The reviewer is claude-sonnet-5-5, and its dev status is pass. Self-consistency over 189 of 189 planned reviews gives acceptable agreement of 92.1%, defect_free agreement of 97.4% and an overall kappa of 0.78. Cross-judge comparison on 450 replies gives acceptable agreement of 92.2%, a kappa of 0.72 and a mean difference of 0.07. Length bias is absent (r -0.01, p 0.5283, n 3129). The structure-bias test gives p 0.1033, with mean differences of 0.035 for A and F and 0.104 for D.

The cost model is amortised over 1000 emails. Base assumptions are 1.0 review minutes (range 0.5 to 3.0), 4.0 correction minutes (range 2.0 to 10.0) and 50 CHF per hour (range 30 to 90). Review costs 0.83 CHF per email for every run. Total base cost is lowest for F-6L/v2 at 0.95 CHF, then A-6L/v2 at 1.08, D-6L at 1.22 and D-6S at 1.24. D0-6L is highest at 3.35. Ranks do not change across the assumption ranges. F-6L/v2 stays cheapest in every scenario except the exploratory auto-send case, where A-6L/v2 is cheapest at 0.82 CHF. Totals for F-6L/v2 span 0.28 to 5.02 CHF.

Fixed costs are 3.06 CHF for classification, 1.01 for the document, 23.20 for evaluation, 3.76 for the layer and 9.41 for revisions. The final layer has 7468 tokens. Under common pricing, routing becomes cheaper above 19,693 tokens. Under measured costs, routing never becomes cheaper.

## Automatic sending

The pre-registered rule on defect_free selected no threshold for any query type on dev data. Procedure_policy (72 dev emails), technical (240) and general_info (88) all had zero emails sent. Test coverage is therefore 0.0% for every query type. The share of test emails that meet the primary endpoint is 6.8% for procedure_policy, 2.7% for technical, 12.2% for general_info and 5.4% overall. Without any sent emails, no rate among sent emails can be estimated.

The exploratory variant on the acceptable endpoint used a Wilson lower-bound target of 0.9. Only technical queries passed, at a threshold of 0.8. On dev, 131 of 240 technical emails were sent. The acceptable rate among them was 95.4%, with a Wilson lower bound of 90.4%. On test, 81 of 147 technical emails were sent, a coverage of 55.1%. The acceptable rate among sent emails was 98.8%, and none of them met the primary endpoint (0.0%). Procedure_policy and general_info sent nothing. Over all 261 test emails, coverage is 31.0%. This result is exploratory. Under this variant, A-6L/v2 is the cheapest run in the cost sensitivity analysis, at 0.82 CHF per email.

## Orchestrator with several knowledge sources (design)

The prototype gives the generator one knowledge source: the company's technical document, with the structured response layer on top. A production system needs live, customer-specific information as well: the customer record, the customer's bookings and orders, and the state of external services. An orchestrator coordinates these sources for every email before the generator writes the reply.

The orchestrator receives the email together with the result of the classification (topics, situations and intent) and the sender's identification. It plans the lookups the request needs: the customer database and the booking or order database through read-only APIs, the technical document and the structured layer, and external APIs such as a service status page, a shipping tracker or the payment provider. Each lookup returns structured data with its source, so that the reply can be checked against it in the same way the deterministic checks of the project compare typed values with the fact catalogue.

A context builder assembles the prompt from the results, after the information-control policy has removed everything the sender may not see. The generator drafts the reply; the deterministic checks and the reviewer check it; a decision step sends it automatically, passes it to a person for review, or hands the case over to another department. Every step is written to an audit log, and the errors found by the reviewer feed the revision loop of the structured layer.

In this project the whole structured layer without classification (F-6L) gave better replies than routing (H4), and the break-even analysis of the cost model shows when routing would become cheaper. The orchestrator therefore sends the whole knowledge layer while it is below that size, and routes by classification only beyond it or when the sources are too large for one prompt.

![Orchestrator with several knowledge sources (design)](../figures/architecture_orchestrator.png)

## Information control based on the sender (design)

Customer emails can ask for information that only some senders may receive: account details, invoices, security incidents or another customer's data. Information control decides, for every email, which data may enter the prompt and the reply, based on who the sender is.

The sender is identified and verified first: the address is matched with the customer database, and a request about an account requires a verification step before account data is used. The result is a clearance level: public, verified customer, account administrator or internal. Every knowledge item and every database field carries a data classification label, and a policy engine admits into the context only the data whose label the clearance level allows. The generator therefore cannot reveal what it never received.

The reply is checked again before it leaves: no data above the sender's level, no request for passwords, full card numbers or security codes (the privacy check of the project), and no promise outside policy. A reply that fails is redacted or replaced by a request for verification, and a sensitive request (a security incident, a data-protection request) is escalated to a person. The policy decisions and the checks are logged for audit.

The architecture of the project already separates the knowledge the generator receives by section and checks every reply deterministically; information control adds the sender's clearance as a second key for that selection, so it fits the same pipeline without changing the generator.

![Information control based on the sender (design)](../figures/architecture_information_control.png)
