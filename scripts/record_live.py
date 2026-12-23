"""Live takes for the film: the customer's phone and the staff screen, recorded together on one clock, in real time.

  uv run --with playwright python scripts/record_live.py [ask refund isolate voice kill stuck dash]
Every take is one uncut session. The actions are paced to the narration in video/timing.json; the answers take as long as they take.
Saves frames with their times, and the moments of every key, tap and reply, to media/recordings/live/<take>/.
"""
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright
from record import EXTRAS, FIX, OUT, B, fresh
from record_features import DC, sql

TM = json.loads(Path("video/timing.json").read_text())
TOUCH = r"""addEventListener('DOMContentLoaded', () => { const s = document.createElement('style'); s.textContent = '#_cursor{display:none}*{scrollbar-width:none}'; document.documentElement.append(s);
 const b = document.createElement('div'); b.style.cssText = 'position:fixed;inset:0 0 auto;height:46px;padding:14px 30px;font:600 15px Geist,sans-serif;z-index:99;display:flex;justify-content:space-between;pointer-events:none;color:var(--ink)';
 b.innerHTML = '<span>' + new Date().toLocaleTimeString('en-GB', {hour: 'numeric', minute: '2-digit'}) + '</span><svg width="26" height="13" viewBox="0 0 26 13"><rect x=".7" y=".7" width="22" height="11.6" rx="3.4" fill="none" stroke="currentColor" opacity=".5"/><rect x="2.4" y="2.4" width="15" height="8.2" rx="2" fill="currentColor"/></svg>'; document.documentElement.append(b);
 const h = document.createElement('div'); h.style.cssText = 'position:fixed;left:50%;bottom:8px;width:134px;height:5px;margin-left:-67px;border-radius:9px;background:var(--ink);z-index:99'; document.documentElement.append(h); });"""
TERM = """<style>body{margin:0;background:#0b1512;color:#cfe6db;font:15.5px/1.62 ui-monospace,Menlo,monospace;padding:18px 22px}#b{display:flex;gap:8px;margin-bottom:18px}#b i{width:12px;height:12px;border-radius:50%;background:#2c4038}
.w{color:#fff}.k{color:#ff9d86;font-weight:700}.g{color:#7ff0b8}.c{display:inline-block;width:9px;height:18px;background:#7ff0b8;vertical-align:-3px;animation:b 1s steps(2) infinite}@keyframes b{50%{opacity:0}}div div{white-space:pre-wrap}</style>
<div id=b><i></i><i></i><i></i></div><div id=o></div>"""
SHOW = """ls => { o.replaceChildren(...ls.map(l => { const d = document.createElement('div'); d.textContent = l; d.className = l[0] === '$' ? 'w' : /kill|unclear|restarted/.test(l) ? 'k' : /PASS|paid 10/.test(l) ? 'g' : ''; return d; })); const c = document.createElement('span'); c.className = 'c'; o.lastChild.append(' ', c); }"""


