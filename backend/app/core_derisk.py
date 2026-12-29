"""De-risking when modelled stress equity nears the portfolio margin floor (CORE-PLAN 5.5).

Portfolio margin accounts only. When stress equity is within the warning buffer of the floor,
the app works down an order and stops at the first step that restores it. Everything here is
a proposal, never an order: nothing is sold or closed without a tap.

1. Stop new risk (Core Stocks buys, new options, put entries): the Proposals tab shows none.
2. Close options risk: the trades using the most buying power first, tested ones before others.
3. Protect the box roll: boxes inside their roll window, from core_box.roll_plan.
4. Add cash: say how much would restore it. This sells nothing.
5. Trim stock last: names over target weight first, then the lowest score.
6. A box that cannot be rolled is repaid from the Reserve first, then down this order.
"""

from __future__ import annotations


def needed(stress: dict, buffer: float) -> float:
    """Dollars of equity short of the floor plus its warning buffer; 0 when clear or no floor."""
    floor = stress.get("floor")
    if not floor:
        return 0.0
    return max(floor * (1 + buffer) - stress["equity"], 0.0)


def plan(
    stress: dict,
    buffer: float,
    snap: dict,
    holdings: list[dict],
    result: dict | None,
    rolls: list[dict] | None = None,
) -> dict | None:
    gap = needed(stress, buffer)
    if gap <= 0:
        return None
    steps = [
        {
            "step": 1,
            "what": "Stop new risk",
            "detail": "No Core Stocks buys, LEAPS, puts or new options are proposed while "
            "this holds.",
        }
    ]
    trades = []
    for u in snap.get("underlyings", []):
        for st in u.get("strategies", []):
            if not any(leg.get("kind") == "OPTION" for leg in st.get("legs", [])):
                continue
            n = st["numbers"]
            tested = any(f.get("kind") == "tested" for f in st.get("flags", []))
            trades.append((not tested, -(abs(n.get("max_loss") or 0.0)), u["symbol"], st["name"]))
    trades.sort()
    steps.append(
        {
            "step": 2,
            "what": "Close options risk",
            "detail": "Tested trades first, then the largest risk: "
            + (
                ", ".join(f"{sym} {name}" for _, _, sym, name in trades[:5])
                if trades
                else "no open options"
            )
            + ". Close them from the Positions page.",
        }
    )
    due = [b for b in rolls or [] if b["status"] != "ok"]
    if due:
        steps.append(
            {
                "step": 3,
                "what": "Protect the box roll",
                "detail": "; ".join(
                    f"{b['symbol']} {b['expiration']} ({b['dte']} days): {b['status']}" for b in due
                )
                + ". Open the replacement before closing the old box.",
            }
        )
        short = [b for b in due if not b["covered"]]
        if short:
            steps.append(
                {
                    "step": 6,
                    "what": "Repay from the Reserve",
                    "detail": "The Reserve and cash do not cover "
                    + ", ".join(
                        f"{b['symbol']} {b['expiration']} ({b['face']:,.0f})" for b in short
                    )
                    + ": repay from the Reserve first, add cash if short, then trim stock.",
                }
            )
    steps.append(
        {
            "step": 4,
            "what": "Add cash",
            "detail": f"A deposit of about {gap:,.0f} restores it; nothing is sold.",
        }
    )
    score = {x["symbol"]: x.get("score") or 0.0 for x in (result or {}).get("ranked", [])}
    over = sorted(
        (h for h in holdings if h.get("value")),
        key=lambda h: (-(h.get("over_target") or 0.0), score.get(h["symbol"], 0.0)),
    )
    steps.append(
        {
            "step": 5,
            "what": "Trim stock last",
            "detail": "Over-weight names first, then the lowest score, selling only what is "
            "needed: "
            + (", ".join(h["symbol"] for h in over[:5]) or "no Core Stocks held")
            + ". Check the tax lots in thinkorswim first.",
        }
    )
    steps.sort(key=lambda x: 3.5 if x["step"] == 6 else x["step"])  # repay before cash and trims
    return {"short_by": round(gap, 2), "steps": steps}
