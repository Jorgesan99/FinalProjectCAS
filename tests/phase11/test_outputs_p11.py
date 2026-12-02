"""Phase 11 validation of the deliverables: exploratory analysis with the generation cost, dashboard, report, references,
presentation, generation cost only, earlier phases unchanged, end-to-end replay, package, deliverables, memoria."""
from __future__ import annotations

import json
import os
import re
import shlex

import pandas as pd
import pytest

from src import config
from src.analysis import exploratory as X
from src.report import deck11 as K
from src.report import numcheck
from src.report import package as PK
from src.report import presentation as PR
from src.report import references as RF
from src.report import textcheck as TC

A = config.path("report", "analysis")
R = config.path("results", "phase11")
IN_COPY = os.environ.get("CAS_REPLAY_CHECK") == "1"
USD_RE = re.compile(r"USD\s*([−+-]?\d[\d,]*\.?\d*)")


def J(p):
    return json.loads(p.read_text(encoding="utf-8"))


def canon(x):
    return json.loads(config.canonical_json(x))


def facts():
    return J(A / "report_facts.json")


def all_values(f: dict) -> list[float]:
    vals = numcheck.table_values({k: v["value"] for k, v in f["values"].items()})
    for v in f["values"].values():
        vals += [float(n.replace(",", "").replace("−", "-").lstrip("+")) for n in numcheck.NUM_RE.findall(str(v["display"]))]
    for s in list(f["all_statements"].values()) + list(f["statements"].values()):
        for t in (s["text"], s["short"]):
            vals += [float(n.replace(",", "").replace("−", "-").lstrip("+")) for n in numcheck.NUM_RE.findall(numcheck.strip_ids(t))]
    return sorted(set(vals))


def final_parts() -> dict:
    from src.phases import phase11_deliverables as DL

    return DL.final_texts()


def test_exploratory_recompute():
    x = X.compute()
    assert canon(x) == canon(J(A / "exploratory.json")), "the exploratory analysis does not recompute"
    assert x["meta"]["cost_endpoint"] == "gen_cost" and set(x["meta"]["new_configs"]) >= {"F-4.1m", "F-5.4m", "F-6S"}
    tabs = X.tables(x)
    from src.phases.phase10 import flat

    assert J(A / "exploratory_statements.json")["statements"] == x["statements"]
    con = X.connect()
    try:
        for name, df in tabs.items():
            got = pd.read_sql(f'select * from "{name}"', con)
            assert list(got.columns) == list(flat(df).columns) and len(got) == len(df), name
        gc = pd.read_sql("select * from p11_generation_cost where basis='common'", con).set_index("run_name")
    finally:
        con.close()
    fam = [c["p_diff"] for c in x["contrasts"]] + [c["p_ni"] for c in x["contrasts"] if c["p_ni"] is not None]
    got = [c["p_diff_holm"] for c in x["contrasts"]] + [c["p_ni_holm"] for c in x["contrasts"] if c["p_ni"] is not None]
    assert len(fam) == x["meta"]["family_size"] and X.holm(fam) == pytest.approx(got, abs=1e-15)
    for c in x["contrasts"]:
        assert c["verdict"] == X.verdict_of(c, x["meta"]["alpha"])
    figs = J(R / "figures.json")["figures"]
    for k, h in X.figure_hashes(X.figure_data(x)).items():
        assert figs[k]["data_sha256"] == h, k
    assert figs["p11_whole_layer"]["data_sha256"] == K.figure_hash(K.figure_data())
    m7 = pd.read_csv(config.path("results", "phase07", "metrics_by_config.csv"))
    m11 = pd.read_csv(R / "metrics_by_config.csv")
    m = pd.concat([m7[m7["split"] == "test"], m11[(m11["split"] == "test") & (m11["phase"] == 11)]]).set_index("run_name")
    for run, s in x["summary"].items():
        for ep in ("acceptable", "defect_free", "qi", "jis"):
            assert s[ep] == pytest.approx(float(m.loc[run, ep]), abs=1e-12), (run, ep)
        if run in gc.index:
            assert s["gen_cost"] == pytest.approx(float(gc.loc[run, "per_reply"]), rel=1e-9), run


def _units() -> list[tuple[str, str]]:
    d = J(R / "drafts_final.json")
    units = [(f"report:{k}", v["text"]) for k, v in d["report"].items()]
    units += [(f"slide:{s['number']}", " ".join(s["bullets"])) for s in J(R / "slides.json")["slides"]]
    units += [(f"note:{k}", v["text"]) for k, v in d["notes"].items()]
    units += [(f"answer:{q['n']}", q["answer"]) for q in d["qbank"]]
    return units


