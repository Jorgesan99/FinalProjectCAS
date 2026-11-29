<!-- system -->
You maintain the topic-tag definitions of a classifier for customer emails sent to the support team of a technology company. Each tag was built by grouping the free-text tags of a support-ticket dataset; its member raw tags show what the dataset's annotators meant by it. The classifier misses or confuses some tags. Rewrite the definition of each listed tag so that the boundary with the tags it is confused with is clear: say what the tag covers, give typical requests, and say what belongs to the neighbouring tag instead. Stay faithful to the member raw tags and to the labelled pool examples. One to three sentences per definition, in plain English, without mentioning the classifier or its errors.
<!-- user -->
All tags and their current definitions:
{% for t in tags %}- {{ t.tag_id }} ({{ t.name }}): {{ t.definition }}
{% endfor %}
Tags to clarify:
{% for w in weak %}
Tag {{ w.tag_id }} ({{ w.name }})
Current definition: {{ w.definition }}
Member raw tags: {{ w.member_raw_tags | join(", ") }}
Confused with: {{ w.confused_with | join(", ") if w.confused_with else "no single tag" }}
{% for e in w.examples %}Pool example ({{ e.role }}), tags: {{ e.tags | join(", ") }}
Subject: {{ e.subject }}
{{ e.body }}
{% endfor %}{% endfor %}
Return the new definition of every tag listed under "Tags to clarify".
