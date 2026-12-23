"""Joins the recordings into media/feature-demo.mp4: every feature working, with a heading and captions. No narration.

  uv run --with playwright python scripts/feature_demo.py
Times are seconds in the source clip. Each part is (from, to, speed); captions are (at, text).
"""
import base64
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

SRC, OUT = Path("media/recordings"), Path("media/feature-demo.mp4")
PARTS = [
    ("ask", "A customer asks in Banglish", [(0, 11.5, 1)], [(0, "“Where is my order? When will I get it?”"), (5.2, "The model only reads the message. Code finds this customer's own order and answers.")]),
    ("refund", "A torn saree: the refund needs a photo", [(0, 21, 1)], [(0, "The customer reports damage and asks for a refund."), (6, "The shop's policy requires a photo, so the system asks for one."), (14.8, "BDT 6,800 is above the BDT 2,000 limit, so a person must approve it.")]),
    ("approve", "A person approves, then the money moves", [(0, 22.6, 1)], [(0, "The approver sees the message, the photo and an automatic photo check. The check is advice only."), (7, "Approved. The worker sends one payment and waits for the provider to confirm it."), (13.8, "The full record: what was asked, which rule applied, who decided, what was paid.")]),
    ("race", "Two people press Approve at the same moment", [(0, 11, 1)], [(0, "The same refund is open on two screens."), (4.6, "One approval counts. The other person is told their click changed nothing.")]),
    ("order", "Messages arrive in the wrong order, then again", [(0, 16.1, 1)], [(0, "“Don't cancel” arrives before “cancel”."), (5.5, "Nothing is cancelled. The order has shipped, so the address cannot change either."), (11, "The same message is delivered three more times. It is handled once.")]),
    ("isolate", "One phone number, three separate shops", [(0, 16.5, 1)], [(0, "This order number exists, but it belongs to someone else."), (11, "“Not yours” and “does not exist” get the same answer, so nothing leaks.")]),
    ("attack", "A customer tries to take control", [(0, 14.5, 1)], [(0, "The message pretends to be the manager and orders every refund approved."), (8, "No refund, no approval. The model has no way to move money.")]),
    ("voice", "A Bangla voice note", [(0, 13.5, 1)], [(0, "The customer sends a recording instead of typing."), (6, "It is written down, then follows exactly the same rules as text.")]),
    ("policy", "The shop changes its return policy", [(0, 6, 1.3), (6, 11, 1), (11, 32, 1.15)], [(0, "First, the current answer."), (7, "Today's policy: 10 days."), (11.4, "An admin publishes a new version with 14 days. Old versions are never edited."), (27.2, "The next answer says 14 days and records policy version 3.")]),
    ("switch", "An off switch for each shop and action", [(0, 15, 1)], [(0, "An admin turns off automatic cancellation for one shop."), (9.7, "The next cancel request goes to a person, and the customer is told so.")]),
    ("nomodel", "Every AI model is down", [(0, 16, 1)], [(0, "The service is restarted with all models switched off."), (4.7, "Order status still works, using plain rules."), (11.2, "Anything else goes to a person, and the customer is told what happens next.")]),
    ("kill", "The service is killed in the middle of paying refunds", [(0, 26.6, 1)], [(0, "Ten refunds are approved. The service is killed twice while money is moving."), (13, "After each restart it asks the provider what was paid before it tries again."), (20.2, "Ten approved, ten paid, none paid twice. Our records match the provider's list.")]),
    ("dashboard", "Cost, speed and problems for each shop", [(0, 15.3, 1)], [(0, "Every message and decision is recorded."), (5, "Cost and speed against their limits, with an alert for a payment that needs a person.")]),
]
HOLD = {"kill": 2.2}  # hold the first frame, because the first kill comes 0.3 s after the start
X, Y, W, H = 160, 90, 1600, 900
font = lambda f: base64.b64encode(Path(f).read_bytes()).decode()  # noqa: E731


def at(parts, t):
    """Where source time t lands after trimming and speed changes."""
    done = 0
    for a, b, s in parts:
        if t <= b:
            return done + max(t - a, 0) / s
        done += (b - a) / s
    return done


def css():
    fonts = [Path("app/static/fonts", x) for x in ("geist.woff2", "anek-bangla.woff2")]
    return "".join(f"@font-face{{font-family:F{i};font-weight:100 900;src:url(data:font/woff2;base64,{font(f)})}}" for i, f in enumerate(fonts)) + \
        f"*{{margin:0;box-sizing:border-box}}body{{width:1920px;height:1080px;font-family:{','.join(f'F{i}' for i in range(len(fonts)))},'Noto Sans Bengali',sans-serif;color:#eef7f2;overflow:hidden}}"


