import math

import pytest
from fund_fixtures import YEARS, company, flow, instant

from app import buffett as B
from app import fundamentals as F
from app.store import MemoryStore
from app.universe import CoreUniverse


@pytest.fixture
def anyio_backend():
    return "asyncio"


def stock(sym, sector="Technology", price=50.0, risk=None, **over):
    return {
        "symbol": sym,
        "name": sym,
        "sector": sector,
        "facts": F.reduce_facts(company(**over)),
        "price": price,
        "risk": risk or {"beta": 0.8, "vol": 0.2, "down_capture": 0.8},
    }


def test_zscores_scale_to_0_100_flip_for_lower_is_better_and_clip_outliers():
    z = B._zscores([1, 2, 3], True)
    assert z[1] == pytest.approx(50) and z[0] < 50 < z[2]
    assert B._zscores([1, 2, 3], False)[0] > B._zscores([1, 2, 3], False)[2]
    assert B._zscores([5, 5], True) == [50, 50] and B._zscores([7], True) == [50]
    assert B._zscores([None, 2.0], True) == [None, 50]
    assert B._zscores([], True) == []
    # One wild figure is held at +3 standard deviations (100), and the rest are not flattened.
    wild = B._zscores([1.0] * 20 + [1000.0], True)
    assert wild[-1] == pytest.approx(100 * (3 + 3) / 6) and wild[0] > 40


def test_risk_figures_from_prices():
    from datetime import date, timedelta

    days = [date(2021, 1, 1) + timedelta(days=i) for i in range(1500)]
    bench = [(d, 100 * (1 + 0.0005 * i + 0.03 * math.sin(i / 9))) for i, d in enumerate(days)]
    # A stock that moves exactly twice as far as the benchmark each month: beta 2.
    from app.buffett import _month_ends

    ends = _month_ends(bench)
    keys = sorted(ends)
    price, mine = 100.0, {keys[0]: 100.0}
    for a, b in zip(keys, keys[1:], strict=False):
        price *= 1 + 2 * (ends[b] / ends[a] - 1)
        mine[b] = price
    stk = [(date(k[0], k[1], 28), v) for k, v in mine.items()]
    r = B.risk_figures(stk, bench)
    assert r["beta"] == pytest.approx(2.0, rel=0.01)
    assert r["down_capture"] == pytest.approx(2.0, rel=0.01)
    assert B.risk_figures([], bench) == {"beta": None, "vol": None, "down_capture": None}


def test_a_better_company_ranks_higher_within_its_sector():
    rows = [stock(f"T{i}", price=50.0) for i in range(5)]
    rows.append(
        stock(
            "BEST",
            risk={"beta": 0.5, "vol": 0.1, "down_capture": 0.4},
            **flow("ResearchAndDevelopmentExpense", {y: 400.0 for y in YEARS}),
        )
    )
    out = B.rank(rows, treasury=0.04)
    assert out["ranked"][0]["symbol"] == "BEST" and out["ranked"][0]["rank"] == 1
    assert [x["rank"] for x in out["ranked"]] == list(range(1, 7))
    assert set(out["ranked"][0]["pillars"]) == {"quality", "moat", "risk", "value"}
    assert 0 <= out["ranked"][-1]["score"] <= out["ranked"][0]["score"] <= 100


def test_failures_are_listed_with_reasons_and_not_ranked():
    bad = stock("DEBT", **instant("LongTermDebt", {y: 9000.0 for y in YEARS}))
    none = {"symbol": "ETF1", "name": None, "sector": None, "facts": None, "price": 10, "risk": {}}
    bank = stock("BANK", sector="Finance")
    note = {**none, "symbol": "ERR", "note": "SEC read failed: boom"}
    out = B.rank([bad, none, bank, note, stock("OK")], 0.04)
    ex = {x["symbol"]: x["reasons"] for x in out["excluded"]}
    assert "Net debt / EBITDA" in ex["DEBT"][0]
    assert "No SEC filings" in ex["ETF1"][0]
    assert "capital ratios" in ex["BANK"][0]
    assert ex["ERR"] == ["SEC read failed: boom"]
    assert [x["symbol"] for x in out["ranked"]] == ["OK"]


def test_a_stock_missing_a_whole_pillar_is_not_rated():
    risky = stock("NORISK", risk={"beta": None, "vol": None, "down_capture": None})
    out = B.rank([risky], 0.04)
    assert out["ranked"] == []
    assert "Low risk" in out["excluded"][0]["reasons"][0]


