# Live demo: one email, one reply, one review

A one-page Streamlit app that shows the project's process on a single email with live API calls:

1. **New email** draws a random English test email (the 261 natural test emails and the 55 emails of the
   stress set, from `results/results.sqlite`). A specific email can be opened by its key, for example the
   demo-script emails `T012668`, `T018030` and `ST017458`.
2. Two drop-down menus choose the **model** (GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna, GPT-6 Sol) and the
   **architecture**:
   - *Document only* (D): the company's technical document and the email;
   - *Document + classification and routed structured layer* (A): the document, the global guidelines and forms
     of the structured layer, and the layer sections of the topics and situations that the classifier predicted
     for the email;
   - *Document + whole structured layer* (F): the document and the whole layer.
3. **Generate answer** sends the request to the OpenAI model and shows the reply, its fields (escalation,
   information requested, guidance items applied), the time, the tokens and the cost. The prompt that GPT
   received can be opened under the reply.
4. **Review answer** sends the reply to the Claude reviewer, which scores it from 1 to 5 on the seven criteria of
   the rubric (factual accuracy, precision, completeness, handling, courtesy, professionalism, overall) and lists
   the errors and the claims that the documentation does not support. The page shows the endpoints computed in
   code as in the evaluation: acceptable (overall >= 4, factual accuracy >= 4, no critical error), defect-free
   and the quality index QI (mean of the six dimension scores), and, under an expander, the reviewer's analysis
   and corrected reply.

Under the review, an expander shows the same email with the same configuration in the project's test run (its
reply and scores), and a table compares the replies generated for the current email in the session.

## Same requests as the test run

The page uses the pipeline's own code: `src.generate.generator.request` with the frozen base prompt
(`generator_base_v1`), the final layer version (`v2`, `knowledge/final.json`), the configuration's reasoning
effort and output cap and the JSON schema; the technical check of a reply with at most one regeneration; and
`src.evaluate.reviewer.review_request` with the frozen reviewer of Phase 5 (`claude-sonnet-5-5`, rubric
`reviewer_v1`, `results/phase05/frozen.json`), then `normalise` and `endpoints`. For an A configuration, the
routing is the one its router produced for the email in the test run (stored in `results/results.sqlite`), so A
is available with GPT-4.1 mini, GPT-5.4 mini and GPT-6 Luna (the project has no A run with GPT-6 Sol).

The only differences from the test run are the processing mode and the cache: every call is a synchronous
standard request (no Flex, no Batch) and never uses or fills the response cache, so every press of a button is a
real API call. The demo writes nothing to the project folder (no cache entry, no call-log line, no result) and
its spend is not counted in the project's budget.

The offline tests in `tests/live_demo/` check this without calling any API: the demo's generation requests have
the cache keys of the stored first-attempt replies of all 11 configurations it offers (the key covers the
provider, model, prompt version, rendered prompt, schema and parameters), its review requests have the keys of
the stored reviews, the page runs end to end with the stored replies in place of the API, no key is shown, and
the cache, the call log and `results.sqlite` are unchanged.

```bash
python -B -m pytest tests/live_demo -p no:cacheprovider -q
```

## Launch

**Windows:** double-click `run_live_demo.bat` in the project folder. The first run creates a Python virtual
environment in `%LOCALAPPDATA%\cas-live-demo` and installs the packages of `dashboard/live_demo_requirements.txt`
(a few minutes, internet needed); later runs start at once. The page opens in the browser at
`http://localhost:8502`; close the black window to stop it. It needs Python 3.10 or newer
(`winget install -e --id Python.Python.3.12` if it is missing) and `.env` in the project folder with
`OPENAI_API_KEY` and `ANTHROPIC_API_KEY`. To reinstall the packages, delete `%LOCALAPPDATA%\cas-live-demo`.

**Any other system**, from the project folder, in an environment with the packages of
`dashboard/live_demo_requirements.txt` (the project's virtual environment has them):

```bash
python -m streamlit run dashboard/live_demo.py --server.port 8502 --server.address localhost --client.toolbarMode minimal
```

The keys are read from `.env` at the project root and are never shown, printed or logged; the page shows only
whether each key was found.

## Cost per press (standard prices of `configs/prices.yaml`)

Measured on the test run's token counts, without the provider's prompt cache:

| Call | Cost |
|---|---|
| Generate answer, GPT-6 Luna (D, A, F) | about USD 0.002 |
| Generate answer, GPT-4.1 mini | about USD 0.006–0.009 |
| Generate answer, GPT-5.4 mini | about USD 0.013–0.018 |
| Generate answer, GPT-6 Sol (D, F) | about USD 0.03–0.05 |
| Review answer (Claude Sonnet 5.5) | about USD 0.09 for the first review, about USD 0.02 for reviews within 5 minutes of the last one (prompt cache) |

A demo of ten emails with a reply and a review each costs about USD 0.5–1. The page shows the cost of every call
and the total of the session.

## Files

- `dashboard/live_demo.py`: the page.
- `src/demo/live.py`: email pool, configurations, requests, calls, review parsing and stored test-run outcomes.
- `dashboard/live_demo_requirements.txt`: the packages of the page.
- `run_live_demo.bat`: Windows launcher.
- `tests/live_demo/test_live_demo.py`: the offline tests.
