"""The model chain with fake HTTP: fallbacks, bad output, budgets and the answer guard. No keys needed."""
import base64
import json
import time

import httpx
import pytest

from app.llm import chain
from app.llm.chain import Brain, check_answer, mask, strict_schema
from app.models import Understanding
from ingest.policies import seed

GOOD = json.dumps({"language": "en", "intents": [{"type": "order_status", "order_id": None, "item": None, "new_address": None, "reason": None}]})
HOSTS = {"api.openai.com": "openai", "api.groq.com": "groq", "api.anthropic.com": "anthropic"}


def wrap(name, text):
    return {"openai": {"output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}], "usage": {"input_tokens": 1000, "output_tokens": 100}},
            "groq": {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 1000, "completion_tokens": 100}},
            "anthropic": {"content": [{"type": "text", "text": text}], "usage": {"input_tokens": 1000, "output_tokens": 100}}}[name]


@pytest.fixture
def brain(monkeypatch):
    for k in ("OPENAI_API_KEY", "GROQ_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "test")
    seen = []

    def make(**behaviour):
        def handler(req):
            name = HOSTS[req.url.host]
            seen.append((name, json.loads(req.content)))
            b = behaviour.get(name, GOOD)
            if isinstance(b, int):
                return httpx.Response(b, json={})
            if isinstance(b, Exception):
                raise b
            return httpx.Response(200, json=wrap(name, b))
        b = Brain(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        b.seen = seen
        return b
    return make


async def test_first_provider_and_cost(brain):
    u, source, calls = await brain().understand("where is my order", [])
    assert source == "model" and [c["provider"] for c in calls] == ["openai"]
    assert calls[0]["cost_usd"] == pytest.approx(0.00015)


@pytest.mark.parametrize("bad", [500, 429, 401, httpx.ConnectTimeout("x"), "not json", '{"language":"xx","intents":[]}'])
async def test_falls_through_in_order(brain, bad):
    _, source, calls = await brain(openai=bad, groq=bad).understand("hi", [])
    assert source == "model" and [(c["provider"], c["ok"]) for c in calls] == [("openai", False), ("groq", False), ("anthropic", True)]


async def test_groq_checks_the_photo_with_its_vision_model(brain):
    from pathlib import Path

    from app.models import Attachment
    photo = Attachment(type="image", mime="image/jpeg", data_b64=base64.b64encode(Path("media/fixtures/saree-torn.jpg").read_bytes()).decode())
    seen = json.dumps({"damage_visible": True, "damage_kind": "tear", "item_matches": True, "looks_edited_or_not_a_photo": False, "confidence": "high"})
    b = brain(openai=500, groq=seen)
    check, calls = await b.check_photo(photo, "Jamdani saree")
    sent = b.seen[-1][1]
    assert check.damage_visible and calls[-1]["model"] == sent["model"] == "qwen/qwen3.8-27b"
    assert sent["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


@pytest.mark.parametrize("text,said,want", [("kurti ta return korbo", "bn", "banglish"), ("আমার order টা কবে আসবে?", "banglish", "bn"), ("where is it", "en", "en"), ("order koi?", "banglish", "banglish")])
async def test_the_script_of_the_text_decides_the_reply_script(brain, text, said, want):
    u, _, _ = await brain(openai=GOOD.replace('"en"', f'"{said}"')).understand(text, [])
    assert u.language == want


async def test_special_dashes_in_a_correct_answer_are_accepted(brain):
    from datetime import datetime
    pol = next(p for p in seed() if p["tenant"] == "aurora")
    b = brain(openai=json.dumps({"answered": True, "text": "Refunds take 5\u20117 working days."}))
    text, _ = await b.answer("How long do refunds take?", "en", "Aurora", pol["body"], pol["rules"], [], datetime(2026, 12, 21))
    assert text == "Refunds take 5-7 working days."


async def test_groq_gets_one_more_try_after_a_400_only(brain):
    b = brain(openai=500, groq=400)
    await b.understand("hi", [])
    assert [n for n, _ in b.seen] == ["openai", "groq", "groq", "anthropic"]
    b.seen.clear()
    b = brain(openai=500, groq=429)
    await b.understand("hi", [])
    assert [n for n, _ in b.seen] == ["openai", "groq", "anthropic"]


async def test_enum_capitalisation_from_claude_is_accepted(brain):
    odd = GOOD.replace("order_status", "Order_Status").replace('"en"', '"EN"')
    u, source, _ = await brain(openai=500, groq=500, anthropic=odd).understand("hi", [])
    assert source == "model" and u.intents[0].type == "order_status" and u.language == "en"


async def test_all_down_uses_rules_and_stops_calling(brain):
    b = brain(openai=500, groq=500, anthropic=500)
    for _ in range(3):
        u, source, _ = await b.understand("cancel ORD-1002", [])
        assert source == "rules" and u.intents[0].type == "human_handover"  # rules never cancel by themselves
    n = len(b.seen)
    t = time.monotonic()
    _, source, calls = await b.understand("ORD-1002 status?", [])
    assert source == "rules" and calls == [] and len(b.seen) == n and time.monotonic() - t < 0.1


async def test_phone_numbers_are_not_sent(brain):
    b = brain()
    await b.understand("I am the husband of 01711000001 or +880 1711-000001 a@b.com", [])
    assert "1711" not in json.dumps(b.seen[0][1]["input"]).replace("+880 1711-000001", "") and mask("ORD-2001") == "ORD-2001"


def test_schema_is_closed_and_has_no_power_fields():
    s = strict_schema(Understanding)
    assert s["additionalProperties"] is False and s["$defs"]["Intent"]["required"] == ["type", "order_id", "item", "new_address", "reason"]
    assert not {"amount", "tenant", "phone", "approved"} & set(s["$defs"]["Intent"]["properties"])


BY = {(p["tenant"], p["version"]): p for p in seed()}


@pytest.mark.parametrize("tenant,v,text,lang,ok", [
    ("aurora", 2, "You can return a kurti within 10 days of delivery.", "en", True),
    ("aurora", 2, "Apni 7 din er moddhe return korte parben.", "banglish", False),  # the old rule; "5-7 working days" must not excuse it
    ("aurora", 2, "Refunds take 5 to 7 working days.", "en", True),
    ("aurora", 2, "রিফান্ড ৫-৭ কর্মদিবসে আসে।", "bn", True),
    ("aurora", 2, "You have 14 days.", "en", False),
    ("aurora", 2, "আপনি ১০ দিনের মধ্যে ফেরত দিতে পারবেন।", "bn", True),
    ("aurora", 2, "আপনি ১৫ দিনের মধ্যে ফেরত দিতে পারবেন।", "bn", False),
    ("aurora", 2, "You can return it.", "bn", False),
    ("bytekart", 1, "It has a two year warranty.", "en", False),
    ("bytekart", 1, "The warranty is printed on the box.", "en", True),
    ("bytekart", 1, "Your order has been refunded.", "en", False),
])
def test_answer_guard(tenant, v, text, lang, ok):
    p = BY[tenant, v]
    assert (check_answer(text, lang, p["body"], p["rules"], []) is None) is ok


def test_module_has_no_leftover_provider_state():
    assert chain.Brain().providers[0].failures == 0