def test_small_sectors_are_ranked_against_everyone_and_say_so():
    rows = [stock(f"A{i}", sector="Energy") for i in range(2)] + [
        stock(f"B{i}", sector="Technology") for i in range(6)
    ]
    out = {x["symbol"]: x for x in B.rank(rows, 0.04)["ranked"]}
    assert out["A0"]["ranked_against"] == "all stocks"
    assert out["B0"]["ranked_against"] == "Technology"


def test_the_gatekeeper_wants_a_yield_over_the_treasury_plus_one_and_a_half_points():
    cheap = stock("CHEAP", price=10.0)  # a high free cash flow yield
    dear = stock("DEAR", price=5000.0)
    out = {x["symbol"]: x for x in B.rank([cheap, dear], 0.04)["ranked"]}
    assert out["CHEAP"]["gate"]["pass"] is True
    assert out["DEAR"]["gate"]["pass"] is False
    assert out["DEAR"]["gate"]["needed"] == pytest.approx(0.055)
    assert B.rank([cheap], None)["ranked"][0]["gate"]["pass"] is None  # no Treasury yield read


def test_clean_drops_infinity_and_symbols_are_parsed_once_each():
    assert B.clean({"a": [math.inf, 1.0, float("nan")]}) == {"a": [None, 1.0, None]}
    assert B.parse_symbols("aapl, MSFT\nAAPL  brk-b") == ["AAPL", "MSFT", "BRK-B"]


class FakeSource:
    async def quotes(self, symbols):
        return {s: {"quote": {"lastPrice": 50.0}} for s in symbols}

    async def daily_closes(self, symbol, days):
        return []


class FakeFund:
    async def cik(self, sym):
        return 1

    async def treasury_10y(self):
        return {"date": "2026-12-28", "yield": 0.0504}

    async def facts(self, sym):
        if sym == "BOOM":
            raise RuntimeError("down")
        return F.reduce_facts(company())


class FakeEarnings:
    sectors = {"AAA": "Technology", "BANKY": "Finance"}


@pytest.mark.anyio
async def test_a_run_ranks_the_universe_saves_it_and_survives_one_failure():
    store = MemoryStore()
    ranker = B.CoreRanker(store, FakeSource(), FakeFund(), CoreUniverse(store, FakeEarnings()))
    ranker.SEC_PAUSE_S = 0
    await ranker.uni.save([], ["AAA", "BOOM"])
    out = await ranker.run()
    assert out["excluded"][0]["symbol"] == "AAA"  # no price history: low risk unrated
    boom = next(x for x in out["excluded"] if x["symbol"] == "BOOM")
    assert "SEC read failed" in boom["reasons"][0]
    view = await ranker.view()
    assert view["universe"]["symbols"] == ["AAA", "BOOM"] and view["treasury"]["yield"] == 0.0504
    assert view["result"] == out and view["running"] is False


@pytest.mark.anyio
async def test_a_run_stops_at_once_when_sec_refuses_its_ticker_list():
    class Refused(FakeFund):
        calls = 0

        async def cik(self, sym):
            Refused.calls += 1
            raise RuntimeError("SEC's ticker list answered HTTP 403 (rate limit)")

    store = MemoryStore()
    ranker = B.CoreRanker(store, FakeSource(), Refused(), CoreUniverse(store, FakeEarnings()))
    await ranker.uni.save([], ["AAA", "BBB", "CCC"])
    ranker.start()
    await ranker.task
    assert Refused.calls == 1
    assert "HTTP 403" in (await ranker.view())["error"]


def test_no_gross_profit_uses_operating_figures_and_skips_the_brand_test_with_flags():
    raw = company()
    raw["facts"]["us-gaap"].pop("CostOfRevenue")
    row = {
        "symbol": "NOGP",
        "name": "x",
        "sector": "Industrials",
        "facts": F.reduce_facts(raw),
        "price": 50.0,
        "risk": {"beta": 0.8, "vol": 0.2, "down_capture": 0.8},
    }
    out = B.rank([row], 0.04)
    assert out["ranked"], out["excluded"]
    got = out["ranked"][0]
    assert "no gross profit: operating margin used" in got["flags"]
    assert got["metrics"]["brand"] is None
    assert got["metrics"]["gp_assets"] == pytest.approx(300 / 1500)


