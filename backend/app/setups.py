"""Scanner setups: the trade that fits the price action and the skew, tastylive style.

The scanner opens a strangle or an iron condor by default. When the picture fits one of
these, it opens that instead (each has its own switch in the scanner's settings):

- Jade lizard (bullish): the price near its lows (a price extreme, down), IV rank high, and
  calls priced rich against puts (flat or call skew), so a short put plus a short call
  spread takes in more than the spread is wide: no risk to the upside.
- Reverse jade lizard (bearish): the price near its highs (extreme, up), puts dear (steep put
  skew); a short call plus a short put spread for more than the spread's width: no risk to
  the downside.
- Put front ratio (1x2): the price grinding slowly lower, put skew steep; one long put and
  two further out of the money, for a credit: no risk to the upside, and the most is made at
  the short strike, where a slow grind carries it.
- Call front ratio (1x2): the price grinding slowly higher; the same with calls, for a credit:
  no risk to the downside.

- Put calendar / call calendar (low IV): when IV rank is too low to sell premium, the scanner
  can buy time instead. Sell the front month (the 30-45 DTE expiration) and buy the next
  monthly at the same strike, for a debit: the front decays faster, and a pop in IV lifts the
  back month you own. A put calendar when the price is grinding lower, a call calendar when
  it is grinding higher, the strike at calendar_delta in the direction of the move. Only
  when IV rank is at most calendar_max_ivr and the back month's IV is not more than
  calendar_max_term points over the front's (no paying up for the back month). Defined risk:
  the most it can lose is the debit.

A grind: over the last 20 sessions the price moved at least grind_move one way, no single day
was over grind_max_day times the average day's move (no shocks), and realized volatility is
under implied (the market is calm about it).

Every setup is undefined risk on one side, so it needs what a strangle needs (IV rank at
least undefined_ivr and no reason for defined risk only). A setup that cannot be built for its
credit condition falls back to the usual trade, with the reason in the scan's notes.
"""

import math

SETUP_NAMES = {
    "lizard": "Jade lizard",
    "reverse_lizard": "Reverse jade lizard",
    "put_ratio": "Put front ratio",
    "call_ratio": "Call front ratio",
    "put_calendar": "Put calendar",
    "call_calendar": "Call calendar",
    "calendar": "Calendar",
}
# tilt as the scanner uses it: "down" (the price fell: a bullish lean), "up" (bearish).
SETUP_TILT = {
    "lizard": "down",
    "reverse_lizard": "up",
    "put_ratio": "down",
    "call_ratio": "up",
    # A calendar is a view on where the price goes: a put calendar bearish, a call bullish.
    "put_calendar": "up",
    "call_calendar": "down",
    "calendar": None,  # at the money: neutral
}

SETUP_DEFAULTS = {
    "setup_lizard": True,
    "setup_reverse_lizard": True,
    "setup_put_ratio": True,
    "setup_call_ratio": True,
    "lizard_delta": 0.30,  # the short put (jade lizard) or short call (reverse) and the
    # short strike of the spread
    "lizard_max_skew": 2.0,  # put less call IV at 25 delta, at most: calls rich enough
    "ratio_long_delta": 0.30,
    "ratio_short_delta": 0.18,
    "grind_move": 0.03,  # 20-session move, at least
    "grind_max_day": 2.5,  # no day over this many times the average day
    "setup_put_calendar": True,
    "setup_call_calendar": True,
    "setup_calendar": True,  # at the money, the price going nowhere (tastylive's base case)
    # IV rank at most: premium too cheap to sell, worth buying (tastylive: under about 35).
    "calendar_max_ivr": 35,
    "calendar_delta": 0.40,  # the strike, on the front month, in the direction of the move
    "calendar_max_term": 2.0,  # back month's IV over the front's, at most (vol points)
}
SWITCHES = (
    "setup_lizard",
    "setup_reverse_lizard",
    "setup_put_ratio",
    "setup_call_ratio",
    "setup_put_calendar",
    "setup_calendar",
    "setup_call_calendar",
)
GRIND_SESSIONS = 20


