"""Load test: 50 different messages at once, each also sent twice, while two approvers click the same refunds.

  python -m load.run --base http://localhost:8000 --user ops:ops-local --user rina:rina-local
Uses invented phone numbers' real sample orders, and checks the results, not just the speed.
"""
import argparse
import asyncio
import json
import time
import uuid
from collections import Counter
from pathlib import Path

import httpx

from ingest.clean import clean
from ingest.load import CSV


async def main(a):
    run = uuid.uuid4().hex[:6]
    orders = [o for o in clean(CSV.read_text())[0] if o.status and o.total_bdt]
    seen, picks = set(), []
    for o in orders:  # 50 different customers, so ordering waits do not hide in the numbers
        if (o.tenant, o.phone) not in seen:
            seen.add((o.tenant, o.phone))
            picks.append(o)
    texts = ["{id} er status ki?", "Where is my order {id}?", "আমার {id} অর্ডারটা কোথায়?", "Please connect me to a human about {id}", "{id} status?"]
    at = "2026-12-21T10:00:00+06:00"
    events = [{"event_id": f"load-{run}-{i}", "tenant": o.tenant, "from": o.phone, "seq": 1, "sent_at": at, "text": texts[i % 5].format(id=o.order_id)} for i, o in enumerate(picks[:50])]
    limits = httpx.Limits(max_connections=200)
    async with httpx.AsyncClient(base_url=a.base, timeout=90, limits=limits) as c:
        async def send(e):
            t = time.monotonic()
            try:
                r = await c.post("/webhook", json=e)
                return e["event_id"], r.status_code, r.json(), int((time.monotonic() - t) * 1000)
            except httpx.HTTPError as x:
                return e["event_id"], type(x).__name__, {}, int((time.monotonic() - t) * 1000)

        # Refunds for the approvers to fight over: delivered monitors reported dead on arrival. Not part of the timing.
        doa = [o for o in orders if o.item == "27-inch monitor" and o.status == "delivered"][:5]
        await asyncio.gather(*[send({"event_id": f"load-{run}-doa-{i}", "tenant": o.tenant, "from": o.phone, "seq": 1, "sent_at": at,
                                     "text": f"My monitor {o.order_id} never turned on, I want a refund"}) for i, o in enumerate(doa)])

        async def click(user, case):
            r = await c.post(f"/api/approvals/{case}", json={"action": "approve", "note": "load test"}, auth=tuple(user.split(":")))
            return case, r.status_code

        async def approvals():
            q = (await c.get("/api/approvals", auth=tuple(a.user[0].split(":")))).json()["pending"][:5]
            return await asyncio.gather(*[click(u, x["id"]) for x in q for u in a.user for _ in range(2)])

        t = time.monotonic()
        *got, clicks = await asyncio.gather(*[send(e) for e in events for _ in range(2)], approvals())
        wall = time.monotonic() - t
        after = (await c.get("/api/approvals", auth=tuple(a.user[0].split(":")))).json()
    ms = sorted(g[3] for g in got)
    first = Counter(g[0] for g in got if g[1] == 200 and not g[2]["duplicate"])
    replies = {}
    for g in got:
        replies.setdefault(g[0], set()).add(g[2].get("reply"))
    wins = Counter(x for x, code in clicks if code == 200)
    ok = {"every request answered 200": all(g[1] == 200 for g in got), "each message acted on exactly once": len(first) == 50 and set(first.values()) == {1},
          "both copies got the same reply": all(len(v) == 1 for v in replies.values()),
          "each refund approved exactly once": bool(clicks) and all(v == 1 for v in wins.values()) and len(wins) == len({x for x, _ in clicks})}
    lines = [f"# Load test: {a.label}", "", "50 different messages, each sent twice at the same moment (100 requests), while two approvers each double-click the same refunds.", "",
             "| Measure | Result |", "|---|---|", f"| Requests | {len(got)} in {wall:.1f} s |", f"| Status codes | {dict(Counter(str(g[1]) for g in got))} |",
             f"| Time per request | p50 {ms[len(ms) // 2]} ms, p95 {ms[int(len(ms) * .95)]} ms, slowest {ms[-1]} ms |", f"| Read by | {dict(Counter(g[2].get('read_by') for g in got if g[1] == 200))} |",
             f"| Approval clicks | {len(clicks)} on {len({x for x, _ in clicks})} refunds: {dict(Counter(code for _, code in clicks))} |",
             f"| Refunds needing a check afterwards | {len(after['stuck'])} |", "", "## Checks", *[f"- {'PASS' if v else 'FAIL'}: {k}" for k, v in ok.items()], ""]
    Path(f"reports/load-{a.label}.md").write_text("\n".join(lines))
    print("\n".join(lines), json.dumps({"run": run}))
    raise SystemExit(0 if all(ok.values()) else 1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://localhost:8000")
    p.add_argument("--user", action="append", required=True)
    p.add_argument("--label", default="local")
    asyncio.run(main(p.parse_args()))
