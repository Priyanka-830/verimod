"""Manual fix: swap the rounding helper in Gemini's saved code, then re-run every check. No Gemini calls."""
import inspect, json, re
from pathlib import Path
import engine

def sql_round(x):
    """ROUND(x, 2) as SQLite 3.42 does it on Windows."""
    import math
    if x is None:
        return None
    v = abs(float(x))
    if v == 0:
        return 0.0
    rounder = 0.005
    if 2 + int((math.frexp(v)[1] - 1) / 3) < 15:
        rounder += v * 3e-16
    v += rounder
    scale, exp = 1.0, 0
    while v >= 1e10 * scale:
        scale, exp = scale * 1e10, exp + 10
    while v >= 10.0 * scale:
        scale, exp = scale * 10.0, exp + 1
    v /= scale
    while v < 1.0:
        v, exp = v * 10.0, exp - 1
    n = 0
    for _ in range(exp + 3):
        d = int(v)
        n, v = n * 10 + d, (v - d) * 10.0
    return n / 100 if x > 0 else -n / 100

here = Path(__file__).parent
saved = json.loads((here / "results.json").read_text())
code = next(r["code"] for r in saved["runs"] if r["method"] == "verify+repair")
helper = inspect.getsource(sql_round).replace("def sql_round(x)", "def round_half_up(x)")
helper = "".join("    " + line for line in helper.splitlines(True))
code, count = re.subn(r"    def round_half_up\(val\):.*?(?=    customers = )", lambda m: helper, code, flags=re.S)
if count != 1:
    raise SystemExit("results.json does not hold the code from the failed run. Restore that copy first.")
(here / "fixed.py").write_text(code)

sql = (here / "sample/legacy.sql").read_text()
tables = {p.stem: engine.load_csv(p.stem, p.read_text()) for p in (here / "sample").glob("*.csv")}
check = engine.compare(code, sql, tables)
print("passed:", check["passed"], "| rows checked:", check["rows"], "| error:", check["error"])
for d in check["diffs"][:5]:
    print(d)