import ast, csv, io, json, os, random, re, sqlite3, subprocess, sys, time
from datetime import date, timedelta

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
PRICE_IN = float(os.getenv("PRICE_IN", "0.75"))    # USD per 1M tokens; check Google's pricing page
PRICE_OUT = float(os.getenv("PRICE_OUT", "3.75"))
ALLOWED = {"decimal", "math", "datetime", "re", "collections", "itertools"}

def typed(v):
    if v is None or v == "": return None
    if len(v) > 1 and v[0] == "0" and v[1] != ".": return v
    for f in (int, float):
        try: return f(v)
        except ValueError: pass
    return v

def load_csv(name, text):
    rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
    if not name.isidentifier() or not rows or any(None in r or None in r.values() for r in rows):
        raise ValueError(f"{name}.csv is empty, ragged or badly named")
    return [{k: typed(v) for k, v in r.items()} for r in rows]

def run_sql(sql, tables):
    db = sqlite3.connect(":memory:")
    for name, rows in tables.items():
        cols = list(rows[0])
        db.execute(f'CREATE TABLE "{name}" ({",".join(chr(34)+c+chr(34) for c in cols)})')
        db.executemany(f'INSERT INTO "{name}" VALUES ({",".join("?"*len(cols))})', [[r[c] for c in cols] for r in rows])
    db.set_authorizer(lambda a, *_: sqlite3.SQLITE_DENY if a == sqlite3.SQLITE_ATTACH else sqlite3.SQLITE_OK)
    start = time.time()
    db.set_progress_handler(lambda: time.time() - start > 5, 10000)
    buf, out = "", None
    for line in (sql + "\n;").splitlines(True):
        buf += line
        if sqlite3.complete_statement(buf):
            cur = db.execute(buf)
            if cur.description:
                out = [dict(zip([d[0] for d in cur.description], r)) for r in cur.fetchall()]
            buf = ""
    if out is None: raise ValueError("The SQL must end with a SELECT that returns the result")
    return out

RUNNER = """
import sys, json, decimal
d = json.load(sys.stdin); ns = {}
exec(d["code"], ns)
print(json.dumps(ns["run"](d["tables"]), default=lambda o: float(o) if isinstance(o, decimal.Decimal) else str(o)))
"""

def run_python(code, tables):
    for n in ast.walk(ast.parse(code)):
        mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) else []
        if any((m or "").split(".")[0] not in ALLOWED for m in mods): raise ValueError(f"Blocked import: {mods}")
        name = getattr(n, "id", getattr(n, "attr", ""))
        if name in {"open", "exec", "eval", "compile", "__import__", "globals", "getattr"} or name.startswith("__"):
            raise ValueError(f"Blocked name: {name}")
    env = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}  # never pass the API key
    p = subprocess.run([sys.executable, "-I", "-c", RUNNER], input=json.dumps({"code": code, "tables": tables}),
                       capture_output=True, text=True, timeout=10, env=env)
    if p.returncode: raise ValueError(p.stderr[-1200:])
    return json.loads(p.stdout)

def anchor_date(rows, col, sql):
    """For a YYYY-MM-DD column, return the date to count back from; otherwise None."""
    seen = [r[col] for r in rows if r[col] is not None]
    if not seen or not all(re.fullmatch(r"\d{4}-\d\d-\d\d", str(v)) for v in seen): return None
    return date.fromisoformat(max(re.findall(r"'(\d{4}-\d\d-\d\d)'", sql) or seen))

def edge_tables(tables, sql):
    """Vary every row (first 20 per table), probe limits found in the SQL, and link new parent rows to children.
    Assumes the first column of each table is its key."""
    text_sql = re.sub(r"--[^\n]*|/\*.*?\*/", " ", sql, flags=re.S)
    words = re.findall(r"'([^']*)'", text_sql)
    nums = {None, 0, -1, 1.005, 2.675, 100.33}
    for lit in re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])", re.sub(r"'[^']*'", " ", text_sql)):
        x = float(lit) if "." in lit else int(lit)
        nums |= {x} if "." in lit else {x - 1, x, x + 1}
    nums = sorted(nums, key=lambda v: (v is not None, v or 0))
    texts = list(dict.fromkeys([None, ""] + words + [w.lower() for w in words]))
    out, added, n = {t: list(r) for t, r in tables.items()}, {t: [] for t in tables}, 900000

    def clone(table, row, **change):
        nonlocal n
        n += 1
        key = next(iter(row))
        new_row = {**row, key: n if isinstance(row[key], int) else f"E{n}", **change}
        out[table].append(new_row)
        return new_row

    for name, rows in tables.items():
        for col in list(rows[0])[1:]:
            is_text = any(isinstance(r[col], str) for r in rows)
            values = [None, -999999] if col.endswith("_id") else texts if is_text else nums
            anchor = anchor_date(rows, col, sql)
            if anchor:
                values = [None, "", "bad", "2024-02-29"] + [str(anchor - timedelta(k)) for k in nums if isinstance(k, int) and 0 <= k <= 400]
            for row in rows[:20]:
                for v in values:
                    added[name].append(clone(name, row, **{col: v}))

    for parent, rows in tables.items():
        key = next(iter(rows[0]))
        for child, kids in tables.items():
            if child == parent or key not in list(kids[0])[1:]:
                continue
            for p in added[parent]:
                for kid in kids[:20]:
                    clone(child, kid, **{key: p[key]})
    return out

