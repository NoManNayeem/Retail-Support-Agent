"""Puts the film together in DreamStudio: drawn scenes, captions, music and sound, all placed on the spoken words.

The studio's preview can show a clip black when the computer is short of memory; its export decodes clips separately.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from ds import Studio  # noqa: E402
from script import N  # noqa: E402

TM = json.loads((HERE / "timing.json").read_text())
ICONS = json.loads((HERE / "icons.json").read_text())
CLIPS = {"s08", "s10", "s11", "s12", "s13", "s14", "s15", "s16"}
ACT = {**{f"s{i:02}": "act1.js" for i in range(1, 7)}, **{f"s{i:02}": "act2.js" for i in range(7, 18)}, **{f"s{i:02}": "act3.js" for i in range(18, 25)}}
# (sound, moment, volume, length for loops)
FX = {
    "s01": [("cine_sub_drop", 0, .5), ("notification", ("torn", -.1), .6), ("cine_whoosh_deep", ("thousands", -.4), .6), ("ui_pop", ("shops", 0), .5), ("ui_pop", ("writing", 0), .5)],
    "s02": [("cine_whoosh", ("behind", -.4), .55), ("ui_pop", ("Whose", 0), .5), ("page_turn", ("policy", -.1), .6), ("coins", ("release", -.1), .45)],
    "s03": [("paper_slide", ("refund", -.1), .6), ("cine_tick_loop", ("answers", -.4), .5, 2.2), ("cine_sub_drop", ("silence", -.1), .6), ("cine_hit", ("again", -.05), .55), ("coins", ("again", .1), .5)],
    "s04": [("ui_pop", ("two", 0), .5), ("cine_boom", ("alone", 0), .5)],
    "s05": [("keyboard_loop", ("ignore", -.2), .5, 3.2), ("glitch_short", ("every", 0), .5), ("cine_sub_drop", ("text", -.1), .55)],
    "s06": [("ui_pop", ("keys", 0), .5), ("stamp", ("lock", 0), .6), ("cine_boom", ("Structure", 0), .5), ("cine_riser", ("end", -2.5), .5)],
    "s07": [("cine_hit", 0, .6), ("ui_pop", ("reads", -.1), .6), ("ui_pop", ("decides", -.1), .6), ("stamp", ("enforces", 0), .6)],
    "s08": [("cine_whoosh", 0, .4), ("keyboard_loop", 1.0, .45, 2.4), ("ui_whoosh", ("request", -.6), .5), ("ui_success", ("own", 0), .4), ("ui_pop", ("cent", -.1), .5)],
    "s09": [("ui_whoosh", (c, -.7), .4) for c in ("Stored", "order", "read", "policy", "transaction")] + [("stamp", ("transaction", .75), .6)],
    "s10": [("keyboard_loop", .7, .4, 1.8), ("camera_shutter", ("photo", 0), .6), ("ui_whoosh", ("advice", -.5), .4), ("ui_error", ("limit", 0), .5)],
    "s11": [("paper_slide", .1, .5), ("ui_whoosh", ("why", -.7), .4), ("ui_click", ("click", 0), .9), ("ui_success", ("click", .9), .45), ("page_turn", ("decided", -.7), .5)],
    "s12": [("keyboard_loop", .4, .4, 1.6), ("ui_pop", ("identical", 0), .5), ("stamp", ("leak", 0), .5), ("keyboard_loop", ("button", -2.6), .4, 1.3), ("ui_error", ("button", 0), .55)],
    "s13": [("notification", ("voice", -.1), .5), ("ui_whoosh", ("checks", -1), .4), ("ui_success", ("checks", 0), .35)],
    "s14": [("cine_tick_loop", .4, .45, 3.5), ("glitch_short", ("kill", 0), .7), ("cine_hit", ("kill", 0), .6), ("glitch_short", ("kill", 1.25), .7), ("cine_boom", ("kill", 1.25), .55), ("cine_whoosh", ("provider", -1.9), .5), ("ui_success", ("once", 0), .5), ("stamp", ("once", 0), .5)],
    "s15": [("cine_sub_drop", ("prove", -.2), .5), ("ui_error", ("stops", 0), .6)],
    "s16": [("ui_whoosh", ("Cost", -.5), .4), ("ui_tick", ("Speed", 0), .6), ("ui_pop", ("stuck", 0), .5)],
    "s17": [("ui_success", ("graded", .3), .45), ("cine_whoosh_deep", ("attacks", -.6), .5), ("stamp", ("None", 0), .65), ("ui_pop", ("trying", -.5), .5)],
    "s18": [("cine_whoosh", 0, .4), ("ui_pop", ("Python", -.2), .55), ("marker_stroke", ("framework", .35), .6)],
    "s19": [("ui_pop", (c, -.1), .5) for c in ("data", "ledger", "queue")] + [("paper_slide", ("broker", -.3), .5), ("stamp", ("commit", 0), .6)],
    "s20": [("ui_pop", ("small", -.1), .5), ("ui_whoosh", ("fallbacks", -.5), .45), ("ui_error", ("rules", -1.4), .4), ("ui_success", ("rules", .3), .35)],
    "s21": [("ui_pop", ("containers", -.3), .5), ("ui_pop", ("containers", 0), .5), ("keyboard_loop", ("command", -.35), .5, .7)],
    "s22": [("cine_whoosh_deep", ("spreads", -.5), .6), ("ui_whoosh", ("cells", .4), .45), ("swipe", ("line", -1.6), .5), ("glitch_short", ("fails", -.1), .45)],
    "s23": [("ui_success", ("pass", .4), .45), ("ui_whoosh", ("one", -.4), .45), ("ui_error", ("back", -1.2), .5), ("cine_whoosh", ("switch", -1.6), .4), ("ui_click", ("switch", .3), .9)],
    "s24": [("ui_pop", ("read", -.1), .5), ("ui_pop", ("decide", -.1), .5), ("stamp", ("enforce", 0), .5), ("cine_reverse", ("keys", -2.0), .5), ("cine_hit", ("keys", 0), .6)],
}
MUSIC = {"s01": ("sb_undertow", 0, .3), "s07": ("km_crypto", 36.06, .22), "s14": ("sb_intervention", 2, .3), "s16": ("km_crypto", 36.06, .22), "s22": ("sb_horizons", 1.18, .26)}

HOLD = {"s05": 1.7, "s07": 1.3, "s14": 1.5, "s17": 1.4, "s21": 1.6, "s24": 2.4}  # seconds after the last word, where the picture needs a breath


def when(i, m):
    d = TM[i]["dur"]
    v = m if not isinstance(m, tuple) else (d if m[0] == "end" else TM[i]["cues"][m[0]]) + m[1]
    return round(max(0, v), 3)


def script(i):
    act = (HERE / ACT[i]).read_text()
    head = "const S = {};\n" if "const S =" not in act and "const S=" not in act and "S = {" not in (HERE / "kit.js").read_text() else ""
    names = set(re.findall(r"'([a-z0-9-]+)'", act))
    icons = {k: v for k, v in ICONS.items() if k in names}
    return f"{(HERE / 'kit.js').read_text()}\n{head}{act}\nICON = {json.dumps(icons)}; Q = {json.dumps(TM[i]['cues'])}; D = {TM[i]['dur']};\nreturn {{ draw(ctx, t) {{ g = ctx; T = t; ctx.save(); S.{i}(); ctx.restore(); }} }};"


def scenes(clips, old):
    out = []
    for i, n in N:
        over = [{"id": f"{i}-clip", "type": "video", "src": clips[i], "at": 0, "start": 0, "volume": 0, "size": ["100%", "100%"], "position": ["50%", "50%"], "fit": "cover"}] if i in CLIPS else []
        over.append({"id": f"{i}-art", "type": "script", "code": script(i)})
        s = {"id": i, "narration": n, "overlay": over, "environment": {"ground": False}, "transition": {"type": "cut"},
             "sounds": [{"src": f"sfx:{f[0]}", "at": when(i, f[1]), "volume": f[2], **({"duration": f[3]} if len(f) > 3 else {})} for f in FX[i]]}
        if i in MUSIC and i != "s01":
            m, at, v = MUSIC[i]
            s["music"] = {"src": f"music:{m}", "offset": at, "volume": v}
        if i in HOLD:
            s["hold"] = HOLD[i]
        if old.get(i, {}).get("audio"):
            s["audio"] = old[i]["audio"]
        out.append(s)
    return out


if __name__ == "__main__":
    S, ID = Studio(), Path("/tmp/ds/id").read_text().strip()
    clips = {}
    for i in sorted(CLIPS):
        f = HERE / f"clips/{i}.mp4"
        name = f"{i}-{int(f.stat().st_mtime)}.mp4"
        have = (Path.home() / f"DreamStudio/projects/{ID}/assets/{name}").exists()
        clips[i] = f"assets/{name}" if have else S("import_asset", id=ID, path=str(f), name=name, license="own work")["src"]
    old = {s["id"]: s for s in json.loads((Path.home() / f"DreamStudio/projects/{ID}/project.json").read_text())["scenes"]}
    m, at, v = MUSIC["s01"]
    r = S("patch_project", id=ID, ops=[{"op": "add", "path": "/music", "value": {"src": f"music:{m}", "offset": at, "volume": v, "duck": True, "fadeIn": .6, "fadeOut": 2.5}},
                                       {"op": "add", "path": "/mix", "value": "cinematic"}, {"op": "add", "path": "/soundDesign", "value": "off"},
                                       {"op": "replace", "path": "/scenes", "value": scenes(clips, old)}])
    print(json.dumps({k: v for k, v in r.items() if k != "timing"})[:3000], r.get("timing", {}).get("duration"))
