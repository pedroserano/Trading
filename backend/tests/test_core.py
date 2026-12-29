from datetime import date, datetime

import pytest
from fake_source import DemoDataSource

from app import core
from app.config import Settings
from app.notify import ET
from app.portfolio import PortfolioService
from app.store import MemoryStore


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_core_symbols_are_automatic_ranked_stocks_and_the_two_funds_when_the_lens_is_on():
    from app import allocator, buffett

    store = MemoryStore()
    assert await core.auto(store, "live") == {}  # nothing set: nothing is core
    await store.set_setting(allocator.KEY, {"live": {"enabled": True, "index_symbol": "IVV"}})
    await store.set_setting(
        buffett.SCORES_KEY, {"result": {"ranked": [{"symbol": "AAPL"}], "excluded": []}}
    )
    assert set(await core.auto(store, "live")) == {"AAPL", "IVV", "SGOV"}
    assert await core.auto(store, "other") == {}  # the lens is per account


async def _resolver():
    return DemoDataSource.HASH


def _portfolio(store):
    s = Settings(
        _env_file=None,
        app_password="p" * 12,
        secret_key="s" * 32,
        schwab_app_key="k",
        schwab_app_secret="s",
        cookie_secure=False,
    )
    return PortfolioService(
        DemoDataSource(today=date(2026, 11, 11)),
        store,
        s,
        lambda: {},
        _resolver,
        "live",
        clock=lambda: datetime(2026, 11, 11, 11, tzinfo=ET),
    )


@pytest.mark.anyio
async def test_core_shares_and_their_calls_leave_the_portfolio_delta():
    store = MemoryStore()
    for sym, b in (("AAPL", 1.2), ("SPY", 1.0), ("QQQ", 1.1), ("IWM", 1.3)):
        await store.upsert_beta(sym, b, date(2026, 11, 11))
    p = _portfolio(store)
    await p.tick()
    aapl = next(u for u in p.snapshot["underlyings"] if u["symbol"] == "AAPL")
    before_u, before_t = aapl["delta_bw"], p.snapshot["totals"]["delta_bw"]
    assert aapl["core"] is None and before_u
    # The demo holds 100 AAPL with a covered call: both are core.
    from app import allocator, buffett

    await store.set_setting(allocator.KEY, {"live": {"enabled": True}})
    await store.set_setting(
        buffett.SCORES_KEY, {"result": {"ranked": [{"symbol": "AAPL"}], "excluded": []}}
    )
    await p.tick()
    aapl = next(u for u in p.snapshot["underlyings"] if u["symbol"] == "AAPL")
    c = aapl["core"]
    assert c["shares"] == 100 and c["calls"] == 1  # no more than are held
    call = next(
        leg
        for st in aapl["strategies"]
        for leg in st["legs"]
        if leg["kind"] == "OPTION" and leg["put_call"] == "C"
    )
    assert c["delta"] == pytest.approx(100 - 100 * call["delta"], abs=0.01)
    # AAPL is left out entirely: its part of the delta is now zero, and the total moves by it.
    assert aapl["delta_bw"] == pytest.approx(0, abs=0.2)
    assert p.snapshot["totals"]["delta_bw"] == pytest.approx(before_t - before_u, abs=0.2)
    # Another account's lens being on does not touch this one; and an unranked stock is not core.
    await store.set_setting(allocator.KEY, {"other": {"enabled": True}})
    await p.tick()
    aapl = next(u for u in p.snapshot["underlyings"] if u["symbol"] == "AAPL")
    assert aapl["core"] is None and aapl["delta_bw"] == pytest.approx(before_u, rel=0.05)
