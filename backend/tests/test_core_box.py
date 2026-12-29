import pytest

from app import core_box as B


def row(k, c, p):
    def q(bid, ask, sym):
        return {"symbol": sym, "bid": bid, "ask": ask, "mark": (bid + ask) / 2}

    return {"strike": k, "call": q(*c, f"C{k}"), "put": q(*p, f"P{k}")}


def test_rate_from_the_price_and_the_face():
    # 9,600 of credit against a 10,000 face for a year: 4.17%
    assert B.rate(96.0, 100.0, 365) == pytest.approx(0.041667, abs=1e-5)
    assert B.rate(0.0, 100.0, 365) is None and B.rate(100.0, 100.0, 365) is None


def test_price_box_credit_natural_and_mid_with_the_right_legs():
    rows = [row(5000, (210.0, 211.0), (80.0, 81.0)), row(5100, (150.0, 151.0), (125.0, 126.0))]
    b = B.price_box(rows, 5000, 5100)
    # sell the 5000 call and 5100 put at the bid, buy the 5100 call and 5000 put at the ask
    assert b["credit_natural"] == pytest.approx(210 - 151 + 125 - 81)
    assert b["credit_mid"] == pytest.approx(210.5 - 150.5 + 125.5 - 80.5)
    qty = {(x["put_call"], x["strike"]): x["quantity"] for x in b["legs"]}
    assert qty == {("C", 5000): -1, ("C", 5100): 1, ("P", 5100): -1, ("P", 5000): 1}
    assert B.price_box(rows, 5000, 5200) is None


def test_strikes_expiration_and_sizing():
    rows = [{"strike": k} for k in (4900, 5000, 5100, 5200)]
    assert B.pick_strikes(rows, 5050, 100) == (5000, 5100)
    assert B.pick_strikes(rows, 5300, 100) == (5100, 5200)
    assert B.pick_strikes(rows, 4000, 100) is None
    exps = [{"date": "a", "dte": 100}, {"date": "b", "dte": 350}, {"date": "c", "dte": 390}]
    assert B.pick_expiration(exps)["date"] == "b"
    assert B.pick_expiration(exps, ["b"])["date"] == "c"  # a new maturity is preferred
    assert B.pick_expiration([{"date": "x", "dte": 30}]) is None
    # 9,600 a box, 50,000 wanted, 9,600 already supplied: four boxes
    assert B.size(50_000, 9_600, 10_000, 9_600) == 4
    assert B.size(5_000, 9_600, 10_000, 9_600) == 0


def test_a_ladder_keeps_each_maturity_to_a_third_once_there_are_several():
    m = {"2027-06": 10_000.0, "2027-09": 10_000.0}
    assert B.ladder_ok({}, "2027-12", 10_000.0)
    assert B.ladder_ok(m, "2027-12", 10_000.0)  # three equal: a third each
    assert not B.ladder_ok(m, "2027-06", 10_000.0)  # 20,000 of 30,000
    assert B.ladder_ok({"a": 1.0}, "a", 1.0)  # a single maturity so far


def test_roll_plan_flags_early_rolls_when_restricted_and_repays_from_reserve_not_stock():
    boxes = [
        {
            "symbol": "SPX",
            "expiration": "2027-03-19",
            "dte": 40,
            "contracts": 2,
            "face": 20_000.0,
            "credit": 19_200.0,
            "mark": -19_800.0,
        },
        {
            "symbol": "SPX",
            "expiration": "2027-09-17",
            "dte": 250,
            "contracts": 1,
            "face": 10_000.0,
            "credit": 9_500.0,
            "mark": -9_700.0,
        },
    ]
    lines = B.roll_plan(boxes, reserve_value=15_000.0, cash=10_000.0, nlv=300_000.0)
    near, far = lines
    assert near["status"] == "roll now" and near["covered"]
    assert far["status"] == "ok" and far["notes"] == []
    low = B.roll_plan(boxes, 1_000.0, 0.0, nlv=90_000.0)[0]
    assert low["status"] == "repay" and not low["covered"]
    assert any("never sell stock" in n for n in low["notes"])
    assert B.liability(boxes) == 29_500.0
