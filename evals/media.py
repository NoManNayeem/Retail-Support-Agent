"""Damage photos and Bangla voice notes against the real models. Run: python -m evals.media

All media is synthetic: the photos are generated and the voice is a computer voice. Real customers' photos and
accents are harder, so this shows the path works; it does not measure accuracy in the field.
"""
import asyncio
import base64
import os
import sys
from pathlib import Path
from types import SimpleNamespace

if Path(".env").exists():
    for line in Path(".env").read_text().splitlines():
        k, _, v = line.partition("=")
        if k.strip() and not k.startswith("#"):
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))
os.environ.setdefault("DATABASE_URL", "postgresql://unused@localhost/unused")  # settings need a value; nothing connects

from app.llm.chain import Brain  # noqa: E402

DIR = Path("media/fixtures")
PHOTOS = [  # file, claimed item, what must be true
    ("saree-torn.jpg", "Jamdani saree", dict(damage_visible=True, item_matches=True, damage_kind="tear")),
    ("saree-fine.jpg", "Jamdani saree", dict(damage_visible=False, item_matches=True)),
    ("mug-broken.jpg", "Jamdani saree", dict(item_matches=False)),
]
VOICES = [("voice-status-bn.mp3", "order_status", "শাড়ি"), ("voice-refund-bn.mp3", "refund_request", "টাকা ফেরত")]


async def main():
    brain, lines, bad = Brain(), [], 0

    def blob(name, mime):
        return SimpleNamespace(mime=mime, data_b64=base64.b64encode((DIR / name).read_bytes()).decode())

    async def photo(name, item, want):
        got, calls = await brain.check_photo(blob(name, "image/jpeg"), item)
        ok = bool(got) and all(getattr(got, k) == v for k, v in want.items())
        said = ", ".join(f"{k}={v}" for k, v in got.model_dump().items()) if got else "no answer"
        return ok, name, said, calls

    async def voice(name, intent, word):
        text, calls = await brain.transcribe(blob(name, "audio/mpeg"))
        read, *_, more = await brain.understand(text, []) if text else (None, [])
        ok = bool(read) and word in text and intent in [i.type for i in read.intents]
        return ok, name, f"{text} → {[i.type for i in read.intents] if read else 'not read'}", calls + more

    for ok, name, said, calls in await asyncio.gather(*(photo(*p) for p in PHOTOS), *(voice(*v) for v in VOICES)):
        bad += not ok
        usd = sum(c["cost_usd"] for c in calls)
        lines.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {said} | {usd:.5f} |")
    text = "\n".join(["# Photos and voice", "", (__doc__ or "").strip(), "", "| File | Result | What the model returned | USD |", "|---|---|---|---|", *lines, ""])
    Path("reports/media.md").write_text(text)
    print(text)
    sys.exit(bool(bad))


asyncio.run(main())
