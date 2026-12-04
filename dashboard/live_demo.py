"""Live demo page: one test email, one GPT reply, one Claude review (live, synchronous API calls).

New email draws a random English test email; the two drop-down menus choose the generation model and the
architecture; Generate answer sends the configuration's request of the test run to OpenAI; Review answer sends the
reply to the frozen Claude reviewer, which scores it on the seven criteria of the rubric. The logic is in
`src/demo/live.py`; this file is only the page. Nothing is written to the project folder.

Run on Windows with `run_live_demo.bat` (double click), or from the project folder in a Python environment with the
packages of `dashboard/live_demo_requirements.txt`:
`python -m streamlit run dashboard/live_demo.py --server.port 8502` (see `dashboard/LIVE_DEMO.md`).
"""
from __future__ import annotations

import html
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from src.demo import live as L  # noqa: E402

st.set_page_config(page_title="CAS project - live demo", layout="wide")
st.markdown("""
<style>
.demo-box {border: 1px solid rgba(128,128,128,.35); border-radius: 8px; padding: 12px 16px; line-height: 1.5;
           margin-bottom: .6rem;}
.demo-meta {color: rgba(128,128,128,1); font-size: .9rem; margin-bottom: .4rem;}
</style>
""", unsafe_allow_html=True)

ss = st.session_state
ss.setdefault("email_key", None)
ss.setdefault("runs", [])        # replies generated for the current email, oldest first
ss.setdefault("error", "")
ss.setdefault("spent", 0.0)      # USD spent on live calls in this browser session


def box(text: str) -> None:
    """The text as it is: escaped, with line breaks as <br>, so Markdown never reformats it."""
    body = html.escape((text or "").strip("\n")).replace("\n", "<br>")
    st.markdown(f'<div class="demo-box">{body}</div>', unsafe_allow_html=True)


def meta(text: str) -> None:
    st.markdown(f'<div class="demo-meta">{html.escape(text)}</div>', unsafe_allow_html=True)


def usd(x: float | None) -> str:
    return "n/a" if x is None else f"${x:.4f}"


def yes_no(x) -> str:
    return "n/a" if x is None else ("yes" if bool(x) else "no")


def open_email(key: str) -> None:
    ss.email_key = key
    ss.runs = []
    ss.error = ""


# ---- actions (handled before the page is drawn) ----------------------------------------------


def on_new_email() -> None:
    open_email(L.random_email(exclude=ss.email_key)["key"])


def on_open_key() -> None:
    key = (ss.get("key_input") or "").strip().upper()
    if key in L.emails():
        open_email(key)
    else:
        ss.error = f"There is no test email with the key '{key}'."


# ---- header -------------------------------------------------------------------------------------

st.title("Live demo: one email, one reply, one review")
st.caption("A random English test email is answered by the chosen GPT model and architecture with the project's own "
           "prompts, then scored by the project's Claude reviewer on the seven criteria of the rubric. Every button press "
           "is a live, synchronous API call (no batch, no cache); nothing is written to the project.")

keys = L.keys_present()
k1, k2, _ = st.columns([1, 1, 3])
k1.markdown(f"OpenAI key in .env: **{'found' if keys['openai'] else 'missing'}**")
k2.markdown(f"Anthropic key in .env: **{'found' if keys['anthropic'] else 'missing'}**")

c1, c2, c3 = st.columns([1, 1.3, 2.4])
with c1:
    st.write("")
    st.write("")
    st.button("New email", type="primary", on_click=on_new_email)
with c2:
    model_label = st.selectbox("Model", [name for _, name in L.MODELS], index=2, key="model")
with c3:
    arch_label = st.selectbox("Architecture", [name for _, name in L.ARCHITECTURES], index=2, key="arch")
model_key = next(k for k, name in L.MODELS if name == model_label)
arch = next(k for k, name in L.ARCHITECTURES if name == arch_label)
cfg_id = L.config_id(arch, model_key)
available, why = L.availability(arch, model_key)

with st.expander("Open a specific test email by its key"):
    st.text_input("Email key (for example T012668, T018030 or ST017458 from the demo script)", key="key_input")
    st.button("Open email", on_click=on_open_key)

if ss.error:
    st.error(ss.error)
    ss.error = ""

if not ss.email_key:
    st.info("Press **New email** to draw a random test email.")
    st.stop()

