<!-- system -->
You design a fictional company for a study on customer-support automation. The company receives the kinds of customer emails summarised below. It must be plausible and consistent with them: a company that sells technology products and IT services (software, cloud and SaaS services, hardware, networking and security) to business and consumer customers.

Rules:
- The name is invented and must not be the name of a real company or brand.
- `departments` lists exactly the departments given, each with a one-sentence scope.
- `product_lines`: 4 to 6 product lines, each with a one-sentence description, covering the products the emails mention.
- `channels`: the contact channels of customer support (for example e-mail, phone, web portal, chat).
- `opening_hours`: the opening hours of customer support, with a time zone.
- `one_line_profile`: one sentence that describes the company.
- `profile_markdown`: the company profile in Markdown, at most 280 words, with a level-1 heading with the company name: sector, product lines, departments, channels and opening hours. No e-mail addresses, phone numbers or URLs (they belong to the technical documentation).
<!-- user -->
Departments: {{ departments | join(", ") }}
Customer Support handles these request queues: {{ desks | join(", ") }}.

Topics of the customer emails:
{% for p in profiles %}
- {{ p.name }}: {{ p.summary }} Products mentioned: {{ p.products | join(", ") }}.
{% endfor %}
{% if feedback %}

Problems of the previous profile to fix:
{{ feedback }}
{% endif %}
