"""What signed-in people can do. Every query is limited to their brands by the database."""
import base64
import hmac
import time
from collections import defaultdict
from dataclasses import dataclass

from fastapi import HTTPException, Request
from itsdangerous import BadSignature, URLSafeTimedSerializer
from psycopg.types.json import Jsonb

from app import db
from app.config import settings
from app.db import one, rows
from app.replies import say

COOKIE = "staff"
signer = URLSafeTimedSerializer(settings.session_secret or "unset", salt="staff-session")
failures: dict[str, list[float]] = defaultdict(list)


@dataclass
class User:
    name: str
    password: str
    role: str  # approver | admin
    brands: list[str]
    csrf: str = ""
    via_api: bool = False


def users() -> dict[str, User]:
    out = {}
    for row in filter(None, settings.staff_users.split(";")):
        n, p, r, b = row.split(":")
        out[n.strip()] = User(n.strip(), p, r, b.split("|"))
    return out


def check_password(name: str, password: str) -> User | None:
    recent = failures[name] = [t for t in failures[name] if t > time.time() - 300]
    if len(recent) >= 10:
        raise HTTPException(429, "Too many attempts. Try again in five minutes.")
    u = users().get(name)
    if u and hmac.compare_digest(u.password.encode(), password.encode()):
        return u
    failures[name].append(time.time())
    return None


def current(request: Request) -> User:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("basic "):
        try:
            name, _, pw = base64.b64decode(auth[6:]).decode().partition(":")
        except ValueError:
            raise HTTPException(401, "Bad credentials") from None
        if u := check_password(name, pw):
            u.via_api = True
            return u
        raise HTTPException(401, "Bad credentials")
    try:
        d = signer.loads(request.cookies.get(COOKIE, ""), max_age=8 * 3600)
        u = users()[d["u"]]
        u.csrf = d["c"]
        return u
    except (BadSignature, KeyError):
        raise HTTPException(401, "Please sign in") from None


def require_admin(u: User):
    if u.role != "admin":
        raise HTTPException(403, "Only an admin can do this")


async def audit(c, u: User, action, *, tenant, case=None, inputs=None, outcome=None, version=None):
    await c.execute("""INSERT INTO audit_log (tenant,phone,event_id,order_id,case_id,actor_type,actor,action,policy_version,inputs,outcome)
        VALUES (%s,%s,%s,%s,%s,'human',%s,%s,%s,%s,%s)""", (tenant, case and case["phone"], case and case["event_id"], case and case["order_id"],
        case and case["id"], u.name, action, version or (case and case["policy_version"]), Jsonb(inputs or {}), Jsonb(outcome or {})))


async def decide(u: User, case_id: str, decision: str, note: str) -> tuple[int, dict]:
    """Approve or reject. The WHERE clause is the lock: of two simultaneous clicks, one row update wins."""
    state = {"approve": "approved", "reject": "rejected"}[decision]
    async with db.staff(u.brands) as c:
        case = await one(c, """UPDATE refund_cases SET state=%s, decided_by=%s, decided_at=now(), decision_note=%s, next_attempt_at=now(), updated_at=now()
            WHERE id=%s AND state='pending_approval' RETURNING *""", state, f"human:{u.name}", note[:500], case_id)
        if not case:
            now = await one(c, "SELECT state, decided_by, decided_at FROM refund_cases WHERE id=%s", case_id)
            if not now:
                return 404, {"result": "not_found"}
            return 409, {"result": "already_decided", "state": now["state"], "by": now["decided_by"], "at": now["decided_at"] and now["decided_at"].isoformat()}
        await audit(c, u, f"refund:{state}", tenant=case["tenant"], case=case,
                    inputs={"amount_bdt": case["amount_bdt"], "why_review": case["why"], "photo_check": case["photo_check"], "policy_version": case["policy_version"]}, outcome={"note": note[:500]})
        if state == "rejected":
            await notify(c, case, "refund_rejected")
    return 200, {"result": state, "order_id": case["order_id"], "tenant": case["tenant"]}


