"""Draws the scenes in a browser exactly as DreamStudio will, and saves a contact sheet. preview.py s01 s02 ... [--at 3.2]"""
import json
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE, F = Path(__file__).parent, Path.home() / "Desktop/Projects/DreamStudio/node_modules/.pnpm/node_modules"
FONTS = {"Bricolage Grotesque Variable": F / "@fontsource-variable/bricolage-grotesque/files/bricolage-grotesque-latin-opsz-normal.woff2", "Inter Variable": F / "@fontsource-variable/inter/files/inter-latin-opsz-normal.woff2", "IBM Plex Mono": F / "@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-500-normal.woff2"}


def code():
    return "\n".join((HERE / f).read_text() for f in ("kit.js", "act1.js", "act2.js", "act3.js") if (HERE / f).exists())


def timing():
    f = HERE / "timing.json"
    return json.loads(f.read_text()) if f.exists() else {}


if __name__ == "__main__":
    ids = [a for a in sys.argv[1:] if a.startswith("s")]
    n = int(next((a[4:] for a in sys.argv if a.startswith("--n=")), 12))
    at = [float(a) for a in next((a[5:] for a in sys.argv if a.startswith("--at=")), "").split(",") if a]
    css = "".join(f"@font-face{{font-family:'{k}';src:url(file://{v});font-weight:100 900}}" for k, v in FONTS.items())
    page = HERE / "_preview.html"
    page.write_text(f"<style>{css}body{{margin:0}}</style><canvas id=c width=1920 height=1080></canvas><script>{code()}\nICON={(HERE / 'icons.json').read_text()};g=c.getContext('2d');window.draw=(id,t,d,q)=>{{T=t;D=d;Q=q;g.setTransform(1,0,0,1,0,0);g.globalAlpha=1;S[id]()}}</script>")
    tm = timing()
    with sync_playwright() as p:
        pg = p.chromium.launch().new_page(viewport={"width": 1920, "height": 1080})
        pg.on("pageerror", lambda e: print("ERR", e))
        pg.goto(f"file://{page}")
        pg.evaluate("Promise.all(['Bricolage Grotesque Variable','Inter Variable','IBM Plex Mono'].map(f=>document.fonts.load('600 40px \"'+f+'\"')))")
        for i in ids:
            t = tm[i]
            ts = at or [t["dur"] * (k + .5) / n for k in range(n)]
            for k, x in enumerate(ts):
                pg.evaluate("([i,t,d,q])=>draw(i,t,d,q)", [i, x, t["dur"], t["cues"]])
                pg.screenshot(path=f"/tmp/ds/p{k:02}.png")
            cols = 3 if len(ts) > 4 else len(ts) if len(ts) < 3 else 2
            rows = -(-len(ts) // cols)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-start_number", "0", "-i", "/tmp/ds/p%02d.png", "-frames:v", "1", "-vf", f"trim=end_frame={len(ts)},scale={1950 // cols}:-1,tile={cols}x{rows}:padding=6", f"/tmp/ds/{i}.png"], check=True)
            print(i, [round(x, 1) for x in ts], t["cues"])