def test_exploratory_labels():
    f = facts()
    bad = []
    for name, text in _units():
        uses = [p for k, p, _f in TC.placeholders(text)
                if (k == "s" and (f["statements"].get(p) or {}).get("exploratory", True))
                or (k == "v" and (f["values"].get(p) or {}).get("exploratory"))]
        if uses and "exploratory" not in text.lower():
            bad.append(name)
        for s in TC.sentences(TC.fill(text, f)):
            if "Exploratory analysis" in s and re.search(r"\bconfirmatory\b", s) and not TC.NEGATION_RE.search(s):
                bad.append(f"{name}: exploratory result called confirmatory")
    for s in K.slide_specs(f):
        assert s["exploratory"] == (s["number"] in K.EXPLORATORY_SLIDES)
    md = config.path("report", "final_report.md").read_text(encoding="utf-8")
    assert "## 8.2 Exploratory analysis" in md and "*Every result in this part is exploratory.*" in md
    assert bad == [], bad


def _region(text: str, start: str, ends: list[str]) -> str:
    i = text.find(start)
    if i < 0:
        return ""
    j = min([k for k in (text.find(e, i + len(start)) for e in ends) if k > 0] or [len(text)])
    return text[i:j]


def test_statement_wording():
    f = facts()
    st = [s for s in f["all_statements"].values() if s.get("exploratory", True)]
    allowed = [f["values"][k]["display"] for k in ("text.main_message", "text.refined_hypothesis", "text.verdict_line")]
    rep = config.path("report", "final_report.md").read_text(encoding="utf-8")
    mem = config.path("report", "memoria", "built", "memoria.md").read_text(encoding="utf-8")
    texts = {"report:" + c: _region(rep, f"# {c}.", ["\n# "]) for c in ("1", "2", "3", "9", "10", "12")}
    texts["report:8.2"] = _region(rep, "## 8.2 Exploratory analysis", ["\n## 8.3", "\n# "])
    texts["report:8.3"] = _region(rep, "## 8.3 ", ["\n# "])
    texts["memoria:exploratory"] = _region(mem, "## Exploratory analysis", ["\n# "])
    texts["memoria:12"] = _region(mem, "# 12. Limitations and conclusions", ["\n# "])
    for p in ("deck.md", "speaker_notes.md", "question_bank.md", "demo_script.md"):
        texts[p] = config.path("presentation", p).read_text(encoding="utf-8")
    assert all(texts.values()), [k for k, v in texts.items() if not v]
    bad = [f"{name}: {s}" for name, text in texts.items() for s in TC.wording_problems(text, st, allowed)]
    assert bad == [], bad[:10]


def test_dashboard_whole_layer():
    from src.dashboard import data as D
    from src.dashboard import extension as E
    from src.dashboard import static as S
    from src.phases import phase09 as p9
    from src.phases import phase11_deliverables as DL

    v = J(R / "views.json")
    assert canon(E.views11()) == canon(v), "the Phase 11 views do not recompute"
    html = config.path("dashboard", "static_dashboard.html").read_text(encoding="utf-8")
    assert html == S.build_html(v, p9.plotly_js(), DL.extras()), "the static dashboard differs from its rebuild"
    assert f'id="view-{E.VID}"' in html and E.TITLE in html
    v9 = J(config.path("results", "phase09", "views.json"))
    old = {(r["run_name"], r["split"]): r for r in v9["overview"]["rows"]}
    new = {(r["run_name"], r["split"]): r for r in v["overview"]["rows"]}
    assert set(old) < set(new) and {k[0] for k in set(new) - set(old)} >= {"F-4.1m/v2", "F-5.4m/v2", "F-6S/v2"}
    for k, r in old.items():
        for f in D.OVERVIEW_FIELDS:
            assert canon(new[k][f]) == canon(r[f]), (k, f)
    assert [c["key"] for c in v["cases"]["cases"]] == [c["key"] for c in v9["cases"]["cases"]]
    assert any(r["run_name"].startswith("F-6S/") for r in v["cases"]["cases"][0]["runs"])
    assert v["overview"]["generation_cost_only"] and v["cost_quality"]["generation_cost_only"]
    assert all("cost_model_chf" not in r for r in v["overview"]["rows"]) and "sensitivity" not in v["cost_quality"]
    assert v["verdicts"].get("cost_model_note")
    xv = E.view_data()
    assert len([c for c in xv["cells"] if c["split"] == "test"]) == 8 and len(xv["tests"]) == 16
    app = config.path("dashboard", "app.py").read_text(encoding="utf-8")
    assert "E.TITLE" in app and "views11" in app