def grind(closes: list, iv30: float | None, hv: float | None, s: dict) -> dict | None:
    """A slow, steady move over the last 20 sessions: {direction, move, biggest_day} or None.
    closes: (date, close) pairs, oldest first."""
    values = [c for _, c in closes if c and c > 0][-(GRIND_SESSIONS + 1) :]
    if len(values) < GRIND_SESSIONS + 1:
        return None
    move = values[-1] / values[0] - 1
    if abs(move) < s["grind_move"]:
        return None
    rets = [math.log(b / a) for a, b in zip(values, values[1:], strict=False)]
    avg = sum(abs(r) for r in rets) / len(rets)
    biggest = max(abs(r) for r in rets)
    if avg <= 0 or biggest > s["grind_max_day"] * avg:
        return None
    if iv30 is not None and hv is not None and hv >= iv30:
        return None
    return {
        "direction": "up" if move > 0 else "down",
        "move": round(move, 4),
        "biggest_day": round(biggest / avg, 2),
    }


def classify(
    ext: dict | None, gr: dict | None, sk: float | None, s: dict
) -> tuple[str, str] | None:
    """(setup key, why) for the first setup that fits and is switched on, else None. A price
    extreme comes first (a lizard against the move), then a grind (a ratio with it)."""
    direction = (ext or {}).get("direction")
    reasons = "; ".join((ext or {}).get("reasons") or [])
    if direction == "down" and s.get("setup_lizard") and sk is not None:
        if sk <= s["lizard_max_skew"]:
            return "lizard", (
                f"near its lows ({reasons}), calls rich: put skew {sk:+.1f} at 25Δ"
                if reasons
                else f"near its lows, calls rich: put skew {sk:+.1f} at 25Δ"
            )
    if direction == "up" and s.get("setup_reverse_lizard") and sk is not None:
        if sk >= s["steep_skew"]:
            return "reverse_lizard", (
                f"near its highs ({reasons}), puts dear: put skew {sk:+.1f} at 25Δ"
                if reasons
                else f"near its highs, puts dear: put skew {sk:+.1f} at 25Δ"
            )
    if gr and not direction:
        steady = (
            f"grinding {'higher' if gr['direction'] == 'up' else 'lower'}: "
            f"{gr['move']:+.1%} over {GRIND_SESSIONS} sessions, no day over "
            f"{gr['biggest_day']:g}× the average"
        )
        if gr["direction"] == "down" and s.get("setup_put_ratio"):
            if sk is None or sk >= s["steep_skew"]:
                return "put_ratio", steady + (f", put skew {sk:+.1f}" if sk is not None else "")
        if gr["direction"] == "up" and s.get("setup_call_ratio"):
            return "call_ratio", steady
    return None


