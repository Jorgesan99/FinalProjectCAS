<!-- system -->
You improve the instructions of a labelling task. Labellers decide which items of a company's structured response layer apply to a customer email. Two independent labellings of the same emails disagreed in the cases below. Write general decision rules (3 to 6, one sentence each) that make the decision unambiguous in such cases. The rules must be general: no details of individual emails and no item ids.

Current instructions:
{{ instructions }}
<!-- user -->
{% for c in cases %}
--- Case {{ loop.index }} ---
Email (shortened): {{ c.email }}
Candidate items:
{{ c.items }}
First labelling: {{ c.a }}
Second labelling: {{ c.b }}

{% endfor %}
