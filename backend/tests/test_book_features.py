from datetime import date

import pytest

TODAY = date(2026, 1, 2)


def snap(legs, spot=100.0, nl=100_000.0):
    return {
        "account": {"net_liq": nl},
        "underlyings": [{"price": spot, "strategies": [{"legs": legs}]}],
    }


def _chain(sym, pl, dte=45, kind="close"):
    from datetime import datetime

    opened = int(datetime(2026, 1, 5).timestamp())
    exp = "260220"  # 46 days after Jan 5
    return {
        "id": f"{sym}{pl}",
        "status": "closed",
        "underlying": sym,
        "strategy": "Strangle",
        "opened_at": opened,
        "closed_at": opened + 20 * 86400,
        "realized_pl": pl,
        "events": [
            {
                "kind": "open",
                "net": 100.0,
                "meta": {},
                "legs": [{"symbol": f"{sym:<6}{exp}P00090000", "quantity": -1, "price": 1.0}],
            },
            {"kind": kind, "net": -50.0, "meta": {}, "legs": []},
        ],
    }


def test_track_record_counts_followed_trades_only_and_needs_enough_of_them():
    from app import dashboard as D

    chains = [_chain("WIN", 50.0 + i) for i in range(6)] + [
        _chain("LOSE", -50.0 - i) for i in range(6)
    ]
    chains.append(_chain("WIN", -500.0, kind="expire"))  # left to expire: not counted against it
    rec = D.track_record(chains)
    assert rec["WIN"]["trades"] == 6 and rec["WIN"]["rate"] == 1.0
    assert rec["WIN"]["adjust"] > 0 > rec["LOSE"]["adjust"]
    few = D.track_record([_chain("NEW", -10.0)])
    assert few["NEW"]["adjust"] == 0.0  # one trade is not a record


def test_cash_flow_warnings_flag_debt_underinvestment_and_stock_pay():
    from app import fundamentals as F

    items = {
        "operating_cash_flow": {"2023": 150.0, "2024": 160.0, "2025": 170.0},
        "capex": {"2023": 50.0, "2024": 50.0, "2025": 50.0},
        "depreciation": {"2023": 100.0, "2024": 100.0, "2025": 100.0},
        "cash": {"2025": 100.0},
        "long_debt": {"2025": 1100.0},
        "sbc": {"2025": 30.0},
        "operating_income": {"2025": 100.0},
    }
    f = {"items": items}  # FCF 2025 = 120
    assert F.debt_to_fcf(f) == pytest.approx(1000 / 120)
    assert F.capex_to_depreciation(f) == pytest.approx(0.5)
    assert F.sbc_share_of_fcf(f) == pytest.approx(0.25)
    assert len(F.warnings(f)) == 3
    assert F.warnings({"items": {}}) == []


def test_leaps_financing_rate_from_put_call_parity():
    from app import core_leaps as L

    # S 100, K 80, call 22.5 for 365 days, no dividend: 80*exp(-r) = 77.5 -> r ~ 3.2%
    assert L.financing_rate(100, 80, 22.5, 365) == pytest.approx(0.0317, abs=0.001)
    # forgone dividends of 2% a year lower the base and raise the rate paid
    assert L.financing_rate(100, 80, 22.5, 365, 0.02) > L.financing_rate(100, 80, 22.5, 365)
    assert L.financing_rate(100, 80, 22.5, 0) is None


def test_short_put_early_exercise_test_is_time_value_under_interest_on_the_strike():
    from datetime import date

    from app import dividends as Dv

    today = date(2026, 1, 2)
    put = {
        "kind": "OPTION",
        "put_call": "P",
        "strike": 100.0,
        "expiration": "2026-02-20",
        "quantity": -1,
        "mark": 12.1,
    }
    # 49 days: interest 100 * 4% * 49/365 = 0.54; spot 88 -> intrinsic 12, time value 0.1
    assert Dv.put_at_risk([put], 88.0, today)[0]["time_value"] == 0.1
    assert Dv.put_at_risk([put], 99.0, today) == []  # time value 11 is far over the interest
    assert Dv.put_at_risk([put], 105.0, today) == []  # out of the money
    assert Dv.put_at_risk([{**put, "quantity": 1}], 88.0, today) == []  # long, not short


def test_actual_mix_classes_sum_to_net_liq():
    from app import allocator as A

    rows = A.actual_mix(1000.0, 200.0, 300.0, 100.0, 150.0, 50.0)
    assert [r["key"] for r in rows] == [
        "reserve_fund",
        "index_fund",
        "stocks",
        "options",
        "cash",
        "other",
    ]
    assert [r["value"] for r in rows] == [200.0, 300.0, 100.0, 0.0, 200.0, 200.0]
    assert sum(r["share"] for r in rows) == pytest.approx(1.0)
    withbp = A.actual_mix(1000.0, 200.0, 300.0, 100.0, 150.0, 50.0, 260.0)
    v = {r["key"]: r["value"] for r in withbp}
    assert v["options"] == 260.0 and v["cash"] == 0.0 and v["reserve_fund"] == 140.0
    assert v["stocks"] == 100.0 and sum(r["share"] for r in withbp) == pytest.approx(1.0)
    neg = A.actual_mix(1000.0, 0.0, 0.0, 1100.0, -50.0, 0.0)  # negative cash is not cash
    assert neg[-1]["value"] == -100.0


def test_old_reading_of_saved_facts_is_fetched_again():
    import asyncio

    from app import fundamentals as F

    calls = []

    class Store:
        def __init__(self):
            self.d = {}

        async def get_setting(self, k):
            return self.d.get(k)

        async def set_setting(self, k, v):
            self.d[k] = v

    st = Store()
    st.d[F.CACHE_PREFIX + "AAA"] = {"at": 1e12, "recheck_at": 1e12, "items": {}, "cik": 1}
    svc = F.Fundamentals.__new__(F.Fundamentals)
    svc.store = st
    svc.clock = lambda: 1.0

    async def ciks(sym):
        calls.append(sym)
        return [], False

    svc.ciks = ciks
    asyncio.run(svc.facts("AAA"))
    assert calls == ["AAA"]  # a cache without the current parser version is not trusted
