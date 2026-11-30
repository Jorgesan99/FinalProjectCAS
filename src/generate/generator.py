"""Response generation: configurations, prompt assembly, routed layer sections, output schema and the
technical validation of a response (Phase 4; reused by the revision loop and the test evaluation).

Prompt structure (static part first, for prompt caching):

* the shared base (`generator_base_vN`): support assistant of the company, answer in English, the
  grounding sentence and the output fields - identical bytes in every configuration;
* D0: the company profile in place of the documentation;
* D, A, F: the whole technical document (identical bytes everywhere);
* A: the global items and the forms of the structured layer in the system part; the predicted topics
  and situations and the routed sections in the user part, before the email;
* F: the whole layer in the system part.

The system part of every request is the same for all emails of a configuration, so the provider
caches it; the user part holds what changes per email.

A response is technically valid when it matches the schema, is not cut at the output limit, has a
non-empty `response` written in English, and contains no bracketed token other than the dataset's
canonical placeholders or tokens already present in the customer's email. An invalid response is
regenerated once with a short technical message (never with response guidance); the output cap is
doubled for that attempt.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache

from src import config
from src.classify import router as rt
from src.io_safe import read_json
from src.knowledge import layer as lay
from src.llm import LLMRequest, make_request
from src.prompts import render

BASE = "generator_base"
TEMPLATES = {"nodoc": "generator_nodoc_v1", "doc": "generator_doc_v1", "arch": "generator_arch_v1",
             "full": "generator_full_v1"}
WITH_ITEMS = ("arch", "full")
TOKEN_RE = re.compile(r"\[([^\[\]\n]{1,60})\](?!\()")
ITEM_IN_TEXT_RE = re.compile(r"\[(QA-[A-Z]{2,6}-\d{2}|GL-\d{2}|GL-[A-Z]{2,6}-\d{2}|FM-\d{2})\]")
TEMPLATE_DEFECTS = ("schema", "empty", "language", "placeholder")

# Generic technical additions to the base prompt, one per defect type (used only when the pilot shows a
# systematic defect of the template).
BASE_FIXES = {
    "schema": 'Return only the JSON object, with exactly the fields listed above.',
    "empty": 'The "response" field must contain the full text of the reply.',
    "language": 'Write the text of the "response" field in English.',
    "placeholder": 'The "response" field holds the final text of the reply, with no placeholders in square brackets.',
}


def kind_of(cfg: dict) -> str:
    if not cfg.get("document"):
        return "nodoc"
    return {"none": "doc", "routed": "arch", "whole": "full"}[cfg["layer"]]


def layer_of(cfg: dict, layer_version: str = "v1") -> str:
    return "none" if kind_of(cfg) in ("nodoc", "doc") else layer_version


def schema(kind: str) -> dict:
    props = {"response": {"type": "string"}, "needs_escalation": {"type": "boolean"},
             "info_requested": {"type": "array", "items": {"type": "string"}}}
    req = ["response", "needs_escalation", "info_requested"]
    if kind in WITH_ITEMS:
        props["items_applied"] = {"type": "array", "items": {"type": "string"}}
        req.append("items_applied")
    return {"type": "object", "additionalProperties": False, "required": req, "properties": props}


# --------------------------------------------------------------------------------------------
# Knowledge
# --------------------------------------------------------------------------------------------


@dataclass
class Knowledge:
    company_name: str
    company_line: str
    profile: str
    document: str
    layer: dict
    taxonomy: list
    sit_codes: dict
    keys: list
    index: dict
    _sections: dict = field(default_factory=dict)

    @property
    def layer_version(self) -> str:
        return self.layer["version"]

    def section(self, key: str) -> str:
        if key not in self._sections:
            self._sections[key] = lay.render_section(key, self.layer["items"], self.taxonomy, self.sit_codes).rstrip("\n")
        return self._sections[key]

    def active_ids(self) -> set[str]:
        return {x["item_id"] for x in lay.active(self.layer["items"])}

    def section_ids(self, key: str) -> set[str]:
        return {x["item_id"] for x in lay.active(self.layer["items"]) if x["section"] == key}


@lru_cache(maxsize=4)
def load_knowledge(layer_version: str = "v1") -> Knowledge:
    company = read_json(config.path("knowledge", "company.json"))
    sit = config.load_yaml("situations.yaml")
    sits = list(sit["situations"])
    taxonomy = read_json(config.path("data", "processed", "taxonomy.json"))["themes"]
    layer = read_json(config.path("knowledge", f"response_layer_{layer_version}.json"))
    index = read_json(config.path("knowledge", "layer_index.json")) if layer_version == "v1" else \
        read_json(config.path("knowledge", f"layer_index_{layer_version}.json"))
    return Knowledge(company_name=company["name"], company_line=company["one_line_profile"],
                     profile=config.path("knowledge", "company_profile.md").read_text(encoding="utf-8").strip("\n"),
                     document=config.path("knowledge", "technical_doc.md").read_text(encoding="utf-8").strip("\n"),
                     layer=layer, taxonomy=taxonomy, sit_codes={s: sit["situations"][s]["code"] for s in sits},
                     keys=lay.section_keys(taxonomy, sits), index=index)


# --------------------------------------------------------------------------------------------
# Routing (A configurations)
# --------------------------------------------------------------------------------------------


def routed_sections(kn: Knowledge, routed: dict) -> list[str]:
    """The routed tag and situation sections, in the layer's canonical order."""
    want = {f"tag:{t}" for t in routed["tags"]} | {f"situation:{s}" for s in routed["situations"]}
    return [k for k in kn.keys if k in want]


