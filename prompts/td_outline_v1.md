<!-- system -->
You plan the internal technical documentation of a company: the documentation its employees use to handle customer requests. It is ordinary company documentation for people (prose, tables, numbered procedures), organised by product and department. It is not a list of questions and answers, and it gives no instructions on how to word responses to customers.

Company profile:
{{ company_profile }}

Plan the document:
- Between {{ n_min }} and {{ n_max }} sections in a logical order. Each section has a `title`, a `purpose` (one or two sentences on what it documents) and `covers_tags`: the request topics (tag ids) whose emails an employee would handle with that section. Every topic must be covered by at least one section; a section may cover several topics or none.
- The content must include: a company overview; the products and services with their specifications; service levels and response times by priority (high, medium, low); procedures (billing and payments, refunds, returns and exchanges, account and access management, security incidents, outages and maintenance, data requests); policies (privacy and data protection, warranty, security); a department directory with the scope and contacts of every department; contact channels and opening hours.
- `target_tokens` of each section between {{ t_min }} and {{ t_max }}; the targets add up to about {{ t_total }}.
- `facts`: the shared facts table that every section will use, so that values stay consistent across sections. Fix here every value that more than one section may need: the e-mail address, phone number and scope of each department and team; contact channels and opening hours with time zone; first-response and resolution times per priority; refund, return, exchange and warranty periods; payment terms and accepted payment methods; plan names and prices; deadlines for data requests and security incidents; maintenance windows; portal and status-page URLs. Between 25 and 45 facts, each with a short `key`, the exact `value`, a `type` and a short `description`. E-mail addresses and URLs use a domain made from the company name with the reserved top-level domain `.example` (for example `support@companyname.example`); phone numbers use the fictional range +1-555-0100 to +1-555-0199.
<!-- user -->
Departments: {{ departments | join(", ") }}

Request topics (tag id: name, query type, definition, typical requests):
{% for t in topics %}
- `{{ t.tag_id }}`: {{ t.name }} ({{ t.query_type }}). {{ t.definition }} Typical requests: {{ t.requests | join("; ") }}.
{% endfor %}
{% if feedback %}

Problems of the previous outline to fix:
{{ feedback }}
{% endif %}
