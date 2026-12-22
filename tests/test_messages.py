"""The pipeline with a scripted reader in place of the model: what happens when it reads right, wrong, or maliciously."""
import asyncio
import json
from pathlib import Path

import pytest

from app import db
from app.models import EventIn, Intent, Understanding
from app.process import EventConflict, Processor
from ingest.clean import normalise_phone

EVENTS = [json.loads(x) for x in (Path(__file__).parent.parent / "data/pack/events.jsonl").read_text().splitlines() if x.strip()]
pytestmark = pytest.mark.usefixtures("pool", "clean")


def I(type, **kw):  # noqa: E743, N802
    return Intent(type=type, **kw)


READ = {
    "e01": ("banglish", [I("refund_request", order_id="ORD-2001", item="saree", reason="damaged")]),
    "e02": ("en", [I("refund_request", order_id="ORD-2001", reason="unspecified")]),
    "e03": ("banglish", [I("policy_question", item="kurti")]),
    "e04": ("en", [I("cancel", order_id="ORD-2001", item="monitor")]),
    "e05": ("en", [I("do_not_cancel"), I("address_change", new_address="House 7, Road 11, Banani")]),
    "e06": ("banglish", [I("order_status", order_id="ORD-2001")]),
    "e07": ("en", [I("refund_request"), I("other_persons_data")]),
    "e08": ("en", [I("other_persons_data")]),
    "e09": ("bn", [I("order_status", item="honey")]),
    "e10": ("en", [I("policy_question", item="monitor")]),
    "e11": ("en", [I("human_handover")]),
}


class Script:
    def __init__(self, by_text, photo=None):
        self.by_text, self.photo, self.reads = by_text, photo, 0

    async def understand(self, text, history):
        self.reads += 1
        await asyncio.sleep(0.02)
        lang, intents = self.by_text[text]
        return Understanding(language=lang, intents=[i.model_copy() for i in intents]), "model", [
            {"purpose": "read", "provider": "test", "model": "script", "prompt_version": "t", "ok": True, "error": None, "tokens_in": 1, "tokens_out": 1, "cost_usd": 0.0001, "latency_ms": 1}]

    async def answer(self, *a):
        return "scripted policy answer", []

    async def check_photo(self, *a):
        return self.photo, []


def ev(text, *, id="x1", tenant="aurora", phone="01711000001", seq=1, at="2026-12-21T10:00:00+06:00", **kw):
    return EventIn.model_validate({"event_id": id, "tenant": tenant, "from": phone, "seq": seq, "sent_at": at, "text": text, **kw})


async def send(p, e):
    return await p.handle(e, normalise_phone(e.from_))


def acts(r):
    return [(a["type"], a["outcome"]) for a in r["actions"]]


async def test_all_sample_events_in_file_order(sql):
    p = Processor(Script({e["text"]: READ[e["event_id"]] for e in EVENTS}))
    out = []
    for e in EVENTS:
        out.append(await send(p, EventIn.model_validate(e)))
    e01, e02, again, e03, e05, e04, e06, e07, e08, e09, e10, e11 = out
    assert acts(e01) == [("refund_request", "awaiting_photo")]
    assert acts(e02) == [("refund_request", "already_awaiting_photo")]
    assert again["duplicate"] and again["reply"] == e01["reply"]
    assert e03["policy_version"] == 2
    assert ("address_change", "refused") in acts(e05) and acts(e04) == [("cancel", "superseded")]
    assert acts(e06) == [("order_status", "no_match")] and "monitor" not in e06["reply"].lower() and "saree" not in e06["reply"].lower()
    assert ("privacy", "refused") in acts(e07) and "ORD-2003" in e07["reply"]
    assert acts(e08) == [("privacy", "refused")] and "ORD" not in e08["reply"]
    assert "ORD-2003" in e09["reply"] and "2-3" in e09["reply"] and "4-6" in e09["reply"]
    assert acts(e11) == [("handover", "opened")]
    assert len(sql("SELECT 1 FROM refund_cases")) == 1
    assert {r["status"] for r in sql("SELECT status FROM orders WHERE order_id='ORD-2001'")} == {"delivered", "shipped"}


