def run(tables):
    import datetime
    from decimal import Decimal, ROUND_HALF_UP
    def parse_julianday(val):
        if val is None:
            return None
        try:
            if isinstance(val, str):
                dt = datetime.datetime.fromisoformat(val[:10])
                base = datetime.datetime(4713, 1, 1, 12, 0, 0)
                delta = dt - datetime.datetime(2000, 1, 1)
                return 2451545.0 + delta.total_seconds() / 86400.0
        except:
            return None
        return None
    def round_half_up(x):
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
    customers = tables.get("customers", [])
    invoices = tables.get("invoices", [])
    cust_map = {c["customer_id"]: c for c in customers}
    checked = []
    for i in invoices:
        c = cust_map.get(i["customer_id"])
        tier = c["tier"] if c and c["tier"] is not None else 'STD'
        tax_rate = c["tax_rate"] if c and c["tax_rate"] is not None else 0
        credit_hold = c["credit_hold"] if c and c["credit_hold"] is not None else 'N'
        issue_jd = parse_julianday(i["issue_date"])
        due_jd = parse_julianday(i["due_date"])
        paid_jd = parse_julianday(i["paid_date"]) if i["paid_date"] is not None else None
        res = 'OK'
        if not c or c.get("customer_id") is None:
            res = 'REJECT_NO_CUSTOMER'
        elif i["status"] == 'CANCELLED':
            res = 'SKIP_CANCELLED'
        elif i["amount"] is None or i["amount"] <= 0:
            res = 'REJECT_AMOUNT'
        elif issue_jd is None or due_jd is None:
            res = 'REJECT_DATE'
        elif i["paid_date"] is not None and paid_jd is None:
            res = 'REJECT_DATE'
        elif due_jd < issue_jd:
            res = 'REJECT_DATE'
        row = dict(i)
        row["tier"] = tier
        row["tax_rate"] = tax_rate
        row["credit_hold"] = credit_hold
        row["result"] = res
        checked.append(row)
    aged = []
    for r in checked:
        days_late = None
        if r["result"] == 'OK':
            eval_date_str = r["paid_date"] if r["paid_date"] is not None else '2026-11-30'
            eval_jd = parse_julianday(eval_date_str)
            due_jd = parse_julianday(r["due_date"])
            diff = int(eval_jd - due_jd)
            days_late = max(0, diff)
        grace_days = 10 if r["tier"] == 'GOLD' else 5
        new_r = dict(r)
        new_r["days_late"] = days_late
        new_r["grace_days"] = grace_days
        aged.append(new_r)
    busy_set = set()
    cust_counts = {}
    for r in aged:
        if r["result"] == 'OK' and r["paid_date"] is None:
            cid = r["customer_id"]
            cust_counts[cid] = cust_counts.get(cid, 0) + 1
    for cid, cnt in cust_counts.items():
        if cnt >= 3:
            busy_set.add(cid)
    priced = []
    for a in aged:
        base_fee = 0.0
        if a["result"] == 'OK' and a["days_late"] > a["grace_days"]:
            dl = a["days_late"]
            amt = a["amount"]
            if dl <= 30:
                base_fee = amt * 0.015
            elif dl <= 60:
                base_fee = amt * 0.035
            else:
                base_fee = amt * 0.05
        discount = 0.0
        if a["result"] == 'OK':
            if a["paid_date"] is not None and parse_julianday(a["paid_date"]) - parse_julianday(a["issue_date"]) <= 10:
                discount = a["amount"] * 0.02
            elif a["amount"] >= 1000 and a["customer_id"] in busy_set:
                discount = a["amount"] * 0.01
        new_a = dict(a)
        new_a["base_fee"] = base_fee
        new_a["discount"] = discount
        priced.append(new_a)
    final = []
    for p in priced:
        bf = p["base_fee"]
        if bf == 0.0:
            lf = 0.0
        else:
            fee = bf * 0.5 if p["tier"] == 'GOLD' else bf
            lf = min(250.0, max(2.0, fee))
        new_p = dict(p)
        new_p["late_fee"] = lf
        final.append(new_p)
    out = []
    for f in sorted(final, key=lambda x: x["invoice_id"]):
        res = f["result"]
        dl = f["days_late"]
        lf = round_half_up(f["late_fee"])
        disc = round_half_up(f["discount"])
        total_due = None
        if res == 'OK':
            tot = (f["amount"] - f["discount"]) * (1 + f["tax_rate"]) + f["late_fee"]
            total_due = round_half_up(tot)
        action = 'NORMAL'
        if res != 'OK':
            action = 'REVIEW'
        elif f["credit_hold"] == 'Y':
            action = 'HOLD'
        elif dl is not None and dl > 60 and f["amount"] >= 500 and f["paid_date"] is None:
            action = 'COLLECTIONS'
        out.append({
            "invoice_id": f["invoice_id"],
            "result": res,
            "days_late": dl,
            "late_fee": lf,
            "discount": disc,
            "total_due": total_due,
            "action": action
        })
    out.sort(key=lambda x: x["invoice_id"])
    return out