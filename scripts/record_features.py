"""More clips of the running product, for media/feature-demo.mp4. Same demo stack and rules as record.py.

  uv run --with playwright python scripts/record_features.py [clip ...]
The dark panel in some clips prints what this script really sent and received, as it happens.
"""
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import psycopg
from playwright.sync_api import sync_playwright
from record import DB, EXTRAS, FIX, OUT, B, Cam, demo, fresh

DC = ["docker", "compose", "-p", "demo", "-f", "docker-compose.yml", "-f", "docker-compose.demo.yml"]
PANEL = """([title, lines]) => { let b = document.getElementById('_term'); if (!b) { b = document.createElement('div'); b.id = '_term';
 b.style.cssText = 'pointer-events:none;position:fixed;right:24px;bottom:24px;width:660px;z-index:9000;background:#0b1512f7;color:#d9efe5;border-radius:12px;padding:14px 18px 16px;font:13.5px/1.65 ui-monospace,Menlo,monospace;box-shadow:0 18px 50px #0006;white-space:pre-wrap'; document.documentElement.append(b); }
 b.replaceChildren(); const h = document.createElement('div'); h.textContent = title; h.style.cssText = 'color:#7fae9b;font-size:12px;margin-bottom:6px'; b.append(h);
 for (const l of lines) { const d = document.createElement('div'); d.textContent = l; if (l.startsWith('$') || l.startsWith('>')) d.style.color = '#fff'; if (/kill|unavailable/.test(l)) d.style.color = '#ffb4a2'; if (/same reply|PASS|paid once|no duplicate/i.test(l)) d.style.color = '#8ff0c0'; b.append(d); } }"""


def sql(q, *a):
    with psycopg.connect(DB) as c:
        c.execute(q, a)


def ready():
    for _ in range(120):
        try:
            if httpx.get(B + "/healthz", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(.5)
    raise SystemExit("the app did not come back")


def say(c, text):
    """Type, send, and wait for the reply itself, which can come too fast to see the typing dots."""
    n = c.p.locator(".bubble.them").count()
    c.type(text)
    c.click("#f .go")
    c.p.wait_for_function("n => document.querySelectorAll('.bubble.them').length > n && !document.querySelector('.typing')", arg=n, timeout=30000)
    c.mark("answer")


def send(tenant, phone, seq, text, ago, eid=None):
    return {"event_id": eid or "demo-" + str(uuid.uuid4()), "tenant": tenant, "from": phone, "seq": seq, "text": text,
            "sent_at": (datetime.now(UTC) - timedelta(seconds=ago)).isoformat()}


def order(p, br):
    """The second message arrives first, then one of them is delivered three more times."""
    from concurrent.futures import ThreadPoolExecutor
    ph = "+8801711000003"
    fresh(("bytekart", ph))
    p.goto(B + "/audit")
    p.wait_for_timeout(600)
    a = send("bytekart", ph, 1, "cancel my monitor order ORD-2001", 30)
    b = send("bytekart", ph, 2, "actually don't cancel, just change the address to House 7, Road 11, Banani", 5)
    post = lambda e: httpx.post(B + "/webhook", json=e, timeout=40).json()  # noqa: E731
    lines = []

    def show(*new, wait=900):
        lines.extend(new)
        p.evaluate(PANEL, ["Messages as they reach the webhook", lines])
        p.wait_for_timeout(wait)

    with Cam(p, "order") as c, ThreadPoolExecutor(4) as ex:
        show(wait=700)
        fb = ex.submit(post, b)
        show("> arrives first:  message 2", '  "actually don\'t cancel, just change the address…"', wait=1000)
        fa = ex.submit(post, a)
        show("> arrives second: message 1", '  "cancel my monitor order ORD-2001"', wait=100)
        while not (fa.done() and fb.done()):
            p.wait_for_timeout(100)
        rb = fb.result()
        c.mark("answered")
        show("", "Actions: " + "; ".join(f"{x['type']} {x['outcome']}".replace("_", " ") for r in (fa.result(), rb) for x in r.get("actions", [])), wait=5200)
        again = [ex.submit(post, b) for _ in range(3)]
        show("", "> message 2 is delivered 3 more times", wait=300)
        while not all(f.done() for f in again):
            p.wait_for_timeout(60)
        same = all(f.result()["reply"] == rb["reply"] for f in again)
        assert same
        with psycopg.connect(DB) as d:
            n = d.execute("SELECT count(*) FROM events WHERE tenant='bytekart' AND phone=%s", (ph,)).fetchone()[0]
        c.mark("duplicates")
        show(f"  the same reply each time, {n} messages stored", wait=1000)
        p.wait_for_timeout(4200)
    print(a["text"], fa.result(), rb, sep="\n")


def login(br, name, size):
    ctx = br.new_context(viewport=size, device_scale_factor=2)
    ctx.add_init_script(EXTRAS)
    q = ctx.new_page()
    q.goto(B + "/login")
    q.fill("#n", name)
    q.fill("#p", name + "-local")
    q.click("button.go")
    q.wait_for_url("**/approvals")
    return q


def race(p, br):
    """Two people press Approve on the same refund at the same moment."""
    fresh(("aurora", "+8801711000001"))
    demo(p, "aurora|01711000001")
    with Cam(p, "_setup") as c:
        p.set_input_files("#photo", str(FIX / "saree-torn.jpg"))
        say(c, "Saree ta chhera eseche. Refund chai")
    (OUT / "_setup.mp4").unlink()
    two = [login(br, n, {"width": 640, "height": 720}) for n in ("rina", "karim")]
    for q in two:
        q.locator(".case button.go").first.wait_for()
        q.wait_for_timeout(500)
    with Cam(two[0], "_l") as a, Cam(two[1], "_r") as b:
        a.at = b.at = (320, 300)
        two[0].wait_for_timeout(1600)
        for c in (a, b):
            c.move(".case button.go")
        two[0].wait_for_timeout(900)
        a.mark("click")
        for q in two:
            q.mouse.down()
        for q in two:
            q.mouse.up()
        for q in two:
            q.wait_for_url("**msg=**")
        two[0].wait_for_timeout(6500)
        print([q.locator("main").inner_text()[:260] for q in two])
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", OUT / "_l.mp4", "-i", OUT / "_r.mp4", "-filter_complex",
                    "[0]pad=iw+4:ih:0:0:0x0b1512[l];[l][1]hstack=shortest=1,scale=2560:1440[v]", "-map", "[v]", "-c:v", "libx264", "-crf", "14", OUT / "race.mp4"], check=True)
    for f in ("_l", "_r"):
        (OUT / f"{f}.mp4").unlink()
    for q in two:
        q.context.close()


