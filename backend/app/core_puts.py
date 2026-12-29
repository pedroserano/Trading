"""Cash-secured puts on Core Stocks in a bear market (CORE-PLAN section 6).

While the bear protocol is on, Core Stocks buys no stock outright, but may sell a
cash-secured put on a
top-quality stock at the strike where its free cash flow yield reaches the resume yield
(Treasury plus 4 points): if assigned, the buy rule was met. Sized by how far the market has
fallen (scale in at -20, -30 and -40%), capped per name and in total, and only ever for cash and
sweep the account really holds (hard rule 1: no margin). This module chooses and sizes; the order
is placed from the Proposals tab like any other, one tap each.
"""

from __future__ import annotations

import math

LEVELS = (0.20, 0.30, 0.40)  # drawdowns at which another third of the budget opens
TARGET_DTE = 45
DTE_RANGE = (30, 60)


def scale(drawdown: float, levels: tuple[float, ...] = LEVELS) -> float:
    """Share of a name's put budget available at this drawdown: a third per level passed."""
    return sum(1 for lv in levels if drawdown >= lv) / len(levels)


def pick_expiration(exps: list[dict]) -> dict | None:
    ok = [e for e in exps if DTE_RANGE[0] <= e["dte"] <= DTE_RANGE[1]]
    return min(ok, key=lambda e: abs(e["dte"] - TARGET_DTE)) if ok else None


def pick_put(rows: list[dict], entry_price: float) -> dict | None:
    """The row with the highest strike at or under the price where the yield is met."""
    ok = [r for r in rows if r.get("put") and r["put"].get("symbol") and r["strike"] <= entry_price]
    return max(ok, key=lambda r: r["strike"]) if ok else None


def size(
    strike: float, name_budget: float, total_left: float, cash_left: float
) -> tuple[int, str | None]:
    """Contracts that fit the name's budget, the total room and the cash, and why it is none."""
    each = strike * 100
    n = math.floor(min(name_budget, total_left, cash_left) / each) if each > 0 else 0
    if n >= 1:
        return n, None
    if name_budget < each:
        return 0, "one contract is more than this name's put budget at this drawdown"
    if cash_left < each:
        return 0, "not enough free cash to secure a contract"
    return 0, "no room left under the total put limit"
