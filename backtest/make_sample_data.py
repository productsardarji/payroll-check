"""Make the sample businesses used by the backtest.

Everything here is invented: 80 small service businesses, Jan 1 to Oct 31, 2026.
The point is not to look like any real company. The point is to carry the messy
patterns that real bank exports have, at rates we chose ourselves (they are
assumptions, listed in METRICS.md):

  - some bank descriptions carry a reference number that changes every time
    ("GUSTO PAYROLL 482913"), so the same payee looks different each run
  - some bills come quarterly, not monthly
  - customers pay invoices late, by their own habit, and a few sometimes very late
  - card sales are seasonal for landscaping businesses
  - one-off purchases (a truck repair, a new compressor) nobody could predict
  - bank feeds that stop syncing for a few days, double imports, and spending
    that sits uncategorized until the bookkeeper catches up

Run:  python3 backtest/make_sample_data.py
Writes backtest/data/businesses.csv, transactions.csv, invoices.csv.
The seed is fixed, so the files come out the same every time.
"""
import csv
import datetime as dt
import os
import random

SEED = 20261222
START = dt.date(2026, 1, 1)
END = dt.date(2026, 10, 31)
N_BUSINESSES = 80
OUT = os.environ.get("PAYROLL_CHECK_DATA_OUT") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

SEGMENTS = ["Plumbing", "HVAC", "Electrical", "Cleaning", "Landscaping", "Design Studio"]
NAME_WORDS = ["Granite", "Cedar", "Harbor", "Summit", "Willow", "Brookside", "Pinecrest", "Riverbend",
              "Northgate", "Lakeview", "Maple", "Ironwood", "Bluestem", "Fairview", "Copper", "Westbrook",
              "Sterling", "Hollow", "Redfield", "Ashgrove"]
CUSTOMER_A = ["Oakmont", "Bayside", "Elmwood", "Highland", "Parkview", "Juniper", "Stonebridge", "Clearwater",
              "Meadowlark", "Kingsley", "Larkspur", "Foxhill", "Silverleaf", "Hawthorne", "Rosewood", "Tamarack"]
CUSTOMER_B = ["Property Mgmt", "HOA", "Dental", "Medical Group", "Apartments", "Office Park", "Senior Living",
              "Animal Hospital", "Builders", "Self Storage"]
PAYROLL_PROVIDERS = [("Gusto payroll", "GUSTO PAYROLL"), ("ADP wage pay", "ADP WAGE PAY"), ("Paychex payroll", "PAYCHEX PAYROLL")]
SUPPLIERS = {"Plumbing": "Ferguson Supply", "HVAC": "Johnstone Supply", "Electrical": "Graybar Electric",
             "Cleaning": "Uline", "Landscaping": "SiteOne Landscape", "Design Studio": "Adobe"}
# landscaping card sales by month (Jan..Oct); other segments are flat
LANDSCAPE_SEASON = [0.55, 0.6, 0.85, 1.15, 1.35, 1.4, 1.35, 1.25, 1.0, 0.75]


def days(a, b):
    d = a
    while d <= b:
        yield d
        d += dt.timedelta(days=1)


def last_day(d):
    nxt = (d.replace(day=28) + dt.timedelta(days=4))
    return (nxt - dt.timedelta(days=nxt.day)).day


