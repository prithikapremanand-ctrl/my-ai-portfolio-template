# AI Invoice Extraction Assistant

## Objective
This mini application uses Generative AI to read pasted invoice or payment-email text and extract useful details.

## Features
- Accepts one invoice/payment text at a time.
- Uses the Groq API to extract invoice details.
- Displays the extracted information as JSON.
- Saves the invoice name, client name, and payment amount in `log.md`.
- Uses `Not provided` when a value is missing instead of inventing it.

## Files
- `file_extraction.py` – Streamlit application.
- `log.md` – saved invoice summary table.
- `sample-invoices/` – sample text inputs for testing.
- `bug-fixing.md` – example of a bug identified and fixed during development.

## Setup (Windows)
1. Install Python.
2. Open a terminal in this folder.
3. Install the required packages:

   ```bash
   pip install -r requirements.txt
   ```

4. Set your Groq API key in the terminal. Replace the example with your own key:

   **Command Prompt:**
   ```bat
   set GROQ_API_KEY=your_groq_api_key
   ```

   **PowerShell:**
   ```powershell
   $env:GROQ_API_KEY="your_groq_api_key"
   ```

5. Start the app:

   ```bash
   streamlit run file_extraction.py
   ```

6. The app opens in your browser, usually at `http://localhost:8501`.
7. Paste one sample invoice, click **Get AI suggestions**, check the result, and click **Save this invoice to log**.

## Model configuration
The app defaults to `llama-3.3-70b-versatile`. If that model is unavailable for your Groq account, set `GROQ_MODEL` to a model currently available in your Groq console.

## Test cases
Try the five text files in `sample-invoices/`. Check the extracted values against each original sample.

## Important
- Never upload your API key to GitHub.
- Do not commit `.env`, `.streamlit/secrets.toml`, or any file containing a secret.
- AI output can be wrong. Verify invoice details manually before relying on them.
- The sample invoices are fictional examples created for testing.


## AI Coding: Bug Found and Fixed

**Bug identified:** The AI may omit a field such as the client name or payment amount. Code that directly assumes the field exists, or calls a string method on a missing value, can cause an error.

**Example of the problematic code:**
```python
client_name = result["client_name"]
print(client_name.upper())
```
If `client_name` is missing or `None`, this can raise an error.

**Safer fix:**
```python
client_name = result.get("client_name")
if not client_name:
    client_name = "Not provided"
print(client_name)
```

**Where this is handled:** In `file_extraction.py`, the `append_to_log()` function uses `.get()` and a `clean()` helper so missing values are recorded as `Not provided`.

**Evidence:** Run the app with an invoice that does not include a client name, then capture the AI result and saved log. Only mark this test as completed after you have run it yourself.
