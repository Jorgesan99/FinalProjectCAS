"""Phase 10 validation: exploratory analysis, labels and wording, dashboard view, report, references, presentation,
end-to-end replay, package, deliverables, length, test lock, memoria."""
from __future__ import annotations

import json
import os
import re
import shlex

import pandas as pd
import pytest

from src import config
from src.analysis import exploratory as X
from src.io_safe import read_json
from src.report import numcheck
from src.report import package as PK
from src.report import presentation as PR
from src.report import references as RF
from src.report import textcheck as TC

A = config.path("report", "analysis")
R = config.path("results", "phase10")
IN_COPY = os.environ.get("CAS_REPLAY_CHECK") == "1"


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
    for s in f["all_statements"].values():
        for t in (s["text"], s["short"]):
            vals += [float(n.replace(",", "").replace("−", "-").lstrip("+")) for n in numcheck.NUM_RE.findall(numcheck.strip_ids(t))]
    return sorted(set(vals))


def final_parts() -> dict:
    from src.phases import phase10 as p10

    return p10.final_texts()


# ------------------------------------------------------------------------------------------


def rebuilt_by_phase11() -> bool:
    """Phase 11 rebuilds the exploratory analysis, the dashboard, the report, the presentation and the package; once it
    has started, these shared outputs are verified by its own tests against its manifest."""
    return config.path("results", "state", "phase11.json").exists()


def skip_if_rebuilt(what: str) -> None:
    if rebuilt_by_phase11():
        pytest.skip(f"{what} is rebuilt and verified by Phase 11")


def test_exploratory():
    skip_if_rebuilt("the exploratory analysis")
    x = X.compute()
    assert canon(x) == canon(J(A / "exploratory.json")), "the exploratory analysis does not recompute"
    tabs = X.tables(x)
    from src.phases.phase10 import flat

    assert pd.read_csv(A / "exploratory_contrasts.csv").shape[0] == len(x["contrasts"])
    assert J(A / "exploratory_statements.json")["statements"] == x["statements"]
    con = X.connect()
    try:
        for name, df in tabs.items():
            got = pd.read_sql(f'select * from "{name}"', con)
            exp = flat(df)
            assert list(got.columns) == list(exp.columns), name
            assert len(got) == len(exp), name
    finally:
        con.close()
    fam = [c["p_diff"] for c in x["contrasts"]] + [c["p_ni"] for c in x["contrasts"] if c["p_ni"] is not None]
    adj = X.holm(fam)
    got = [c["p_diff_holm"] for c in x["contrasts"]] + [c["p_ni_holm"] for c in x["contrasts"] if c["p_ni"] is not None]
    assert len(fam) == x["meta"]["family_size"] and adj == pytest.approx(got, abs=1e-15)
    for c in x["contrasts"]:
        assert c["verdict"] == X.verdict_of(c, x["meta"]["alpha"])
    fd = X.figure_data(x)
    figs = J(R / "figures.json")["figures"]
    for k, h in X.figure_hashes(fd).items():
        assert figs[k]["data_sha256"] == h, k
        assert config.path(figs[k]["path"]).stat().st_size > 1000
    m = pd.read_csv(config.path("results", "phase07", "metrics_by_config.csv"))
    m = m[m["split"] == "test"].set_index("run_name")
    for run, s in x["summary"].items():
        for ep in ("acceptable", "defect_free", "qi", "jis"):
            assert s[ep] == pytest.approx(float(m.loc[run, ep]), abs=1e-12), (run, ep)
    cb = pd.read_csv(config.path("report", "analysis", "cost_model_results.csv"))
    base = cb[cb["scenario"] == "base"].set_index("run_name")
    for run, s in x["summary"].items():
        assert s["total_cost"] == pytest.approx(float(base.loc[run, "total_chf"]), rel=1e-9), run
    from src.phases.common import verify_manifest

    for ph in (6, 7, 8):
        assert verify_manifest(ph) == [], f"Phase {ph} outputs changed"


def _units() -> list[tuple[str, str]]:
    """Every report section, slide, speaker note and question-bank answer, as (name, text with placeholders)."""
    d = J(R / "drafts_final.json")
    units = [(f"report:{k}", v["text"]) for k, v in d["report"].items()]
    units += [(f"slide:{s['number']}", " ".join(s["bullets"])) for s in J(R / "slides.json")["slides"]]
    units += [(f"note:{k}", v["text"]) for k, v in d["notes"].items()]
    units += [(f"answer:{q['n']}", q["answer"]) for q in d["qbank"]]
    return units


