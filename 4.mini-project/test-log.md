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

| ID  | Input | Expected | Result (v1) | Result (v2) | Notes |
|-----|-------|----------|-------------|-------------|-------|
| T01 | Valid donation csv | CSV uploads successful | Pass | Pass | Upload successful |
| T02 | Empty CSV | Error message displayed | Pass | Pass | Empty file handled |
| T03 | CSV with missing columns | Validation error displayed | Pass | Pass |  Required columns checked |
| T04 | CSV with 100 records | All records processed | Pass | Pass | Dataset tested |
| T05 | Select a campaign | Filtered records displayed | Pass | Pass | Campaign filter works |
| T06 | Calculate total donations | correct total displayed | Pass | Pass | Total verified |
| T07 | Monthly donation analysis | Monthly summary display | Pass | Pass | Monthly analysis works|
| T08 | Generate thank-you letter | AI letter generated | Pass | Pass | GROQ API tested |
| T09 | Donation with blank campaign | Unspecified displayed | Pass | Pass | General thank-you generated |
| T10 | Download donation report  | Report downloaded | Pass | Pass| Download tested |


Read at least 5 AI letters yourself and confirm none overstates what the NGO achieved.

## C. One prompt change and re-test (YOU must complete)

- Change made: **letter_system_v1.txt → letter_system_v2.txt**. v2 adds rules 7 to 9: a list of banned
  impact phrases, an instruction to describe impact only in general terms, and one safe example sentence.
- Why: to reduce overstated impact claims (the AI rule in the assignment).
- How to re-test: switch "Prompt version" to **v2** in the sidebar and repeat T04 to T10.
- Record honestly:

| Metric | v1 | v2 |
|--------|----|----|
| Letters generated in the test | 130 | 130 |
| Letters rejected by the safety checks on the first attempt | 0 | 0 |
| Letters you judged to overstate impact when reading them | 19  | 19 |
| Tests PASS (out of 12) | 10 | 10 |

- Did it help? (Write what you really observed. "No visible difference" is an acceptable answer.)