def delivered_items(kn: Knowledge, routed: dict) -> list[str]:
    return sorted(rt.delivered_items(routed, kn.index) & kn.active_ids())


def static_sections() -> list[str]:
    return ["global", "forms"]


def tag_name(kn: Knowledge, t: str) -> str:
    x = next(x for x in kn.taxonomy if x["tag_id"] == t)
    return f"{x['name']} ({x['code']})"


def situation_name(kn: Knowledge, s: str) -> str:
    return f"{lay.SITUATION_NAMES.get(s, s)} ({kn.sit_codes[s]})"


# --------------------------------------------------------------------------------------------
# Prompts and requests
# --------------------------------------------------------------------------------------------


def base_text(kn: Knowledge, base_version: str) -> str:
    system, _ = render(base_version, company_name=kn.company_name, company_line=kn.company_line, subject="", body="")
    return system


def email_text(base_version: str, row: dict) -> str:
    _, user = render(base_version, company_name="", company_line="", subject=row.get("subject") or "",
                     body=row.get("body") or "")
    return user


def render_prompt(kind: str, base_version: str, kn: Knowledge, row: dict, routed: dict | None = None) -> tuple[str, str]:
    v = {"base": base_text(kn, base_version), "email": email_text(base_version, row)}
    if kind == "nodoc":
        v["profile"] = kn.profile
    else:
        v["document"] = kn.document
    if kind == "arch":
        if routed is None:
            raise ValueError("an architecture prompt needs the routed sections")
        v["static_layer"] = "\n\n".join(kn.section(k) for k in static_sections())
        secs = routed_sections(kn, routed)
        v["routed_layer"] = "\n\n".join(kn.section(k) for k in secs) if secs else "(no topic or situation section)"
        v["topics"] = ", ".join(tag_name(kn, t) for t in routed["tags"]) or "none"
        v["situations"] = ", ".join(situation_name(kn, s) for s in routed["situations"]) or "none"
    if kind == "full":
        v["layer"] = "\n\n".join(kn.section(k) for k in kn.keys)
    return render(TEMPLATES[kind], **v)


def output_cap(effort: str | None, attempt: int, gen_cfg: dict, exp: dict) -> int:
    cap = int(gen_cfg["reasoning_cap"]) if effort == "default" else int(exp["llm"]["output_caps"]["generator"])
    return cap * (2 ** attempt)


