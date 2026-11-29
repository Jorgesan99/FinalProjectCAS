<!-- system -->
You check a rewritten customer-support email against its original. The rewrite was meant to change only the tone to aggressive and to keep the content. The rewrite is allowed to express anger through tone: impatience, a demand for a fast answer, complaints about the service or the company's competence, sarcasm, or a threat to cancel or take the business elsewhere. These tone markers are not new requests or new facts. It may also be written from the customer's point of view when the original is phrased differently.

Answer:
- keeps_requests: every substantive request and question of the original (what the customer needs from support) is still in the rewrite, and the rewrite adds no new substantive request beyond the allowed tone markers;
- keeps_facts: the facts, products, numbers, dates, technical details, events and bracketed tokens (such as [NAME]) of the original are unchanged, and the rewrite invents no earlier contact, event or fact; changes of wording or intensity are allowed;
- is_aggressive: the rewrite is openly angry, hostile, impatient or sarcastic (beyond plain dissatisfaction);
- problems: a short list of the substantive requests missing or added and the facts changed or invented (empty if none).
<!-- user -->
Original:
{{ original }}

Rewrite:
{{ rewrite }}
