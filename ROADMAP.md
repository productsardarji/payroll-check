# Roadmap: what v1 taught, what v2 changed, what's next

All numbers come from the backtest on 80 sample businesses ([METRICS.md](METRICS.md)). Sample data, so read them as a comparison between rules versions, not a forecast of real results.

## What v1 taught

1. **Almost half of v1's warnings were wrong.** 496 warnings over 26 weeks, and 221 of them went to owners whose balance never went under their buffer (44.6%, against a 20% guardrail the original PRD set). An owner who's wrong-footed every other week stops reading.
2. **One cause explained most of it.** Reading the misses one by one, then counting them by cause: 181 of v1's wrong warnings and 42 of its missed buffer dips came from the same thing. Banks add a reference number to many debits and payouts ("GUSTO PAYROLL 482913", then "GUSTO PAYROLL 517204" two weeks later). v1 grouped payments by the exact description, so it never saw those as regular. Missing payroll made it too rosy. Missing card payouts made it too gloomy.
3. **The accuracy target was badly defined.** "Low point within ±10%" breaks when the true low is near $0. It now compares the error with the owner's own buffer ([METRICS.md](METRICS.md#2-the-metrics)).
4. **The baseline needed to be real.** A careful owner who subtracts next payroll from the balance every week catches 54% of buffer dips. That's more than v1 (46%), at the cost of 43% wrong warnings. Beating today's method means beating it on both.
5. **The demo itself moved with the calendar.** Its sample data was built from the day you opened it. Opened on Dec 22, 2026, it said "No. You'd run out of cash on Fri, Jan 1" instead of the "Yes, but tight" story, and one of its own evals failed (the suggested move couldn't close a gap that size). Anyone reviewing it got a different demo depending on the day.

## The v2 change, built

**rules_v2: recognize a payee by its bank description with reference numbers removed.** Any word containing a digit is dropped before grouping: "GUSTO PAYROLL 482913" and "GUSTO PAYROLL 517204" both become "gusto payroll". If nothing is left (say, "7-Eleven"), the original description is kept.

- In the backtest: `backtest/backtest.sql`, step 2. It's the only difference between rules_v1 and rules_v2, so the before and after isolate this one change.
- In the demo: `index.html` uses the same expression (a test checks they match). Northside's payroll now arrives as "Gusto payroll 409280" with a new number each run, like a real feed. In Sam's journey, step 3 shows his last two payroll lines and how v2 matches them, with a button to see what v1 would have told him ("You're covered", which was wrong). Under the hood, the **Forecast rules** switch does the same for the whole page.
- In the decision record: `rules_version` now says which rules produced the answer.

**Before and after** (same 80 businesses, same 2,080 checks):

| Metric | rules_v1 | rules_v2 | Change |
|---|---:|---:|---|
| Surprise overdrafts per 100 business-months (main, lower is better) | 5.9 | 5.4 | 28 to 26 overdrafts with no warning |
| Wrong warnings (guardrail, 20% or less) | 44.6% | 20.8% | Less than half |
| Low point within half the buffer | 29.2% | 51.9% | Nearly doubled |
| Buffer dips warned 7+ days ahead | 46.3% | 50.2% | +8 dips |
| Warnings per business per month | 1.04 | 0.77 | Fewer, and more of them right |
| Misses caused by unrecognized payees | 42 | 1 | Cause removed |

**Why this change first, not the bigger one on the main metric.** The other candidate was moving open invoices later for customers who sometimes pay very late (the v3 trial below). On paper it moves the main metric more. But on top of v1 it would have pushed wrong warnings even higher than 45%, and a warning nobody trusts doesn't prevent anything. Trust first, then reach.

**Also fixed:** the demo now lives on a fixed sample day, Wednesday, Nov 25, 2026, so every reviewer sees the same story and the same numbers. Uploaded CSVs still use the real date.

**Where v2 still falls short:** wrong warnings are 20.8%, just over the 20% bar; buffer dips warned 7+ days ahead are 50% against a 70% target; low-point accuracy is 52% against 70%. Good enough for shadow mode, not for owners ([decision rules](METRICS.md#6-decision-rules)).

## Next, ranked by expected impact and effort

Each one is a bet: what we think, what it should move, how we'll know, and what would make us drop it. "Misses in scope" is the most it could fix: the rules_v2 misses in that cause.

| # | Bet | Misses in scope | Effort |
|---|---|---:|---|
| 1 | A "watch" note for customers who sometimes pay very late | 37 | Low to medium |
| 2 | Calendar-aware dates for semi-monthly payroll and fixed-day bills | 15 | Low |
| 3 | Quarterly bills, and planned purchases the owner adds | 30 (12 quarterly + 18 one-off) | Medium |

### 1. A "watch" note for customers who sometimes pay very late

- **Hypothesis:** customers who have paid 15+ days later than their average at least once will do it again. If we tell the owner what happens when they do, more owners get a week's warning.
- **What we already know:** the v3 trial in the backtest (`v3_trial` in `backtest/backtest.sql`) places those customers' invoices at their worst lateness. Surprise overdrafts drop from 5.4 to 4.0 per 100 business-months, and buffer dips warned 7+ days ahead rise from 50% to 60%. But it flips the headline to "tight" too often: wrong warnings go to 27.5%, over the guardrail.
- **So the bet is a design change, not a rule change:** keep the headline on usual lateness, and add a separate dated note, for example: "If Lakeside pays as late as it did in March, you dip below your buffer on Dec 11." The demo's dotted line already shows the hopeful case; this is its opposite.
- **Metric it should move:** overdrafts warned 7+ days ahead, counting watch notes, to 65%+, while headline wrong warnings stay at 20% or less.
- **How we'll know:** add the watch level to the backtest and grade it separately; then shadow mode.
- **Drop it if:** watch notes are wrong more than 40% of the time, or in the pilot owners dismiss most of them without reading.

### 2. Calendar-aware dates

- **Hypothesis:** semi-monthly payroll (15th and last day) and twice-monthly transfers (10th and 25th) drift when projected from the average gap of 15 days, so the forecast dates the dip a few days late.
- **Metric it should move:** "saw a dip, but dated it more than 3 days late" misses (15 in rules_v2) down by half; low point within half the buffer up from 52% to 60%.
- **How we'll know:** backtest, comparing rules_v2 with and without day-of-month projection.
- **Drop it if:** dated-late misses don't fall, or accuracy doesn't move. Then the date error comes from somewhere else (likely invoice timing) and bet 1 covers it.

### 3. Quarterly bills, and purchases the owner tells us about

- **Hypothesis:** bills 80 to 100 days apart can be found once they've been seen twice, and owners know about big purchases before they happen. Neither shows up in 90 days of history.
- **Metric it should move:** misses from quarterly bills (12) and one-off purchases (18) down by half; owners confirm 50%+ of suggested quarterly bills.
- **How we'll know:** backtest for the quarterly rule (needs 12 months of history, so the sample data grows); the pilot for the "add a planned purchase" prompt.
- **Drop it if:** owners don't confirm suggested bills, or the planned-purchase prompt gets used by fewer than 1 in 10 owners who see it.

## After that

The bigger roadmap from the README still holds: shadow mode, then the read-only answer, then reminders on their own, then asks-first money moves, each behind the gates in [METRICS.md](METRICS.md#6-decision-rules). The trust checks and decision record become a shared layer for other Relay agents in Q2 (bet B5), and partner access via MCP comes last (B6).
