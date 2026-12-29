"""The Core Universe: index lists, sector dropping before any fetch, and its saved settings."""

import httpx
import pytest

from app import universe as U
from app.store import MemoryStore

PAGE = """
<table class="wikitable sortable"><tbody>
<tr><th>Symbol</th><th>Security</th><th>GICS Sector</th><th>Date added</th></tr>
<tr><td><a href="x">AAA</a></td><td>Alpha</td><td>Information Technology</td><td>1999</td></tr>
<tr><td>BRK.B<!-- DO NOT CHANGE --></td><td>Berkshire</td><td>Financials</td><td>2010</td></tr>
<tr><td><a data-mw='{"a":">"}'>CCC</a></td><td>Charlie &amp; Co</td><td>Utilities</td></tr>
<tr><td>DDD</td><td>Delta</td><td>Health Care</td><td>2012</td></tr>
</tbody></table>
<table class="wikitable"><tr><th>Date</th><th>Added</th></tr><tr><td>x</td><td>y</td></tr></table>
"""


def test_parse_index_reads_symbols_names_and_sectors_through_odd_html():
    got = U.parse_index(PAGE)
    assert [m["symbol"] for m in got] == ["AAA", "BRK/B", "CCC", "DDD"]
    assert got[2]["name"] == "Charlie & Co" and got[0]["sector"] == "Information Technology"
    assert U.parse_index("<p>nothing</p>") == []


def test_merge_gives_each_stock_once_with_its_first_index_and_adds_by_hand():
    per = {
        "sp500": [{"symbol": "AAA", "name": "a", "sector": "Materials"}],
        "sp400": [
            {"symbol": "AAA", "name": "a", "sector": "Materials"},
            {"symbol": "BBB", "name": "b", "sector": "Energy"},
        ],
    }
    got = U.merge_members(per, ["ZZZ", "AAA"], {"ZZZ": "Technology"})
    assert [(m["symbol"], m["source"]) for m in got] == [
        ("AAA", "S&P 500"),
        ("BBB", "S&P 400 (mid caps)"),
        ("ZZZ", "added by you"),
    ]
    assert got[2]["sector"] == "Information Technology"


def handler(counter):
    def h(req: httpx.Request) -> httpx.Response:
        counter.append(str(req.url))
        return httpx.Response(200, text=PAGE)

    return h


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_sectors_are_dropped_before_anything_is_fetched_and_counted():
    seen: list[str] = []
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler(seen)))
    uni = U.CoreUniverse(MemoryStore(), client=client)
    await uni.save(["sp500"], ["EEE"])
    m = await uni.members()
    assert [x["symbol"] for x in m["symbols"]] == ["AAA", "DDD", "EEE"]
    assert m["dropped"] == {"Financials": 1, "Utilities": 1} and m["total"] == 5
    assert m["loaded"] == ["sp500"]
    await uni.save(["sp500"], [], dropped=[])  # your choice: keep every sector
    assert len((await uni.members())["symbols"]) == 4
    assert len(seen) == 1  # the list is read once a week, not every time


@pytest.mark.anyio
async def test_the_page_you_look_at_never_waits_on_wikipedia_and_an_old_copy_survives_a_failure():
    seen: list[str] = []
    now = [1000.0]
    ok = [True]

    def h(req):
        seen.append("hit")
        return httpx.Response(200, text=PAGE) if ok[0] else httpx.Response(503)

    client = httpx.AsyncClient(transport=httpx.MockTransport(h))
    uni = U.CoreUniverse(MemoryStore(), client=client, clock=lambda: now[0])
    await uni.save(["sp500"], [])
    assert (await uni.members(fetch=False))["symbols"] == [] and seen == []
    assert len((await uni.members())["symbols"]) == 2
    now[0] += U.REFRESH_S + 1
    ok[0] = False
    assert len((await uni.members())["symbols"]) == 2  # stale but kept
    with pytest.raises(ValueError):
        await uni.save(["dow"], [])


@pytest.mark.anyio
async def test_an_unreadable_list_with_no_copy_says_so():
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    uni = U.CoreUniverse(MemoryStore(), client=client)
    await uni.save(["sp400"], [])
    with pytest.raises(RuntimeError, match="S&P 400"):
        await uni.members()


@pytest.mark.anyio
async def test_the_old_typed_list_carries_over_as_added_by_you():
    store = MemoryStore()
    await store.set_setting("buffett_universe", ["AAPL", "MSFT"])
    assert (await U.CoreUniverse(store).settings())["extra"] == ["AAPL", "MSFT"]
