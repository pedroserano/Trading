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


def test_range_bound_low_iv_is_an_at_the_money_calendar():
    # Wiggling around 100, ending 0.5% up: going nowhere.
    side = closes([100 + (0.6 if i % 2 else -0.6) + i * 0.025 for i in range(21)])
    key, why = setups.calendar_signal(18, side, S)
    assert key == "calendar" and "range-bound" in why
    assert setups.calendar_signal(18, side, {**S, "setup_calendar": False}) is None
    assert setups.calendar_signal(30, side, S)[0] == "calendar"  # tastylive: under 35
    assert setups.calendar_signal(40, side, S) is None
    # Grinding one way is not a calendar (tastylive's is neutral).
    down = closes([100 * 0.998**i for i in range(21)])
    assert setups.calendar_signal(18, down, S) is None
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


def test_calendar_sells_the_front_and_buys_the_back_at_the_money_for_a_debit():
    front = chain()

    def later(r, put_extra, call_extra):
        p, c = r["put"], r["call"]
        return row(
            r["strike"],
            put=(p["delta"], p["mark"] + put_extra) if p else None,
            call=(c["delta"], c["mark"] + call_extra) if c else None,
        )

    # The strike nearest the price (101.2: 100), the cheaper of puts and calls.
    back = [later(r, 1.10, 1.40) for r in front]
    legs, label = setups.build_calendar(front, back, 101.2, _mid)
    assert [x["quantity"] for x in legs] == [-1, 1]
    assert legs[0]["symbol"] == legs[1]["symbol"] == "XP100"  # same strike, own expiration
    assert label.startswith("Calendar 100P: debit 1.10")
    back = [later(r, 1.40, 1.10) for r in front]
    assert setups.build_calendar(front, back, 101.2, _mid)[1].startswith("Calendar 100C")
    # Back cheaper than front: not a debit, no calendar.
    cheap = [later(r, -0.30, -0.30) for r in front]
    legs, why = setups.build_calendar(front, cheap, 101.2, _mid)
    assert legs is None and "no debit" in why
    legs, why = setups.build_calendar(front, back, None, _mid)
    assert legs is None and "no price" in why


def test_straddle_iron_fly_and_big_lizard_sell_the_money():
    legs, label = setups.build_straddle(chain(), 101.0, _mid)
    assert [x["symbol"] for x in legs] == [
        "XP100",
        "XC100",
    ] and label == "Straddle 100: credit 7.20"
    # Wings at 10 delta by default (tastylive's study): the 85 put and the 115 call,
    # 0.60 + 0.50.
    legs, label = setups.build_iron_fly(chain(), 101.0, _mid, nearest_delta)
    assert [x["symbol"] for x in legs] == ["XP85", "XP100", "XC100", "XC115"]
    assert [x["quantity"] for x in legs] == [1, -1, -1, 1]
    assert label == "Iron fly 85/100/115: credit 6.10"
    # 16 delta, tastylive's dynamic iron fly: the 90 put and the 110 call.
    assert setups.build_iron_fly(chain(), 101.0, _mid, nearest_delta, 0.16)[1] == (
        "Iron fly 90/100/110: credit 5.10"
    )
    # The furthest call leaving a credit over the width: 105 (7.20 - 2.10 = 5.10 > 5);
    # 106 leaves 5.40, under its 6.
    legs, label = setups.build_big_lizard(chain(), 101.0, _mid)
    assert [x["symbol"] for x in legs] == ["XP100", "XC100", "XC105"]
    assert label == "Big lizard 100/105C: credit 5.10"
    assert setups.build_straddle(chain(), None, _mid)[0] is None


def test_broken_wing_butterfly_is_a_credit_with_the_narrowest_far_wing():
    puts = [
        row(80, put=(-0.04, 0.20)),
        row(85, put=(-0.08, 0.40)),
        row(90, put=(-0.15, 0.80)),
        row(95, put=(-0.30, 2.00)),
        row(100, put=(-0.50, 3.60)),
    ]
    legs, label = setups.build_bwb(puts, "put", 0.30, nearest_delta, _mid)
    # +1 100, -2 95, +1 far: 85 pays 4.00 - 3.60 - 0.40 = 0, so 80: 0.20.
    assert [(x["symbol"], x["quantity"]) for x in legs] == [("XP100", 1), ("XP95", -2), ("XP80", 1)]
    assert label == "Put broken-wing butterfly 80/95/100: credit 0.20"
    assert setups.build_bwb(puts[1:], "put", 0.30, nearest_delta, _mid)[0] is None


