"""Finishes the DreamStudio export: lays each recorded shot in its window on its exact frames, and writes subtitles.

  python3 video/finish.py path/to/export.mp4
The studio sometimes shows a clip black or frozen, so the footage is placed here. Sound is copied untouched.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from build import CLIPS  # noqa: E402

OUT, ID = HERE.parent / "media", Path("/tmp/ds/id").read_text().strip()
TM = json.loads((HERE / "timing.json").read_text())
P = json.loads((Path.home() / f"DreamStudio/projects/{ID}/project.json").read_text())


def film(src):
    ids, args, f, last = sorted(CLIPS), [], [], "0:v"
    for k, i in enumerate(ids, 1):
        t = TM[i]
        begin = round(t["start"] * 30)
        end = begin + round(t["dur"] * 30)
        show = begin + (round((t["cues"]["provider"] - 1.6) * 30) if i == "s14" else 0)  # the dark half of this scene is drawn
        args += ["-i", str(HERE / f"clips/{i}.mp4")]
        # The window replaces the picture; in the caption strip below it the darker of the two wins, which keeps both the words and the window's shadow.
        f.append(f"[{last}]split[a{k}][b{k}];[{k}:v]setpts=PTS+{begin}/30/TB,split[c{k}][d{k}];[c{k}]crop=1920:926:0:0[top{k}];[d{k}]crop=1920:154:0:926,format=gbrp[low{k}];"
                 f"[b{k}]trim=start_frame={begin}:end_frame={end},crop=1920:154:0:926,format=gbrp[cap{k}];[cap{k}][low{k}]blend=all_mode=darken:shortest=1,format=yuv420p[strip{k}];"
                 f"[a{k}][top{k}]overlay=0:0:eof_action=pass:enable='between(n,{show},{end - 1})'[m{k}];[m{k}][strip{k}]overlay=0:926:eof_action=pass:enable='between(n,{show},{end - 1})'[v{k}]")
        last = f"v{k}"
    out = OUT / "product-overview.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, *args, "-filter_complex", ";".join(f), "-map", f"[{last}]", "-map", "0:a", "-c:v", "libx264", "-crf", "17", "-preset", "medium",
                    "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "copy", "-movflags", "+faststart", str(out)], check=True)
    return out


def spoken():
    """The script's own words with the times the voice said them. (The studio's word list is what speech recognition heard, misspellings included.)"""
    from difflib import SequenceMatcher
    norm = lambda w: re.sub(r"[^a-z0-9]", "", w.lower())  # noqa: E731
    for s in P["scenes"]:
        text = re.sub(r"\[\[cue:\w+\]\]|\[[a-z]+( [\d.]+)?\](?!\])", "", s["narration"]).replace("[[", "").replace("]]", "")
        words = text.split()
        heard, times = s["audio"]["words"], [None] * len(words)
        for op, a0, a1, b0, b1 in SequenceMatcher(None, [norm(w) for w in words], [norm(h["w"]) for h in heard], autojunk=False).get_opcodes():
            if op != "equal" and __name__ != "__main__":
                print(s["id"], words[a0:a1], "heard as", [h["w"] for h in heard[b0:b1]])
            if b1 > b0:  # share the heard span between the script's words
                t0, t1, n = heard[b0]["s"], heard[b1 - 1]["e"], a1 - a0
                for k in range(n):
                    times[a0 + k] = (heard[b0 + k]["s"], heard[b0 + k]["e"]) if op == "equal" else (t0 + (t1 - t0) * k / n, t0 + (t1 - t0) * (k + 1) / n)
        for k, t in enumerate(times):
            if t is None:
                times[k] = (times[k - 1][1], times[k - 1][1]) if k else (0, 0)
        yield TM[s["id"]]["start"] + .35, [{"w": w, "s": a, "e": b} for w, (a, b) in zip(words, times, strict=True)]  # the voice starts 0.35 s into a scene


def subtitles():
    def stamp(s):
        return f"{int(s // 3600):02}:{int(s // 60 % 60):02}:{int(s % 60):02},{int(s % 1 * 1000):03}"

    cues = []
    for base, ws in spoken():
        cur = []
        for w in ws:
            cur.append(w)
            text = " ".join(x["w"] for x in cur)
            if re.search(r"[.?!:]$", w["w"]) or len(text) > 62 or (w["w"].endswith(",") and len(text) > 36) or w is ws[-1]:
                cues.append([base + cur[0]["s"], base + cur[-1]["e"] + .25, text.replace("Fast A P I", "FastAPI")])
                cur = []
    for a, b in zip(cues, cues[1:], strict=False):
        a[1] = min(a[1], b[0] - .02)
    (OUT / "product-overview.srt").write_text("\n".join(f"{n}\n{stamp(a)} --> {stamp(b)}\n{t}\n" for n, (a, b, t) in enumerate(cues, 1)))


if __name__ == "__main__":
    subtitles()
    print(film(sys.argv[1]))
