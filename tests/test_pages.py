"""The staff pages and API over HTTP: who may see and do what. No model is called."""
import json
import re

import httpx
import pytest

from app.main import app

pytestmark = pytest.mark.usefixtures("clean", "pool")


def client(name=None):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t", auth=(name, "p") if name else None)


async def sign_in(c, name):
    assert (await c.post("/login", data={"name": name, "password": "p"})).status_code == 303
    return re.search(r'name="token" value="([^"]+)"', (await c.get("/approvals")).text)[1]


def case(sql, tenant, order, phone, amount):
    sql("INSERT INTO events (tenant,event_id,phone,seq,sent_at,payload_hash,text,state) VALUES (%s,%s,%s,1,now(),'h','t','done')", tenant, order, phone)
    return str(sql("INSERT INTO refund_cases (tenant,order_id,phone,amount_bdt,reason,state,policy_version,event_id,idem_key) VALUES (%s,%s,%s,%s,'damaged','pending_approval',1,%s,%s) RETURNING id",
                   tenant, order, phone, amount, order, f"refund:{tenant}:{order}")[0]["id"])


@pytest.mark.parametrize("path", ["/approvals", "/audit", "/dashboard", "/policies", "/demo", "/demo/phone/aurora/01711000001", "/api/approvals", "/api/metrics", "/api/notifications/aurora/01711000001", "/api/audit/aurora/e01"])
async def test_nothing_is_visible_without_signing_in(path):
    async with client() as c:
        assert (await c.get(path)).status_code == 401
        r = await c.get(path, headers={"accept": "text/html"})
        assert r.status_code == 303 and r.headers["location"] == "/login"


async def test_wrong_password_is_refused():
    async with client() as c:
        r = await c.post("/login", data={"name": "ops", "password": "wrong"})
        assert r.status_code != 303 and "set-cookie" not in r.headers


async def test_a_person_sees_and_decides_only_their_shops(sql):
    mine, other = case(sql, "aurora", "ORD-2001", "+8801711000001", 6800), case(sql, "bytekart", "ORD-2001", "+8801711000003", 24500)
    async with client("karim") as c:  # Aurora only
        q = json.dumps((await c.get("/api/approvals")).json())
        assert mine in q and other not in q and "24500" not in q
        assert (await c.post(f"/api/approvals/{other}", json={"action": "approve"})).status_code == 404
        assert (await c.get(f"/audit/case/{other}")).status_code == 404
        assert (await c.get("/demo/phone/bytekart/01711000003")).status_code == 404
        assert (await c.get("/demo/phone/aurora/01711000001")).status_code == 200
        assert "24,500" not in (await c.get("/dashboard")).text
    assert sql("SELECT state FROM refund_cases WHERE id=%s", other)[0]["state"] == "pending_approval"


async def test_second_approver_is_told_who_decided(sql):
    cid = case(sql, "aurora", "ORD-2001", "+8801711000001", 6800)
    async with client("rina") as a, client("karim") as b:
        assert (await a.post(f"/api/approvals/{cid}", json={"action": "approve"})).status_code == 200
        r = await b.post(f"/api/approvals/{cid}", json={"action": "approve"})
        assert r.status_code == 409 and "rina" in r.json()["by"]


async def test_forms_need_their_token(sql):
    cid = case(sql, "aurora", "ORD-2001", "+8801711000001", 6800)
    async with client() as c:
        token = await sign_in(c, "rina")
        assert (await c.post(f"/approvals/{cid}", data={"action": "approve", "token": "forged"})).status_code == 403
        assert (await c.post(f"/approvals/{cid}", data={"action": "approve", "token": token})).status_code == 303
    assert sql("SELECT decided_by FROM refund_cases WHERE id=%s", cid)[0]["decided_by"] == "human:rina"


async def test_only_an_admin_changes_policies_and_switches(sql):
    case(sql, "aurora", "ORD-2001", "+8801711000001", 6800)
    async with client() as c:
        token = await sign_in(c, "rina")
        assert (await c.post("/switches/aurora/cancel", data={"token": token})).status_code == 403
        assert (await c.post("/policies", data={"token": token, "tenant": "aurora", "effective_from": "2027-01-01T00:00", "body": "x", "rules": "{}"})).status_code == 403
    assert sql("SELECT switches->>'cancel' AS on FROM tenants WHERE id='aurora'")[0]["on"] == "true"


async def test_an_admin_publishes_a_dated_policy_and_flips_a_switch(sql):
    case(sql, "aurora", "ORD-2001", "+8801711000001", 6800)
    async with client() as c:
        token = await sign_in(c, "ops")
        rules = json.dumps(sql("SELECT rules FROM policies WHERE tenant='aurora' ORDER BY version DESC LIMIT 1")[0]["rules"])
        try:
            bad = await c.post("/policies", data={"token": token, "tenant": "aurora", "effective_from": "2027-01-01T00:00", "body": "New", "rules": '{"cancel": "yes"}'})
            assert bad.status_code == 422
            assert (await c.post("/policies", data={"token": token, "tenant": "aurora", "effective_from": "2027-01-01T00:00", "body": "New", "rules": rules})).status_code == 303
            new = sql("SELECT version, created_by, effective_from AT TIME ZONE 'Asia/Dhaka' AS at FROM policies WHERE tenant='aurora' ORDER BY version DESC LIMIT 1")[0]
            assert new["version"] == 3 and new["created_by"] == "ops" and str(new["at"]) == "2027-01-01 00:00:00"
        finally:
            sql("DELETE FROM policies WHERE tenant='aurora' AND version>2")
        assert (await c.post("/switches/aurora/cancel", data={"token": token})).status_code == 303
    assert sql("SELECT switches->>'cancel' AS on FROM tenants WHERE id='aurora'")[0]["on"] == "false"
    assert {r["action"] for r in sql("SELECT action FROM audit_log WHERE actor LIKE '%%ops%%'")} >= {"policy:published", "switch:cancel"}


async def test_customer_text_cannot_run_as_code(sql):
    case(sql, "aurora", "ORD-2001", "+8801711000001", 6800)
    sql("UPDATE events SET text='<script>alert(1)</script>'")
    async with client("ops") as c:
        for path in ("/approvals", "/audit", "/audit/aurora/ORD-2001"):
            t = (await c.get(path)).text
            assert "<script>alert" not in t and "&lt;script&gt;alert" in t
