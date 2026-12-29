"""Core buy and sell proposals: what the plan would do today, with a reason for each.

Reads only. It never places an order; the Core Stocks page lists what it would do and why. The rules
are the blueprint's (CORE-PLAN sections 2, 5.2 and 5.3):

- Buy only with cash the account really holds, after Reserve and the cash that would be needed
  if its short puts were assigned. No margin, ever (hard rule 1).
- Whole shares, rounded down. Money goes first to held stocks below their band, then to new
  candidates while there are fewer than the least number of names.
- Sell (checked on the last ranking): the stock fell out of the top 40% of the ranked universe,
  its net debt / EBITDA is over 3.0, or its free cash flow yield is under half the Treasury
  yield. Falling from rank 5 to rank 25 is not a sell. Sells are whole positions.
- Trim only past the hard cap on one name, down to that cap.
- Stocks not in the ranking (index funds, anything you hold that was never screened) are never
  bought, sold or trimmed here.
"""

from __future__ import annotations

import math

SELL_TOP_SHARE = 0.40  # a held stock ranked below the top 40% is a sell
SELL_NET_DEBT = 3.0  # net debt / EBITDA over this is a sell
SELL_YIELD_OF_TREASURY = 0.5  # FCF yield under this share of the 10-year Treasury is a sell


def spendable_cash(account: dict | None, reserve: float, put_cash: float) -> dict:
    """Cash Core may spend: cash plus sweep (only when the account borrows nothing), less the
    Reserve sleeve and the cash short puts would need if assigned."""
    from .cash import free_cash

    free = free_cash(account)
    return {
        "free_cash": free,
        "reserve": round(reserve, 2),
        "puts": round(put_cash, 2),
        "spendable": round(max(free - reserve - put_cash, 0.0), 2),
    }


def sell_reasons(x: dict, n_ranked: int, treasury: float | None) -> list[str]:
    """Why a ranked stock is a sell under the blueprint's rules (empty: hold)."""
    out = []
    keep = math.ceil(n_ranked * SELL_TOP_SHARE)
    if x["rank"] > keep:
        out.append(f"ranked {x['rank']} of {n_ranked}, outside the top 40% ({keep})")
    nd = (x.get("metrics") or {}).get("net_debt_ebitda")
    if nd is not None and nd > SELL_NET_DEBT:
        out.append(f"net debt / EBITDA {nd:.1f} is over {SELL_NET_DEBT:g}")
    y = (x.get("metrics") or {}).get("fcf_yield")
    if treasury and y is not None and y < SELL_YIELD_OF_TREASURY * treasury:
        out.append(
            f"free cash flow yield {y:.1%} is under half the Treasury yield ({treasury:.1%})"
        )
    return out


