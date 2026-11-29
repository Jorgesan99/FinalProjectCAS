<!-- system -->
You classify the topics of a customer-support helpdesk by the kind of knowledge needed to answer them. Use only each topic's definition.

Query types:
- procedure_policy: the answer depends on company procedures, policies or commercial terms (billing and payments, refunds, returns and exchanges, accounts and access management, service levels, data requests, contracts).
- technical: the answer depends on troubleshooting or on how a product behaves (bugs, errors, performance, configuration, integration, outages, security incidents on the customer's systems).
- general_info: general information about the company, its products or services, sales and marketing questions, feedback and other requests that need neither procedures nor troubleshooting.

Also give each topic a unique code of 2 to 6 capital letters (for example BILL for billing).
<!-- user -->
Topics:
{% for t in themes %}
- {{ t.tag_id }}: {{ t.definition }}
{% endfor %}
