# VeriMod: verified modernization of a legacy SQL batch

VeriMod translates a legacy SQL batch into Python with Gemini, then runs both versions on the same data and shows a person where they differ. Generated code is a proposal, never certified as equivalent.

Challenge: Verified AI Modernization of Legacy Code (NTT DATA, Google Cloud BU). Direction: stored-procedure style refactoring. User: application developer.

## Workflow in the UI
1. Load the sample or upload a `.sql` file and one `.csv` per table.
2. **Translate and check**: runs the SQL on SQLite, asks Gemini for Python, compares outputs, and retries failures up to 3 times.
3. Review the banner, source trace blocks, risk flags, mismatch table and attempt history (tokens, time, estimated cost).
4. Edit the code and use **Check edited code** to re-run every check.
5. Enter your name, accept each trace block, tick each risk, then **Approve and download**, or **Reject module**.
6. Every decision is saved with time, reviewer, code version, check result and block/risk status, and appears in **Saved reviews** (local file `reviews.jsonl`, not uploaded to GitHub).

Approval is blocked unless the check passes, all blocks are accepted and all risks are ticked. The server re-runs the check itself.

## Install and run
Needs Python 3.10+ and a Gemini API key (aistudio.google.com).

Windows PowerShell:

    py -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
    $env:GEMINI_API_KEY="your-key"
    $env:GEMINI_MODEL="gemini-3.5-flash-lite"
    .venv\Scripts\python -m uvicorn app:app --port 8000

macOS / Linux: use `.venv/bin/python`, and `export` instead of `$env:`. Open http://localhost:8000.
Optional: `PRICE_IN` and `PRICE_OUT` (USD per million tokens) for cost estimates. Benchmark: `python evaluate.py 1`.

## Where Gemini is used
`engine.py`, `ask()`: translation, source trace, risk flags and repair. Default model `gemini-3.8-flash`; the results below used `gemini-3.5-flash-lite`.

## Legacy sample
`sample/` holds a synthetic billing batch (about 100 lines: validation, dates, fees, discounts, tax) with synthetic CSV data, written for this project. It is not a public real-world module; replacing it is the first planned improvement.

## What the checks prove
Python and SQL are compared row by row on three sets: the supplied rows, generated edge rows (boundaries found in the SQL, dates, NULLs, linked parent and child rows) and hidden random rows that are never sent to Gemini. A pass means identical output on those rows only. Trace and risk notes are model claims and are not verified.

## Results (one run, gemini-3.5-flash-lite, SQLite 3.42.0, Windows)
| Method | Passed | Attempts | Tokens | Est. cost | Time |
|---|---|---|---|---|---|
| Single prompt | No | 1 | 3,952 | $0.0062 | 7.9 s |
| Check and repair | No | 3 | 17,450 | $0.0202 | 18.5 s |

Both failed on one-cent rounding differences. The baseline was wrong on 2 of 10 sample invoices; repair fixed the sample rows but edge cases still failed. A later UI run also failed after 3 attempts. After a manual rounding fix (`apply_fix.py`, output `fixed.py`) the code matched on 5,520 rows. Other runs hit Gemini quota and 503 overload errors and were not counted. Costs are estimates from list prices. Raw data: `results.json`.

## Limitations
- SQLite SQL only (a stand-in for a stored procedure); other dialects are untested.
- One small synthetic module and one recorded run.
- SQLite rounding differs between builds. The manual fix is specific to SQLite 3.42.0 on Windows.
- Repair sees mismatches from supplied and edge rows, so it can overfit those; hidden rows are only used for the final grade.
- The import filter and subprocess are not a secure sandbox. Run trusted input locally only.
- The reviewer name is typed, not authenticated. There is no coverage report yet.
- Code and sample rows are sent to Google. Do not upload private code.

## AI assistance
Much of this prototype, including the rounding fix, was written with an AI assistant (Claude). Gemini is the model used inside the product.

## Pilot outline
Run on a public PL/pgSQL or T-SQL codebase one module at a time, add a container sandbox and CI, and use Vertex AI in a chosen region for data residency.