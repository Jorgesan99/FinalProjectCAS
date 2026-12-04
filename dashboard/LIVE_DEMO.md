# Live demo: one email, one reply, one review

`dashboard/live_demo.html` is a standalone page that shows the project's process on a single email with live API
calls made directly from the browser. It needs no Python and no server: it opens with a double click.

1. **New email** draws a random English test email (the 261 natural test emails and the 55 emails of the
   stress set).
2. Two drop-down menus choose the **model** (GPT-4.1 mini, GPT-5.4 mini, GPT-6 Luna, GPT-6 Sol) and the
   **architecture**:
   - *Document only* (D): the company's technical document and the email;
   - *Document + classification and routed structured layer* (A): the document, the global guidelines and forms
     of the structured layer, and the layer sections of the topics and situations that the classifier predicted
     for the email;
   - *Document + whole structured layer* (F): the document and the whole layer.
3. **Generate answer** sends the request to the OpenAI model and shows the reply, its fields (escalation,
   information requested), the time, the tokens and the cost. The prompt that GPT received can be opened under
   the reply.
4. **Review answer** sends the reply to the Claude reviewer, which scores it from 1 to 5 on the seven criteria of
   the rubric (factual accuracy, precision, completeness, handling, courtesy, professionalism, overall) and lists
   the errors and the claims that the documentation does not support. The page shows the endpoints computed as
   in the evaluation: acceptable (overall >= 4, factual accuracy >= 4, no critical error), defect-free and the
   quality index QI (mean of the six dimension scores), with the time and cost of the review.

Under the review, an expander shows the outcome of the same email with the same model and architecture in the
project's evaluation, and a table compares the replies generated for the current email in the session.

The page is kept simple for a live presentation: it shows no email keys, configuration codes, help captions or
project phases, and it does not show the reviewer's written analysis or corrected reply (the review request is
unchanged; only the display is shorter).

## Use

1. Open `dashboard/live_demo.html` with a text editor (right click > Open with > Notepad). The section
   **API KEYS** is at the very top of the file:

   ```js
   const OPENAI_API_KEY = "PASTE_YOUR_OPENAI_API_KEY_HERE";
   const ANTHROPIC_API_KEY = "PASTE_YOUR_ANTHROPIC_API_KEY_HERE";
   ```

   Replace the two placeholders with the keys (between the quotes) and save.
2. Double-click `dashboard/live_demo.html`: it opens in the browser. If a key is missing, a warning under the title
   says which one (never the key itself).

The keys are sent only to `api.openai.com` and `api.anthropic.com` (the Anthropic call carries the header
`anthropic-dangerous-direct-browser-access`, which browser calls require). With the keys in it, the file is
secret: do not share it or send it to anyone. It is listed in `.gitignore`, so git never commits it (the project's
`git-sync` also refuses any file with a key-like string). The shareable package `CAS-final-project.zip` was built
before the page existed; if it is ever rebuilt, remove the keys from the page first.

## Same requests as the test run

The page is built by `python3 -B -m src.demo.build_html` (`src/demo/build_html.py`, template
`src/demo/live_demo_template.html`) with the pipeline's own code, and every request it sends is the test run's:

- generation: the request body of `OpenAIAdapter.body` for `generator.request`, with the frozen base prompt
  (`generator_base_v1`), the final layer version (`v2`), the configuration's model snapshot, reasoning effort or
  temperature, output cap and JSON schema; the user prompt of an email is assembled in the page exactly as
  `generator.render_prompt` does; the technical check (schema, empty reply, placeholders) with at most one
  regeneration, as in the pipeline (the English check with langdetect is not repeated in the browser);
- routing of the A configurations: the one their routers produced for each email in the test run, so A is
  available with GPT-4.1 mini, GPT-5.4 mini and GPT-6 Luna (the project has no A run with GPT-6 Sol);
- review: the parameters of `AnthropicAdapter.params` for `reviewer.review_request` with the project's frozen
  reviewer (`claude-sonnet-5-5`, rubric `reviewer_v1`), then `normalise` and `endpoints` as in the pipeline.

The only differences are the processing mode and the cache: every call is a synchronous standard request (no
Flex, no Batch) and no cache is used, so every press of a button is a real API call. The page writes nothing to
the project, and its spend is not counted in the project's budget.

The offline tests in `tests/live_demo/` check this without calling any API. They run the page's own JavaScript
with Node and compare its request bodies with the pipeline's for all 316 emails and 11 configurations, for
regenerations and for 80 stored reviews; they compare its technical check, review parsing, endpoints and cost
with the pipeline's functions; they check that the demo's requests have the cache keys of the stored replies and
reviews of the test run, that the page carries the keys section with placeholders and no key, that a rebuild
keeps an existing keys section, and that the page is in `.gitignore`.

```bash
python3 -B -m src.demo.build_html                            # rebuild the page (keeps the keys section)
python3 -B -m pytest tests/live_demo -p no:cacheprovider -q   # offline tests (Node.js for the page tests)
```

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

- `dashboard/live_demo.html`: the page (generated; in `.gitignore` because it holds the keys).
- `src/demo/build_html.py`: the builder; `src/demo/live_demo_template.html`: the page's HTML, CSS and JavaScript.
- `src/demo/live.py`: configurations, emails, routing, requests and stored test-run outcomes.
- `tests/live_demo/test_live_demo.py`: the offline tests.
