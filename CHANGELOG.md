# Changelog

## v2 (December 2026)

Added after Relay's feedback asked for more depth on success metrics and on where the submission would go past its first version.

**Measuring it**
- `backtest/`: replays the cash check every week on 80 sample businesses (Apr to Sep 2026) and grades it against what really happened to the balance. Seeded generator, so the data and the numbers are the same on every run.
- `METRICS.md`: the main metric (overdrafts per 100 business-months), drivers, guardrails, baselines, targets, decision rules by stage, the pilot plan with an honest note on statistical power, and OKRs.
- `metrics/pilot_metrics.sql`: the queries for the pilot, tested on a hand-made fixture.
- Demo: new **Scorecard** under the hood (section 4). Shows the backtest results and can re-run the same SQL in the browser to check them against `metrics/results.json`.

**The v2 change**
- rules_v2 recognizes a payee by its bank description with reference numbers removed. Wrong warnings fell from 44.6% to 20.8%, surprise overdrafts from 5.9 to 5.4 per 100 business-months.
- Demo: Northside's payroll now arrives with a new reference number each run. Sam's journey shows how v2 finds it (step 3) and lets him see what v1 would have said, with a banner and a way back. A **Forecast rules** switch under the hood compares rules_v1 and rules_v2 for the whole page. The decision record now carries `rules_version`.
- Two new in-page evals (13 in total): payroll is found despite reference numbers, and the decision record names the rules version.

**Fixes**
- The demo's sample data was built from the day you opened it, so the story changed with the calendar. On Dec 22, 2026 it said "No. You'd run out of cash" and one of its own evals failed. It now lives on a fixed sample day, Wed, Nov 25, 2026. Uploads still use the real date.
- README: the clone link had a placeholder for the account name.

**Tests**
- `tests/`: pytest for the backtest (reproducible data and results, rules that never read the answer key), the payee rule, the pilot queries and the docs. `tests/page/`: an offline test of the demo page, including a check that the page and the backtest SQL give the same forecast to the cent.

## v1 (November 2026)

The submission to Relay's open call: the demo, the three persona journeys, the trust checks, permission levels for the assistant, the decision record, 11 in-page evals and the design write-up.