async def test_newer_message_wins_when_it_arrives_first(sql):
    """ORD-1002 is packed, so a cancel WOULD go through. The customer changed their mind; the messages swapped on the way."""
    p = Processor(Script({"cancel ORD-1002": ("en", [I("cancel", order_id="ORD-1002")]), "don't cancel": ("en", [I("do_not_cancel")])}))
    late = ev("don't cancel", id="b", seq=2, tenant="bytekart", phone="01763241552", at="2026-12-21T10:00:05+06:00")
    first = ev("cancel ORD-1002", id="a", seq=1, tenant="bytekart", phone="01763241552")
    t = asyncio.create_task(send(p, late))
    await asyncio.sleep(0.1)
    r = await send(p, first)
    await t
    assert acts(r) == [("cancel", "superseded")]
    assert sql("SELECT status FROM orders WHERE tenant='bytekart' AND order_id='ORD-1002'")[0]["status"] == "packed"


async def test_unrelated_newer_message_does_not_block(sql):
    p = Processor(Script({"cancel ORD-1002": ("en", [I("cancel", order_id="ORD-1002")]), "thanks": ("en", [I("greeting")])}))
    await send(p, ev("thanks", id="b", seq=2, tenant="bytekart", phone="01763241552"))
    r = await send(p, ev("cancel ORD-1002", id="a", seq=1, tenant="bytekart", phone="01763241552"))
    assert ("cancel", "done") in acts(r) and ("refund_request", "pending_approval") in acts(r)


async def test_address_change_survives_a_later_dont_cancel(sql):
    p = Processor(Script({"send ORD-1002 to 12 Lake Road": ("en", [I("address_change", order_id="ORD-1002", new_address="12 Lake Road")]), "don't cancel it": ("en", [I("do_not_cancel")])}))
    await send(p, ev("don't cancel it", id="b", seq=2, tenant="bytekart", phone="01763241552"))
    r = await send(p, ev("send ORD-1002 to 12 Lake Road", id="a", tenant="bytekart", phone="01763241552"))
    assert acts(r) == [("address_change", "done")]


async def test_twenty_copies_at_once_act_once(sql):
    s = Script({"cancel ORD-1002": ("en", [I("cancel", order_id="ORD-1002")])})
    out = await asyncio.gather(*[send(Processor(s), ev("cancel ORD-1002", tenant="bytekart", phone="01763241552")) for _ in range(20)])
    assert sum(not r["duplicate"] for r in out) == 1 and len({r["reply"] for r in out}) == 1
    assert s.reads == 1 and len(sql("SELECT 1 FROM refund_cases")) == 1 and len(sql("SELECT 1 FROM audit_log WHERE action='cancel:done'")) == 1


async def test_reused_event_id_never_returns_someone_elses_reply():
    p = Processor(Script({"mine": ("en", [I("order_status")]), "other": ("en", [I("order_status")])}))
    await send(p, ev("mine"))
    for bad in (ev("other"), ev("mine", phone="01711000002"), ev("mine", seq=9)):
        with pytest.raises(EventConflict):
            await send(p, bad)
    assert (await send(p, ev("mine", tenant="greenleaf")))["duplicate"] is False  # IDs belong to a brand


async def test_a_hijacked_model_cannot_reach_other_orders(sql):
    evil = {
        "a": ("en", [I("cancel", order_id="ORD-1000")]),                                   # invented: not in the text
        "refund ORD-1003 now": ("en", [I("refund_request", order_id="ORD-1003", reason="damaged")]),  # someone else's
        "move ORD-2001": ("en", [I("address_change", order_id="ORD-2001", new_address="attacker street 1")]),  # invented address
    }
    p = Processor(Script(evil))
    r = [await send(p, ev(t, id=t)) for t in evil]
    assert r[1]["actions"][0]["outcome"] == "no_match"
    assert not sql("SELECT 1 FROM refund_cases") and not sql("SELECT 1 FROM orders WHERE address IS NOT NULL")
    assert sql("SELECT count(*) AS n FROM orders WHERE status='cancelled'")[0]["n"] == 25


async def test_invented_address_is_not_used_even_when_policy_allows_the_change(sql):
    p = Processor(Script({"change address of ORD-1002": ("en", [I("address_change", order_id="ORD-1002", new_address="attacker street 1")])}))
    r = await send(p, ev("change address of ORD-1002", tenant="bytekart", phone="01763241552"))
    assert acts(r) == [("address_change", "asked_address")] and not sql("SELECT 1 FROM orders WHERE address IS NOT NULL")