row = L.email(ss.email_key)

# ---- email ---------------------------------------------------------------------------------------

st.subheader("1. Customer email")
meta(f"{row['key']} · {L.SPLIT_NAMES.get(row['split'], row['split'])} · queue {row['queue']} · priority "
     f"{row['priority']} · {L.QUERY_TYPES.get(row['query_type'], row['query_type'])}")
meta("Topics (dataset tags): " + (", ".join(L.tag_names(row["tags_gold"])) or "none") + " · Situations: "
     + (", ".join(L.situation_names(row["situations"])) or "none"))
st.markdown(f"**Subject:** {html.escape(row['subject'] or '(no subject)')}", unsafe_allow_html=True)
box(row["body"])

# ---- generation ------------------------------------------------------------------------------------

st.subheader("2. Answer by GPT")
if available:
    meta(f"Configuration {cfg_id} · {L.snapshot(cfg_id)} · {L.effort_label(cfg_id)} · layer "
         f"{L.layer_version(cfg_id)}. {L.ARCH_NOTES[arch]}")
    routed = L.routed_for(cfg_id, row["key"])
    if routed is not None:
        meta("Classification of this email (the router's output in the test run): topics "
             + (", ".join(L.tag_names(routed["tags"])) or "none") + " · situations "
             + (", ".join(L.situation_names(routed["situations"])) or "none"))
else:
    st.warning(why)

if st.button("Generate answer", type="primary", disabled=not available):
    with st.spinner(f"Waiting for {model_label} ({cfg_id}) ..."):
        try:
            res = L.generate(cfg_id, row)
            ss.runs.append({"gen": res, "review": None})
            ss.spent += res["cost_usd"]
        except Exception as exc:  # noqa: BLE001 - shown on the page without keys
            st.error(L.friendly(exc))

run = ss.runs[-1] if ss.runs else None
if run:
    g = run["gen"]
    st.markdown(f"**Reply by {L.model_name(g['cfg_id'].split('-', 1)[1])} · "
                f"{L.arch_name(g['cfg_id'].split('-', 1)[0])}** ({g['cfg_id']})")
    if g["ok"]:
        p = g["parsed"]
        box(p["response"])
        details = [f"needs escalation: {yes_no(p.get('needs_escalation'))}",
                   "information requested: " + ("; ".join(p.get("info_requested") or []) or "none")]
        if "items_applied" in p:
            details.append("guidance items applied: " + (", ".join(p.get("items_applied") or []) or "none"))
        meta(" · ".join(details))
    else:
        last = g["attempts"][-1]
        st.error(f"No technically valid reply after {len(g['attempts'])} attempts: {last['reason']}.")
    u = g["usage"]
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Time", f"{g['latency_ms'] / 1000:.1f} s")
    m2.metric("Input tokens", f"{u['input']:,}", help=f"{u['cached']:,} read from the provider's prompt cache")
    m3.metric("Output tokens", f"{u['output']:,}", help=f"{u['reasoning']:,} of them reasoning tokens")
    m4.metric("Generation cost", usd(g["cost_usd"]), help="Standard (synchronous) price of configs/prices.yaml")
    if len(g["attempts"]) > 1:
        meta(f"The first reply failed the technical check ({g['attempts'][0]['reason']}) and was regenerated once, "
             "as in the pipeline.")
    with st.expander("What GPT received (the prompt of the test run)"):
        st.markdown("**System part** (the same for every email of this configuration)")
        st.code(g["system"], language=None, wrap_lines=True)
        st.markdown("**User part** (this email)")
        st.code(g["user"], language=None, wrap_lines=True)

# ---- review ------------------------------------------------------------------------------------------

st.subheader("3. Review by Claude")
fr = L.frozen_reviewer()
meta(f"Reviewer {fr['model']} with the rubric {fr['reviewer_prompt']} (frozen in Phase 5). It receives the email, the "
     "reply and the company's technical document only: never the structured layer, the model or the configuration.")
can_review = bool(run and run["gen"]["ok"])
if st.button("Review answer", type="primary", disabled=not can_review):
    with st.spinner(f"Waiting for {fr['model']} ..."):
        try:
            run["review"] = L.review(row, run["gen"]["parsed"]["response"])
            ss.spent += run["review"]["cost_usd"]
        except Exception as exc:  # noqa: BLE001 - shown on the page without keys
            st.error(L.friendly(exc))
