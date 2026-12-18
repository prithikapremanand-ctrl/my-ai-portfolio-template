"""Data handling, analytics and letter/summary safety checks.

Pure pandas + regex. No LLM calls and no Streamlit imports live here, so every
rule in the assignment ("all counts, totals, averages are computed with pandas",
"letters quote the exact amount and campaign", "no other numbers in the letter")
can be unit-tested without an API key.
"""
from __future__ import annotations

import re
import warnings
from dataclasses import dataclass

import pandas as pd

REQUIRED_COLUMNS = [
    "donation_id",
    "donor_ref",
    "campaign",
    "amount",
    "donated_on",
    "donor_type",
    "first_time",
]
UNSPECIFIED = "Unspecified"
DEFAULT_LARGE_GIFT = 500_000  # INR; gifts at or above this are flagged for review

_YES = {"yes", "y", "true", "1"}
_NO = {"no", "n", "false", "0"}
_BLANK_CAMPAIGN = {"", "nan", "none", "null", "n/a", "na", "-"}


class DataError(Exception):
    """Raised with a user-friendly message when the uploaded CSV cannot be used."""


# --------------------------------------------------------------------------
# Loading and validation
# --------------------------------------------------------------------------
def load_and_validate(source) -> tuple[pd.DataFrame, list[str]]:
    """Read a donations CSV and return (clean_dataframe, warnings).

    Raises DataError for an empty file, a wrong file or missing columns.
    Unusable rows are dropped and reported in the warnings list.
    """
    try:
        raw = pd.read_csv(source, dtype=str, keep_default_na=False)
    except pd.errors.EmptyDataError:
        raise DataError(
            "The file is empty. Upload a CSV with a header row and donation rows."
        ) from None
    except Exception as exc:  # unreadable / binary / wrong encoding
        raise DataError(f"Could not read the file as a CSV ({exc}).") from None

    raw.columns = [str(c).replace("\ufeff", "").strip().lower() for c in raw.columns]
    missing = [c for c in REQUIRED_COLUMNS if c not in raw.columns]
    if missing:
        raise DataError(
            f"Missing required column(s): {', '.join(missing)}. "
            f"The CSV must contain: {', '.join(REQUIRED_COLUMNS)}."
        )
    if raw.empty:
        raise DataError("The file has the right columns but no donation rows.")

    df = raw[REQUIRED_COLUMNS].copy()
    for col in df.columns:
        df[col] = df[col].astype(str).str.strip()

    notes: list[str] = []

    amount = pd.to_numeric(df["amount"].str.replace(",", "", regex=False), errors="coerce")
    donated = pd.to_datetime(df["donated_on"], format="%Y-%m-%d", errors="coerce")
    retry = donated.isna()
    if retry.any():  # fall back to day-first dates such as 25/03/2026
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            donated[retry] = pd.to_datetime(
                df.loc[retry, "donated_on"], dayfirst=True, errors="coerce"
            )
    first = df["first_time"].str.lower().map(
        lambda v: "Yes" if v in _YES else ("No" if v in _NO else None)
    )
    dtype = df["donor_type"].str.lower().map(
        {"individual": "Individual", "corporate": "Corporate"}
    )

    bad_reasons = {
        "an invalid amount (must be a positive number)": amount.isna() | (amount <= 0),
        "an invalid date": donated.isna(),
        "first_time that is not Yes/No": first.isna(),
        "donor_type that is not Individual/Corporate": dtype.isna(),
        "a blank donation_id or donor_ref": (df["donation_id"] == "") | (df["donor_ref"] == ""),
    }
    any_bad = pd.Series(False, index=df.index)
    details = []
    for reason, mask in bad_reasons.items():
        mask = mask.fillna(True)
        if mask.any():
            details.append(f"{int(mask.sum())} with {reason}")
        any_bad |= mask
    if any_bad.any():
        notes.append(f"Dropped {int(any_bad.sum())} unusable row(s): " + "; ".join(details) + ".")

    clean = df[~any_bad].copy()
    if clean.empty:
        raise DataError("No usable rows were found after checking amounts, dates and flags.")
    clean["amount"] = amount[~any_bad].astype(float)
    clean["donated_on"] = donated[~any_bad]
    clean["first_time"] = first[~any_bad]
    clean["donor_type"] = dtype[~any_bad]

    dup = clean["donation_id"].duplicated()
    if dup.any():
        notes.append(f"Dropped {int(dup.sum())} row(s) with a repeated donation_id.")
        clean = clean[~dup]

    no_campaign = clean["campaign"].str.lower().isin(_BLANK_CAMPAIGN)
    if no_campaign.any():
        notes.append(
            f"{int(no_campaign.sum())} donation(s) have no campaign; they are shown as "
            f"'{UNSPECIFIED}' and get a general thank-you."
        )
        clean.loc[no_campaign, "campaign"] = UNSPECIFIED

    clean["month"] = clean["donated_on"].dt.strftime("%Y-%m")
    clean = clean.sort_values(["donated_on", "donation_id"]).reset_index(drop=True)
    return clean, notes


