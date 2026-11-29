"""Applicability labeller: which items of the structured layer apply to an email.

For each email the candidates are the active items of the global scope (global guidelines and
forms) and of the sections of the email's gold tags and situations. The utility model (prompt
`applicability_vN`) returns the applicable item identifiers, whether a question-and-answer entry
answers a request of the email, and a short reason. Reliability is measured by re-labelling a sample
with `sample_index = 1`: agreement on `has_applicable_qa` and the mean Jaccard of the item sets.
The labels are never shown to a generator or to the reviewer.
"""
from __future__ import annotations


def candidates(tags_gold: list[str], situations: list[str], idx: dict) -> list[str]:
    ids = list(idx["global"]) + list(idx["forms"])
    for t in tags_gold:
        ids += idx["tags"].get(t, [])
    for s in situations:
        ids += idx["situations"].get(s, [])
    return list(dict.fromkeys(ids))


def jaccard(a: list[str], b: list[str]) -> float:
    sa, sb = set(a), set(b)
    return 1.0 if not sa and not sb else len(sa & sb) / len(sa | sb)


def status(agreement: float, mean_jaccard: float, gates: dict) -> str:
    if agreement >= gates["repeat_agreement"]["target"] and mean_jaccard >= gates["jaccard"]["target"]:
        return "pass"
    if agreement >= gates["repeat_agreement"]["floor"] and mean_jaccard >= gates["jaccard"]["floor"]:
        return "degraded"
    return "fail"
