"""Python DuckDB standing in for DuckDB-WASM in the offline page test (DuckDB-WASM needs a real browser).
Reads one JSON request per line on stdin and answers one per line on stdout."""
import datetime
import decimal
import json
import os
import sys
import tempfile

import duckdb

TMP = tempfile.mkdtemp(prefix="pc_page_")
db = duckdb.connect()
conns = {}


def conv(v):
    if isinstance(v, (datetime.date, datetime.datetime)):
        return str(v)
    if isinstance(v, decimal.Decimal):
        return float(v)
    return v


for line in sys.stdin:
    m = json.loads(line)
    try:
        if m["op"] == "register":
            with open(os.path.join(TMP, m["name"]), "w", encoding="utf-8") as f:
                f.write(m["text"])
            out = None
        elif m["op"] == "connect":
            cid = len(conns) + 1
            conns[cid] = db.cursor()
            out = cid
        else:
            sql = m["sql"].replace("read_csv('", "read_csv('" + TMP + "/").replace("read_csv_auto('", "read_csv_auto('" + TMP + "/")
            cur = conns[m["conn"]].execute(sql)
            if cur.description:
                cols = [c[0] for c in cur.description]
                out = [{c: conv(v) for c, v in zip(cols, r)} for r in cur.fetchall()]
            else:
                out = []
        print(json.dumps({"id": m["id"], "ok": out}), flush=True)
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"id": m["id"], "err": str(e)}), flush=True)
