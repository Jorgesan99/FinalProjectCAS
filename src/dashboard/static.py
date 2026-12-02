"""The static dashboard: one self-contained HTML file that opens offline with a double click.

Plotly's JavaScript is embedded once; every view's data is embedded as a JSON block (`view-data-<id>`) and every
figure as a Plotly specification (`figure-specs`). Tables are written into the page; the case explorer is rendered by
a small script from the `cases` data. The page loads no external script, style sheet or font.
"""
from __future__ import annotations

import html
import json

import plotly.io as pio

from src.dashboard import plots as PL
from src.dashboard.data import DIMENSIONS, NAT, STRESS, VIEWS, run_label


def esc(x) -> str:
    return html.escape("" if x is None else str(x))


def pct(x, nd=1) -> str:
    return "–" if x is None else f"{100 * float(x):.{nd}f}%"


def pp(x, nd=1) -> str:
    return "–" if x is None else f"{100 * float(x):+.{nd}f} pp"


def num(x, nd=2) -> str:
    return "–" if x is None else f"{float(x):.{nd}f}"


def ci(c, fmt=pct) -> str:
    if not c or c[0] is None:
        return ""
    return f" [{fmt(c[0])}, {fmt(c[1])}]"


def pv(x) -> str:
    if x is None:
        return "–"
    return "< 0.0001" if x < 0.0001 else f"{x:.4f}"


