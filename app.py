import hashlib, json
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, File, UploadFile, HTTPException, Body
from fastapi.responses import FileResponse
import engine

app, ROOT = FastAPI(), Path(__file__).parent

def guard(fn):
    try: return fn()
    except RuntimeError as e: raise HTTPException(502, str(e))
    except Exception as e: raise HTTPException(400, f"Invalid input: {e}")

LOG = ROOT / "reviews.jsonl"
version = lambda text: hashlib.sha256(text.encode()).hexdigest()[:12]

@app.get("/api/reviews")
def reviews():
    lines = LOG.read_text(encoding="utf-8").splitlines() if LOG.exists() else []
    return [json.loads(x) for x in lines[-20:]][::-1]

@app.post("/api/review")
def review(p: dict = Body(...)):
    def go():
        who, decision = p["reviewer"].strip(), p["decision"]
        if not who: raise ValueError("enter your name before saving a decision")
        if decision not in ("approved", "rejected"): raise ValueError("unknown decision")
        check = engine.compare(p["code"], p["sql"], p["tables"])  # re-checked here, not taken from the browser
        signed = all(b["accepted"] for b in p["blocks"]) and all(r["reviewed"] for r in p["risks"])
        if decision == "approved" and not (check["passed"] and signed):
            raise ValueError("approval needs a passing check, every block accepted and every risk ticked")
        record = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "reviewer": who, "decision": decision,
                  "code_version": version(p["code"]), "sql_version": version(p["sql"]),
                  "data_version": version(json.dumps(p["tables"], sort_keys=True)),
                  "passed": check["passed"], "rows": check["rows"], "model": p["model"], "edited_by_human": p["edited"],
                  "blocks": p["blocks"], "risks": p["risks"], "code": p["code"]}
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        return record
    return guard(go)

@app.get("/")
def home(): return FileResponse(ROOT / "static/index.html")

@app.get("/api/sample")
def sample():
    return {"sql": (ROOT / "sample/legacy.sql").read_text(),
            "csv": {p.stem: p.read_text() for p in (ROOT / "sample").glob("*.csv")}}

@app.post("/api/run")
def run(payload: dict = Body(...)):
    def go():
        sql = payload["sql"]
        if not sql.strip() or len(sql) > 100_000: raise ValueError("SQL is empty or too large")
        tables = {k: engine.load_csv(k, v) for k, v in payload["csv"].items()}
        return {**engine.modernize(sql, tables), "tables": tables}
    return guard(go)

@app.post("/api/verify")
def verify(p: dict = Body(...)):
    return guard(lambda: engine.compare(p["code"], p["sql"], p["tables"]))