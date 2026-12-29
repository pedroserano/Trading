"""LEAPS as Core's leverage tool (CORE-PLAN sections 2 and 5.4), for accounts whose leverage
target is above 1.0.

A deep in-the-money call (delta 0.80 or more, 12 to 24 months out) gives stock exposure for a
fraction of the cash. The leverage cap applies to delta-equivalent notional; the premium comes
from cash (never margin) and is capped at a share of Core's equity (default 10%, the app's own
number). A LEAPS held under the roll floor (default 180 days) is flagged for rolling: time value
decays faster and delta falls. This module chooses and sizes; every order is a tap on the
Proposals tab. Not modelled here: the stress test repricing of calls at the stressed price.
"""

from __future__ import annotations

import math

MIN_DELTA = 0.80
DTE_RANGE = (365, 730)
TARGET_DTE = 540
PREMIUM_SHARE = 0.10  # of Core Stocks equity E, the most premium LEAPS may hold
ROLL_FLOOR_DTE = 180


def pick_expiration(exps: list[dict]) -> dict | None:
    ok = [e for e in exps if DTE_RANGE[0] <= e["dte"] <= DTE_RANGE[1]]
    return min(ok, key=lambda e: abs(e["dte"] - TARGET_DTE)) if ok else None


def pick_call(rows: list[dict]) -> dict | None:
    """The call closest to 0.80 delta without going under it (the cheapest deep one)."""
    ok = [
        r
        for r in rows
        if r.get("call")
        and r["call"].get("symbol")
        and r["call"].get("delta") is not None
        and r["call"]["delta"] >= MIN_DELTA
        and (r["call"].get("mark") or 0) > 0
    ]
    return min(ok, key=lambda r: r["call"]["delta"]) if ok else None


def exposure_needed(financing: float, held_delta_notional: float) -> float:
    """Delta-equivalent dollars still to add: the leverage the target asks for, less LEAPS held."""
    return max(financing - held_delta_notional, 0.0)


def size(
    need: float, spot: float, delta: float, mark: float, premium_left: float, cash_left: float
) -> tuple[int, str | None]:
    """Contracts that bring the exposure toward `need` within the premium cap and the cash."""
    per_exposure = delta * spot * 100
    per_cost = mark * 100
    if per_exposure <= 0 or per_cost <= 0:
        return 0, "no usable price"
    n = min(math.ceil(need / per_exposure), math.floor(min(premium_left, cash_left) / per_cost))
    if n >= 1:
        return n, None
    if cash_left < per_cost:
        return 0, "not enough free cash for one contract"
    return 0, "one contract is over the premium cap"


EQUITY_RETURN = 0.08  # the app's own stand-in for long-run stock return: no LEAPS above it
WARN_OVER_TREASURY = 0.02  # a financing rate this far over the Treasury is called dear


def financing_rate(
    spot: float, strike: float, mark: float, dte: int, div_yield: float = 0.0
) -> float | None:
    """The annual rate a deep in-the-money call's price implies for the stock exposure it
    gives (Ayres): by put-call parity, with the put near worthless, the call costs the stock
    less the strike's present value less the dividends the holder forgoes, so
    K*exp(-rT) = S - C - D and r = -ln((S - C - D) / K) / T. Dividends are the yield over the
    life. None when the numbers do not give a positive rate base."""
    if min(spot, strike, mark) <= 0 or dte <= 0:
        return None
    t = dte / 365
    base = spot - mark - spot * div_yield * t
    if base <= 0:
        return None
    return -math.log(base / strike) / t


def needs_roll(dte: int, floor: int = ROLL_FLOOR_DTE) -> bool:
    return dte < floor


def held(snap: dict, min_dte: int = 180) -> list[dict]:
    """The long calls held (single long calls) at least `min_dte` days out, from the portfolio
    snapshot: symbol, strike, contracts, dte, mark, delta, underlying price."""
    out = []
    for u in snap.get("underlyings", []):
        for stg in u.get("strategies", []):
            if stg.get("name") != "Long call":
                continue
            for leg in stg.get("legs", []):
                if (
                    leg.get("kind") == "OPTION"
                    and leg.get("put_call") == "C"
                    and leg.get("quantity", 0) > 0
                    and (leg.get("dte") or 0) >= min_dte
                    and u.get("price")
                ):
                    out.append(
                        {
                            "symbol": u["symbol"],
                            "strike": leg["strike"],
                            "contracts": int(leg["quantity"]),
                            "dte": leg["dte"],
                            "mark": leg.get("mark"),
                            "delta": leg.get("delta"),
                            "price": u["price"],
                        }
                    )
    return out


def stress(legs: list[dict], fall: float) -> tuple[float, float]:
    """(delta-equivalent exposure, the loss in a market fall) of LEAPS held. The loss reprices
    each call at the stressed price as intrinsic value only (time value taken as lost, the
    cautious side), never at linear delta: a call out of the money after the fall is worth zero.
    `fall` is the stressed stock's drop, as a share (the market fall times the stocks' beta)."""
    exposure = loss = 0.0
    for x in legs:
        n = x["contracts"] * 100
        exposure += (x["delta"] or 0.0) * n * x["price"]
        now = (x["mark"] or 0.0) * n
        after = max(x["price"] * (1 - fall) - x["strike"], 0.0) * n
        loss += max(now - after, 0.0)
    return exposure, loss
