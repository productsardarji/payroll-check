"""Run the backtest and write the scorecard.

    pip install -r requirements.txt
    python3 backtest/make_sample_data.py   # only if you changed the generator
    python3 backtest/run_backtest.py

Runs backtest/load.sql, backtest.sql and metrics.sql in DuckDB (the same files the
Scorecard on the demo page runs in the browser), then writes:
  metrics/results.json    the numbers, for the page and the tests to compare against
  metrics/scorecard.csv   the scorecard table
  metrics/miss_causes.csv every missed shortfall and its cause
and refreshes the generated tables in METRICS.md.
"""
import csv
import json
import os
import re
import sys
import time

import duckdb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def statements(path):
    sql = open(os.path.join(ROOT, path), encoding="utf-8").read()
    sql = "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--"))
    return [s.strip() for s in sql.split(";") if s.strip()]


def run(con=None):
    con = con or duckdb.connect()
    cwd = os.getcwd()
    os.chdir(ROOT)  # load.sql uses paths relative to the repo root, like the page
    try:
        for f in ("backtest/load.sql", "backtest/backtest.sql", "backtest/metrics.sql"):
            for s in statements(f):
                con.execute(s)
    finally:
        os.chdir(cwd)
    return con


def rows(con, sql):
    cur = con.execute(sql)
    cols = [c[0] for c in cur.description]
    out = []
    for r in cur.fetchall():
        out.append({c: (float(v) if hasattr(v, "is_finite") else (str(v) if hasattr(v, "isoformat") else v)) for c, v in zip(cols, r)})
    return out


def collect(con):
    score = rows(con, "SELECT * FROM scorecard")
    causes = rows(con, """SELECT method, cause, count(*) AS misses FROM miss_causes GROUP BY method, cause ORDER BY method, misses DESC, cause""")
    fa = rows(con, """SELECT method, cause, count(*) AS false_alarms FROM false_alarm_causes GROUP BY method, cause ORDER BY method, false_alarms DESC, cause""")
    by_group = rows(con, """
        SELECT r.method,
          CASE WHEN b.payroll_desc_varies + b.supplier_desc_varies + b.card_desc_varies > 0
               THEN 'some bank descriptions change each time' ELSE 'all bank descriptions stay the same' END AS business_group,
          count(*) AS dips, count(*) FILTER (WHERE r.caught_early) AS caught
        FROM event_results r JOIN businesses b USING (business_id)
        WHERE r.event = 'buffer_dip'
        GROUP BY ALL ORDER BY 2, 1""")
    return {"scorecard": score, "miss_causes": causes, "false_alarm_causes": fa, "dips_caught_by_business_group": by_group}


def md_table(rows_, cols):
    head = "| " + " | ".join(c[1] for c in cols) + " |\n|" + "|".join("---:" if c[2] else "---" for c in cols) + "|\n"
    body = "".join("| " + " | ".join(str(r[c[0]]) for c in cols) + " |\n" for r in rows_)
    return head + body


LABEL = {"status_quo": "Today: balance minus next payroll", "v1": "rules_v1 (before)", "v2": "rules_v2 (built)",
         "v3_trial": "v3 trial (backtest only)"}


def write_outputs(res):
    os.makedirs(os.path.join(ROOT, "metrics"), exist_ok=True)
    with open(os.path.join(ROOT, "metrics", "results.json"), "w") as f:
        json.dump(res, f, indent=2)
        f.write("\n")
    with open(os.path.join(ROOT, "metrics", "scorecard.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(res["scorecard"][0].keys()))
        w.writeheader()
        w.writerows(res["scorecard"])

    sc = [dict(r, method=LABEL[r["method"]]) for r in res["scorecard"]]
    for r in sc:
        r["od"] = f"{r['overdrafts_caught']} of {r['overdrafts']} ({r['overdrafts_caught_pct']}%)"
        r["dip"] = f"{r['dips_caught']} of {r['dips']} ({r['dips_caught_pct']}%)"
        r["fa"] = f"{r['false_alarms']} of {r['warnings']} ({r['false_alarm_pct']}%)"
        r["acc"] = "n/a" if r["low_point_accuracy_pct"] is None else f"{r['low_point_accuracy_pct']}%"
        r["blk"] = f"{r['blocked_pct']}%"
    table = md_table(sc, [("method", "Method", 0), ("surprise_overdrafts_per_100_bm", "Surprise overdrafts per 100 business-months", 1),
                          ("od", "Overdrafts warned 7+ days ahead", 1), ("dip", "Buffer dips warned 7+ days ahead", 1),
                          ("fa", "Warnings that were wrong", 1), ("blk", "Runs blocked by data checks", 1),
                          ("acc", "Low point within half the buffer", 1), ("warnings_per_business_month", "Warnings per business per month", 1)])
    causes = {}
    for r in res["miss_causes"]:
        causes.setdefault(r["cause"], {})[r["method"]] = r["misses"]
    crow = sorted(({"cause": k, "v1": v.get("v1", 0), "v2": v.get("v2", 0)} for k, v in causes.items()), key=lambda r: (-r["v1"], -r["v2"]))
    ctable = md_table(crow, [("cause", "Why the buffer dip was missed", 0), ("v1", "rules_v1", 1), ("v2", "rules_v2", 1)])
    fac = {}
    for r in res["false_alarm_causes"]:
        fac.setdefault(r["cause"], {})[r["method"]] = r["false_alarms"]
    frow = sorted(({"cause": k, "v1": v.get("v1", 0), "v2": v.get("v2", 0)} for k, v in fac.items()), key=lambda r: (-r["v1"], -r["v2"]))
    ftable = md_table(frow, [("cause", "Why the warning was wrong", 0), ("v1", "rules_v1", 1), ("v2", "rules_v2", 1)])

    path = os.path.join(ROOT, "METRICS.md")
    if os.path.exists(path):
        doc = open(path, encoding="utf-8").read()
        for name, t in (("scorecard", table), ("misses", ctable), ("false-alarms", ftable)):
            doc = re.sub(rf"(<!-- generated:{name} -->\n).*?(<!-- /generated:{name} -->)", lambda m: m.group(1) + t + m.group(2), doc, flags=re.S)
        open(path, "w", encoding="utf-8").write(doc)
    return table, ctable, ftable


def main():
    t = time.time()
    con = run()
    res = collect(con)
    table, ctable, ftable = write_outputs(res)
    with open(os.path.join(ROOT, "metrics", "miss_causes.csv"), "w", newline="") as f:
        out = rows(con, "SELECT * FROM miss_causes ORDER BY method, business_id, event_day")
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    print(table)
    print(ctable)
    print(ftable)
    print(f"done in {time.time() - t:.1f} s")


if __name__ == "__main__":
    sys.exit(main())
