# Success metrics

How we decide whether Payroll Check works, what "good enough" means at each stage, and what the numbers say today.

Every number on this page comes from code in this repo. `python3 backtest/run_backtest.py` produces them, the Scorecard in the demo (Under the hood, section 4) re-runs the same SQL in your browser, and `tests/` fails if any of them drift. The data is sample data: 80 invented businesses. Targets marked **(proposed)** are ours, not Relay's.

---

## 1. Who it's for and the job

**User:** the owner of a small service business with staff on payroll and commercial clients who pay on invoice terms. In the demo that's Sam, who runs an 8-person plumbing company.

**The job they hire it for:** "Tell me early enough to do something if I'm going to come up short, and tell me what to do."

"Early enough" matters more than "accurate". A warning on Thursday about Friday's payroll is too late to chase a client or move money. So every metric below asks one question: **did the owner hear about it with a week to act?**

## 2. The metrics

| Role | Metric | Leading or lagging | Where it's measured | Target |
|---|---|---|---|---|
| **Main outcome** | **Overdrafts per 100 business-months** | Lagging | Pilot: treatment vs control | 30% fewer than control (proposed) |
| Main outcome, offline stand-in | Surprise overdrafts per 100 business-months: overdrafts with no warning 7+ days before | Lagging | Backtest | 25% fewer than today's method (proposed) |
| Driver | Overdrafts and buffer dips warned 7+ days ahead | Leading | Backtest, then shadow mode | 70% of buffer dips (proposed) |
| Driver | Low point within half the owner's buffer | Leading | Backtest, then shadow mode | 70% of checks (proposed) |
| Driver | Warnings acted on within 3 days | Leading | Pilot | 40% (from the original bet B1) |
| Guardrail | Warnings that were wrong (said "tight", balance stayed above the buffer) | Leading | Backtest; pilot counts only warnings nobody acted on | 20% or less (from the original PRD) |
| Guardrail | Checks blocked by a data check | Leading | Backtest and pilot | 15% or less (from the original PRD) |
| Guardrail | Undo rate on things the assistant did on its own | Leading | Pilot | Under 10% (original PRD) |
| Guardrail | Complaints about reminders from the owner's clients | Lagging | Pilot | 0 (proposed) |
| Counter-metric | Warnings per business per month | Leading | Backtest and pilot | Stays at or under 1 (proposed) |

**Why overdrafts and not something easier to count.** Answers shown, alerts sent and reminders scheduled are outputs. They go up whether or not anything gets better. An overdraft is the thing the owner actually feels: a bounced payment, a fee, a scramble to move money or draw on a credit line. If the cash check works, there are fewer of them.

**Why the stand-in.** Offline we can't know whether an owner would have acted on a warning. So the backtest counts overdrafts the owner had **no chance** to prevent: no warning at least 7 days before. Those are the ones the product exists to remove. The pilot then measures the result itself, against a control group.

**Why the guardrails.** The cheapest way to catch every shortfall is to warn every week. That's useless: owners learn to ignore it, and the action rate (and with it the main metric) falls. So the main metric only counts if wrong warnings stay at or under 20% and the data checks don't block too many businesses. The counter-metric, warnings per business per month, stops us "winning" by adding noise.

**Why the accuracy metric changed.** The first version of this repo set "low point within ±10% for 8 in 10 businesses" (bet B2). On real-looking data that measure breaks: when the true low point is $500, a forecast of $1,000 is "100% off" even though it gives the owner the same answer. Only 31% of rules_v2's checks are within ±10%, for that reason. The new measure compares the error to the owner's own buffer: an error smaller than half the buffer doesn't turn "you're fine" into "you're overdrawn".

### Baseline: what owners do today

Relay's CEO says most owners decide by looking at their bank balance. Looking at the balance alone never warns anyone a week ahead, so that's not a fair comparison. The backtest uses a stronger baseline instead: **a careful owner who checks every Wednesday, subtracts the next payroll from the balance, and worries if what's left is below their buffer.** They know their own pay calendar and roughly what a pay run costs. That is a best case for today's method; most owners don't do it every week.

