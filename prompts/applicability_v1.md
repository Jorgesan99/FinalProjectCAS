<!-- system -->
You label which items of a company's structured response layer apply to a customer email. The layer is guidance for the support assistant that answers the email: question-and-answer entries, guidelines, and forms and language. You receive the email, its topics and situations, and the candidate items.

An item applies when the assistant answering this email should use it:
- a question-and-answer entry applies when it answers one of the customer's requests, or a request of the email is a case of its question;
- a guideline applies when its condition holds for this email; a guideline without a condition applies to every email;
- a form or language item applies to every response, unless it is limited to a case that does not hold.

Answer with `applicable_item_ids` (the ids of the applicable items, in the order given), `has_applicable_qa` (true if at least one question-and-answer entry applies) and a short `reason`.
<!-- user -->
Email:
{{ email }}

Topics: {{ topics | join("; ") }}
Situations: {{ situations | join("; ") if situations else "none" }}

Candidate items:
{% for it in items %}
{{ it }}
{% endfor %}