def table(head: list[str], rows: list[list], cls: str = "") -> str:
    h = "".join(f"<th>{esc(c)}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="tw"><table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>'


def code(x) -> str:
    return f"<code>{esc(x)}</code>"


# --------------------------------------------------------------------------------------------
# Tables per view
# --------------------------------------------------------------------------------------------


def t_overview(v: dict) -> str:
    out = []
    gen = bool(v.get("generation_cost_only"))
    for split, title in ((NAT, "Natural test emails"), (STRESS, "Stress set (aggressive-tone rewrites)")):
        rows = [r for r in v["rows"] if r["split"] == split]
        body = []
        for r in rows:
            row = [code(r["run_name"]), r["n"], pct(r["acceptable"]) + ci(r["acceptable_ci"]),
                   pct(r["defect_free"]) + ci(r["defect_free_ci"]), num(r["qi"]) + ci(r["qi_ci"], lambda x: num(x)),
                   pct(r["jis"]) + ci(r["jis_ci"]), r["system_errors"]]
            if split == NAT and gen:
                row += [num(r["cost_common_per_email"], 5), num(r["cost_common_per_acceptable"], 5)]
            elif split == NAT:
                row += [num(r["cost_common_per_email"], 5), num(r["cost_common_per_acceptable"], 5),
                        num(r.get("cost_model_chf"), 3), r.get("cost_model_rank", "")]
            body.append(row)
        head = ["Run", "n", "Acceptable", "Defect-free", "QI", "JIS", "System errors"]
        if split == NAT and gen:
            head += ["Generation cost per reply (USD)", "Generation cost per acceptable reply (USD)"]
        elif split == NAT:
            head += ["API cost per email (USD)", "API cost per acceptable (USD)", "Cost model per email (CHF)", "Rank"]
        out.append(f"<h3>{esc(title)}</h3>" + table(head, body))
    rows = [r for r in v["rows"] if r["split"] == NAT]
    out.append("<h3>Mean score per dimension (natural test emails)</h3>" + table(
        ["Run"] + [d.replace("_", " ") for d in DIMENSIONS],
        [[code(r["run_name"])] + [num(r.get(f"mean_{d}")) for d in DIMENSIONS] for r in rows]))
    if gen:
        out.append(f'<p class="note">Intervals: {esc(v["ci_method"])} (z = {v["z"]}). The cost of a configuration is its '
                   "generation cost: the API cost of the calls that produce its replies (generation, plus classification for "
                   "the architecture configurations) at the common price basis (standard list prices with the measured "
                   "cached share).</p>")
        return "".join(out)
    out.append(f'<p class="note">Intervals: {esc(v["ci_method"])} (z = {v["z"]}). API cost at the common price basis '
               "(standard list prices with the same cached share for every configuration), classification included for "
               "the architecture configurations.</p>")
    return "".join(out)


def t_verdicts(v: dict) -> str:
    vd = v["verdicts"]
    ov = vd["overall"]
    out = [f'<p class="verdict">Overall verdict on the hypothesis: <b>{esc(ov["verdict"].replace("_", " "))}</b> '
           f'({esc(ov["robustness"])})</p>']
    rows = []
    for m, x in vd["h1"].items():
        rows.append([f"H1-{esc(m)}", esc(x["verdict"].replace("_", " ")), esc(x["robustness"]), pp(x["estimate"]) + ci(x["ci"], pp),
                     pv(x["p_holm"]), "yes" if x["gap_exists"] else "no",
                     num(x.get("gap_closure")), "yes" if x.get("cheaper") else "no", esc(x.get("reason", ""))])
    for k, x in vd["tests"].items():
        est = num(x["estimate"], 3) if k in ("H5", "H6") else pp(x["estimate"]) + ci(x["ci"], pp)
        rows.append([esc(k), esc(x["verdict"].replace("_", " ")), esc(x["robustness"]), est, pv(x["p_holm"]), "", "", "",
                     esc(x.get("result", ""))])
    out.append(table(["Test", "Verdict", "Robustness", "Estimate (95% CI)", "Holm p", "Model-power gap", "Gap closure",
                      "Cheaper per acceptable", "Rule outcome"], rows))
    fam = [[esc(x["id"]), esc(x.get("contrast", "")), esc(x.get("endpoint", "")), esc(x.get("method", "")),
            pv(x.get("p")), pv(x.get("p_holm")), esc(x.get("result", "")), esc(x.get("robustness", ""))] for x in v["family"]]
    out.append(f"<h3>Confirmatory family ({v['n_tests']} tests, {esc(v['correction'])}, α = {v['alpha']})</h3>" +
               table(["Test", "Contrast", "Endpoint", "Method", "p", "Holm p", "Result", "Robustness"], fam))
    if v.get("cost_model_note"):
        out.append(f'<p class="note">{esc(v["cost_model_note"])}</p>')
    gap = [[esc(m), pp(g["d_minus_strong"]) + ci(g["ci"], pp), "yes" if g["gap_exists"] else "no",
            num((g.get("closure") or {}).get("estimate")) + ci((g.get("closure") or {}).get("ci"), num)]
           for m, g in v["gap"].items()]
    out.append("<h3>Model-power gap and gap closure</h3>" + table(["Small model", "D-m − D-6S (95% CI)", "Gap exists",
                                                                  "Gap closure (95% CI)"], gap))
    return "".join(out)


def t_groups(v: dict) -> str:
    vc = [r for r in v["value_classes"] if r["model"] == "pooled"]
    gen = bool(v.get("generation_cost_only"))
    rows = [[esc(r["group_kind"].replace("_", " ")), esc(r["group"]) + (" (stress set)" if r["split"] == STRESS else ""),
             r["n"], pp(r["effect"]), f"[{pp(r['ci_low'])}, {pp(r['ci_high'])}]"]
            + ([] if gen else [num(r["cost_a_chf"], 3), num(r["cost_d_chf"], 3)])
            + [f'<span class="cls {esc(r["value_class"])}">{esc(r["value_class"].replace("_", " "))}</span>', esc(r["analysis"])]
            for r in vc]
    out = ["<h3>Value classes of the architecture effect (pooled over the small models)</h3>" +
           table(["Kind", "Group", "n", "Effect", "95% CI"] + ([] if gen else ["Cost A (CHF)", "Cost D (CHF)"])
                 + ["Class", "Analysis"], rows)]
    per = [r for r in v["value_classes"] if r["model"] != "pooled"]
    rows = [[esc(r["model"]), esc(r["group_kind"].replace("_", " ")), esc(r["group"]), r["n"], pp(r["effect"]),
             f"[{pp(r['ci_low'])}, {pp(r['ci_high'])}]", esc(r["value_class"].replace("_", " "))] for r in per]
    out.append("<details><summary>Value classes per small model</summary>" +
               table(["Model", "Kind", "Group", "n", "Effect", "95% CI", "Class"], rows) + "</details>")
    rows = [[code(r["run_name"]), esc(r["combo"]), r["n"], pct(r["acceptable"]), pct(r["defect_free"]), num(r["qi"]),
             pct(r["jis"])] for r in v["combo"]]
    out.append(f"<h3>Tag combinations with at least {v['min_combo_n'] or 10} emails</h3>" +
               table(["Run", "Combination", "n", "Acceptable", "Defect-free", "QI", "JIS"], rows))
    return "".join(out)


def t_coverage(v: dict) -> str:
    rows = [[code(r["run_name"]), "covered" if int(r["covered"]) else "not covered", r["n"], pct(r["acceptable"]),
             pct(r["defect_free"]), num(r["qi"]), pct(r["jis"])] for r in v["rows"]]
    return table(["Run", "Emails", "n", "Acceptable", "Defect-free", "QI", "JIS"], rows) + (
        '<p class="note">An email is covered when the applicability labels of the layer version the configuration received '
        "(the final layer for the configurations without a layer) mark at least one question-and-answer entry as "
        "applicable.</p>")


def t_model_gap(v: dict) -> str:
    pe = v["primary"]
    rows = []
    for r in v["rows"]:
        for key, lab in (("D", "document only"), ("A_v1", "architecture, layer v1"),
                         ("A_final", f"architecture, final layer {v['final_layer']}")):
            x = r.get(key) or {}
            rows.append([esc(r["label"]), esc(lab), code(x.get("run_name", "")), pct(x.get(pe)), pct(x.get("acceptable")),
                         num(x.get("qi")), pct(x.get("jis"))])
        if "F" in r:
            x = r.get("F") or {}
            rows.append([esc(r["label"]), esc(f"whole layer, final {v['final_layer']}"), code(x.get("run_name", "")),
                         pct(x.get(pe)), pct(x.get("acceptable")), num(x.get("qi")), pct(x.get("jis"))])
    if v.get("strong_row"):
        sr = v["strong_row"]
        for key, lab in (("D", "document only"), ("F", f"whole layer, final {v['final_layer']}")):
            x = sr.get(key) or {}
            rows.append([esc(sr["label"]), esc(lab), code(x.get("run_name", "")), pct(x.get(pe)), pct(x.get("acceptable")),
                         num(x.get("qi")), pct(x.get("jis"))])
    refs = (("no_knowledge", "GPT-6 Luna, no company knowledge"),) if v.get("strong_row") else (
        ("strong", "GPT-6 Sol, document only"), ("full_layer", "GPT-6 Luna, whole layer"),
        ("no_knowledge", "GPT-6 Luna, no company knowledge"))
    for key, lab in refs:
        x = v.get(key) or {}
        rows.append(["reference", esc(lab), code(x.get("run_name", "")), pct(x.get(pe)), pct(x.get("acceptable")),
                     num(x.get("qi")), pct(x.get("jis"))])
    h5 = v["h5"]
    sp = h5.get("spread") or {}
    note = (f'<p class="note">H5: spread between the three small models {pp(sp.get("spread_D"))} with the document only and '
            f'{pp(sp.get("spread_A"))} with the architecture; {esc(h5.get("method"))}, p = {pv(h5.get("p"))} '
            f'(Holm {pv(h5.get("p_holm"))}).</p>')
    return table(["Model", "Configuration", "Run", pe.replace("_", "-"), "Acceptable", "QI", "JIS"], rows) + note


def t_consistency(v: dict) -> str:
    s = v["summary"]
    rows = [[code(n), x.get("emails"), num(x.get("mean_sd_overall"), 3), pct(x.get("primary_agreement")),
             pct(x.get("facts_agreement")), pct(x.get("handling_agreement")), num(x.get("mean_sd_jis"), 4)]
            for n, x in sorted(s["runs"].items(), key=lambda kv: kv[0])]
    out = [table(["Run", "Emails", "Mean SD of overall", "Same primary outcome", "Same stated facts", "Same handling",
                  "Mean SD of JIS"], rows)]
    h6 = v["h6"]
    out.append(f'<p class="note">H6 (A-6L vs D-6L, per-email SD of overall over {s.get("generations")} generations): estimate '
               f'{num(h6.get("estimate"), 3)}, p = {pv(h6.get("p"))} (Holm {pv(h6.get("p_holm"))}); {esc(h6.get("result"))}.</p>')
    rows = [[code(n), x.get("groups"), num(x.get("mean_distinct_values_per_tag_kind")), pct(x.get("contradiction_rate"))]
            for n, x in sorted(s["cross_email"].items())]
    out.append("<h3>Cross-email consistency</h3>" + table(["Run", "Tag and fact-type groups", "Distinct values per group",
                                                             "Contradiction rate"], rows))
    return "".join(out)


def t_volume(v: dict) -> str:
    return (f'<p>Natural test block: <b>{v[NAT]["emails"]}</b> emails; stress set: <b>{v[STRESS]["emails"]}</b> rewritten '
            "emails. An email can carry several tags and situations.</p>")


def t_errors(v: dict) -> str:
    rows = [[esc(a["claim"]), a["count"], ", ".join(esc(run_label(r)) for r in a["runs"])] for a in v["top_unsupported"]]
    out = [f"<h3>Most frequent unsupported claims ({v['distinct_claims']} distinct claims over {v['replies']} valid replies)"
           "</h3>" + table(["Claim (first wording)", "Replies", "Runs"], rows)]
    agg: dict = {}
    for r in v["severity"]:
        k = (r["category"], r["severity"])
        agg[k] = agg.get(k, 0) + r["n"]
    cats = sorted({k[0] for k in agg if k[0]})
    rows = [[esc(c)] + [agg.get((c, s), 0) for s in ("critical", "major", "minor")] for c in cats]
    out.append("<h3>Logged errors by category and severity (all runs, natural test emails)</h3>" +
               table(["Category", "Critical", "Major", "Minor"], rows))
    return "".join(out)


def t_evolution(v: dict) -> str:
    rows = [[esc(r["layer_version"]), f"dev-{esc(r['dev_part'])}", r["n"], pct(r["defect_free"]), pct(r["acceptable"]),
             num(r["qi"]), pct(r["jis"])] for r in sorted(v["dev"], key=lambda r: (r["dev_part"], r["layer_version"]))]
    out = ["<h3>A-6L on the natural development emails</h3>" +
           table(["Layer", "Part", "n", "Defect-free", "Acceptable", "QI", "JIS"], rows)]
    rows = [[esc(r["version"]), r["items"], r["tokens"], "yes" if r["final"] else "no", "yes" if r["used_on_test"] else "no"]
            for r in v["layers"]]
    out.append("<h3>Layer versions</h3>" + table(["Version", "Items", "Tokens", "Final", "Used on test"], rows))
    rows = [[code(r["run_name"]), pct(r["defect_free"]), pct(r["acceptable"]), num(r["qi"]), pct(r["jis"])] for r in v["test"]]
    out.append("<h3>Test: layer v1 vs the final layer</h3>" + table(["Run", "Defect-free", "Acceptable", "QI", "JIS"], rows))
    return "".join(out)


def t_classification(v: dict) -> str:
    cal = v["calibration"]
    rows = [[esc(c["label"]), num(c["micro_f1"], 3), num(c["macro_f1"], 3), num(c["subset_accuracy"], 3),
             num(c["hamming_loss"], 3), num((cal.get(k) or {}).get("ece"), 3)] for k, c in v["classifiers"].items()]
    out = [table(["Classifier", "Micro F1", "Macro F1", "Subset accuracy", "Hamming loss", "ECE (tag confidences)"], rows)]
    rows = [[code(r["run_name"]), esc(r.get("router")), r.get("emails"), num(r.get("recall"), 3), num(r.get("recall_routable"), 3)]
            for r in v["routing"]]
    out.append("<h3>Routing on the natural test emails</h3>" + table(["Run", "Router", "Emails", "Routing recall",
                                                                      "Recall of routable items"], rows))
    rows = [[code(k), esc(x.get("router")), esc(x.get("classifier_prompt")), esc(x.get("model")), x.get("max_tag_sections")]
            for k, x in v["routers"].items()]
    out.append("<h3>Routers (chosen on dev-A in Phase 3)</h3>" + table(["Configuration", "Router", "Classifier prompt",
                                                                       "Model", "Max tag sections"], rows))
    return "".join(out)


def t_cost_quality(v: dict) -> str:
    pe = v["primary"]
    if v.get("generation_cost_only"):
        rows = [[code(p["run_name"]), num(p["api_usd"], 5), num(p["api_per_acceptable_usd"], 5), pct(p[pe]), pct(p["acceptable"]),
                 "yes" if p["run_name"] in v["pareto"][pe] else "", "yes" if p["run_name"] in v["pareto"]["acceptable"] else ""]
                for p in v["points"]]
        return (table(["Run", "Generation cost per reply (USD)", "Generation cost per acceptable reply (USD)",
                       pe.replace("_", "-"), "Acceptable", f"Pareto ({pe.replace('_', '-')})", "Pareto (acceptable)"], rows) +
                '<p class="note">The cost of a configuration is its generation cost: the API cost of the calls that produce its '
                "replies (generation, plus classification for the architecture configurations) at the common price basis. "
                "Review and correction time are not part of it; the pre-registered cost model of the H1 verdict rule is "
                "described in the Verdicts view.</p>")
    rows = [[code(p["run_name"]), num(p["api_usd"], 5), num(p["api_per_acceptable_usd"], 5), pct(p[pe]), pct(p["acceptable"]),
             num(p["cost_model_chf"], 3), "yes" if p["run_name"] in v["pareto"][pe] else "",
             "yes" if p["run_name"] in v["pareto"]["acceptable"] else ""] for p in v["points"]]
    out = [table(["Run", "API cost per email (USD)", "API cost per acceptable (USD)", pe.replace("_", "-"), "Acceptable",
                  "Cost model per email (CHF)", f"Pareto ({pe.replace('_', '-')})", "Pareto (acceptable)"], rows)]
    bp = v["base_params"]
    out.append(f'<p class="note">Cost model (Phase 8): review {num(bp["review_minutes"], 1)} min per email, correction '
               f'{num(bp["correction_minutes"], 1)} min per non-acceptable reply, CHF {num(bp["hourly_rate_chf"], 0)} per hour; '
               "each assumption at both ends of its range, then all low and all high.</p>")
    scen = v["scenarios"]
    rows = [[code(r["run_name"])] + [num(r.get(s), 3) for s in scen] + [r.get("rank_base"), f"{r['rank_min']}–{r['rank_max']}"]
            for r in v["sensitivity"]]
    out.append("<h3>Sensitivity (cost per email, CHF)</h3>" + table(["Run"] + [s.replace("_", " ") for s in scen] +
                                                                   ["Rank (base)", "Rank range"], rows))
    rows = [[esc(r["category"]), num(r["usd"], 2), num(r["chf"], 2)] for r in v["fixed"]]
    out.append("<h3>One-off API spend of the project by category</h3>" + table(["Category", "USD", "CHF"], rows))
    return "".join(out)


def t_auto_send(v: dict) -> str:
    rows = [[esc(r["rule"]), esc(r["endpoint"]), esc(r["query_type"]), num(r["threshold"]), r["dev_emails"], r["dev_sent"],
             num(r["dev_wilson_lb"], 3), r["test_emails"], r["test_sent"], pct(r["test_coverage"]),
             pct(r["test_rate_sent_primary"]), pct(r["test_rate_sent_acceptable"])] for r in v["rows"]]
    s = v["signal"]
    return (table(["Rule", "Endpoint", "Query type", "Threshold", "Dev emails", "Dev sent", "Dev Wilson bound", "Test emails",
                   "Test sent", "Coverage", "Primary rate (sent)", "Acceptable rate (sent)"], rows) +
            f'<p class="note">Signal ({esc(v["config"])}, {v["signal_emails"]} natural test emails): routing confidence at or '
            f'above the threshold, no escalation flag ({s["escalation"]} replies flagged) and every deterministic check counted '
            f'in JIS and every format check passed ({s["checks_failed"]} replies with a failed check). Thresholds are chosen on '
            "the natural dev emails only; the curves on test are descriptive.</p>")


def t_cases(v: dict) -> str:
    sel = v["selection"]
    opts = "".join(f'<option value="{i}">{esc(s["key"])} · {esc(s["selected_as"].replace("_", " "))} · '
                   f'{esc(next((c["subject"] for c in v["cases"] if c["key"] == s["key"]), ""))[:70]}</option>'
                   for i, s in enumerate(sel["selected"]))
    demo = ", ".join(f"{esc(k.replace('_', ' '))}: {code(sel['demo'][k])}" for k in sel["demo_order"])
    rules = "; ".join(f"<i>{esc(c['id'].replace('_', ' '))}</i>: {esc(c['rule'])}" for c in sel["categories"])
    return (f'<p class="note">{len(sel["selected"])} test emails chosen by a seeded rule (seed {sel["seed"]}): in a fixed random '
            f"order of the test emails, the first emails of each category ({rules}), then natural emails per query type and "
            f"situation. Demo emails of the presentation: {demo}.</p>"
            f'<label for="case-select">Email: </label><select id="case-select">{opts}</select>'
            '<div id="case-view"></div>')


TABLES = {"overview": t_overview, "verdicts": t_verdicts, "groups": t_groups, "coverage": t_coverage,
          "model_gap": t_model_gap, "consistency": t_consistency, "volume": t_volume, "errors": t_errors,
          "evolution": t_evolution, "classification": t_classification, "cost_quality": t_cost_quality,
          "auto_send": t_auto_send, "cases": t_cases}

CSS = """
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#1f2933;background:#f7f8fa}
header{background:#1f3a5f;color:#fff;padding:18px 28px}header h1{margin:0 0 6px;font-size:22px}header p{margin:2px 0;font-size:13px;opacity:.9}
nav{position:sticky;top:0;z-index:5;background:#fff;border-bottom:1px solid #d9dee5;padding:8px 20px;display:flex;flex-wrap:wrap;gap:6px}
nav a{font-size:13px;color:#1f3a5f;text-decoration:none;padding:4px 8px;border-radius:4px;background:#eef2f7}nav a:hover{background:#d9e3f0}
main{padding:10px 28px 60px;max-width:1500px;margin:0 auto}section.view{scroll-margin-top:90px;background:#fff;border:1px solid #e3e7ec;border-radius:8px;margin:18px 0;padding:14px 20px}
section.view h2{margin:4px 0 4px;color:#1f3a5f}p.purpose{color:#52606d;margin:0 0 10px}h3{font-size:15px;margin:16px 0 6px}
.plot{width:100%;min-height:380px;margin:8px 0}.tw{overflow-x:auto}table{border-collapse:collapse;font-size:12.5px;margin:6px 0 10px;min-width:60%}
th,td{border:1px solid #dfe3e8;padding:4px 7px;text-align:left;vertical-align:top}th{background:#f1f4f8}tbody tr:nth-child(even){background:#fafbfc}
code{font-size:12px;background:#f1f4f8;padding:0 3px;border-radius:3px}.note{font-size:12.5px;color:#52606d}.verdict{font-size:15px}
.cls{padding:1px 6px;border-radius:3px;color:#fff;font-size:11.5px}.cls.harmful{background:#d62728}.cls.benefits{background:#2ca02c}
.cls.not_worth_its_cost{background:#ff7f0e}.cls.limited{background:#8a8f98}select{font-size:13px;padding:4px;max-width:100%}
.case-email{background:#f7f9fc;border:1px solid #dfe3e8;border-radius:6px;padding:10px 14px;margin:10px 0}
.case-email pre,.reply pre{white-space:pre-wrap;font-family:inherit;font-size:13px;margin:6px 0}
.replies{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:12px}
.reply{border:1px solid #dfe3e8;border-radius:6px;padding:8px 12px;background:#fff}.reply h4{margin:2px 0 6px;font-size:14px}
.badge{display:inline-block;font-size:11.5px;padding:1px 6px;border-radius:3px;margin-right:4px;color:#fff}.ok{background:#2ca02c}.no{background:#d62728}.na{background:#8a8f98}
.small{font-size:12px;color:#52606d}ul.errs{margin:4px 0 4px 18px;padding:0;font-size:12.5px}
"""

JS = r"""
(function(){
  const specs = JSON.parse(document.getElementById('figure-specs').textContent);
  for (const id in specs) {
    const el = document.getElementById(id);
    if (el && window.Plotly) { Plotly.newPlot(el, specs[id].data, specs[id].layout, {responsive: true, displaylogo: false}); }
  }
  const casesEl = document.getElementById('view-data-cases');
  if (!casesEl) return;
  const data = JSON.parse(casesEl.textContent);
  const sel = document.getElementById('case-select');
  const view = document.getElementById('case-view');
  function el(tag, text, cls) { const e = document.createElement(tag); if (text !== undefined && text !== null) e.textContent = String(text); if (cls) e.className = cls; return e; }
  function badge(v, label) { return el('span', label + (v === null || v === undefined ? ' n/a' : (v ? ' yes' : ' no')), 'badge ' + (v === null || v === undefined ? 'na' : (v ? 'ok' : 'no'))); }
  function fmt(x, nd) { return (x === null || x === undefined) ? '–' : Number(x).toFixed(nd); }
  function render(i) {
    const c = data.cases[i];
    view.innerHTML = '';
    const box = el('div', null, 'case-email');
    box.appendChild(el('h3', c.key + ' · ' + c.subject));
    box.appendChild(el('div', 'Split: ' + c.split + ' · queue: ' + c.queue + ' · priority: ' + c.priority + ' · query type: ' + c.query_type + ' · situation: ' + c.situation, 'small'));
    box.appendChild(el('div', 'Gold tags: ' + c.tags_gold.join(', ') + ' · situations: ' + (c.situations.length ? c.situations.join(', ') : 'none'), 'small'));
    box.appendChild(el('pre', c.body));
    view.appendChild(box);
    const pt = el('table'); const th = el('thead'); const hr = el('tr');
    ['Classifier', 'Predicted tags', 'Predicted situations', 'Primary tag'].forEach(h => hr.appendChild(el('th', h)));
    th.appendChild(hr); pt.appendChild(th); const tb = el('tbody');
    c.predictions.forEach(p => { const tr = el('tr'); [p.label, p.tags.join(', '), p.situations.join(', ') || 'none', p.primary].forEach(x => tr.appendChild(el('td', x))); tb.appendChild(tr); });
    c.routing.forEach(r => { const tr = el('tr'); ['Routed by ' + r.config_id, r.tags.join(', '), r.situations.join(', ') || 'none', ''].forEach(x => tr.appendChild(el('td', x))); tb.appendChild(tr); });
    pt.appendChild(tb); const tw = el('div', null, 'tw'); tw.appendChild(pt); view.appendChild(el('h3', 'Labels and routing')); view.appendChild(tw);
    view.appendChild(el('h3', 'Replies and reviews'));
    const grid = el('div', null, 'replies');
    c.runs.forEach(r => {
      const card = el('div', null, 'reply');
      card.appendChild(el('h4', r.run_name.replace('/none', '')));
      const b = el('div'); b.appendChild(badge(r.acceptable, 'acceptable')); b.appendChild(badge(r.defect_free, 'defect-free'));
      b.appendChild(el('span', ' QI ' + fmt(r.qi, 2) + ' · JIS ' + (r.jis === null || r.jis === undefined ? '–' : (100 * r.jis).toFixed(0) + '%') + (r.needs_escalation ? ' · escalation flagged' : ''), 'small'));
      card.appendChild(b);
      if (r.system_error) { card.appendChild(el('p', 'System error: no valid reply (' + (r.problem || 'refused or no result') + ').', 'small')); }
      else { card.appendChild(el('pre', r.response)); }
      const sc = Object.keys(r.scores || {}).map(k => k.replace('_', ' ') + ' ' + r.scores[k]).join(' · ');
      if (sc) card.appendChild(el('div', 'Scores: ' + sc, 'small'));
      if (r.errors && r.errors.length) { const ul = el('ul', null, 'errs'); r.errors.forEach(e => ul.appendChild(el('li', e.category + ' (' + e.severity + '): ' + (e.evidence || '')))); card.appendChild(el('div', 'Errors logged by the reviewer:', 'small')); card.appendChild(ul); }
      if (r.unsupported_claims && r.unsupported_claims.length) { const ul = el('ul', null, 'errs'); r.unsupported_claims.forEach(u => ul.appendChild(el('li', u.claim + ' — ' + (u.reason || '')))); card.appendChild(el('div', 'Unsupported claims:', 'small')); card.appendChild(ul); }
      if (r.improvement_note) card.appendChild(el('div', 'Improvement note: ' + r.improvement_note, 'small'));
      if (r.corrected_response) { const d = el('details'); d.appendChild(el('summary', 'Corrected reply (' + (r.correction_source || 'review') + ')')); d.appendChild(el('pre', r.corrected_response)); card.appendChild(d); }
      grid.appendChild(card);
    });
    view.appendChild(grid);
  }
  sel.addEventListener('change', () => render(Number(sel.value)));
  render(0);
})();
"""


def _blob(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/").replace("<!--", "<\\!--")


def figure_specs(views: dict) -> tuple[dict, dict]:
    """Plotly specifications of every figure, and the figure ids of each view."""
    specs, ids = {}, {}
    for vid, _t, _p in VIEWS:
        ids[vid] = []
        for fid, _title, fig in PL.view_figures(vid, views[vid]):
            specs[f"fig-{fid}"] = json.loads(pio.to_json(fig, validate=False, pretty=False, engine="json"))
            ids[vid].append(f"fig-{fid}")
    return specs, ids


def extra_view() -> dict | None:
    """The Phase 10 view (within-generation comparison, exploratory) when its tables exist in results.sqlite."""
    from src.dashboard import exploratory_view as XV

    v = XV.view_data()
    if v is None:
        return None
    specs = {f"fig-{fid}": json.loads(pio.to_json(fig, validate=False, pretty=False, engine="json"))
             for fid, _t, fig in XV.figures(v)}
    return {"id": XV.VID, "title": XV.TITLE, "purpose": XV.PURPOSE, "data": v, "specs": specs, "tables": XV.tables_html(v)}


EXTRA_JS = r"""
(function(){
  const specs = JSON.parse(document.getElementById('figure-specs-extra').textContent);
  for (const id in specs) {
    const el = document.getElementById(id);
    if (el && window.Plotly) { Plotly.newPlot(el, specs[id].data, specs[id].layout, {responsive: true, displaylogo: false}); }
  }
})();
"""


def build_html(views: dict, plotly_js: str, extra: dict | list | None = None) -> str:
    """The static page: the Phase 9 views, then the extra views (one dict, or a list of them) in order."""
    if "</script" in plotly_js.lower():
        raise ValueError("the Plotly bundle cannot be embedded inline")
    extras = [] if not extra else (list(extra) if isinstance(extra, list) else [extra])
    specs, ids = figure_specs(views)
    meta = views["meta"]
    nav = "".join(f'<a href="#view-{vid}">{esc(t)}</a>' for vid, t, _p in VIEWS)
    for ex in extras:
        nav += f'<a href="#view-{ex["id"]}">{esc(ex["title"])}</a>'
    secs = []
    for vid, title, purpose in VIEWS:
        figs = "".join(f'<div class="plot" id="{fid}"></div>' for fid in ids[vid])
        secs.append(f'<section class="view" id="view-{vid}"><h2>{esc(title)}</h2><p class="purpose">{esc(purpose)}</p>'
                    f'{figs}{TABLES[vid](views[vid])}</section>')
    blobs = "".join(f'<script type="application/json" id="view-data-{vid}">{_blob(views[vid])}</script>' for vid, _t, _p in VIEWS)
    tail = ""
    xspecs: dict = {}
    for ex in extras:
        figs = "".join(f'<div class="plot" id="{fid}"></div>' for fid in ex["specs"])
        secs.append(f'<section class="view" id="view-{ex["id"]}"><h2>{esc(ex["title"])}</h2>'
                    f'<p class="purpose">{esc(ex["purpose"])}</p>{figs}{ex["tables"]}</section>')
        blobs += f'<script type="application/json" id="view-data-{ex["id"]}">{_blob(ex["data"])}</script>'
        xspecs.update(ex["specs"])
    if extras:
        tail = (f'<script type="application/json" id="figure-specs-extra">{_blob(xspecs)}</script>'
                f'<script>{EXTRA_JS}</script>')
    head = (f'<p>{esc(meta["author"])}</p><p>Data: <code>{esc(meta["source"])}</code> · primary endpoint '
            f'<b>{esc(meta["primary"])}</b> · final layer {esc(meta["final_layer"])} · {meta["emails"][NAT]} natural test emails '
            f'and {meta["emails"][STRESS]} stress emails · {len(meta["runs"])} configuration–layer runs</p>')
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>CAS project dashboard</title><style>{CSS}</style><script>{plotly_js}</script></head><body>"
            f"<header><h1>{esc(meta['title'])} — analysis dashboard</h1>{head}</header><nav>{nav}</nav><main>{''.join(secs)}</main>"
            f'<script type="application/json" id="view-data-meta">{_blob(meta)}</script>{blobs}'
            f'<script type="application/json" id="figure-specs">{_blob(specs)}</script><script>{JS}</script>{tail}</body></html>\n')
