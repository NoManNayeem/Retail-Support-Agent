"""media/feature-demo.mp4: five more features, in the style of the film's live scenes. Captions, light music, no voice.

  uv run --with playwright --with opencv-python-headless --with numpy python video/more.py
Needs scripts/record_features.py to have run. "cuts" are (from, to, speed) in the recording; other times are in the finished scene.
"""
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import film
import numpy as np

W = {"desk": film.WIDE}
CHAT, TYPE, SIDE = (800, 460, 1.32), (800, 700, 1.4), (1230, 480, 1.36)
SCENES = {
    "race": {"cuts": [(0, 9.4, 1)], "boxes": W, "cam": [(0, 960, 540, 1), (1.4, 960, 760, 1.35), (4.7, 1130, 860, 1.18)],
             "says": [(.3, "Two people, the same refund, the same moment"), (4.5, "One click counts. The other changed nothing")], "top": True, "fx": [(4.38, "ui_click", .9), (4.41, "ui_click", .7), (5.0, "ui_success", .4), (5.6, "ui_error", .35)]},
    "order": {"cuts": [(0, 3.2, 1), (4.4, 7.6, 1), (10.4, 14.6, 1)], "boxes": W, "cam": [(0, 1230, 700, 1.38), (2.9, 1230, 380, 1.36), (6.3, 1230, 720, 1.42)],
              "says": [(.3, "“Don't cancel” arrives before “cancel”"), (3.5, "Nothing is cancelled"), (6.4, "The same message, three more times: handled once")], "top": True, "fx": [(.75, "message_received", .5), (1.8, "message_received", .5), (3.4, "ui_success", .35), (6.5, "message_received", .4), (6.7, "message_received", .4), (6.9, "message_received", .4), (7.4, "ui_success", .35)]},
    "policy": {"cuts": [(0, 10.1, 1.25), (9.9, 18.6, 1.1), (20, 30.4, 1.25)], "boxes": W, "cam": [(0, *TYPE), (3.6, *CHAT), (8.2, 960, 540, 1.05), (10, 1000, 560, 1.22), (13.4, 1000, 700, 1.3), (16, *TYPE), (20.4, *CHAT), (22.5, *SIDE)],
               "says": [(.3, "Today the answer is 10 days"), (8.4, "The shop publishes a new policy: 14 days"), (16.1, "The next answer already follows it"), (22.4, "And records version 3")], "top": True, "fx": [(1, "keyboard_loop", .35, 1.7), (5.6, "message_received", .5), (8.3, "ui_click", .8), (14.8, "ui_click", .9), (16.6, "keyboard_loop", .35, 1.9), (21.8, "message_received", .5)]},
    "switch": {"cuts": [(0, 4.2, 1), (5.1, 14.2, 1.15)], "boxes": W, "cam": [(0, 1150, 700, 1.3), (4.1, *TYPE), (7.6, *CHAT), (9.6, *SIDE)],
               "says": [(.3, "An off switch for every shop and action"), (4.4, "The next request goes to a person"), (9.4, "The reason is on record")], "top": True, "fx": [(1.95, "ui_click", .9), (4.6, "keyboard_loop", .35, 1.6), (8.2, "message_received", .5)]},
    "nomodel": {"cuts": [(0, 6.4, 1), (7.4, 14.6, 1.1)], "boxes": W, "cam": [(0, 1100, 700, 1.25), (1.9, *TYPE), (4.5, *CHAT), (6.5, *TYPE), (9.6, *CHAT)],
                "says": [(.3, "Every AI model is switched off"), (4.6, "Order status still works, with plain rules"), (9.8, "Anything else goes to a person")], "top": True, "fx": [(2.2, "keyboard_loop", .35, 1.1), (4.7, "message_received", .5), (7.2, "keyboard_loop", .35, 1.5), (9.9, "message_received", .5)]},
}
ORDER, t = list(SCENES), 0
for i, s in SCENES.items():
    s["len"] = round(sum((b - a) / x for a, b, x in s["cuts"]), 2)
    film.LIVE[i], film.DUR[i], film.START[i] = s, s["len"], t
    t += s["len"]


def work(a):
    return film.make(a)


if __name__ == "__main__":
    d = Path(tempfile.gettempdir(), "film")
    d.mkdir(exist_ok=True)
    film.pills(d, SCENES)
    with ProcessPoolExecutor(4) as ex:
        list(ex.map(work, [(i, d) for i in ORDER]))
    n = round(t * film.SR)
    song = film.sound(film.SONGS / "km_crypto.mp3")[round(36.06 * film.SR):][:n].copy()
    song[-2 * film.SR:] *= np.linspace(1, 0, 2 * film.SR)[:, None]
    mix = song * .3
    for i, s in SCENES.items():
        for at, name, v, *length in s["fx"]:
            a, p = film.sfx(name), round((film.START[i] + at) * film.SR)
            a = a[:round((length[0] if length else 3) * film.SR)][:n - p]
            mix[p:p + len(a)] += a * v * .7
    (d / "more.f32").write_bytes(mix.astype(np.float32).tobytes())
    (d / "more.txt").write_text("".join(f"file '{d / i}.mp4'\n" for i in ORDER))
    out = film.OUT / "feature-demo.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", d / "more.txt", "-f", "f32le", "-ar", str(film.SR), "-ac", "2", "-i", d / "more.f32", "-af", "loudnorm=I=-18:TP=-1.5", "-ar", "48000",
                    "-c:v", "libx264", "-crf", "20", "-preset", "medium", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out], check=True)
    print({i: round(film.START[i], 1) for i in ORDER}, f"{t:.1f} s", file=sys.stderr)
