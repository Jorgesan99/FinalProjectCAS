# Dataset source

- **Name:** Customer Support Tickets (Tobi-Bueck/customer-support-tickets)
- **URL:** https://huggingface.co/datasets/Tobi-Bueck/customer-support-tickets
- **Revision (commit):** ddf1c81a5475992c4fa6752bf1e8b4e31f07bbeb (last modified 2026-06-28)
- **Downloaded:** 2026-11-23
- **License:** CC BY-NC 4.0 (non-commercial use; attribution required)
- **DOI:** 10.57967/hf/6184
- **Nature:** synthetic helpdesk tickets (no real PII), English and German

## Files (raw, unmodified)

| File | Rows | English rows | Columns | SHA-256 |
|---|---|---|---|---|
| aa_dataset-tickets-multi-lang-5-2-50-version.csv | 28,587 | 16,338 | subject, body, answer, type, queue, priority, language, version, tag_1..tag_8 | f187c090e59581c2bbf3aa1377c8db4dd647464ecf2ae51bf8966e42e0ed6bc0 |
| dataset-tickets-multi-lang-4-20k.csv | 20,000 | 11,923 | subject, body, answer, type, queue, priority, language, tag_1..tag_8 | 9be3bf810584fe01e8e83383e83dfd33f4c3910938ecad03ef151da79d8f0635 |
| dataset-tickets-german_normalized_50_5_2.csv | 13,178 | 0 | subject, body, queue, priority, language | 22580337aed864d8c0485f16a7fe683d48d8adfc3af0cd1a6fe1e240f728735f |
| README.md | – | – | dataset card | 40dcee1ff1ddf2c74a980ebd8c0b2070634e8b4ba0ad02eba58e89edef259810 |

## Labels (largest file)

- **type (4):** Incident, Request, Problem, Change
- **queue (10):** Technical Support, Product Support, Customer Service, IT Support, Billing and Payments, Returns and Exchanges, Service Outages and Maintenance, Sales and Pre-Sales, Human Resources, General Inquiry
- **priority (3):** low, medium, high
- **tags:** up to 8 free-text tags per ticket (tag_1..tag_8)

Raw files must not be edited; cleaned and split data go in `data/processed/`.
