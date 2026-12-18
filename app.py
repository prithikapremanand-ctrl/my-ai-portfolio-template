"""NGO Donation Insight & Thank-You Writer (Streamlit + Groq + pandas)."""
from __future__ import annotations

import io
import zipfile
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

import core
import llm

SAMPLE_PATH = Path(__file__).parent / "data" / "donations.csv"
MAX_BULK = 300

st.set_page_config(page_title="NGO Donation Insight & Thank-You Writer", page_icon="💌", layout="wide")
st.title("💌 NGO Donation Insight & Thank-You Writer")
st.caption(
    "Analyse donation records with pandas, then write accurate, personalised thank-you letters "
    "with AI. Amounts and campaigns are inserted by Python, never typed by the AI."
)

# ----------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Settings")
    ngo_name = st.text_input("NGO name (appears in letters)", value="Hope Foundation")
    version = st.selectbox(
        "Prompt version",
        ["v1", "v2"],
        help="v1 = baseline prompt. v2 = same prompt plus stricter rules about impact claims.",
    )
    large_threshold = st.number_input(
        "Large-gift threshold (INR)", min_value=1000, value=core.DEFAULT_LARGE_GIFT, step=50_000,
        help="Gifts at or above this get a formal tone and a 'manual review' flag.",
    )
    use_fallback = st.checkbox(
        "Use built-in fallback letter if the AI fails", value=False,
        help="Off by default so failures are visible. Fallback letters are clearly labelled.",
    )
    st.divider()
    model = llm.get_model()
    st.markdown(f"**Model:** `{model}`")
    if llm.get_api_key():
        st.success("GROQ_API_KEY found")
    else:
        st.warning("GROQ_API_KEY not found. Analytics work, but AI features are disabled.")

# ------------------------------------------------------------------- data
st.subheader("1. Upload donations")
uploaded = st.file_uploader("Upload donations.csv", type=["csv"])
use_sample = st.checkbox("Or use the bundled sample data (data/donations.csv)")


@st.cache_data(show_spinner=False)
def load_data(raw_bytes: bytes):
    return core.load_and_validate(io.BytesIO(raw_bytes))


if uploaded is not None:
    raw_bytes, source_name = uploaded.getvalue(), uploaded.name
elif use_sample:
    raw_bytes, source_name = SAMPLE_PATH.read_bytes(), "sample data"
else:
    st.info("Upload a CSV with the columns: " + ", ".join(core.REQUIRED_COLUMNS))
    st.stop()

try:
    df, load_notes = load_data(raw_bytes)
except core.DataError as exc:
    st.error(f"❌ {exc}")
    st.stop()

st.success(f"Loaded {len(df)} donations from {source_name}.")
for note in load_notes:
    st.warning(note)

tab_overview, tab_letters, tab_summary = st.tabs(["📊 Insights", "✉️ Thank-you letters", "📝 Board summary"])

# --------------------------------------------------------------- overview
with tab_overview:
    k = core.kpis(df)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total raised", core.format_inr(k["total"]))
    c2.metric("Donations", k["count"])
    c3.metric("Average gift", core.format_inr(k["average"]))
    c4.metric("Repeat-donor rate", f"{k['repeat_rate']:.1f}%")
    c5.metric("Unique donors", k["unique_donors"])
    st.caption("Repeat-donor rate = share of donations where first_time is 'No'.")

    st.markdown("**Data preview**")
    st.dataframe(df.drop(columns="month").assign(donated_on=df["donated_on"].dt.date))

    camp, mon = core.by_campaign(df), core.by_month(df)
    left, right = st.columns(2)
    with left:
        st.markdown("**Total donated by campaign (INR)**")
        st.bar_chart(camp.set_index("campaign")["total"])
        st.dataframe(camp)
    with right:
        st.markdown("**Total donated by month (INR)**")
        st.bar_chart(mon.set_index("month")["total"])
        st.dataframe(mon)

