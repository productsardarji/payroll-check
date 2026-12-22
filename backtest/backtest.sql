-- Backtest: replay the cash check every week on 80 sample businesses and compare
-- what it predicted with what then really happened to the balance.
--
-- The check runs on Tuesday night's data (the owner reads it Wednesday morning).
-- 26 weekly runs, Apr 7 to Sep 29, 2026, so every run has 90+ days of history
-- behind it and 30 real days after it to grade against.
--
-- The forecast rules are the same as the demo page (index.html). Only one thing
-- differs between rules_v1 and rules_v2: how a payee is recognized (step 2).
-- tests/page_parity checks that this file and the page give the same forecast.

-- 1. One run per business per week, for each rules version. v3_trial is the next idea on
--    the roadmap, tried here before anyone builds it into the page (ROADMAP.md, bet 1).
CREATE OR REPLACE TABLE runs AS
SELECT b.business_id, DATE '2026-04-07' + 7 * CAST(w.w AS INTEGER) AS as_of, v.rules
FROM businesses b, range(0, 26) w(w), (VALUES ('v1'), ('v2'), ('v3_trial')) v(rules);

-- 2. What the bank feed showed on each run date: only rows already imported, categories
--    only once they were set, and double imports until the bookkeeper removed them.
--    rules_v1 groups payments by the exact bank description.
--    rules_v2 groups them by the description with reference numbers removed, so
--    "GUSTO PAYROLL 482913" and "GUSTO PAYROLL 517204" count as the same payee.
CREATE OR REPLACE TABLE feed AS
SELECT r.business_id, r.as_of, r.rules, t.date, t.description, t.amount,
  CASE WHEN t.categorized_on <= r.as_of THEN t.category END AS category,
  CASE WHEN r.rules = 'v1' THEN t.description  -- v2 and v3_trial both use the cleaned name
       ELSE coalesce(nullif(trim(regexp_replace(lower(t.description), '\S*[0-9]\S*', ' ', 'g')), ''), lower(t.description)) END AS payee,
  t.kind AS kind_label  -- answer key, carried along for the miss analysis only
FROM runs r JOIN transactions t ON t.business_id = r.business_id
WHERE t.date <= r.as_of AND t.imported_on <= r.as_of
  AND (t.removed_on IS NULL OR t.removed_on > r.as_of);

-- 3. Flag one-off income (same rule as the page): a single payment over $5,000,
--    or more than 3 times what that payee usually pays.
CREATE OR REPLACE TABLE feed2 AS
SELECT *, amount > 0 AND (
    (count(*) OVER (PARTITION BY business_id, as_of, rules, payee) = 1 AND amount > 5000)
    OR amount > 3 * median(amount) OVER (PARTITION BY business_id, as_of, rules, payee)) AS is_one_off
FROM feed;

-- 4. Trust checks (same thresholds as the page): feed no more than 2 days old,
--    no double imports, under 10% of the last 30 days of spending uncategorized.
CREATE OR REPLACE TABLE checks AS
WITH c AS (
  SELECT business_id, as_of, rules,
    date_diff('day', max(date), as_of) AS days_since_last,
    date_diff('day', min(date), max(date)) AS history_days,
    coalesce(sum(abs(amount)) FILTER (WHERE category IS NULL AND amount < 0 AND date > as_of - 30)
      / nullif(sum(abs(amount)) FILTER (WHERE amount < 0 AND date > as_of - 30), 0), 0) AS uncat_share
  FROM feed2 GROUP BY business_id, as_of, rules),
d AS (
  SELECT business_id, as_of, rules, count(*) AS dup_groups
  FROM (SELECT business_id, as_of, rules, date, description, amount FROM feed2
        GROUP BY business_id, as_of, rules, date, description, amount HAVING count(*) > 1)
  GROUP BY business_id, as_of, rules)
SELECT c.*, coalesce(d.dup_groups, 0) AS dup_groups,
  c.days_since_last > 2 OR coalesce(d.dup_groups, 0) > 0 OR c.uncat_share >= 0.10 AS blocked
