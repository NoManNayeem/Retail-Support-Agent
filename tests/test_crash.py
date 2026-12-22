"""Real processes, real kill -9. The provider here freezes at a chosen moment so the kill always lands mid-refund."""
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).parent.parent
pytestmark = pytest.mark.usefixtures("clean")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(check, seconds=25):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if v := check():
                return v
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise AssertionError("timed out")


class FreezingProvider:
    def __init__(self):
        self.done, self.keys, self.mode, self.hit = [], {}, None, threading.Event()
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def out(self, body):
                d = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(d)))
                self.end_headers()
                self.wfile.write(d)

            def do_GET(self):
                from urllib.parse import parse_qsl, urlparse
                q = dict(parse_qsl(urlparse(self.path).query))
                self.out({"refunds": [r for r in me.done if all(r[k] == v for k, v in q.items())]})

            def do_POST(self):
                rec, key = json.loads(self.rfile.read(int(self.headers["Content-Length"]))), self.headers["Idempotency-Key"]
                mode, me.mode = me.mode, None
                if mode != "before_paying" and key not in me.keys:
                    me.keys[key] = {**rec, "refund_id": key}
                    me.done.append(me.keys[key])
                if mode:
                    me.hit.set()
                    time.sleep(8)
                    return
                self.out(me.keys[key])

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"


def start(provider_url):
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"], cwd=ROOT,
                            env={**os.environ, "PAYMENTS_URL": provider_url, "PAYMENT_TIMEOUT_S": "2", "REFUND_LEASE_S": "5"})
    base = f"http://127.0.0.1:{port}"
    wait(lambda: httpx.get(base + "/healthz").status_code == 200)
    return proc, base


def big_case(sql, order, phone, amount, tenant="aurora"):
    sql("INSERT INTO events (tenant,event_id,phone,seq,sent_at,payload_hash,text,state) VALUES (%s,%s,%s,1,now(),'h','t','done')", tenant, order, phone)
    return str(sql("INSERT INTO refund_cases (tenant,order_id,phone,amount_bdt,reason,state,policy_version,event_id,idem_key) VALUES (%s,%s,%s,%s,'damaged','pending_approval',2,%s,%s) RETURNING id",
                   tenant, order, phone, amount, order, f"refund:{tenant}:{order}")[0]["id"])


def approve(base, cid):
    r = httpx.post(f"{base}/api/approvals/{cid}", json={"action": "approve"}, auth=("ops", "p"))
    assert r.status_code == 200, r.text


def state(sql, cid):
    return sql("SELECT state FROM refund_cases WHERE id=%s", cid)[0]["state"]


@pytest.mark.parametrize("moment,witness,final,paid", [
    ("after_paying", False, "paid", 1),
    ("before_paying", True, "paid", 1),
    ("before_paying", False, "needs_human", 0),
])
def test_kill_mid_refund(sql, moment, witness, final, paid):
    p = FreezingProvider()
    proc, base = start(p.url)
    try:
        if witness:
            w = big_case(sql, "ORD-1003", "+8801768202938", 20400)
            approve(base, w)
            wait(lambda: state(sql, w) == "paid")
        cid = big_case(sql, "ORD-2001", "+8801711000001", 6800)
        p.mode = moment
        approve(base, cid)
        assert p.hit.wait(10)
        proc.send_signal(signal.SIGKILL)
        proc.wait()
        assert state(sql, cid) == "sending"
        proc, base = start(p.url)
        wait(lambda: state(sql, cid) not in ("sending", "approved"))
        assert state(sql, cid) == final
        assert sum(r["order_id"] == "ORD-2001" for r in p.done) == paid
    finally:
        proc.kill()
        proc.wait()
