import os
import json
from pathlib import Path

import streamlit as st
from groq import Groq

LOG_FILE = Path("log.md")
DEFAULT_MODEL = "llama-3.3-70b-versatile"

st.set_page_config(page_title="AI Invoice Extractor", page_icon="🧾")
st.title("AI Invoice Extraction Assistant")
st.write("Paste one invoice or payment email at a time. AI extracts the key details.")

def get_api_key():
    # You can set GROQ_API_KEY as an environment variable,
    # or add it to .streamlit/secrets.toml.
    try:
        secret_key = st.secrets.get("GROQ_API_KEY", "")
    except Exception:
        secret_key = ""
    return secret_key or os.getenv("GROQ_API_KEY", "")

def extract_invoice_details(invoice_text, api_key, model):
    client = Groq(api_key=api_key)
    prompt = f"""
Read the invoice/payment text below and extract information.
Return ONLY one valid JSON object with these exact keys:
{{
  "invoice_name": "short label such as Invoice 1",
  "client_name": "client/company name or null",
  "payment_amount": "amount with currency or null",
  "invoice_number": "invoice number or null",
  "payment_status": "Paid, Pending, Overdue, or Unknown",
  "due_date": "date as written or null"
}}
Do not guess missing details. Use null when a value is not present.
If several amounts appear, use the final invoice total, not tax or subtotal.
Text:
{invoice_text}
"""
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "You extract invoice details carefully. Never invent missing values."},
            {"role": "user", "content": prompt},
        ],
        temperature=0,
    )
    content = response.choices[0].message.content or ""
    # Remove optional Markdown code fences if the model includes them.
    content = content.strip()
    if content.startswith("```"):
        content = content.split("\n", 1)[-1]
        if content.endswith("```"):
            content = content[:-3].strip()
    data = json.loads(content)

    required_keys = [
        "invoice_name", "client_name", "payment_amount",
        "invoice_number", "payment_status", "due_date"
    ]
    for key in required_keys:
        data.setdefault(key, None)
    return data

def append_to_log(data):
    if not LOG_FILE.exists():
        LOG_FILE.write_text(
            "# Invoice Extraction Log\n\n"
            "| Name | Client name | Payment |\n"
            "|---|---|---|\n",
            encoding="utf-8",
        )

    def clean(value):
        if value is None or str(value).strip() == "":
            return "Not provided"
        return str(value).replace("|", "\\|").replace("\n", " ")

    row = (
        f"| {clean(data.get('invoice_name'))} "
        f"| {clean(data.get('client_name'))} "
        f"| {clean(data.get('payment_amount'))} |\n"
    )
    with LOG_FILE.open("a", encoding="utf-8") as file:
        file.write(row)

api_key = get_api_key()
model = os.getenv("GROQ_MODEL", DEFAULT_MODEL)

if not api_key:
    st.warning("Add your Groq API key before using AI. Do not paste your key into this Python file.")
    st.code('GROQ_API_KEY="your_groq_api_key"', language="toml")

invoice_text = st.text_area(
    "Paste invoice or payment email here",
    height=220,
    placeholder="Example: Invoice INV-101 from ABC Technologies. Total due: INR 5,000. Payment status: Pending. Due date: 30 Dec 2026."
)

if st.button("Get AI suggestions", type="primary"):
    if not invoice_text.strip():
        st.error("Please paste invoice text first.")
    elif not api_key:
        st.error("Groq API key is missing. Set GROQ_API_KEY and restart Streamlit.")
    else:
        try:
            with st.spinner("Extracting invoice details..."):
                st.session_state["extracted_invoice"] = extract_invoice_details(
                    invoice_text, api_key, model
                )
                st.session_state["invoice_saved"] = False
        except json.JSONDecodeError:
            st.error("The AI response was not valid JSON. Try again or use a different model.")
        except Exception as error:
            st.error(f"Something went wrong: {error}")

if st.session_state.get("extracted_invoice"):
    result = st.session_state["extracted_invoice"]
    st.subheader("Extracted details")
    st.json(result)

    if not st.session_state.get("invoice_saved", False):
        if st.button("Save this invoice to log"):
            append_to_log(result)
            st.session_state["invoice_saved"] = True
            st.success("Invoice details saved to log.md")
    else:
        st.success("This invoice has been saved to log.md.")

st.caption("Check AI-extracted values against the original invoice before using them.")
if LOG_FILE.exists():
    st.subheader("Saved invoice log")
    st.markdown(LOG_FILE.read_text(encoding="utf-8"))
