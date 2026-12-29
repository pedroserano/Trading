"""The Portfolio screen: where buying power, delta and theta sit, and what comes due when.

Built from the Positions snapshot, so it shows exactly what the header and Positions show.
Pure: snapshot and sectors in, a dict out.
"""

import math
from datetime import date, timedelta

from . import indexweights
from .analysis import TradeLeg, bp_estimate
from .options import bs

# Broad groups for funds and indexes; single stocks take their industry from Nasdaq's
# stock screener (earnings.py).
GROUPS = {
    "Broad index": "SPY SPX XSP $SPX $XSP QQQ NDX $NDX IWM RUT $RUT DIA $DJX VOO IVV VTI EFA EEM",
    "Energy": "XLE XOP OIH USO UNG",
    "Financials": "XLF KRE KBE",
    "Technology": "XLK SMH SOXX IGV",
    "Health care": "XLV XBI IBB",
    "Industrials": "XLI ITA",
    "Consumer discretionary": "XLY XRT",
    "Consumer staples": "XLP",
    "Utilities": "XLU",
    "Materials": "XLB GDX GDXJ",
    "Real estate": "XLRE IYR",
    "Communication": "XLC",
    "Metals": "GLD SLV",
    "Bonds": "TLT IEF HYG LQD",
    "Volatility": "VXX UVXY",
    "Currencies": "FXE FXY UUP",
}
_GROUP_OF = {s: g for g, syms in GROUPS.items() for s in syms.split()}
UNKNOWN = "Single stocks, sector unknown"


def sector(symbol: str, industries: dict | None = None) -> str:
    return _GROUP_OF.get(symbol) or (industries or {}).get(symbol) or UNKNOWN


def _legs(st: dict) -> list[TradeLeg]:
    out = []
    for x in st["legs"]:
        price = x["mark"] if x["mark"] is not None else x["avg_price"]
        if x["kind"] == "OPTION":
            out.append(
                TradeLeg(
                    x["put_call"],
                    x["strike"],
                    date.fromisoformat(x["expiration"]),
                    x["quantity"],
                    price or 0.0,
                )
            )
        else:
            out.append(TradeLeg(None, None, None, x["quantity"], price or 0.0))
    return out


def strategy_bp(st: dict, spot: float | None) -> float | None:
    """Buying power the trade holds: the max loss when defined, else the Reg T estimate."""
    n = st["numbers"]
    if st["defined_risk"] and n.get("max_loss") is not None:
        return max(n["max_loss"], 0.0)
    if not spot:
        return None
    return bp_estimate(_legs(st), spot, -math.inf)


# The Unlucky Investor's Guide to Options Trading (Julia Spina): of the buying power in short
# premium, at least 75% in undefined-risk trades and at most 25% in defined-risk ones.
MAX_DEFINED_SHARE = 0.25
COVERED = ("Covered call", "Covered put", "Collar")


def is_short_premium(st: dict) -> bool:
    """A trade opened for a credit with short options: strangles, condors, verticals sold,
    lizards and the like. Not covered calls (the shares hold their buying power), calendars
    or other debit trades."""
    n = st["numbers"]
    shorts = any(x["kind"] == "OPTION" and x["quantity"] < 0 for x in st["legs"])
    return shorts and (n.get("open_value") or 0) > 0 and st["name"] not in COVERED


def bp_by_underlying(snap: dict) -> dict[str, float]:
    """Buying power each underlying holds, from its trades (unknown ones left out)."""
    out: dict[str, float] = {}
    for u in snap.get("underlyings", []):
        total = 0.0
        for st in u.get("strategies") or []:
            if not st.get("legs"):
                continue
            bp = strategy_bp(st, u.get("price"))
            total += bp or 0.0
        if total:
            out[u["symbol"]] = total
    return out


def risk_mix(snap: dict) -> dict:
    """Buying power in short premium, split by defined and undefined risk."""
    defined = undefined = 0.0
    for u in snap.get("underlyings", []):
        for st in u["strategies"]:
            if not is_short_premium(st):
                continue
            bp = strategy_bp(st, u.get("price"))
            if bp is None:
                continue
            if st["defined_risk"]:
                defined += bp
            else:
                undefined += bp
    return mix_of(defined, undefined)


def mix_of(defined: float, undefined: float) -> dict:
    total = defined + undefined
    share = defined / total if total else None
    return {
        "defined_bp": round(defined, 2),
        "undefined_bp": round(undefined, 2),
        "defined_share": None if share is None else round(share, 4),
        "max_defined_share": MAX_DEFINED_SHARE,
        "over": share is not None and share > MAX_DEFINED_SHARE,
    }