async def resolve(u: User, case_id: str, action: str, ref: str) -> tuple[int, dict]:
    """A refund with an unclear outcome. A person checked the provider's records and tells us what is true."""
    if not ref.strip():
        return 422, {"result": "reference_needed"}
    async with db.staff(u.brands) as c:
        if action == "mark_paid":
            case = await one(c, """UPDATE refund_cases SET state='paid', paid_at=now(), provider_refund_id=%s, unresolved_since=NULL, last_error=NULL, updated_at=now(),
                decided_by=coalesce(decided_by,%s) WHERE id=%s AND state='needs_human' RETURNING *""", ref[:100], f"human:{u.name}", case_id)
        else:
            case = await one(c, """UPDATE refund_cases SET state='approved', unresolved_since=NULL, attempts=0, next_attempt_at=now(), updated_at=now(),
                decided_by=coalesce(decided_by,%s) WHERE id=%s AND state='needs_human' RETURNING *""", f"human:{u.name}", case_id)
        if not case:
            return 409, {"result": "not_waiting"}
        await audit(c, u, f"refund:resolved_{action}", tenant=case["tenant"], case=case, inputs={"evidence": ref[:300]})
        if action == "mark_paid":
            await notify(c, case, "refund_paid")
    return 200, {"result": action}


async def notify(c, case, code):
    await c.execute("INSERT INTO notifications (tenant,phone,dedupe,text) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                    (case["tenant"], case["phone"], f"{case['id']}:{code}", say(code, case["language"], order_id=case["order_id"], amount=f"{case['amount_bdt']:,}")))


CASES = """SELECT r.*, o.item, o.qty, o.status AS order_status, o.payment, o.order_date, e.text AS message, e.sent_at
    FROM refund_cases r JOIN orders o ON o.tenant=r.tenant AND o.order_id=r.order_id JOIN events e ON e.tenant=r.tenant AND e.event_id=r.event_id"""


async def queue(u: User) -> dict:
    async with db.staff(u.brands) as c:
        return {
            "pending": await rows(c, CASES + " WHERE r.state='pending_approval' ORDER BY r.created_at"),
            "stuck": await rows(c, CASES + " WHERE r.state='needs_human' ORDER BY r.updated_at"),
            "moving": await rows(c, CASES + " WHERE r.state IN ('approved','sending') ORDER BY r.updated_at"),
            "done": await rows(c, CASES + " WHERE r.state IN ('paid','rejected') ORDER BY r.updated_at DESC LIMIT 15"),
            "handovers": await rows(c, "SELECT h.*, e.text FROM handovers h JOIN events e USING (tenant, event_id) WHERE h.state='open' ORDER BY h.created_at DESC LIMIT 50"),
        }


async def trace(u: User, *, event_id=None, tenant=None, case_id=None) -> dict:
    """The whole story of one reply or refund: who or what decided, from which inputs, when."""
    async with db.staff(u.brands) as c:
        case = await one(c, CASES + " WHERE r.id::text=%s", case_id) if case_id else await one(c, CASES + " WHERE r.tenant=%s AND r.event_id=%s", tenant, event_id)
        if case:
            tenant, event_id = case["tenant"], event_id or case["event_id"]
        ev = await one(c, "SELECT tenant,event_id,phone,seq,text,sent_at,received_at,finished_at,latency_ms,understanding,response,(SELECT a->>'mime' FROM jsonb_array_elements(attachments) a WHERE a->>'type'='image' LIMIT 1) AS image FROM events WHERE tenant=%s AND event_id=%s", tenant, event_id)
        if not ev:
            raise HTTPException(404, "Not found")
        cid = case["id"] if case else None
        return {"event": ev, "case": case,
                "audit": await rows(c, "SELECT * FROM audit_log WHERE (tenant=%s AND event_id=%s) OR case_id=%s ORDER BY id", tenant, event_id, cid),
                "attempts": await rows(c, "SELECT at,step,outcome,detail FROM refund_attempts WHERE case_id=%s ORDER BY id", cid),
                "llm": await rows(c, "SELECT at,purpose,provider,model,prompt_version,ok,error,tokens_in,tokens_out,cost_usd::float8 AS cost_usd,latency_ms FROM llm_calls WHERE tenant=%s AND event_id=%s ORDER BY id", tenant, event_id)}
