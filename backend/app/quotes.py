"""Trading quotes: a reminder from tastylive's hosts when the market is having a hard day.

The 50 quotes you chose start the list (quotes_seed.json); once you add or remove one, the
whole list is saved in the store. A quote shows when the S&P is down more than 1% on the day
or the VIX is up 15% or more, at most once a day (the app remembers, per browser).
"""

import json
from datetime import date
from pathlib import Path

SETTING_KEY = "quotes"
SEED = Path(__file__).with_name("quotes_seed.json")
SP_DROP_PCT = -1.0  # the S&P's day, at or below: a quote
VIX_JUMP_PCT = 15.0  # the VIX's day, at or above: a quote
# The categories that speak to a down or fearful day come first.
MOMENT_FIRST = ("Volatility", "Market Perspective")
MAX_LEN = 600


def seed() -> list[dict]:
    return json.loads(SEED.read_text())


class Quotes:
    def __init__(self, store):
        self.store = store

    async def all(self) -> list[dict]:
        saved = await self.store.get_setting(SETTING_KEY)
        return saved if isinstance(saved, list) else seed()

    async def add(self, author: str, quote: str, category: str) -> dict:
        author, quote, category = (x.strip() for x in (author, quote, category))
        if not quote:
            raise ValueError("Write the quote")
        if not author or not category:
            raise ValueError("Give the quote an author and a category")
        if len(quote) > MAX_LEN or len(author) > 80 or len(category) > 40:
            raise ValueError("That is too long")
        items = await self.all()
        new = {
            "id": max((q["id"] for q in items), default=0) + 1,
            "author": author,
            "quote": quote,
            "category": category,
        }
        await self.store.set_setting(SETTING_KEY, [*items, new])
        return new

    async def remove(self, qid: int) -> bool:
        items = await self.all()
        kept = [q for q in items if q["id"] != qid]
        if len(kept) == len(items):
            return False
        await self.store.set_setting(SETTING_KEY, kept)
        return True

    async def moment(self, markets: list[dict], today: date) -> dict:
        """Whether today calls for a quote (S&P down more than 1%, or VIX up 15%+), why,
        and which: one from the fitting categories, a different one each day."""
        by = {m.get("label"): m.get("change_pct") for m in markets}
        sp, vix = by.get("S&P"), by.get("VIX")
        why = []
        if sp is not None and sp <= SP_DROP_PCT:
            why.append(f"S&P {sp:+.1f}% today")
        if vix is not None and vix >= VIX_JUMP_PCT:
            why.append(f"VIX {vix:+.0f}% today")
        if not why:
            return {"show": False, "reason": None, "quote": None}
        items = await self.all()
        pool = [q for q in items if q["category"] in MOMENT_FIRST] or items
        if not pool:
            return {"show": False, "reason": None, "quote": None}
        return {
            "show": True,
            "reason": " · ".join(why),
            "quote": pool[today.toordinal() % len(pool)],
        }