def build(key: str, rows: list[dict], s: dict, nearest_delta, mid) -> tuple[list | None, str]:
    """Legs for one unit of the setup, or None and why it cannot be built for its credit
    condition. nearest_delta and mid are the scanner's own helpers."""
    if key in ("lizard", "reverse_lizard"):
        d = s["lizard_delta"]
        sp = nearest_delta(rows, "put", d)
        sc = nearest_delta(rows, "call", d)
        if not sp or not sc or sp["strike"] >= sc["strike"]:
            return None, "no strikes near the target delta"
        if key == "lizard":
            wings = sorted(
                (
                    r
                    for r in rows
                    if r["strike"] > sc["strike"] and (r.get("call") or {}).get("symbol")
                ),
                key=lambda r: r["strike"],
            )
            naked, short, side = sp["put"], sc["call"], "call"
        else:
            wings = sorted(
                (
                    r
                    for r in rows
                    if r["strike"] < sp["strike"] and (r.get("put") or {}).get("symbol")
                ),
                key=lambda r: -r["strike"],
            )
            naked, short, side = sc["call"], sp["put"], "put"
        base = [mid(naked), mid(short)]
        if any(p is None for p in base):
            return None, "no prices for the short strikes"
        short_strike = sc["strike"] if key == "lizard" else sp["strike"]
        best = None
        # The widest wing that still leaves the credit above the width: the most protection
        # for no risk on that side. Narrow first, keep the last that fits.
        for w in wings:
            lp = mid(w[side])
            if lp is None:
                continue
            width = abs(w["strike"] - short_strike)
            credit = base[0] + base[1] - lp
            if credit > width:
                best = (w, width, credit)
        if best is None:
            w = wings[0] if wings else None
            if w is None or mid(w[side]) is None:
                return None, "no wing to buy"
            width = abs(w["strike"] - short_strike)
            credit = base[0] + base[1] - mid(w[side])
            return None, (
                f"{SETUP_NAMES[key]}: credit {credit:.2f} is under the {width:g} spread's width, "
                f"so it would carry {'upside' if key == 'lizard' else 'downside'} risk"
            )
        w, width, credit = best
        if key == "lizard":
            legs = [
                {"symbol": sp["put"]["symbol"], "quantity": -1, "effect": "open"},
                {"symbol": sc["call"]["symbol"], "quantity": -1, "effect": "open"},
                {"symbol": w["call"]["symbol"], "quantity": 1, "effect": "open"},
            ]
            label = f"Jade lizard {sp['strike']:g}P / {sc['strike']:g}-{w['strike']:g}C"
        else:
            legs = [
                {"symbol": w["put"]["symbol"], "quantity": 1, "effect": "open"},
                {"symbol": sp["put"]["symbol"], "quantity": -1, "effect": "open"},
                {"symbol": sc["call"]["symbol"], "quantity": -1, "effect": "open"},
            ]
            label = f"Reverse jade lizard {w['strike']:g}-{sp['strike']:g}P / {sc['strike']:g}C"
        risk = "upside" if key == "lizard" else "downside"
        return legs, f"{label}: credit {credit:.2f} > {width:g} width, no {risk} risk"
    side = "put" if key == "put_ratio" else "call"
    lg = nearest_delta(rows, side, s["ratio_long_delta"])
    sh = nearest_delta(rows, side, s["ratio_short_delta"])
    if not lg or not sh:
        return None, "no strikes near the target delta"
    further = sh["strike"] < lg["strike"] if side == "put" else sh["strike"] > lg["strike"]
    if not further:
        return None, "the short strike is not further out than the long"
    pl, ps = mid(lg[side]), mid(sh[side])
    if pl is None or ps is None:
        return None, "no prices for the ratio's strikes"
    credit = 2 * ps - pl
    letter = "P" if side == "put" else "C"
    if credit <= 0:
        return None, (
            f"{SETUP_NAMES[key]}: {lg['strike']:g}/{sh['strike']:g}{letter} 1x2 is a "
            f"{-credit:.2f} debit, not a credit"
        )
    legs = [
        {"symbol": lg[side]["symbol"], "quantity": 1, "effect": "open"},
        {"symbol": sh[side]["symbol"], "quantity": -2, "effect": "open"},
    ]
    risk = "upside" if side == "put" else "downside"
    return legs, (
        f"{SETUP_NAMES[key]} {lg['strike']:g}/{sh['strike']:g}{letter} 1x2: "
        f"credit {credit:.2f}, no {risk} risk"
    )


def range_bound(closes: list, s: dict) -> dict | None:
    """The price going nowhere over the last 20 sessions: under the grind's move, and no day
    over the grind's biggest day. {move} or None (too few closes, or not quiet)."""
    values = [c for _, c in closes if c and c > 0][-(GRIND_SESSIONS + 1) :]
    if len(values) < GRIND_SESSIONS + 1:
        return None
    move = values[-1] / values[0] - 1
    rets = [math.log(b / a) for a, b in zip(values, values[1:], strict=False)]
    avg = sum(abs(r) for r in rets) / len(rets)
    if abs(move) >= s["grind_move"] or avg <= 0:
        return None
    if max(abs(r) for r in rets) > s["grind_max_day"] * avg:
        return None
    return {"move": round(move, 4)}