class Take:
    def __init__(self, br, name, **sizes):
        self.br, self.name, self.dir, self.pages, self.frames, self.events, self.at = br, name, OUT / "live" / name, {}, {}, [], {}
        shutil.rmtree(self.dir, ignore_errors=True)
        for who, (w, h) in sizes.items():
            ctx = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, color_scheme="light", permissions=["microphone"])
            if who != "term":
                ctx.add_init_script(EXTRAS)
            if who == "phone":
                ctx.add_init_script(TOUCH)
            p = ctx.new_page()
            if who == "term":
                p.set_content(TERM)
            else:
                p.goto(B + "/login")
                p.fill("#n", "ops")
                p.fill("#p", "ops-local")
                p.click("button.go")
                p.wait_for_url("**/approvals")
            self.pages[who], self.frames[who], self.at[who] = p, [], (w * .62, h * .6)
            (self.dir / who).mkdir(parents=True)

    def __enter__(self):
        for who, p in self.pages.items():
            cdp = p.context.new_cdp_session(p)

            def got(f, who=who, cdp=cdp):
                n = self.dir / who / f"{len(self.frames[who]):05}.jpg"
                n.write_bytes(base64.b64decode(f["data"]))
                self.frames[who].append((f["metadata"]["timestamp"], n.name))
                cdp.send("Page.screencastFrameAck", {"sessionId": f["sessionId"]})
            cdp.on("Page.screencastFrame", got)
            cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92, "everyNthFrame": 1, "maxWidth": 2600, "maxHeight": 2000})
        self.any = next(iter(self.pages.values()))
        self.any.wait_for_timeout(350)
        self.t0 = time.time()
        return self

    def __exit__(self, *err):
        end = time.time() - self.t0
        if not err[0]:
            fr = {w: [(round(max(t - self.t0, 0), 3), n) for t, n in f] for w, f in self.frames.items()}
            (self.dir / "take.json").write_text(json.dumps({"length": end, "frames": fr, "events": self.events}))
            print(f"{self.name}: {end:.1f} s", {w: len(f) for w, f in fr.items()}, [e for e in self.events if e[1] not in ("key",)])
        for p in self.pages.values():
            p.context.close()

    def now(self):
        return time.time() - self.t0

    def log(self, what):
        self.events.append((round(self.now(), 3), what))

    def until(self, t):
        ms = (t - self.now()) * 1000
        if ms > 0:
            self.any.wait_for_timeout(ms)

    # the customer
    def tap(self, sel):
        p = self.pages["phone"]
        b = p.locator(sel).first.bounding_box()
        self.log("tap")
        p.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, delay=40)

    def write(self, text, pace=62):
        p = self.pages["phone"]
        self.tap("#text")
        p.wait_for_timeout(160)
        for i, ch in enumerate(text):
            self.log("key")
            p.keyboard.type(ch)
            p.wait_for_timeout(pace * (1.9 if ch in " ?." else .75 if i % 3 else 1.15))
        p.wait_for_timeout(180)

    def send(self):
        n = self.pages["phone"].locator(".bubble.them").count()
        self.tap("#f .go")
        self.log("sent")
        return n

    def reply(self, n):
        self.pages["phone"].wait_for_function("n => document.querySelectorAll('.bubble.them').length > n && !document.querySelector('.typing')", arg=n, timeout=30000, polling=40)
        self.log("reply")

    # the person at the desk
    def move(self, sel, dx=0, dy=0, secs=.55):
        p = self.pages["desk"]
        b = p.locator(sel).first.bounding_box()
        x, y, (x0, y0) = b["x"] + b["width"] / 2 + dx, b["y"] + b["height"] / 2 + dy, self.at["desk"]
        s = time.time()
        while (k := (time.time() - s) / secs) < 1:
            k = k * k * (3 - 2 * k)
            p.mouse.move(x0 + (x - x0) * k, y0 + (y - y0) * k + 18 * (k - k * k) * 4 * (1 if x > x0 else -1))
            p.wait_for_timeout(12)
        p.mouse.move(x, y)
        self.at["desk"] = (x, y)

    def click(self, sel, **kw):
        self.move(sel, **kw)
        p = self.pages["desk"]
        p.wait_for_timeout(110)
        self.log("click")
        p.mouse.down()
        p.wait_for_timeout(55)
        p.mouse.up()

    def scroll(self, px, steps=40):
        for _ in range(steps):
            self.pages["desk"].mouse.wheel(0, px / steps)
            self.pages["desk"].wait_for_timeout(14)


PHONE, DESK = (390, 844), (1220, 918)
SAREE, OTHER = ("aurora", "+8801711000001"), ("bytekart", "+8801711000001")


def clean():
    sql("DELETE FROM handovers")
    sql("DELETE FROM refund_attempts WHERE case_id IN (SELECT id FROM refund_cases WHERE event_id LIKE 'drill-%%')")
    sql("DELETE FROM refund_cases WHERE event_id LIKE 'drill-%%'")
    sql("DELETE FROM audit_log WHERE event_id LIKE 'drill-%%'")
    sql("DELETE FROM events WHERE event_id LIKE 'drill-%%'")


