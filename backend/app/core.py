"""Core stock: held apart from options trading, left out of the portfolio's delta.

With the Core Stocks on for an account, the shares it holds of the stocks the screen ranks (and
of its index and reserve funds), the covered calls written on them (one per 100) and its long
LEAPS calls are left out of the beta-weighted delta: the header's figure, the delta band, the
scanner's lean and automanage's portfolio view. Every other option on the symbol still counts.
Net liq, buying power and P/L are unchanged.
"""

from __future__ import annotations

from datetime import date

from .strategies import COVERED_KINDS


async def auto(store, account: str) -> dict[str, int]:
    """Core symbols for an account, with no cap on shares: when the Core Stocks is on for it, the
    stocks the screen ranks, the index fund and the reserve fund. Shares held of these (and the
    covered calls and LEAPS on them) are left out of the portfolio's delta. Nothing is typed in."""
    from . import allocator, buffett

    mine = ((await store.get_setting(allocator.KEY)) or {}).get(account) or {}
    if not mine.get("enabled"):
        return {}
    ranked = (((await store.get_setting(buffett.SCORES_KEY)) or {}).get("result") or {}).get(
        "ranked"
    ) or []
    names = {x["symbol"] for x in ranked}
    names |= {mine.get("index_symbol") or "VOO", mine.get("reserve_symbol") or "SGOV"}
    return {sym: 10**9 for sym in names}


LEAPS_MIN_DTE = 180  # a long call this far out, on a core symbol, is a stock stand-in


def excluded(strategies, core: int, today: date | None = None) -> dict | None:
    """What is left out for one underlying holding `core` core shares: the shares (no more
    than are held long), up to one covered call per 100 of them, and its long calls at least
    LEAPS_MIN_DTE out (LEAPS used as leveraged stock), with their delta in shares. None when
    nothing is; delta None when an option's delta is unknown."""
    if core <= 0:
        return None
    held = sum(
        leg.quantity
        for st in strategies
        for leg in st.legs
        if not leg.is_option and leg.quantity > 0
    )
    shares = min(core, held)
    delta: float | None = float(max(shares, 0))
    room = shares // 100  # calls the core shares cover
    calls = 0
    for st in strategies:
        if st.name not in COVERED_KINDS or room <= 0:
            continue
        for leg in st.legs:
            if not (leg.is_option and leg.put_call == "C" and leg.quantity < 0) or room <= 0:
                continue
            n = min(-leg.quantity, room)
            room -= n
            calls += n
            if leg.delta is None or delta is None:
                delta = None
            else:
                delta -= n * leg.delta * leg.multiplier
    leaps = 0
    for st in strategies:
        if st.name != "Long call":
            continue
        for leg in st.legs:
            far = leg.expiration is not None and leg.dte(today or date.today()) >= LEAPS_MIN_DTE
            if not (leg.is_option and leg.put_call == "C" and leg.quantity > 0 and far):
                continue
            leaps += int(leg.quantity)
            if leg.delta is None or delta is None:
                delta = None
            else:
                delta += leg.quantity * leg.delta * leg.multiplier
    if shares <= 0 and not leaps:
        return None
    return {
        "shares": max(shares, 0),
        "calls": calls,
        "leaps": leaps,
        "delta": None if delta is None else round(delta, 2),
    }