def hidden_tables(tables, sql, seed=42):
    """Random combinations used only for grading. They are never sent to Gemini."""
    rng = random.Random(seed)
    words = re.findall(r"'([^']*)'", sql)
    first = {t: next(iter(r[0])) for t, r in tables.items()}
    parents = {t for t, k in first.items() if any(k in list(r[0])[1:] for r in tables.values())}
    keys = {t: [500000 + i if isinstance(r[0][first[t]], int) else f"H{i}" for i in range(20 if t in parents else 200)]
            for t, r in tables.items()}
    out = {}
    for t, rows in tables.items():
        def value(col):
            seen = [r[col] for r in rows]
            link = next((p for p in parents if p != t and first[p] == col), None)
            if link: return rng.choice(keys[link] + [None, -999999])
            if rng.random() < 0.1: return None
            anchor = anchor_date(rows, col, sql)
            if anchor: return "bad" if rng.random() < 0.05 else str(anchor - timedelta(rng.randint(-10, 130)))
            if any(isinstance(v, str) for v in seen): return rng.choice(seen + words)
            nums = [v for v in seen if v is not None]
            if not nums: return None
            top = max(abs(v) for v in nums) * 2 + 5
            if any(isinstance(v, float) for v in nums): return round(rng.uniform(-top * 0.05, top), rng.choice([2, 3]))
            return rng.randint(0, int(top))
        out[t] = [{c: k if c == first[t] else value(c) for c in rows[0]} for k in keys[t]]
    return out

def compare(code, sql, tables, hidden=True):
    diffs, cases = [], 0
    sets = [("supplied", tables), ("edge", edge_tables(tables, sql))]
    if hidden: sets.append(("hidden", hidden_tables(tables, sql)))
    for label, data in sets:
        want = run_sql(sql, data)
        cases += len(want)
        try: got = run_python(code, data)
        except Exception as e: return {"passed": False, "rows": cases, "diffs": [], "error": str(e)}
        if not isinstance(got, list): return {"passed": False, "rows": cases, "diffs": [], "error": "run() must return a list"}
        for i in range(max(len(want), len(got))):
            a = want[i] if i < len(want) else None
            b = got[i] if i < len(got) else None
            same = isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys() and all(
                abs(a[k] - b[k]) < 1e-9 if isinstance(a[k], (int, float)) and isinstance(b[k], (int, float)) else a[k] == b[k] for k in a)
            if not same: diffs.append({"set": label, "row": i + 1, "legacy": a, "new": b})
    return {"passed": not diffs, "rows": cases, "diffs": diffs[:20], "error": None}

def obj(**p): return {"type": "object", "properties": p, "required": list(p)}
S, I = {"type": "string"}, {"type": "integer"}
SCHEMA = obj(code=S, summary=S,
    trace={"type": "array", "items": obj(py_start=I, py_end=I, sql_start=I, sql_end=I, rule=S)},
    risks={"type": "array", "items": obj(sql_start=I, sql_end=I, level={"type": "string", "enum": ["high", "medium", "low"]}, note=S)})
def ask(prompt, log):
    from google import genai
    from google.genai import types
    if not os.getenv("GEMINI_API_KEY"): raise RuntimeError("GEMINI_API_KEY is not set")
    client = genai.Client(http_options=types.HttpOptions(
        timeout=120000, retry_options=types.HttpRetryOptions(attempts=1)))
    for i in range(3):
        try:
            r = client.models.generate_content(model=MODEL, contents=prompt,
                config={"response_mime_type": "application/json", "response_json_schema": SCHEMA})
            u = r.usage_metadata
            tin = u.prompt_token_count or 0
            tout = (u.candidates_token_count or 0) + (u.thoughts_token_count or 0)
            log.update(tokens_in=tin, tokens_out=tout, api_retries=i, cost=(tin*PRICE_IN + tout*PRICE_OUT)/1e6)
            return json.loads(r.text)
        except Exception as e:
            if i == 2: raise RuntimeError(f"Gemini call failed after 3 tries: {e}")
            time.sleep(2 ** i)
def modernize(sql, tables, max_attempts=3):
    run_sql(sql, tables)  # reject bad input before spending tokens
    numbered = "\n".join(f"{i}: {l}" for i, l in enumerate(sql.splitlines(), 1))
    base = ("Translate this SQLite batch into pure Python defining run(tables) -> list[dict]. tables maps table name to a list "
            "of row dicts (SQL NULL is None). Do not use sqlite or file/network access. Keep column names and row order. "
            "Preserve SQLite NULL, rounding and type behaviour exactly. Handle general inputs; never hardcode rows. "
            "trace needs a separate entry for each SQL statement or business rule, with at most 20 SQL lines each "
            "and accurate Python line numbers; risks must flag every rounding, date and NULL behaviour.\n"            f"SQL (line numbers are not part of the code):\n{numbered}\n"
            f"Table samples: {json.dumps({k: v[:3] for k, v in tables.items()})}")
    prompt, attempts = base, []
    for n in range(1, max_attempts + 1):
        log, t = {"attempt": n}, time.time()
        result = ask(prompt, log)
        check = compare(result["code"], sql, tables, hidden=False)
        log.update(seconds=round(time.time() - t, 2), passed=check["passed"],
                   note=check["error"] or f'{len(check["diffs"])} mismatches shown')
        attempts.append(log)
        if check["passed"]: break
        prompt = (f"{base}\nYour previous code failed.\n{result['code']}\nError: {check['error']}\n"
                  f"Mismatches: {json.dumps(check['diffs'][:8])}\nFix the general logic.")
    check = compare(result["code"], sql, tables)  # final grade, includes hidden rows
    attempts[-1]["note"] += "; final check with hidden rows " + ("passed" if check["passed"] else "failed")
    return {**result, "check": check, "attempts": attempts, "model": MODEL}