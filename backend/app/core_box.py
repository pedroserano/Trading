"""Short SPX box spreads as Core's financing under portfolio margin (CORE-PLAN sections 5.5, 8).

A short box (sell the K1 call and buy the K2 call, sell the K2 put and buy the K1 put, with
K1 below K2) takes in cash now and owes its face value,
(K2 - K1) x 100 a contract, at expiration. It is a fixed-rate loan, whose rate is read from the
price: (face / credit) ** (365 / days) - 1. European and cash-settled, so no early assignment.

Portfolio margin only, and only once the buying power a box takes has been measured on the
account (the plan's phase 0) and the settings say so; the allocator keeps boxes off otherwise.
This module prices, sizes, ladders, and plans rolls and repayment. It places nothing: every
order is a tap on the Core Stocks page. What it cannot know, and says so: what Schwab's
margin system
will charge, which the measured requirement stands in for.
"""

from __future__ import annotations

import math
from datetime import date

TARGET_DTE = (270, 400)  # a new box matures about a year out
ROLL_WINDOW = (30, 45)  # days before expiry: open the new box
LADDER_CHECKS = (90, 60, 30)  # days before expiry: is a roll feasible, flagged early
MAX_SHARE_PER_MATURITY = 1 / 3  # of total box debt in one maturity
MAX_RATE_OVER_TREASURY = 0.005  # refuse a box costing more than the Treasury plus this
PM_MINIMUM = 100_000.0  # Schwab: below it, closing trades only


def rate(credit: float, face: float, days: int) -> float | None:
    """The annual rate a box's price implies. credit and face in the same units."""
    if credit <= 0 or face <= credit or days <= 0:
        return None
    return (face / credit) ** (365 / days) - 1


def pick_expiration(exps: list[dict], taken: list[str] | None = None) -> dict | None:
    """The expiration nearest a year out within range, preferring one not already holding a
    box (so maturities ladder); the same one only when no other fits."""
    ok = [e for e in exps if TARGET_DTE[0] <= e["dte"] <= TARGET_DTE[1]]
    if not ok:
        return None
    ok.sort(key=lambda e: abs(e["dte"] - 365))
    return next((e for e in ok if e["date"] not in (taken or [])), ok[0])


def _bid(c: dict | None) -> float | None:
    return None if not c else c.get("bid")


def _ask(c: dict | None) -> float | None:
    return None if not c else c.get("ask")


def _mid(c: dict | None) -> float | None:
    if not c:
        return None
    if c.get("mark") is not None:
        return c["mark"]
    if c.get("bid") is not None and c.get("ask") is not None:
        return (c["bid"] + c["ask"]) / 2
    return None


def price_box(rows: list[dict], k1: float, k2: float) -> dict | None:
    """Prices a short box on strikes k1 < k2 from a chain's rows: the credit per share at the
    natural price (selling at the bid, buying at the ask) and at the mid. None when a leg has no
    quote. Legs: sell the k1 call, buy the k2 call, sell the k2 put, buy the k1 put."""
    by = {r["strike"]: r for r in rows}
    a, b = by.get(k1), by.get(k2)
    if not a or not b:
        return None
    c1, c2, p1, p2 = a.get("call"), b.get("call"), a.get("put"), b.get("put")
    if not all(x and x.get("symbol") for x in (c1, c2, p1, p2)):
        return None
    mids = [_mid(x) for x in (c1, c2, p2, p1)]
    if any(m is None for m in mids):
        return None
    natural = None
    if None not in (_bid(c1), _ask(c2), _bid(p2), _ask(p1)):
        natural = _bid(c1) - _ask(c2) + _bid(p2) - _ask(p1)
    mid = mids[0] - mids[1] + mids[2] - mids[3]
    return {
        "k1": k1,
        "k2": k2,
        "legs": [
            {"symbol": c1["symbol"], "quantity": -1, "put_call": "C", "strike": k1},
            {"symbol": c2["symbol"], "quantity": 1, "put_call": "C", "strike": k2},
            {"symbol": p2["symbol"], "quantity": -1, "put_call": "P", "strike": k2},
            {"symbol": p1["symbol"], "quantity": 1, "put_call": "P", "strike": k1},
        ],
        "credit_natural": None if natural is None else round(natural, 4),
        "credit_mid": round(mid, 4),
    }


