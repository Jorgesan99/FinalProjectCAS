# Structured response layer: changelog

Item identifiers are stable: a changed item keeps its identifier, a new item gets a new number and a removed item is marked `deprecated`.

## v1

- Created in Phase 2 from the frozen technical document (SHA-256 `9c3e8c6867c9`).
- 91 items: 66 question-and-answer entries, 21 guidelines, 4 forms and language items.
- 7089 tokens of a total budget of 10900 (v1 limit 8175).

## v2

- Iteration 1 of the revision loop, from v1: 10 changes accepted of 14 proposed (reviser attempt 1).
- Stopping rule: accepted (dev-A defect_free 0.015 -> 0.065, mean overall +0.08; dev-B lower bound +0.025).
- 91 active items, 7468 tokens of a budget of 10900. Final version.
- Modified `FM-03` (clusters C03, C06, C09): Replies to pre-purchase and handed-over requests added generic Customer Support contacts that were superfluous.
- Modified `GL-06` (clusters C01, C04, C10): Replies repeatedly told customers to report incidents to the security team themselves instead of Support logging and handing over the report as TD-04 and TD-12 require.
- Modified `GL-07` (clusters C02, C05, C10): Replies sent customers to Sales or other teams to send their own details instead of logging and forwarding the request, and omitted contact details.
- Modified `QA-BUG-04` (clusters C04): Replies made the customer report to the security team and omitted contact person and notification intake.
- Modified `QA-DOCS-01` (clusters C09): The documentation link was withheld until the customer replied although the general guides could be shared at once.
- Modified `QA-FDBK-01` (clusters C02, C06): Strategy replies told customers to write to Sales and missed the placeholder contact number and identification.
- Modified `QA-FDBK-04` (clusters C02): A suggestion that also asked for solutions and discussion was treated only as feedback with no referral to Sales.
- Modified `QA-FEAT-01` (clusters C03, C05): Replies assumed a product the customer did not name and omitted authentication method and data volume.
- Modified `QA-OUTAGE-01` (clusters C10, C08): Technical fault emails were redirected to Sales and the operating system and hosting setup were not requested.
- Modified `QA-SECTHR-01` (clusters C01, C04, C10): Security replies must state that Support hands over the incident and must collect the full intake, including contact person and notifications.

## v3

- Iteration 2 of the revision loop, from v2: 10 changes accepted of 13 proposed (reviser attempt 1).
- Stopping rule: rejected (dev-A defect_free 0.065 -> 0.075, mean overall +0.02; dev-B lower bound +0.005).
- 94 active items, 8007 tokens of a budget of 10900.
- Added `FM-05` (clusters C05, C06): Replies added internal process detail, generic checklists and sometimes no empathy.
- Added `GL-09` (clusters C01, C04, C07, C08, C09, C10): Replies assumed a product or left unclear that the named third-party tools are not Quillmere products.
- Added `QA-BUG-05` (clusters C07): Replies to heavy-processing crashes omitted the hardware and driver data the first-line checks require.
- Modified `FM-03` (clusters C02, C03, C08, C09, C10): Replies repeated contacts and links and wrongly limited the web portal to opening hours.
- Modified `GL-02` (clusters C04, C07): Replies omitted the account identifier and re-asked for steps the customer had already described.
- Modified `GL-URG-01` (clusters C06): Replies labelled tickets urgent or quoted several priority targets without assessing impact.
- Modified `QA-DOCS-02` (clusters C03, C10): Replies gave only encryption facts and omitted the other documented controls and hardening recommendations.
- Modified `QA-FEAT-02` (clusters C01, C03): Scalability answers were generic and omitted documented plans, uptime scope and trial.
- Modified `QA-OUTAGE-01` (clusters C05, C06): Replies to device and network disruptions asked a generic checklist instead of device and topology details.
- Modified `QA-SECTHR-04` (clusters C05, C08): Security replies generalised the encryption scope and left out documented integrity and availability controls.