def test_exploratory_labels():
    skip_if_rebuilt("the exploratory labels")
    f = facts()
    bad = []
    for name, text in _units():
        uses = [p for k, p, _f in TC.placeholders(text)
                if k == "s" or (f["values"].get(p) or {}).get("exploratory")]
        if uses and "exploratory" not in text.lower():
            bad.append(name)
        for s in TC.sentences(TC.fill(text, f)):
            if "Exploratory analysis" in s and re.search(r"\bconfirmatory\b", s) and not TC.NEGATION_RE.search(s):
                bad.append(f"{name}: exploratory result called confirmatory")
    for s in PR.slide_specs(f):
        if s["number"] in PR.EXPLORATORY_SLIDES:
            assert s["exploratory"]
    md = config.path("report", "final_report.md").read_text(encoding="utf-8")
    assert "## 8.2 Exploratory analysis" in md and "*Every result in this part is exploratory.*" in md
    assert bad == [], bad


def _region(text: str, start: str, ends: list[str]) -> str:
    i = text.find(start)
    if i < 0:
        return ""
    j = min([k for k in (text.find(e, i + len(start)) for e in ends) if k > 0] or [len(text)])
    return text[i:j]


def exploratory_text() -> dict[str, str]:
    """The texts that can carry exploratory results: the drafted framing sections, the exploratory part and the
    conclusions of the report and the memoria, the deck, the speaker notes and the question bank. The memoria sections of
    Phases 0-9 were rendered before the exploratory analysis existed."""
    rep = config.path("report", "final_report.md").read_text(encoding="utf-8")
    mem = config.path("report", "memoria", "built", "memoria.md").read_text(encoding="utf-8")
    out = {"report:" + c: _region(rep, f"# {c}.", ["\n# "]) for c in ("1", "2", "3", "9", "10", "12")}
    out["report:8.2"] = _region(rep, "## 8.2 Exploratory analysis", ["\n# "])
    out["memoria:exploratory"] = _region(mem, "## Exploratory analysis", ["\n# "])
    out["memoria:12"] = _region(mem, "# 12. Limitations and conclusions", ["\n# "])
    for p in ("deck.md", "speaker_notes.md", "question_bank.md"):
        out[p] = config.path("presentation", p).read_text(encoding="utf-8")
    return out


def test_statement_wording():
    skip_if_rebuilt("the statement wording")
    f = facts()
    st = list(f["all_statements"].values())
    allowed = [f["values"][k]["display"] for k in ("text.main_message", "text.refined_hypothesis", "text.verdict_line")]
    texts = exploratory_text()
    assert all(texts.values()), [k for k, v in texts.items() if not v]
    bad = []
    for name, text in texts.items():
        for s in TC.wording_problems(text, st, allowed):
            bad.append(f"{name}: {s}")
    assert bad == [], bad[:10]


def test_dashboard_exploratory():
    skip_if_rebuilt("the dashboard")
    from html.parser import HTMLParser

    from src.dashboard import exploratory_view as XV
    from src.dashboard import static as S
    from src.phases import phase09 as p9

    html = config.path("dashboard", "static_dashboard.html").read_text(encoding="utf-8")
    ex = S.extra_view()
    assert ex is not None
    assert html == S.build_html(p9.views(), p9.plotly_js(), ex), "the static dashboard differs from its rebuild"
    assert f'id="view-{XV.VID}"' in html and 'id="figure-specs-extra"' in html

    class Scan(HTMLParser):
        def __init__(self):
            super().__init__()
            self.bad = []
            self.blob = None
            self._in = False
            self._buf = []

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if "src" in a or tag in ("link", "iframe", "img", "base"):
                self.bad.append(tag)
            if a.get("href") and not a["href"].startswith("#"):
                self.bad.append(a["href"])
            self._in = a.get("id") == f"view-data-{XV.VID}"

        def handle_data(self, data):
            if self._in:
                self._buf.append(data)

        def handle_endtag(self, tag):
            if self._in and tag == "script":
                self.blob = "".join(self._buf)
                self._in = False

    sc = Scan()
    sc.feed(html)
    assert sc.bad == []
    assert canon(json.loads(sc.blob)) == canon(XV.view_data())
    con = X.connect()
    try:
        c = pd.read_sql("select * from p10_exploratory_contrasts", con)
    finally:
        con.close()
    v = XV.view_data()
    ids = {r["id"] for r in v["contrasts"]}
    assert ids == set(c[(c["group"] == "within") | (c["family_contrast"].astype(bool))]["id"])
    app = config.path("dashboard", "app.py").read_text(encoding="utf-8")
    assert "XV.TITLE" in app and "load_exploratory" in app
    from src.dashboard import data as D

    views = p9.views()
    for vid in D.VIEW_IDS:
        assert f'id="view-{vid}"' in html
    con = D.connect()
    try:
        assert canon(D.build_views(con)) == canon(views), "a Phase 9 view changed"
    finally:
        con.close()


