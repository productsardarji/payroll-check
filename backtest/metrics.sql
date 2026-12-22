-- Success metrics from the backtest. Definitions, targets and decision rules are in METRICS.md.

-- 1. Real events, from the real end-of-day balance (double imports left out).
--    overdraft:   the account went below $0 (the outcome we exist to prevent)
--    buffer_dip:  it went below the owner's own buffer (what the warning is aimed at)
--    Each event is the first day of a stretch. Counted Apr 14 to Oct 12, the days that
--    have a weekly run 7 to 13 days before them.
CREATE OR REPLACE TABLE events AS
WITH dd AS (
  SELECT b.business_id, b.buffer, b.opening_balance, CAST(DATE '2026-01-01' + CAST(i.i AS INTEGER) AS DATE) AS day
  FROM businesses b, range(0, 304) i(i)),
af AS (SELECT business_id, date, sum(amount) AS amt FROM transactions WHERE is_dup_import = 0 GROUP BY business_id, date),
bal AS (
  SELECT dd.business_id, dd.day, dd.buffer,
    dd.opening_balance + sum(coalesce(af.amt, 0)) OVER (PARTITION BY dd.business_id ORDER BY dd.day) AS eod
  FROM dd LEFT JOIN af ON af.business_id = dd.business_id AND af.date = dd.day),
e AS (SELECT *, lag(eod) OVER (PARTITION BY business_id ORDER BY day) AS prev FROM bal)
SELECT business_id, 'overdraft' AS event, day AS event_day, eod AS balance, buffer FROM e
WHERE eod < 0 AND prev >= 0 AND day BETWEEN DATE '2026-04-14' AND DATE '2026-10-12'
UNION ALL
SELECT business_id, 'buffer_dip', day, eod, buffer FROM e
WHERE eod < buffer AND prev >= buffer AND day BETWEEN DATE '2026-04-14' AND DATE '2026-10-12';

-- 2. For each event and method: the run the owner would have read 7 to 13 days before.
--    Caught early = that run was not blocked by a data check and said the balance would
--    go under the buffer on or before the real date (or at most 3 days after it).
--    A warning that comes earlier than reality still gets the owner moving in time;
--    one that names a date well after the real one does not.
CREATE OR REPLACE TABLE event_results AS
SELECT v.business_id, v.event, v.event_day, m.method, r.as_of, r.blocked, r.pred_first_below,
  CASE WHEN r.blocked THEN false
       WHEN m.method = 'status_quo' THEN r.pred_first_below <= v.event_day + 3
       ELSE EXISTS (SELECT 1 FROM daily d WHERE d.business_id = v.business_id AND d.as_of = r.as_of AND d.rules = m.method
                    AND d.predicted < v.buffer AND d.day <= v.event_day + 3) END AS caught_early
FROM events v
CROSS JOIN (VALUES ('status_quo'), ('v1'), ('v2'), ('v3_trial')) m(method)
JOIN run_summary r ON r.business_id = v.business_id AND r.method = m.method
 AND r.as_of BETWEEN v.event_day - 13 AND v.event_day - 7;

-- 3. Why each missed buffer dip happened (rules versions only). Compare, per kind of
--    payment, what the forecast expected between the run and the dip with what really
--    moved. The kind with the biggest over-optimistic gap is the cause. Kinds come from
--    the answer-key labels in the sample data, which the rules never see.
CREATE OR REPLACE TABLE miss_causes AS
WITH miss AS (SELECT * FROM event_results WHERE event = 'buffer_dip' AND NOT caught_early AND method <> 'status_quo'),
pred AS (
  SELECT m.business_id, m.event_day, m.method, e.kind_label AS kind, sum(e.amount) AS amt
  FROM miss m JOIN ev e ON e.business_id = m.business_id AND e.as_of = m.as_of AND e.rules = m.method AND e.d <= m.event_day
  GROUP BY m.business_id, m.event_day, m.method, e.kind_label),
