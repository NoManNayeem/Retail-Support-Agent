"""OpenAI, then Groq, then Anthropic, then rules. One time budget covers the whole chain.

A provider that keeps failing is skipped for a while (circuit breaker), so an outage costs each
message milliseconds, not a timeout. Every call, good or bad, is returned for the cost and audit log.
"""
import asyncio
import base64
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.config import settings
from app.llm import prompts, rules
from app.models import PhotoCheck, Understanding

log = logging.getLogger("llm")


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answered: bool
    text: str


def strict_schema(m: type[BaseModel]) -> dict:
    """The common subset all three providers accept: closed objects, every field required, no defaults."""
    def fix(n):
        if isinstance(n, dict):
            n = {k: fix(v) for k, v in n.items() if k not in ("default", "title")}
            if n.get("type") == "object":
                n["required"], n["additionalProperties"] = list(n["properties"]), False
            return n
        return [fix(x) for x in n] if isinstance(n, list) else n
    return fix(m.model_json_schema())


def mask(text: str) -> str:
    """Phone numbers and emails never leave our systems; the model does not need them."""
    text = re.sub(r"(?<!\d)(?:\+?88)?01[3-9]\d{2}[-\s]?\d{6}(?!\d)", "[phone]", text)
    return re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", text)


@dataclass
class Provider:
    name: str
    model: str
    usd_in: float   # per million tokens
    usd_out: float
    timeout: float
    key_env: str
    vision: bool = True
    eyes: str = ""  # the model for photos, when it is a different one
    failures: int = 0
    open_until: float = 0.0
    key: str = field(init=False)

    def __post_init__(self):
        self.key = os.environ.get(self.key_env, "")

    @property
    def usable(self) -> bool:
        off = os.environ.get("DISABLE_PROVIDERS", "").split(",")
        return bool(self.key) and self.name not in off and time.monotonic() >= self.open_until

    def result(self, ok: bool):
        self.failures = 0 if ok else self.failures + 1
        if self.failures >= 3:
            self.open_until, self.failures = time.monotonic() + 30, 0