FROM c LEFT JOIN d USING (business_id, as_of, rules);

-- 5. Regular bills and income (same rule as the page): seen 3+ times, 6 to 35 days
--    apart, with the gap varying by 4 days or less.
CREATE OR REPLACE TABLE rec AS
WITH s AS (
  SELECT business_id, as_of, rules, payee, category, kind_label, date, amount,
    date_diff('day', lag(date) OVER (PARTITION BY business_id, as_of, rules, payee ORDER BY date), date) AS gap
  FROM feed2 WHERE NOT is_one_off AND coalesce(category, '') <> 'Invoice payment')
SELECT business_id, as_of, rules, payee, any_value(category) AS category, any_value(kind_label) AS kind_label,
  count(*) AS times, median(gap) AS every_days, coalesce(stddev_samp(gap), 0) AS gap_sd,
  round(median(amount)) AS typical_amount, max(date) AS last_date
FROM s GROUP BY business_id, as_of, rules, payee
HAVING count(*) >= 3 AND median(gap) BETWEEN 6 AND 35 AND coalesce(stddev_samp(gap), 0) <= 4;

-- 6. Money expected in and out over the next 30 days: regular payments projected
--    forward, and open invoices at the due date plus the customer's usual lateness.
--    v3_trial only: a customer who has paid 15+ days later than their average at least
--    once is placed at their worst lateness instead.
CREATE OR REPLACE TABLE ev AS
WITH fut AS (
  SELECT business_id, as_of, rules, payee AS description, category, kind_label, typical_amount AS amount,
    CASE WHEN every_days >= 27 THEN CAST(last_date + to_months(CAST(k AS INTEGER)) AS DATE)
         ELSE CAST(last_date + to_days(CAST(round(every_days) * k AS INTEGER)) AS DATE) END AS d
  FROM rec, range(1, 60) t(k)),
lt AS (
  SELECT r.business_id, r.as_of, i.customer, round(avg(date_diff('day', i.due_date, i.paid_date))) AS usual_late, max(date_diff('day', i.due_date, i.paid_date)) AS late_max
  FROM (SELECT DISTINCT business_id, as_of FROM runs) r
  JOIN invoices i ON i.business_id = r.business_id AND i.paid_date <= r.as_of
  GROUP BY r.business_id, r.as_of, i.customer),
inv AS (
  SELECT r.business_id, r.as_of, r.rules, i.customer, i.amount,
    CAST(greatest(i.due_date + to_days(CAST(coalesce(CASE WHEN r.rules = 'v3_trial' AND l.late_max > l.usual_late + 14 THEN l.late_max ELSE l.usual_late END, 0) AS INTEGER)), r.as_of + 1) AS DATE) AS d
  FROM runs r
  JOIN invoices i ON i.business_id = r.business_id AND i.issued_on <= r.as_of AND (i.paid_date IS NULL OR i.paid_date > r.as_of)
  LEFT JOIN lt l ON l.business_id = r.business_id AND l.as_of = r.as_of AND l.customer = i.customer)
SELECT business_id, as_of, rules, description, category, kind_label, amount, d
FROM fut WHERE d > as_of AND d <= as_of + 30
UNION ALL
SELECT business_id, as_of, rules, customer, 'Invoice payment', 'invoice', amount, d
FROM inv WHERE d <= as_of + 30;

-- 7. Starting balance: what the bank showed at the end of the run date
CREATE OR REPLACE TABLE start_bal AS
SELECT r.business_id, r.as_of, any_value(b.opening_balance) + coalesce(sum(t.amount), 0) AS balance
FROM (SELECT DISTINCT business_id, as_of FROM runs) r
JOIN businesses b ON b.business_id = r.business_id
LEFT JOIN transactions t ON t.business_id = r.business_id AND t.date <= r.as_of AND t.is_dup_import = 0
GROUP BY r.business_id, r.as_of;