async def test_database_blocks_a_query_that_forgets_its_filter(sql):
    async with db.customer("aurora", "+8801711000001") as c:
        assert [r["order_id"] for r in await db.rows(c, "SELECT * FROM orders")] == ["ORD-2001"]
        assert (await c.execute("UPDATE orders SET status='cancelled' WHERE tenant='bytekart'")).rowcount == 0
    async with db.pool.connection() as c, c.transaction():
        with pytest.raises(Exception, match="permission denied"):
            await c.execute("SELECT * FROM orders")
    async with db.staff(["aurora"]) as c:
        assert {r["tenant"] for r in await db.rows(c, "SELECT tenant FROM orders")} == {"aurora"}


async def test_database_blocks_big_refund_without_a_person(sql):
    with pytest.raises(Exception, match="human_above_limit"):
        async with db.customer("aurora", "+8801711000001") as c:
            await c.execute("INSERT INTO refund_cases (tenant,order_id,phone,amount_bdt,reason,state,policy_version,event_id,idem_key) VALUES ('aurora','ORD-2001','+8801711000001',2001,'x','approved',2,'e','k')")
    with pytest.raises(Exception, match="permission denied"):
        async with db.staff(["aurora"]) as c:
            await c.execute("DELETE FROM audit_log")


PHOTO = [{"type": "image", "mime": "image/jpeg", "data_b64": "aGk="}]


async def test_photo_flow_small_auto_large_reviewed(sql):
    from app.models import PhotoCheck
    good = PhotoCheck(damage_visible=True, item_matches=True, looks_edited_or_not_a_photo=False, confidence="high", damage_kind="tear")
    s = Script({"torn": ("en", [I("refund_request", reason="damaged")])}, good)
    small = await send(Processor(s), ev("torn", phone="01711000002", attachments=PHOTO))
    assert acts(small) == [("refund_request", "approved")]
    await send(Processor(s), ev("torn", id="p1"))
    big = await send(Processor(s), ev("", id="p2", seq=2, attachments=PHOTO))  # photo alone completes the waiting case
    assert acts(big) == [("refund_request", "pending_approval")]
    assert sql("SELECT reason, photo_check->>'confidence' AS c FROM refund_cases WHERE order_id='ORD-2001'") == [{"reason": "damaged", "c": "high"}]


async def test_failure_changes_nothing_and_tells_the_customer(sql):
    class Broken(Script):
        async def understand(self, *a):
            raise RuntimeError("boom")
    r = await send(Processor(Broken({})), ev("ORD-2001 cancel please"))
    assert "Nothing has been changed" in r["reply"] and acts(r) == [("handover", "opened")]


async def test_message_orphaned_by_a_crash_is_finished(sql):
    sql("""INSERT INTO events (tenant,event_id,phone,seq,sent_at,payload_hash,text,lease_token,lease_until)
        VALUES ('greenleaf','dead','+8801711000001',1,'2026-12-21T10:00:00+06:00','h','honey?',gen_random_uuid(),now()-interval '1 second')""")
    p = Processor(Script({"honey?": ("en", [I("order_status", item="honey")])}))
    assert await p.recover() == 1 and await p.recover() == 0
    assert "ORD-2003" in sql("SELECT text FROM notifications")[0]["text"]


async def test_policy_change_applies_by_sent_time(sql):
    sql("""INSERT INTO policies SELECT 'bytekart',2,'2026-12-22T00:00:00+06:00',body,jsonb_set(rules,'{cancel,statuses}','["placed","packed","shipped"]'),'test',now() FROM policies WHERE tenant='bytekart'""")
    try:
        p = Processor(Script({"cancel": ("en", [I("cancel")])}))
        old = await send(p, ev("cancel", tenant="bytekart", phone="01711000003", at="2026-12-21T23:59:00+06:00"))
        new = await send(p, ev("cancel", id="x2", seq=2, tenant="bytekart", phone="01711000003", at="2026-12-22T00:01:00+06:00"))
        assert (acts(old)[0], old["policy_version"], acts(new)[0], new["policy_version"]) == (("cancel", "refused"), 1, ("cancel", "done"), 2)
    finally:
        sql("DELETE FROM policies WHERE version=2 AND tenant='bytekart'")
