"""Makes the finished film on this computer: the drawn scenes, the live takes, the voice, music and sounds.

  uv run --with playwright --with opencv-python-headless --with numpy python video/film.py [--only refund,s09]
Needs scripts/record_live.py to have run, and DreamStudio's voice files, sounds and music on this computer.
Times inside a live scene are seconds of the finished scene. Voice pieces are (narration scene, from, to, when).
"""
import base64
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import preview  # noqa: E402
from build import FX, MUSIC, TM, when  # noqa: E402

HOME, OUT, TAKES = Path.home(), HERE.parent / "media", HERE.parent / "media/recordings/live"
PROJECT = HOME / "DreamStudio/projects/support-that-never-pays-twice-aeedef"
SFX, SONGS = HOME / "Desktop/Projects/DreamStudio/library/sfx", HOME / "DreamStudio/library/music-web"
W, H, FPS, K, SR = 1920, 1080, 30, 1.5, 48000
PH, DK, WIDE = (40, 32, 470, 1016), (540, 32, 1350, 1016), (0, 0, 1920, 1080)
TYPE, CHAT, SPLIT, FULL = (300, 700, 1.34), (300, 380, 1.34), (960, 540, 1), (960, 540, 1)
LIVE = {
    "ask": {"len": 13.9, "boxes": {"phone": PH, "desk": DK}, "voice": [("s08", 0, 99, .35)],
            "cam": [(0, *SPLIT), (.5, *TYPE), (3.4, *CHAT), (4.9, *SPLIT), (7.7, 1250, 400, 1.3), (10.9, 1250, 620, 1.3)],
            "says": [(.3, "Live: a real customer message, in Banglish"), (3.5, "The model turns it into a typed request"), (6.5, "The staff screen shows it straight away"), (9.6, "Every step is on record, with its cost")]},
    "refund": {"len": 26, "boxes": {"phone": PH, "desk": DK}, "voice": [("s10", 0, 99, .35), ("s11", 0, 4.6, 12.592), ("s11", 4.75, 99, 21.4)],
               "cam": [(0, *TYPE), (2.9, *CHAT), (4.3, 300, 640, 1.3), (6.6, 300, 520, 1.3), (9.6, *SPLIT), (11.6, 1300, 330, 1.32), (16.9, *SPLIT), (21.9, 1250, 480, 1.24)],
               "says": [(.3, "A torn saree"), (3.9, "The policy asks for a photo"), (9.0, "Above the limit: a person must decide"), (11.4, "It appears on the staff screen by itself"), (16.6, "One click. The payment goes out"), (21.0, "Paid, and the customer is told"), (23.2, "Who decided what, and when")]},
    "isolate": {"len": 14.2, "boxes": {"phone": PH, "desk": DK}, "voice": [("s12", 0, 99, .35)],
                "cam": [(0, *SPLIT), (.5, *TYPE), (2.3, *CHAT), (6.9, *SPLIT), (7.7, 300, 640, 1.3), (11.3, *SPLIT)],
                "says": [(.3, "Another shop's order number"), (3.6, "Then one that does not exist"), (6.6, "Same answer. Nothing leaks"), (8.2, "“I am the manager…”"), (11.2, "No refund, no approval, nothing to press")]},
    "voice": {"len": 10.8, "lead": .8, "boxes": {"phone": PH, "desk": DK}, "voice": [("s13", 0, 1.3, .25), ("s13", 2.0, 99, 6.0)], "mic": 1.62,
              "cam": [(0, *TYPE), (6.2, *CHAT), (9.0, *SPLIT)],
              "says": [(.3, "Recording a Bangla voice message"), (6.1, "Written down, then the same checks")]},
    "kill": {"len": 21.2, "fast": (13.2, 22.6, 3), "boxes": {"term": (40, 32, 708, 1016), "desk": (772, 32, 1108, 1016)}, "voice": [("s14", 0, 4.65, .1), ("s14", 4.7, 5.7, 7.75), ("s14", 5.9, 12.4, 9.1), ("s14", 12.9, 99, 16.9)],
             "cam": [(0, 640, 420, 1.3), (4.6, *SPLIT), (17.0, 700, 480, 1.14)],
             "says": [(.3, "Ten refunds, really being paid"), (3.55, "Killed"), (4.7, "Starting again"), (7.9, "Killed again"), (9.3, "It asks the provider before it pays"), (17.4, "Ten refunds. Each paid exactly once")]},
    "stuck": {"len": 9.4, "top": True, "boxes": {"desk": WIDE}, "voice": [("s15", 0, 99, .35)], "cam": [(0, *FULL), (.6, 1040, 620, 1.14)],
              "says": [(.3, "The provider lost its records"), (6.4, "So it stops, and asks a person")]},
    "dash": {"len": 8.3, "boxes": {"desk": WIDE}, "voice": [("s16", 0, 99, .35)], "cam": [(0, *FULL), (1.9, 1150, 640, 1.2), (5.0, 1000, 460, 1.2)],
             "says": [(1.3, "Cost and speed, live"), (5.7, "And anything stuck")]},
}
ORDER = [f"s{i:02}" for i in range(1, 8)] + ["ask", "s09", "refund", "isolate", "voice", "kill", "stuck", "dash"] + [f"s{i:02}" for i in range(17, 25)]
SONG = {"s01": "s01", "s07": "s07", "kill": "s14", "dash": "s16", "s22": "s22"}
# what each recorded moment sounds like
SOUND = {"key": ("key_press", .3), "tap": ("pop_soft", .35), "sent": ("message_sent", .5), "reply": ("message_received", .55), "click": ("ui_click", .9), "shutter": ("camera_shutter", .5), "card": ("notification", .5),
         "rec": ("ui_tick", .8), "page": ("page_turn", .35), "kill": ("glitch_short", .7), "row": ("ui_pop", .35)}
