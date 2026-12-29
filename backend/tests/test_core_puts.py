from app import core_puts as P


def test_the_budget_opens_a_third_at_each_drawdown_level():
    assert P.scale(0.19) == 0 and P.scale(0.20) == 1 / 3
    assert P.scale(0.35) == 2 / 3 and P.scale(0.5) == 1.0


def test_expiration_nearest_45_days_inside_30_to_60():
    exps = [
        {"date": "a", "dte": 14},
        {"date": "b", "dte": 38},
        {"date": "c", "dte": 52},
        {"date": "d", "dte": 90},
    ]
    assert P.pick_expiration(exps)["date"] == "b"
    assert P.pick_expiration([{"date": "x", "dte": 10}]) is None


def test_the_put_is_the_highest_strike_at_or_under_the_entry_price():
    rows = [{"strike": s, "put": {"symbol": f"P{s}"}} for s in (90.0, 95.0, 100.0, 105.0)]
    rows.append({"strike": 97.0, "put": None})
    assert P.pick_put(rows, 99.0)["strike"] == 95.0
    assert P.pick_put(rows, 100.0)["strike"] == 100.0
    assert P.pick_put(rows, 80.0) is None


def test_contracts_fit_the_budget_the_total_and_the_cash_and_say_why_not():
    assert P.size(50.0, 12_000.0, 50_000.0, 50_000.0) == (2, None)  # 12,000 / 5,000
    assert P.size(50.0, 12_000.0, 6_000.0, 50_000.0) == (1, None)
    n, why = P.size(50.0, 4_000.0, 50_000.0, 50_000.0)
    assert n == 0 and "budget" in why
    n, why = P.size(50.0, 12_000.0, 50_000.0, 3_000.0)
    assert n == 0 and "cash" in why
    n, why = P.size(50.0, 12_000.0, 3_000.0, 50_000.0)
    assert n == 0 and "total" in why