# ---------------------------------------------------------------- letters
def make_letter(row: pd.Series) -> dict:
    """Build one final letter. Returns a dict with letter text, source and any problems."""
    seg = core.segment_for(row, large_threshold)
    values = core.values_for_row(row, ngo_name)
    cache = st.session_state.setdefault("template_cache", {})
    key = (seg, version, model)
    source, notice = "AI", ""
    if key in cache:
        info = cache[key]
    else:
        try:
            info = llm.generate_letter_template(seg, version, model)
            cache[key] = info
        except llm.LLMError as exc:
            if not use_fallback:
                return {"error": str(exc), "seg": seg, "fatal": not isinstance(exc, llm.LetterGenerationError)}
            subject, body = core.fallback_letter(seg)
            info = {"template": core.assemble_template(subject, body, seg.donor_type), "attempts": 0}
            source, notice = "FALLBACK", f"AI unavailable or rejected ({exc}). Built-in fallback used."
    final = core.fill_template(info["template"], values)
    problems = core.final_check(final, values)
    return {
        "seg": seg, "template": info["template"], "final": final, "problems": problems,
        "source": source, "attempts": info.get("attempts", 0), "notice": notice,
    }


def zip_letters(letters: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in letters.items():
            zf.writestr(f"letters/{name}.txt", text)
    return buf.getvalue()


with tab_letters:
    st.markdown("**Filter donations**")
    f1, f2, f3, f4 = st.columns(4)
    sel_campaigns = f1.multiselect("Campaign", sorted(df["campaign"].unique()), default=sorted(df["campaign"].unique()))
    sel_types = f2.multiselect("Donor type", ["Individual", "Corporate"], default=["Individual", "Corporate"])
    sel_first = f3.radio("First-time donor?", ["All", "Yes", "No"], horizontal=True)
    sel_months = f4.multiselect("Month", sorted(df["month"].unique()), format_func=core.month_label)

    fdf = df[df["campaign"].isin(sel_campaigns) & df["donor_type"].isin(sel_types)]
    if sel_first != "All":
        fdf = fdf[fdf["first_time"] == sel_first]
    if sel_months:
        fdf = fdf[fdf["month"].isin(sel_months)]

    if fdf.empty:
        st.info("No donations match these filters.")
    else:
        n_large = int((fdf["amount"] >= large_threshold).sum())
        n_missing = int((fdf["campaign"] == core.UNSPECIFIED).sum())
        st.write(f"**{len(fdf)} donations selected.**")
        if n_large:
            st.warning(f"{n_large} large gift(s) (≥ {core.format_inr(large_threshold)}): formal tone, please review before sending.")
        if n_missing:
            st.warning(f"{n_missing} donation(s) have no campaign: they get a general thank-you.")
        st.dataframe(fdf.drop(columns="month").assign(donated_on=fdf["donated_on"].dt.date))

        # ---- single letter
        st.markdown("### One letter")
        labels = {
            r.donation_id: f"{r.donation_id} · {r.donor_ref} · {r.campaign} · {core.format_inr(r.amount)}"
            for r in fdf.itertuples()
        }
        choice = st.selectbox("Choose a donation", list(labels), format_func=labels.get)
        if st.button("Generate letter", type="primary"):
            row = fdf[fdf["donation_id"] == choice].iloc[0]
            with st.spinner("Writing letter..."):
                st.session_state["single"] = {"id": choice, **make_letter(row)}

        res = st.session_state.get("single")
        if res and res["id"] == choice:
            if "error" in res:
                st.error(f"❌ {res['error']}")
            else:
                if res["source"] == "FALLBACK":
                    st.warning(res["notice"])
                else:
                    st.caption(f"AI template accepted on attempt {res['attempts']} (prompt {version}).")
                if res["seg"].large:
                    st.warning("Large gift: manual review recommended before sending.")
                if res["problems"]:
                    st.error("Final check failed: " + "; ".join(res["problems"]))
                else:
                    st.success("Final check passed: exact amount and campaign present, no other numbers.")
                t1, t2 = st.tabs(["Final letter", "Template with placeholders"])
                t1.text_area("Final letter", res["final"], height=360, label_visibility="collapsed")
                t2.text_area("Template", res["template"], height=360, label_visibility="collapsed")
                st.download_button("Download this letter", res["final"], file_name=f"{choice}_thank_you.txt")

        # ---- bulk
        st.markdown("### Bulk letters")
        st.caption(
            "One AI template is written per segment (campaign + donor tone + donor type), "
            "then Python fills in each donor's exact amount, date and campaign."
        )
        if len(fdf) > MAX_BULK:
            st.warning(f"Bulk generation is limited to {MAX_BULK} donations; narrow the filters.")
        elif st.button(f"Generate letters for all {len(fdf)} selected donations"):
            letters, failed = {}, []
            segs = {core.segment_for(r, large_threshold) for _, r in fdf.iterrows()}
            progress = st.progress(0.0, text="Writing letters...")
            by_seg: dict = {}
            for i, seg in enumerate(sorted(segs, key=lambda s: s.label), start=1):
                sample_row = next(r for _, r in fdf.iterrows() if core.segment_for(r, large_threshold) == seg)
                by_seg[seg] = make_letter(sample_row)
                progress.progress(i / len(segs), text=f"Template {i} of {len(segs)}: {seg.label}")
                if by_seg[seg].get("fatal"):  # key / network / rate-limit problem: stop early
                    break
            progress.empty()
            for _, row in fdf.iterrows():
                seg = core.segment_for(row, large_threshold)
                seg_res = by_seg.get(seg)
                if not seg_res or "error" in seg_res:
                    failed.append((row["donation_id"], (seg_res or {}).get("error", "not generated")))
                    continue
                values = core.values_for_row(row, ngo_name)
                final = core.fill_template(seg_res["template"], values)
                problems = core.final_check(final, values)
                if problems:
                    failed.append((row["donation_id"], "; ".join(problems)))
                else:
                    letters[f"{row['donation_id']}_{row['donor_ref']}"] = final
            st.session_state["bulk"] = {
                "letters": letters, "failed": failed, "n_templates": len(segs),
                "at": datetime.now().strftime("%H:%M:%S"),
                "fallback_used": any(r.get("source") == "FALLBACK" for r in by_seg.values() if "error" not in r),
            }

        bulk = st.session_state.get("bulk")
        if bulk:
            st.success(f"{len(bulk['letters'])} letters ready ({bulk['n_templates']} AI templates, generated {bulk['at']}).")
            if bulk["fallback_used"]:
                st.warning("Some letters use the built-in fallback template because the AI failed.")
            if bulk["failed"]:
                st.error(f"{len(bulk['failed'])} letter(s) were not created:")
                st.dataframe(pd.DataFrame(bulk["failed"], columns=["donation_id", "reason"]))
            if bulk["letters"]:
                first_key = next(iter(bulk["letters"]))
                with st.expander(f"Preview: {first_key}"):
                    st.text(bulk["letters"][first_key])
                combined = ("\n\n" + "=" * 60 + "\n\n").join(bulk["letters"].values())
                d1, d2 = st.columns(2)
                d1.download_button("⬇️ Download all (ZIP, one file per letter)", zip_letters(bulk["letters"]),
                                   file_name="thank_you_letters.zip", mime="application/zip")
                d2.download_button("⬇️ Download all (single .txt)", combined, file_name="thank_you_letters.txt")

# ---------------------------------------------------------------- summary
with tab_summary:
    months = sorted(df["month"].unique(), reverse=True)
    options = ["All data"] + months
    pick = st.selectbox("Reporting period", options, format_func=lambda m: m if m == "All data" else core.month_label(m))
    facts = core.period_facts(df, None if pick == "All data" else pick)
    with st.expander("Figures computed by pandas (the only data sent to the AI)", expanded=True):
        st.text(facts["text"])

    if st.button("Write board summary", type="primary"):
        with st.spinner("Writing summary..."):
            try:
                out = llm.generate_board_summary(facts["text"], model)
                st.session_state["summary"] = {"pick": pick, "text": out["text"], "attempts": out["attempts"], "ok": True}
            except llm.SummaryGenerationError as exc:
                st.session_state["summary"] = {
                    "pick": pick, "ok": False, "error": str(exc), "rejected": exc.last_text,
                    "text": core.fallback_summary(facts),
                }
            except llm.LLMError as exc:
                st.session_state["summary"] = {"pick": pick, "ok": False, "error": str(exc), "rejected": "",
                                               "text": core.fallback_summary(facts)}

    s = st.session_state.get("summary")
    if s and s["pick"] == pick:
        if s["ok"]:
            st.success(f"Summary accepted on attempt {s['attempts']}: every number matches the computed figures.")
        else:
            st.error(f"❌ {s['error']}")
            st.info("Showing a plain summary built directly by Python instead (no AI).")
        st.text_area("Board summary", s["text"], height=320)
        st.download_button("Download summary", s["text"], file_name="board_summary.txt")
