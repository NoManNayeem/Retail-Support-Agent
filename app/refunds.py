"""Pays approved refunds through an unreliable provider, at most once per order.

Before asking for money we commit `unresolved_since`. Only a definite answer clears it. While it is set
(timeout, dropped connection, crash) we never pay again until we know what happened:

  provider lists the refund                      -> paid
  not listed, and it still lists a refund paid
  BEFORE our unclear attempt                     -> its memory is intact, so ours never arrived: retry, same key
  not listed, and no such witness                -> it may have forgotten: a person decides

The witness must be older than the attempt. The mock keeps refunds and keys in memory, so a refund made
after a restart would prove nothing.
"""
import asyncio
import logging
import random
import uuid

import httpx
from psycopg.types.json import Jsonb

from app import db
from app.config import settings
from app.db import one
from app.replies import say

log = logging.getLogger("refunds")


class Unknown(Exception):
    """We do not know whether the provider acted."""


class RefundWorker:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(base_url=settings.payments_url)
        self.wake = asyncio.Event()

    async def run(self):
        """Polls only while work is waiting, so an idle database can sleep. A slow sweep covers anything missed."""
        while True:
            try:
                while await self.step():
                    pass
                async with db.worker() as c:
                    r = await one(c, """SELECT extract(epoch FROM min(greatest(next_attempt_at, coalesce(lease_until, next_attempt_at))) - now())::float8 AS s
                        FROM refund_cases JOIN tenants t ON t.id=tenant WHERE state IN ('approved','sending') AND (t.switches->>'payouts')::boolean""")
                delay = 240.0 if r["s"] is None else min(max(r["s"], 0.2), 240)
            except Exception:
                log.exception("refund worker error")
                delay = 5.0
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), delay)
            except TimeoutError:
                pass

    async def step(self) -> bool:
        """Claim one due refund and move it forward. Returns False when nothing is due."""
        token = uuid.uuid4()
        async with db.worker() as c:
            case = await one(c, """UPDATE refund_cases SET state='sending', lease_token=%s, lease_until=now()+make_interval(secs=>%s), updated_at=now()
                WHERE id = (SELECT r.id FROM refund_cases r JOIN tenants t ON t.id=r.tenant
                            WHERE r.state IN ('approved','sending') AND r.next_attempt_at<=now() AND (r.lease_until IS NULL OR r.lease_until<now())
                              AND (t.switches->>'payouts')::boolean
                            ORDER BY r.next_attempt_at LIMIT 1 FOR UPDATE OF r SKIP LOCKED) RETURNING *""", token, settings.refund_lease_s)
        if not case:
            return False
        try:
            await self._advance(case, token)
        except (Unknown, httpx.HTTPError, ValueError, KeyError) as e:
            await self._later(case, token, "unclear", f"{type(e).__name__}: {e}"[:200])
        return True

    async def _advance(self, case, token):
        found = await self._list(tenant=case["tenant"], order_id=case["order_id"])
        if found:
            if len(found) > 1 or found[0]["amount_bdt"] != case["amount_bdt"]:
                return await self._to_human(case, token, f"provider shows {len(found)} refund(s) with amounts {[f['amount_bdt'] for f in found]}")
            return await self._paid(case, token, found[0]["refund_id"], "found at provider before paying")
        if case["unresolved_since"] and not await self._memory_intact(case):
            return await self._to_human(case, token, "an earlier attempt is unclear and the provider cannot prove it kept its records")
        if case["attempts"] >= settings.refund_max_attempts:
            return await self._to_human(case, token, f"gave up after {case['attempts']} attempts")

        async with db.worker() as c:  # write the intention down BEFORE any money can move
            mark = await c.execute("""UPDATE refund_cases SET unresolved_since=coalesce(unresolved_since, now()), attempts=attempts+1
                WHERE id=%s AND lease_token=%s AND state='sending' AND lease_until > now()+make_interval(secs=>%s)""",
                (case["id"], token, settings.payment_timeout_s))
            if mark.rowcount != 1:
                return  # our lease ran out: another worker owns this now
            await self._note(c, case, "pay", "sent", f"attempt {case['attempts'] + 1}")
        try:
            r = await self.client.post("/refund", headers={"Idempotency-Key": case["idem_key"]}, timeout=settings.payment_timeout_s,
                                       json={"tenant": case["tenant"], "order_id": case["order_id"], "amount_bdt": case["amount_bdt"]})
            body = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise Unknown(type(e).__name__) from e
        if r.status_code == 200 and body.get("refund_id") and body.get("amount_bdt") == case["amount_bdt"]:
            return await self._paid(case, token, body["refund_id"], "provider confirmed")
        # Only the provider's own words count as "nothing happened". A gateway's 500 or 502 does not.
        if (r.status_code, body.get("error")) in ((429, "slow down"), (500, "failed, nothing refunded")):
            return await self._later(case, token, "declined", f"{r.status_code} {body['error']}", clear=case["unresolved_since"] is None)
        if r.status_code in (400, 409):
            return await self._to_human(case, token, f"provider refused: {r.status_code} {body.get('error')}")
        raise Unknown(f"unexpected answer {r.status_code}")

    async def _list(self, **q) -> list[dict]:
        r = await self.client.get("/refunds", params=q, timeout=settings.payment_timeout_s)
        r.raise_for_status()
        return r.json()["refunds"]

    async def _memory_intact(self, case) -> bool:
        async with db.worker() as c:
            w = await one(c, "SELECT tenant, order_id FROM refund_cases WHERE state='paid' AND paid_at < %s ORDER BY paid_at DESC LIMIT 1", case["unresolved_since"])
        return bool(w and await self._list(tenant=w["tenant"], order_id=w["order_id"]))

    async def _note(self, c, case, step, outcome, detail):
        await c.execute("INSERT INTO refund_attempts (case_id,tenant,step,outcome,detail) VALUES (%s,%s,%s,%s,%s)", (case["id"], case["tenant"], step, outcome, detail))

    async def _close(self, case, token, sets, args, outcome, detail, code=None):
        async with db.worker() as c:
            done = await c.execute(f"UPDATE refund_cases SET {sets}, lease_token=NULL, lease_until=NULL, updated_at=now() WHERE id=%s AND lease_token=%s AND state='sending'",
                                   (*args, case["id"], token))
            if done.rowcount != 1:
                return
            await self._note(c, case, "result", outcome, detail)
            if code:
                await c.execute("""INSERT INTO audit_log (tenant,phone,event_id,order_id,case_id,actor_type,actor,action,policy_version,inputs,outcome)
                    VALUES (%s,%s,%s,%s,%s,'system','refund-worker',%s,%s,%s,%s)""", (case["tenant"], case["phone"], case["event_id"], case["order_id"], case["id"],
                    f"refund:{outcome}", case["policy_version"], Jsonb({"amount_bdt": case["amount_bdt"], "key": case["idem_key"], "attempts": case["attempts"]}), Jsonb({"detail": detail})))
                await c.execute("INSERT INTO notifications (tenant,phone,dedupe,text) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                    (case["tenant"], case["phone"], f"{case['id']}:{code}", say(code, case["language"], order_id=case["order_id"], amount=f"{case['amount_bdt']:,}")))

    async def _paid(self, case, token, refund_id, detail):
        await self._close(case, token, "state='paid', paid_at=now(), unresolved_since=NULL, last_error=NULL, provider_refund_id=%s", (refund_id,), "paid", detail, "refund_paid")

    async def _to_human(self, case, token, why):
        await self._close(case, token, "state='needs_human', last_error=%s", (why,), "needs_human", why, "refund_delayed")

    async def _later(self, case, token, outcome, detail, clear=False):
        async with db.worker() as c:
            n = (await one(c, "SELECT count(*) AS n FROM refund_attempts WHERE case_id=%s AND step='result' AND at > now()-interval '1 hour'", case["id"]))["n"]
        wait = min(settings.refund_backoff_s * 2 ** min(n, 6), 60) * random.uniform(0.7, 1.3)
        await self._close(case, token, "next_attempt_at=now()+make_interval(secs=>%s), last_error=%s" + (", unresolved_since=NULL" if clear else ""),
                          (wait, detail), outcome, detail)
