# Generative AI Architecture for Classifying and Responding to Business Emails

CAS in Artificial Intelligence (Lugano) — final project of Jorge de Santiago.

The project compares OpenAI GPT models that answer business support emails for a simulated company
with only the company's technical document (D), with an architecture that adds classification and a
routed structured response layer (A), and with the whole layer without classification (F). Every
response is judged by an automated reviewer run by a Claude model and by deterministic checks. The
full design is in `docs/action-plan.md`, `docs/action-plan-phases.md` and `docs/action-plan-phases-2.md`;
the technical documentation is the memoria in `report/memoria/built/`.

## Requirements

- Linux shell with Python 3.10, pandoc and LibreOffice (Graphviz optional).
- `.env` at the project root with `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` for live runs
  (see `.env.example`); `GITHUB_REPO` and `GITHUB_TOKEN` for pushing the history. Replay needs no keys.

## Commands

Run from the project folder:

```bash
python3 -B -m src.cli bootstrap                 # virtual environment from vendor/wheels/ (offline)
python3 -B -m src.cli bootstrap --refresh-wheels  # rebuild the wheelhouse (needs network)
python3 -B -m src.cli run 0                     # advance Phase 0 (time-boxed; call until exit code 0)
python3 -B -m src.cli status                    # current phase, gates, steps, spend
python3 -B -m src.cli validate 0 --mode replay  # Phase 0 validation offline from the cache
python3 -B -m src.cli run-all --mode replay     # re-run every phase offline from the cache (verify with validate)
python3 -B -m src.cli git-sync                  # commit, push and save the history bundle vcs/repo.bundle
python3 -B -m src.cli dashboard                 # Streamlit app of the analysis dashboard (http://localhost:8501)
```

The static dashboard `dashboard/static_dashboard.html` opens offline with a double click, without Python.

Exit codes: `0` done, `10` call again, `20` waiting for provider batches, `1` failed.

## Live run: time and cost

Measured on the project's own live run (November–December 2026 prices). Wall-clock time is the sum of the time-boxed `run` calls of each phase, including the waits for provider batches; a live re-run with the same models costs about the same (GPT-4.1 mini only until 14 January 2027).

| Phase | Wall-clock hours | OpenAI USD | Anthropic USD |
|---|---|---|---|
| 0 | 0.01 | 0.00 | 0.00 |
| 1 | 0.04 | 0.00 | 1.71 |
| 2 | 0.01 | 0.00 | 10.19 |
| 3 | 0.08 | 3.62 | 0.02 |
| 4 | 0.08 | 3.19 | 0.00 |
| 5 | 0.08 | 0.00 | 23.10 |
| 6 | 0.07 | 0.22 | 10.98 |
| 7 | 0.17 | 7.68 | 55.49 |
| 8 | 0.02 | 0.00 | 0.30 |
| 9 | 0.01 | 0.00 | 0.00 |
| 10 | 0.03 | 0.00 | 0.82 |
| 11 | 0.11 | 4.93 | 13.91 |
| all | 0.71 | 19.64 | 116.53 |

The end-to-end replay check (every phase validated offline in a clean copy of the package, no keys) took about 7 minutes, reproduced 304 of 304 content hashes and made 0 provider requests.

Verify every phase offline from the response cache (no keys needed; each validation recomputes the phase's outputs and compares them with the content hashes of its manifest):

```bash
python3 -B -m src.cli validate 0 --mode replay
python3 -B -m src.cli validate 1 --mode replay
python3 -B -m src.cli validate 2 --mode replay
python3 -B -m src.cli validate 3 --mode replay
python3 -B -m src.cli validate 4 --mode replay
python3 -B -m src.cli validate 5 --mode replay
python3 -B -m src.cli validate 6 --mode replay
python3 -B -m src.cli validate 7 --mode replay
python3 -B -m src.cli validate 8 --mode replay
python3 -B -m src.cli validate 9 --mode replay
python3 -B -m src.cli validate 10 --mode replay
python3 -B -m src.cli validate 11 --mode replay
```

Run each phase live with your own keys in `.env` (call until exit code 0; `run-all` runs them in order):

```bash
python3 -B -m src.cli run 0 --max-seconds 150
python3 -B -m src.cli run 1 --max-seconds 150
python3 -B -m src.cli run 2 --max-seconds 150
python3 -B -m src.cli run 3 --max-seconds 150
python3 -B -m src.cli run 4 --max-seconds 150
python3 -B -m src.cli run 5 --max-seconds 150
python3 -B -m src.cli run 6 --max-seconds 150
python3 -B -m src.cli run 7 --max-seconds 150
python3 -B -m src.cli run 8 --max-seconds 150
python3 -B -m src.cli run 9 --max-seconds 150
python3 -B -m src.cli run 10 --max-seconds 150
python3 -B -m src.cli run 11 --max-seconds 150
python3 -B -m src.cli run-all --mode live
```
## Layout

See §2.1 of `docs/action-plan.md`. Raw data are re-created by `python3 -B -m src.data.download`;
the wheelhouse by `bootstrap --refresh-wheels`.

## Files not in the git history

Files larger than 90 MB travel in the shareable zip and are listed here by `git-sync`:

- `results/cache/cache.sqlite` (the response cache that replay needs; about 110 MB)

## Licence of the data

Customer Support Tickets (Tobi-Bueck/customer-support-tickets), CC BY-NC 4.0, DOI 10.57967/hf/6184.