def pick_strikes(rows: list[dict], spot: float, width: float) -> tuple[float, float] | None:
    """Strikes k1 < k2 = k1 + width, both listed, k1 the first at or under the spot (a box's
    value does not depend on the spot, so near the money keeps the quotes tight)."""
    strikes = sorted(r["strike"] for r in rows)
    have = set(strikes)
    for k in sorted((k for k in strikes if k <= spot), reverse=True):
        if k + width in have:
            return k, k + width
    return None


def size(financing: float, credit_per_box: float, face_per_box: float, held_pv: float) -> int:
    """Boxes to bring the borrowed present value up to `financing`: what is wanted less what
    existing boxes already supply (held_pv), over one box's credit."""
    want = max(financing - held_pv, 0.0)
    if credit_per_box <= 0 or face_per_box <= 0:
        return 0
    return math.floor(want / credit_per_box)


def ladder_ok(maturities: dict[str, float], new_date: str, new_face: float) -> bool:
    """Whether adding `new_face` at `new_date` keeps every maturity at or under a third of the
    total debt. With only one maturity in all, the first box is always fine."""
    total = sum(maturities.values()) + new_face
    if total <= 0 or not maturities:
        return True
    at = maturities.get(new_date, 0.0) + new_face
    return at <= total * MAX_SHARE_PER_MATURITY + 1e-9 or len(maturities) < 2


def held_boxes(snap: dict, today: date) -> list[dict]:
    """Short boxes in the portfolio snapshot: symbol, expiration, days, face, credit taken,
    contracts, and the cost to close now (the mark)."""
    out = []
    for u in snap.get("underlyings", []):
        for st in u.get("strategies", []):
            if st.get("name") != "Short box":
                continue
            n = st["numbers"]
            if not n.get("box_face") or not n.get("expiration"):
                continue
            exp = date.fromisoformat(n["expiration"])
            out.append(
                {
                    "symbol": u["symbol"],
                    "expiration": n["expiration"],
                    "dte": (exp - today).days,
                    "contracts": n["contracts"],
                    "face": float(n["box_face"]),
                    "credit": float(n["open_value"]),
                    "mark": n.get("value"),
                }
            )
    return sorted(out, key=lambda b: b["expiration"])


def maturities(boxes: list[dict]) -> dict[str, float]:
    out: dict[str, float] = {}
    for b in boxes:
        out[b["expiration"]] = out.get(b["expiration"], 0.0) + b["face"]
    return out


def roll_plan(
    boxes: list[dict], reserve_value: float, cash: float, nlv: float, restricted: bool = False
) -> list[dict]:
    """One line per held box: where it stands against the roll window, whether a roll fits,
    and how the face would be repaid. The face is repaid from the Reserve (the fund and cash
    held back for it) first, never by selling stock; a roll opens a new box 30 to 45 days out,
    which a restricted account (net liq under the portfolio margin minimum) cannot do."""
    lines = []
    left = reserve_value + max(cash, 0.0)
    for b in sorted(boxes, key=lambda b: b["dte"]):
        face = b["face"]
        status, notes = "ok", []
        if b["dte"] <= LADDER_CHECKS[0]:
            can_roll = not restricted and nlv >= PM_MINIMUM
            if b["dte"] <= ROLL_WINDOW[1]:
                status = "roll now" if can_roll else "repay"
                notes.append(
                    f"{b['dte']} days left: open the replacement box now, then close this one."
                    if can_roll
                    else f"{b['dte']} days left and a roll cannot be opened "
                    "(net liq under the portfolio margin minimum): repay it."
                )
            else:
                status = "plan roll"
                notes.append(f"{b['dte']} days left: the roll window opens at {ROLL_WINDOW[1]}.")
            if not can_roll:
                notes.append("A roll is an opening trade and is blocked while restricted.")
        covered = left >= face
        if b["dte"] <= LADDER_CHECKS[0]:
            notes.append(
                f"Reserve and cash cover the {face:,.0f} face."
                if covered
                else f"Reserve and cash ({left:,.0f}) do not cover the {face:,.0f} face: add "
                "cash or roll, never sell stock to repay."
            )
            left -= face if covered else 0.0
        lines.append({**b, "status": status, "covered": covered, "notes": notes})
    return lines


def liability(boxes: list[dict]) -> float:
    """What closing every short box would cost now (their marks, positive), for an account
    whose reported net liq does not already net it out."""
    return sum(abs(b["mark"] or 0.0) for b in boxes)
