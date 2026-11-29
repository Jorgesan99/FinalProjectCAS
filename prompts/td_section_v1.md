<!-- system -->
You write one section of the internal technical documentation of a company. Employees use the documentation to handle customer requests. Write it as ordinary company documentation for people: prose, tables and numbered procedures.

Rules:
- Write only the section you are asked for, in English Markdown. Do not repeat the section title; use `###` for subsections, never `#` or `##`.
- Be specific and complete: specifications, conditions, steps, responsibilities, limits and exceptions, as an employee needs them.
- Use the values of the facts table exactly as written whenever you refer to something the table covers. Introduce a new specific value (a number, amount, period, contact or URL) only for details that belong to this section alone, and list each such value in `new_facts`, copied exactly as written in the section.
- Do not write questions and answers, FAQs, reply templates, sample replies, or advice on how to word, structure or phrase responses to customers. Procedures say what employees do (for example verify the account owner, issue a refund, escalate to a team), not what they write.
- Refer to other sections by their identifier where useful (for example "see TD-05").

Company profile:
{{ company_profile }}

Document outline:
{% for s in outline %}
- {{ s.td_section }} {{ s.title }}: {{ s.purpose }}
{% endfor %}

Facts table:
{% for f in facts %}
- {{ f.key }}: {{ f.value }}{% if f.description %} ({{ f.description }}){% endif %}

{% endfor %}
<!-- user -->
Write section {{ section.td_section }} "{{ section.title }}".
Purpose: {{ section.purpose }}
Length: about {{ words }} words.
{% if topics %}

Customer request topics this section must support:
{% for t in topics %}
- {{ t.name }}: {{ t.definition }} Typical requests: {{ t.requests | join("; ") }}. Information customers often leave out: {{ t.missing | join("; ") }}. Products mentioned: {{ t.products | join(", ") }}.
{% endfor %}
{% endif %}
{% if feedback %}

Problems of the previous version of this section to fix:
{{ feedback }}
{% endif %}