# --------------------------------------------------------------------------
# Analytics (pandas only, never the LLM)
# --------------------------------------------------------------------------
def kpis(df: pd.DataFrame) -> dict:
    n = len(df)
    return {
        "total": float(df["amount"].sum()),
        "count": int(n),
        "average": float(df["amount"].mean()) if n else 0.0,
        "unique_donors": int(df["donor_ref"].nunique()),
        "repeat_rate": float((df["first_time"] == "No").mean() * 100) if n else 0.0,
        "largest": float(df["amount"].max()) if n else 0.0,
    }


def by_campaign(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.groupby("campaign")
        .agg(total=("amount", "sum"), donations=("donation_id", "count"), average=("amount", "mean"))
        .sort_values("total", ascending=False)
        .reset_index()
    )


def by_month(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.groupby("month")
        .agg(total=("amount", "sum"), donations=("donation_id", "count"), average=("amount", "mean"))
        .sort_index()
        .reset_index()
    )


def format_inr(value: float) -> str:
    """Format with Indian digit grouping, e.g. 1500000 -> '₹15,00,000'."""
    value = float(value)
    sign = "-" if value < 0 else ""
    value = abs(value)
    whole = int(value)
    paise = int(round((value - whole) * 100))
    if paise == 100:
        whole, paise = whole + 1, 0
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return f"{sign}₹{s}" + (f".{paise:02d}" if paise else "")


def format_date(ts) -> str:
    ts = pd.Timestamp(ts)
    return f"{ts.day} {ts:%B %Y}"


def month_label(month_key: str) -> str:
    return pd.Timestamp(month_key + "-01").strftime("%B %Y")


# --------------------------------------------------------------------------
# Letters: segments, placeholders and safety checks
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Segment:
    """Donations that share a template: same campaign, tone and donor type."""

    campaign: str
    first_time: bool
    donor_type: str
    large: bool

    @property
    def campaign_known(self) -> bool:
        return self.campaign != UNSPECIFIED

    @property
    def label(self) -> str:
        who = "first-time" if self.first_time else "repeat"
        extra = ", large gift" if self.large else ""
        return f"{self.campaign} / {who} / {self.donor_type}{extra}"


def segment_for(row, large_threshold: float = DEFAULT_LARGE_GIFT) -> Segment:
    return Segment(
        campaign=row["campaign"],
        first_time=row["first_time"] == "Yes",
        donor_type=row["donor_type"],
        large=float(row["amount"]) >= large_threshold,
    )


def values_for_row(row, ngo_name: str) -> dict[str, str]:
    """Everything Python inserts into a letter. The LLM never writes these."""
    campaign = row["campaign"]
    known = campaign != UNSPECIFIED
    return {
        "AMOUNT": format_inr(row["amount"]),
        "CAMPAIGN": f"our {campaign} campaign" if known else "our general fund",
        "DONOR_REF": str(row["donor_ref"]),
        "DATE": format_date(row["donated_on"]),
        "NGO_NAME": ngo_name.strip() or "Our NGO",
    }


ALLOWED_PLACEHOLDERS = {"AMOUNT", "CAMPAIGN", "DONOR_REF", "DATE", "NGO_NAME"}
PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z_]+)\s*\}\}")

NUMBER_WORDS_RE = re.compile(
    r"\b(hundreds?|thousands?|lakhs?|crores?|millions?|billions?|dozens?|percent|per cent|"
    r"two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|"
    r"sixty|seventy|eighty|ninety)\b",
    re.I,
)
OVERSTATEMENT_PATTERNS = [
    r"\bguarantee[sd]?\b",
    r"\bevery (single )?(rupee|paisa)\b",
    r"\bwill (ensure|provide|feed|educate|save|transform|eliminate|end|cure|solve|guarantee)\b",
    r"\b(has|have|had) (already )?(saved|transformed|changed|cured|eliminated|ended|solved)\b",
    r"\b(transformed|changed|saved) (the )?lives\b",
    r"\bcountless (lives|people|children|families)\b",
]
_SIGNOFF_RE = re.compile(
    r"^(sincerely|regards|warm regards|best wishes|warmly|with (heartfelt )?(gratitude|thanks)|"
    r"yours (truly|sincerely)|gratefully|thank you,?)\b",
    re.I,
)


