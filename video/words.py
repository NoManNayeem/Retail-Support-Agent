"""The narration's own words with the times the voice said them, for the subtitles."""
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
P = json.loads((Path.home() / "DreamStudio/projects/support-that-never-pays-twice-aeedef/project.json").read_text())
TM = json.loads((HERE / "timing.json").read_text())


def spoken():
    """The script's own words with the times the voice said them. (The studio's word list is what speech recognition heard, misspellings included.)"""
    from difflib import SequenceMatcher
    norm = lambda w: re.sub(r"[^a-z0-9]", "", w.lower())  # noqa: E731
    for s in P["scenes"]:
        text = re.sub(r"\[\[cue:\w+\]\]|\[[a-z]+( [\d.]+)?\](?!\])", "", s["narration"]).replace("[[", "").replace("]]", "")
        words = text.split()
        heard, times = s["audio"]["words"], [None] * len(words)
        for op, a0, a1, b0, b1 in SequenceMatcher(None, [norm(w) for w in words], [norm(h["w"]) for h in heard], autojunk=False).get_opcodes():
            if b1 > b0:  # share the heard span between the script's words
                t0, t1, n = heard[b0]["s"], heard[b1 - 1]["e"], a1 - a0
                for k in range(n):
                    times[a0 + k] = (heard[b0 + k]["s"], heard[b0 + k]["e"]) if op == "equal" else (t0 + (t1 - t0) * k / n, t0 + (t1 - t0) * (k + 1) / n)
        for k, t in enumerate(times):
            if t is None:
                times[k] = (times[k - 1][1], times[k - 1][1]) if k else (0, 0)
        yield TM[s["id"]]["start"] + .35, [{"w": w, "s": a, "e": b} for w, (a, b) in zip(words, times, strict=True)]  # the voice starts 0.35 s into a scene
