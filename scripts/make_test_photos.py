"""Makes the synthetic test photos in media/fixtures. They show no real product or customer. Needs OPENAI_API_KEY."""
import base64
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

OUT = Path("media/fixtures")
SHOTS = {
    "saree-torn.jpg": "Casual phone photo of a folded teal and gold jamdani saree lying on a bed, with one clear ragged tear about 10 cm long through the fabric, frayed threads visible. Natural window light, slightly off-centre, ordinary home. No text, no people.",
    "saree-fine.jpg": "Casual phone photo of a folded teal and gold jamdani saree lying on a bed, perfectly intact, no damage at all. Natural window light, ordinary home. No text, no people.",
    "mug-broken.jpg": "Casual phone photo of a white ceramic mug broken into pieces on a wooden table. Natural light. No text, no people.",
}


def make(item):
    name, prompt = item
    r = httpx.post("https://api.openai.com/v1/images/generations", timeout=170, headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
                   json={"model": os.environ.get("IMAGE_MODEL", "gpt-image-2"), "prompt": prompt, "size": "1024x1024", "quality": "medium", "output_format": "jpeg"})
    if r.is_error:
        return name, r.status_code, r.json().get("error", {}).get("message")
    (OUT / name).write_bytes(base64.b64decode(r.json()["data"][0]["b64_json"]))
    return name, "ok"


with ThreadPoolExecutor(3) as pool:
    for line in pool.map(make, SHOTS.items()):
        print(*line)