class Brain:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self.http = client or httpx.AsyncClient(limits=httpx.Limits(max_connections=60))
        e = os.environ.get
        self.providers = [
            Provider("openai", e("OPENAI_MODEL", "gpt-6-luna"), 0.10, 0.50, 6.0, "OPENAI_API_KEY"),
            Provider("groq", e("GROQ_MODEL", "openai/gpt-oss-120b"), 0.33, 0.71, 4.0, "GROQ_API_KEY", eyes=e("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")),
            Provider("anthropic", e("ANTHROPIC_MODEL", "claude-haiku-5-5"), 0.10, 0.50, 6.0, "ANTHROPIC_API_KEY"),
        ]

    # ---------- what the pipeline asks for ----------
    async def understand(self, text: str, history: list[dict]):
        past = "\n".join(f"<earlier>{mask(h['text'] or '')[:400]}</earlier>\n<our_reply>{(h['reply'] or '')[:300]}</our_reply>" for h in history)
        out, calls = await self._ask("read", prompts.READ_V, prompts.READ, f"{past}\n<message>{mask(text)}</message>", Understanding)
        if out and out.intents:
            # The script is a fact about the text, so code has the last word: some models call Banglish "bn".
            if re.search(r"[\u0980-\u09ff]", text):
                out.language = "bn"
            elif out.language == "bn":
                out.language = "banglish"
            return out, "model", calls
        return rules.understand(text), "rules", calls

    async def answer(self, question, lang, brand, policy, policy_rules, orders, sent_at):
        system = prompts.ANSWER.format(brand=brand, language=prompts.LANGUAGE[lang], date=sent_at.date(), policy=policy, orders=json.dumps(orders, ensure_ascii=False))
        out, calls = await self._ask("answer", prompts.ANSWER_V, system, f"<message>{mask(question)}</message>", Answer)
        if not out or not out.answered:
            return None, calls
        out.text = out.text.translate(DASHES)
        problem = check_answer(out.text, lang, policy, policy_rules, orders)
        if problem:
            log.warning("answer blocked: %s", problem)
            calls.append(record("answer_check", "guard", "rules", prompts.ANSWER_V, False, problem, 0))
            return None, calls
        return out.text.strip(), calls

    async def check_photo(self, image, item: str) -> tuple[PhotoCheck | None, list]:
        try:
            data = base64.b64decode(image.data_b64, validate=True)
        except ValueError:
            return None, []
        kind = "image/jpeg" if data[:3] == b"\xff\xd8\xff" else "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/webp" if data[8:12] == b"WEBP" else None
        if not kind or len(data) > 4_000_000:
            return None, []
        return await self._ask("photo", prompts.PHOTO_V, prompts.PHOTO.format(item=item), "Describe this photo.", PhotoCheck, image=(kind, image.data_b64))

    async def transcribe(self, audio) -> tuple[str | None, list]:
        """Speech to text, OpenAI then Groq. Returns None when it is unusable, so the customer is asked to repeat."""
        try:
            data = base64.b64decode(audio.data_b64, validate=True)
        except ValueError:
            return None, []
        ext = next((x for x in ("webm", "ogg", "wav", "mp4", "m4a", "mpeg", "mp3", "flac") if x in audio.mime), None)
        if not ext or not 500 < len(data) <= 4_000_000:
            return None, []
        ext, calls = {"mpeg": "mp3"}.get(ext, ext), []
        hint = "Bangladeshi customer talking to an online shop about an order: refund, cancel, delivery, address."
        for name, url, model, usd_min, form in (
            ("openai", "https://api.openai.com/v1/audio/transcriptions", os.environ.get("STT_MODEL", "gpt-transcribe"), 0.0045,
             {"prompt": hint, "languages[]": ["bn", "en"], "response_format": "json"}),
            ("groq", "https://api.groq.com/openai/v1/audio/transcriptions", "whisper-large-v3", 0.111 / 60, {"prompt": hint, "language": "bn", "response_format": "json"})):
            p = next(p for p in self.providers if p.name == name)
            if not p.usable:
                continue
            t, text, error = time.monotonic(), None, None
            try:
                async with asyncio.timeout(12):
                    r = await self.http.post(url, headers={"Authorization": f"Bearer {p.key}"}, data={"model": model, **form}, files={"file": (f"voice.{ext}", data, audio.mime)}, timeout=30)
                r.raise_for_status()
                text = r.json()["text"].strip()
            except (TimeoutError, httpx.HTTPError, ValueError, KeyError) as e:
                error = f"{type(e).__name__} {e.response.status_code}" if isinstance(e, httpx.HTTPStatusError) else type(e).__name__
            p.result(error is None)
            seconds = len(data) / 4000 if ext != "wav" else len(data) / 32000  # rough: billed by length, which we do not decode
            calls.append(record("transcribe", name, model, "voice-1", error is None, error, int((time.monotonic() - t) * 1000), usd=0 if error else seconds / 60 * usd_min))
            if error is None:
                return (text if len(re.findall(r"[a-z\u0980-\u09ff]", text, re.I)) >= 4 else None), calls
        return None, calls

    # ---------- the chain ----------
    async def _ask(self, purpose, version, system, user, shape, image=None):
        calls, deadline = [], time.monotonic() + settings.llm_budget_s
        for p in self.providers:
            left = deadline - time.monotonic()
            if not p.usable or (image and not p.vision) or left < 1:
                continue
            t, tin, tout, error, parsed = time.monotonic(), 0, 0, None, None
            try:
                async with asyncio.timeout(min(left, p.timeout * (2 if image else 1))):
                    raw, tin, tout = await getattr(self, "_" + p.name)(p, system, user, strict_schema(shape), image)
                parsed = shape.model_validate_json(raw)
            except (TimeoutError, httpx.HTTPError) as e:
                error = f"{type(e).__name__} {e.response.status_code}" if isinstance(e, httpx.HTTPStatusError) else type(e).__name__
            except (ValidationError, ValueError, KeyError, IndexError, TypeError, StopIteration) as e:
                error = f"bad output: {type(e).__name__}"
            p.result(parsed is not None)
            calls.append(record(purpose, p.name, p.eyes if image and p.eyes else p.model, version, parsed is not None, error, int((time.monotonic() - t) * 1000), tin, tout,
                                (tin * p.usd_in + tout * p.usd_out) / 1e6))
            if parsed is not None:
                return parsed, calls
            log.warning("provider %s failed for %s: %s", p.name, purpose, error)
        return None, calls

    async def _post(self, url, headers, body):
        r = await self.http.post(url, headers=headers, json=body, timeout=30)
        r.raise_for_status()
        return r.json()

    async def _openai(self, p, system, user, schema, image):
        content = [{"type": "input_text", "text": user}]
        if image:
            content.append({"type": "input_image", "image_url": f"data:{image[0]};base64,{image[1]}", "detail": "low"})
        d = await self._post("https://api.openai.com/v1/responses", {"Authorization": f"Bearer {p.key}"}, {
            "model": p.model, "instructions": system, "input": [{"role": "user", "content": content}], "store": False, "max_output_tokens": 700,
            "reasoning": {"effort": "none"}, "text": {"format": {"type": "json_schema", "name": "out", "strict": True, "schema": schema}}})
        text = next(c["text"] for o in d["output"] if o["type"] == "message" for c in o["content"] if c["type"] == "output_text")
        return text, d["usage"]["input_tokens"], d["usage"]["output_tokens"]

    async def _groq(self, p, system, user, schema, image):
        body = {"model": p.model, "reasoning_effort": "low", "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "max_completion_tokens": 1500,
                "response_format": {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}}
        if image:
            body |= {"model": p.eyes, "reasoning_effort": "none"}
            body["messages"][1]["content"] = [{"type": "text", "text": user}, {"type": "image_url", "image_url": {"url": f"data:{image[0]};base64,{image[1]}"}}]
        url, auth = "https://api.groq.com/openai/v1/chat/completions", {"Authorization": f"Bearer {p.key}"}
        try:
            d = await self._post(url, auth, body)
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 400:
                raise
            d = await self._post(url, auth, body)  # Groq now and then rejects its own output with a 400; the same request then works
        return d["choices"][0]["message"]["content"], d["usage"]["prompt_tokens"], d["usage"]["completion_tokens"]

    async def _anthropic(self, p, system, user, schema, image):
        content = [{"type": "text", "text": user}]
        if image:
            content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": image[0], "data": image[1]}})
        d = await self._post("https://api.anthropic.com/v1/messages", {"x-api-key": p.key, "anthropic-version": "2023-06-01"}, {
            "model": p.model, "max_tokens": 700, "system": system, "messages": [{"role": "user", "content": content}],
            "output_config": {"format": {"type": "json_schema", "schema": schema}}})
        return next(c["text"] for c in d["content"] if c["type"] == "text"), d["usage"]["input_tokens"], d["usage"]["output_tokens"]