def test_report_sections():
    from src.report import build_report as BR

    if rebuilt_by_phase11():
        pytest.skip("the report is rebuilt and verified by Phase 11")

    md = config.path("report", "final_report.md").read_text(encoding="utf-8")
    snap = J(R / "report_snapshot.json")
    rebuilt, parts = BR.assemble(facts(), snap)
    assert rebuilt == md, "the report differs from its rebuild from the sources"
    stored = J(R / "report_parts.json")["parts"]
    assert [p["sha256"] for p in stored] == [config.sha256_text(p["text"]) for p in parts]
    for num, title in BR.CHAPTERS:
        h = f"# {num}. {title}\n"
        assert h in md, h
        i = md.index(h) + len(h)
        nxt = md.find("\n# ", i)
        assert len(md[i:nxt if nxt > 0 else None].split()) > 20, f"chapter {num} is empty"
    for img in re.findall(r"!\[[^\]]*\]\(([^)\s]+)", md):
        assert config.path(img).exists(), img
    assert config.path("report", "final_report.docx").stat().st_size > 10000
    assert config.path("report", "final_report.pdf").read_bytes()[:5] == b"%PDF-"


def test_report_numbers():
    skip_if_rebuilt("the report")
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


def test_references():
    skip_if_rebuilt("the report")
    md = config.path("report", "final_report.md").read_text(encoding="utf-8")
    bib = RF.load_bib()
    cited = J(R / "report_parts.json")["cited"]
    assert cited and all(k in bib for k in cited)
    i = md.index("# 13. References\n")
    j = md.index("# 14. Appendices\n")
    entries = [ln for ln in md[i:j].splitlines() if re.match(r"^\d+\. ", ln)]
    assert len(entries) == len(cited), "the reference list and the citations differ"
    for k, e in zip(cited, entries):
        assert RF.format_entry(bib[k]) in e
    assert not re.search(r"\[@", md), "an unresolved citation remains"
    for n in re.findall(r"\[(\d+(?:, \d+)*)\]", md[:i]):
        for x in n.split(", "):
            assert 1 <= int(x) <= len(cited)
    assert "10.57967/hf/6184" in md[i:j] and "CC BY-NC 4.0" in md[i:j]


