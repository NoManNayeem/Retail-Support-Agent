"""Kill the running service in the middle of real refunds and compare our records with the provider's own list.

  uv run python scripts/crash_drill.py                    kill our service twice
  uv run python scripts/crash_drill.py --provider-too     also restart the provider, which wipes its memory
Uses docker compose and the unmodified mock_payments.py. Refund requests are inserted directly, so no model key is needed.
"""
import argparse
import subprocess
import time
from collections import Counter
from pathlib import Path

import httpx
import psycopg
from psycopg.rows import dict_row

ap = argparse.ArgumentParser()
ap.add_argument("--provider-too", action="store_true")
ap.add_argument("--project")
a = ap.parse_args()
DC = ["docker", "compose", *(["-p", a.project] if a.project else []), *(["-f", "docker-compose.yml", "-f", "docker-compose.demo.yml"] if a.project == "demo" else [])]
base = 100 if a.project == "demo" else 0  # the demo stack listens 100 ports higher
APP, PAY, AUTH = f"http://localhost:{8000 + base}", f"http://localhost:{9000 + base}", ("ops", "ops-local")
db = psycopg.connect(f"postgresql://owner:owner@localhost:{5433 + base}/support", autocommit=True, row_factory=dict_row)
log, t0 = [], time.monotonic()


def say(x):
    log.append(f"{time.monotonic() - t0:5.1f} s  {x}")
    print(log[-1], flush=True)


def dc(*args):
    subprocess.run([*DC, *args], check=True, capture_output=True)


def states():
    return Counter(r["state"] for r in db.execute("SELECT state FROM refund_cases WHERE event_id LIKE %s", (run + "%",)))


def provider():
    return httpx.get(PAY + "/refunds", timeout=10).json()["refunds"]


run = f"drill-{int(time.time())}"
orders = db.execute("""SELECT * FROM orders o WHERE status='delivered' AND total_bdt>2000 AND payment<>'COD'
    AND NOT EXISTS (SELECT 1 FROM refund_cases r WHERE r.tenant=o.tenant AND r.order_id=o.order_id) ORDER BY order_id LIMIT 10""").fetchall()
if len(orders) < 10:
    raise SystemExit(f"Only {len(orders)} orders can still be refunded; the drill needs 10. Start from a fresh database (docker compose down -v).")
ids = []
for o in orders:
    ev = f"{run}-{o['tenant']}-{o['order_id']}"
    db.execute("INSERT INTO events (tenant,event_id,phone,seq,sent_at,payload_hash,text,state) VALUES (%s,%s,%s,1,now(),'drill','(crash drill)','done')", (o["tenant"], ev, o["phone"]))
    ids.append(db.execute("""INSERT INTO refund_cases (tenant,order_id,phone,amount_bdt,reason,state,policy_version,event_id,idem_key,why)
        VALUES (%s,%s,%s,%s,'damaged','pending_approval',1,%s,%s,'{crash drill}') RETURNING id""", (o["tenant"], o["order_id"], o["phone"], o["total_bdt"], ev, f"refund:{o['tenant']}:{o['order_id']}")).fetchone()["id"])
for i in ids:
    httpx.post(f"{APP}/api/approvals/{i}", json={"action": "approve"}, auth=AUTH, timeout=20).raise_for_status()
say(f"{len(ids)} refunds approved")

paid_before_wipe = []
for n in (1, 2):
    end = time.monotonic() + 20
    while not states()["sending"] and time.monotonic() < end:
        time.sleep(0.02)
    dc("kill", "-s", "SIGKILL", "app")
    say(f"kill -9 number {n}: {dict(states())}")
    if a.provider_too and n == 1:
        paid_before_wipe = provider()
        dc("restart", "-t", "0", "payments")
        say(f"provider restarted: it had {len(paid_before_wipe)} refunds and now remembers none")
    dc("up", "-d", "--wait")
    say("service started again")
end = time.monotonic() + 100
while (s := states())["sending"] + s["approved"] and time.monotonic() < end:
    time.sleep(0.5)
say(f"settled: {dict(states())}")

keys = {(o["tenant"], o["order_id"]) for o in orders}
moved = Counter((r["tenant"], r["order_id"]) for r in paid_before_wipe + provider() if (r["tenant"], r["order_id"]) in keys)
ours = {(r["tenant"], r["order_id"]): r["state"] for r in db.execute("SELECT tenant, order_id, state FROM refund_cases WHERE event_id LIKE %s", (run + "%",))}
checks = {"no order was refunded twice": all(v == 1 for v in moved.values()),
          "everything we call paid was paid": all(moved[k] == 1 for k, v in ours.items() if v == "paid"),
          "everything that was paid is marked paid, or flagged for a person": all(ours[k] in ("paid", "needs_human") for k in moved),
          "nothing is left unfinished": all(v in ("paid", "needs_human") for v in ours.values())}
name = "crash-drill-provider-too" if a.provider_too else "crash-drill"
text = "\n".join([f"# Crash drill{': service and provider both killed' if a.provider_too else ''}", "", "Written by `scripts/crash_drill.py`, against the unmodified `mock_payments.py`.", "", "```", *log, "```", "",
                  f"Our records: {dict(Counter(ours.values()))}. The provider paid {len(moved)} orders.", "", *[f"- {'PASS' if v else 'FAIL'}: {k}" for k, v in checks.items()], ""])
Path(__file__).resolve().parent.parent.joinpath("reports", name + ".md").write_text(text)
print(text[text.index("Our records"):])
raise SystemExit(0 if all(checks.values()) else 1)