act AS (
  SELECT m.business_id, m.event_day, m.method, t.kind, max(t.desc_varies) AS desc_varies, sum(t.amount) AS amt
  FROM miss m JOIN transactions t ON t.business_id = m.business_id AND t.date > m.as_of AND t.date <= m.event_day AND t.is_dup_import = 0
  GROUP BY m.business_id, m.event_day, m.method, t.kind),
gap AS (
  SELECT coalesce(p.business_id, a.business_id) AS business_id, coalesce(p.event_day, a.event_day) AS event_day,
    coalesce(p.method, a.method) AS method, coalesce(p.kind, a.kind) AS kind, coalesce(a.desc_varies, 0) AS desc_varies,
    coalesce(p.amt, 0) - coalesce(a.amt, 0) AS too_rosy
  FROM pred p FULL OUTER JOIN act a ON a.business_id = p.business_id AND a.event_day = p.event_day AND a.method = p.method AND a.kind = p.kind),
top AS (
  SELECT * FROM (SELECT *, row_number() OVER (PARTITION BY business_id, event_day, method ORDER BY too_rosy DESC, kind) AS rn FROM gap)
  WHERE rn = 1)
SELECT m.business_id, m.event_day, m.method, m.as_of, t.kind, round(t.too_rosy) AS too_rosy,
  CASE WHEN m.blocked THEN 'A data check blocked advice that week'
       WHEN EXISTS (SELECT 1 FROM daily d JOIN businesses b ON b.business_id = d.business_id
                    WHERE d.business_id = m.business_id AND d.as_of = m.as_of AND d.rules = m.method AND d.predicted < b.buffer)
         THEN 'Saw a dip, but dated it more than 3 days late'
       WHEN t.kind IN ('payroll', 'supplier', 'card_sales') AND t.desc_varies = 1 THEN 'Payee not recognized: the bank description changes each time'
       WHEN t.kind = 'invoice' THEN 'A customer paid later than usual'
       WHEN t.kind = 'quarterly' THEN 'A quarterly bill (the rules only look for monthly or more often)'
       WHEN t.kind = 'one_off' THEN 'A one-off purchase'
       WHEN t.kind = 'card_sales' THEN 'Card sales came in below normal'
       ELSE 'A regular bill a little off on amount or date' END AS cause
FROM miss m LEFT JOIN top t ON t.business_id = m.business_id AND t.event_day = m.event_day AND t.method = m.method;

-- 4. Why each false alarm happened: the kind with the biggest too-gloomy gap over the 30 days.
CREATE OR REPLACE TABLE false_alarm_causes AS
WITH fa AS (
  SELECT * FROM run_summary WHERE method <> 'status_quo' AND NOT blocked AND pred_first_below IS NOT NULL AND act_first_below IS NULL),
pred AS (
  SELECT f.business_id, f.as_of, f.method, e.kind_label AS kind, sum(e.amount) AS amt
  FROM fa f JOIN ev e ON e.business_id = f.business_id AND e.as_of = f.as_of AND e.rules = f.method
  GROUP BY f.business_id, f.as_of, f.method, e.kind_label),
act AS (
  SELECT f.business_id, f.as_of, f.method, t.kind, max(t.desc_varies) AS desc_varies, sum(t.amount) AS amt
  FROM fa f JOIN transactions t ON t.business_id = f.business_id AND t.date > f.as_of AND t.date <= f.as_of + 30 AND t.is_dup_import = 0
  GROUP BY f.business_id, f.as_of, f.method, t.kind),
gap AS (
  SELECT coalesce(p.business_id, a.business_id) AS business_id, coalesce(p.as_of, a.as_of) AS as_of,
    coalesce(p.method, a.method) AS method, coalesce(p.kind, a.kind) AS kind, coalesce(a.desc_varies, 0) AS desc_varies,
    coalesce(a.amt, 0) - coalesce(p.amt, 0) AS too_gloomy
  FROM pred p FULL OUTER JOIN act a ON a.business_id = p.business_id AND a.as_of = p.as_of AND a.method = p.method AND a.kind = p.kind),
