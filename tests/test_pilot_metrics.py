"""metrics/pilot_metrics.sql on a tiny hand-made fixture. The expected numbers were worked out by hand
(see the comments). This proves the pilot queries run and count what METRICS.md says they count; the
fixture numbers are not results."""
import datetime as dt
import os

import duckdb
import pytest

import run_backtest as rb

D = dt.date


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect()
    c.execute("CREATE TABLE pilot_window AS SELECT DATE '2027-01-01' AS starts_on, DATE '2027-01-30' AS ends_on")
    c.execute("""CREATE TABLE pilot_businesses AS SELECT * FROM (VALUES
        ('P1', 'treatment', DATE '2027-01-01', 1000.0),
        ('P2', 'control',   DATE '2027-01-01', 1000.0),
        ('P3', 'treatment', DATE '2027-01-16', 500.0)) t(business_id, arm, enrolled_on, buffer)""")
    rows = []
    for i in range(30):
        day = D(2027, 1, 1) + dt.timedelta(days=i)
        p1 = -100.0 if day.day in (10, 11) else 800.0 if day.day == 20 else 2000.0   # one overdraft (Jan 10)
        p2 = -50.0 if day.day == 5 else -10.0 if day.day == 7 else 200.0              # two overdrafts (Jan 5, Jan 7)
        rows += [("P1", day, p1), ("P2", day, p2)]
        if day >= D(2027, 1, 16):
            rows.append(("P3", day, 1000.0))
    c.execute("CREATE TABLE balances (business_id VARCHAR, day DATE, eod_balance DOUBLE)")
    c.executemany("INSERT INTO balances VALUES (?, ?, ?)", rows)
    c.execute("""CREATE TABLE cash_checks AS SELECT * FROM (VALUES
        ('C1', 'P1', DATE '2027-01-03', true,  true,  DATE '2027-01-10'),
        ('C2', 'P1', DATE '2027-01-12', true,  false, NULL),
        ('C3', 'P1', DATE '2027-01-13', true,  true,  DATE '2027-01-20'),
        ('C4', 'P3', DATE '2027-01-17', false, false, NULL),
        ('C5', 'P3', DATE '2027-01-20', true,  true,  DATE '2027-01-25'),
        ('C6', 'P1', DATE '2027-01-21', true,  true,  DATE '2027-01-28'))
        t(check_id, business_id, shown_on, advice_allowed, warned, predicted_first_below)""")
    c.execute("""CREATE TABLE actions AS SELECT * FROM (VALUES
        ('A1', 'C1', 'P1', 'move_between_own_accounts', 'asks_first', DATE '2027-01-03', 'approved', DATE '2027-01-04', NULL),
        ('A2', 'C1', 'P1', 'send_invoice_reminder',     'on_its_own', DATE '2027-01-03', NULL,       NULL,              DATE '2027-01-03'),
        ('A3', 'C3', 'P1', 'move_between_own_accounts', 'asks_first', DATE '2027-01-13', 'declined', DATE '2027-01-13', NULL),
        ('A4', 'C5', 'P3', 'send_invoice_reminder',     'on_its_own', DATE '2027-01-20', NULL,       NULL,              NULL))
        t(action_id, check_id, business_id, action_type, tier, suggested_on, decision, decided_on, undone_on)""")
    c.execute("""CREATE TABLE reminder_invoices AS SELECT * FROM (VALUES
        ('R1', 'P1', false, DATE '2027-01-10', DATE '2027-01-05', DATE '2027-01-09'),
        ('R2', 'P1', false, DATE '2027-01-12', DATE '2027-01-07', DATE '2027-01-15'),
        ('R3', 'P1', true,  DATE '2027-01-10', NULL,              DATE '2027-01-20'),
        ('R4', 'P3', true,  DATE '2027-01-11', NULL,              DATE '2027-01-11'),
        ('R5', 'P3', false, DATE '2027-01-20', DATE '2027-01-15', DATE '2027-01-18'))
        t(invoice_id, business_id, holdout, due_date, reminded_on, paid_on)""")
    c.execute("""CREATE TABLE complaints AS SELECT * FROM (VALUES
        ('P1', DATE '2027-01-08', 'reminder'), ('P2', DATE '2027-01-09', 'other')) t(business_id, created_on, topic)""")
    for s in rb.statements("metrics/pilot_metrics.sql"):
        c.execute(s)
    return c


def one(con, sql):
    cur = con.execute(sql)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def test_overdrafts_by_arm(con):
    r = {x["arm"]: x for x in one(con, "SELECT * FROM m_overdrafts")}
    # treatment: P1 30 days + P3 15 days = 45 days = 1.48 months, 1 overdraft -> 67.6 per 100
    # control:   P2 30 days = 0.99 months, 2 overdrafts -> 202.9 per 100
    assert r["treatment"]["overdrafts"] == 1 and float(r["treatment"]["overdrafts_per_100_bm"]) == 67.6
    assert r["control"]["overdrafts"] == 2 and float(r["control"]["overdrafts_per_100_bm"]) == 202.9


def test_acted_on(con):
    # warnings: C1, C3, C5, C6 (C4 blocked, C2 no warning). Acted: C1 (approved next day), C5 (reminder stood)
    r = one(con, "SELECT * FROM m_acted_on")[0]
    assert (r["warnings"], r["acted_within_3_days"], float(r["acted_pct"])) == (4, 2, 50.0)


def test_false_alarms_skip_warnings_that_were_acted_on(con):
    # unacted warnings: C3 (balance hit 800 < 1000 on Jan 20, so not false) and C6 (no dip after Jan 21: false)
    r = one(con, "SELECT * FROM m_false_alarms")[0]
    assert (r["unacted_warnings"], r["false_alarms"], float(r["false_alarm_pct"])) == (2, 1, 50.0)


def test_blocked(con):
    r = one(con, "SELECT * FROM m_blocked")[0]
    assert (r["checks"], r["blocked"], float(r["blocked_pct"])) == (6, 1, 16.7)


def test_actions(con):
    r = one(con, "SELECT * FROM m_actions")[0]
    assert float(r["approve_pct"]) == 50.0 and float(r["undo_pct"]) == 50.0


def test_reminder_lift(con):
    r = {x["holdout"]: x for x in one(con, "SELECT * FROM m_reminder_lift")}
    assert float(r[False]["paid_by_due_pct"]) == 66.7 and float(r[True]["paid_by_due_pct"]) == 50.0


def test_complaints(con):
    r = one(con, "SELECT * FROM m_complaints")[0]
    assert (r["reminder_complaints"], r["reminders_sent"], float(r["per_1000_reminders"])) == (1, 3, 333.3)