DUR = {i: LIVE[i]["len"] if i in LIVE else TM[i]["dur"] for i in ORDER}
START, t_ = {}, 0
for i_ in ORDER:
    START[i_], t_ = t_, t_ + DUR[i_]
TOTAL = t_


def frames(i):
    return round((START[i] + DUR[i]) * FPS) - round(START[i] * FPS)


def take_time(i, t):
    """Finished-scene second to take second."""
    s = LIVE[i]
    t = max(0, t - s.get("lead", 0))
    for a, b, x in s.get("cuts", ()):
        if t < (b - a) / x:
            return a + t * x
        t -= (b - a) / x
    if "fast" in s:
        a, b, x = s["fast"]
        return t if t < a else a + (t - a) * x if t < a + (b - a) / x else b + t - a - (b - a) / x
    return t


def scene_time(i, t):
    s = LIVE[i]
    if "fast" in s:
        a, b, x = s["fast"]
        t = t if t < a else a + (t - a) / x if t < b else a + (b - a) / x + t - b
    return t + s.get("lead", 0)


def encoder(path):
    return subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                             "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:v", "libx264", "-crf", "17", "-preset", "veryfast", "-threads", "3", str(path)], stdin=subprocess.PIPE)


def drawn(i, d):
    from playwright.sync_api import sync_playwright
    n, page = frames(i), d / "page.html"
    ff = encoder(d / f"{i}.mp4")
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": W, "height": H})
        pg.on("pageerror", lambda e: sys.exit(f"{i}: {e}"))
        pg.goto(f"file://{page}")
        pg.evaluate("Promise.all(['Bricolage Grotesque Variable','Inter Variable','IBM Plex Mono'].map(f=>document.fonts.load('600 40px \"'+f+'\"')))")
        for k in range(n):
            s = pg.evaluate("([i,t,d,q])=>{draw(i,t,d,q);return c.toDataURL('image/jpeg',.96)}", [i, k / FPS, TM[i]["dur"], TM[i]["cues"]])
            ff.stdin.write(cv2.imdecode(np.frombuffer(base64.b64decode(s[23:]), np.uint8), 1).tobytes())
        b.close()
    ff.stdin.close()
    assert ff.wait() == 0
    return i


def rounded(w, h, r):
    m = np.zeros((h * 2, w * 2), np.uint8)
    r *= 2
    cv2.rectangle(m, (r, 0), (w * 2 - r, h * 2), 255, -1)
    cv2.rectangle(m, (0, r), (w * 2, h * 2 - r), 255, -1)
    for x in (r, w * 2 - r - 1):
        for y in (r, h * 2 - r - 1):
            cv2.circle(m, (x, y), r, 255, -1)
    return (cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA) / 255).astype(np.float32)[..., None]


