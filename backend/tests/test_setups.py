from datetime import date, timedelta

from app import setups
from app.scanner import DEFAULTS, _mid, nearest_delta

S = {**DEFAULTS}


def row(k, put=None, call=None):
    def opt(pc, v):
        if v is None:
            return None
        d, mark = v
        return {
            "symbol": f"X{pc}{k:g}",
            "delta": d,
            "mark": mark,
            "bid": mark - 0.05,
            "ask": mark + 0.05,
        }

    return {"strike": k, "put": opt("P", put), "call": opt("C", call)}


def closes(path):
    d0 = date(2026, 10, 1)
    return [(d0 + timedelta(days=i), v) for i, v in enumerate(path)]


def test_grind_is_a_slow_steady_move_with_realized_under_implied():
    up = closes([100 * 1.002**i for i in range(21)])  # +4% in 20 small steps
    g = setups.grind(up, 25.0, 10.0, S)
    assert g["direction"] == "up" and g["move"] > 0.03
    assert setups.grind(closes([100 * 0.998**i for i in range(21)]), 25.0, 10.0, S)[
        "direction"
    ] == ("down")
    # One big day: a shock, not a grind.
    jump = [100 * 1.001**i for i in range(20)] + [106.0]
    assert setups.grind(closes(jump), 25.0, 10.0, S) is None
    # Too small a move, or realized over implied: no grind.
    assert setups.grind(closes([100 * 1.0005**i for i in range(21)]), 25.0, 10.0, S) is None
    assert setups.grind(up, 10.0, 25.0, S) is None
    assert setups.grind(up[:10], 25.0, 10.0, S) is None


def test_classify_matches_the_chart_to_a_setup_and_respects_its_switch():
    low = {"direction": "down", "reasons": ["near the 52-week low"]}
    high = {"direction": "up", "reasons": ["a 2.4σ rally"]}
    key, why = setups.classify(low, None, 1.0, S)
    assert key == "lizard" and "near its lows" in why and "calls rich" in why
    assert setups.classify(low, None, 6.0, S) is None  # puts dear: no lizard
    assert setups.classify(high, None, 6.0, S)[0] == "reverse_lizard"
    down = {"direction": "down", "move": -0.04, "biggest_day": 1.6}
    assert setups.classify(None, down, 6.0, S)[0] == "put_ratio"
    assert setups.classify(None, {**down, "direction": "up", "move": 0.04}, 1.0, S)[0] == (
        "call_ratio"
    )
    assert setups.classify(low, None, 1.0, {**S, "setup_lizard": False}) is None


def chain():
    # Spot about 100: puts and calls with deltas and mid prices.
    return [
        row(85, put=(-0.10, 0.60)),
        row(90, put=(-0.18, 1.10)),
        row(95, put=(-0.30, 2.00), call=(0.62, 6.50)),
        row(100, put=(-0.50, 3.60), call=(0.50, 3.60)),
        row(105, put=(-0.62, 6.40), call=(0.30, 2.10)),
        row(106, call=(0.27, 1.80)),
        row(110, call=(0.18, 1.00)),
        row(115, call=(0.10, 0.50)),
    ]


def test_jade_lizard_takes_in_more_than_the_call_spread_is_wide():
    legs, label = setups.build("lizard", chain(), S, nearest_delta, _mid)
    # Short 95 put 2.00 + short 105 call 2.10 - long 106 call 1.80 = 2.30 > 1 wide.
    assert [x["symbol"] for x in legs] == ["XP95", "XC105", "XC106"]
    assert [x["quantity"] for x in legs] == [-1, -1, 1]
    assert "credit 2.30 > 1 width, no upside risk" in label
    # With only a 5-wide wing, 2.00 + 2.10 - 1.00 = 3.10 is under the width: no lizard.
    wide = [r for r in chain() if r["strike"] != 106]
    legs, why = setups.build("lizard", wide, S, nearest_delta, _mid)
    assert legs is None and "credit 3.10 is under the 5 spread's width" in why


def test_front_ratios_are_for_a_credit_only():
    legs, label = setups.build("put_ratio", chain(), S, nearest_delta, _mid)
    # Long 95 put 2.00, two short 90 puts 1.10: a 0.20 credit.
    assert [(x["symbol"], x["quantity"]) for x in legs] == [("XP95", 1), ("XP90", -2)]
    assert "credit 0.20, no upside risk" in label


