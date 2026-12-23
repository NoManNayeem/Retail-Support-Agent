import asyncio
import base64
import hashlib
import hmac
import json
import logging
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import dashboard, db, staff
from app.brands import ICONS
from app.config import settings
from app.db import one, rows
from app.llm.chain import Brain
from app.models import EventIn
from app.policy import DHAKA
from app.process import BRANDS, EventConflict, Processor
from app.refunds import RefundWorker
from ingest.clean import normalise_phone

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("web")
HERE = Path(__file__).parent
pages = Jinja2Templates(HERE / "templates")
pages.env.filters["when"] = lambda d: d.astimezone(DHAKA).strftime("%d %b, %H:%M:%S") if d else "-"
pages.env.filters["pretty"] = lambda v: json.dumps(v, ensure_ascii=False, indent=2, default=str)
# "<" is escaped so data can never close the script tag it sits in
pages.env.filters["tojson_safe"] = lambda v: Markup(json.dumps(v, default=lambda d: d.isoformat() if isinstance(d, datetime) else str(d)).replace("<", "\\u003c"))
pages.env.filters["mask"] = lambda p: p[:6] + "****" + p[-3:] if p else ""
worker = RefundWorker()
brain = Brain()
processor = Processor(brain, on_refund=worker.wake.set)
User = staff.User


async def recovery_loop():
    while True:
        try:
            await processor.recover()
            await dashboard.push_alerts()
        except Exception:
            log.exception("recovery loop")
        # Quick checks just after a start, when a crash may have left work; then rarely, so the database can sleep.
        await asyncio.sleep(10 if asyncio.get_running_loop().time() - recovery_loop.began < 120 else 240)


async def keep_awake():
    """Free hosting stops a quiet service after 15 minutes, and the payment mock forgets every refund when it stops."""
    async with httpx.AsyncClient(timeout=60) as c:
        while True:
            for url in settings.keep_awake:
                try:
                    await c.get(url)
                except httpx.HTTPError as e:
                    log.warning("keep awake: %s %s", url, type(e).__name__)
            await asyncio.sleep(600)


@asynccontextmanager
async def lifespan(_):
    if not settings.session_secret:
        raise RuntimeError("SESSION_SECRET is required")
    await db.pool.open(wait=True, timeout=60)
    recovery_loop.began = asyncio.get_running_loop().time()
    tasks = [asyncio.create_task(worker.run()), asyncio.create_task(recovery_loop())]
    if settings.keep_awake:
        tasks.append(asyncio.create_task(keep_awake()))
    yield
    for t in tasks:
        t.cancel()
    await db.pool.close()