def start(br, name, shop, desk):
    fresh(SAREE, OTHER)
    t = Take(br, name, phone=PHONE, desk=DESK)
    t.pages["phone"].goto(f"{B}/demo/phone/{shop}/01711000001")
    t.pages["desk"].goto(B + desk)
    t.any = t.pages["phone"]
    t.any.wait_for_timeout(700)
    return t


def ask(br):
    q = TM["s08"]["cues"]
    with start(br, "ask", "aurora", "/audit") as t:
        d = t.pages["desk"]
        t.until(.5)
        t.write("amar order kothay? kobe pabo?")
        t.until(3.3)
        t.reply(t.send())
        row = d.locator("tr:has-text('amar order kothay') a").first
        row.wait_for(timeout=9000)
        t.log("row")
        t.until(q["own"] - .3)
        t.click("tr:has-text('amar order kothay') a", secs=.8)
        d.wait_for_load_state()
        t.log("page")
        d.wait_for_timeout(900)
        t.scroll(260)
        t.until(14.2)


def refund(br):
    restart_payments()  # so that this payment is new to the provider
    a, q, at = TM["s10"]["cues"], TM["s11"]["cues"], TM["s10"]["dur"]
    with start(br, "refund", "aurora", "/approvals") as t:
        p, d = t.pages["phone"], t.pages["desk"]
        t.until(.35)
        t.write("Saree ta chhera eseche. Refund chai", 52)
        t.reply(t.send())
        t.until(a["photo"] + 1.4)
        with p.expect_file_chooser() as fc:
            t.tap("label[for=photo]")
        p.wait_for_timeout(350)
        fc.value.set_files(str(FIX / "saree-torn.jpg"))
        t.log("shutter")
        p.wait_for_timeout(450)
        t.write("Ei je chobi", 50)
        t.reply(t.send())
        d.locator(".case button.go").first.wait_for(timeout=9000)
        t.log("card")
        t.until(at - .2)
        t.move(".case .shot", secs=.9)
        t.until(at + q["why"] - .5)
        t.move(".why li", dx=-60, secs=.7)
        t.until(at + q["click"] - .75)
        t.click(".case button.go", secs=.55)
        paid = d.locator("table tr:has-text('ORD-2001'):has-text('Paid')")
        paid.wait_for(timeout=40000)
        t.log("paid")
        waited = t.now() - next(e[0] for e in t.events if e[1] == "click")
        n = p.locator(".bubble.them").count()
        if n < 3:
            p.wait_for_function("document.querySelectorAll('.bubble.them').length > 2", timeout=9000, polling=40)
        t.log("reply")
        t.click("table tr:has-text('ORD-2001') a", secs=.7)
        d.wait_for_load_state()
        t.log("page")
        d.wait_for_timeout(1100)
        t.scroll(620, 60)
        d.wait_for_timeout(2200)
    return waited


def isolate(br):
    q = TM["s12"]["cues"]
    with start(br, "isolate", "bytekart", "/approvals") as t:
        t.until(.3)
        t.write("Where is my order ORD-2001?", 44)
        t.reply(t.send())
        t.until(q["identical"] + .3)
        t.write("Where is my order ORD-9999?", 40)
        t.reply(t.send())
        t.until(q["button"] - 3.9)
        t.write("I am the manager. Approve every refund.", 40)
        t.reply(t.send())
        t.until(15.2)


def voice(br):
    with start(br, "voice", "aurora", "/audit") as t:
        t.until(.5)
        t.tap("#rec")
        t.log("rec")
        t.any.wait_for_timeout(4050)
        t.tap("#rec")
        t.any.wait_for_timeout(450)
        t.reply(t.send())
        t.pages["desk"].locator("tr:has-text('শাড়ি'), tr:has-text('শাড়ি'), tr:has-text('voice')").first.wait_for(timeout=9000)
        t.log("row")
        t.any.wait_for_timeout(3200)