def calendar_signal(ivr: float, closes: list, s: dict) -> tuple[str, str] | None:
    """(setup key, why) when IV rank is low enough to buy time, else None. tastylive's base
    case is at the money with the price going nowhere (a calendar earns most with the price
    at its strike); grinding one way, out of the money in the direction of the move. Realized
    against implied volatility is not asked: with IV this low it is often under realized,
    and the trade buys volatility rather than selling it."""
    if ivr > s["calendar_max_ivr"]:
        return None
    gr = grind(closes, None, None, s)
    if gr is None:
        quiet = range_bound(closes, s)
        if quiet is None or not s.get("setup_calendar"):
            return None
        return "calendar", (
            f"IV rank {ivr:.0f}, too low to sell premium; range-bound: {quiet['move']:+.1%} "
            f"over {GRIND_SESSIONS} sessions, no outsized day"
        )
    key = "put_calendar" if gr["direction"] == "down" else "call_calendar"
    if not s.get(f"setup_{key}"):
        return None
    return key, (
        f"IV rank {ivr:.0f}, too low to sell premium; grinding "
        f"{'lower' if gr['direction'] == 'down' else 'higher'}: {gr['move']:+.1%} over "
        f"{GRIND_SESSIONS} sessions"
    )


def back_month(exps: list[dict], front: dict) -> dict | None:
    """The calendar's long leg: the first monthly 3 to 9 weeks after the front month."""
    later = [e for e in exps if e["monthly"] and front["dte"] + 21 <= e["dte"] <= front["dte"] + 63]
    return min(later, key=lambda e: e["dte"]) if later else None


def build_calendar(
    key: str,
    front_rows: list[dict],
    back_rows: list[dict],
    s: dict,
    nearest_delta,
    mid,
    spot: float | None = None,
) -> tuple[list | None, str]:
    """Sell the front month and buy the back month at one strike, for a debit. The neutral
    calendar: the strike nearest the price, with puts or calls, whichever costs less."""
    if key == "calendar":
        if spot is None:
            return None, "no price for the at-the-money strike"
        backs = {r["strike"]: r for r in back_rows}
        both = [r for r in front_rows if r["strike"] in backs]
        if not both:
            return None, "no strike listed in both months"
        fr = min(both, key=lambda r: abs(r["strike"] - spot))
        br = backs[fr["strike"]]
        best = None
        for side in ("put", "call"):
            if not ((fr.get(side) or {}).get("symbol") and (br.get(side) or {}).get("symbol")):
                continue
            pf, pb = mid(fr[side]), mid(br[side])
            if pf is None or pb is None or pb - pf <= 0:
                continue
            if best is None or pb - pf < best[1]:
                best = (side, pb - pf)
        if best is None:
            return None, f"Calendar at {fr['strike']:g}: no debit priced in either side"
        side, debit = best
        letter = "P" if side == "put" else "C"
        legs = [
            {"symbol": fr[side]["symbol"], "quantity": -1, "effect": "open"},
            {"symbol": br[side]["symbol"], "quantity": 1, "effect": "open"},
        ]
        return legs, f"Calendar {fr['strike']:g}{letter}: debit {debit:.2f}, the most it can lose"
    side = "put" if key == "put_calendar" else "call"
    fr = nearest_delta(front_rows, side, s["calendar_delta"])
    if not fr:
        return None, "no front-month strike near the target delta"
    br = next(
        (r for r in back_rows if r["strike"] == fr["strike"] and (r.get(side) or {}).get("symbol")),
        None,
    )
    if br is None:
        return None, f"no back-month {fr['strike']:g} {side}"
    pf, pb = mid(fr[side]), mid(br[side])
    if pf is None or pb is None:
        return None, "no prices for the calendar's strikes"
    debit = pb - pf
    if debit <= 0:
        return None, f"{SETUP_NAMES[key]} at {fr['strike']:g} would not be a debit"
    letter = "P" if side == "put" else "C"
    legs = [
        {"symbol": fr[side]["symbol"], "quantity": -1, "effect": "open"},
        {"symbol": br[side]["symbol"], "quantity": 1, "effect": "open"},
    ]
    return legs, (
        f"{SETUP_NAMES[key]} {fr['strike']:g}{letter}: debit {debit:.2f}, the most it can lose"
    )