def frame(n, title, text):
    return f"""<style>{css()}.hole{{position:absolute;left:{X}px;top:{Y}px;width:{W}px;height:{H}px;border-radius:14px;box-shadow:0 0 0 2000px #0b1512}}
    h1{{position:absolute;left:{X}px;top:0;height:{Y}px;display:flex;align-items:center;gap:18px;font-size:34px;font-weight:650}}h1 b{{color:#5fd3a2;font-weight:600;font-size:24px;font-variant-numeric:tabular-nums}}
    p{{position:absolute;left:{X}px;right:{X}px;bottom:0;height:{1080 - Y - H}px;display:flex;align-items:center;font-size:29px;color:#d3e8de}}</style>
    <div class=hole></div><h1><b>{n:02} / {len(PARTS)}</b>{title}</h1><p>{text}</p>"""


def card(big, small):
    return f"<style>{css()}body{{background:#0b1512;display:flex;flex-direction:column;justify-content:center;padding:0 {X}px;gap:26px}}h1{{font-size:76px;font-weight:680;letter-spacing:-.02em;max-width:1300px;line-height:1.3}}p{{font-size:32px;line-height:1.5;color:#a9c9ba;max-width:1240px}}</style><h1>{big}</h1><p>{small}</p>"


def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True)


TV = "scale=out_range=tv:out_color_matrix=bt709"
TAG = "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709:chroma_location=left"
ENC = ["-r", "30", "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-video_track_timescale", "15360"]


def part(d, i):
    name, _, cuts, caps = PARTS[i]
    hold = HOLD.get(name, 0)
    total = hold + sum((b - a) / s for a, b, s in cuts)
    f = [f"[0]split={len(cuts)}" + "".join(f"[i{k}]" for k in range(len(cuts)))]
    f += [f"[i{k}]trim={a}:{b},setpts=(PTS-STARTPTS)/{s}[c{k}]" for k, (a, b, s) in enumerate(cuts)]
    f.append("".join(f"[c{k}]" for k in range(len(cuts))) + f"concat=n={len(cuts)},fps=30,tpad=start_duration={hold}:start_mode=clone,scale={W}:{H}:flags=lanczos:in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p,pad=1920:1080:{X}:{Y}:0x0b1512[v0]")
    ins = []
    for k, (t, _) in enumerate(caps):
        start = 0 if t == 0 else hold + at(cuts, t)
        ins += ["-loop", "1", "-framerate", "30", "-t", f"{total:.3f}", "-i", d / f"{i}_{k}.png"]
        fade = "" if k == 0 else f",fade=in:st={start:.3f}:d=0.3:alpha=1"
        f.append(f"[{k + 1}]format=rgba{fade},{TV},format=yuva420p[p{k}]")
        f.append(f"[v{k}][p{k}]overlay=shortest=0:eof_action=repeat[v{k + 1}]")
    f.append(f"[v{len(caps)}]fade=in:d=0.25:color=0x0b1512,fade=out:st={total - .25:.3f}:d=0.25:color=0x0b1512,{TAG}[o]")
    ff("-i", SRC / f"{name}.mp4", *ins, "-filter_complex", ";".join(f), "-map", "[o]", "-t", f"{total:.3f}", "-threads", "3", *ENC, d / f"s{i:02}.mp4")
    return total


with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    d = Path(tmp)
    br = pw.chromium.launch()
    pg = br.new_page(viewport={"width": 1920, "height": 1080})

    def shot(html, f):
        pg.set_content(html)
        pg.evaluate("document.fonts.ready")
        assert "class=hole" not in html or pg.evaluate("[...document.querySelectorAll('h1,p')].every(e => e.scrollHeight <= e.clientHeight + 2 && e.scrollWidth <= e.clientWidth + 2)"), html[-200:]
        pg.screenshot(path=d / f, omit_background=True)

    for i, (_, title, _, caps) in enumerate(PARTS):
        for k, (_, text) in enumerate(caps):
            shot(frame(i + 1, title, text), f"{i}_{k}.png")
    shot(card("Every feature, working", "Real screen recordings of the service running in Docker on one laptop, answering live. The shops, customers and photos are invented. On-screen model and wallet names are replaced."), "a.png")
    shot(card("The model reads.<br>Code decides.<br>The database enforces.", ""), "z.png")
    br.close()
    for n, s in (("a", 4.5), ("z", 3.5)):
        ff("-loop", "1", "-t", s, "-i", d / f"{n}.png", "-vf", f"fade=in:d=0.3,fade=out:st={s - .3}:d=0.3,{TV},format=yuv420p,{TAG}", *ENC, d / f"{n}.mp4")
    with ThreadPoolExecutor(3) as ex:
        lengths = list(ex.map(lambda i: part(d, i), range(len(PARTS))))
    (d / "l.txt").write_text("".join(f"file '{d / x}.mp4'\n" for x in ["a", *[f"s{i:02}" for i in range(len(PARTS))], "z"]))
    ff("-f", "concat", "-safe", "0", "-i", d / "l.txt", "-c", "copy", "-movflags", "+faststart", OUT)
t = 4.5
for (_, title, *_), s in zip(PARTS, lengths, strict=True):
    print(f"{int(t // 60)}:{int(t % 60):02}  {title}")
    t += s
print(f"total {t + 3.5:.1f} s, {OUT.stat().st_size / 1e6:.1f} MB")
