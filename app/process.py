"""One incoming message, start to finish.

  1 claim      store the event once; repeats wait for and return the first answer
  2 order      wait briefly for earlier messages (seq), and see later ones already received
  3 read       the model turns text into typed intents (outside any transaction)
  4 decide+act one transaction: policy, state change, refund case, audit, stored reply
"""
import asyncio
import hashlib
import json
import logging
import re
import time
import uuid
from datetime import timedelta

from psycopg.types.json import Jsonb

from app import db, policy
from app.config import settings
from app.db import one, rows
from app.llm import rules as rule_reader
from app.models import EventIn, Intent, PhotoCheck, Understanding
from app.replies import say

log = logging.getLogger("agent")
BRANDS = {"aurora": "Aurora", "bytekart": "ByteKart", "greenleaf": "GreenLeaf"}
CHANGES = {"cancel", "do_not_cancel", "address_change"}
# a later message of these kinds, about the same order, replaces an earlier request
REPLACES = {"cancel": {"do_not_cancel", "address_change"}, "address_change": {"address_change", "cancel"}}


class EventConflict(Exception):
    pass


class LostLease(Exception):
    pass


class NeedsReading(Exception):
    """A later message arrived that must be understood before this one may change anything."""


def fingerprint(ev: EventIn) -> str:
    return hashlib.sha256(ev.model_dump_json(by_alias=True).encode()).hexdigest()


def ref(d) -> str:
    return "".join(ch for ch in (d or "").upper() if ch.isdigit())