def record(purpose, provider, model, version, ok, error, ms, tin=0, tout=0, usd=0.0) -> dict:
    return {"purpose": purpose, "provider": provider, "model": model, "prompt_version": version, "ok": ok, "error": error,
            "tokens_in": tin, "tokens_out": tout, "cost_usd": usd, "latency_ms": ms}


BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
DASHES = str.maketrans(dict.fromkeys("\u2010\u2011\u2012\u2212", "-"))  # some models write "5-7" with a dash no rule or font expects
WARRANTY = r"warrant|guarant|ওয়ারেন্টি|ওয়ারেন্টি|গ্যারান্টি"
SPAN = r"\b(\d+|one|two|three|five|ek|dui|tin|এক|দুই|তিন)\s*-?\s*(year|yr|month|bochor|mash|বছর|মাস)"
DONE = r"\b(has been|have been|is now|i have|i've)\s+(refunded|cancelled|canceled|approved|changed|processed)|(refund|cancel|approve) (kore diyechi|hoye geche)|করে দিয়েছি|করে দিয়েছি"


UNIT = "days?|din|hours?|ghonta|দিন|ঘণ্টা|ঘন্টা"
RANGE = r"(\d+)\s*(?:-|–|—|to|theke|থেকে)\s*(\d+)"


def numbers(text: str) -> tuple[set[str], set[str]]:
    """Ranges and lone numbers, ignoring dates. "5-7 days" must not make "7 days" acceptable,
    and a notice dated the 15th must not make "15 days" acceptable."""
    text = re.sub(r"\d{4}-\d\d-\d\d", " ", text)
    return {f"{a}-{b}" for a, b in re.findall(RANGE, text)}, set(re.findall(r"\d+", re.sub(RANGE, " ", text)))


def check_answer(text: str, lang: str, policy: str, policy_rules: dict, orders: list[dict]) -> str | None:
    """Reasons to throw a generated answer away. Cheap, literal and independent of the model."""
    t = text.translate(BN_DIGITS)
    ranges, singles = numbers(policy)
    said_ranges, said = numbers(t)
    if extra := said_ranges - ranges:
        return f"range not in policy: {sorted(extra)}"
    if extra := said - singles - set(re.findall(r"\d+", json.dumps(orders))):
        return f"number not in policy or orders: {sorted(extra)}"
    if extra := set(re.findall(r"(\d+)[\s-]*(?:working |business )?(?:" + UNIT + ")", re.sub(RANGE, " ", t), re.I)) - singles:
        return f"time limit not in policy: {sorted(extra)}"
    if not policy_rules.get("warranty_duration_may_be_stated", True) and re.search(WARRANTY, t, re.I) and re.search(SPAN, t, re.I):
        return "states a warranty length"
    if re.search(DONE, t, re.I):
        return "claims an action was done"
    if len(t) > 700 or re.search(r"https?://|<message>|<policy>", t):
        return "too long, or contains a link or prompt text"
    if (lang == "bn") != bool(re.search(r"[\u0980-\u09ff]", t)):
        return "wrong language"
    return None