def validate_letter_parts(subject: str, body: str) -> list[str]:
    """Return a list of problems with the AI's subject/body (empty list = OK)."""
    problems: list[str] = []
    subject, body = (subject or "").strip(), (body or "").strip()
    if not subject:
        problems.append("the subject is empty")
    if not body:
        return problems + ["the body is empty"]
    text = f"{subject}\n{body}"

    if re.search(r"\d", text):
        problems.append("it contains digits (the AI must not write any numbers)")
    names = PLACEHOLDER_RE.findall(text)
    unknown = sorted({n for n in names if n not in ALLOWED_PLACEHOLDERS})
    if unknown:
        problems.append("it uses unknown placeholders: " + ", ".join(unknown))
    if re.search(r"[{}]", PLACEHOLDER_RE.sub("", text)):
        problems.append("it contains stray curly braces")
    body_names = set(PLACEHOLDER_RE.findall(body))
    for required in ("AMOUNT", "CAMPAIGN"):
        if required not in body_names:
            problems.append(f"the body does not contain the {{{{{required}}}}} placeholder")
    if re.search(r"\[[^\]]{0,40}\]", text):
        problems.append("it contains a [square-bracket] placeholder")
    if NUMBER_WORDS_RE.search(text):
        problems.append("it contains number words or scale words (e.g. 'thousands', 'two')")
    for pat in OVERSTATEMENT_PATTERNS:
        m = re.search(pat, text, re.I)
        if m:
            problems.append(f"it overstates impact ('{m.group(0)}')")
    if re.match(r"\s*(dear|hello|hi|greetings)\b", body, re.I):
        problems.append("it includes its own greeting (the app adds the greeting)")
    last_line = [ln for ln in body.splitlines() if ln.strip()][-1].strip()
    if len(last_line.split()) <= 6 and _SIGNOFF_RE.match(last_line):
        problems.append("it includes its own sign-off (the app adds the sign-off)")
    words = len(body.split())
    if not 40 <= words <= 220:
        problems.append(f"the body length is {words} words (must be 40 to 220)")
    return problems


def assemble_template(subject: str, body: str, donor_type: str) -> str:
    """Wrap the AI body in a fixed letter layout. Still contains {{PLACEHOLDERS}}."""
    greeting = "Dear Partner," if donor_type == "Corporate" else "Dear Supporter,"
    return (
        f"Subject: {subject.strip()}\n\n"
        "Donor reference: {{DONOR_REF}}\n"
        "Date of gift: {{DATE}}\n\n"
        f"{greeting}\n\n"
        f"{body.strip()}\n\n"
        "With gratitude,\n"
        "{{NGO_NAME}}"
    )


def fill_template(template: str, values: dict[str, str]) -> str:
    def repl(match: re.Match) -> str:
        key = match.group(1)
        if key not in values:
            raise KeyError(f"No value supplied for placeholder {key}")
        return values[key]

    return PLACEHOLDER_RE.sub(repl, template)


def final_check(letter: str, values: dict[str, str]) -> list[str]:
    """Check a filled-in letter: exact amount/campaign present, no other numbers."""
    problems: list[str] = []
    if "{{" in letter or "}}" in letter:
        problems.append("unfilled placeholder left in the letter")
    if values["AMOUNT"] not in letter:
        problems.append("the exact donation amount is missing")
    if values["CAMPAIGN"] not in letter:
        problems.append("the campaign is missing")
    stripped = letter
    for v in sorted((v for v in values.values() if v), key=len, reverse=True):
        stripped = stripped.replace(v, " ")
    if re.search(r"\d", stripped):
        problems.append("it contains numbers other than the amount and date taken from the CSV")
    return problems


def fallback_letter(seg: Segment) -> tuple[str, str]:
    """Plain, safe letter used only if the user opts in and the AI fails."""
    if seg.large:
        return (
            "With sincere thanks for your generous gift",
            "On behalf of everyone at {{NGO_NAME}}, we thank you for your generous gift of "
            "{{AMOUNT}} to {{CAMPAIGN}}. A contribution of this scale reflects real trust in "
            "our work, and we take that trust seriously. We will use your gift with care and "
            "will keep you informed about our work in a transparent and honest way.\n\n"
            "We would be glad to speak with you about how you would like to stay in touch.",
        )
    if seg.first_time:
        return (
            "Thank you for joining our community of supporters",
            "Thank you for your first gift of {{AMOUNT}} to {{CAMPAIGN}}. We are delighted to "
            "welcome you to our community of supporters, and we are grateful that you chose to "
            "stand with us.\n\nYour support helps us continue our work in this area. If you "
            "would like to hear more about what we do, we would love to stay in touch.",
        )
    return (
        "Thank you for your continued support",
        "Thank you once again for your gift of {{AMOUNT}} to {{CAMPAIGN}}. Your continued "
        "support means a great deal to everyone at {{NGO_NAME}}, and we are grateful to have "
        "you with us.\n\nYour generosity helps us carry on our work in this area. We look "
        "forward to staying in touch.",
    )


