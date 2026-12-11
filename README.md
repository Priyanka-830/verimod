# VeriMod: verified modernization of a legacy SQL batch

## Install
1. Python 3.10+ from python.org (on Windows tick "Add Python to PATH").
2. A Gemini API key from aistudio.google.com.

## Run (in this folder)
Windows PowerShell:

    py -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
    $env:GEMINI_API_KEY="paste-key"
    .venv\Scripts\python -m uvicorn app:app --port 8000

macOS / Linux:

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    export GEMINI_API_KEY="paste-key"
    .venv/bin/python -m uvicorn app:app --port 8000

Open http://localhost:8000, then Load sample, Translate and check.
Benchmark: run `evaluate.py 3` with the same venv Python (writes results.json).

Settings (environment variables): GEMINI_MODEL, PRICE_IN, PRICE_OUT.

## Where Gemini is used
engine.py `ask()`: translation, trace map, risk flags and repair (default gemini-3.8-flash).

## What the checks prove
Legacy SQL and Python give the same rows, order and columns on the supplied data and generated edge rows.
They do not prove equivalence for other inputs. Trace and risk notes are model claims and are not verified.

## Limitations
- SQLite SQL batch only. This stands in for a stored procedure; PL/SQL and T-SQL behave differently.
- The sample is synthetic and tiny. The brief asks for a representative real module: replace it with a public one, with its licence.
- Repair sees the same data used for grading, so it can overfit. Add held-out CSVs before claiming improvement.
- The import/name filter and subprocess are NOT a secure sandbox. Run locally with trusted input only.
- Review decisions are not saved on the server.
- Code and data samples are sent to Google. Do not upload private code.
## Results (one run, gemini-3.5-flash-lite, SQLite 3.42.0, Windows)

| Method | Passed | Attempts | Tokens | Est. cost | Time |
|---|---|---|---|---|---|
| Single prompt | No | 1 | 3,952 | $0.0062 | 7.9 s |
| Check and repair | No | 3 | 17,450 | $0.0202 | 18.5 s |

Manual fix: we replaced the rounding function in the repaired code
(`apply_fix.py`, output in `fixed.py`). It then matched on 5,520 rows.
The fix was written with help from an AI assistant (Claude), not by Gemini
inside the product.

Limits: one synthetic module and one run. Matching these rows does not prove
equivalence. The rounding fix is specific to the SQLite build tested.
Costs are estimated from paid list prices.

Sample SQL and CSV files are synthetic, created for this project.
Much of the prototype code was written with an AI assistant (Claude).
Gemini is the model used inside the product.