app = FastAPI(title="Retail support agent", lifespan=lifespan, docs_url="/docs", redoc_url=None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
SORRY = ("We could not process your message right now. Nothing was changed. Please send it again in a minute. / "
         "এই মুহূর্তে মেসেজটি নেওয়া যায়নি। কিছু বদলানো হয়নি। এক মিনিট পর আবার পাঠান।")


@app.middleware("http")
async def headers(request: Request, call_next):
    if int(request.headers.get("content-length") or 0) > 9_000_000:
        return JSONResponse({"error": "too large"}, 413)
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "same-origin"
    if not request.url.path.startswith("/docs"):
        r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"
    return r


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    if exc.status_code == 401 and "text/html" in request.headers.get("accept", ""):
        return RedirectResponse("/login", 303)
    return JSONResponse({"error": exc.detail}, exc.status_code)


# ---------- customer side ----------
@app.post("/webhook")
async def webhook(request: Request):
    body = await request.body()
    if len(body) > 9_000_000:
        return JSONResponse({"error": "too large"}, 413)
    if settings.webhook_secret:
        want = hmac.new(settings.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(want, request.headers.get("x-signature-256", "")):
            return JSONResponse({"error": "bad signature"}, 401)
    try:
        ev = EventIn.model_validate_json(body)
    except ValidationError as e:
        return JSONResponse({"error": "invalid event", "fields": [".".join(map(str, x["loc"])) or "body" for x in e.errors()]}, 422)
    phone = normalise_phone(ev.from_)
    if not phone or ev.sent_at.tzinfo is None:
        return JSONResponse({"error": "invalid event", "fields": ["from" if not phone else "sent_at"]}, 422)
    if "\x00" in ev.text or "\x00" in ev.event_id:
        return JSONResponse({"error": "invalid event", "fields": ["text"]}, 422)
    try:
        # shielded: if the sender hangs up, the message still finishes and a resend gets the stored answer
        return await asyncio.shield(asyncio.create_task(processor.handle(ev, phone)))
    except EventConflict:
        return JSONResponse({"error": "event_id was already used for a different message"}, 409)
    except Exception:
        log.exception("could not process event=%s", ev.event_id)
        return JSONResponse({"event_id": ev.event_id, "error": "temporarily unavailable", "retry": True, "reply": SORRY}, 503, headers={"Retry-After": "30"})


@app.get("/healthz")
async def healthz():
    try:
        async with db.staff(list(BRANDS)) as c:
            r = await one(c, "SELECT (SELECT count(DISTINCT tenant) FROM policies) AS brands, EXISTS(SELECT 1 FROM orders) AS orders")
        if r["brands"] != len(BRANDS) or not r["orders"]:
            return JSONResponse({"ok": False, "database": "not loaded"}, 503)
    except Exception:
        return JSONResponse({"ok": False, "database": "down"}, 503)
    return {"ok": True, "version": settings_version()}


@app.get("/livez")
async def livez():
    """For the uptime monitor: does not touch the database, so Neon can sleep."""
    return {"ok": True}


def settings_version() -> str:
    import os
    return os.environ.get("RENDER_GIT_COMMIT", "local")[:12]


# ---------- sign in ----------
def page(request, name, user=None, status=200, **kw):
    return pages.TemplateResponse(request, name, {"user": user, "brands": BRANDS, "brand_icons": ICONS, **kw}, status_code=status)


@app.get("/", include_in_schema=False)
async def home():
    return RedirectResponse("/approvals", 303)


@app.get("/login", response_class=HTMLResponse, include_in_schema=False)
async def login_page(request: Request):
    return page(request, "login.html")


@app.post("/login", include_in_schema=False)
async def login(request: Request, name: str = Form(), password: str = Form()):
    u = staff.check_password(name, password)
    if not u:
        return page(request, "login.html", status=401, error="Wrong name or password.")
    r = RedirectResponse("/approvals", 303)
    r.set_cookie(staff.COOKIE, staff.signer.dumps({"u": u.name, "c": secrets.token_urlsafe(16)}), httponly=True, secure=settings.cookie_secure, samesite="strict", max_age=8 * 3600)
    return r


@app.post("/logout", include_in_schema=False)
async def logout():
    r = RedirectResponse("/login", 303)
    r.delete_cookie(staff.COOKIE)
    return r


def csrf(user: User, token: str):
    if not hmac.compare_digest(user.csrf or "-", token or ""):
        raise HTTPException(403, "This page expired. Reload it and try again.")


# ---------- approvals ----------
@app.get("/approvals", response_class=HTMLResponse, include_in_schema=False)
async def approvals_page(request: Request, msg: str = "", user: User = Depends(staff.current)):
    return page(request, "approvals.html", user, q=await staff.queue(user), msg=msg[:200])


@app.post("/approvals/{case_id}", include_in_schema=False)
async def approvals_form(case_id: str, action: str = Form(), note: str = Form(""), token: str = Form(), user: User = Depends(staff.current)):
    csrf(user, token)
    code, out = await act_on_case(user, case_id, action, note)
    text = {200: "Saved.", 409: f"Already handled: {out.get('state', 'no longer waiting')} {('by ' + out['by'].removeprefix('human:')) if out.get('by') else ''}. Your click changed nothing.",
            422: "Enter the provider reference or evidence you checked."}.get(code, "Not found.")
    from urllib.parse import quote
    return RedirectResponse(f"/approvals?msg={quote(text)}", 303)


async def act_on_case(user, case_id, action, note):
    try:
        import uuid
        uuid.UUID(case_id)
    except ValueError:
        return 404, {"result": "not_found"}
    if action in ("approve", "reject"):
        code, out = await staff.decide(user, case_id, action, note)
    elif action in ("mark_paid", "retry"):
        code, out = await staff.resolve(user, case_id, action, note)
    else:
        raise HTTPException(422, "Unknown action")
    worker.wake.set()
    return code, out


class CaseAction(BaseModel):
    action: str
    note: str = ""


@app.get("/api/approvals")
async def api_queue(user: User = Depends(staff.current)):
    return await staff.queue(user)


@app.post("/api/approvals/{case_id}")
async def api_decide(case_id: str, body: CaseAction, user: User = Depends(staff.current)):
    if not user.via_api:
        raise HTTPException(403, "Use HTTP Basic sign-in for the API")
    code, out = await act_on_case(user, case_id, body.action, body.note)
    return JSONResponse(out, code)


@app.post("/handovers/{hid}/close", include_in_schema=False)
async def close_handover(hid: str, token: str = Form(), user: User = Depends(staff.current)):
    csrf(user, token)
    async with db.staff(user.brands) as c:
        h = await one(c, "UPDATE handovers SET state='closed', closed_by=%s, closed_at=now() WHERE id::text=%s AND state='open' RETURNING *", user.name, hid)
        if h:
            await c.execute("INSERT INTO audit_log (tenant,phone,event_id,order_id,actor_type,actor,action) VALUES (%s,%s,%s,%s,'human',%s,'handover:closed')", (h["tenant"], h["phone"], h["event_id"], h["order_id"], user.name))
    return RedirectResponse("/approvals", 303)


# ---------- audit ----------
@app.get("/audit", response_class=HTMLResponse, include_in_schema=False)
async def audit_page(request: Request, user: User = Depends(staff.current)):
    async with db.staff(user.brands) as c:
        recent = await rows(c, "SELECT tenant,event_id,phone,seq,received_at,text,response,state,latency_ms FROM events ORDER BY received_at DESC LIMIT 60")
    return page(request, "audit.html", user, recent=recent)


@app.get("/audit/case/{case_id}", response_class=HTMLResponse, include_in_schema=False)
async def audit_case(request: Request, case_id: str, user: User = Depends(staff.current)):
    return page(request, "trace.html", user, **await staff.trace(user, case_id=case_id))


@app.get("/audit/{tenant}/{event_id:path}", response_class=HTMLResponse, include_in_schema=False)
async def audit_event(request: Request, tenant: str, event_id: str, user: User = Depends(staff.current)):
    return page(request, "trace.html", user, **await staff.trace(user, tenant=tenant, event_id=event_id))


@app.get("/api/audit/{tenant}/{event_id:path}")
async def api_audit(tenant: str, event_id: str, user: User = Depends(staff.current)):
    return await staff.trace(user, tenant=tenant, event_id=event_id)


@app.get("/photo/{tenant}/{event_id:path}", include_in_schema=False)
async def photo(tenant: str, event_id: str, user: User = Depends(staff.current)):
    async with db.staff(user.brands) as c:
        r = await one(c, "SELECT a->>'data_b64' AS b, a->>'mime' AS m FROM events, jsonb_array_elements(attachments) a WHERE tenant=%s AND event_id=%s AND a->>'type'='image' LIMIT 1", tenant, event_id)
    if not r or r["m"] not in ("image/jpeg", "image/png", "image/webp"):
        raise HTTPException(404, "No photo")
    return Response(base64.b64decode(r["b"]), media_type=r["m"])


# ---------- dashboard and demo ----------
@app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
async def dashboard_page(request: Request, hours: int = 24, user: User = Depends(staff.current)):
    hours = hours if hours in (1, 24, 168) else 24
    return page(request, "dashboard.html", user, hours=hours, **await dashboard.metrics(user.brands, hours))


@app.get("/api/metrics")
async def api_metrics(hours: int = 24, user: User = Depends(staff.current)):
    return await dashboard.metrics(user.brands, max(1, min(hours, 720)))


@app.get("/demo", response_class=HTMLResponse, include_in_schema=False)
async def demo_page(request: Request, user: User = Depends(staff.current)):
    return page(request, "demo.html", user)


@app.get("/demo/phone/{tenant}/{phone}", response_class=HTMLResponse, include_in_schema=False)
async def phone_page(request: Request, tenant: str, phone: str, user: User = Depends(staff.current)):
    """Only the customer's side of the chat, the way it looks on a phone."""
    if tenant not in user.brands or not normalise_phone(phone):
        raise HTTPException(404, "Not found")
    return page(request, "phone.html", user, tenant=tenant, phone=phone)


@app.get("/api/notifications/{tenant}/{phone}")
async def notifications(tenant: str, phone: str, after: int = 0, user: User = Depends(staff.current)):
    async with db.staff(user.brands) as c:
        return await rows(c, "SELECT id, text, created_at FROM notifications WHERE tenant=%s AND phone=%s AND id>%s ORDER BY id LIMIT 20", tenant, normalise_phone(phone), after)


@app.get("/api/next-seq/{tenant}/{phone}")
async def next_seq(tenant: str, phone: str, user: User = Depends(staff.current)):
    """For the demo page only. A real channel numbers its own messages."""
    async with db.staff(user.brands) as c:
        return await one(c, "SELECT coalesce(max(seq),0)+1 AS seq FROM events WHERE tenant=%s AND phone=%s", tenant, normalise_phone(phone))


# ---------- policies ----------
class ChangeRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    statuses: list[str]
    payments: list[str] | None


class Sale(BaseModel):
    model_config = ConfigDict(extra="forbid")
    match: str = Field(min_length=2)
    months: list[int]


class ReturnRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool
    days: int | None = Field(ge=0, le=365)
    sale_days: int | None = Field(ge=0, le=365)
    sale_items: list[Sale]
    condition: str


class DamageRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refund: bool
    photo_required: bool
    report_within_hours: int | None = Field(ge=1, le=8760)


class DeliveryDays(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dhaka: tuple[int, int]
    outside: tuple[int, int]


class Rules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cancel: ChangeRule | None
    address_change: ChangeRule | None
    returns: ReturnRule | None
    damaged: DamageRule | None
    dead_on_arrival: DamageRule | None
    warranty_duration_may_be_stated: bool
    delivery_days: DeliveryDays | None


@app.get("/policies", response_class=HTMLResponse, include_in_schema=False)
async def policies_page(request: Request, msg: str = "", user: User = Depends(staff.current)):
    async with db.staff(user.brands) as c:
        found = await rows(c, "SELECT *, effective_from <= now() AS started FROM policies ORDER BY tenant, effective_from DESC, version DESC")
        switches = await rows(c, "SELECT id, name, switches FROM tenants ORDER BY id")
    return page(request, "policies.html", user, policies=found, switches=switches, msg=msg[:200])


@app.post("/policies", include_in_schema=False)
async def add_policy(tenant: str = Form(), effective_from: str = Form(), body: str = Form(), rules: str = Form(), token: str = Form(), user: User = Depends(staff.current)):
    csrf(user, token)
    staff.require_admin(user)
    if tenant not in user.brands:
        raise HTTPException(403, "Not your brand")
    try:
        parsed = Rules.model_validate_json(rules)
        start = datetime.fromisoformat(effective_from)
        start = start if start.tzinfo else start.replace(tzinfo=DHAKA)
    except (ValidationError, ValueError) as e:
        raise HTTPException(422, f"Check the rules and date: {str(e)[:400]}") from None
    async with db.staff(user.brands) as c:
        await c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("policy:" + tenant,))
        v = await one(c, "INSERT INTO policies (tenant,version,effective_from,body,rules,created_by) SELECT %s, max(version)+1, %s, %s, %s, %s FROM policies WHERE tenant=%s RETURNING version",
                      tenant, start, body[:20000], Jsonb(parsed.model_dump(mode="json")), user.name, tenant)
        await staff.audit(c, user, "policy:published", tenant=tenant, version=v["version"], inputs={"effective_from": start.isoformat()}, outcome={"version": v["version"]})
    return RedirectResponse(f"/policies?msg=Version+{v['version']}+saved.+It+applies+from+its+effective+date.", 303)


@app.post("/switches/{tenant}/{name}", include_in_schema=False)
async def flip(tenant: str, name: str, token: str = Form(), user: User = Depends(staff.current)):
    csrf(user, token)
    staff.require_admin(user)
    if name not in ("replies", "cancel", "address_change", "auto_refund", "payouts"):
        raise HTTPException(404, "No such switch")
    async with db.staff(user.brands) as c:
        r = await one(c, "UPDATE tenants SET switches = jsonb_set(switches, ARRAY[%s], to_jsonb(NOT (switches->>%s)::boolean)) WHERE id=%s RETURNING switches", name, name, tenant)
        if r:
            await staff.audit(c, user, "switch:" + name, tenant=tenant, outcome={"on": r["switches"][name]})
    worker.wake.set()
    return RedirectResponse("/policies", 303)
