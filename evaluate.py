"""Usage: python evaluate.py [runs]. Every run is reported, including failures."""
import json, sys, time
from pathlib import Path
import engine

s = Path(__file__).parent / "sample"
sql = (s / "legacy.sql").read_text()
tables = {p.stem: engine.load_csv(p.stem, p.read_text()) for p in s.glob("*.csv")}
report = []
for i in range(int(sys.argv[1]) if len(sys.argv) > 1 else 3):
    for name, limit in (("zero-shot", 1), ("verify+repair", 3)):
        t = time.time()
        row = {"run": i + 1, "method": name}
        try:
            r = engine.modernize(sql, tables, limit)
            a = r["attempts"]
            row.update(passed=r["check"]["passed"], attempts=len(a), tokens=sum(x["tokens_in"] + x["tokens_out"] for x in a),
                       cost_usd=round(sum(x["cost"] for x in a), 5), detail=a, check=r["check"], code=r["code"])
        except Exception as e:
            row.update(passed=False, error=str(e))
        row["seconds"] = round(time.time() - t, 1)
        report.append(row)
        print({k: v for k, v in row.items() if k not in ("detail", "check", "code")})
Path("results.json").write_text(json.dumps({"model": engine.MODEL, "runs": report}, indent=2))