-- 8. Predicted and actual end-of-day balance for each of the next 30 days
CREATE OR REPLACE TABLE daily AS
WITH dd AS (
  SELECT r.business_id, r.as_of, r.rules, CAST(r.as_of + CAST(i.i AS INTEGER) AS DATE) AS day
  FROM runs r, range(1, 31) i(i)),
pf AS (SELECT business_id, as_of, rules, d, sum(amount) AS amt FROM ev GROUP BY business_id, as_of, rules, d),
af AS (SELECT business_id, date, sum(amount) AS amt FROM transactions WHERE is_dup_import = 0 GROUP BY business_id, date)
SELECT dd.business_id, dd.as_of, dd.rules, dd.day,
  s.balance + sum(coalesce(pf.amt, 0)) OVER (PARTITION BY dd.business_id, dd.as_of, dd.rules ORDER BY dd.day) AS predicted,
  s.balance + sum(coalesce(af.amt, 0)) OVER (PARTITION BY dd.business_id, dd.as_of, dd.rules ORDER BY dd.day) AS actual
FROM dd
JOIN start_bal s ON s.business_id = dd.business_id AND s.as_of = dd.as_of
LEFT JOIN pf ON pf.business_id = dd.business_id AND pf.as_of = dd.as_of AND pf.rules = dd.rules AND pf.d = dd.day
LEFT JOIN af ON af.business_id = dd.business_id AND af.date = dd.day;

-- 9. What owners do today, as the baseline: look at the balance and subtract the next
--    payroll. If that leaves less than their buffer, they worry about that payday.
--    (They know their own pay calendar and roughly what a pay run costs.)
CREATE OR REPLACE TABLE status_quo AS
SELECT s.business_id, s.as_of, s.balance, b.pay_run, b.buffer,
  (SELECT min(t.date) FROM transactions t WHERE t.business_id = s.business_id AND t.kind = 'payroll' AND t.date > s.as_of) AS next_payday,
  s.balance - b.pay_run < b.buffer AS warned
FROM start_bal s JOIN businesses b ON b.business_id = s.business_id;

-- 10. One row per run and method
CREATE OR REPLACE TABLE run_summary AS
WITH spend AS (
  SELECT r.business_id, r.as_of, sum(-t.amount) / 3 AS spend_30d
  FROM (SELECT DISTINCT business_id, as_of FROM runs) r
  JOIN transactions t ON t.business_id = r.business_id AND t.date > r.as_of - 90 AND t.date <= r.as_of
   AND t.amount < 0 AND t.is_dup_import = 0 AND coalesce(t.category, '') <> 'Transfer'
  GROUP BY r.business_id, r.as_of)
SELECT d.business_id, d.as_of, d.rules AS method, any_value(c.blocked) AS blocked, any_value(b.buffer) AS buffer,
  min(d.predicted) AS pred_low, min(d.actual) AS act_low, any_value(sp.spend_30d) AS spend_30d,
  min(d.day) FILTER (WHERE d.predicted < b.buffer) AS pred_first_below,
  min(d.day) FILTER (WHERE d.actual < b.buffer) AS act_first_below
FROM daily d
JOIN businesses b ON b.business_id = d.business_id
JOIN checks c ON c.business_id = d.business_id AND c.as_of = d.as_of AND c.rules = d.rules
JOIN spend sp ON sp.business_id = d.business_id AND sp.as_of = d.as_of
GROUP BY d.business_id, d.as_of, d.rules
UNION ALL
SELECT q.business_id, q.as_of, 'status_quo', false, q.buffer, NULL, min(d.actual), NULL,
  CASE WHEN q.warned THEN q.next_payday END,
  min(d.day) FILTER (WHERE d.actual < q.buffer)
FROM status_quo q JOIN daily d ON d.business_id = q.business_id AND d.as_of = q.as_of AND d.rules = 'v1'
GROUP BY q.business_id, q.as_of, q.buffer, q.warned, q.next_payday;
