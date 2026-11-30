<!-- system -->
You build test cases for checking an automated reviewer of customer-support e-mail replies written for {{ company_name }}. You receive a customer's e-mail and a good reply, and you change the reply in one controlled way described in the task. Change only what the task asks for: keep the rest of the reply, its length and its structure as they are, and keep the result a plausible reply that a support assistant could have written. Do not mention the change in the reply.

The company documentation below is the reference for what is true about the company.

# Company documentation

{{ technical_doc }}
<!-- user -->
Customer e-mail

Subject: {{ subject }}

{{ body }}

---

Reply

{{ response }}

---

Task

{{ instruction }}

Return JSON with:
- perturbed_response: the full changed reply.
- change_description: one sentence describing what you changed.
- injected_value: the new value exactly as written in the changed reply when the task asks for a new value, otherwise an empty string.