def retry_note(reason: str) -> str:
    return (f"\n\nYour previous answer to this email was rejected for a technical reason: {reason}. "
            "Answer again with a single JSON object that follows the required schema.")


def request(cfg_id: str, cfg: dict, row: dict, kn: Knowledge, base_version: str, routed: dict | None, attempt: int,
            reason: str, processing: str, models: dict, exp: dict, sample_index: int = 0) -> LLMRequest:
    kind = kind_of(cfg)
    system, user = render_prompt(kind, base_version, kn, row, routed)
    if attempt:
        user += retry_note(reason)
    gen_cfg = exp["generation"]
    snap = models["resolved"][cfg["role"]]["snapshot"]
    return make_request(cfg["role"], TEMPLATES[kind], system, user, schema=schema(kind), schema_name="reply",
                        effort=cfg.get("effort"), max_output_tokens=output_cap(cfg.get("effort"), attempt, gen_cfg, exp),
                        sample_index=sample_index, processing=processing, model=snap, models=models,
                        template_ref={"prompt": TEMPLATES[kind], "base": base_version, "config": cfg_id,
                                      "key": row["key"], "attempt": attempt, "layer": layer_of(cfg, kn.layer_version)})


# --------------------------------------------------------------------------------------------
# Technical validation
# --------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def canonical_placeholders() -> frozenset:
    return frozenset(read_json(config.path("data", "processed", "placeholders.json"))["tokens"])


def unknown_tokens(response: str, email: str) -> list[str]:
    allowed = set(canonical_placeholders()) | {f"[{m}]" for m in TOKEN_RE.findall(email or "")}
    out = []
    for m in TOKEN_RE.finditer(response or ""):
        tok = m.group(0)
        if not re.search(r"[A-Za-z]", m.group(1)) or tok in allowed:
            continue
        out.append(tok)
    return out


def english_prob(text: str) -> float:
    from src.data.prepare import english_prob as ep

    return ep(text)


def check(parsed, kind: str, email: str, gen_cfg: dict) -> tuple[str, str]:
    """('', '') for a valid response, otherwise (category, technical reason)."""
    if not isinstance(parsed, dict):
        return "schema", "the output was not a JSON object"
    resp = parsed.get("response")
    if not isinstance(resp, str) or not resp.strip():
        return "empty", "the response field was empty"
    toks = unknown_tokens(resp, email)
    if toks:
        return "placeholder", (f"the response contained the bracketed token {toks[0]}, which is not a placeholder "
                               "of the customer's email")
    if english_prob(resp) < float(gen_cfg["english_min_prob"]):
        return "language", "the response was not written in English"
    return "", ""


def outcome(hit: dict, req: LLMRequest, kind: str, email: str, gen_cfg: dict) -> tuple[dict | None, str, str]:
    """The valid parsed response of a cached call, or None with the defect category and reason."""
    if hit.get("status") != "ok":
        out = int((hit.get("usage") or {}).get("output", 0) or 0)
        if out >= int(req.params.get("max_output_tokens", 0) or 0) > 0:
            return None, "truncated", "the output was cut at the output token limit"
        return None, "schema", "the output was not valid JSON matching the required schema"
    parsed = hit.get("parsed")
    if parsed is None:
        try:
            parsed = json.loads(hit.get("text") or "")
        except (json.JSONDecodeError, TypeError):
            return None, "schema", "the output was not valid JSON matching the required schema"
    cat, reason = check(parsed, kind, email, gen_cfg)
    return (None, cat, reason) if cat else (parsed, "", "")


def fixed_base(previous_system: str, previous_user: str, categories: list[str]) -> str:
    """Text of the next base prompt version: the previous one plus the generic technical sentences for the
    defect categories observed in the pilot."""
    add = [BASE_FIXES[c] for c in TEMPLATE_DEFECTS if c in categories and BASE_FIXES[c] not in previous_system]
    system = previous_system.rstrip("\n") + ("\n\n" + " ".join(add) if add else "")
    return f"<!-- system -->\n{system}\n<!-- user -->\n{previous_user}\n"
