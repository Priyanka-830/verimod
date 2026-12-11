"""Find which Python rounding rule matches ROUND(x, 2) in THIS computer's SQLite."""
import random, sqlite3
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

db, cent = sqlite3.connect(":memory:"), Decimal("0.01")

def half_up(text):
    return float(Decimal(text).quantize(cent, rounding=ROUND_HALF_UP))

def add_half(x, digits):
    y = Decimal(format(abs(x) + 0.005, f".{digits}g")).quantize(cent, rounding=ROUND_DOWN)
    return float(y if x >= 0 else -y)

rules = {
    "python_round": lambda x: round(x, 2),
    "str_half_up": lambda x: half_up(str(x)),
    "exact_half_up": lambda x: float(Decimal(x).quantize(cent, rounding=ROUND_HALF_UP)),
    "add_half_16": lambda x: add_half(x, 16),
    "add_half_17": lambda x: add_half(x, 17),
}
rng, values = random.Random(1), [167 * 0.015, 251 * 0.015, 2500.5 * 0.01]
for _ in range(100000):
    amount = round(rng.uniform(0.01, 100000), rng.choice([2, 3]))
    fee = amount * rng.choice([0.015, 0.035, 0.05, 0.01, 0.02]) * rng.choice([1, 0.5])
    values += [fee, amount * 0.99 * (1 + rng.choice([0, 0.05, 0.12, 0.18])) + fee]
truth = [db.execute("SELECT ROUND(?, 2)", (v,)).fetchone()[0] for v in values]
print("SQLite", sqlite3.sqlite_version, "| ROUND(167*0.015) =", truth[0])
for name, rule in rules.items():
    print(f"{name:15} {sum(rule(v) != t for v, t in zip(values, truth))} mismatches of {len(values)}")