def make_business(i, rnd):
    seg = SEGMENTS[i % len(SEGMENTS)]
    staff = rnd.randint(4, 14)
    sched = rnd.choices(["biweekly", "semimonthly", "weekly"], [0.65, 0.25, 0.10])[0]
    per_month = staff * rnd.uniform(3900, 4900)  # gross pay cost per month for the team
    runs_per_month = {"biweekly": 26 / 12, "semimonthly": 2, "weekly": 52 / 12}[sched]
    pay_run = round(per_month / runs_per_month, -1)
    provider = rnd.choice(PAYROLL_PROVIDERS)
    b = {
        "business_id": f"B{i + 1:02d}",
        "name": f"{NAME_WORDS[(i // len(SEGMENTS)) % len(NAME_WORDS)]} {seg}",
        "segment": seg,
        "staff": staff,
        "pay_schedule": sched,
        "pay_run": pay_run,
        "payroll_desc_varies": rnd.random() < 0.35,
        "supplier_desc_varies": rnd.random() < 0.25,
        "card_desc_varies": rnd.random() < 0.25,
        "has_quarterly_bill": rnd.random() < 0.30,
        "provider": provider,
        "pay_anchor": START + dt.timedelta(days=(4 - START.weekday()) % 7 + 7 * rnd.randint(0, 1)),  # a Friday
        "margin": rnd.uniform(-0.03, 0.04),
        "invoice_share": rnd.uniform(0.4, 0.7),
    }
    b["rent"] = round(per_month * rnd.uniform(0.12, 0.2), -1)
    b["insurance"] = round(per_month * rnd.uniform(0.03, 0.05), -1)
    b["loan"] = round(per_month * rnd.uniform(0.0, 0.06), -1)
    b["software"] = rnd.choice([89, 129, 169, 249])
    b["supplier_week"] = round(per_month * rnd.uniform(0.08, 0.16) * 12 / 52, -1)
    b["fuel_week"] = round(rnd.uniform(180, 520), -1)
    b["quarterly"] = round(pay_run * rnd.uniform(0.5, 0.9), -1) if b["has_quarterly_bill"] else 0
    expenses = (per_month + b["rent"] + b["insurance"] + b["loan"] + b["software"]
                + b["supplier_week"] * 52 / 12 + b["fuel_week"] * 52 / 12 + b["quarterly"] / 3 + 0.35 * 5000)
    revenue = expenses * (1 + b["margin"]) / 0.9  # 10% of revenue goes to the tax account
    b["revenue_month"] = revenue
    b["tax_transfer"] = round(revenue * 0.05, -2)  # twice a month
    b["buffer"] = max(2000, round(pay_run * rnd.uniform(0.35, 0.6) / 500) * 500)
    b["opening_balance"] = round(pay_run * rnd.uniform(1.1, 1.8) + b["buffer"], -2)
    return b


def make_customers(b, rnd):
    n = rnd.randint(3, 6)
    inv_month = b["revenue_month"] * b["invoice_share"]
    weights = [rnd.uniform(0.5, 2.0) for _ in range(n)]
    out = []
    used = set()
    for k in range(n):
        while True:
            nm = f"{rnd.choice(CUSTOMER_A)} {rnd.choice(CUSTOMER_B)}"
            if nm not in used:
                used.add(nm)
                break
        out.append({
            "customer": nm,
            "amount": round(inv_month * weights[k] / sum(weights), -1),
            "issue_day": rnd.randint(1, 26),
            "late_mean": rnd.choice([0, 2, 5, 8, 12, 16, 20, 25]),
            "late_sd": rnd.uniform(1.5, 5),
            "tail": rnd.random() < 0.25,  # sometimes pays far later than usual
        })
    return out


def ref(rnd, n=6):
    return "".join(rnd.choice("0123456789") for _ in range(n))