def test_call_ratio_debit_is_refused():
    # Long 105 call 2.10, two short 110 calls 1.00: a 0.10 debit.
    legs, why = setups.build("call_ratio", chain(), S, nearest_delta, _mid)
    assert legs is None and "0.10 debit, not a credit" in why


def test_calendar_signal_is_low_iv_and_a_grind():
    down = closes([100 * 0.998**i for i in range(21)])
    up = closes([100 * 1.002**i for i in range(21)])
    key, why = setups.calendar_signal(18, down, S)
    assert key == "put_calendar" and "IV rank 18" in why and "grinding lower" in why
    assert setups.calendar_signal(18, up, S)[0] == "call_calendar"
    assert setups.calendar_signal(30, down, S)[0] == "put_calendar"  # tastylive: under 35
    assert setups.calendar_signal(40, down, S) is None  # IV rank over the calendar maximum
    assert setups.calendar_signal(18, down, {**S, "setup_put_calendar": False}) is None


def test_range_bound_low_iv_is_an_at_the_money_calendar():
    # Wiggling around 100, ending 0.5% up: going nowhere.
    side = closes([100 + (0.6 if i % 2 else -0.6) + i * 0.025 for i in range(21)])
    key, why = setups.calendar_signal(18, side, S)
    assert key == "calendar" and "range-bound" in why
    assert setups.calendar_signal(18, side, {**S, "setup_calendar": False}) is None
    assert setups.calendar_signal(40, side, S) is None
    # One outsized day is not range-bound.
    jump = closes([100 + (0.2 if i % 2 else -0.2) + (2.0 if i >= 10 else 0) for i in range(21)])
    assert setups.calendar_signal(18, jump, S) is None


def test_back_month_is_the_next_monthly_three_to_nine_weeks_out():
    front = {"date": "2026-12-18", "dte": 37, "monthly": True}
    exps = [
        front,
        {"date": "2026-12-24", "dte": 43, "monthly": False},
        {"date": "2027-01-15", "dte": 65, "monthly": True},
        {"date": "2027-02-19", "dte": 100, "monthly": True},
    ]
    assert setups.back_month(exps, front)["date"] == "2027-01-15"
    assert setups.back_month(exps[:2], front) is None


def test_calendar_sells_the_front_and_buys_the_back_for_a_debit():
    front = chain()

    def later(r, extra):
        p, c = r["put"], r["call"]
        return row(
            r["strike"],
            put=(p["delta"], p["mark"] + extra) if p else None,
            call=(c["delta"], c["mark"] + extra) if c else None,
        )

    s = {**S, "calendar_delta": 0.30}
    back = [later(r, 1.10) for r in front]
    legs, label = setups.build_calendar("put_calendar", front, back, s, nearest_delta, _mid)
    # Sell the front 95 put (0.30 delta, 2.00), buy the back 95 put (3.10): a 1.10 debit.
    assert [x["quantity"] for x in legs] == [-1, 1]
    assert legs[0]["symbol"] == legs[1]["symbol"] == "XP95"  # same strike, own expiration
    assert "Put calendar 95P: debit 1.10" in label
    legs, label = setups.build_calendar("call_calendar", front, back, s, nearest_delta, _mid)
    assert "Call calendar 105C: debit 1.10" in label
    # Back cheaper than front: not a debit, no calendar.
    cheap = [later(r, -0.30) for r in front]
    legs, why = setups.build_calendar("put_calendar", front, cheap, s, nearest_delta, _mid)
    assert legs is None and "would not be a debit" in why
    # Neutral: the strike nearest the price, the cheaper of puts and calls.
    pricier_calls = [
        row(
            r["strike"],
            put=(r["put"]["delta"], r["put"]["mark"] + 1.10) if r["put"] else None,
            call=(r["call"]["delta"], r["call"]["mark"] + 1.40) if r["call"] else None,
        )
        for r in front
    ]
    legs, label = setups.build_calendar(
        "calendar", front, pricier_calls, s, nearest_delta, _mid, 101.2
    )
    assert legs[0]["symbol"] == "XP100" and label.startswith("Calendar 100P: debit 1.10")
    legs, why = setups.build_calendar("calendar", front, back, s, nearest_delta, _mid)
    assert legs is None and "no price" in why
