"""The backtest: reproducible data, reproducible numbers, and rules that never peek at the answer key."""
import hashlib
import json
import os
import re
import subprocess
import sys

import pytest

import run_backtest as rb

ROOT = rb.ROOT


@pytest.fixture(scope="module")
def con():
    return rb.run()


def test_sample_data_is_reproducible(tmp_path):
    env = dict(os.environ, PAYROLL_CHECK_DATA_OUT=str(tmp_path))
    subprocess.run([sys.executable, os.path.join(ROOT, "backtest", "make_sample_data.py")], env=env, check=True, capture_output=True)
    for f in ("businesses.csv", "transactions.csv", "invoices.csv"):
        a = hashlib.sha256(open(tmp_path / f, "rb").read()).hexdigest()
        b = hashlib.sha256(open(os.path.join(ROOT, "backtest", "data", f), "rb").read()).hexdigest()
        assert a == b, f"{f} differs from a fresh run of the generator"


def test_results_file_matches_a_fresh_run(con):
    fresh = rb.collect(con)
    saved = json.load(open(os.path.join(ROOT, "metrics", "results.json")))
    assert fresh == saved, "metrics/results.json is stale: run python3 backtest/run_backtest.py"


def test_rules_never_read_the_answer_key():
    """kind, series and desc_varies are labels for the miss analysis. The forecast must not use them."""
    sql = open(os.path.join(ROOT, "backtest", "backtest.sql")).read()
    assert "desc_varies" not in sql and "series" not in sql
    for line in sql.splitlines():
        code = line.split("--")[0]
        if "kind" in code:
            # allowed: carrying the label along, and the status-quo baseline's pay calendar
            assert ("kind_label" in code and "WHERE" not in code and "HAVING" not in code and " ON " not in code) \
                or "t.kind = 'payroll'" in code, line


def test_scale(con):
    n = con.execute("SELECT count(*) FROM businesses").fetchone()[0]
    runs = con.execute("SELECT count(*) FROM runs WHERE rules = 'v2'").fetchone()[0]
    assert n == 80 and runs == 80 * 26


def test_every_event_has_exactly_one_graded_run(con):
    bad = con.execute("""SELECT count(*) FROM (SELECT business_id, event, event_day, method, count(*) n
                         FROM event_results GROUP BY ALL HAVING n <> 1)""").fetchone()[0]
    missing = con.execute("""SELECT (SELECT count(*) FROM events) * 4 - (SELECT count(*) FROM event_results)""").fetchone()[0]
    assert bad == 0 and missing == 0


def test_blocked_runs_give_no_warning_credit(con):
    n = con.execute("SELECT count(*) FROM event_results WHERE blocked AND caught_early").fetchone()[0]
    assert n == 0


def test_status_quo_is_never_blocked(con):
    assert con.execute("SELECT count(*) FROM run_summary WHERE method = 'status_quo' AND blocked").fetchone()[0] == 0


def test_overdrafts_are_real(con):
    """Every overdraft event is a day the real balance went from >= 0 to < 0."""
    bad = con.execute("SELECT count(*) FROM events WHERE event = 'overdraft' AND balance >= 0").fetchone()[0]
    assert bad == 0


def test_v1_and_v2_see_the_same_feed_and_checks(con):
    """The only difference between versions is how payees are grouped, so data checks must agree."""
    diff = con.execute("""SELECT count(*) FROM checks a JOIN checks b USING (business_id, as_of)
                          WHERE a.rules = 'v1' AND b.rules = 'v2' AND a.blocked <> b.blocked""").fetchone()[0]
    assert diff == 0


def score(con, method):
    cur = con.execute("SELECT * FROM scorecard WHERE method = ?", [method])
    cols = [c[0] for c in cur.description]
    return dict(zip(cols, cur.fetchone()))


def test_v2_is_the_built_improvement(con):
    v1, v2 = score(con, "v1"), score(con, "v2")
    assert v2["surprise_overdrafts_per_100_bm"] < v1["surprise_overdrafts_per_100_bm"]
    assert v2["false_alarm_pct"] < v1["false_alarm_pct"] / 2
    assert v2["low_point_accuracy_pct"] > v1["low_point_accuracy_pct"]
    assert v2["blocked_pct"] == v1["blocked_pct"]


def test_v2_fixes_the_top_v1_miss_cause(con):
    rows = con.execute("""SELECT method, count(*) FROM miss_causes WHERE cause LIKE 'Payee not recognized%' GROUP BY method""").fetchall()
    d = dict(rows)
    assert d.get("v1", 0) >= 30 and d.get("v2", 0) <= 2


def test_generated_tables_in_metrics_md_are_current():
    doc = open(os.path.join(ROOT, "METRICS.md")).read()
    for name in ("scorecard", "misses", "false-alarms"):
        assert f"<!-- generated:{name} -->" in doc
    res = json.load(open(os.path.join(ROOT, "metrics", "results.json")))
    v2 = [r for r in res["scorecard"] if r["method"] == "v2"][0]
    block = re.search(r"<!-- generated:scorecard -->(.*?)<!-- /generated:scorecard -->", doc, re.S).group(1)
    assert f"| {v2['surprise_overdrafts_per_100_bm']} |" in block
