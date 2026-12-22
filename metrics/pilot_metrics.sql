-- Pilot metrics: the queries we will run once real businesses use the cash check.
-- They cannot run on this repo's sample data (there are no real owners here), so
-- tests/test_pilot_metrics.py runs them on a tiny hand-made fixture to prove they work.
--
-- Tables (proposed event schema; one row per event, written by the Relay backend):
--   pilot_businesses(business_id, arm, enrolled_on, buffer)        arm = 'treatment' or 'control'
--   balances(business_id, day, eod_balance)                         from the ledger, both arms
--   cash_checks(check_id, business_id, shown_on, advice_allowed, warned, predicted_first_below)
--                                                                   cash_check_shown, treatment only
--   actions(action_id, check_id, business_id, action_type, tier, suggested_on, decision, decided_on, undone_on)
--                                                                   decision = 'approved', 'declined' or NULL (no answer)
--   reminder_invoices(invoice_id, business_id, holdout, due_date, reminded_on, paid_on)
--                                                                   holdout = true for the 1 in 5 not reminded
--   complaints(business_id, created_on, topic)                      CX tickets tagged by topic
-- The pilot window is a table too: pilot_window(starts_on, ends_on).

-- Main metric: overdrafts per 100 business-months, treatment vs control (lagging).
-- An overdraft is the first day of a stretch with the end-of-day balance below $0.
CREATE OR REPLACE VIEW m_overdrafts AS
WITH b AS (
  SELECT bl.business_id, p.arm, bl.day, bl.eod_balance,
    lag(bl.eod_balance) OVER (PARTITION BY bl.business_id ORDER BY bl.day) AS prev
  FROM balances bl JOIN pilot_businesses p USING (business_id), pilot_window w
  WHERE bl.day BETWEEN w.starts_on AND w.ends_on),
months AS (
  SELECT p.arm, sum(w.ends_on - greatest(p.enrolled_on, w.starts_on) + 1) / 30.44 AS business_months
  FROM pilot_businesses p, pilot_window w GROUP BY p.arm)
SELECT m.arm, count(b.day) FILTER (WHERE b.eod_balance < 0 AND b.prev >= 0) AS overdrafts,
  round(m.business_months, 2) AS business_months,
  round(100.0 * count(b.day) FILTER (WHERE b.eod_balance < 0 AND b.prev >= 0) / m.business_months, 1) AS overdrafts_per_100_bm
FROM months m LEFT JOIN b ON b.arm = m.arm
GROUP BY m.arm, m.business_months;

-- Driver (leading): share of warnings the owner acted on within 3 days.
-- Acted = approved an "asks first" action, or let an "on its own" action stand (not undone).
CREATE OR REPLACE VIEW m_acted_on AS
SELECT count(*) AS warnings,
  count(*) FILTER (WHERE EXISTS (
    SELECT 1 FROM actions a WHERE a.check_id = c.check_id
      AND ((a.tier = 'asks_first' AND a.decision = 'approved' AND a.decided_on <= c.shown_on + 3)
        OR (a.tier = 'on_its_own' AND a.undone_on IS NULL)))) AS acted_within_3_days,
  round(100.0 * count(*) FILTER (WHERE EXISTS (
    SELECT 1 FROM actions a WHERE a.check_id = c.check_id
      AND ((a.tier = 'asks_first' AND a.decision = 'approved' AND a.decided_on <= c.shown_on + 3)
        OR (a.tier = 'on_its_own' AND a.undone_on IS NULL)))) / nullif(count(*), 0), 1) AS acted_pct
FROM cash_checks c WHERE c.advice_allowed AND c.warned;

-- Guardrail: false alarms, counted only on warnings nobody acted on.
-- If the owner moved money and the dip never came, that warning did its job; it is not
-- a false alarm. Counting it as one would punish the product for working.
CREATE OR REPLACE VIEW m_false_alarms AS
WITH w AS (
  SELECT c.*, p.buffer FROM cash_checks c JOIN pilot_businesses p USING (business_id)
  WHERE c.advice_allowed AND c.warned
    AND NOT EXISTS (SELECT 1 FROM actions a WHERE a.check_id = c.check_id AND (a.decision = 'approved' OR (a.tier = 'on_its_own' AND a.undone_on IS NULL))))
SELECT count(*) AS unacted_warnings,
  count(*) FILTER (WHERE NOT EXISTS (
    SELECT 1 FROM balances bl WHERE bl.business_id = w.business_id AND bl.day > w.shown_on AND bl.day <= w.shown_on + 30
      AND bl.eod_balance < w.buffer)) AS false_alarms,
  round(100.0 * count(*) FILTER (WHERE NOT EXISTS (
    SELECT 1 FROM balances bl WHERE bl.business_id = w.business_id AND bl.day > w.shown_on AND bl.day <= w.shown_on + 30
      AND bl.eod_balance < w.buffer)) / nullif(count(*), 0), 1) AS false_alarm_pct
FROM w;

-- Guardrail: share of cash checks where a data check blocked advice.
CREATE OR REPLACE VIEW m_blocked AS
SELECT count(*) AS checks, count(*) FILTER (WHERE NOT advice_allowed) AS blocked,
  round(100.0 * count(*) FILTER (WHERE NOT advice_allowed) / nullif(count(*), 0), 1) AS blocked_pct
FROM cash_checks;

-- Driver and guardrail for actions: approve rate on "asks first", undo rate on "on its own".
CREATE OR REPLACE VIEW m_actions AS
SELECT
  round(100.0 * count(*) FILTER (WHERE tier = 'asks_first' AND decision = 'approved')
    / nullif(count(*) FILTER (WHERE tier = 'asks_first'), 0), 1) AS approve_pct,
  round(100.0 * count(*) FILTER (WHERE tier = 'on_its_own' AND undone_on IS NOT NULL)
    / nullif(count(*) FILTER (WHERE tier = 'on_its_own'), 0), 1) AS undo_pct
FROM actions;

-- Driver: do reminders get invoices paid by the due date? Reminded vs holdout.
CREATE OR REPLACE VIEW m_reminder_lift AS
SELECT holdout, count(*) AS invoices,
  round(100.0 * count(*) FILTER (WHERE paid_on <= due_date) / count(*), 1) AS paid_by_due_pct
FROM reminder_invoices GROUP BY holdout ORDER BY holdout;

-- Guardrail: complaints about reminders, per 1,000 reminders sent.
CREATE OR REPLACE VIEW m_complaints AS
SELECT count(*) FILTER (WHERE topic = 'reminder') AS reminder_complaints,
  (SELECT count(*) FROM reminder_invoices WHERE NOT holdout AND reminded_on IS NOT NULL) AS reminders_sent,
  round(1000.0 * count(*) FILTER (WHERE topic = 'reminder')
    / nullif((SELECT count(*) FROM reminder_invoices WHERE NOT holdout AND reminded_on IS NOT NULL), 0), 1) AS per_1000_reminders
FROM complaints;
