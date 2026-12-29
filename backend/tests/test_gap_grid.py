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
