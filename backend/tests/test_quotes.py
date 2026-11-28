from datetime import date

import pytest

from app.quotes import Quotes, seed
from app.store import MemoryStore

TODAY = date(2026, 11, 11)


@pytest.fixture
def anyio_backend():
    return "asyncio"


def markets(sp=None, vix=None):
    return [{"label": "S&P", "change_pct": sp}, {"label": "VIX", "change_pct": vix}]


@pytest.mark.anyio
async def test_quotes_start_with_the_fifty_and_can_be_added_and_removed():
    q = Quotes(MemoryStore())
    items = await q.all()
    assert len(items) == 50 and items[0]["author"] == "Tom Sosnoff"
    assert {x["category"] for x in items} == {
        "Market Perspective",
        "Volatility",
        "Risk Management",
        "Position Sizing",
        "Mindset",
    }
    new = await q.add("Me", "  Trade small, trade often.  ", "My rules")
    assert new["id"] == 51 and new["quote"] == "Trade small, trade often."
    assert await q.remove(1) and not await q.remove(1)
    after = await q.all()
    assert len(after) == 50 and after[-1]["category"] == "My rules"
    assert 1 not in {x["id"] for x in after}
    with pytest.raises(ValueError, match="Write the quote"):
        await q.add("Me", " ", "Mindset")
    assert len(seed()) == 50  # the seed itself never changes


@pytest.mark.anyio
async def test_a_quote_shows_on_a_down_day_or_a_vix_spike_only():
    q = Quotes(MemoryStore())
    down = await q.moment(markets(sp=-1.2, vix=8.0), TODAY)
    assert down["show"] and down["reason"] == "S&P -1.2% today"
    assert down["quote"]["category"] in ("Volatility", "Market Perspective")
    spike = await q.moment(markets(sp=-0.4, vix=16.0), TODAY)
    assert spike["show"] and spike["reason"] == "VIX +16% today"
    calm = await q.moment(markets(sp=-0.9, vix=14.9), TODAY)
    assert calm == {"show": False, "reason": None, "quote": None}
    assert not (await q.moment([], TODAY))["show"]
    # Another day, another quote.
    other = await q.moment(markets(sp=-2.0), date(2026, 11, 12))
    assert other["quote"]["id"] != down["quote"]["id"]
