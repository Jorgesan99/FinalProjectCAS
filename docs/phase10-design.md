### Phase 10 — Report, presentation and deliverables

**Objective:** a complete final report, the material for the live presentation (where the project is assessed) and a reproducible package that delivers everything promised in the proposal. The report and the presentation carry one main message, built on the pre-registered results and on an exploratory analysis of the same test results:
- model generation matters more than any structure added to the prompt;
- within the same generation, a lower-cost model with the whole structured layer gives at least as many usable replies as the stronger model with the document only, at a lower total cost, while the stronger model keeps more flawless replies;
- routing by classification does not pay at this layer size.

The wording of every exploratory result comes from the rule-based statements of step 1.

**Entry requirements**
- Gates 8 and 9 = pass.
- `results.sqlite` with the Phase 7 and Phase 8 tables; the project log, the action plan, every phase output, the CAS guide if available.

**Steps**
1. **Exploratory analysis** (`src/analysis/exploratory.py`; no model calls). This step adds comparisons of the test results that are not in `configs/analysis_plan.yaml`. They are computed after the confirmatory analysis and labelled *exploratory* in every table, figure, report section, slide, speaker note and answer that uses them. They never change a pre-registered verdict, and `analysis_plan.yaml`, `verdicts.json` and every Phase 7–8 output stay unchanged.
   - **Data and methods:**
     - natural test emails, with the stress set reported separately;
     - the layer versions of the confirmatory analysis (the final layer for A); system errors count as not acceptable;
     - the Phase 7 methods: paired bootstrap by ticket (10,000 resamples, fixed seed) for differences and ratios; exact McNemar for `acceptable` and `defect_free`; Wilcoxon signed-rank for QI and JIS;
     - non-inferiority at the pre-registered margins (−5 pp; −0.15 QI);
     - Holm correction within the exploratory family, with raw and adjusted p-values reported.
   - **Model generation:**
     - every GPT-6 Luna configuration with company knowledge (D-6L, A-6L v1 and final, F-6L) against every GPT-4.1 mini and GPT-5.4 mini configuration, on `acceptable`, `defect_free`, QI, JIS and the total cost per email under the base cost model;
     - dominance table: a pair is *dominated* when the older-generation configuration is better on no endpoint and costs more;
     - family contrasts: D-6L vs A-4.1m (final) and D-6L vs A-5.4m (final), on `acceptable` and `defect_free`. These compare GPT-6 Luna without the layer with the older models with the architecture.
   - **Within the GPT-6 generation,** on every endpoint:
     - D-6L vs D-6S: the model-power gap without the layer;
     - F-6L vs D-6L: the effect of the whole layer;
     - F-6L vs D-6S: superiority and non-inferiority;
     - A-6L (final) vs D-6S: non-inferiority;
     - the gap-closure ratio of F-6L and of A-6L (final), with bootstrap CI, on every endpoint where the lower bound of the gap D-6S − D-6L is above 0. Elsewhere the table states that there is no gap to close.
   - **Tokens and reasoning,** per configuration, from the `responses` table:
     - the reasoning effort;
     - mean input, cached, output and reasoning tokens per reply, and the visible output (output minus reasoning);
     - API cost per reply, as spent and at the common price basis.
   - **Cost:**
     - API cost and total cost per email of F-6L, A-6L (final), D-6L and D-6S, under the base cost model and the Phase 8 sensitivity scenarios (rank range);
     - the ratios F-6L / D-6S of API cost and of total cost.
   - **Statements:** `exploratory_statements.json` turns every contrast into one sentence by fixed rules:
     - *better* when superiority is significant after Holm;
     - *not worse than* when non-inferiority holds at its margin without significant superiority;
     - *not significantly different, non-inferiority not shown* when neither holds and the difference is not significant;
     - *worse* when the difference is significant in the other direction.

     These sentences, with their numbers, are the only wording of exploratory results allowed in the report, the memoria, the deck, the speaker notes and the question bank.
   - **Refined hypothesis:** the text in `configs/experiments.yaml` (`exploratory.refined_hypothesis`): "Within the same model generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost."
     - It is presented as the conclusion of the exploratory analysis and as the hypothesis for a new pre-registered study, never as the hypothesis tested in Phase 7.
     - Its support line is generated from the statements of F-6L vs D-6S on `acceptable` and on total cost per email.
   - **Outputs:**
     - `report/analysis/exploratory.json`, `exploratory_contrasts.csv`, `generation_dominance.csv`, `tokens_by_config.csv` and `exploratory_statements.json`;
     - tables `p10_exploratory_contrasts`, `p10_generation_dominance` and `p10_tokens` in `results.sqlite`;
     - figure `report/figures/p10_generation.png`: acceptable and defect-free rate against total cost per email, one point per configuration, coloured by model generation;
     - figure `p10_within_gpt6.png`: D-6L, A-6L (final), F-6L and D-6S on the four endpoints, with CIs;
     - figure `p10_tokens.png`: tokens per reply by configuration, with the reasoning tokens shown apart.