def propose(
    holdings: list[dict],
    result: dict | None,
    alloc: dict,
    cash: dict,
    treasury: float | None,
    st: dict,
    fund_price: float | None = None,
    bear: dict | None = None,
) -> dict:
    """Buy, trim and sell proposals for one account. holdings: rows from `holdings_view`;
    result: the saved ranking; alloc: the allocator's result; cash: `spendable_cash`;
    treasury: the 10-year yield; st: the account's Core settings; fund_price: the index
    fund's price, when it is on. Stocks first, then what cash is left goes to the fund up to
    its target; the fund is never sold or trimmed here. bear: `core_bear.bear_state`; while it
    is active only top-quality stocks yielding at least the resume yield are bought."""
    notes: list[str] = []
    short = 0.0
    if not result or not result.get("ranked"):
        return {"buys": [], "sells": [], "trims": [], "cash": cash, "notes": ["No ranking yet."]}
    bear = bear or {"active": False}
    ranked = {x["symbol"]: x for x in result["ranked"]}
    n_ranked = len(ranked)
    held = {h["symbol"]: h for h in holdings if h["shares"] > 0}
    sells: list[dict] = []
    trims: list[dict] = []
    for sym, h in sorted(held.items()):
        x = ranked.get(sym)
        if not x or not h["price"]:
            continue  # a fund or a stock never screened: left alone
        why = sell_reasons(x, n_ranked, treasury)
        if why:
            sells.append(
                {
                    "symbol": sym,
                    "shares": int(h["shares"]),
                    "price": h["price"],
                    "proceeds": round(h["shares"] * h["price"], 2),
                    "reasons": why,
                }
            )
        elif h.get("trim_shares"):
            trims.append(
                {
                    "symbol": sym,
                    "shares": int(h["trim_shares"]),
                    "price": h["price"],
                    "proceeds": round(h["trim_shares"] * h["price"], 2),
                    "reasons": [
                        f"{h['pct_nlv']:.1%} of net liq is over the hard cap "
                        f"({st.get('name_hard_pct', 0.15):.0%}); trimmed back to it"
                    ],
                }
            )
    selling = {s["symbol"] for s in sells}
    # Buys: only while the allocator is healthy and there is cash to spend.
    buys: list[dict] = []
    per = alloc.get("per_name") or {}
    limits = alloc.get("name_limits") or {}
    if not alloc.get("ok", True):
        notes.append("The allocator has no stock target yet, so nothing is bought.")
    elif not per.get("high"):
        if not (alloc.get("index") or {}).get("on"):
            notes.append("The allocator has no stock target yet, so nothing is bought.")
        else:
            notes.append("All of Core Stocks is in the index fund, so no stocks are bought.")
    else:
        left = cash["spendable"]
        room = alloc.get("buy_room") or 0.0
        mid = (per["low"] + per["high"]) / 2
        from . import buffett as _b

        wts = _b.weights(result, (alloc.get("names") or {}).get("max"))
        if left <= 0:
            notes.append(
                f"No cash to spend: {cash['free_cash']:,.0f} free, {cash['reserve']:,.0f} kept as "
                f"Reserve, {cash['puts']:,.0f} set aside for short puts. No margin is used."
            )
        order: list[tuple[str, dict, str]] = []
        resume = bear.get("resume_yield")

        def allowed(x: dict) -> bool:
            if not bear["active"]:
                return True
            y = (x.get("gate") or {}).get("fcf_yield")
            return bool(
                x.get("top_quality") and resume is not None and y is not None and y >= resume
            )

        for sym, h in sorted(held.items(), key=lambda kv: ranked.get(kv[0], {}).get("rank", 9e9)):
            x = ranked.get(sym)
            if (
                x
                and x.get("candidate")
                and allowed(x)
                and h["status"] == "below"
                and sym not in selling
            ):
                order.append(("top up", x, sym))
        names = len([s for s in held if s in ranked and s not in selling])
        want_names = st.get("names_min", 10)
        for x in result["ranked"]:
            if x.get("candidate") and allowed(x) and x["symbol"] not in held:
                if names + sum(1 for o in order if o[0] == "new") >= want_names:
                    break
                order.append(("new", x, x["symbol"]))
        for kind, x, sym in order:
            price = x.get("price")
            if not price:
                continue
            value = held[sym]["value"] or 0.0 if sym in held else 0.0
            cap = (limits.get("no_buy") or 1e18) - value
            wanted = min(mid * wts.get(sym, 1.0) - value, cap, room)
            want = min(wanted, left)
            shares = math.floor(want / price) if want > 0 else 0
            if wanted > 0:
                short += max(math.floor(wanted / price) - shares, 0) * price
            if shares < 1:
                if left < price or room < price:
                    notes.append(f"{sym}: not enough cash or room for one share at {price:,.2f}.")
                continue
            cost = round(shares * price, 2)
            left -= cost
            room -= cost
            buys.append(
                {
                    "symbol": sym,
                    "kind": kind,
                    "shares": shares,
                    "price": price,
                    "cost": cost,
                    "rank": x["rank"],
                    "reasons": [
                        f"rank {x['rank']} of {n_ranked}, top quality, free cash flow yield "
                        f"{x['gate']['fcf_yield']:.1%} meets the {x['gate']['needed']:.1%} needed",
                        (
                            "below its band: topped up toward the middle (band scaled by score)"
                            if kind == "top up"
                            else "a new name toward the least number of names"
                        ),
                    ],
                }
            )
    fund = held.get((alloc.get("index") or {}).get("symbol") or st.get("index_symbol"))
    if st.get("index_rotate") and short > 0 and fund and fund_price and fund["shares"] > 0:
        n = min(math.ceil(short / fund_price), int(fund["shares"]))
        sells.append(
            {
                "symbol": fund["symbol"],
                "shares": n,
                "price": fund_price,
                "proceeds": round(n * fund_price, 2),
                "reasons": [
                    f"rotate out of the index fund: the stock buys lack {short:,.0f} of cash. "
                    "Check the tax cost of the lots in thinkorswim first; they are not read here"
                ],
            }
        )
    if bear["active"]:
        resume = bear.get("resume_yield")
        notes.insert(
            0,
            f"Bear protocol: the S&P 500 is down {bear['drawdown']:.0%} from its high (trigger "
            f"{bear['trigger']:.0%}). No new stock or fund buying"
            + (
                f" except top-quality stocks yielding at least {resume:.1%} (Treasury plus the "
                "spread)"
                if resume is not None
                else ""
            )
            + ". Sells and trims go on.",
        )
    idx = alloc.get("index") or {}
    if idx.get("on") and alloc.get("ok", True) and not bear["active"]:
        left_now = cash["spendable"] - sum(b["cost"] for b in buys)
        if not fund_price:
            notes.append(f"{idx['symbol']}: no price yet, so no fund buy is sized.")
        else:
            shares = math.floor(min(idx["room"], left_now) / fund_price) if left_now > 0 else 0
            if shares >= 1:
                buys.append(
                    {
                        "symbol": idx["symbol"],
                        "kind": "fund",
                        "shares": shares,
                        "price": fund_price,
                        "cost": round(shares * fund_price, 2),
                        "rank": None,
                        "reasons": [
                            f"index fund: {idx['share']:.0%} of Core "
                            f"({idx['target']:,.0f}); holds {idx['held']:,.0f}, "
                            "bought after the stocks, from the cash they leave"
                        ],
                    }
                )
    notes.append("Nothing here is placed until you review an order and press Place.")
    return {"buys": buys, "sells": sells, "trims": trims, "cash": cash, "notes": notes}