def switch(p, br):
    """An admin turns cancellations off, and the next cancel request goes to a person."""
    ph = "+8801711000001"
    fresh(("greenleaf", ph))
    sql("UPDATE orders SET status='placed' WHERE tenant='greenleaf' AND order_id='ORD-2003'")
    sql("UPDATE tenants SET switches=jsonb_set(switches,'{cancel}','true') WHERE id='greenleaf'")
    p.goto(B + "/policies")
    p.wait_for_timeout(500)
    b = "form[action='/switches/greenleaf/cancel'] button"
    p.locator(b).evaluate("e => scrollTo(0, e.getBoundingClientRect().top + scrollY - 420)")
    p.wait_for_timeout(300)
    try:
        with Cam(p, "switch") as c:
            p.wait_for_timeout(1200)
            c.click(b)
            p.wait_for_load_state()
            p.locator(b).evaluate("e => scrollTo(0, e.getBoundingClientRect().top + scrollY - 420)")
            c.mark("off")
            p.wait_for_timeout(2200)
            demo(p, "greenleaf|01711000001")
            c.mark("chat")
            say(c, "Amar modhur order ta cancel koren")
            p.wait_for_timeout(5200)
            print(p.locator("#chat").inner_text(), p.locator("#trace").inner_text())
    finally:
        sql("UPDATE tenants SET switches=jsonb_set(switches,'{cancel}','true') WHERE id='greenleaf'")


