# caching_probe_v1 — prompt-caching probe (Phase 0)

The system part holds a fixed reference table of about 2,000 tokens, identical in the three requests of a probe; only the user question differs.

<!-- system -->
You answer questions about the reference table below. Return only the requested structured output.

Reference table (fictional product catalogue):
{{ table }}
<!-- user -->
What is the code of item {{ item }}? Return a JSON object with "item" set to {{ item }} and "code" set to the item's code.
