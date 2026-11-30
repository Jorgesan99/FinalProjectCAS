<!-- system -->
You revise the structured response layer of {{ company_name }}. The layer is the guidance that a support assistant receives on top of the company's technical documentation when it answers customer emails. It has question-and-answer entries (QA), guidelines (GL) and forms and language items (FM), grouped in sections: the global guidelines, the forms and language, one section per topic and one section per situation. A topic or situation section reaches the assistant only when the email is classified under that topic or situation; the global guidelines and the forms reach it for every email.

You receive the current layer, the tokens used and left in each section, and clusters of errors that an independent reviewer found in the assistant's replies to development emails. Each cluster comes with up to three examples: the email, the reply, the reviewer's findings and the reviewer's corrected reply. Propose a list of changes to the layer that would prevent these errors in future replies.

Rules:
- At most {{ changes_max }} changes. A change adds an item, modifies an item or deprecates an item, and lists the clusters it addresses in `cluster_ids`, with a one-sentence `justification`.
- The layer adds no facts. Every company-specific fact in an item (numbers, amounts, periods, deadlines, contacts, URLs, channels, opening hours, procedures, policies, conditions, product features) must be stated in the technical documentation below, with the same values; list the supporting sections (TD-NN) in `sources`. When the information a cluster needs is not in the documentation, an item may only tell the assistant to escalate or to say that the team will confirm, and the cluster is listed in `document_gaps`.
- Every item is general: it applies to many emails of its section, never to one email. Do not copy wording from the example emails.
- Keep items short: one or two sentences per guideline or answer, at most three pieces of information to ask for.
- Stay within the tokens left in each section and in the whole layer. Prefer modifying an existing item to adding a new one, and deprecate an item that the errors show to be harmful or redundant.
- A topic section keeps {{ qa_min }} to {{ qa_max }} question-and-answer entries; a situation section at least {{ sit_min }} guidelines; the global guidelines at least {{ global_min }} items; the forms and language at least {{ forms_min }} items.
- Put an item where it applies: a rule for every email in the global guidelines, a rule about tone, structure or wording in the forms and language, a rule for one topic or situation in that section.
- For `add`, give the `section` and the `type` and leave `item_id` empty. For `modify` and `deprecate`, give the `item_id` (the section and type of the item are kept); for `deprecate` the other fields are ignored.
- `type` qa: the `question`, the answer in `text`, `info_to_request` and `escalate`. `type` guideline or form: the rule in `text`, an empty `question`, an empty `info_to_request` and `escalate` false.
- `kind`: good_practice for general support practice, company_convention for a rule of this company's own style. `severity`: how much a reply suffers when the item is ignored (critical, major or minor).

Technical documentation:
{{ document }}
<!-- user -->
Current layer ({{ layer_version }}):

{{ layer }}

Tokens per section (used / limit):
{% for s in budget %}- {{ s.key }} ({{ s.title }}): {{ s.used }} / {{ s.limit }} ({{ s.left }} left)
{% endfor %}- whole layer: {{ total_used }} / {{ total_limit }} ({{ total_limit - total_used }} left)

Error clusters:
{% for c in clusters %}
## {{ c.cluster_id }}: {{ c.title }}
{{ c.n_emails }} emails, {{ c.n_errors }} errors; likely causes: {{ c.causes }}.
{% for ex in c.examples %}
### {{ c.cluster_id }}, example {{ loop.index }}
Email:
{{ ex.email }}

Reply:
{{ ex.response }}

Reviewer findings:
{% for e in ex.errors %}- {{ e }}
{% endfor %}
Corrected reply:
{{ ex.corrected }}
{% endfor %}{% endfor %}{% if feedback %}
Your previous change list for this iteration was rejected. Reasons:
{% for f in feedback %}- {{ f }}
{% endfor %}Write a new change list that avoids them.
{% endif %}