def policy(p, br):
    """The shop changes its return window, and the very next answer uses it."""
    fresh(("aurora", "+8801711000002"))
    sql("DELETE FROM policies WHERE tenant='aurora' AND version>2")
    with psycopg.connect(DB) as d:
        body, rules = d.execute("SELECT body, jsonb_pretty(jsonb_set(rules,'{returns,days}','14')) FROM policies WHERE tenant='aurora' AND version=2").fetchone()
    assert body.count("10 days") == 1
    body = body.replace("10 days", "14 days")
    q = "kurti ta return korbo, koto din er moddhe korte hobe?"
    demo(p, "aurora|01711000002")
    try:
        with Cam(p, "policy") as c:
            p.wait_for_timeout(300)
            say(c, q)
            p.wait_for_timeout(3000)
            c.click(".side a[href='/policies']")
            p.wait_for_load_state()
            p.wait_for_timeout(500)
            c.mark("form")
            p.locator("#t").evaluate("e => scrollTo({top: e.getBoundingClientRect().top + scrollY - 130, behavior: 'smooth'})")
            p.wait_for_timeout(900)
            p.fill("#e", (datetime.now(UTC) + timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M"))
            p.wait_for_timeout(300)
            p.fill("#b", body)
            p.locator("#b").evaluate("e => { const i = e.value.indexOf('14 days'); e.focus(); e.setSelectionRange(i, i + 7) }")
            p.wait_for_timeout(1500)
            p.fill("#r", rules)
            p.locator("#r").evaluate("e => { const i = e.value.indexOf('\"days\": 14'); e.focus(); e.setSelectionRange(i, i + 10) }")
            p.wait_for_timeout(1500)
            c.click("form.card .go")
            p.wait_for_load_state()
            p.wait_for_timeout(2400)
            c.mark("published")
            demo(p, "aurora|01711000002")
            say(c, q)
            p.wait_for_timeout(4800)
            print(p.locator("#chat").inner_text(), p.locator("#trace").inner_text())
    finally:
        sql("DELETE FROM policies WHERE tenant='aurora' AND version>2")


def nomodel(p, br):
    """Every model switched off: status still works, the rest goes to a person."""
    fresh(("aurora", "+8801711000001"))
    with tempfile.NamedTemporaryFile("w", suffix=".yml") as f:
        f.write('services: {app: {environment: {DISABLE_PROVIDERS: "openai,groq,anthropic"}}}\n')
        f.flush()
        subprocess.run([*DC, "-f", f.name, "up", "-d", "--wait", "app"], check=True, capture_output=True)
    try:
        ready()
        demo(p, "aurora|01711000001")
        p.evaluate(PANEL, ["Service restarted with every model switched off", ["$ DISABLE_PROVIDERS=openai,groq,anthropic"]])
        with Cam(p, "nomodel") as c:
            p.wait_for_timeout(1600)
            p.evaluate("document.getElementById('_term').animate([{opacity:1},{opacity:0}],{duration:400,fill:'forwards'})")
            say(c, "amar order kothay?")
            p.wait_for_timeout(3000)
            say(c, "saree ta ki dhuye pora jabe?")
            p.wait_for_timeout(5000)
            print(p.locator("#chat").inner_text(), p.locator("#trace").inner_text())
    finally:
        subprocess.run([*DC, "up", "-d", "--wait", "app"], check=True, capture_output=True)
        ready()


def kill(p, br):
    """The crash drill with its own log on screen."""
    sql("DELETE FROM refund_attempts WHERE case_id IN (SELECT id FROM refund_cases WHERE event_id LIKE 'drill-%%')")
    sql("DELETE FROM refund_cases WHERE event_id LIKE 'drill-%%'")
    subprocess.run([*DC, "restart", "payments"], check=True, capture_output=True)
    p.goto(B + "/approvals")
    p.wait_for_timeout(600)
    log = Path(tempfile.mkdtemp(), "log")
    with Cam(p, "kill") as c, log.open("w") as f:
        lines = ["$ python scripts/crash_drill.py"]
        p.evaluate(PANEL, ["Terminal", lines])
        d = subprocess.Popen([sys.executable, "-u", "scripts/crash_drill.py", "--project", "demo"], stdout=f, stderr=f)
        while True:
            over = d.poll() is not None
            new = lines[:1] + [x[:78] for x in log.read_text().splitlines() if x.strip()]
            if new != lines:
                lines = new
                p.evaluate(PANEL, ["Terminal", lines[-14:]])
                c.mark(lines[-1][:40])
            if over:
                break
            p.wait_for_timeout(120)
        p.wait_for_timeout(6500)
    print(log.read_text())
    assert d.returncode == 0


CLIPS = [order, race, switch, policy, nomodel, kill]
if __name__ == "__main__":
    want = sys.argv[1:] or [f.__name__ for f in CLIPS]
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--force-color-profile=srgb", "--force-device-scale-factor=2"])
        pg = login(br, "ops", {"width": 1280, "height": 720})
        for f in CLIPS:
            if f.__name__ in want:
                f(pg, br)
        br.close()
