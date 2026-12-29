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
