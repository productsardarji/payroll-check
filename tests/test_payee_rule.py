"""The rules_v2 change: recognize a payee by its description with reference numbers removed."""
import datetime as dt
import os
import re

import duckdb
import pytest

import run_backtest as rb

SQL = open(os.path.join(rb.ROOT, "backtest", "backtest.sql")).read()
PAYEE_V2 = re.search(r"ELSE (coalesce\(nullif\(trim\(regexp_replace\(lower\(t\.description\).*?lower\(t\.description\)\)) END AS payee", SQL, re.S).group(1)
PAGE = open(os.path.join(rb.ROOT, "index.html"), encoding="utf-8").read()


def clean(desc):
    con = duckdb.connect()
    return con.execute(f"SELECT {PAYEE_V2} FROM (SELECT ? AS description) t", [desc]).fetchone()[0]


@pytest.mark.parametrize("raw,want", [
    ("GUSTO PAYROLL 482913", "gusto payroll"),
    ("Gusto payroll 517204", "gusto payroll"),
    ("SQUARE INC 260105 XK29", "square inc"),
    ("FERGUSON SUPPLY #1182", "ferguson supply"),
    ("Shell Fleet card", "shell fleet card"),
    ("Transfer to Tax account", "transfer to tax account"),
    ("7-Eleven", "7-eleven"),          # nothing left after removing numbers: keep the original
    ("ADP WAGE PAY 0412A", "adp wage pay"),
])
def test_cleaning(raw, want):
    assert clean(raw) == want


def test_page_uses_the_same_expression():
    page_expr = re.search(r"const PAYEE_V2=String\.raw`(.*?)`;", PAGE).group(1)
    assert page_expr == PAYEE_V2.replace("t.description", "description")


def run_rules(rows):
    """Run the backtest's rule steps on a tiny hand-made business."""
    con = duckdb.connect()
    con.execute("""CREATE TABLE transactions (business_id VARCHAR, date DATE, description VARCHAR, amount DOUBLE, category VARCHAR,
        kind VARCHAR, series VARCHAR, desc_varies INTEGER, imported_on DATE, categorized_on DATE, removed_on DATE, is_dup_import INTEGER)""")
    for d, desc, amt, cat in rows:
        con.execute("INSERT INTO transactions VALUES ('T', ?, ?, ?, ?, 'x', 'x', 0, ?, ?, NULL, 0)", [d, desc, amt, cat, d, d])
    con.execute("CREATE TABLE invoices (business_id VARCHAR, invoice_id VARCHAR, customer VARCHAR, amount DOUBLE, issued_on DATE, due_date DATE, paid_date DATE)")
    con.execute("CREATE TABLE businesses AS SELECT 'T' AS business_id, 30000.0 AS opening_balance, 5000.0 AS buffer, 9000.0 AS pay_run")
    con.execute("CREATE TABLE runs AS SELECT 'T' AS business_id, DATE '2026-05-05' AS as_of, r AS rules FROM (VALUES ('v1'), ('v2')) v(r)")
    for s in rb.statements("backtest/backtest.sql"):
        if s.startswith(("CREATE OR REPLACE TABLE feed", "CREATE OR REPLACE TABLE checks", "CREATE OR REPLACE TABLE rec",
                         "CREATE OR REPLACE TABLE ev", "CREATE OR REPLACE TABLE start_bal", "CREATE OR REPLACE TABLE daily")):
            con.execute(s)
    return con


def business(varying):
    start, rows = dt.date(2026, 1, 2), []  # a Friday
    for k in range(0, 18):
        d = start + dt.timedelta(days=7 * k)
        if d > dt.date(2026, 5, 5):
            break
        rows.append((d + dt.timedelta(days=3), "Square payout", 4800.0, "Sales"))
        if k % 2 == 0:
            ref = f" {(k * 7919) % 900000 + 100000}" if varying else ""
            rows.append((d, f"GUSTO PAYROLL{ref}", -9000.0, "Payroll"))
    return rows


def test_v1_misses_varying_payroll_and_v2_finds_it():
    con = run_rules(business(varying=True))
    found = dict(con.execute("SELECT rules, count(*) FILTER (WHERE category = 'Payroll') FROM rec GROUP BY rules").fetchall())
    assert found == {"v1": 0, "v2": 1}
    every = con.execute("SELECT every_days FROM rec WHERE rules = 'v2' AND category = 'Payroll'").fetchone()[0]
    assert every == 14
    lows = dict(con.execute("SELECT rules, min(predicted) FROM daily GROUP BY rules").fetchall())
    assert lows["v2"] < lows["v1"] - 9000 + 1  # v1 left at least one pay run out of the forecast


def test_v1_and_v2_agree_when_descriptions_are_stable():
    con = run_rules(business(varying=False))
    lows = dict(con.execute("SELECT rules, round(min(predicted), 2) FROM daily GROUP BY rules").fetchall())
    assert lows["v1"] == lows["v2"]
