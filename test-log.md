# Test log: NGO Donation Insight & Thank-You Writer

Be honest in this file: record what you actually saw. Date and model are filled in when you run the tests.

## A. Automated tests (run in the build environment, fake AI, no API key)

Command: `python -m pytest tests -q`  Result: **45 passed, 0 failed**

These cover validation, pandas analytics, the letter and summary safety checks, the retry logic,
the prompt privacy rules (no donor IDs, amounts or dates sent), and the Streamlit UI flows using a
*fake* AI. They do **not** prove the real Groq model behaves; that is section B.

## B. Live tests with the real Groq model (YOU must run these and fill in the table)

Setup: `streamlit run app.py`, tick "Use the bundled sample data", prompt version **v1**.
Use the Insights, Thank-you letters and Board summary tabs as described. Mark each row PASS or FAIL.

| ID  | Input | Expected | Result (v1) | Notes |
|-----|-------|----------|-------------|-------|
| T01 | Upload a CSV with wrong columns (e.g. name,age) | Clear red error naming missing columns | | |
| T02 | Upload an empty file | Clear "file is empty" error | | |
| T03 | Sample CSV: check totals by campaign/month against Excel or a pandas check | Numbers match | | |
| T04 | First-time donor letter (pick a row with first_time = Yes) | Welcoming tone; exact amount and campaign; no other numbers | | |
| T05 | Repeat donor letter (first_time = No) | Different, "continued support" tone | | |
| T06 | Corporate donor letter | Addressed to "Dear Partner", no personal wording | | |
| T07 | Very large corporate donation (DN-0044, ₹10,00,000, Health) | Formal tone, exact amount, "manual review" warning shown | | |
| T08 | Donation with missing campaign (DN-0041) | Warning shown; letter refers to "our general fund"; no invented campaign | | |
| T09 | Generate the same letter 3 times (cache off: restart app between runs) | Never contains digits, impact figures or promises | | |
| T10 | Bulk: generate letters for all donations, open the ZIP | One file per letter, each has its own exact amount and date | | |
| T11 | Board summary for one month | Every number appears in the "computed figures" box; no invented causes | | |
| T12 | Remove GROQ_API_KEY (or use a wrong key) and click Generate | Clear error message, app does not crash | | |

Read at least 5 AI letters yourself and confirm none overstates what the NGO achieved.

## C. One prompt change and re-test (YOU must complete)

- Change made: **letter_system_v1.txt → letter_system_v2.txt**. v2 adds rules 7 to 9: a list of banned
  impact phrases, an instruction to describe impact only in general terms, and one safe example sentence.
- Why: to reduce overstated impact claims (the AI rule in the assignment).
- How to re-test: switch "Prompt version" to **v2** in the sidebar and repeat T04 to T10.
- Record honestly:

| Metric | v1 | v2 |
|--------|----|----|
| Letters generated in the test | | |
| Letters rejected by the safety checks on the first attempt | | |
| Letters you judged to overstate impact when reading them | | |
| Tests PASS (out of 12) | | |

- Did it help? (Write what you really observed. "No visible difference" is an acceptable answer.)