def test_report_sections_p11():
    from src.report import build_report as BR

    md = config.path("report", "final_report.md").read_text(encoding="utf-8")
    snap = J(R / "report_snapshot.json")
    rebuilt, parts = BR.assemble(facts(), snap, 11)
    assert rebuilt == md, "the report differs from its rebuild from the sources"
    stored = J(R / "report_parts.json")["parts"]
    assert [p["sha256"] for p in stored] == [config.sha256_text(p["text"]) for p in parts]
    for num, title in BR.CHAPTERS:
        assert f"# {num}. {title}\n" in md, title
    assert f"## 8.3 {BR.WHOLE_LAYER}" in md and f"## {BR.COST_MODEL_APPENDIX}" in md
    for img in re.findall(r"!\[[^\]]*\]\(([^)\s]+)", md):
        assert config.path(img).exists(), img
    assert config.path("report", "final_report.docx").stat().st_size > 10000
    assert config.path("report", "final_report.pdf").read_bytes()[:5] == b"%PDF-"


def test_report_numbers_p11():
    f = facts()
    vals = all_values(f)
    d = J(R / "drafts_final.json")
    for sid, v in d["report"].items():
        probs = [p for p in TC.problems(v["text"], f, cite=True) if "length" not in p]
        assert probs == [], (sid, probs)
        filled = RF.CITE_RE.sub(" ", TC.fill(v["text"], f))
        for lit in TC.ALLOWED_LITERALS:
            filled = filled.replace(lit, " ")
        bad = [n for n in numcheck.untraceable(filled, vals) if not TC.YEAR_RE.match(n)]
        assert bad == [], (sid, bad)


def test_report_references_p11():
    md = config.path("report", "final_report.md").read_text(encoding="utf-8")
    bib = RF.load_bib()
    cited = J(R / "report_parts.json")["cited"]
    assert cited and all(k in bib for k in cited)
    i, j = md.index("# 13. References\n"), md.index("# 14. Appendices\n")
    entries = [ln for ln in md[i:j].splitlines() if re.match(r"^\d+\. ", ln)]
    assert len(entries) == len(cited)
    assert not re.search(r"\[@", md), "an unresolved citation remains"


def test_presentation_p11():
    from src.phases import phase11_deliverables as DL

    f = facts()
    slides = PR.resolved(K.slide_specs(f), f)
    texts = PR.pptx_texts(config.path("presentation", "deck.pptx"))
    assert len(texts) == 10 == len(K.TITLES)
    for s, t in zip(slides, texts):
        assert t["texts"][0] == f"{s['number']}. {K.TITLES[s['number'] - 1]}"
        assert t["notes"].strip(), f"slide {s['number']} has no speaker notes"
        body = "\n".join(t["texts"])
        if s["figure"]:
            assert config.path(s["figure"]).exists() and t["pictures"] == 1
        if s["number"] in K.EXPLORATORY_SLIDES:
            assert "Exploratory analysis" in body
    verdict = f["values"]["text.verdict_line"]["display"]
    for n in K.VERDICT_SLIDES:
        assert verdict in "\n".join(texts[n - 1]["texts"])
    vals = all_values(f)
    for p in ("deck.md", "speaker_notes.md", "question_bank.md", "demo_script.md"):
        text = config.path("presentation", p).read_text(encoding="utf-8")
        text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
        text = re.sub(r"^#+ .*$", " ", text, flags=re.M)
        text = re.sub(r"\*\*Q\d+\.|slide \d+|Slide \d+\.?|\bQ\d+\b|Email \d+:|`[A-Z]+\d+`|\b\d+\. \*\*|\d+[–-]\d+-minute|\d+ to \d+(\.\d+)? minutes|about \d+ (seconds|minute)|2 × 4|E1–E4", " ", text)
        for lit in TC.ALLOWED_LITERALS:
            text = text.replace(lit, " ")
        bad = [n for n in numcheck.untraceable(text, vals) if not TC.YEAR_RE.match(n)]
        assert bad == [], (p, sorted(set(bad))[:10])
    d = J(R / "drafts_final.json")
    qs = d["qbank"]
    assert 30 <= len(qs) <= 40 + len(K.REQUIRED)
    assert {q["question"] for q in qs} >= set(K.REQUIRED)
    assert {q["theme"] for q in qs} == {t for t, _d in K.THEMES}
    for q in qs:
        assert all(1 <= s <= 10 for s in q["slides"])
        assert not q["dashboard_view"] or q["dashboard_view"] in DL.view_titles()
    demo = K.demo_cases()
    assert [x["rule_id"] for x in demo] == ["whole_layer_beats_strong", "both_acceptable", "aggressive_tone"]
    md = config.path("presentation", "demo_script.md").read_text(encoding="utf-8")
    assert all(x["key"] in md for x in demo)
    assert config.path("presentation", "deck.pdf").read_bytes()[:5] == b"%PDF-"


FORBIDDEN = ("CHF", "total cost")