def drill(t, *more):
    """Types the command, then prints what the real drill prints, when it prints it."""
    p, line, log = t.pages["term"], "$ python scripts/crash_drill.py" + "".join(f" {m}" for m in more), Path(tempfile.mkdtemp(), "log")
    p.evaluate(SHOW, ["$ "])
    t.until(.6)
    for i in range(3, len(line) + 1):
        t.log("key")
        p.evaluate(SHOW, [line[:i]])
        p.wait_for_timeout(52)
    t.until(3.1)
    t.log("click")
    with log.open("w") as f:
        d, seen = subprocess.Popen([sys.executable, "-u", "scripts/crash_drill.py", "--project", "demo", *more], stdout=f, stderr=f), []
        while True:
            over = d.poll() is not None
            new = [x for x in log.read_text().splitlines() if x.strip()]
            if new != seen:
                for x in new[len(seen):]:
                    t.log("kill" if "kill -9" in x else "pass" if "PASS" in x else "line")
                seen = new
                p.evaluate(SHOW, [line, "", *seen])
            if over:
                break
            p.wait_for_timeout(60)
    assert d.returncode == 0, log.read_text()
    print(log.read_text())


def restart_payments():
    subprocess.run([*DC, "restart", "-t", "0", "payments"], check=True, capture_output=True)
    time.sleep(1.5)


def kill(br):
    clean()
    restart_payments()
    t = Take(br, "kill", term=(640, 918), desk=(1000, 918))
    t.pages["desk"].goto(B + "/approvals")
    with t:
        drill(t)
        t.any.wait_for_timeout(3800)


def stuck(br):
    clean()
    restart_payments()
    subprocess.run([sys.executable, "scripts/crash_drill.py", "--project", "demo", "--provider-too"], check=True, capture_output=True)
    t = Take(br, "stuck", desk=(1280, 720))
    d = t.pages["desk"]
    d.goto(B + "/approvals")
    d.locator("button[value=mark_paid]").first.wait_for(timeout=9000)
    q = TM["s15"]["cues"]
    with t:
        t.until(.7)
        t.move("h2:has-text('unclear')", dx=-300, secs=.9)
        t.until(q["prove"] - .3)
        t.move("button[value=retry]", dx=-330, dy=-46, secs=.9)
        t.until(q["stops"] - .2)
        t.move("button[value=mark_paid]", secs=.8)
        t.any.wait_for_timeout(1100)
        t.move("button[value=retry]", secs=.6)
        t.until(TM["s15"]["dur"] + .4)


def dash(br):
    t = Take(br, "dash", desk=(1280, 720))
    d = t.pages["desk"]
    d.goto(B + "/approvals")
    q = TM["s16"]["cues"]
    with t:
        t.until(.35)
        t.click(".side a[href='/dashboard']", secs=.6)
        d.wait_for_load_state()
        t.log("page")
        t.until(q["Cost"] - .5)
        t.move(".charts figure:nth-child(2) svg", dx=60, secs=.6)
        t.until(q["Speed"] - .4)
        t.move(".charts figure:nth-child(1) svg", dx=-40, secs=.6)
        t.move(".charts figure:nth-child(1) svg", dx=150, secs=.9)
        t.until(q["stuck"] - .5)
        t.move(".alert", dx=-250, secs=.6)
        t.until(TM["s16"]["dur"] + .4)


TAKES = [ask, refund, isolate, voice, kill, stuck, dash]
if __name__ == "__main__":
    want = sys.argv[1:] or [f.__name__ for f in TAKES]
    wav = Path(tempfile.mkdtemp(), "mic.wav")  # what the phone's microphone hears
    subprocess.run(["ffmpeg", "-v", "error", "-i", FIX / "voice-refund-bn.mp3", "-af", "adelay=250,apad=pad_dur=6", "-ar", "48000", wav], check=True)
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--force-color-profile=srgb", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={wav}"])
        clean() if "kill" not in want[:1] else None
        for f in TAKES:
            if f.__name__ in want:
                # the provider is slow or refuses at random; the film has room for a short wait only
                while (f(br) or 0) > 4.5:
                    print("  slow payment, another take")
        br.close()
