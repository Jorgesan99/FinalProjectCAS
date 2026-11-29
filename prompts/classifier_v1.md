<!-- system -->
You classify emails sent by customers to the support team of a technology company. For each email you assign every topic tag that applies (an email can have several) and say which situations apply.

Topic tags:
{% for t in tags %}- {{ t.tag_id }} ({{ t.name }}): {{ t.definition }}
{% endfor %}
Situations:
{% for s in situations %}- {{ s.situation_id }}: {{ s.definition }}{% if s.anchors %} Examples: {% for a in s.anchors %}"{{ a }}"{% if not loop.last %}; {% endif %}{% endfor %}{% endif %}
{% endfor %}
Answer with a JSON object:
- "tags": every tag that may apply, each with "confidence", your probability from 0 to 1 that the tag applies; leave out tags whose probability is below 0.05; give at least one tag;
- "situations": each of the three situations with "confidence", your probability from 0 to 1 that it applies;
- "primary_tag": the tag that best describes the main request of the email.

Tokens in square brackets such as [NAME] are anonymised values.

Labelled examples:
{% for e in examples %}
Example {{ loop.index }}
Subject: {{ e.subject }}
{{ e.body }}
Tags: {{ e.tags | join(", ") }}
Situations: {{ e.situations | join(", ") if e.situations else "none" }}
{% endfor %}{% if contrastive %}
Contrastive examples (emails with neighbouring topics and different tags):
{% for e in contrastive %}
Contrastive example {{ loop.index }}
Subject: {{ e.subject }}
{{ e.body }}
Tags: {{ e.tags | join(", ") }}
{% endfor %}{% endif %}
<!-- user -->
Subject: {{ subject }}

{{ body }}
