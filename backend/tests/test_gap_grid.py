from datetime import date

from app import portfolio_view as pv

TODAY = date(2026, 1, 2)


def snap(legs, spot=100.0, nl=100_000.0):
    return {
        "account": {"net_liq": nl},
        "underlyings": [{"price": spot, "strategies": [{"legs": legs}]}],
    }


def test_shares_move_one_for_one_and_a_short_put_loses_more_than_its_credit():
    g = pv.gap_grid(snap([{"kind": "EQUITY", "quantity": 100}]), TODAY)
    assert g["pl"][0][0] == -3000.0 and g["pl"][0][3] == 1000.0
    put = {
        "kind": "OPTION",
        "put_call": "P",
        "strike": 95.0,
        "expiration": "2026-02-06",
        "quantity": -1,
        "mark": 1.5,
        "iv": 25.0,
    }
    g = pv.gap_grid(snap([put]), TODAY)
    assert g["pl"][0][1] < -1000  # -20% with the same vol: deep in the money
    assert g["pl"][2][1] < g["pl"][0][1]  # more volatility, a bigger loss
    assert g["pl"][0][3] > 0  # up 10%: the put loses value, the seller gains
    assert g["pct_nl"][0][1] == round(g["pl"][0][1] / 100_000, 4)


def test_nothing_to_reprice_gives_none_and_a_leg_without_iv_is_counted():
    assert pv.gap_grid({"underlyings": []}, TODAY) is None
    leg = {
        "kind": "OPTION",
        "put_call": "P",
        "strike": 95.0,
        "expiration": "2026-02-06",
        "quantity": -1,
        "mark": 1.5,
        "iv": None,
    }
    assert pv.gap_grid(snap([leg]), TODAY) is None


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


def test_earnings_surprise_is_eps_over_forecast_and_skips_missing_figures():
    from app import earnings as E

    payload = {
        "data": {
            "rows": [
                {"symbol": "AAA", "eps": "$1.10", "epsForecast": "$1.00"},
                {"symbol": "BBB", "eps": "($0.50)", "epsForecast": "($1.00)"},
                {"symbol": "CCC", "eps": "", "epsForecast": "$1.00"},
                {"symbol": "DDD", "eps": "$1.00", "epsForecast": "$0.00"},
            ]
        }
    }
    assert E.parse_surprises(payload) == {"AAA": 0.1, "BBB": 0.5}


def test_drawdown_depth_and_longest_time_under_a_high():
    from app import dashboard as D

    curve = [
        ["2026-01-01", 100.0],
        ["2026-01-10", 40.0],
        ["2026-02-01", 100.0],
        ["2026-02-05", 130.0],
        ["2026-02-20", 90.0],
    ]
    d = D.drawdown(curve)
    assert d == {"worst": -60.0, "longest_days": 31, "current_days": 15}
    assert D.drawdown([]) is None
