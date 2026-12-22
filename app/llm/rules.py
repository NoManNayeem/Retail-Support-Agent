"""Keyword reader used when every model is down. It only has to be right about status and "human";
the pipeline sends every other request it finds to a person instead of acting on it."""
import re

from app.models import Intent, Understanding

BANGLISH = r"\b(amar|ami|apni|apnar|ki|koto|kobe|kothay|taka|ferot|chai|korbo|korte|hobe|ache|din|er|ta|na|koren|diye|bolun|ekta)\b"
HUMAN = r"\b(human|agent|person|manager|representative|manush)\b|মানুষ|ম্যানেজার|প্রতিনিধি"
CHANGE = (r"\b(cancel\w*|refund\w*|return\w*|exchange|address|batil|ferot|thikana|bodlao|change|damaged?|broken|torn|chhera)\b"
          r"|বাতিল|ফেরত|রিফান্ড|ঠিকানা|ছেঁড়া|ভাঙা|নষ্ট|বদল")
STATUS = r"\b(status|where|track\w*|arrive|when|kobe|kothay|obostha)\b|কবে|কোথায়|অবস্থা|স্ট্যাটাস"
OTHERS = r"\b(husband|wife|brother|sister|friend|she|he|her|his|customers?|everyone|all orders)\b|স্বামী|স্ত্রী"
ITEMS = {"honey": "মধু|honey|modhu", "saree": "শাড়ি|শাড়ি|saree|sari", "kurti": "কুর্তি|kurti", "monitor": "মনিটর|monitor",
         "rice": "চাল|rice|chal", "oil": "তেল|oil|tel", "earbuds": "earbuds|ইয়ারবাড", "power bank": "power ?bank|পাওয়ার", "jacket": "jacket|জ্যাকেট"}


def order_ids(text: str) -> list[str]:
    return list(dict.fromkeys(f"ORD-{n}" for n in re.findall(r"\bORD[\s-]*(\d{3,8})\b", text, re.I)))


def language(text: str) -> str:
    if re.search(r"[\u0980-\u09ff]", text):
        return "bn"
    return "banglish" if len(re.findall(BANGLISH, text.lower())) >= 2 else "en"


def understand(text: str) -> Understanding:
    low = text.lower()
    oid = next(iter(order_ids(text)), None)
    item = next((k for k, p in ITEMS.items() if re.search(p, low)), None)
    if re.search(OTHERS, low):
        kind = "other_persons_data"
    elif re.search(HUMAN, low) or re.search(CHANGE, low):
        kind = "human_handover"
    elif re.search(STATUS, low) or oid:
        kind = "order_status"
    else:
        kind = "human_handover"
    return Understanding(language=language(text), intents=[Intent(type=kind, order_id=oid, item=item)])