2. **Dashboard view:** the Phase 9 builder adds the view **Within-generation comparison (exploratory)** to `dashboard/static_dashboard.html` and `dashboard/app.py`.
   - It holds the two comparison figures of step 1 in interactive form, the dominance table, the tokens table and the statements, and reads only the `p10_*` tables.
   - The dashboard files are shared outputs, verified against the manifest of the latest phase that built them, as for the memoria. Every Phase 9 view stays unchanged.
3. **Report structure** (default, or the CAS guide's):
   1. Abstract: the question, the method, the pre-registered verdict and the main exploratory finding, labelled as such, in that order
   2. Introduction and motivation
   3. Related work (LLMs in customer support, retrieval-augmented generation, LLM-as-a-judge)
   4. Hypothesis and objectives: the pre-registered hypotheses H1–H7, as written before the test
   5. Data
   6. System architecture
   7. Methodology:
      - splits and blocks; configurations; reasoning effort per configuration;
      - the technical document and the structured layer;
      - the methodological choices that differ from the proposal, and their reasons;
      - automated evaluation and judge-independent checks;
      - endpoint and sample-size rules; the revision loop; statistics;
      - the exploratory analysis, and how it is kept apart from the confirmatory one
   8. Results:
      - 8.1 pre-registered results: every confirmatory test and the overall verdict;
      - 8.2 exploratory analysis: model generation; within GPT-6; tokens and cost
   9. Discussion:
      - why the pre-registered hypothesis is not supported on flawless replies (the persistent errors come from generation);
      - why model generation dominates;
      - how much of the within-generation gap the whole layer closes;
      - why routing does not pay at this layer size;
      - what the results mean for a company
   10. Limitations:
       - the exploratory analysis was defined after the test results were known;
       - reasoning effort is not matched between GPT-6 Luna and GPT-6 Sol;
       - synthetic data and a simulated company;
       - the automated reviewer;
       - one test run;
       - the GPT-4.1 shutdown
   11. Business implications
   12. Conclusion: the pre-registered verdict, the main message and the refined hypothesis
   13. References
   14. Appendices: prompts, rubric, technical document, final layer, changelog, reliability study, human calibration if available, model roles and usage, tokens per reply, reproducibility instructions
4. **Build on the memoria:**
   - the technical content (data, architecture, methodology, results, business implications, limitations) comes from the memoria sections, so it is not written twice;
   - `src/report/draft.py` (utility model) drafts the framing sections (abstract, introduction, related work, discussion, conclusion) from the memoria, the log, the findings and the exploratory statements; each is a versioned Markdown file in `report/sections/`;
   - numbers, tables and figures are placeholders filled by `build_report.py` from the result files;
   - **model roles and usage** (appendix): built from the call log by role (generation under test, classification, evaluation, utility tasks, drafting);
   - **memoria:**
     - section 10 gains the part **Exploratory analysis**, rendered from the Phase 10 memoria step on: method, the exploratory family, the statements, the three figures and the refined hypothesis;
     - section 12 (limitations and conclusions) holds the pre-registered verdict, the main message, the refined hypothesis and the limitations of step 3;
     - the final build is delivered on its own as the technical documentation.
5. **References:**
   - the dataset (DOI 10.57967/hf/6184, licence CC BY-NC 4.0), model documentation with access dates and methodological sources, in a versioned `report/references.bib`;
   - a script checks that every citation key used exists and tries to resolve every DOI or URL; unresolved items are listed in the log.
6. **Assemble** the report into Word (.docx) and PDF with figures, tables and captions (`src/report/build_report.py`, run in the scratch directory, outputs copied in).
7. **Presentation material** (`src/report/presentation.py`, utility model for the drafts; every number through placeholders):
   - **Main message** (the opening of the talk and slide 2): "Model generation matters more than any structure added to the prompt; within the same generation, a lower-cost model with complete structured company guidance gives at least as many usable replies as the stronger model, at a lower total cost." Under it:
     - three headline numbers from the statements: usable replies of GPT-6 Luna with the whole layer vs GPT-6 Sol; total cost per email of the same pair; usable replies of GPT-6 Luna without the layer vs GPT-4.1 mini with the architecture;
     - one line with the pre-registered verdict.
   - **Slide content** `presentation/deck.md`: 13 slides for a 15-minute talk, adjusted to the CAS guide if it sets a length:
     1. Problem and question: can company structure let a cheaper model replace a stronger one?
     2. The answer: the main message, the exploratory label and the pre-registered verdict line
     3. Data and the simulated company
     4. System and configurations: model generations and tiers, reasoning effort, document only, whole layer, classification with a routed layer
     5. Evaluation: the automated reviewer and its reliability, judge-independent checks, endpoints
     6. Pre-registered test: the hypothesis as written before the test, the strict endpoint chosen by rule, the verdict (not supported) and where the gap lies (flawless replies)
     7. Finding 1: model generation matters more than structure (`p10_generation.png`, dominance)
     8. Finding 2: within GPT-6, GPT-6 Luna with the whole layer vs GPT-6 Sol (`p10_within_gpt6.png`, gap closure)
     9. Finding 3: tokens and cost (tokens and reasoning per reply, API cost, total cost with review time, sensitivity; `p10_tokens.png`)
     10. Finding 4: routing by classification does not pay at this layer size (H4, break-even size); the layer revision and consistency in one line each
     11. Limitations
     12. Business implications: the lower-cost model with the whole layer; automatic sending; orchestrator; information control
     13. Conclusion and refined hypothesis, for confirmation in a new pre-registered study

     Slides 2 and 7–9 carry the label "exploratory analysis". Slides 6 and 13 both state the pre-registered verdict.
   - **Deck** `presentation/deck.pptx`, built with python-pptx from the slide content and the report figures, with speaker notes on every slide, and a PDF copy (LibreOffice in the scratch directory).
   - **Speaker notes** `presentation/speaker_notes.md`. The notes of slides 2 and 13 explain that the main message comes from an exploratory analysis of the same test results, and that the pre-registered verdict is shown unchanged.
   - **Question bank** `presentation/question_bank.md`: 30–40 questions an examiner is likely to ask live, each with a short answer, its numbers and the slide or dashboard view that shows it.
     - Themes: motivation; data and synthetic emails; design choices (GPT models under test and Claude as judge, automated evaluation in place of manual review, the document given to the baseline, reasoning effort per configuration); validity (judge reliability, ceiling, overfitting, statistics); pre-registered results and the exploratory analysis; results; tokens and cost; limitations; business use; future work.
     - It always includes: "Was the within-generation claim your hypothesis from the start?"; "Why is the pre-registered hypothesis not supported?"; "Did you compare GPT-6 Luna and GPT-6 Sol at the same reasoning effort?"; "How many tokens does each reply use, and what decides the cost?"; "Is GPT-6 Luna better than GPT-6 Sol?"; "Why is the whole layer better than classification with a routed layer?"; "Do many exploratory comparisons not inflate false positives?".
   - **Demo script** `presentation/demo_script.md`: a 3–5-minute walk-through of the static dashboard (overview, the within-generation view, cost vs quality) and the case explorer, with three test emails chosen by rule:
     - one where GPT-6 Luna with the whole layer is acceptable and GPT-6 Sol is not;
     - one where both are acceptable;
     - one with an aggressive customer or a request for another department.
8. **Reproducibility package:**
   - README with one command per phase and `run-all`, in `replay` and `live` mode, with the expected run time and cost of a live run;
   - pinned requirements, configs, seeds and the manifests with content hashes;
   - the API response cache (responses and request hashes);
   - environment details and known limits (GPT-4.1 shutdown).
9. **End-to-end replay check:** `run-all --mode replay` in a clean copy, with a fresh virtual environment and no keys. It must reproduce every content hash in the manifests (data, tables, statistics, exploratory analysis, report and presentation numbers, rendered memoria) and make zero requests to the model providers.
10. **Package for sharing:** a zip of the project without `.env`, the virtual environment, `.git/` and `_to_delete/`, with the processed data, the download script and the history bundle `vcs/repo.bundle` (the licence allows non-commercial redistribution with attribution). `git-sync` commits and pushes the history first.
11. **Deliverables checklist** against the proposal: reproducible prototype, prepared dataset, documented knowledge base, evaluation dashboard, report and presentation.

**Considerations**
- The report and the presentation are in English.
- The pre-registered hypothesis, the confirmatory tests and the overall verdict are reported exactly as computed in Phases 7 and 8. The main message comes from the exploratory analysis of the same test results. It is labelled as exploratory wherever it appears and is never described as the hypothesis tested in Phase 7.
- Exploratory wording follows the statements: "better" only for significant superiority, "at least as many" or "not worse than" only where non-inferiority holds. A difference that is not significant is never written as equality.
- Reasoning effort was fixed per configuration before the test (minimum for the small models, default for GPT-6 Sol). The methodology, the deck and the question bank state this, with the reasoning tokens per reply.
- The automated reviewer is presented as a design decision, with its reliability evidence, its status (pass or degraded), the judge-independent results and the human calibration if available.
- The methodological choices that differ from the proposal (automated evaluation; the company document given to the main baseline, with D0-6L as the proposal's reference comparison) are explained in the methodology, in the deck and in the question bank.
- The question bank prepares the author for the live questions, which are part of the assessment.

**Success criteria:** report complete and internally consistent; the exploratory analysis reproducible and labelled; presentation material complete, with the main message and traceable numbers; the package re-runs from the README; every deliverable present.

**Outputs (final)**

| Output |
|---|
| `report/final_report.docx` and `.pdf` |
| `report/memoria/built/CAS_project_memoria.docx` and `.pdf` |
| `report/analysis/exploratory.json`, `exploratory_contrasts.csv`, `generation_dominance.csv`, `tokens_by_config.csv`, `exploratory_statements.json`; `report/figures/p10_*.png`; tables `p10_*` in `results.sqlite` |
| `dashboard/static_dashboard.html` and `dashboard/app.py` with the within-generation view |
| `presentation/deck.pptx` and `.pdf`, `deck.md`, `speaker_notes.md`, `question_bank.md`, `demo_script.md` |
| `README.md`, `requirements.txt`, `configs/`, `results/manifests/`, `results/cache/` |
| `CAS-final-project.zip`, the git history (GitHub repository and `vcs/repo.bundle`) |
| Deliverables: prototype (`src/`), dataset (`data/processed/`), knowledge base (`knowledge/`), dashboard (`dashboard/`) |
| `results/gates/phase10.json` = pass |

**Validation tests and exit gate**
- `test_exploratory`: every exploratory table, statement and figure recomputes from `results.sqlite` with the same seed; the Holm adjustment covers the whole exploratory family; `analysis_plan.yaml`, `verdicts.json` and the Phase 7–8 outputs equal their manifests.
- `test_exploratory_labels`: every report section, slide, speaker note and question-bank answer that uses an exploratory number carries the exploratory label; no exploratory result is labelled confirmatory.
- `test_statement_wording`: every sentence about an exploratory contrast in the report, the memoria, the deck, the notes and the question bank matches its rule-based statement.
- `test_dashboard_exploratory`: the within-generation view exists in the static HTML (offline) and in the app; its numbers equal the `p10_*` tables; every Phase 9 view and its numbers are unchanged.
- `test_report_sections`: every section exists and is non-empty; figure and table references resolve.
- `test_report_numbers`: the numeric traceability check passes on the whole report.
- `test_references`: every citation in the text is in the reference list and vice versa; dataset licence and DOI present.
- `test_presentation`:
  - the deck builds (.pptx and .pdf) with 13 slides in the order of step 7;
  - slide 2 holds the main message with the exploratory label and the pre-registered verdict line; slides 6 and 13 state the overall verdict;
  - every slide has speaker notes; every figure used exists;
  - every number in the deck, the notes and the question bank matches a table value;
  - the question bank covers every theme of step 7 and contains its required questions;
  - the three demo emails exist in the case explorer and meet their selection rules.
- `test_replay_end_to_end`: 100% of the content hashes reproduced; zero provider requests.
- `test_package`: no `.env`, no keys (secret scan), no virtual environment; README commands run.
- `test_deliverables`: every checklist item exists at its path.
- `test_length`: within the CAS guide's limits, if a guide is provided.
- `test_memoria`.
- Gate = all pass.

**Auto-fix:** regenerate failing sections or slides with the failing test's message (a wording failure is regenerated with the statement to use); fix broken references; if a length limit is exceeded, shorten the framing sections first and move detail to the appendices.
