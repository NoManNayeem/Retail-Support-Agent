"""The payer against a provider we control: every way an answer can go missing."""
import asyncio

import httpx
import pytest

from app import staff
from app.refunds import RefundWorker

pytestmark = pytest.mark.usefixtures("pool", "clean")
OPS, RINA = (staff.User(n, "p", "approver", ["aurora", "bytekart", "greenleaf"]) for n in ("ops", "rina"))


class Provider:
    """Same contract as mock_payments.py, but failures come from a script."""
    def __init__(self, *script):
        self.script, self.done, self.keys, self.posts = list(script), [], {}, 0

    def forget(self):
        self.done, self.keys = [], {}

    def __call__(self, req: httpx.Request):
        if req.method == "GET":
            q = dict(req.url.params)
            return httpx.Response(200, json={"refunds": [r for r in self.done if all(str(r[k]) == v for k, v in q.items())]})
        self.posts += 1
        import json
        rec, key = json.loads(req.content), req.headers["idempotency-key"]
        step = self.script.pop(0) if self.script else "ok"
        if step == "429":
            return httpx.Response(429, json={"error": "slow down"})
        if step == "500":
            return httpx.Response(500, json={"error": "failed, nothing refunded"})
        if step == "502":
            return httpx.Response(502, text="<html>gateway</html>")
        if step == "502json":
            return httpx.Response(502, json={"error": "bad gateway"})
        if step == "500other":
            return httpx.Response(500, json={"error": "internal error"})
        if step == "lost":
            raise httpx.ReadTimeout("never arrived")
        if key not in self.keys:
            self.keys[key] = {**rec, "refund_id": f"r{len(self.done)}"}
            self.done.append(self.keys[key])
        if step == "slow":
            raise httpx.ReadTimeout("paid, answer late")
        if step == "slow+forget":
            self.forget()
            raise httpx.ReadTimeout("paid, then the provider restarted")
        return httpx.Response(200, json=self.keys[key])


def worker(p):
    return RefundWorker(httpx.AsyncClient(transport=httpx.MockTransport(p), base_url="http://p"))


def case(sql, order="ORD-2002", amount=1450, state="approved", tenant="aurora", phone="+8801711000002"):
    sql("INSERT INTO events (tenant,event_id,phone,seq,sent_at,payload_hash,text,state) VALUES (%s,%s,%s,1,now(),'h','t','done')", tenant, order, phone)
    return str(sql("INSERT INTO refund_cases (tenant,order_id,phone,amount_bdt,reason,state,policy_version,event_id,idem_key) VALUES (%s,%s,%s,%s,'damaged',%s,2,%s,%s) RETURNING id",
                   tenant, order, phone, amount, state, order, f"refund:{tenant}:{order}")[0]["id"])


async def drain(w, sql, seconds=6):
    for _ in range(int(seconds / 0.05)):
        while await w.step():
            pass
        if not sql("SELECT 1 FROM refund_cases WHERE state IN ('approved','sending')"):
            return
        await asyncio.sleep(0.05)


def state(sql, cid):
    return sql("SELECT state FROM refund_cases WHERE id=%s", cid)[0]["state"]


@pytest.mark.parametrize("script", [["ok"], ["429", "500", "429", "ok"], ["slow"], ["500", "slow"]])
async def test_pays_exactly_once(sql, script):
    p, cid = Provider(*script), case(sql)
    await drain(worker(p), sql)
    assert state(sql, cid) == "paid" and len(p.done) == 1
    assert len(sql("SELECT 1 FROM notifications")) == 1


@pytest.mark.parametrize("step", ["lost", "502", "502json", "500other"])
async def test_unclear_answer_without_proof_stops(sql, step):
    p, cid = Provider(step), case(sql)
    await drain(worker(p), sql)
    assert state(sql, cid) == "needs_human" and p.posts == 1


@pytest.mark.parametrize("step", ["lost", "502", "502json", "500other"])
async def test_unclear_answer_with_older_witness_retries(sql, step):
    p = Provider("ok", step, "ok")
    w = worker(p)
    case(sql, "ORD-1040", 1900, phone="+8801753464097")
    await drain(w, sql)
    cid = case(sql)
    await drain(w, sql)
    assert state(sql, cid) == "paid" and len(p.done) == 2


async def test_provider_that_forgets_is_never_paid_again(sql):
    p = Provider("ok", "slow+forget")
    w = worker(p)
    case(sql, "ORD-1040", 1900, phone="+8801753464097")
    await drain(w, sql)
    cid = case(sql)
    await drain(w, sql)
    assert state(sql, cid) == "needs_human" and p.posts == 2


async def test_refund_made_after_the_restart_is_not_proof(sql):
    p = Provider("slow+forget")
    w, cid = worker(p), case(sql)
    await w.step()                                     # paid, answer lost, provider restarted
    sql("UPDATE refund_cases SET next_attempt_at=now()+interval '1 hour' WHERE id=%s", cid)
    case(sql, "ORD-1040", 1900, phone="+8801753464097")
    await w.step()                                     # another refund succeeds on the restarted provider
    sql("UPDATE refund_cases SET next_attempt_at=now() WHERE id=%s", cid)
    await drain(w, sql)
    assert state(sql, cid) == "needs_human" and p.posts == 2


async def test_provider_disagreeing_about_the_amount_stops(sql):
    p, cid = Provider(), case(sql)
    p.done.append({"tenant": "aurora", "order_id": "ORD-2002", "amount_bdt": 1, "refund_id": "z"})
    await drain(worker(p), sql)
    assert state(sql, cid) == "needs_human" and p.posts == 0


async def test_many_workers_one_payment(sql):
    p, cid = Provider("429"), case(sql)
    await asyncio.gather(*[drain(worker(p), sql) for _ in range(8)])
    assert state(sql, cid) == "paid" and len(p.done) == 1


async def test_two_approvers_one_decision(sql):
    cid = case(sql, "ORD-2001", 6800, "pending_approval", phone="+8801711000001")
    out = await asyncio.gather(*[staff.decide(u, cid, d, "") for u, d in ((OPS, "approve"), (RINA, "reject")) * 5])
    assert sorted(c for c, _ in out) == [200] + [409] * 9
    assert len(sql("SELECT 1 FROM audit_log WHERE actor_type='human'")) == 1


async def test_approver_cannot_touch_another_brand(sql):
    cid = case(sql, "ORD-2001", 24500, "pending_approval", "bytekart", "+8801711000003")
    code, _ = await staff.decide(staff.User("karim", "p", "approver", ["aurora"]), cid, "approve", "")
    assert code == 404 and state(sql, cid) == "pending_approval"


async def test_person_can_settle_an_unclear_refund(sql):
    p, cid = Provider("lost"), case(sql)
    w = worker(p)
    await drain(w, sql)
    assert (await staff.resolve(OPS, cid, "retry", ""))[0] == 422
    assert (await staff.resolve(OPS, cid, "retry", "checked the provider portal"))[0] == 200
    await drain(w, sql)
    assert state(sql, cid) == "paid" and len(p.done) == 1


async def test_payout_switch_holds_money(sql):
    p, cid = Provider(), case(sql)
    sql("UPDATE tenants SET switches=jsonb_set(switches,'{payouts}','false')")
    assert not await worker(p).step() and state(sql, cid) == "approved" and p.posts == 0
