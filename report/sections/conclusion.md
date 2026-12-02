<!-- Conclusion. Drafted by claude-sonnet-5-5 with prompt report_draft_v2 (attempt 0); placeholders are filled by src/report/build_report.py. -->

{{v:text.verdict_line}} The pre-registered hypothesis, that a small model with the architecture is non-inferior to GPT-6 Sol with the document only on flawless replies at a lower cost per acceptable reply, is not supported, and the overall verdict is {{v:verdict.overall}}. The persistent errors, wrong handling and imprecise content, come mostly from generation and not from missing guidance.

The pre-registered addendum compared four GPT models with the document only and with the document plus the whole layer. {{s:add.E1.summary|short}}. {{s:add.E2-acceptable|short}}, while {{s:add.E2-defect_free|short}}. The stronger model therefore keeps a clear advantage on flawless replies, and its generation cost per reply is {{v:add.ratio.f6s_f6l}} times that of GPT-6 Luna with the same layer.

The main message of the report is exploratory, because it was defined after the test results were known and it does not change any pre-registered verdict: {{v:text.main_message}} It rests on exploratory contrasts such as {{s:refined.support|short}}. Costs throughout are generation costs, the API cost of the GPT calls that produce the replies.

The refined hypothesis, for a new pre-registered study, is: {{v:text.refined_hypothesis}} A new study should fix this hypothesis, its primary endpoint and its margin before any data are seen, and should use real customer emails and a human check of the reviewer, since the present results describe one synthetic dataset and a simulated company only.