# The Unlucky Investor's Guide to Options Trading: spread trades across expirations, as
# positions in one cycle swing together near expiration. An expiration holding more than this
# share of the buying power in options counts as crowded.
CROWDED_SHARE = 1 / 3


def crowded_expirations(snap: dict) -> set[str]:
    """Expirations (ISO dates) holding more than CROWDED_SHARE of the buying power in
    options."""
    by_exp: dict[str, float] = {}
    for u in snap.get("underlyings", []):
        for st in u["strategies"]:
            exp = st["numbers"].get("expiration")
            if not exp or not any(x.get("kind") == "OPTION" for x in st.get("legs") or []):
                continue
            bp = strategy_bp(st, u.get("price"))
            if bp:
                by_exp[exp] = by_exp.get(exp, 0.0) + bp
    total = sum(by_exp.values())
    return {e for e, bp in by_exp.items() if total and bp / total > CROWDED_SHARE}


GAP_MOVES = (-0.30, -0.20, -0.10, 0.10)
GAP_VOLS = (1.0, 1.5, 2.0)  # implied volatility as a multiple of today's


def gap_grid(snap: dict, today: date) -> dict | None:
    """What the open book would lose if every underlying gapped at once (Sinclair's grid,
    Taleb: reprice the book, do not quote net Greeks). Each option leg is repriced with
    Black-Scholes at the moved price and a multiple of its own implied volatility; shares move
    one for one. Time stands still (the gap is instant). Every stock moves by the same
    percentage, a worst case with no diversification. Returns None with nothing to reprice."""
    nl = (snap.get("account") or {}).get("net_liq")
    cells = [[0.0] * len(GAP_MOVES) for _ in GAP_VOLS]
    seen, missing = False, 0
    for u in snap.get("underlyings", []):
        spot = u.get("price")
        for st in u["strategies"]:
            for leg in st["legs"]:
                if leg["kind"] == "EQUITY":
                    if not spot:
                        missing += 1
                        continue
                    seen = True
                    for r in range(len(GAP_VOLS)):
                        for c, m in enumerate(GAP_MOVES):
                            cells[r][c] += leg["quantity"] * spot * m
                    continue
                if not (spot and leg["mark"] is not None and leg.get("iv") and leg["expiration"]):
                    missing += 1
                    continue
                days = max((date.fromisoformat(leg["expiration"]) - today).days, 0)
                seen = True
                for r, vm in enumerate(GAP_VOLS):
                    for c, m in enumerate(GAP_MOVES):
                        price = bs(
                            leg["put_call"],
                            spot * (1 + m),
                            leg["strike"],
                            days / 365,
                            leg["iv"] / 100 * vm,
                        )["price"]
                        cells[r][c] += leg["quantity"] * 100 * (price - leg["mark"])
    if not seen:
        return None
    return {
        "moves": list(GAP_MOVES),
        "vols": list(GAP_VOLS),
        "pl": [[round(v, 2) for v in row] for row in cells],
        "pct_nl": [[round(v / nl, 4) if nl else None for v in row] for row in cells],
        "missing_legs": missing,
    }


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def build(
    snap: dict, today: date, industries: dict | None = None, manage_dte: int = 21, weeks: int = 10
) -> dict:
    acct = snap.get("account") or {}
    nl = acct.get("net_liq")
    spy = (snap.get("market") or {}).get("spy")

    def share(v):
        return v / nl if (v is not None and nl) else None

    rows, positions, ladder, calendar = [], [], {}, {}
    for u in snap.get("underlyings", []):
        sym, price, beta = u["symbol"], u["price"], u.get("beta")
        bp_total, bp_missing = 0.0, False
        for st in u["strategies"]:
            n = st["numbers"]
            bp = strategy_bp(st, price)
            if bp is None:
                bp_missing = True
            else:
                bp_total += bp
            dbw = (
                n["delta"] * beta * price / spy
                if (n.get("delta") is not None and beta is not None and price and spy)
                else None
            )
            exp = n.get("expiration")
            positions.append(
                {
                    "underlying": sym,
                    "name": st["name"],
                    "trade_id": st.get("trade_id"),
                    "expiration": exp,
                    "dte": n.get("dte"),
                    "delta_bw": None if dbw is None else round(dbw, 1),
                    "delta_pct": share(None if dbw is None else dbw * spy),
                    "theta": n.get("theta"),
                    "bp": None if bp is None else round(bp, 2),
                    "flags": [f["kind"] for f in st["flags"]],
                }
            )
            if exp:
                e = ladder.setdefault(
                    exp,
                    {
                        "expiration": exp,
                        "dte": n.get("dte"),
                        "theta": 0.0,
                        "vega": 0.0,
                        "trades": 0,
                        "bp": 0.0,
                    },
                )
                e["trades"] += 1
                e["theta"] += n.get("theta") or 0.0
                e["vega"] += n.get("vega") or 0.0
                e["bp"] += bp or 0.0
                cross = date.fromisoformat(exp) - timedelta(days=manage_dte)
                week = "now" if cross <= today else _monday(cross).isoformat()
                calendar.setdefault(week, []).append(
                    {
                        "underlying": sym,
                        "name": st["name"],
                        "expiration": exp,
                        "dte": n.get("dte"),
                        "crosses": cross.isoformat(),
                    }
                )
        rows.append(
            {
                "symbol": sym,
                "sector": sector(sym, industries),
                "bp": None if bp_missing else round(bp_total, 2),
                "bp_pct": None if bp_missing else share(bp_total),
                "delta_bw": u.get("delta_bw"),
                "delta_pct": share(
                    None if (u.get("delta_bw") is None or not spy) else u["delta_bw"] * spy
                ),
                "theta": u.get("theta"),
                "theta_pct": share(u.get("theta")),
                "trades": len(u["strategies"]),
            }
        )
    rows.sort(key=lambda r: -(r["bp"] or 0))
    sectors: dict = {}
    for r in rows:
        s = sectors.setdefault(
            r["sector"],
            {"sector": r["sector"], "bp": 0.0, "delta_bw": 0.0, "theta": 0.0, "symbols": []},
        )
        s["symbols"].append(r["symbol"])
        s["bp"] += r["bp"] or 0.0
        s["delta_bw"] += r["delta_bw"] or 0.0
        s["theta"] += r["theta"] or 0.0
    for s in sectors.values():
        s["bp_pct"] = share(s["bp"])
        s["delta_pct"] = share(s["delta_bw"] * spy) if spy else None
        s["bp"], s["delta_bw"], s["theta"] = (round(s[k], 2) for k in ("bp", "delta_bw", "theta"))
    # Look-through: a stock's share of the SPY and QQQ positions, next to what is held in it.
    by_sym = {r["symbol"]: r for r in rows}
    look = []
    names = sorted({n for w in indexweights.WEIGHTS.values() for n in w})
    for name in names:
        via, parts = 0.0, []
        for idx in indexweights.WEIGHTS:
            w = indexweights.weight(idx, name)
            idx_bp = (by_sym.get(idx) or {}).get("bp")
            if w and idx_bp:
                via += w * idx_bp
                parts.append(f"{w:.1%} of {idx}")
        if via:
            direct = (by_sym.get(name) or {}).get("bp") or 0.0
            look.append(
                {
                    "symbol": name,
                    "direct_bp": round(direct, 2),
                    "via_bp": round(via, 2),
                    "total_pct": share(direct + via),
                    "via": parts,
                }
            )
    look.sort(key=lambda x: -(x["direct_bp"] + x["via_bp"]))
    first = _monday(today)
    week_list = [
        {"week": "now", "label": f"Inside {manage_dte} DTE now", "trades": calendar.get("now", [])}
    ] + [
        {
            "week": (first + timedelta(weeks=i)).isoformat(),
            "label": f"Week of {(first + timedelta(weeks=i)).isoformat()}",
            "trades": calendar.get((first + timedelta(weeks=i)).isoformat(), []),
        }
        for i in range(weeks)
    ]
    last = (first + timedelta(weeks=weeks)).isoformat()
    later = [t for w, ts in calendar.items() if w != "now" and w >= last for t in ts]
    week_list.append({"week": "later", "label": "Later", "trades": later})
    for e in ladder.values():
        e["theta"], e["bp"] = round(e["theta"], 2), round(e["bp"], 2)
        e["vega"] = round(e["vega"], 2)
        e["theta_pct"] = share(e["theta"])
    positions.sort(key=lambda p: -abs(p["delta_bw"] or 0))
    return {
        "net_liq": nl,
        "spy": spy,
        "bp_used_pct": acct.get("bp_used_pct"),
        "bp_ceiling_pct": acct.get("bp_ceiling_pct"),
        # Cash for assignment: cash and the sweep only, never margin.
        "cash": acct.get("cash"),
        "sweep": acct.get("sweep"),
        "margin_balance": acct.get("margin_balance"),
        "free_cash": acct.get("free_cash"),
        "bands": snap.get("bands"),
        "risk_mix": risk_mix(snap),
        "gap_grid": gap_grid(snap, today),
        "totals": snap.get("totals"),
        "manage_dte": manage_dte,
        "underlyings": rows,
        "sectors": sorted(sectors.values(), key=lambda s: -s["bp"]),
        "positions": positions,
        "look_through": look[:8],
        "look_through_as_of": indexweights.AS_OF,
        "ladder": sorted(ladder.values(), key=lambda e: e["expiration"]),
        "calendar": week_list,
    }
