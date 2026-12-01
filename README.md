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
python3 -B -m src.cli run-all --mode replay     # reproduce every phase offline
python3 -B -m src.cli git-sync                  # commit, push and save the history bundle vcs/repo.bundle
python3 -B -m src.cli dashboard                 # Streamlit app of the analysis dashboard (http://localhost:8501)
```

The static dashboard `dashboard/static_dashboard.html` opens offline with a double click, without Python.

Exit codes: `0` done, `10` call again, `20` waiting for provider batches, `1` failed.

## Layout

See §2.1 of `docs/action-plan.md`. Raw data are re-created by `python3 -B -m src.data.download`;
the wheelhouse by `bootstrap --refresh-wheels`.

## Files not in the git history

Files larger than 90 MB travel in the shareable zip and are listed here by `git-sync`:

- (none)

## Licence of the data

Customer Support Tickets (Tobi-Bueck/customer-support-tickets), CC BY-NC 4.0, DOI 10.57967/hf/6184.