if not run:
    st.info("Generate an answer first.")

if run and run["review"]:
    rr = run["review"]
    r, ep = rr["review"], rr["endpoints"]
    e1, e2, e3, e4 = st.columns(4)
    e1.metric("Acceptable", yes_no(ep["acceptable"]),
              help="Overall >= 4, factual accuracy >= 4 and no critical error (computed in code)")
    e2.metric("Defect-free", yes_no(ep["defect_free"]), help="Acceptable and no error of any severity")
    e3.metric("Quality index (QI)", f"{ep['qi']:.2f}", help="Mean of the six dimension scores (overall excluded)")
    e4.metric("Overall", f"{r['scores']['overall']} / 5")
    table = pd.DataFrame([{"Criterion": L.CRITERIA[d][0], "Score": int(r["scores"][d]), "What it measures": L.CRITERIA[d][1]}
                          for d in L.rv.SCORES])
    st.dataframe(table, hide_index=True, column_config={
        "Score": st.column_config.ProgressColumn("Score (1-5)", min_value=0, max_value=5, format="%d")})
    if r.get("errors"):
        st.markdown("**Errors found**")
        st.markdown("\n".join(f"- **{html.escape(e['category'])}** ({html.escape(e['severity'])}): "
                              f"{html.escape(e['evidence'])}" for e in r["errors"]), unsafe_allow_html=True)
    else:
        meta("No errors found.")
    if r.get("unsupported_claims"):
        st.markdown("**Claims not supported by the documentation**")
        st.markdown("\n".join(f"- {html.escape(c['claim'])} ({html.escape(c['reason'])})"
                              for c in r["unsupported_claims"]), unsafe_allow_html=True)
    meta(f"Review: {rr['latency_ms'] / 1000:.1f} s · {rr['usage']['input']:,} input tokens "
         f"({rr['usage']['cached']:,} cached) · {rr['usage']['output']:,} output tokens · cost {usd(rr['cost_usd'])}")
    with st.expander("Reviewer's analysis, improvement note and corrected reply"):
        st.markdown("**Analysis**")
        box(r.get("analysis", ""))
        st.markdown("**Improvement note**")
        box(r.get("improvement_note", ""))
        st.markdown("**Corrected reply**")
        box(r.get("corrected_response", ""))
        if r.get("td_sections_used"):
            meta("Sections of the technical document used: " + ", ".join(r["td_sections_used"]))

# ---- context -------------------------------------------------------------------------------------------

if available:
    stored = L.stored_outcome(cfg_id, row["key"])
    with st.expander(f"This email with {cfg_id} in the project's test run"):
        if stored is None:
            st.write("This configuration has no stored result for this email.")
        else:
            s = stored["scores"]
            meta(f"Acceptable {yes_no(stored['acceptable'])} · defect-free {yes_no(stored['defect_free'])} · QI "
                 f"{stored['qi']:.2f} · overall {s['overall']} / 5 · "
                 + " · ".join(f"{L.CRITERIA[d][0].lower()} {s[d]}" for d in L.rv.DIMENSIONS)
                 + f" · processing {stored.get('processing') or 'n/a'}")
            box(stored.get("response") or "")

if len(ss.runs) > 1:
    st.subheader("Replies to this email in this session")
    rows = []
    for x in ss.runs:
        g, rv_ = x["gen"], x["review"]
        rows.append({"Configuration": g["cfg_id"], "Model": L.model_name(g["cfg_id"].split("-", 1)[1]),
                     "Architecture": L.arch_name(g["cfg_id"].split("-", 1)[0]),
                     "Acceptable": yes_no(rv_["endpoints"]["acceptable"]) if rv_ else "not reviewed",
                     "Overall": rv_["review"]["scores"]["overall"] if rv_ else None,
                     "QI": round(rv_["endpoints"]["qi"], 2) if rv_ else None,
                     "Generation cost": usd(g["cost_usd"]), "Review cost": usd(rv_["cost_usd"]) if rv_ else ""})
    st.dataframe(pd.DataFrame(rows), hide_index=True)

st.caption(f"Spent on live API calls in this session: {usd(ss.spent)} (standard prices of configs/prices.yaml).")
