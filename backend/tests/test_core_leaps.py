from app import core_leaps as L


def test_expiration_and_the_deep_call_chosen():
    assert (
        L.pick_expiration(
            [{"date": "a", "dte": 200}, {"date": "b", "dte": 500}, {"date": "c", "dte": 700}]
        )["date"]
        == "b"
    )
    assert L.pick_expiration([{"date": "a", "dte": 90}]) is None
    rows = [
        {"strike": s, "call": {"symbol": f"C{s}", "delta": d, "mark": m}}
        for s, d, m in (
            (80.0, 0.9, 30.0),
            (90.0, 0.82, 22.0),
            (100.0, 0.7, 15.0),
            (70.0, 0.95, 38.0),
        )
    ]
    assert L.pick_call(rows)["strike"] == 90.0  # the shallowest that is still 0.80 or more
    assert L.pick_call([rows[2]]) is None


def test_contracts_cover_the_exposure_within_the_premium_cap_and_cash():
    # 0.8 delta on a $100 stock: 8,000 of exposure per contract for 2,200 of premium.
    assert L.size(16_000.0, 100.0, 0.8, 22.0, 10_000.0, 10_000.0) == (2, None)
    assert L.size(40_000.0, 100.0, 0.8, 22.0, 5_000.0, 10_000.0) == (2, None)  # the cap bites
    n, why = L.size(8_000.0, 100.0, 0.8, 22.0, 1_000.0, 10_000.0)
    assert n == 0 and "premium cap" in why
    n, why = L.size(8_000.0, 100.0, 0.8, 22.0, 10_000.0, 1_000.0)
    assert n == 0 and "cash" in why


def test_exposure_needed_and_the_roll_floor():
    assert L.exposure_needed(20_000.0, 5_000.0) == 15_000.0 and L.exposure_needed(1.0, 5.0) == 0.0
    assert L.needs_roll(179) and not L.needs_roll(180)