def test_the_wheel_put_is_struck_at_or_under_the_price_you_would_pay():
    # The delta picks 95; your price caps it. Over the price: the highest strike under it.
    legs, label = setups.build_short_put(chain(), 0.30, nearest_delta, _mid, 90)
    assert legs == [{"symbol": "XP90", "quantity": -1, "effect": "open"}]
    assert label == "Cash-secured put 90: credit 1.10, held to your 90 price"
    # A price above the delta's strike changes nothing; one under every strike finds nothing.
    assert setups.build_short_put(chain(), 0.30, nearest_delta, _mid, 100)[1] == (
        "Cash-secured put 95: credit 2.00"
    )
    legs, why = setups.build_short_put(chain(), 0.30, nearest_delta, _mid, 1)
    assert legs is None and why == "no put priced at or under your Would own price 1"


def test_the_wheel_and_the_poor_mans_covered_call():
    legs, label = setups.build_short_put(chain(), 0.30, nearest_delta, _mid)
    assert legs == [{"symbol": "XP95", "quantity": -1, "effect": "open"}]
    assert label == "Cash-secured put 95: credit 2.00"
    assert setups.build_covered_call(chain(), 0.30, None, nearest_delta, _mid)[1] == (
        "Covered call 105: credit 2.10"
    )
    # Never under what the shares cost: 107 moves it to the 110 call.
    assert setups.build_covered_call(chain(), 0.30, 107.0, nearest_delta, _mid)[1] == (
        "Covered call 110: credit 1.00"
    )
    back = [row(90, call=(0.72, 13.0)), row(95, call=(0.65, 9.5))]
    legs, label = setups.build_pmcc(chain(), back, nearest_delta, _mid)
    assert [(x["symbol"], x["quantity"]) for x in legs] == [("XC105", -1), ("XC90", 1)]
    assert label == "Poor man's covered call 90/105C: debit 10.90"
    dear = [row(90, call=(0.72, 18.0))]
    legs, why = setups.build_pmcc(chain(), dear, nearest_delta, _mid)
    assert legs is None and "not under the 15 width" in why


def test_plan_lists_what_fits_in_your_order_events_first():
    f = {
        "ivr": 80,
        "high": True,
        "cal": None,
        "play": None,
        "fade": None,
        "setup": ("lizard", "why", [], "label"),
        "tilt": None,
        "source": None,
        "strangle": True,
        "careful": False,
        "defined_only": False,
        "lots": 1,
        "own_room": 200,
    }
    assert setups.plan(f, S) == ["covered_call", "csp", "chart_setup", "straddle", "standard"]
    mine = {**S, "setup_order": ["standard", "straddle"]}  # the rest follow in default order
    assert setups.plan(f, mine) == ["standard", "straddle", "covered_call", "csp", "chart_setup"]
    # Events come first and alone; low IV puts the calendar in the strangle's place.
    assert setups.plan({**f, "play": "earnings:2026-12-01"}, S) == ["earnings_play"]
    assert setups.plan({**f, "fade": {"direction": "up"}}, S) == ["covered_call", "fade"]
    low = {**f, "high": False, "cal": "calendar", "setup": None, "ivr": 15}
    assert setups.plan(low, S) == ["covered_call", "calendar"]
    # No room under the Would own limit, or defined risk only: no cash-secured put.
    assert "csp" not in setups.plan({**f, "own_room": 0}, S)
    assert "csp" not in setups.plan({**f, "defined_only": True}, S)
    # Leaning bullish in very high IV: the big lizard, not the straddle.
    lean = {**f, "tilt": "down", "source": "band", "setup": None}
    assert setups.plan(lean, S) == ["covered_call", "csp", "big_lizard", "standard"]
    assert setups.order_of(["standard", "bogus", "standard"])[0] == "standard"
    assert len(setups.order_of(["standard"])) == len(setups.CHOICES)
