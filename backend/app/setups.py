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

- Calendar (low IV, range-bound), tastylive's: when IV rank is too low to sell premium and the
  price is going nowhere, the scanner can buy time instead. Sell the front month (the 30-45
  DTE expiration) and buy the next monthly at the strike nearest the price, puts or calls
  whichever costs less, for a debit: the front decays faster, a pop in IV lifts the back
  month you own, and it earns most with the price at the strike. Only when IV rank is at
  most calendar_max_ivr and the back month's IV is not more than calendar_max_term points
  over the front's (no paying up for the back month). Defined risk: the most it can lose is
  the debit.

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
    "calendar": "Calendar",
    "straddle": "Straddle",
    "iron_fly": "Iron fly",
    "big_lizard": "Big lizard",
    "put_bwb": "Put broken-wing butterfly",
    "call_bwb": "Call broken-wing butterfly",
    "csp": "Cash-secured put",
    "covered_call": "Covered call",
    "pmcc": "Poor man's covered call",
}
# tilt as the scanner uses it: "down" (the price fell: a bullish lean), "up" (bearish).
SETUP_TILT = {
    "lizard": "down",
    "reverse_lizard": "up",
    "put_ratio": "down",
    "call_ratio": "up",
    "calendar": None,  # at the money: neutral
    "straddle": None,
    "iron_fly": None,
    "big_lizard": "down",  # risk only below: bullish
    "put_bwb": "down",
    "call_bwb": "up",
    "csp": "down",
    "covered_call": "up",
    "pmcc": "down",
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
    "setup_calendar": True,  # at the money, the price going nowhere (tastylive's base case)
    # Very high IV: the at-the-money straddle (iron fly when defined risk), or a big lizard
    # leaning bullish, in place of the strangle.
    "setup_straddle": True,
    "setup_big_lizard": True,
    "straddle_ivr": 70,
    # Iron fly wings: tastylive's 2016 study of 10, 16 and 30 delta wings found 10 delta,
    # managed at 25%, had the best average P/L and P/L per day.
    "fly_wing_delta": 0.10,
    # Which to try first where more than one trade fits: your preference (Settings).
    "setup_order": [
        "covered_call",
        "csp",
        "chart_setup",
        "straddle",
        "big_lizard",
        "standard",
    ],  # tastylive's dynamic iron fly: wings at about 1 standard deviation
    # One side, defined risk: a broken-wing butterfly for a credit before the vertical.
    "setup_bwb": True,
    # The wheel: puts on stocks ticked Would own on the Watchlist, calls on shares held.
    "setup_csp": True,
    "setup_covered_call": True,
    "wheel_delta": 0.30,
    # Low IV leaning bullish: a poor man's covered call.
    "setup_pmcc": True,
    # IV rank at most: premium too cheap to sell, worth buying (tastylive: under about 35).
    "calendar_max_ivr": 35,
    "calendar_max_term": 2.0,  # back month's IV over the front's, at most (vol points)
}
SWITCHES = (
    "setup_straddle",
    "setup_big_lizard",
    "setup_bwb",
    "setup_csp",
    "setup_covered_call",
    "setup_pmcc",
    "setup_lizard",
    "setup_reverse_lizard",
    "setup_put_ratio",
    "setup_call_ratio",
    "setup_calendar",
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
    """(setup key, why) when IV rank is low enough to buy time and the price is going
    nowhere, else None: tastylive's calendar, at the money, earns most with the price at
    its strike. Realized against implied volatility is not asked: with IV this low it is
    often under realized, and the trade buys volatility rather than selling it."""
    if ivr > s["calendar_max_ivr"] or not s.get("setup_calendar"):
        return None
    quiet = range_bound(closes, s)
    if quiet is None:
        return None
    return "calendar", (
        f"IV rank {ivr:.0f}, too low to sell premium; range-bound: {quiet['move']:+.1%} "
        f"over {GRIND_SESSIONS} sessions, no outsized day"
    )


def back_month(exps: list[dict], front: dict) -> dict | None:
    """The calendar's long leg: the first monthly 3 to 9 weeks after the front month."""
    later = [e for e in exps if e["monthly"] and front["dte"] + 21 <= e["dte"] <= front["dte"] + 63]
    return min(later, key=lambda e: e["dte"]) if later else None


def build_calendar(
    front_rows: list[dict], back_rows: list[dict], spot: float | None, mid
) -> tuple[list | None, str]:
    """Sell the front month and buy the back month at the strike nearest the price, with
    puts or calls, whichever costs less, for a debit."""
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


# High IV, at the money; the wheel; broken wings; low-IV diagonals --------------------------


def _atm(rows: list[dict], spot: float, both: bool = True) -> dict | None:
    """The row at the strike nearest the price (with both a put and a call when both)."""
    ok = (
        [
            r
            for r in rows
            if (r.get("put") or {}).get("symbol") and (r.get("call") or {}).get("symbol")
        ]
        if both
        else rows
    )
    return min(ok, key=lambda r: abs(r["strike"] - spot)) if ok and spot else None


def _leg(r: dict, side: str, q: int) -> dict:
    return {"symbol": r[side]["symbol"], "quantity": q, "effect": "open"}


def build_straddle(rows: list[dict], spot: float | None, mid) -> tuple[list | None, str]:
    """Sell the put and the call at the strike nearest the price (tastylive in high IV: the
    most premium, managed at 25%)."""
    k = _atm(rows, spot)
    if k is None:
        return None, "no at-the-money strike with both a put and a call"
    pm, cm = mid(k["put"]), mid(k["call"])
    if pm is None or cm is None:
        return None, "no prices at the money"
    return [_leg(k, "put", -1), _leg(k, "call", -1)], (
        f"Straddle {k['strike']:g}: credit {pm + cm:.2f}"
    )


def build_iron_fly(
    rows: list[dict], spot: float | None, mid, nearest_delta, wing_delta: float = 0.10
) -> tuple[list | None, str]:
    """An iron fly: the at-the-money straddle with its wings bought at the strikes nearest
    wing_delta, so the loss is capped (defined risk). Choosing the wings by delta follows the
    skew (tastylive's dynamic iron fly); 10 delta did best in their study of 10, 16 and 30."""
    legs, label = build_straddle(rows, spot, mid)
    if legs is None:
        return None, label
    k = _atm(rows, spot)
    credit = mid(k["put"]) + mid(k["call"])
    lp = nearest_delta([r for r in rows if r["strike"] < k["strike"]], "put", wing_delta)
    lc = nearest_delta([r for r in rows if r["strike"] > k["strike"]], "call", wing_delta)
    if not lp or not lc:
        return None, f"no wings near {wing_delta:.2f} delta"
    prices = [mid(lp["put"]), mid(lc["call"])]
    if any(p is None for p in prices):
        return None, "no prices for the iron fly's wings"
    net = credit - sum(prices)
    if net <= 0:
        return None, "the iron fly would not be a credit"
    return [_leg(lp, "put", 1), *legs, _leg(lc, "call", 1)], (
        f"Iron fly {lp['strike']:g}/{k['strike']:g}/{lc['strike']:g}: credit {net:.2f}"
    )


def build_big_lizard(rows: list[dict], spot: float | None, mid) -> tuple[list | None, str]:
    """tastylive's big lizard: the at-the-money straddle plus the furthest call that still
    leaves a credit over the call spread's width, so the upside has no risk."""
    k = _atm(rows, spot)
    if k is None:
        return None, "no at-the-money strike with both a put and a call"
    pm, cm = mid(k["put"]), mid(k["call"])
    if pm is None or cm is None:
        return None, "no prices at the money"
    best = None
    for r in rows:
        if r["strike"] <= k["strike"] or not (r.get("call") or {}).get("symbol"):
            continue
        lm = mid(r["call"])
        if lm is None:
            continue
        credit, width = pm + cm - lm, r["strike"] - k["strike"]
        if credit > width and (best is None or r["strike"] > best[0]["strike"]):
            best = (r, credit)
    if best is None:
        return None, "no call leaves a credit over the call spread's width"
    r, credit = best
    return [_leg(k, "put", -1), _leg(k, "call", -1), _leg(r, "call", 1)], (
        f"Big lizard {k['strike']:g}/{r['strike']:g}C: credit {credit:.2f}"
    )


def build_bwb(
    rows: list[dict], side: str, delta: float, nearest_delta, mid
) -> tuple[list | None, str]:
    """A broken-wing butterfly for a credit (tastylive), no risk on the side it leans to:
    two short at the delta, the near wing one strike closer to the money, the far wing the
    narrowest wider width that still pays a credit (the least risk on the far side)."""
    pc = "put" if side == "put" else "call"
    short = nearest_delta(rows, pc, delta)
    if not short:
        return None, f"no {pc} near {delta:.2f} delta"
    k = short["strike"]
    sign = 1 if pc == "put" else -1  # the near wing is above a put's short, below a call's
    ok = sorted(r["strike"] for r in rows if (r.get(pc) or {}).get("symbol"))
    near = [x for x in ok if (x - k) * sign > 0]
    if not near:
        return None, "no near wing"
    n = min(near, key=lambda x: abs(x - k))
    w = abs(n - k)
    by = {r["strike"]: r for r in rows}
    sm, nm = mid(short[pc]), mid(by[n][pc])
    if sm is None or nm is None:
        return None, "no prices for the butterfly"
    for f in sorted((x for x in ok if (k - x) * sign > w), key=lambda x: abs(x - k)):
        fm = mid(by[f][pc])
        if fm is None:
            continue
        credit = 2 * sm - nm - fm
        if credit > 0:
            name = "Put" if pc == "put" else "Call"
            lo, hi = sorted((n, f))
            return [_leg(by[n], pc, 1), _leg(short, pc, -2), _leg(by[f], pc, 1)], (
                f"{name} broken-wing butterfly {lo:g}/{k:g}/{hi:g}: credit {credit:.2f}"
            )
    return None, "no broken wing pays a credit"


def build_short_put(
    rows: list[dict], delta: float, nearest_delta, mid, max_strike: float | None = None
) -> tuple[list | None, str]:
    """A cash-secured put at the delta (the wheel's first half), never struck above the price
    you would pay for the shares (max_strike, set on the Watchlist): over it, the highest
    strike at or under it that has a price."""
    r = nearest_delta(rows, "put", delta)
    capped = False
    if r and max_strike is not None and r["strike"] > max_strike:
        under = [
            x
            for x in rows
            if (x.get("put") or {}).get("symbol")
            and x["strike"] <= max_strike
            and (mid(x["put"]) or 0) > 0
        ]
        if not under:
            return None, f"no put priced at or under your Would own price {max_strike:g}"
        r, capped = max(under, key=lambda x: x["strike"]), True
    if not r or mid(r["put"]) is None:
        return None, f"no put near {delta:.2f} delta"
    note = f", held to your {max_strike:g} price" if capped else ""
    credit = f"{mid(r['put']):.2f}"
    return [_leg(r, "put", -1)], f"Cash-secured put {r['strike']:g}: credit {credit}{note}"


def build_covered_call(
    rows: list[dict], delta: float, basis: float | None, nearest_delta, mid
) -> tuple[list | None, str]:
    """A call against 100 shares at the delta, and never under what the shares cost (so an
    assignment does not lock in a loss on them)."""
    r = nearest_delta(rows, "call", delta)
    if not r:
        return None, f"no call near {delta:.2f} delta"
    if basis is not None and r["strike"] < basis:
        above = [x for x in rows if (x.get("call") or {}).get("symbol") and x["strike"] >= basis]
        if not above:
            return None, f"no call at or over the shares' cost {basis:.2f}"
        r = min(above, key=lambda x: x["strike"])
    m = mid(r["call"])
    if m is None or m <= 0:
        return None, f"no bid for the {r['strike']:g} call"
    return [_leg(r, "call", -1)], f"Covered call {r['strike']:g}: credit {m:.2f}"


def build_pmcc(
    front_rows: list[dict], back_rows: list[dict], nearest_delta, mid
) -> tuple[list | None, str]:
    """A poor man's covered call (tastylive's study): buy a 70-delta call in the back month
    and sell a 30-delta call in the front, for a debit under the strikes' width (so the
    trade can still make money if the stock runs through the short strike)."""
    lg = nearest_delta(back_rows, "call", 0.70)
    sh = nearest_delta(front_rows, "call", 0.30)
    if not lg or not sh:
        return None, "no calls near 70 and 30 delta"
    if sh["strike"] <= lg["strike"]:
        return None, "the short call is not above the long"
    lm, sm = mid(lg["call"]), mid(sh["call"])
    if lm is None or sm is None:
        return None, "no prices for the diagonal"
    debit, width = lm - sm, sh["strike"] - lg["strike"]
    if debit >= width:
        return None, f"debit {debit:.2f} is not under the {width:g} width between the strikes"
    return [_leg(sh, "call", -1), _leg(lg, "call", 1)], (
        f"Poor man's covered call {lg['strike']:g}/{sh['strike']:g}C: debit {debit:.2f}"
    )


# Plain language: why the scanner proposes a trade --------------------------------------------

# What each trade does and how it makes or loses money, in everyday words. {sym} is the
# stock, {exp} the expiration (the front month for calendars and diagonals).
WHAT = {
    "Strangle": "It sells a put below the price and a call above it. It makes money if {sym} "
    "stays between the two strikes until {exp}, and loses if the stock moves well past either.",
    "Iron condor": "It sells a put below the price and a call above it, and buys cheaper ones "
    "further out so the loss is capped. It makes money if {sym} stays between the short "
    "strikes until {exp}.",
    "Straddle": "It sells a put and a call at the current price, which collects the most "
    "premium. It makes money if {sym} stays near that price, and loses if the stock moves "
    "more than the credit either way.",
    "Iron fly": "It sells a put and a call at the current price and buys cheaper ones at its "
    "breakevens, so the loss is capped. It makes money if {sym} stays near that price.",
    "Big lizard": "It sells a put and a call at the current price and buys a call above. The "
    "credit is more than the call spread is wide, so there is no risk if {sym} rises; the "
    "risk is a big drop.",
    "Jade lizard": "It sells a put below the price and a call spread above it, for more than "
    "the call spread is wide, so there is no risk if {sym} rises; the risk is a big drop.",
    "Reverse jade lizard": "It sells a call above the price and a put spread below it, for "
    "more than the put spread is wide, so there is no risk if {sym} falls; the risk is a big "
    "rise.",
    "Put front ratio": "It buys one put and sells two further down, for a credit. There is no "
    "risk if {sym} rises, it makes the most near the lower strike, and it loses if the stock "
    "falls far below it.",
    "Call front ratio": "It buys one call and sells two further up, for a credit. There is no "
    "risk if {sym} falls, it makes the most near the upper strike, and it loses if the stock "
    "rises far above it.",
    "Short put": "It sells a put below the price. It makes money if {sym} stays above the "
    "strike until {exp}; below it, you could be assigned the shares.",
    "Short call": "It sells a call above the price. It makes money if {sym} stays below the "
    "strike until {exp}, and loses if the stock rises well past it.",
    "Put spread": "It sells a put below the price and buys a cheaper one under it, so the "
    "loss is capped. It makes money if {sym} stays above the short strike until {exp}.",
    "Call spread": "It sells a call above the price and buys a cheaper one over it, so the "
    "loss is capped. It makes money if {sym} stays below the short strike until {exp}.",
    "Calendar": "It sells this month's option and buys next month's at the same strike, near "
    "the price, for a debit. It makes the most if {sym} sits near the strike when this "
    "month's option expires ({exp}); the most it can lose is the debit.",
    "Cash-secured put": "It sells a put below the price on a stock you said you would own. You "
    "keep the premium if {sym} stays above the strike; if it falls below, you buy 100 shares "
    "per contract at the strike with cash (never margin).",
    "Covered call": "It sells a call above the price against shares you already hold. You "
    "keep the premium; if {sym} rises past the strike, your shares may be sold at the strike, "
    "which is at or above what they cost.",
    "Put broken-wing butterfly": "It is a put butterfly opened for a credit: there is no risk "
    "if {sym} rises, it makes the most near the middle strike, and the loss is capped if it "
    "falls far.",
    "Call broken-wing butterfly": "It is a call butterfly opened for a credit: there is no "
    "risk if {sym} falls, it makes the most near the middle strike, and the loss is capped if "
    "it rises far.",
    "Poor man's covered call": "It buys a longer-dated call deep in the money as a stand-in "
    "for 100 shares, for much less than the shares cost, and sells a call above the price "
    "against it. It makes money if {sym} drifts up toward the short strike; the most it can "
    "lose is the debit.",
}


def explain(c: dict, target: float | None = None) -> str:
    """Why the scanner proposes this trade, in plain words: the reason now, what the trade
    does, any lean, and when it is closed. c: a scanner find."""
    sym, ivr, name = c["symbol"], c.get("ivr") or 0, c.get("strategy") or ""
    exp = c.get("expiration") or ""
    parts = []
    if name == "Covered call":
        parts.append(
            f"You hold {c.get('shares_free', 100):g} shares of {sym} with no call against them, "
            "so selling a call earns income on them."
        )
    elif name in ("Calendar", "Poor man's covered call"):
        parts.append(
            f"{sym}'s options are cheap right now (IV rank {ivr:.0f} of 100): too cheap to "
            "sell, so this buys time instead."
        )
    else:
        level = "very expensive" if ivr >= 70 else "expensive"
        parts.append(
            f"{sym}'s options are {level} right now (IV rank {ivr:.0f}, where 0 is the past "
            "year's lowest implied volatility and 100 its highest), so selling them pays well."
        )
    if c.get("play"):
        parts.append(
            "Earnings play: options are dearest just before the report, and this closes after "
            "it, when they deflate."
        )
    if c.get("fade"):
        f = c["fade"]
        parts.append(
            f"{sym} moved {abs(f['move']):.1%} {'down' if f['move'] < 0 else 'up'} after its "
            "report, more than usual; this sells against the move."
        )
    what = WHAT.get(name)
    if what:
        parts.append(what.format(sym=sym, exp=exp))
    tilt, source = c.get("tilt"), c.get("lean_source")
    if tilt and source not in ("covered", "calendar"):
        lean = "bullish" if tilt == "down" else "bearish"
        if source in ("band", "bias"):
            parts.append(f"It leans {lean} to bring your portfolio's delta where you want it.")
        elif source == "extreme":
            parts.append(f"It leans {lean}, against a sharp move, without betting on the turn.")
        elif source == "would_own":
            parts.append(
                "You set Would own for it on the Watchlist, and your cash covers it"
                + (", at a strike no higher than the price you set" if c.get("own_price") else "")
                + "."
            )
    if name == "Poor man's covered call":
        parts.append("It leans bullish to bring your portfolio's delta where you want it.")
    if c.get("caution"):
        parts.append("Smaller and defined risk because: " + "; ".join(c["caution"]) + ".")
    if target:
        basis = "the debit" if name == "Calendar" else "the most it can make"
        parts.append(f"Automanage closes it at {target:.0%} of {basis}.")
    return " ".join(parts)


# Planning: which trades fit one underlying, in the order to try them ------------------------

# Where more than one trade fits, which to try first is a preference, not a tastylive rule:
# yours, set in Settings. "standard" is the strangle or iron condor (leaning as the book or a
# price extreme says) in high IV, or the calendar or poor man's covered call in low IV.
CHOICES = {
    "covered_call": "Covered call on shares you hold",
    "csp": "Cash-secured put on a Would own stock",
    "chart_setup": "Chart setup (jade lizard, front ratio)",
    "straddle": "Straddle or iron fly (very high IV)",
    "big_lizard": "Big lizard (very high IV, leaning bullish)",
    "standard": "Strangle or iron condor",
}
DEFAULT_ORDER = ["covered_call", "csp", "chart_setup", "straddle", "big_lizard", "standard"]


def order_of(saved) -> list[str]:
    """A saved order made whole: known choices once each, any missing in their default
    place at the end."""
    out = [k for k in dict.fromkeys(saved or []) if k in CHOICES]
    return out + [k for k in DEFAULT_ORDER if k not in out]


def plan(f: dict, s: dict) -> list[str]:
    """The trades that fit one underlying, in the order to try them (the first that builds
    and passes the checks is proposed). f: the facts gathered once for it.

    Events come first and alone, as tastylive's mechanics: an earnings play, a post-earnings
    fade. The rest follow your order. In low IV the standard trade is the calendar (range-
    bound) or the poor man's covered call (leaning bullish); nothing that sells premium."""
    if f.get("play"):
        return ["earnings_play"]
    high, fade, ivr = f["high"], f.get("fade"), f["ivr"]
    very = high and not fade and ivr >= s["straddle_ivr"]
    out = []
    for k in order_of(s.get("setup_order")):
        if k == "covered_call":
            ok = s.get("setup_covered_call") and f.get("lots", 0) >= 1
        elif k == "csp":
            ok = (
                s.get("setup_csp")
                and high
                and not fade
                and f.get("own_room", 0) >= 100
                and not (f.get("careful") or f.get("defined_only"))
            )
        elif k == "chart_setup":
            ok = high and not fade and f.get("setup") is not None
        elif k == "straddle":
            ok = s.get("setup_straddle") and very and f.get("tilt") is None
        elif k == "big_lizard":
            ok = (
                s.get("setup_big_lizard")
                and very
                and f.get("tilt") == "down"
                and f.get("source") in ("band", "bias")
                and f.get("strangle")
            )
        else:  # standard
            if fade and high:
                k, ok = "fade", True
            elif high:
                ok = True
            else:
                k, ok = f.get("cal"), f.get("cal") is not None
        if ok:
            out.append(k)
    return out
