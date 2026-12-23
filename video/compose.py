"""Turns the raw screen recordings into finished shots: camera moves, speed changes and a clean stage, timed to the spoken words.

  uv run --with opencv-python-headless --with numpy python video/compose.py [s08 ...]
"""
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).parent
REC, OUT = HERE.parent / "media/recordings", HERE / "clips"
W, H, FPS = 1920, 1080, 30
WIN = (220, 58, 1480, 832)  # where the window sits on the stage
FULL = (640, 360, 1)

# Per scene: parts of [clip, start, {scene moment: clip second}, [(scene moment, x, y, zoom)]]. Moments are seconds or (word, offset).
# Camera positions are in page pixels of the 1280x720 page.
CHAT, TRACE, TYPE = (534, 440, 1.72), (1027, 300, 1.95), (534, 590, 2.1)
SHOTS = {
    "s08": [["ask", 0, [(0, .5), (("request", -.6), 5.3), (("own", 0), 6.4), ("end", 9.8)], [(0, *FULL), (.6, *TYPE), (("request", -.6), *TRACE), (("own", -.35), 534, 330, 1.8), (("cent", -1.8), 1027, 370, 2.3)]]],
    "s10": [["refund", 0, [(0, .5), (("photo", -.5), 6.1), (("photo", .8), 8.6), (("advice", -.8), 14.6), (("advice", .5), 15.3), ("end", 18.6)], [(0, *TYPE), (("photo", -.9), 534, 330, 1.8), (("photo", 1.1), *CHAT), (("limit", -.9), 1027, 290, 2.1)]]],
    "s11": [["approve", 0, [(0, .7), (("why", 0), 5.2), (("click", 0), 6.92), (("click", 1.2), 8.4), (("decided", -.9), 13.6), ("end", 19.6)], [(0, 753, 370, 1.28), (.45, 1090, 300, 1.9), (("why", -.75), 560, 330, 1.85), (("click", -.7), 760, 490, 1.9), (("click", .6), 753, 330, 1.25), (("decided", -.5), 753, 400, 1.3)]]],
    "s12": [["isolate", 0, [(0, .6), (("identical", 0), 11.3), (("leak", .6), 13.5)], [(0, *TYPE), (("identical", -1.7), 534, 370, 1.8)]],
            ["attack", ("button", -2.75), [(("button", -2.75), 3.2), (("button", -.9), 7.8), ("end", 11.6)], [(("button", -2.75), *TYPE), (("button", -1.0), 640, 330, 1.3)]]],
    "s13": [["voice", 0, [(0, .8), (("voice", -1.0), 2.9), (("voice", 0), 4.4), (("checks", -.8), 6.0), ("end", 9.8)], [(0, *TYPE), (("voice", -.9), *CHAT), (("checks", -.9), 1027, 330, 1.9)]]],
    "s14": [["crash", ("provider", -1.6), [(("provider", -1.6), 11), (("once", -2.2), 20.4), (("once", -.7), 24), ("end", 28)], [(("provider", -1.6), *FULL), (("provider", -.9), 753, 330, 1.35), (("once", -1.6), 753, 330, 1.12)]]],
    "s15": [["stuck", 0, [(0, 19.5), (("prove", -.4), 22.2), (("prove", .6), 24.2), ("end", 28)], [(0, *FULL), (.5, 753, 330, 1.35), (("prove", -.2), 753, 480, 1.3), (("stops", -.3), 720, 500, 1.36)]]],
    "s16": [["dashboard", 0, [(0, 1.5), (("Cost", -.2), 4.6), (("Speed", 0), 6.6), (("stuck", -.4), 9.0), ("end", 9.7)], [(0, *FULL), (("Cost", -.6), 700, 190, 1.7), (("Speed", -.4), 560, 500, 1.75), (("stuck", -.6), 753, 330, 1.45)]]],
}


def ease(x):
    x = min(1, max(0, x))
    return 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2