def build(b, rnd):
    tx = []   # rows: date, description, amount, category, kind, series, desc_varies
    def add(d, desc, amt, cat, kind, series, varies=False):
        if START <= d <= END:
            tx.append([d, desc, round(amt, 2), cat, kind, series, int(varies)])

    clean_pay, ref_pay = b["provider"]
    season = LANDSCAPE_SEASON if b["segment"] == "Landscaping" else [1.0] * 10
    card_week = b["revenue_month"] * (1 - b["invoice_share"]) * 12 / 52
    q_day = rnd.randint(5, 25)
    q_months = {1, 4, 7, 10} if rnd.random() < 0.5 else {2, 5, 8}
    for d in days(START, END):
        dow, dom = d.weekday(), d.day
        # payroll
        pay = False
        if b["pay_schedule"] == "biweekly":
            pay = dow == 4 and (d - b["pay_anchor"]).days % 14 == 0
        elif b["pay_schedule"] == "weekly":
            pay = dow == 4
        else:
            pay = dom == 15 or dom == last_day(d)
        if pay:
            desc = f"{ref_pay} {ref(rnd)}" if b["payroll_desc_varies"] else clean_pay
            add(d, desc, -b["pay_run"] * rnd.uniform(0.97, 1.03), "Payroll", "payroll", "payroll", b["payroll_desc_varies"])
        # card sales, paid out on Mondays
        if dow == 0:
            amt = card_week * season[d.month - 1] * rnd.uniform(0.85, 1.15)
            desc = f"SQUARE INC {d.strftime('%y%m%d')} {ref(rnd, 4)}" if b["card_desc_varies"] else "Square payout"
            add(d, desc, amt, "Sales", "card_sales", "card", b["card_desc_varies"])
        # supplier on Wednesdays
        if dow == 2:
            sup = SUPPLIERS[b["segment"]]
            desc = f"{sup.upper()} #{rnd.choice(['1182', '2047', '3310'])}" if b["supplier_desc_varies"] else sup
            add(d, desc, -b["supplier_week"] * rnd.uniform(0.75, 1.25), "Materials", "supplier", "supplier", b["supplier_desc_varies"])
        if dow == 3:
            add(d, "Shell Fleet card", -b["fuel_week"] * rnd.uniform(0.8, 1.2), "Fuel", "fuel", "fuel")
        if dom == 1:
            add(d, "Rent", -b["rent"], "Rent", "rent", "rent")
        if dom == 5:
            add(d, "Jobber subscription", -b["software"], "Software", "software", "software")
        if dom == 15:
            add(d, "Hartwell Insurance", -b["insurance"], "Insurance", "insurance", "insurance")
        if dom == 20 and b["loan"] > 0:
            add(d, "Ally truck loan", -b["loan"], "Loan", "loan", "loan")
        if dom in (10, 25):
            add(d, "Transfer to Tax account", -b["tax_transfer"], "Transfer", "transfer", "tax")
        if b["has_quarterly_bill"] and d.month in q_months and dom == q_day:
            add(d, "Workers comp premium", -b["quarterly"], "Insurance", "quarterly", "quarterly")
        # one-off purchases nobody could predict (about one every 3 months)
        if rnd.random() < 0.35 / 30:
            add(d, rnd.choice(["Truck repair", "Equipment purchase", "Tool replacement"]),
                -rnd.uniform(2000, 9000), "Equipment", "one_off", f"oneoff{d.isoformat()}")
    return tx


def build_invoices(b, customers, rnd):
    inv, tx = [], []
    n = 0
    for c in customers:
        m = START.replace(day=1) - dt.timedelta(days=62)  # start two months early so Jan payments exist
        while m <= END:
            issued = m.replace(day=min(c["issue_day"], last_day(m)))
            due = issued + dt.timedelta(days=30)
            late = max(0, round(rnd.gauss(c["late_mean"], c["late_sd"])))
            if c["tail"] and rnd.random() < 0.2:
                late += rnd.randint(20, 35)
            paid = due + dt.timedelta(days=late)
            n += 1
            amount = round(c["amount"] * rnd.uniform(0.9, 1.1), 2)
            if issued <= END:
                inv.append([b["business_id"], f"{b['business_id']}-INV-{n:04d}", c["customer"], amount,
                            issued, due, paid if paid <= END else None])
            if START <= paid <= END:
                tx.append([paid, c["customer"], amount, "Invoice payment", "invoice", "inv:" + c["customer"], 0])
            m = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return inv, tx


