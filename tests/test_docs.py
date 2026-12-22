"""The numbers in the write-ups must be the numbers the code produces."""
import json
import os

import run_backtest as rb

ROOT = rb.ROOT
RES = json.load(open(os.path.join(ROOT, "metrics", "results.json")))
S = {r["method"]: r for r in RES["scorecard"]}
README = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
ROADMAP = open(os.path.join(ROOT, "ROADMAP.md"), encoding="utf-8").read()
METRICS = open(os.path.join(ROOT, "METRICS.md"), encoding="utf-8").read()
CHANGELOG = open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8").read()
v1, v2, sq, v3 = S["v1"], S["v2"], S["status_quo"], S["v3_trial"]


def test_headline_before_and_after():
    for doc in (README, CHANGELOG):
        assert f"{v1['false_alarm_pct']}% to {v2['false_alarm_pct']}%" in doc
        assert f"{v1['surprise_overdrafts_per_100_bm']} to {v2['surprise_overdrafts_per_100_bm']}" in doc


def test_readme_results_table():
    for m in (sq, v1, v2):
        assert f"| {m['surprise_overdrafts_per_100_bm']} |" in README or f"| **{m['surprise_overdrafts_per_100_bm']}** |" in README
        assert f"{m['false_alarm_pct']}%" in README
    assert f"{round(v2['overdrafts_caught_pct'])}%" in README and f"{round(sq['overdrafts_caught_pct'])}%" in README
    assert f"{round(100 - v2['false_alarm_pct'])}% of its warnings are right" in README


def test_gap_to_today_is_stated_correctly():
    # same 80 businesses and window for every method, so compare the counts (the rates are rounded)
    cut2 = round(100 * (1 - v2["surprise_overdrafts"] / sq["surprise_overdrafts"]))
    cut1 = round(100 * (1 - v1["surprise_overdrafts"] / sq["surprise_overdrafts"]))
    assert f"{cut2}% below today's method" in README and f"✗ {cut2}% below" in METRICS and f"✗ {cut1}% below" in METRICS


def test_roadmap_numbers():
    assert f"{v1['warnings']} warnings over 26 weeks, and {v1['false_alarms']} of them" in ROADMAP
    assert f"| {v1['low_point_accuracy_pct']}% | {v2['low_point_accuracy_pct']}% |" in ROADMAP
    assert f"from {v2['surprise_overdrafts_per_100_bm']} to {v3['surprise_overdrafts_per_100_bm']}" in ROADMAP
    assert f"wrong warnings go to {v3['false_alarm_pct']}%" in ROADMAP
    misses = {(r["method"], r["cause"]): r["misses"] for r in RES["miss_causes"]}
    late = misses[("v2", "A customer paid later than usual")]
    assert f"| {late} |" in ROADMAP and f"({late} misses)" in METRICS


def test_no_placeholders_or_names_we_never_use():
    for doc in (README, ROADMAP, METRICS, CHANGELOG):
        assert "[guru-username]" not in doc
        for word in ("TELUS", "Dell ", "seamless", "leverage", "robust", "cutting-edge", "comprehensive"):
            assert word.lower() not in doc.lower(), word
