"""Build `dashboard/live_demo.html`: the live demo as one standalone HTML page.

The page shows the project's process on one email at a time and calls the OpenAI and Anthropic APIs directly from
the browser (synchronous standard requests: no Batch, no Flex, no cache, no Python and no server). It opens with
a double click.

Everything the page sends is prepared here with the project's own code, so its requests are those of the test run:

* per configuration, the request body of `OpenAIAdapter.body` without the messages: model snapshot, output cap of
  the first attempt and of the regeneration, reasoning effort or temperature, JSON schema and prompt-cache key;
* the system prompt of each architecture (identical for every email of a configuration), the user templates, the
  regeneration note and the layer sections of the final layer version, from which the page assembles the user
  prompt of an email exactly as `generator.render_prompt` does; the routing of the A configurations (the one their
  routers produced for each email in the test run);
* the reviewer's Anthropic parameters (`AnthropicAdapter.params`: model, output cap, cached system prompt with the
  rubric and the technical document, output schema) and its user template;
* the test emails, the canonical placeholders of the technical check, the standard prices and the stored test-run
  outcome of every configuration and email.

`tests/live_demo` runs the page's own JavaScript with Node and checks that the bodies it builds equal the
pipeline's for every email and configuration, and its review bodies those of the stored reviews.

The two API keys go in the marked section at the top of the page, pasted by the author. The page is listed in
`.gitignore`, so a copy with keys is never committed. When the page already exists, the builder keeps that
section as it is, without reading the values.

Run from the project folder: `python3 -B -m src.demo.build_html`
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from src import config
from src.demo import live as L
from src.evaluate import reviewer as rv
from src.generate import generator as gen
from src.io_safe import overwrite_in_place, write_new
from src.knowledge import layer as lay
from src.llm import AnthropicAdapter, OpenAIAdapter, _price_entry
from src.prompts import load

KEYS_START = "// ===== API KEYS: START ====="
KEYS_END = "// ===== API KEYS: END ====="
DEFAULT_KEYS = f"""{KEYS_START}
// Paste your two API keys between the quotes below, save this file and open (or reload) it in the browser.
// The keys stay in this file on your computer and are sent only to api.openai.com and api.anthropic.com.
// With the keys in it, this file is secret: do not share it. It is listed in .gitignore, so git never commits
// it, and `python3 -B -m src.demo.build_html` rebuilds the page keeping this section as it is.
const OPENAI_API_KEY = "PASTE_YOUR_OPENAI_API_KEY_HERE";
const ANTHROPIC_API_KEY = "PASTE_YOUR_ANTHROPIC_API_KEY_HERE";
{KEYS_END}"""
KEYS_MARK = "/*__KEYS__*/"
DATA_MARK = "__DATA_JSON__"
SIMPLE_VAR = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def template_path() -> Path:
    return config.path("src", "demo", "live_demo_template.html")


def output_path() -> Path:
    return config.path("dashboard", "live_demo.html")


def _simple(tpl: str) -> str:
    """A template the page can fill by plain substitution: only {{ name }} variables, no other Jinja syntax."""
    rest = SIMPLE_VAR.sub("", tpl)
    if "{%" in tpl or "{{" in rest or "{#" in tpl:
        raise ValueError("template with Jinja syntax beyond simple variables")
    return tpl


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def data() -> dict:
    emails = L.emails()
    keys = list(emails)
    e1, e2 = emails[keys[0]], emails[keys[-1]]
    prices = L.prices()

    configs, systems = {}, {}
    for cid in L.offered():
        kind = gen.kind_of(L.configurations()[cid])
        r0, r0b = L.generation_request(cid, e1), L.generation_request(cid, e2)
        r1 = L.generation_request(cid, e1, 1, "x")
        if r0.system != r0b.system:
            raise ValueError(f"{cid}: the system prompt depends on the email")
        b0, b1 = OpenAIAdapter.body(r0), OpenAIAdapter.body(r1)
        body = {k: v for k, v in b0.items() if k != "input"}
        same = lambda b: {k: v for k, v in b.items() if k not in ("input", "max_output_tokens")}  # noqa: E731
        if same(b0) != same(b1):
            raise ValueError(f"{cid}: the regeneration changes more than the output cap")
        if systems.setdefault(kind, r0.system) != r0.system:
            raise ValueError(f"{cid}: the system prompt of {kind} differs between configurations")
        arch, mk = cid.split("-", 1)
        configs[cid] = {"arch": arch, "model_key": mk, "kind": kind, "layer": L.layer_version(cid), "model": r0.model,
                        "effort": L.effort_label(cid), "body": body,
                        "caps": [b0["max_output_tokens"], b1["max_output_tokens"]]}

    kn = L.knowledge(L.final_layer())
    taxonomy = kn.taxonomy
    rev_req = L.review_request(e1, "x")
    rev_params = AnthropicAdapter.params(rev_req)
    if AnthropicAdapter.params(L.review_request(e2, "y"))["system"] != rev_params["system"]:
        raise ValueError("the reviewer's system prompt depends on the email")
    fr = L.frozen_reviewer()
    models_used = sorted({c["model"] for c in configs.values()} | {rev_req.model})

    return {
        "company_name": kn.company_name,
        "base_version": L.base_version(),
        "layer_version": L.final_layer(),
        "attempts": int(L.exp_cfg()["generation"]["attempts"]),
        "models": [{"key": k, "name": n} for k, n in L.MODELS],
        "architectures": [{"key": k, "name": n, "note": L.ARCH_NOTES[k]} for k, n in L.ARCHITECTURES],
        "unavailable": {L.config_id(a, m): L.availability(a, m)[1] for a, _ in L.ARCHITECTURES for m, _ in L.MODELS
                        if not L.availability(a, m)[0]},
        "configs": configs,
        "systems": systems,
        "templates": {
            "email": _simple(load(L.base_version())[1]),
            "user": {kind: _simple(load(gen.TEMPLATES[kind])[1]) for kind in systems},
            "retry_note": _simple(gen.retry_note("{{ reason }}")),
            "review_user": _simple(load(fr["reviewer_prompt"])[1]),
        },
        "section_order": list(kn.keys),
        "layer_sections": {k: kn.section(k) for k in kn.keys if k.startswith(("tag:", "situation:"))},
        "no_section": "(no topic or situation section)",
        "tag_prompt_names": {x["tag_id"]: gen.tag_name(kn, x["tag_id"]) for x in taxonomy},
        "situation_prompt_names": {s: gen.situation_name(kn, s) for s in kn.sit_codes},
        "tag_names": {x["tag_id"]: x["name"] for x in taxonomy},
        "situation_names": dict(lay.SITUATION_NAMES),
        "routing": {cid: {k: [r["tags"], r["situations"]] for k, r in L.routing(cid).items()}
                    for cid, c in configs.items() if c["kind"] == "arch"},
        "placeholders": sorted(gen.canonical_placeholders()),
        "review": {"model": rev_req.model, "rubric": fr["reviewer_prompt"],
                   "params": {k: v for k, v in rev_params.items() if k != "messages"},
                   "always_critical": sorted(rv.ALWAYS_CRITICAL), "dimensions": rv.DIMENSIONS, "scores": rv.SCORES,
                   "td_ids": rv.td_ids()},
        "criteria": [{"id": d, "name": L.CRITERIA[d][0], "what": L.CRITERIA[d][1]} for d in rv.SCORES],
        "prices": {m: _price_entry(prices, m) for m in models_used},
        "stored": {cid: {k: [o["acceptable"], o["defect_free"], o["qi"], o["overall"], o["system_error"]]
                         for k, o in L.stored_outcomes(cid).items()} for cid in configs},
        "split_names": L.SPLIT_NAMES,
        "query_types": L.QUERY_TYPES,
        "emails": [{"key": e["key"], "split": e["split"], "subject": e["subject"], "body": e["body"],
                    "queue": e["queue"], "priority": e["priority"], "tags": e["tags_gold"],
                    "situations": e["situations"], "query_type": e["query_type"]} for e in emails.values()],
        "system_sha256": {k: _sha(v) for k, v in systems.items()},
    }


def keys_block(out: Path) -> str:
    """The keys section of an existing page (kept verbatim), or the section with placeholders."""
    if out.exists():
        old = out.read_text(encoding="utf-8")
        if KEYS_START in old and KEYS_END in old:
            return old[old.index(KEYS_START): old.index(KEYS_END) + len(KEYS_END)]
    return DEFAULT_KEYS


def render(out: Path | None = None) -> str:
    out = out or output_path()
    page = template_path().read_text(encoding="utf-8")
    payload = json.dumps(data(), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    if page.count(KEYS_MARK) != 1 or page.count(DATA_MARK) != 1:
        raise ValueError("the template must contain each mark once")
    return page.replace(DATA_MARK, payload).replace(KEYS_MARK, keys_block(out))


def build(out: Path | None = None) -> dict:
    out = out or output_path()
    html = render(out)
    (overwrite_in_place if out.exists() else write_new)(out, html)
    return {"path": str(out), "bytes": len(html.encode("utf-8")), "emails": len(L.emails()),
            "configurations": L.offered()}


if __name__ == "__main__":
    res = build()
    print(json.dumps({k: v for k, v in res.items()}, indent=2))
