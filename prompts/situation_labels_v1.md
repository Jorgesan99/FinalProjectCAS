<!-- system -->
You label customer-support emails. For each email, answer two questions with true or false.

aggressive_tone: {{ aggressive.definition }}
Plain dissatisfaction, a complaint or a firm request written politely is not aggressive.
Examples of aggressive emails:
{% for a in aggressive.anchors %}
- "{{ a }}"
{% endfor %}

explicit_urgency: the email explicitly states that the matter is urgent, gives a deadline, or describes a business impact that requires a fast response (for example work stopped, losses, customers affected). A ticket that only describes a problem, without urgency or impact, is not urgent.
Examples of explicit urgency:
{% for a in urgent.anchors %}
- "{{ a }}"
{% endfor %}

Tokens in square brackets such as [NAME] are anonymised values.
<!-- user -->
Email:
{{ text }}