## 3. How each metric is measured

| Metric | Data | Query |
|---|---|---|
| Surprise overdrafts (backtest) | Real end-of-day balance from `transactions`; the run the owner would have read 7 to 13 days before | `backtest/metrics.sql`, steps 1, 2 and 5 |
| Warned 7+ days ahead | Same; "warned" means the run was not blocked and said the balance would go under the buffer on or before the real date (or at most 3 days after) | `backtest/metrics.sql`, step 2 |
| Wrong warnings | Runs that said "tight" where the real balance stayed above the buffer for all 30 days | `backtest/metrics.sql`, step 5 |
| Blocked | Runs where any data check failed (feed more than 2 days old, double imports, 10%+ of spending uncategorized) | `backtest/backtest.sql`, step 4 |
| Low point accuracy | Predicted vs real lowest balance over the next 30 days, against half the buffer | `backtest/metrics.sql`, step 5 |
| Overdrafts, treatment vs control (pilot) | `balances` from the ledger, both arms | `metrics/pilot_metrics.sql`: `m_overdrafts` |
| Acted on within 3 days (pilot) | `cash_check_shown` and `action_*` events | `m_acted_on` |
| Wrong warnings (pilot) | Same as the backtest, but only on warnings nobody acted on. If the owner moved money and the dip never came, the warning worked. | `m_false_alarms` |
| Approve and undo rates (pilot) | `action_*` events | `m_actions` |
| Reminder lift (pilot) | Invoices reminded vs a 1-in-5 holdout | `m_reminder_lift` |
| Complaints (pilot) | CX tickets tagged "reminder" | `m_complaints` |

The pilot queries can't run on sample data, so `tests/test_pilot_metrics.py` runs them on a small hand-made fixture with answers worked out by hand. That proves they count what this page says. The fixture numbers aren't results.

## 4. The backtest

What it does: replays the cash check every Tuesday night from Apr 7 to Sep 29, 2026 (26 weeks) on 80 sample businesses, using only what the bank feed showed at that moment, and grades it against what then really happened. That's 2,080 checks per method and 478 business-months of outcomes.

The forecast rules are the same as the demo page. `tests/page/test_page.js` checks that `backtest/backtest.sql` and the page produce the same 30 daily balances, to the cent, on the page's own sample data, for both rules versions.

**What's in the sample data, and the rates we chose** (`backtest/make_sample_data.py`):

| Pattern | Share | Why it's there |
|---|---|---|
| Payroll description carries a new reference number each run ("GUSTO PAYROLL 482913") | 35% of businesses | Common in real bank feeds for ACH debits |
| Supplier or card payout descriptions that change (store numbers, payout codes) | 25% each | Same |
| A bill that comes quarterly | 30% of businesses | Workers' comp, some insurance |
| A customer who sometimes pays 20 to 35 days later than their habit | 25% of customers, 1 in 5 of their invoices | Real collection behaviour |
| Landscaping card sales that rise and fall with the season | 1 in 6 businesses | Seasonality the rules don't model |
| One-off purchases of $2,000 to $9,000 | About one every 3 months | Truck repairs, equipment |
| Bank feed outage of 4 to 9 days | 25% of businesses, once | Tests the freshness check |
| A batch imported twice | 15% of businesses, once | Tests the duplicate check |
| A month where 40% of spending sits uncategorized | 15% of businesses, once | Tests the categorization check |
| Owner tops up the account the day after it goes negative; sweeps extra cash to savings on the 25th | All | What owners actually do |

These rates are assumptions. They decide the absolute numbers. What the backtest is good for is comparing methods on the same data and finding out **why** each one misses.

## 5. Results