top AS (
  SELECT * FROM (SELECT *, row_number() OVER (PARTITION BY business_id, as_of, method ORDER BY too_gloomy DESC, kind) AS rn FROM gap)
  WHERE rn = 1)
SELECT business_id, as_of, method, kind, round(too_gloomy) AS too_gloomy,
  CASE WHEN kind IN ('card_sales', 'payroll', 'supplier') AND desc_varies = 1 THEN 'Payee not recognized: the bank description changes each time'
       WHEN kind = 'invoice' THEN 'A customer paid sooner than the forecast expected'
       WHEN kind IN ('owner_topup', 'owner_sweep') THEN 'The owner moved money in, or skipped a sweep'
       WHEN kind = 'card_sales' THEN 'Card sales came in above normal'
       ELSE 'A regular bill a little off on amount or date' END AS cause
FROM top;

-- 5. The scorecard: one row per method
CREATE OR REPLACE TABLE scorecard AS
WITH ev_sum AS (
  SELECT method,
    count(*) FILTER (WHERE event = 'overdraft') AS overdrafts,
    count(*) FILTER (WHERE event = 'overdraft' AND caught_early) AS overdrafts_caught,
    count(*) FILTER (WHERE event = 'buffer_dip') AS dips,
    count(*) FILTER (WHERE event = 'buffer_dip' AND caught_early) AS dips_caught
  FROM event_results GROUP BY method),
rs AS (
  SELECT method, count(*) AS runs,
    count(*) FILTER (WHERE blocked) AS blocked_runs,
    count(*) FILTER (WHERE NOT blocked AND pred_first_below IS NOT NULL) AS warnings,
    count(*) FILTER (WHERE NOT blocked AND pred_first_below IS NOT NULL AND act_first_below IS NULL) AS false_alarms,
    count(*) FILTER (WHERE NOT blocked AND pred_low IS NOT NULL) AS graded_runs,
    count(*) FILTER (WHERE NOT blocked AND abs(pred_low - act_low) <= 0.5 * buffer) AS accurate_runs,
    median(abs(pred_low - act_low)) FILTER (WHERE NOT blocked AND pred_low IS NOT NULL) AS median_low_error
  FROM run_summary GROUP BY method),
months AS (SELECT count(*) * (DATE '2026-10-12' - DATE '2026-04-14' + 1) / 30.44 AS business_months FROM businesses)
SELECT rs.method,
  e.overdrafts,
  e.overdrafts_caught,
  e.overdrafts - e.overdrafts_caught AS surprise_overdrafts,
  round(100 * CAST(e.overdrafts - e.overdrafts_caught AS DOUBLE) / months.business_months, 1) AS surprise_overdrafts_per_100_bm,
  round(100 * CAST(e.overdrafts_caught AS DOUBLE) / e.overdrafts, 1) AS overdrafts_caught_pct,
  e.dips,
  e.dips_caught,
  round(100 * CAST(e.dips_caught AS DOUBLE) / e.dips, 1) AS dips_caught_pct,
  rs.warnings,
  rs.false_alarms,
  round(100 * CAST(rs.false_alarms AS DOUBLE) / nullif(rs.warnings, 0), 1) AS false_alarm_pct,
  rs.runs,
  rs.blocked_runs,
  round(100 * CAST(rs.blocked_runs AS DOUBLE) / rs.runs, 1) AS blocked_pct,
  round(100 * CAST(rs.accurate_runs AS DOUBLE) / nullif(rs.graded_runs, 0), 1) AS low_point_accuracy_pct,
  round(rs.median_low_error) AS median_low_error,
  round(rs.warnings / months.business_months, 2) AS warnings_per_business_month,
  round(months.business_months, 1) AS business_months
FROM rs JOIN ev_sum e USING (method), months
ORDER BY CASE rs.method WHEN 'status_quo' THEN 0 WHEN 'v1' THEN 1 WHEN 'v2' THEN 2 ELSE 3 END;