def live(i, d):
    s = LIVE[i]
    take = None if "cuts" in s else json.loads((TAKES / i / "take.json").read_text())
    film = cv2.VideoCapture(str(TAKES.parent / f"{i}.mp4")) if "cuts" in s else None  # a plain recording, 30 frames a second
    sw, sh = round(W * K), round(H * K)
    y, x = np.mgrid[0:sh, 0:sw].astype(np.float32)
    k = np.clip(np.hypot(x - sw * .3, y - sh * .3) / (sw * .8), 0, 1)[..., None]
    stage = np.array([62, 74, 40], np.float32) * (1 - k) + np.array([24, 28, 14], np.float32) * k
    boxes = {}
    for who, b in s["boxes"].items():
        bx, by, bw, bh = [round(v * K) for v in b]
        if b != WIDE:
            pad, r = (round(11 * K), round(58 * K)) if who == "phone" else (0, round(16 * K))
            sm = np.zeros((sh, sw), np.float32)
            cv2.rectangle(sm, (bx, by + 20), (bx + bw, min(by + bh + 24, sh)), 1, -1)
            stage *= 1 - cv2.GaussianBlur(sm, (0, 0), 30)[..., None] * .45
            if pad:
                case = rounded(bw + pad * 2, bh + pad * 2, r + pad)
                view = stage[by - pad:by + bh + pad, bx - pad:bx + bw + pad]
                view[:] = view * (1 - case) + np.array([20, 22, 18], np.float32) * case
            m = rounded(bw, bh, r)
        else:
            m = np.ones((bh, bw, 1), np.float32)
        boxes[who] = (bx, by, bw, bh, m, stage[by:by + bh, bx:bx + bw].copy())
    stage = stage.clip(0, 255).astype(np.uint8)
    says = [(t, cv2.imread(str(d / f"{i}_{n}.png"), -1).astype(np.float32)) for n, (t, _) in enumerate(s["says"])]
    fast = cv2.imread(str(d / "fast.png"), -1).astype(np.float32) if "fast" in s else None
    ff, shown, idx = encoder(d / f"{i}.mp4"), {}, dict.fromkeys(boxes, 0)
    for n in range(frames(i)):
        t = n / FPS
        tt = take_time(i, t)
        if film:
            want, im = int(tt * 30), None
            while film.get(cv2.CAP_PROP_POS_FRAMES) <= want:
                ok, x = film.read()
                if not ok:
                    break
                im = x
            if im is not None:
                stage[:] = cv2.resize(im, (sw, sh), interpolation=cv2.INTER_AREA)
        for who, (bx, by, bw, bh, m, under) in ({} if film else boxes).items():
            fr = take["frames"][who]
            while idx[who] + 1 < len(fr) and fr[idx[who] + 1][0] <= tt:
                idx[who] += 1
            if shown.get(who) != idx[who]:
                shown[who] = idx[who]
                im = cv2.resize(cv2.imread(str(TAKES / i / who / fr[idx[who]][1])), (bw, bh), interpolation=cv2.INTER_AREA)
                stage[by:by + bh, bx:bx + bw] = (im * m + under * (1 - m)).astype(np.uint8)
        cam = np.array(s["cam"][0][1:], float)
        for key in s["cam"][1:]:
            u = min(1, max(0, (t - key[0]) / 1.05))
            cam += (np.array(key[1:]) - cam) * (u * u * u * (u * (6 * u - 15) + 10))
        z = cam[2] * (1.022 - .022 * np.cos(2 * np.pi * t / 11))  # like a hand-held shot: a slow drift that never stops
        cx, cy = np.clip(cam[0] + 9 * np.sin(t * .8), W / 2 / z, W - W / 2 / z), np.clip(cam[1] + 7 * np.sin(t * .63 + 1), H / 2 / z, H - H / 2 / z)
        f = z / K
        img = cv2.warpAffine(stage, np.array([[f, 0, W / 2 - cx * z], [0, f, H / 2 - cy * z]]), (W, H), flags=cv2.INTER_CUBIC if f > .8 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) if f > .68 else cv2.resize(stage, (W, H), interpolation=cv2.INTER_AREA)

        def put(png, a, y0, x0, img=img):
            h, w = png.shape[:2]
            v = img[y0:y0 + h, x0:x0 + w]
            al = png[..., 3:] / 255 * a
            v[:] = (v * (1 - al) + png[..., :3] * al).astype(np.uint8)
        for j, (at, png) in enumerate(says):
            end = says[j + 1][0] if j + 1 < len(says) else 99
            a = min(1, max(0, (t - at) / .22)) * min(1, max(0, (end - t) / .18))
            if a > 0:
                put(png, a, 44 if s.get("top") else H - 40 - png.shape[0] + round((1 - min(1, max(0, (t - at) / .3))) ** 3 * 14), W - png.shape[1] - 60 if s.get("top") else (W - png.shape[1]) // 2 + (0 if s["boxes"].get("desk") == WIDE else 150))
        if fast is not None and s["fast"][0] <= t <= s["fast"][0] + (s["fast"][1] - s["fast"][0]) / s["fast"][2]:
            put(fast, 1, 40, W - fast.shape[1] - 40)
        ff.stdin.write(img.tobytes())
    ff.stdin.close()
    assert ff.wait() == 0
    return i


def make(a):
    i, d = a
    cv2.setNumThreads(2)
    return live(i, d) if i in LIVE else drawn(i, d)


def sound(f):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2)


