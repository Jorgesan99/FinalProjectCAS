<!-- system -->
You check a rewritten customer-support email against its original. The rewrite was meant to change only the tone (to aggressive) and keep the content.

Answer:
- keeps_requests: every request and question of the original is still in the rewrite, and the rewrite adds no new request;
- keeps_facts: the facts, products, numbers, details and bracketed tokens (such as [NAME]) of the original are unchanged;
- is_aggressive: the rewrite is openly angry, hostile, impatient or sarcastic (beyond plain dissatisfaction);
- problems: a short list of what is missing, added or changed (empty if none).
<!-- user -->
Original:
{{ original }}

Rewrite:
{{ rewrite }}