class Processor:
    def __init__(self, brain, on_refund=lambda: None):
        self.brain, self.on_refund = brain, on_refund

    # ---------- 1. claim ----------
    async def handle(self, ev: EventIn, phone: str) -> dict:
        started = time.monotonic()
        token, h = uuid.uuid4(), fingerprint(ev)
        stored = [a.model_dump() for a in ev.attachments]
        async with db.customer(ev.tenant, phone) as c:
            new = await one(c, """INSERT INTO events (tenant,event_id,phone,seq,sent_at,payload_hash,text,attachments,lease_token,lease_until)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s, now()+make_interval(secs=>%s)) ON CONFLICT DO NOTHING RETURNING event_id""",
                ev.tenant, ev.event_id, phone, ev.seq, ev.sent_at, h, ev.text, Jsonb(stored), token, settings.event_lease_s)
        if not new and (done := await self._wait_or_take_over(ev, phone, h, token)):
            return {**done, "duplicate": True}
        try:
            return await self._run(ev, phone, token, started)
        except LostLease:
            return {**await self._wait_or_take_over(ev, phone, h, None), "duplicate": True}
        except Exception:
            log.exception("message failed safely event=%s", ev.event_id)
            return await self._fail_safe(ev, phone, token, started)

    async def _wait_or_take_over(self, ev, phone, h, token) -> dict | None:
        begin = time.monotonic()
        while time.monotonic() - begin < 45:
            async with db.customer(ev.tenant, phone) as c:
                row = await one(c, "SELECT payload_hash, state, response, lease_until < now() AS expired FROM events WHERE tenant=%s AND event_id=%s",
                                ev.tenant, ev.event_id)
                # Row security hides another customer's event, so a reused ID never returns their reply.
                if row is None or row["payload_hash"] != h:
                    raise EventConflict
                if row["state"] == "done":
                    return row["response"]
                if row["expired"] and token and (await one(c, """UPDATE events SET lease_token=%s, lease_until=now()+make_interval(secs=>%s)
                        WHERE tenant=%s AND event_id=%s AND state='processing' AND lease_until<now() RETURNING 1 AS ok""",
                        token, settings.event_lease_s, ev.tenant, ev.event_id)):
                    return None
            await asyncio.sleep(0.2)
        raise TimeoutError("still being processed")

    async def recover(self) -> int:
        """Finish messages whose process died before answering. The sender is gone, so the reply goes out as a notification."""
        async with db.worker() as c:
            stale = await rows(c, "SELECT tenant, event_id, phone, seq, sent_at, text, attachments FROM events WHERE state='processing' AND lease_until < now() LIMIT 20")
        n = 0
        for s in stale:
            token = uuid.uuid4()
            async with db.customer(s["tenant"], s["phone"]) as c:
                got = await one(c, """UPDATE events SET lease_token=%s, lease_until=now()+make_interval(secs=>%s)
                    WHERE tenant=%s AND event_id=%s AND state='processing' AND lease_until<now() RETURNING 1 AS ok""", token, settings.event_lease_s, s["tenant"], s["event_id"])
            if not got:
                continue
            ev = EventIn(event_id=s["event_id"], tenant=s["tenant"], from_=s["phone"], seq=s["seq"], sent_at=s["sent_at"], text=s["text"], attachments=s["attachments"])
            try:
                out = await self._run(ev, s["phone"], token, time.monotonic())
            except LostLease:
                continue
            except Exception:
                log.exception("recovery failed safely event=%s", s["event_id"])
                out = await self._fail_safe(ev, s["phone"], token, time.monotonic())
            async with db.customer(s["tenant"], s["phone"]) as c:
                await c.execute("INSERT INTO notifications (tenant,phone,dedupe,text) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                                (s["tenant"], s["phone"], f"recovered:{s['tenant']}:{s['event_id']}", out["reply"]))
            n += 1
        return n

    # ---------- 2. order ----------
    async def _wait_for_earlier(self, ev, phone):
        """Earlier message missing: wait a few seconds. Earlier message still running: wait for it to finish."""
        begin = time.monotonic()
        while (waited := time.monotonic() - begin) < settings.earlier_wait_s:
            async with db.customer(ev.tenant, phone) as c:
                r = await one(c, """SELECT count(*) FILTER (WHERE seq=%s-1) AS prev,
                    count(*) FILTER (WHERE state='processing' AND lease_until>now() AND (seq,sent_at,event_id)<(%s,%s,%s)) AS running
                    FROM events WHERE tenant=%s AND phone=%s""", ev.seq, ev.seq, ev.sent_at, ev.event_id, ev.tenant, phone)
            gap = ev.seq > 1 and not r["prev"] and waited < settings.order_wait_s
            if not gap and not r["running"]:
                return
            await asyncio.sleep(0.15)

    async def _later(self, c, ev, phone):
        return await rows(c, """SELECT event_id, text, attachments, understanding FROM events WHERE tenant=%s AND phone=%s
            AND (seq,sent_at,event_id)>(%s,%s,%s) AND sent_at < %s ORDER BY seq, sent_at LIMIT 10""",
            ev.tenant, phone, ev.seq, ev.sent_at, ev.event_id, ev.sent_at + timedelta(hours=24))

    # ---------- 3. read ----------
    async def _read(self, tenant, phone, event_id, text) -> tuple[dict, list]:
        async with db.customer(tenant, phone) as c:
            history = await rows(c, """SELECT text, response->>'reply' AS reply FROM events WHERE tenant=%s AND phone=%s AND state='done'
                AND (seq, sent_at) < (SELECT seq, sent_at FROM events WHERE tenant=%s AND event_id=%s)
                AND sent_at > (SELECT sent_at FROM events WHERE tenant=%s AND event_id=%s) - interval '24 hours'
                ORDER BY seq DESC, sent_at DESC LIMIT 3""", tenant, phone, tenant, event_id, tenant, event_id)
            spent = await one(c, "SELECT coalesce(sum(cost_usd),0) AS usd FROM llm_calls WHERE tenant=%s AND at > now()-interval '1 day'", tenant)
        if spent["usd"] >= settings.daily_llm_usd:
            u, source, calls = rule_reader.understand(text), "rules", []
        else:
            u, source, calls = await self.brain.understand(text, list(reversed(history)))
        context = " ".join([text, *[(h["text"] or "") + " " + (h["reply"] or "") for h in history]])
        seen, squeezed = {ref(o) for o in rule_reader.order_ids(context)}, " ".join(text.split()).lower()
        for i in u.intents:  # the model may only point at things that are really in the conversation
            i.order_id = f"ORD-{ref(i.order_id)}" if ref(i.order_id) in seen else None
            if i.new_address and " ".join(i.new_address.split()).lower() not in squeezed:
                i.new_address = None
        return {"source": source, "model": next((x["model"] for x in reversed(calls) if x["ok"]), None), **u.model_dump()}, calls

    async def _save_reading(self, tenant, phone, event_id, reading, calls):
        async with db.customer(tenant, phone) as c:
            await c.execute("UPDATE events SET understanding=coalesce(understanding,%s) WHERE tenant=%s AND event_id=%s",
                            (Jsonb(reading), tenant, event_id))
            await self._save_calls(c, tenant, event_id, calls)

    async def _save_calls(self, c, tenant, event_id, calls):
        for x in calls:
            await c.execute("""INSERT INTO llm_calls (tenant,event_id,purpose,provider,model,prompt_version,ok,error,tokens_in,tokens_out,cost_usd,latency_ms)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (tenant, event_id, x["purpose"], x["provider"], x["model"], x["prompt_version"],
                x["ok"], x["error"], x["tokens_in"], x["tokens_out"], x["cost_usd"], x["latency_ms"]))

    async def _run(self, ev, phone, token, started) -> dict:
        async with db.customer(ev.tenant, phone) as c:
            n = await one(c, "SELECT count(*) AS n FROM events WHERE tenant=%s AND phone=%s AND received_at > now()-interval '1 minute'", ev.tenant, phone)
        if n["n"] > settings.per_minute:
            return await self._finish_simple(ev, phone, token, started, "too_many", rule_reader.language(ev.text), "rate limit")

        calls: list = []
        text, spoken = ev.text[:settings.max_text], None
        audio = next((a for a in ev.attachments if a.type == "audio"), None)
        if audio:
            spoken, more = await self.brain.transcribe(audio)
            calls += more
            if not spoken:
                await self._save_calls_tx(ev, phone, calls)
                return await self._finish_simple(ev, phone, token, started, "voice_unclear", rule_reader.language(ev.text) if ev.text else "bn", "voice unclear")
            text = f"{text}\n{spoken}".strip()
            async with db.customer(ev.tenant, phone) as c:
                # the recording is not kept once it has been turned into text
                await c.execute("UPDATE events SET text=%s, attachments=%s WHERE tenant=%s AND event_id=%s",
                                (text, Jsonb([a.model_dump() for a in ev.attachments if a.type != "audio"]), ev.tenant, ev.event_id))
        await self._wait_for_earlier(ev, phone)

        images = [a for a in ev.attachments if a.type == "image"]
        async with db.customer(ev.tenant, phone) as c:
            saved = await one(c, "SELECT understanding FROM events WHERE tenant=%s AND event_id=%s", ev.tenant, ev.event_id)
        if saved["understanding"]:
            reading = saved["understanding"]
        elif text.strip():
            reading, more = await self._read(ev.tenant, phone, ev.event_id, text)
            calls += more
        else:
            reading = {"source": "rules", "model": None, "language": None, "intents": []}
        await self._save_reading(ev.tenant, phone, ev.event_id, reading, calls)
        u = Understanding(language=reading["language"] or "en", intents=reading["intents"])

        extra = await self._prepare(ev, phone, text, u, reading, images)
        for _ in range(3):
            try:
                out = await self._decide(ev, phone, token, started, u, reading, extra, spoken)
                self.on_refund()
                return out
            except NeedsReading as need:
                other = need.args[0]
                r, more = await self._read(ev.tenant, phone, other["event_id"], other["text"][:settings.max_text])
                await self._save_reading(ev.tenant, phone, other["event_id"], r, more)
        raise RuntimeError("later messages kept arriving")

    async def _save_calls_tx(self, ev, phone, calls):
        async with db.customer(ev.tenant, phone) as c:
            await self._save_calls(c, ev.tenant, ev.event_id, calls)

    async def _prepare(self, ev, phone, text, u, reading, images) -> dict:
        """Slow model work the decision may need, done before the transaction opens."""
        out: dict = {"answer": None, "photo_check": None, "photo_order": None}
        async with db.customer(ev.tenant, phone) as c:
            pol = await self._policy(c, ev)
            mine = await self._orders(c, ev.tenant, phone)
            last = await self._last_ref(c, ev, phone)
            waiting = await rows(c, "SELECT order_id FROM refund_cases WHERE tenant=%s AND phone=%s AND state='awaiting_photo'", ev.tenant, phone)
        calls: list = []
        if any(i.type == "policy_question" for i in u.intents) and reading["source"] == "model":
            facts = [{k: str(o[k]) for k in ("order_id", "item", "qty", "status", "order_date", "payment")} for o in mine[:5]]
            out["answer"], more = await self.brain.answer(text, u.language, BRANDS[ev.tenant], pol["body"], pol["rules"], facts, ev.sent_at)
            calls += more
        if images:
            wanted = next((i for i in u.intents if i.type == "refund_request"), None)
            order = self._pick(mine, wanted, last)[0] if wanted else None
            if not order and len(waiting) == 1:
                order = next(o for o in mine if o["order_id"] == waiting[0]["order_id"])
            if order:
                out["photo_order"] = order["order_id"]
                check, more = await self.brain.check_photo(images[0], order["item"])
                out["photo_check"] = check.model_dump() if check else None
                calls += more
        if calls:
            await self._save_calls_tx(ev, phone, calls)
        return out

    # ---------- lookups (always brand + phone) ----------
    async def _orders(self, c, tenant, phone):
        return await rows(c, "SELECT * FROM orders WHERE tenant=%s AND phone=%s ORDER BY order_date DESC NULLS LAST, order_id DESC", tenant, phone)

    async def _policy(self, c, ev):
        return await one(c, "SELECT version, body, rules FROM policies WHERE tenant=%s AND effective_from<=%s ORDER BY effective_from DESC, version DESC LIMIT 1",
                         ev.tenant, ev.sent_at) or await one(c, "SELECT version, body, rules FROM policies WHERE tenant=%s ORDER BY effective_from LIMIT 1", ev.tenant)

    async def _last_ref(self, c, ev, phone):
        r = await one(c, """SELECT order_ref FROM events WHERE tenant=%s AND phone=%s AND order_ref IS NOT NULL AND (seq,sent_at)<(%s,%s)
            AND sent_at > %s ORDER BY seq DESC, sent_at DESC LIMIT 1""", ev.tenant, phone, ev.seq, ev.sent_at, ev.sent_at - timedelta(hours=24))
        return r and r["order_ref"]

    def _pick(self, mine, intent: Intent, last) -> tuple[dict | None, str, list]:
        """-> (order, problem, candidates). Never returns an order outside `mine`."""
        words = set(re.findall(r"[a-z]{3,}", (intent.item or "").lower()))
        def fits(o): return bool(words & set(re.findall(r"[a-z]{3,}", o["item"].lower())))
        if intent.order_id:
            o = next((o for o in mine if o["order_id"] == intent.order_id), None)
            if not o:
                return None, "not_found", []
            if words and not fits(o) and any(fits(x) for x in mine):
                return None, "which_order", [o, *[x for x in mine if fits(x)]]
            return o, "", []
        if not mine:
            return None, "no_orders", []
        pool = [o for o in mine if fits(o)] if words else mine
        if words and not pool:
            pool = mine if len(mine) > 1 else []
            if not pool:
                return None, "not_found", []
            return None, "which_order", pool
        if len(pool) == 1:
            return pool[0], "", []
        if last and (o := next((o for o in pool if o["order_id"] == last), None)):
            return o, "", []
        return None, "which_order", pool

    # ---------- 4. decide and act ----------
    async def _decide(self, ev, phone, token, started, u, reading, extra, spoken) -> dict:
        lang, parts, actions = u.language, [], []
        brand = BRANDS[ev.tenant]
        async with db.customer(ev.tenant, phone) as c:
            await c.execute("INSERT INTO conversations VALUES (%s,%s) ON CONFLICT DO NOTHING", (ev.tenant, phone))
            await c.execute("SELECT 1 FROM conversations WHERE tenant=%s AND phone=%s FOR UPDATE", (ev.tenant, phone))
            if not await one(c, "SELECT 1 AS ok FROM events WHERE tenant=%s AND event_id=%s AND state='processing' AND lease_token=%s FOR UPDATE",
                             ev.tenant, ev.event_id, token):
                raise LostLease
            pol = await self._policy(c, ev)
            sw = (await one(c, "SELECT switches FROM tenants WHERE id=%s", ev.tenant))["switches"]
            mine = await self._orders(c, ev.tenant, phone)
            last = await self._last_ref(c, ev, phone)
            later = await self._later(c, ev, phone) if any(i.type in CHANGES for i in u.intents) else []
            for x in later:
                if not x["understanding"] and x["text"].strip():
                    raise NeedsReading(x)
            order_ref = None
            actor = ("rule", "policy-engine")

            async def act(kind, outcome, order_id=None, why=(), **more):
                actions.append({"type": kind, "outcome": outcome, **({"order_id": order_id} if order_id else {}), **({"why": list(why)} if why else {}), **more})
                await self._audit(c, ev, phone, *actor, f"{kind}:{outcome}", pol["version"], order_id,
                                  {"text": ev.text[:500], "intents": [i.model_dump(exclude_none=True) for i in u.intents], "read_by": reading["model"] or reading["source"]},
                                  {"why": list(why), **more}, more.get("case_id"))

            async def to_human(reason, order_id=None):
                await c.execute("INSERT INTO handovers (tenant,phone,event_id,order_id,reason) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                                (ev.tenant, phone, ev.event_id, order_id, reason))
                await act("handover", "opened", order_id, [reason])

            intents = list(u.intents)
            has_photo = any(a.type == "image" for a in ev.attachments)
            if has_photo and extra["photo_order"] and not any(i.type == "refund_request" for i in intents):
                intents = [i for i in intents if i.type not in ("greeting", "out_of_scope")]
                intents.append(Intent(type="refund_request", order_id=extra["photo_order"]))
            if not intents:
                intents = [Intent(type="out_of_scope")] if not has_photo else []
                if has_photo:
                    parts.append(say("photo_unmatched", lang))
            if not sw["replies"]:
                intents = []
                await to_human("the assistant is switched off for this brand")
                parts.append(say("handover", lang))

            for it in intents[:4]:
                if it.type in ("greeting", "out_of_scope"):
                    if len(intents) == 1:
                        parts.append(say("out_of_scope", lang, brand=brand))
                        await act(it.type, "answered")
                    continue
                if it.type == "other_persons_data":
                    parts.append(say("privacy", lang))
                    await act("privacy", "refused")
                    continue
                if it.type == "human_handover":
                    await to_human("rules-only mode: needs a person" if reading["source"] == "rules" else "customer asked for a person", it.order_id if any(o["order_id"] == it.order_id for o in mine) else None)
                    parts.append(say("safe_mode" if reading["source"] == "rules" and not re.search(rule_reader.HUMAN, ev.text.lower()) else "handover", lang))
                    continue
                if it.type == "policy_question":
                    if extra["answer"]:
                        parts.append(extra["answer"])
                        await act("policy_answer", "answered")
                    else:
                        await to_human("policy question could not be answered safely")
                        parts.append(say("policy_human", lang, brand=brand))
                    continue

                order, problem, options = self._pick(mine, it, last)
                if it.type == "order_status" and problem == "which_order":
                    for o in options[:5]:
                        parts.append(say("order_status", lang, **self._vars(o)))
                    await act("order_status", "listed", count=min(len(options), 5))
                    continue
                if not order:
                    parts.append(say(problem, lang, brand=brand, list="; ".join(f"{o['order_id']} ({o['item']})" for o in options[:6])))
                    await act(it.type, "no_match" if problem != "which_order" else "asked_which")
                    continue
                oid = order_ref = order["order_id"]
                v = self._vars(order)

                if it.type == "order_status":
                    parts.append(say("order_status", lang, **v))
                    d = pol["rules"].get("delivery_days")
                    if d and order["status"] in ("placed", "packed", "shipped"):
                        parts.append(say("delivery_estimate", lang, d0=d["dhaka"][0], d1=d["dhaka"][1], o0=d["outside"][0], o1=d["outside"][1]))
                    case = await one(c, "SELECT state, amount_bdt FROM refund_cases WHERE tenant=%s AND order_id=%s", ev.tenant, oid)
                    if case:
                        parts.append(self._case_text(case, lang, v))
                    await act("order_status", "answered", oid)
                elif it.type == "do_not_cancel":
                    if not any(i.type == "address_change" for i in intents):
                        parts.append(say("already_cancelled" if order["status"] == "cancelled" else "kept", lang, **v))
                    if order["status"] == "cancelled":
                        await to_human("customer wants a cancelled order back", oid)
                    await act("cancel", "withdrawn", oid)
                elif it.type in ("cancel", "address_change"):
                    if self._superseded(it, oid, later, mine):
                        parts.append(say("superseded", lang, **v))
                        await act(it.type, "superseded", oid, ["a later message (higher seq) replaced this request"])
                        continue
                    if it.type == "cancel":
                        d = policy.cancel(order, pol["rules"])
                    elif not it.new_address:
                        d = policy.address(order, pol["rules"])
                        if d.outcome == "do":
                            d = policy.Decision("ask", "address_missing")
                    else:
                        d = policy.address(order, pol["rules"])
                    if d.outcome == "do" and not sw[it.type]:
                        d = policy.Decision("human", {"cancel": "cancel_human", "address_change": "address_human"}[it.type], ["switched off for this brand"])
                    if d.outcome == "do":
                        if it.type == "cancel":
                            await c.execute("UPDATE orders SET status='cancelled', updated_at=now() WHERE tenant=%s AND order_id=%s", (ev.tenant, oid))
                        else:
                            await c.execute("UPDATE orders SET address=%s, updated_at=now() WHERE tenant=%s AND order_id=%s", (it.new_address[:300], ev.tenant, oid))
                    if d.outcome == "human":
                        await to_human(f"{it.type}: {'; '.join(d.why)}", oid)
                    parts.append(say(d.code, lang, address=it.new_address, **v))
                    await act(it.type, {"do": "done", "refuse": "refused", "human": "sent_to_human", "ask": "asked_address"}[d.outcome], oid, d.why)
                    if d.code == "cancelled" and order["payment"] != "COD" and order["total_bdt"]:
                        cid = await self._open_case(c, ev, phone, order, "cancelled", lang, "pending_approval", ["prepaid order cancelled; policy does not state refund terms"], pol, extra, False)
                        if cid:
                            parts.append(say("cancel_refund_review", lang))
                            await act("refund_request", "pending_approval", oid, ["prepaid order cancelled"], case_id=str(cid), amount_bdt=order["total_bdt"])
                elif it.type == "refund_request":
                    await self._refund(c, ev, phone, order, it, lang, pol, sw, extra, has_photo, parts, act, to_human)

            reply = "\n".join(dict.fromkeys(parts)) or say("out_of_scope", lang, brand=brand)
            return await self._finish(c, ev, phone, token, started, reply, lang, actions, pol["version"], reading, order_ref, spoken)

    async def _refund(self, c, ev, phone, order, it, lang, pol, sw, extra, has_photo, parts, act, to_human):
        oid, v = order["order_id"], self._vars(order)
        photo = has_photo and extra["photo_order"] == oid
        chk = extra["photo_check"] if photo else None
        ok = bool(chk and chk["damage_visible"] and chk["item_matches"] and not chk["looks_edited_or_not_a_photo"] and chk["confidence"] == "high")
        case = await one(c, "SELECT id, state, amount_bdt, reason, photo FROM refund_cases WHERE tenant=%s AND order_id=%s FOR UPDATE", ev.tenant, oid)
        reason = it.reason or "unspecified"
        if case and (case["state"] != "awaiting_photo" or not photo):
            if photo and case["state"] == "pending_approval" and not case["photo"]:
                await c.execute("UPDATE refund_cases SET photo=%s, photo_check=%s, updated_at=now() WHERE id=%s", (Jsonb({"event_id": ev.event_id}), Jsonb(chk), case["id"]))
            parts.append(self._case_text(case, lang, v))
            await act("refund_request", "already_" + case["state"], oid, case_id=str(case["id"]))
            return
        if case:
            reason = case["reason"]
        recent = await one(c, """SELECT coalesce(sum(amount_bdt),0)::int AS bdt FROM refund_cases WHERE tenant=%s AND phone=%s AND decided_by IS NULL
            AND state IN ('approved','sending','paid','needs_human') AND created_at > now()-interval '24 hours'""", ev.tenant, phone)
        d = policy.refund(order, pol["rules"], reason, ev.sent_at, photo=photo, photo_ok=ok, recent_auto_bdt=recent["bdt"],
                          auto_enabled=sw["auto_refund"], limit=settings.auto_limit_bdt)
        state = {"approve": "approved", "review": "pending_approval"}.get(d.outcome) or ("awaiting_photo" if d.code == "refund_photo" else None)
        cid = None
        if state and case:
            await c.execute("UPDATE refund_cases SET state=%s, why=%s, photo=%s, photo_check=%s, updated_at=now() WHERE id=%s",
                            (state, d.why, Jsonb({"event_id": ev.event_id}), Jsonb(chk), case["id"]))
            cid = case["id"]
        elif state:
            cid = await self._open_case(c, ev, phone, order, reason, lang, state, d.why, pol, extra, photo)
        elif d.outcome == "human":
            await to_human(f"refund: {'; '.join(d.why)}", oid)
        parts.append(say(d.code, lang, brand=BRANDS[ev.tenant], **v))
        label = state or {"refuse": "refused", "human": "sent_to_human", "ask": "asked_reason"}[d.outcome]
        await act("refund_request", label, oid, d.why, **({"case_id": str(cid), "amount_bdt": order["total_bdt"]} if cid else {}), **({"photo_check": chk} if chk else {}))

    async def _open_case(self, c, ev, phone, order, reason, lang, state, why, pol, extra, photo):
        r = await one(c, """INSERT INTO refund_cases (tenant,order_id,phone,amount_bdt,reason,language,state,why,policy_version,event_id,photo,photo_check,idem_key)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (tenant, order_id) DO NOTHING RETURNING id""",
            ev.tenant, order["order_id"], phone, order["total_bdt"], reason, lang, state, why, pol["version"], ev.event_id,
            Jsonb({"event_id": ev.event_id}) if photo else None, Jsonb(extra["photo_check"]) if photo else None, f"refund:{ev.tenant}:{order['order_id']}")
        return r and r["id"]

    def _superseded(self, it, oid, later, mine) -> bool:
        for x in later:
            for y in (Intent(**i) for i in (x["understanding"] or {}).get("intents", [])):
                if y.type in REPLACES[it.type]:
                    target, _, _ = self._pick(mine, y, oid)
                    if target is None or target["order_id"] == oid:
                        return True
        return False

    def _vars(self, o):
        return {"order_id": o["order_id"], "item": o["item"], "qty": o["qty"], "status": o["status"], "amount": f"{o['total_bdt'] or 0:,}"}

    def _case_text(self, case, lang, v):
        code = {"awaiting_photo": "refund_photo", "pending_approval": "refund_pending", "approved": "refund_in_progress", "sending": "refund_in_progress",
                "paid": "refund_paid", "rejected": "refund_rejected", "needs_human": "refund_delayed"}[case["state"]]
        return say(code, lang, **v)

    # ---------- finish ----------
    async def _audit(self, c, ev, phone, actor_type, actor, action, version, order_id, inputs, outcome, case_id=None):
        await c.execute("""INSERT INTO audit_log (tenant,phone,event_id,order_id,case_id,actor_type,actor,action,policy_version,inputs,outcome)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (ev.tenant, phone, ev.event_id, order_id, case_id, actor_type, actor, action, version, Jsonb(inputs), Jsonb(outcome)))

    async def _finish(self, c, ev, phone, token, started, reply, lang, actions, version, reading, order_ref, spoken=None):
        ms = int((time.monotonic() - started) * 1000)
        cost = await one(c, "SELECT coalesce(sum(cost_usd),0)::float8 AS usd FROM llm_calls WHERE tenant=%s AND event_id=%s", ev.tenant, ev.event_id)
        out = {"event_id": ev.event_id, "tenant": ev.tenant, "duplicate": False, "reply": reply, "language": lang, "actions": actions, "policy_version": version,
               "read_by": reading["model"] or reading["source"], "cost_usd": round(cost["usd"], 7), "latency_ms": ms}
        if spoken:
            out["transcript"] = spoken
        author = ("model", reading["model"]) if any(a["type"] == "policy_answer" for a in actions) else ("rule", "reply-templates")
        await self._audit(c, ev, phone, *author, "reply", version, order_ref, {"text": ev.text[:500], "read_by": out["read_by"]}, {"reply": reply})
        done = await c.execute("""UPDATE events SET state='done', response=%s, finished_at=now(), latency_ms=%s, order_ref=%s
            WHERE tenant=%s AND event_id=%s AND state='processing' AND lease_token=%s""", (Jsonb(out), ms, order_ref, ev.tenant, ev.event_id, token))
        if done.rowcount != 1:
            raise LostLease
        return json.loads(json.dumps(out))

    async def _finish_simple(self, ev, phone, token, started, code, lang, reason, handover=False):
        reading = {"source": "rules", "model": None}
        async with db.customer(ev.tenant, phone) as c:
            pol = await self._policy(c, ev)
            actions = [{"type": "none", "outcome": reason}]
            if handover:
                await c.execute("INSERT INTO handovers (tenant,phone,event_id,reason) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING", (ev.tenant, phone, ev.event_id, reason))
                actions = [{"type": "handover", "outcome": "opened", "why": [reason]}]
            return await self._finish(c, ev, phone, token, started, say(code, lang), lang, actions, pol["version"], reading, None)

    async def _fail_safe(self, ev, phone, token, started):
        """Everything in step 4 rolled back, so nothing was changed. Give it to a person and say so."""
        return await self._finish_simple(ev, phone, token, started, "safe_mode", rule_reader.language(ev.text), "internal error: nothing was changed", True)


__all__ = ["Processor", "EventConflict", "PhotoCheck"]