def test_a_pillar_needs_two_metrics_and_missing_inputs_are_insufficient_data():
    one = stock("ONE", risk={"beta": 0.8, "vol": None, "down_capture": None})
    two = stock("TWO", risk={"beta": 0.8, "vol": 0.2, "down_capture": None})
    out = B.rank([one, two], 0.04)
    assert [x["symbol"] for x in out["ranked"]] == ["TWO"]
    raw = company()
    raw["facts"]["us-gaap"].pop("Assets")
    bare = {**stock("BARE"), "facts": F.reduce_facts(raw)}
    reason = B.rank([bare], 0.04)["excluded"][0]["reasons"][0]
    assert reason == "Insufficient data: no assets"


def test_only_the_best_of_the_pack_can_be_a_candidate_however_cheap_the_price():
    best = stock("BEST", price=10.0)
    weak = stock("WEAK", price=10.0, risk={"beta": 1.6, "vol": 0.6, "down_capture": 1.5})
    dear = stock("DEAR", price=5000.0)
    out = {x["symbol"]: x for x in B.rank([best, weak, dear], 0.04)["ranked"]}
    assert out["WEAK"]["gate"]["pass"] is True  # cheap enough ...
    assert out["WEAK"]["top_quality"] is False and out["WEAK"]["candidate"] is False
    assert out["BEST"]["candidate"] is True
    assert out["DEAR"]["candidate"] is False


def test_the_free_cash_flow_yield_looks_through_the_cycle():
    raw = company()
    fcf = F.free_cash_flow(F.reduce_facts(raw))
    growing = F.valuation(F.reduce_facts(raw), 50.0)
    assert growing["fcf_yield"] < growing["fcf_latest_yield"]  # the average lags a growing year
    # a peak last year: capex collapses so the latest free cash flow is far above the average
    peak = company()
    us = peak["facts"]["us-gaap"]
    for r in us["PaymentsToAcquirePropertyPlantAndEquipment"]["units"]["USD"]:
        if r["end"].startswith(str(max(fcf))):
            r["val"] = 0.0
    f = F.reduce_facts(peak)
    v = F.valuation(f, 50.0)
    assert v["fcf_latest_yield"] > v["fcf_yield"] > 0


def test_candidates_view_sizes_whole_shares_and_separates_waiting_gaps_and_failures():
    best = stock("BEST", price=10.0)
    rows = [best, stock("DEAR", price=5000.0), stock("MID", price=10.0)]
    thin = {
        **stock("THIN"),
        "facts": {
            **F.reduce_facts(company()),
            "flags": ["possible successor registrant, check the predecessor CIK"],
        },
    }
    ocf = thin["facts"]["items"]["operating_cash_flow"]
    thin["facts"]["items"]["operating_cash_flow"] = dict(list(ocf.items())[-3:])  # too short
    gap = {"symbol": "GAP", "name": None, "sector": None, "facts": None, "price": 1, "risk": {}}
    result = B.clean(B.rank([*rows, thin, gap], 0.04))
    alloc = {"per_name": {"low": 100.0, "high": 255.0}, "name_limits": {"no_buy": 500.0}}
    v = B.candidates_view(result, alloc, {"BEST": 60.0})
    (cand,) = v["candidates"]
    assert cand["symbol"] == "BEST" and cand["sizing"] == {
        "shares_low": 10,
        "shares_high": 25,
        "dollars_high": 250.0,
    }
    assert "at the single-name cap: no new buying" in cand["notes"]  # 60 sh x $10 over $500
    assert [w["symbol"] for w in v["waiting"]] == []  # DEAR is not top quality here
    assert {o["symbol"] for o in v["others"]} >= {"DEAR", "MID"}  # but is never hidden
    assert {x["symbol"] for x in v["insufficient"]} == {"GAP", "THIN"}
    pricey = B.candidates_view(B.clean(B.rank([stock("BIG", price=1000.0)], 0.04)), alloc, {})
    assert (
        "unaffordable at this account size"
        in (pricey["candidates"] + pricey["waiting"])[0]["notes"]
    )
    assert B.candidates_view(None, alloc, {}) == {
        "candidates": [],
        "waiting": [],
        "others": [],
        "insufficient": [],
        "failed": [],
    }


def test_a_company_missing_only_figures_is_insufficient_data_not_failed():
    raw = company()
    raw["facts"]["us-gaap"].pop("DepreciationDepletionAndAmortization")
    row = {**stock("GAPPY"), "facts": F.reduce_facts(raw)}
    out = B.rank([row], 0.04)
    assert out["ranked"] == []
    (e,) = out["excluded"]
    assert e["reasons"] == ["Insufficient data: Net debt / EBITDA: no data"]
    v = B.candidates_view(B.clean(out), {}, {})
    assert [x["symbol"] for x in v["insufficient"]] == ["GAPPY"] and v["failed"] == []