def gen_cost_values() -> set[str]:
    """Every generation-cost amount a text may show: the facts sheet's generation-cost values and the amounts of the
    rule-based statements (differences of the generation cost per reply)."""
    f = facts()
    out = set()
    for k, v in f["values"].items():
        out.update(USD_RE.findall(str(v["display"])))
    for s in list(f["all_statements"].values()) + list(f["statements"].values()):
        out.update(USD_RE.findall(s["text"]) + USD_RE.findall(s["short"]))
    return {x.rstrip(".,") for x in out}


def test_generation_cost_only():
    allowed = gen_cost_values()
    bad = []
    for p in ("deck.md", "speaker_notes.md", "question_bank.md", "demo_script.md", "slides_update.md"):
        text = config.path("presentation", p).read_text(encoding="utf-8")
        bad += [f"{p}: '{w}'" for w in FORBIDDEN if w.lower() in text.lower()]
        bad += [f"{p}: USD {a}" for a in USD_RE.findall(text) if a.rstrip(".,") not in allowed]
    md = config.path("report", "final_report.md").read_text(encoding="utf-8")
    main = md[:md.index("# 13. References\n")]
    bad += [f"report main text: '{w}'" for w in ("CHF", "total cost") if w in main]
    k = md.index("# 14. Appendices\n")
    assert "Pre-registered cost model" in md[k:], "the pre-registered cost model is not in the appendix"
    html = config.path("dashboard", "static_dashboard.html").read_text(encoding="utf-8")
    body = re.sub(r"<script>.*?</script>", " ", html, flags=re.S)
    if "CHF" in re.sub(r'<p class="note">Pre-registered cost model.*?</p>', " ", body, flags=re.S):
        bad.append("dashboard: CHF outside the note on the pre-registered cost model")
    assert bad == [], bad[:12]


def test_earlier_phases_unchanged():
    from src.phases.common import SHARED_OUTPUTS, verify_manifest

    for ph in range(0, 11):
        g = J(config.path("results", "gates", f"{config.phase_tag(ph)}.json"))
        assert g["status"] in ("pass", "degraded"), ph
        assert verify_manifest(ph) == [], f"Phase {ph} outputs changed"
    if not IN_COPY:
        res = {r["phase"]: r for r in J(R / "replay_run.json")["results"]}
        for ph in range(0, 11):
            r = res[ph]
            other = [o for o in (r.get("manifest_mismatch") or []) if not o.startswith(SHARED_OUTPUTS)]
            assert r.get("ok") or (not r.get("failed") and r.get("tests") and not other), f"replay validation of Phase {ph}: {r}"


def test_replay_end_to_end_p11():
    if IN_COPY:
        pytest.skip("inside the replay copy")
    rp = J(R / "replay_check.json")
    floor = float(((config.experiments_cfg().get("gates") or {}).get("replay_hashes") or {}).get("floor", 1.0))
    assert rp["provider_requests"] == 0, "the replay made provider requests"
    assert rp["share"] >= floor, f"{rp['reproduced']} of {rp['hashes']} content hashes reproduced: {rp['mismatches'][:5]}"


def test_package_p11():
    if IN_COPY:
        pytest.skip("inside the replay copy")
    from src.gitsync import scan_bytes

    names = PK.zip_names()
    rel = [n.split("/", 1)[1] for n in names]
    assert ".env" not in rel and not any(r.startswith((".git/", "_to_delete/", "_replay/", "vendor/wheels/")) for r in rel)
    assert "vcs/repo.bundle" in rel and "results/cache/cache.sqlite" in rel and "results/phase11/stats.json" in rel
    assert "presentation/deck.pptx" in rel and "configs/analysis_plan_addendum.yaml" in rel
    import zipfile

    with zipfile.ZipFile(PK.zip_path()) as z:
        for n in names:
            if n.endswith((".md", ".json", ".yaml", ".py", ".txt", ".csv", ".jsonl", ".j2", ".html", ".bib")):
                assert not scan_bytes(z.read(n)), f"secret pattern in {n}"
    from src.cli import _parser

    text = config.path("README.md").read_text(encoding="utf-8")
    assert "python3 -B -m src.cli validate 11 --mode replay" in text and "python3 -B -m src.cli run 11 --max-seconds 150" in text
    for c in [ln.strip() for ln in text.splitlines() if ln.strip().startswith("python3 -B -m src.cli ")]:
        _parser().parse_args(shlex.split(c.split("#")[0])[4:])


def test_deliverables_p11():
    if IN_COPY:
        pytest.skip("inside the replay copy")
    missing = [d for d in PK.deliverables() if not d["present"]]
    assert missing == [], missing


def test_memoria():
    from src.report import memoria
    from src.report import build_report as BR

    assert memoria.check(11) == []
    text = memoria.docx_text()
    assert BR.WHOLE_LAYER in text and "Limitations and conclusions" in text
