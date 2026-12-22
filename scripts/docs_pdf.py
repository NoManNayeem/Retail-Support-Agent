"""Render the documents to PDF and check the assignment's length limits. uv run --with markdown python scripts/docs_pdf.py"""
import asyncio
import re
import sys
from pathlib import Path

import markdown
from playwright.async_api import async_playwright

D = Path(__file__).resolve().parent.parent / "docs"
PAGES = {"architecture": 2, "team-plan": 1, "postmortem": 1, "code-review": None, "client-message": 1, "governance": None}
CSS = "body{font:10pt/1.36 system-ui,'Noto Sans Bengali',sans-serif;color:#111}h1{font-size:15pt;margin:0 0 5pt}h2{font-size:11.5pt;margin:8pt 0 2pt}p,ul,ol{margin:3pt 0}li{margin:1pt 0}table{border-collapse:collapse;width:100%;margin:4pt 0;font-size:9pt}td,th{border:1px solid #ccc;padding:2.5pt 5pt;text-align:left;vertical-align:top}blockquote{margin:3pt 0;padding-left:8pt;border-left:3px solid #bbb}img{width:100%}"


async def main():
    bad = 0
    async with async_playwright() as p:
        b = await p.chromium.launch(channel="chrome")
        pg = await b.new_page()
        for name, limit in PAGES.items():
            html = markdown.markdown((D / f"{name}.md").read_text(), extensions=["tables", "sane_lists"])
            html = re.sub(r'<img[^>]*src="architecture.svg"[^>]*>', lambda _: (D / "architecture.svg").read_text(), html)
            await pg.set_content(f"<meta charset=utf-8><style>{CSS}</style>{html}")
            out = D / "pdf" / f"{name}.pdf"
            out.parent.mkdir(exist_ok=True)
            await pg.pdf(path=out, format="A4", margin={k: "15mm" for k in ("top", "bottom", "left", "right")})
            n = len(re.findall(rb"/Type\s*/Page[^s]", out.read_bytes()))
            over = bool(limit and n > limit)
            bad |= over
            print(f"{'OVER' if over else 'ok  '} {name}: {n} page(s), limit {limit or '-'}")
        await b.close()
    words = len(re.findall(r"\S+", re.sub(r"[*#-]", " ", (D / "client-message.md").read_text())))
    print(f"{'OVER' if words > 250 else 'ok  '} client message: {words} words, limit 250")
    sys.exit(bad or words > 250)


asyncio.run(main())