<!-- generated:scorecard -->
| Method | Surprise overdrafts per 100 business-months | Overdrafts warned 7+ days ahead | Buffer dips warned 7+ days ahead | Warnings that were wrong | Runs blocked by data checks | Low point within half the buffer | Warnings per business per month |
|---|---:|---:|---:|---:|---:|---:|---:|
| Today: balance minus next payroll | 6.9 | 28 of 61 (45.9%) | 109 of 203 (53.7%) | 209 of 488 (42.8%) | 0.0% | n/a | 1.02 |
| rules_v1 (before) | 5.9 | 33 of 61 (54.1%) | 94 of 203 (46.3%) | 221 of 496 (44.6%) | 7.5% | 29.2% | 1.04 |
| rules_v2 (built) | 5.4 | 35 of 61 (57.4%) | 102 of 203 (50.2%) | 77 of 370 (20.8%) | 7.5% | 51.9% | 0.77 |
| v3 trial (backtest only) | 4.0 | 42 of 61 (68.9%) | 121 of 203 (59.6%) | 138 of 501 (27.5%) | 7.5% | 49.6% | 1.05 |
<!-- /generated:scorecard -->

**What met its target and what didn't**

| Target | rules_v1 | rules_v2 |
|---|---|---|
| Surprise overdrafts 25% below today's method | ✗ 15% below | ✗ 21% below |
| Wrong warnings 20% or less | ✗ 44.6% | ✗ 20.8%, just over |
| Blocked 15% or less | ✓ 7.5% | ✓ 7.5% |
| Buffer dips warned 7+ days ahead: 70% | ✗ 46% | ✗ 50% |
| Low point within half the buffer: 70% | ✗ 29% | ✗ 52% |
| Warnings per business per month: 1 or fewer | ✗ 1.04 | ✓ 0.77 |

**Reading it plainly**