def stage():
    """The same warm paper as the drawn scenes, with the window's soft shadow."""
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    k = np.clip((np.hypot(x - W * .5, y - H * .45) - 60) / 1090, 0, 1)[..., None]
    bg = np.array([232, 240, 242], np.float32) * k + np.array([246, 253, 255], np.float32) * (1 - k)
    x0, y0, w, h = WIN
    sh = np.zeros((H, W), np.float32)
    cv2.rectangle(sh, (x0 + 6, y0 + 26), (x0 + w - 6, y0 + h + 20), 1, -1)
    sh = cv2.GaussianBlur(sh, (0, 0), 26)[..., None] * .26
    return bg * (1 - sh) + np.array([15, 20, 8], np.float32) * sh


def mask():
    x0, y0, w, h = [v * 4 for v in (0, 0, *WIN[2:])]
    m, r = np.zeros((h, w), np.uint8), 22 * 4
    cv2.rectangle(m, (r, 0), (w - r, h), 255, -1)
    cv2.rectangle(m, (0, r), (w, h - r), 255, -1)
    for cx in (r, w - r - 1):
        for cy in (r, h - r - 1):
            cv2.circle(m, (cx, cy), r, 255, -1)
    return (cv2.resize(m, WIN[2:], interpolation=cv2.INTER_AREA) / 255).astype(np.float32)[..., None]


def render(sid):
    tm = json.loads((HERE / "timing.json").read_text())[sid]
    dur, q = tm["dur"], tm["cues"]

    def at(m):
        return dur if m == "end" else q[m[0]] + m[1] if isinstance(m, tuple) else m

    parts = [(c, at(s), [(at(a), b) for a, b in tl], [(at(k[0]), *k[1:]) for k in cam]) for c, s, tl, cam in SHOTS[sid]]
    for _, _, tl, cam in parts:
        assert all(a[0] < b[0] for a, b in zip(tl, tl[1:], strict=False)) and all(a[0] < b[0] for a, b in zip(cam, cam[1:], strict=False)), (sid, tl, cam)
    bg, m, (x0, y0, w, h) = stage(), mask(), WIN
    OUT.mkdir(exist_ok=True)
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                           "-c:v", "libx264", "-crf", "13", "-preset", "veryfast", "-g", "15", "-movflags", "+faststart", str(OUT / f"{sid}.mp4")], stdin=subprocess.PIPE)
    cap = idx = frame = None
    cur = None
    for f in range(int(dur * FPS) + 8):
        t = min(f / FPS, dur)
        part = [p for p in parts if t >= p[1]][-1:] or parts[:1]
        clip, _, tl, cam = part[0]
        if clip != cur:
            cap, cur, idx, frame = cv2.VideoCapture(str(REC / f"{clip}.mp4")), clip, -1, None
        src = np.interp(t, [a for a, _ in tl], [b for _, b in tl])
        want = min(int(src * FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) - 1)
        while idx < want:
            ok, fr = cap.read()
            idx += 1
            if ok:
                frame = fr
        cx, cy, z = cam[0][1:]
        for k in cam[1:]:
            u = ease((t - k[0]) / .95)
            cx, cy, z = cx + (k[1] - cx) * u, cy + (k[2] - cy) * u, np.exp(np.log(z) + (np.log(k[3]) - np.log(z)) * u)
        z *= 1 + .004 * t  # never quite still
        vw, vh = 1280 / z, 720 / z
        cx, cy = min(max(cx, vw / 2), 1280 - vw / 2), min(max(cy, vh / 2), 720 - vh / 2)
        s = w / (vw * 2)
        M = np.array([[s, 0, -(cx - vw / 2) * 2 * s], [0, s, -(cy - vh / 2) * 2 * s]], np.float32)
        win = cv2.warpAffine(frame, M, (w, h), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        out = bg.copy()
        out[y0:y0 + h, x0:x0 + w] = win * m + bg[y0:y0 + h, x0:x0 + w] * (1 - m)
        ff.stdin.write(out.clip(0, 255).astype(np.uint8).tobytes())
    ff.stdin.close()
    assert ff.wait() == 0
    return sid, round(dur, 1)


if __name__ == "__main__":
    cv2.setNumThreads(2)
    with ProcessPoolExecutor(3) as ex:
        for r in ex.map(render, sys.argv[1:] or list(SHOTS)):
            print(*r, flush=True)