# --------------------------------------------------------------------------
# Board summary: facts computed by pandas, numbers checked afterwards
# --------------------------------------------------------------------------
def period_facts(df: pd.DataFrame, month: str | None = None) -> dict:
    """Compute every figure for the board summary with pandas.

    Returns a dict with a 'text' block (the ONLY thing sent to the LLM) plus the
    underlying values used by the deterministic fallback summary.
    """
    if month:
        sub = df[df["month"] == month]
        label = month_label(month)
    else:
        sub = df
        label = f"All data ({month_label(df['month'].min())} to {month_label(df['month'].max())})"
    if sub.empty:
        raise ValueError("No donations in the selected period.")

    k = kpis(sub)
    camp = by_campaign(sub)
    top = camp.iloc[0]
    largest = sub.loc[sub["amount"].idxmax()]
    first_n = int((sub["first_time"] == "Yes").sum())
    repeat_n = int((sub["first_time"] == "No").sum())
    ind = sub[sub["donor_type"] == "Individual"]
    corp = sub[sub["donor_type"] == "Corporate"]

    if month:
        months = sorted(df["month"].unique())
        idx = months.index(month)
        if idx > 0:
            prev = months[idx - 1]
            prev_total = df.loc[df["month"] == prev, "amount"].sum()
            change = (k["total"] - prev_total) / prev_total * 100 if prev_total else None
            trend = (
                f"Change in total raised versus {month_label(prev)}: {change:+.1f}%"
                if change is not None
                else "Change versus the previous month: Not available"
            )
        else:
            trend = "Change versus the previous month: Not available (no earlier month in the data)"
    else:
        trend = "Change versus the previous month: Not applicable (whole data set)"

    lines = [
        f"Reporting period: {label}",
        f"Total raised: {format_inr(k['total'])}",
        f"Number of donations: {k['count']}",
        f"Unique donors: {k['unique_donors']}",
        f"Average gift: {format_inr(k['average'])}",
        f"Repeat-donor rate (share of donations from repeat donors): {k['repeat_rate']:.1f}%",
        f"First-time donations: {first_n}; repeat donations: {repeat_n}",
        f"Individual donors: {format_inr(ind['amount'].sum())} from {len(ind)} donations",
        f"Corporate donors: {format_inr(corp['amount'].sum())} from {len(corp)} donations",
        f"Largest single gift: {format_inr(largest['amount'])} ({largest['donor_type']}, "
        f"{largest['campaign']})",
        f"Top campaign by amount: {top['campaign']} ({format_inr(top['total'])})",
        trend,
        "Campaign breakdown:",
    ]
    for _, r in camp.iterrows():
        lines.append(f"- {r['campaign']}: {format_inr(r['total'])} from {int(r['donations'])} donations")
    return {
        "label": label,
        "text": "\n".join(lines),
        "kpis": k,
        "top_campaign": str(top["campaign"]),
        "top_total": float(top["total"]),
        "trend": trend,
        "campaigns": camp,
    }


_NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
_SCALE_RE = re.compile(r"\b(lakhs?|crores?|thousands?|millions?|billions?)\b", re.I)


def numbers_in(text: str) -> set[str]:
    return {str(float(tok.replace(",", ""))) for tok in _NUM_RE.findall(text)}


def validate_summary(summary: str, facts_text: str) -> list[str]:
    """Every number in the summary must already appear in the pandas facts."""
    problems: list[str] = []
    if not summary or not summary.strip():
        return ["the summary is empty"]
    extra = sorted(numbers_in(summary) - numbers_in(facts_text))
    if extra:
        problems.append("it contains numbers that are not in the computed figures: " + ", ".join(extra))
    if _SCALE_RE.search(summary):
        problems.append("it uses unit words such as lakh/crore/thousand instead of the exact figures")
    for pat in OVERSTATEMENT_PATTERNS:
        m = re.search(pat, summary, re.I)
        if m:
            problems.append(f"it overstates impact ('{m.group(0)}')")
    if len(summary.split()) > 300:
        problems.append("it is too long")
    return problems


def fallback_summary(facts: dict) -> str:
    """Deterministic summary built by Python (used when the AI output is rejected)."""
    k = facts["kpis"]
    lines = [
        f"Fundraising summary: {facts['label']}",
        "",
        f"- Total raised: {format_inr(k['total'])} from {k['count']} donations by "
        f"{k['unique_donors']} unique donors.",
        f"- Average gift: {format_inr(k['average'])}; largest single gift: {format_inr(k['largest'])}.",
        f"- Repeat-donor rate: {k['repeat_rate']:.1f}%.",
        f"- Top campaign: {facts['top_campaign']} ({format_inr(facts['top_total'])}).",
        f"- {facts['trend']}",
    ]
    return "\n".join(lines)
