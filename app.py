from pathlib import Path
from fastapi import FastAPI, File, UploadFile, HTTPException, Body
from fastapi.responses import FileResponse
import engine

app, ROOT = FastAPI(), Path(__file__).parent

def guard(fn):
    try: return fn()
    except RuntimeError as e: raise HTTPException(502, str(e))
    except Exception as e: raise HTTPException(400, f"Invalid input: {e}")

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