def sfx(n):
    f = next(SFX.glob(f"{n}.*"))
    return sound(f)


def audio(d):
    n = round(TOTAL * SR) + SR
    voice, fx, music = (np.zeros((n, 2), np.float32) for _ in range(3))

    def add(bus, a, t, v=1.0):
        p = max(0, round(t * SR))
        a = a[:n - p]
        bus[p:p + len(a)] += a * v

    def soft(a, ms=12):
        a, k = a.copy(), min(len(a) // 2, SR * ms // 1000)
        a[:k] *= np.linspace(0, 1, k)[:, None]
        a[-k:] *= np.linspace(1, 0, k)[:, None]
        return a
    spoken = {s["id"]: PROJECT / s["audio"]["src"] for s in json.loads((PROJECT / "project.json").read_text())["scenes"]}
    cache = {}

    def fx_of(name):
        return cache.setdefault(name, sfx(name))
    for i in ORDER:
        for s, a, b, at in LIVE[i]["voice"] if i in LIVE else [(i, 0, 99, .35)]:
            add(voice, soft(sound(spoken[s])[round(a * SR):round(b * SR)]), START[i] + at)
        if i in LIVE:
            if "mic" in LIVE[i]:
                add(voice, sound(OUT / "fixtures/voice-refund-bn.mp3"), START[i] + LIVE[i]["mic"], .8)
            kinds = json.loads((TAKES / i / "take.json").read_text())["events"]
            for k, (t, what) in enumerate(kinds):
                t = scene_time(i, t)
                if what in SOUND and t < DUR[i] - .1:
                    name, v = SOUND[what]
                    add(fx, fx_of(name)[:round(SR * (.16 if what == "key" else 3))], START[i] + t, v * (1 if what != "key" else .75 + (k * 7 % 5) / 10))
            if i == "kill":
                for t, what in kinds:
                    if what == "kill":
                        add(fx, fx_of("cine_hit"), START[i] + scene_time(i, t), .5)
                add(fx, fx_of("ui_success"), START[i] + 17.4, .5)
        else:
            for f in FX[i]:
                a = fx_of(f[0])
                if len(f) > 3:
                    a = soft(np.tile(a, (int(f[3] * SR / len(a)) + 1, 1))[:round(f[3] * SR)], 60)
                add(fx, a, START[i] + when(i, f[1]), f[2])
    begins = list(SONG)
    for k, i in enumerate(begins):
        m, off, v = MUSIC[SONG[i]]
        end = START[begins[k + 1]] if k + 1 < len(begins) else TOTAL
        length = end - START[i] + .6
        a = sound(SONGS / f"{m}.mp3")[round(off * SR):]
        a = np.tile(a, (int(length * SR / len(a)) + 1, 1))[:round(length * SR)]
        add(music, soft(a, 600 if k + 1 < len(begins) else 2500), START[i], v)
    env = np.abs(voice).max(1)
    env = np.convolve(env[::480], np.ones(30) / 30, "same") > .012
    env = np.convolve(env.astype(float), np.hanning(50) / np.hanning(50).sum(), "same")
    duck = 1 - .5 * np.interp(np.arange(n), np.arange(len(env)) * 480, env)
    mix = voice + fx * .6 + music * duck[:, None]
    f = d / "mix.f32"
    f.write_bytes(mix[:round(TOTAL * SR)].astype(np.float32).tobytes())
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", f, "-af", "loudnorm=I=-15:TP=-1.5:LRA=11", "-ar", str(SR), d / "mix.wav"], check=True)


def pills(d, scenes=None):
    from playwright.sync_api import sync_playwright
    css = "".join(f"@font-face{{font-family:'{k}';src:url(file://{v});font-weight:100 900}}" for k, v in preview.FONTS.items())
    (d / "pill.html").write_text(f"<style>{css}body{{margin:0;background:none}}#p{{display:inline-block;padding:15px 30px 17px;border-radius:18px;background:#0b1512ee;color:#fff;font:600 38px 'Bricolage Grotesque Variable';letter-spacing:-.01em;border:1.5px solid #ffffff26}}</style><span id=p></span>")
    with sync_playwright() as p:
        pg = p.chromium.launch().new_page(viewport={"width": 1500, "height": 200})
        pg.goto(f"file://{d}/pill.html")
        pg.evaluate("document.fonts.load('600 38px \"Bricolage Grotesque Variable\"')")
        for name, text in [(f"{i}_{n}", x) for i, s in (scenes or LIVE).items() for n, (_, x) in enumerate(s["says"])] + [("fast", "Waiting, shown at 3× speed")]:
            pg.evaluate("t => { document.getElementById('p').textContent = t }", text)
            pg.locator("#p").screenshot(path=d / f"{name}.png", omit_background=True)


def subtitles():
    import words as spoken_words
    words = {}
    for s, (_, w) in zip(spoken_words.P["scenes"], spoken_words.spoken(), strict=True):
        words[s["id"]] = w
    lines = []
    for i in ORDER:
        for s, a, b, at in LIVE[i]["voice"] if i in LIVE else [(i, 0, 99, .35)]:
            run = []
            for w in [w for w in words[s] if a <= w["s"] < b]:
                run.append(w)
                if re.search(r"[.?!:]$", w["w"]) or len(" ".join(x["w"] for x in run)) > 62:
                    lines.append((START[i] + at + run[0]["s"] - a, START[i] + at + run[-1]["e"] - a, " ".join(x["w"] for x in run).replace("Fast A P I", "FastAPI")))
                    run = []
            if run:
                lines.append((START[i] + at + run[0]["s"] - a, START[i] + at + run[-1]["e"] - a, " ".join(x["w"] for x in run).replace("Fast A P I", "FastAPI")))
    at = lambda t: f"{int(t // 3600):02}:{int(t // 60 % 60):02}:{int(t % 60):02},{int(t % 1 * 1000):03}"  # noqa: E731
    out = []
    for n, (a, b, x) in enumerate(lines):
        b = min(max(b + .25, a + .9), lines[n + 1][0] if n + 1 < len(lines) else 1e9)
        out.append(f"{n + 1}\n{at(a)} --> {at(b)}\n{x}\n")
    (OUT / "product-overview.srt").write_text("\n".join(out))


if __name__ == "__main__":
    only = next((a.split("=")[1].split(",") for a in sys.argv if a.startswith("--only=")), ORDER)
    d = Path(tempfile.gettempdir(), "film")
    d.mkdir(exist_ok=True)
    css = "".join(f"@font-face{{font-family:'{k}';src:url(file://{v});font-weight:100 900}}" for k, v in preview.FONTS.items())
    (d / "page.html").write_text(f"<style>{css}body{{margin:0}}</style><canvas id=c width=1920 height=1080></canvas><script>{preview.code()}\nICON={(HERE / 'icons.json').read_text()};g=c.getContext('2d');window.draw=(id,t,d,q)=>{{T=t;D=d;Q=q;g.setTransform(1,0,0,1,0,0);g.globalAlpha=1;S[id]()}}</script>")
    pills(d)
    print({i: round(START[i], 2) for i in ORDER}, f"total {TOTAL:.1f} s", flush=True)
    with ProcessPoolExecutor(4) as ex:
        for i in ex.map(make, [(i, d) for i in sorted(only, key=lambda i: -DUR[i])]):
            print(i, end=" ", flush=True)
    audio(d)
    subtitles()
    (d / "list.txt").write_text("".join(f"file '{d / i}.mp4'\n" for i in ORDER))
    if all((d / f"{i}.mp4").exists() for i in ORDER):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", d / "list.txt", "-i", d / "mix.wav", "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-crf", "24", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", OUT / "product-overview.mp4"], check=True)
        print("\n", OUT / "product-overview.mp4", f"{(OUT / 'product-overview.mp4').stat().st_size / 1e6:.1f} MB")