- rules_v1 already caught more overdrafts than today's method, but 45% of its warnings were wrong. An owner who gets a wrong warning almost every other week stops reading them, so v1's 5.9 is better on paper than it would be in real life.
- rules_v2 halved the wrong warnings (44.6% to 20.8%), caught 2 more of the 61 overdrafts (26 came with no warning, against 33 for today's method), and nearly doubled low-point accuracy. It also sends fewer warnings in total (0.77 per business per month, down from 1.04). Fewer warnings, more of them right.
- Today's method, the careful owner, catches more buffer dips than either rules version (54%), because it always assumes the worst about incoming payments. The price is that 43% of its warnings are wrong. The cash check has to beat it on both counts, and on buffer dips it doesn't yet.
- Neither version is ready for owners to see. rules_v2 is good enough to run in shadow mode.

### Why the rules missed

From `miss_causes` in `backtest/metrics.sql`. For each missed buffer dip, the cause is the kind of payment where the forecast was most over-optimistic between the check and the dip. The kinds come from answer-key labels in the sample data that the rules never see.

<!-- generated:misses -->
| Why the buffer dip was missed | rules_v1 | rules_v2 |
|---|---:|---:|
| Payee not recognized: the bank description changes each time | 42 | 1 |
| A customer paid later than usual | 20 | 37 |
| A one-off purchase | 12 | 18 |
| Saw a dip, but dated it more than 3 days late | 10 | 15 |
| A data check blocked advice that week | 9 | 9 |
| A quarterly bill (the rules only look for monthly or more often) | 8 | 12 |
| A regular bill a little off on amount or date | 7 | 7 |
| Card sales came in below normal | 1 | 2 |
<!-- /generated:misses -->

<!-- generated:false-alarms -->
| Why the warning was wrong | rules_v1 | rules_v2 |
|---|---:|---:|
| Payee not recognized: the bank description changes each time | 181 | 12 |
| A regular bill a little off on amount or date | 18 | 28 |
| A customer paid sooner than the forecast expected | 11 | 15 |
| Card sales came in above normal | 9 | 20 |
| The owner moved money in, or skipped a sweep | 2 | 2 |
<!-- /generated:false-alarms -->

One cause explained most of what went wrong in rules_v1: payees whose bank description changes every time. That's the v2 change; see [ROADMAP.md](ROADMAP.md). With it fixed, the biggest remaining cause is customers paying later than usual (37 misses), which is the next bet.

## 6. Decision rules

The bar rises with the risk at each stage. These are the rules we apply, written as thresholds so the call isn't made by feel.

| Stage | Who sees it | Go when | Result today |
|---|---|---|---|
| **A. Shadow mode** on ~50 real beta businesses | Nobody | Backtest: fewer surprise overdrafts than today's method, wrong warnings 25% or less, blocked 15% or less | rules_v1: **no** (44.6% wrong). rules_v2: **go**. v3 trial: **no** (27.5% wrong) |
| **B. Read-only answer** inside Cash Insights | Owners | Shadow mode on real data: surprise overdrafts 25%+ below today's method, wrong warnings 20% or less, blocked 15% or less, low point within half the buffer 70%+ | rules_v2 on the backtest misses 3 of 4. Not yet. |
| **C. Assistant acts on its own** (reminders) | Owners and their clients | Pilot: warnings acted on 40%+, undo under 10%, zero client complaints, reminded invoices paid by the due date 15+ points above the holdout | Needs the pilot |
| **D. Asks-first actions** (moving money) | Owners | Pilot: approve rate 30%+, undo under 10%, zero actions outside the decision record | Needs the pilot |

**Iterate** when the main metric improves but any bar is missed: ship the next rules version into shadow mode and re-run the backtest on every change (the eval release gate in the README).

**Stop and change approach** if, after two more rules versions in shadow mode, surprise overdrafts aren't at least 25% below today's method with wrong warnings at 20% or less. At that point the forecast rules aren't the right tool. The next approach would be to ask the owner to confirm the bills and payments we expect (owner in the loop), or a learned model, judged by the same backtest.

## 7. The pilot (proposed)

90 days with about 100 beta businesses from the target segment, split at random: half see the cash check, half keep today's Cash Insights. Invoice reminders use a 1-in-5 holdout at the invoice level.

| Checkpoint | Look at | Decide |
|---|---|---|
| Day 30 | Acted on within 3 days, wrong warnings (unacted only), blocked, approve and undo rates | Stage C go or no-go |
| Day 60 | Reminder lift vs holdout, client complaints | Keep or switch off "on its own" reminders |
| Day 90 | Overdrafts per 100 business-months, treatment vs control | Read with a confidence interval; see below |

**Power, honestly.** The main metric is rare. Using the backtest's sample rate as a placeholder (about 13 overdrafts per 100 business-months), 50 businesses per arm for 90 days gives about 19 overdrafts in the control group. A 30% drop would be a difference of about 6 events, which is noise. Detecting it with 80% power needs roughly 150 overdrafts per arm, so around 390 businesses per arm for 90 days. So:

- day-30 and day-60 decisions run on the leading metrics, which have plenty of volume;
- the day-90 read of the main metric is a direction, not proof;
- the firm read comes at general availability, from a 10% holdout kept on today's experience.

## 8. OKRs and KPIs

**Objective:** owners stop finding out about cash shortfalls too late.

| Key result | Type | Target (proposed) |
|---|---|---|
| KR1. Overdrafts per 100 business-months vs the holdout | Lagging, main | 30% lower by the end of the first quarter at general availability |
| KR2. Warnings acted on within 3 days | Leading | 40% |
| KR3. Wrong warnings, and checks blocked by data checks | Guardrail | 20% or less, and 15% or less |

**KPIs we'd watch every week:** owners who read a cash check, warnings per business per month, action rate, wrong-warning rate, blocked rate (by check), overdrafts per 100 business-months by segment. Business KPIs from the strategy, tracked monthly: Scale-plan conversion and retention among owners who've had a warning, and "where did my money go?" support tickets.

## 9. Run it

```bash
pip install -r requirements.txt
python3 backtest/run_backtest.py      # prints the tables above, writes metrics/ and refreshes this page
python3 -m pytest -q                  # backtest, payee rule, pilot queries, docs in sync
```
