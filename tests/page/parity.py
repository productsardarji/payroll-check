"""Run backtest/backtest.sql's forecast rules on the demo page's own sample data.

The page test sends the CSVs the page registered, the as-of date, the starting balance
and the rules version; this prints the 30 predicted end-of-day balances. The page test
then checks they match the page's own forecast, so the backtest grades the same rules
the demo runs.
"""
import json
import os
import sys

import duckdb

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "backtest"))
from run_backtest import statements  # noqa: E402

KEEP = ("CREATE OR REPLACE TABLE feed ", "CREATE OR REPLACE TABLE feed2", "CREATE OR REPLACE TABLE checks",
        "CREATE OR REPLACE TABLE rec", "CREATE OR REPLACE TABLE ev", "CREATE OR REPLACE TABLE start_bal",
        "CREATE OR REPLACE TABLE daily")

req = json.load(sys.stdin)
con = duckdb.connect()
d = os.path.join(os.environ.get("TMPDIR", "/tmp"), "pc_parity")
os.makedirs(d, exist_ok=True)
for k in ("raw", "paid", "inv"):
    open(os.path.join(d, k + ".csv"), "w").write(req[k])
con.execute(f"CREATE TABLE raw AS SELECT * FROM read_csv('{d}/raw.csv', header=true, columns={{'date':'DATE','description':'VARCHAR','amount':'DOUBLE','account':'VARCHAR','category':'VARCHAR'}})")
con.execute(f"CREATE TABLE paid AS SELECT * FROM read_csv('{d}/paid.csv', header=true, columns={{'customer':'VARCHAR','due_date':'DATE','paid_date':'DATE','amount':'DOUBLE'}})")
con.execute(f"CREATE TABLE inv AS SELECT * FROM read_csv('{d}/inv.csv', header=true, columns={{'invoice_id':'VARCHAR','customer':'VARCHAR','amount':'DOUBLE','due_date':'DATE'}})")
a = req["as_of"]
con.execute(f"""CREATE TABLE transactions AS SELECT 'demo' AS business_id, date, description, amount, category, 'x' AS kind,
  'x' AS series, 0 AS desc_varies, date AS imported_on, CASE WHEN category IS NOT NULL THEN date END AS categorized_on,
  CAST(NULL AS DATE) AS removed_on, 0 AS is_dup_import FROM raw WHERE coalesce(account, 'Operating') = 'Operating'""")
con.execute(f"""CREATE TABLE invoices AS
  SELECT 'demo' AS business_id, 'P' || row_number() OVER () AS invoice_id, customer, amount, due_date - 30 AS issued_on, due_date, paid_date FROM paid
  UNION ALL SELECT 'demo', invoice_id, customer, amount, due_date - 30, due_date, CAST(NULL AS DATE) FROM inv""")
opening = req["balance"] - con.execute(f"SELECT coalesce(sum(amount), 0) FROM transactions WHERE date <= DATE '{a}'").fetchone()[0]
con.execute(f"CREATE TABLE businesses AS SELECT 'demo' AS business_id, {opening} AS opening_balance, 8000.0 AS buffer, 17000.0 AS pay_run")
con.execute(f"CREATE TABLE runs AS SELECT 'demo' AS business_id, DATE '{a}' AS as_of, '{req['rules']}' AS rules")
for s in statements("backtest/backtest.sql"):
    if s.startswith(KEEP):
        con.execute(s)
print(json.dumps([round(r[0], 2) for r in con.execute("SELECT predicted FROM daily ORDER BY day").fetchall()]))