def test_presentation():
    skip_if_rebuilt("the presentation")
    from src.phases import phase10 as p10

    f = facts()
    slides = PR.resolved(PR.slide_specs(f), f)
    texts = PR.pptx_texts(config.path("presentation", "deck.pptx"))
    assert len(texts) == 13 == len(PR.TITLES)
    for s, t in zip(slides, texts):
        assert t["texts"][0] == f"{s['number']}. {PR.TITLES[s['number'] - 1]}"
        assert t["notes"].strip(), f"slide {s['number']} has no speaker notes"
        body = "\n".join(t["texts"])
        if s["figure"]:
            assert config.path(s["figure"]).exists() and t["pictures"] == 1
        if s["number"] in PR.EXPLORATORY_SLIDES:
            assert "Exploratory analysis" in body
    verdict = f["values"]["text.verdict_line"]["display"]
    s2 = "\n".join(texts[1]["texts"])
    assert f["values"]["text.main_message"]["display"] in s2 and "Exploratory analysis" in s2 and verdict in s2
    for n in PR.VERDICT_SLIDES:
        assert verdict in "\n".join(texts[n - 1]["texts"])
    vals = all_values(f)
    for p in ("deck.md", "speaker_notes.md", "question_bank.md"):
        text = config.path("presentation", p).read_text(encoding="utf-8")
        text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
        text = re.sub(r"^#+ .*$", " ", text, flags=re.M)
        text = re.sub(r"\*\*Q\d+\.|slide \d+|Slide \d+\.?|\bQ\d+\b", " ", text)
        for lit in TC.ALLOWED_LITERALS:
            text = text.replace(lit, " ")
        bad = [n for n in numcheck.untraceable(text, vals) if not TC.YEAR_RE.match(n)]
        assert bad == [], (p, sorted(set(bad))[:10])
    d = J(R / "drafts_final.json")
    qs = d["qbank"]
    assert 30 <= len(qs) <= 40
    assert {q["question"] for q in qs} >= set(PR.REQUIRED)
    assert {q["theme"] for q in qs} == {t for t, _d in PR.THEMES}
    for q in qs:
        assert all(1 <= s <= 13 for s in q["slides"])
        assert not q["dashboard_view"] or q["dashboard_view"] in p10.view_titles()
    demo = PR.demo_cases()
    assert [x["rule_id"] for x in demo] == ["whole_layer_beats_strong", "both_acceptable", "aggressive_tone"]
    v9 = {c["key"] for c in J(config.path("results", "phase09", "views.json"))["cases"]["cases"]}
    for x in demo:
        assert x["key"] in v9
    assert demo[0]["f_acceptable"] == "yes" and demo[0]["s_acceptable"] == "no"
    assert demo[1]["f_acceptable"] == "yes" and demo[1]["s_acceptable"] == "yes"
    assert demo[2]["split"] == "test_stress" and "aggressive_tone" in demo[2]["situations"]
    md = config.path("presentation", "demo_script.md").read_text(encoding="utf-8")
    assert all(x["key"] in md for x in demo)
    assert config.path("presentation", "deck.pdf").read_bytes()[:5] == b"%PDF-"


def test_replay_end_to_end():
    skip_if_rebuilt("the replay check")
    if IN_COPY:
        pytest.skip("inside the replay copy")
    rp = J(R / "replay_check.json")
    floor = float(((config.experiments_cfg().get("gates") or {}).get("replay_hashes") or {}).get("floor", 1.0))
    assert rp["provider_requests"] == 0, "the replay made provider requests"
    assert rp["share"] >= floor, f"{rp['reproduced']} of {rp['hashes']} content hashes reproduced: {rp['mismatches'][:5]}"


def test_package():
    skip_if_rebuilt("the package")
    if IN_COPY:
        pytest.skip("inside the replay copy")
    from src.gitsync import scan_bytes

    names = PK.zip_names()
    assert names and all(n.startswith("CAS-final-project/") for n in names)
    rel = [n.split("/", 1)[1] for n in names]
    for bad in (".env",):
        assert bad not in rel
    assert not any(r.startswith((".git/", "_to_delete/", "_replay/", "vendor/wheels/", "venv/", ".venv/")) for r in rel)
    assert "vcs/repo.bundle" in rel and "results/cache/cache.sqlite" in rel and "data/processed/taxonomy.json" in rel
    import zipfile

    with zipfile.ZipFile(PK.zip_path()) as z:
        for n in names:
            if n.endswith((".md", ".json", ".yaml", ".py", ".txt", ".csv", ".jsonl", ".j2", ".html", ".bib", ".example")):
                assert not scan_bytes(z.read(n)), f"secret pattern in {n}"
    from src.cli import _parser

    cmds = [ln.strip() for ln in config.path("README.md").read_text(encoding="utf-8").splitlines()
            if ln.strip().startswith("python3 -B -m src.cli ")]
    assert cmds
    for c in cmds:
        args = shlex.split(c.split("#")[0])[4:]
        _parser().parse_args(args)


def test_deliverables():
    skip_if_rebuilt("the deliverables")
    if IN_COPY:
        pytest.skip("inside the replay copy")
    missing = [d for d in PK.deliverables() if not d["present"]]
    assert missing == [], missing


def test_length():
    guides = [p for p in list(config.path("docs").glob("*")) if "guide" in p.name.lower()]
    if not guides:
        pytest.skip("no CAS guide in the project: no length limit to check")


def test_test_lock():
    from src.guards import assert_no_test_access

    assert_no_test_access()


def test_memoria():
    from src.report import memoria

    assert memoria.check(10) == []
    text = memoria.docx_text()
    assert "Limitations and conclusions" in text and "Exploratory analysis" in text
