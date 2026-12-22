"""Placeholder until the model chain lands: rules only."""
from app.llm import rules


class Brain:
    async def understand(self, text, history):
        return rules.understand(text), "rules", []

    async def answer(self, *a):
        return None, []

    async def check_photo(self, *a):
        return None, []

    async def transcribe(self, *a):
        return None, []