def owner_moves(b, tx, rnd):
    """What owners really do: top up when the account runs dry, sweep extra cash to savings.

    A top-up happens the business day after the balance goes negative, which is exactly
    the scramble this product is meant to prevent. Sweeps happen on the 25th when the
    balance is well above the owner's comfort level.
    """
    target = b["opening_balance"]
    by_day = {}
    for r in tx:
        by_day.setdefault(r[0], []).append(r)
    out, bal, topup_due = [], b["opening_balance"], None
    for d in days(START, END):
        if topup_due is not None:
            amt = max(1000, -(-(b["buffer"] - bal) // 1000) * 1000)
            r = [d, rnd.choice(["Transfer from Profit account", "Line of credit draw"]), float(amt), "Transfer",
                 "owner_topup", f"topup{d.isoformat()}", 0]
            out.append(r)
            bal += amt
            topup_due = None
        for r in by_day.get(d, []):
            out.append(r)
            bal += r[2]
        if d.day == 25 and bal > target * 1.6:
            amt = round(bal - target, -3)
            out.append([d, "Owner transfer to savings", -amt, "Transfer", "owner_sweep", f"sweep{d.isoformat()}", 0])
            bal -= amt
        if bal < 0:
            topup_due = d
    return out


def feed_columns(b, tx, rnd):
    """When each row reached the bank feed, when it got a category, and import mistakes."""
    outage = None
    if rnd.random() < 0.25:
        s = START + dt.timedelta(days=rnd.randint(100, 270))
        outage = (s, s + dt.timedelta(days=rnd.randint(4, 9)))
    backlog = None
    if rnd.random() < 0.15:
        s = START + dt.timedelta(days=rnd.randint(100, 260))
        backlog = (s, s + dt.timedelta(days=30))
    rows = []
    for r in tx:
        d = r[0]
        imported = d + dt.timedelta(days=1 if rnd.random() < 0.2 else 0)
        if outage and outage[0] <= d < outage[1]:
            imported = outage[1]
        cat_on = imported
        miss = 0.4 if (backlog and backlog[0] <= d < backlog[1]) else 0.03
        if r[3] not in ("Invoice payment", "Transfer") and r[2] < 0 and rnd.random() < miss:
            cat_on = (backlog[1] + dt.timedelta(days=10)) if (backlog and backlog[0] <= d < backlog[1]) else imported + dt.timedelta(days=rnd.randint(5, 40))
        rows.append(r + [imported, cat_on, None, 0])
    if rnd.random() < 0.15:  # a batch of supplier and fuel rows imported twice
        x = START + dt.timedelta(days=rnd.randint(100, 270))
        recent = [r for r in rows if r[4] in ("supplier", "fuel") and x - dt.timedelta(days=10) <= r[0] < x][:4]
        for r in recent:
            rows.append(r[:7] + [x, x, x + dt.timedelta(days=rnd.randint(3, 10)), 1])
    return rows


def main():
    rnd = random.Random(SEED)
    os.makedirs(OUT, exist_ok=True)
    businesses, all_tx, all_inv = [], [], []
    for i in range(N_BUSINESSES):
        b = make_business(i, rnd)
        customers = make_customers(b, rnd)
        tx = build(b, rnd)
        inv, inv_tx = build_invoices(b, customers, rnd)
        tx = sorted(tx + inv_tx, key=lambda r: (r[0], r[1]))
        tx = owner_moves(b, tx, rnd)
        rows = feed_columns(b, tx, rnd)
        for r in rows:
            all_tx.append([b["business_id"]] + r)
        all_inv += inv
        businesses.append(b)

    with open(os.path.join(OUT, "businesses.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["business_id", "name", "segment", "staff", "pay_schedule", "pay_run", "pay_anchor",
                    "buffer", "opening_balance", "payroll_desc_varies", "supplier_desc_varies",
                    "card_desc_varies", "has_quarterly_bill"])
        for b in businesses:
            w.writerow([b["business_id"], b["name"], b["segment"], b["staff"], b["pay_schedule"], b["pay_run"],
                        b["pay_anchor"], b["buffer"], b["opening_balance"], int(b["payroll_desc_varies"]),
                        int(b["supplier_desc_varies"]), int(b["card_desc_varies"]), int(b["has_quarterly_bill"])])
    with open(os.path.join(OUT, "transactions.csv"), "w", newline="") as f:
        w = csv.writer(f)
        # kind, series and desc_varies are answer-key labels for the miss analysis; the rules never read them
        w.writerow(["business_id", "date", "description", "amount", "category", "kind", "series", "desc_varies",
                    "imported_on", "categorized_on", "removed_on", "is_dup_import"])
        for r in sorted(all_tx, key=lambda r: (r[0], r[1], r[2])):
            w.writerow(r)
    with open(os.path.join(OUT, "invoices.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["business_id", "invoice_id", "customer", "amount", "issued_on", "due_date", "paid_date"])
        for r in all_inv:
            w.writerow(r)
    print(f"{len(businesses)} businesses, {len(all_tx)} transactions, {len(all_inv)} invoices -> {OUT}")


if __name__ == "__main__":
    main()
