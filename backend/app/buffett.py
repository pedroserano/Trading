"""The core stock lens's Buffett screen and ranking (the existing core.py is the user-set
"core shares" list the options side leaves out of its delta; this ranks what to own).

Pure functions first (risk figures from prices, the composite score, the gatekeeper), then the
service that gathers the inputs: SEC fundamentals (fundamentals.py), Schwab quotes and price
history, Nasdaq sectors, and the 10-year Treasury yield.

How a stock is ranked:
1. Hard exclusions (fundamentals.exclusions): debt, interest cover, free cash flow history,
   dilution. A stock that fails, or lacks the figures to be checked, is listed with its reasons
   and not ranked.
2. Four pillars, each the average of its metrics' z-scores within the stock's sector
   (clipped at 3, scaled 0 to 100 with 50 average, so a sector is never crowded out): Quality
   35%, Intangible moat 25%, Low risk 20%, Valuation 20%. A sector with fewer than MIN_SECTOR
   passing stocks is ranked against all of them instead, and says so.
3. Price: every stock is checked for a free cash flow yield (through the cycle) of at least the
   10-year Treasury yield plus 1.5 points. Only the best by composite (the top GATE_TOP, or the
   top tenth of a small universe, at least one) can become a candidate, and only if they pass the
   price check: a cheap price never rescues a business that is not among them. The moat judgement
   is yours and is not scored.

Financial companies and utilities need other measures (capital ratios, regulated returns), so
they are listed as not scored rather than judged by figures that do not fit them.
"""

import asyncio
import logging
import math
import statistics
import time
from datetime import date

from . import fundamentals as fm
from . import universe as universe_mod

log = logging.getLogger(__name__)

UNIVERSE_KEY = "buffett_universe"
SCORES_KEY = "buffett_scores"
WEIGHTS = {"quality": 0.35, "moat": 0.25, "risk": 0.20, "value": 0.20}
PILLAR_NAMES = {
    "quality": "Quality",
    "moat": "Intangible moat",
    "risk": "Low risk",
    "value": "Valuation",
}
MIN_SECTOR = 5
GATE_TOP = 30
GATE_SPREAD = 0.015
QUALITY_SHARE = 0.10  # of the ranked stocks, up to GATE_TOP
# Nasdaq's name for banks and insurers, for a stock with no index sector. The universe drops
# whole GICS sectors (your choice, Financials, Utilities and Real Estate by default) before
# anything is fetched.
NOT_SCORED_SECTORS = {"Finance"}
BENCH = "SPY"
HISTORY_DAYS = 1850  # five years and a margin


# --- risk figures from prices -------------------------------------------------------------


def _month_ends(closes: list[tuple[date, float]]) -> dict[tuple[int, int], float]:
    out: dict[tuple[int, int], float] = {}
    for d, c in sorted(closes):
        if c and c > 0:
            out[(d.year, d.month)] = c  # the last close of each month wins
    return out


def _monthly_returns(closes) -> dict[tuple[int, int], float]:
    ends = _month_ends(closes)
    keys = sorted(ends)
    return {b: ends[b] / ends[a] - 1 for a, b in zip(keys, keys[1:], strict=False)}


def risk_figures(stock: list, bench: list) -> dict:
    """Beta over the last 36 months and downside capture over the last 60 (both from monthly
    returns against the benchmark), and the last year's realised volatility (daily, annualised).
    None for a figure without enough history."""
    out = {"beta": None, "vol": None, "down_capture": None}
    s, b = _monthly_returns(stock), _monthly_returns(bench)
    months = sorted(set(s) & set(b))
    if len(months) >= 24:
        last = months[-36:]
        xs, ys = [b[m] for m in last], [s[m] for m in last]
        mx = statistics.fmean(xs)
        var = sum((x - mx) ** 2 for x in xs)
        if var > 0:
            my = statistics.fmean(ys)
            out["beta"] = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / var
    if len(months) >= 24:
        down = [m for m in months[-60:] if b[m] < 0]
        if len(down) >= 6:
            bm = statistics.fmean(b[m] for m in down)
            if bm < 0:
                out["down_capture"] = statistics.fmean(s[m] for m in down) / bm
    values = [c for _, c in sorted(stock) if c and c > 0][-253:]
    if len(values) >= 120:
        rets = [math.log(y / x) for x, y in zip(values, values[1:], strict=False)]
        out["vol"] = statistics.stdev(rets) * math.sqrt(252)
    return out


# --- the score ------------------------------------------------------------------------------

# (metric key, higher is better)
METRICS = {
    "quality": [
        ("roic", True),
        ("gp_assets", True),
        ("accruals", False),
        ("margin_stability", True),
    ],
    "moat": [("rd_rev", True), ("brand", True), ("asset_light", True)],
    "risk": [("beta", False), ("vol", False), ("down_capture", False)],
    "value": [("adj_fcf_yield", True), ("ebit_ev", True)],
}
METRIC_NAMES = {
    "roic": "5-year ROIC",
    "gp_assets": "Gross profit / assets",
    "accruals": "Accruals",
    "margin_stability": "Gross margin stability",
    "rd_rev": "R&D / revenue",
    "brand": "SG&A / revenue (gross margin over 40%)",
    "asset_light": "Revenue / net PP&E",
    "beta": "36-month beta",
    "vol": "12-month volatility",
    "down_capture": "5-year downside capture",
    "adj_fcf_yield": "FCF + R&D yield",
    "ebit_ev": "EBIT / enterprise value",
}


def metric_values(f: dict, price: float | None, risk: dict) -> tuple[dict, list[str]]:
    """Every metric for one company (None where the figures are missing), and flags for each
    workaround used (CORE-PLAN section 4)."""
    flags = list(f.get("flags") or [])
    gm = fm.gross_margin(f)
    sga = fm.ratio_to_revenue(f, "sga_expense")
    val = fm.valuation(f, price)
    roic = fm.roic_average(f)
    if roic is None:
        flags.append("ROIC not meaningful")
    gp_assets, stability = fm.gross_profit_to_assets(f), fm.gross_margin_stability(f)
    if gm is None:
        # No cost of revenue reported: operating figures stand in, and the brand test is skipped.
        gp_assets, stability = fm.op_income_to_assets(f), fm.op_margin_stability(f)
        flags.append("no gross profit: operating margin used")
    rd = fm.ratio_to_revenue(f, "rd_expense")
    if rd is None:
        rd = 0.0
        flags.append("R&D not reported")
    if not fm._series(f, "interest_expense") and (
        fm._series(f, "long_debt") or fm._series(f, "short_debt")
    ):
        flags.append("interest expense not tagged")
    flags.extend(fm.warnings(f))
    return {
        "net_debt_ebitda": fm.net_debt_to_ebitda(f),
        "roic": roic,
        "gp_assets": gp_assets,
        "accruals": fm.accruals_ratio(f),
        "margin_stability": stability,
        "rd_rev": rd,
        # The brand and customer-acquisition moat counts only on a gross margin over 40%.
        "brand": (None if gm is None else (sga if sga is not None and gm > 0.40 else 0.0)),
        "asset_light": fm.asset_light(f),
        "beta": risk.get("beta"),
        "vol": risk.get("vol"),
        "down_capture": risk.get("down_capture"),
        "adj_fcf_yield": val["adj_fcf_yield"],
        "ebit_ev": val["ebit_ev"],
        "fcf_yield": val["fcf_yield"],
        "fcf_latest_yield": val.get("fcf_latest_yield"),
    }, flags


Z_CLIP = 3.0


def _zscores(values: list[float | None], higher_better: bool) -> list[float | None]:
    """Each value's z-score among the known ones (how many standard deviations from their
    average, the blueprint's measure), clipped at +/-3 so one wild figure cannot swamp a pillar,
    and scaled to 0 to 100 (50 is average). Lower-is-better metrics are flipped. With fewer than
    two values, or no spread, everyone is average."""
    known = [(v, i) for i, v in enumerate(values) if v is not None and math.isfinite(v)]
    out: list[float | None] = [None] * len(values)
    if not known:
        return out
    mean = statistics.fmean(v for v, _ in known)
    sd = statistics.pstdev(v for v, _ in known) if len(known) > 1 else 0.0
    for v, i in known:
        z = 0.0 if sd < 1e-12 else (v - mean) / sd
        z = max(-Z_CLIP, min(Z_CLIP, z if higher_better else -z))
        out[i] = (z + Z_CLIP) / (2 * Z_CLIP) * 100
    return out


def rank(rows: list[dict], treasury: float | None) -> dict:
    """The ranking. rows: {symbol, name, sector, facts (reduced fundamentals or None), price,
    risk}. Returns {"ranked": [...], "excluded": [...]}: each ranked stock has its composite,
    pillars, metric values, the gatekeeper result and its place; each excluded one its reasons."""
    ranked: list[dict] = []
    excluded: list[dict] = []
    pool: list[dict] = []
    for r in rows:
        base = {"symbol": r["symbol"], "name": r.get("name"), "sector": r.get("sector")}
        if r.get("sector") in NOT_SCORED_SECTORS:
            excluded.append(
                {
                    **base,
                    "reasons": [
                        f"{r['sector']}: judged on capital ratios or regulated returns, "
                        "not the figures used here"
                    ],
                }
            )
            continue
        f = r.get("facts")
        if not f or not f.get("items"):
            excluded.append(
                {**base, "reasons": [r.get("note") or "No SEC filings found for this symbol"]}
            )
            continue
        note = fm.sic_conflict(f.get("sic"), f.get("sic_description"), r.get("sector"))
        if note and note not in (f.get("flags") or []):
            f = {**f, "flags": [*(f.get("flags") or []), note]}
        gaps = fm.missing_required(f)
        if gaps:
            excluded.append(
                {
                    **base,
                    "reasons": [f"Insufficient data: no {', '.join(gaps)}"],
                    "flags": f.get("flags"),
                }
            )
            continue
        fails, gaps = fm.checks(f)
        if fails:
            excluded.append({**base, "reasons": fails + gaps, "flags": f.get("flags")})
            continue
        if gaps:
            excluded.append(
                {
                    **base,
                    "reasons": ["Insufficient data: " + "; ".join(gaps)],
                    "flags": f.get("flags"),
                }
            )
            continue
        m, flags = metric_values(f, r.get("price"), r.get("risk") or {})
        pool.append({**base, "price": r.get("price"), "metrics": m, "flags": flags})
    by_sector: dict[str, list[dict]] = {}
    for p in pool:
        by_sector.setdefault(p["sector"] or "Unknown", []).append(p)
    for sector, members in by_sector.items():
        wide = len(members) < MIN_SECTOR
        group = pool if wide else members
        pcts: dict[str, dict[str, float | None]] = {}
        for metrics in METRICS.values():
            for key, hi in metrics:
                col = _zscores([g["metrics"].get(key) for g in group], hi)
                for g, v in zip(group, col, strict=True):
                    pcts.setdefault(g["symbol"], {})[key] = v
        for p in members:
            pillars: dict[str, float | None] = {}
            for pillar, metrics in METRICS.items():
                got = [pcts[p["symbol"]][k] for k, _ in metrics if pcts[p["symbol"]][k] is not None]
                # A pillar needs at least two of its metrics, or the stock is not rated.
                pillars[pillar] = statistics.fmean(got) if len(got) >= 2 else None
            if any(v is None for v in pillars.values()):
                missing = [PILLAR_NAMES[k] for k, v in pillars.items() if v is None]
                excluded.append(
                    {
                        "symbol": p["symbol"],
                        "name": p["name"],
                        "sector": p["sector"],
                        "reasons": [f"Not enough data to rate: {', '.join(missing)}"],
                        "flags": p["flags"],
                    }
                )
                continue
            composite = sum(WEIGHTS[k] * pillars[k] for k in WEIGHTS)
            ranked.append(
                {
                    "symbol": p["symbol"],
                    "name": p["name"],
                    "sector": p["sector"],
                    "price": p["price"],
                    "score": round(composite, 1),
                    "pillars": {k: round(v, 1) for k, v in pillars.items()},
                    "metrics": {k: p["metrics"].get(k) for k in p["metrics"]},
                    "ranked_against": "all stocks" if wide else sector,
                    "flags": p["flags"],
                }
            )
    ranked.sort(key=lambda x: (-x["score"], x["symbol"]))
    need = None if treasury is None else treasury + GATE_SPREAD
    # Only the best of the pack can become candidates: the top 30, or the top tenth of a small
    # universe (at least one). A cheap price never rescues a business that is not among them.
    quality_set = min(GATE_TOP, max(1, math.ceil(len(ranked) * QUALITY_SHARE)))
    for i, x in enumerate(ranked, 1):
        x["rank"] = i
        y = x["metrics"].get("fcf_yield")
        if need is None or y is None:
            price_ok = None
        else:
            price_ok = y >= need
        x["gate"] = {"pass": price_ok, "fcf_yield": y, "needed": need}
        x["top_quality"] = i <= quality_set
        x["candidate"] = bool(x["top_quality"] and price_ok)
    excluded.sort(key=lambda x: x["symbol"])
    return {"ranked": ranked, "excluded": excluded}


def weights(result: dict | None, top: int | None) -> dict[str, float]:
    """Each ranked stock's size against an equal share (Klarman: the best ideas count for more).
    The score above 50 (the average stock) sets it: a stock's weight is its excess over 50 as a
    share of the average excess among the `top` highest scores, held between 0.5 and 1.5. So the
    top-scoring names get up to half again an equal share and the weakest of the group about
    half. Empty without a ranking or a number of names; callers then use 1.0 for everyone."""
    ranked = (result or {}).get("ranked") or []
    if not top or not ranked:
        return {}
    best = sorted((x["score"] for x in ranked if x.get("score") is not None), reverse=True)[:top]
    mean = sum(max(v - 50.0, 0.0) for v in best) / len(best) if best else 0.0
    if mean <= 0:
        return {}
    return {
        x["symbol"]: round(min(max((x["score"] - 50.0) / mean, 0.5), 1.5), 3)
        for x in ranked
        if x.get("score") is not None
    }


def _target_pct(per: dict, alloc: dict, m: float) -> float | None:
    """A name's target share of the stock holdings: the middle of its band, scaled by its
    score weight, over the stock target."""
    target = alloc.get("stock_target") or 0.0
    if not target or not per.get("high"):
        return None
    return round((per["low"] + per["high"]) / 2 * m / target, 4)


def _is_gap(reasons: list[str]) -> bool:
    """A stock left out for want of figures, not for failing a check."""
    text = " ".join(reasons)
    return any(k in text for k in ("Insufficient data", "No SEC filings", "Not enough data"))


def candidates_view(result: dict | None, alloc: dict, held: dict[str, float]) -> dict:
    """The saved ranking read for one account: who is a candidate, who is top quality but dear
    (wait for the price), whole shares the per-name band buys at today's price, and the names
    left out for want of figures. Reads only; nothing here buys.

    alloc: the allocator's result for the account; held: shares of each stock the account
    holds (the Core list you keep)."""
    result = result or {"ranked": [], "excluded": []}
    per = alloc.get("per_name") or {}
    limits = alloc.get("name_limits") or {}
    w = weights(result, (alloc.get("names") or {}).get("max"))
    out = {"candidates": [], "waiting": [], "others": [], "insufficient": [], "failed": []}
    for x in result["ranked"]:
        if not x.get("top_quality"):
            gate = x.get("gate") or {}
            out["others"].append(
                {
                    "rank": x["rank"],
                    "symbol": x["symbol"],
                    "name": x.get("name"),
                    "sector": x.get("sector"),
                    "score": x["score"],
                    "fcf_yield": gate.get("fcf_yield"),
                    "needed": gate.get("needed"),
                    "price_ok": gate.get("pass"),
                }
            )
            continue
        price = x.get("price")
        notes = list(x.get("flags") or [])
        sizing = None
        if price and per.get("high"):
            m = w.get(x["symbol"], 1.0)
            hi, lo = math.floor(per["high"] * m / price), math.floor(per["low"] * m / price)
            sizing = {
                "shares_low": lo,
                "shares_high": hi,
                "dollars_high": round(hi * price, 2),
                "weight": m,
                "target_pct": _target_pct(per, alloc, m),
            }
            if hi < 1:
                notes.append("unaffordable at this account size")
        owned = held.get(x["symbol"], 0.0)
        if owned and price and limits.get("no_buy") and owned * price >= limits["no_buy"]:
            notes.append("at the single-name cap: no new buying")
        row = {
            "rank": x["rank"],
            "symbol": x["symbol"],
            "name": x.get("name"),
            "sector": x.get("sector"),
            "score": x["score"],
            "price": price,
            "fcf_yield": (x.get("gate") or {}).get("fcf_yield"),
            "needed": (x.get("gate") or {}).get("needed"),
            "owned": owned,
            "sizing": sizing,
            "notes": notes,
        }
        out["candidates" if x.get("candidate") else "waiting"].append(row)
    for e in result["excluded"]:
        if _is_gap(e["reasons"]) or any("successor" in f for f in e.get("flags") or []):
            out["insufficient"].append(
                {
                    "symbol": e["symbol"],
                    "name": e.get("name"),
                    "sector": e.get("sector"),
                    "reasons": e["reasons"],
                    "flags": e.get("flags") or [],
                }
            )
        else:
            out["failed"].append(
                {
                    "symbol": e["symbol"],
                    "name": e.get("name"),
                    "sector": e.get("sector"),
                    "reasons": e["reasons"],
                }
            )
    return out


def holdings_view(
    core: dict[str, float],
    held: dict[str, float],
    prices: dict[str, float | None],
    result: dict | None,
    alloc: dict,
    st: dict,
    covered: dict[str, float] | None = None,
) -> dict:
    """The account's Core holdings (the long shares it holds) read against the plan:
    value, weight, where each sits against the per-name band and the caps, whole shares to add
    or trim, how the last ranking sees it, and the account-level flags (too few names or
    sectors, over target). Reads only; nothing here buys or sells.

    core: symbols and shares to read (the API passes what the account holds); held: long shares
    the account really holds; prices: last prices; result: the saved ranking; alloc: the
    allocator's result; st: the account's Core settings; covered: shares with covered calls."""
    result = result or {"ranked": [], "excluded": []}
    ranked = {x["symbol"]: x for x in result["ranked"]}
    left_out = {x["symbol"]: x for x in result["excluded"]}
    nlv = alloc.get("nlv") or 0.0
    target = alloc.get("gross_target") or 0.0
    per = alloc.get("per_name") or {}
    limits = alloc.get("name_limits") or {}
    w = weights(result, (alloc.get("names") or {}).get("max"))
    rows, warnings, sectors = [], [], set()
    total = 0.0
    for sym in sorted(core):
        shares, price = core[sym], prices.get(sym)
        have = held.get(sym, 0.0)
        value = shares * price if price else None
        total += value or 0.0
        notes: list[str] = []
        if have < shares:
            notes.append(
                f"your list says {shares:g} shares, the account holds {have:g}"
                if have
                else f"your list says {shares:g} shares, the account holds none"
            )
        cov = min((covered or {}).get(sym, 0.0), have)
        if cov:
            notes.append(
                f"{cov:g} of {have:g} shares have covered calls written; {have - cov:g} uncovered"
            )
        status, add_low, add_high, trim = None, None, None, None
        screened = sym in ranked or sym in left_out
        fund = (alloc.get("index") or {}).get("symbol") == sym
        if fund:
            ix = alloc["index"]
            notes.append(
                f"index fund: {ix['share']:.0%} of Core Stocks is {ix['target']:,.0f}, "
                f"held {ix['held']:,.0f}"
                if ix["on"]
                else "index fund (the fund setting is off): left alone, no bands or caps"
            )
        elif not screened:
            notes.append("not screened (a fund or an unranked stock): bands and caps not applied")
        if screened and value is not None and per.get("high") and nlv:
            if limits.get("trim") and value >= limits["trim"]:
                status = "trim"
                trim = math.ceil((value - limits["trim"]) / price)
                notes.append(f"over the {limits['trim']:,.0f} hard cap: trim {trim} shares")
            elif limits.get("no_buy") and value >= limits["no_buy"]:
                status = "no_buy"
                notes.append("at the single-name cap: no new buying")
            elif value < per["low"] * w.get(sym, 1.0):
                m = w.get(sym, 1.0)
                status = "below"
                add_low = math.ceil((per["low"] * m - value) / price)
                add_high = math.floor((per["high"] * m - value) / price)
            elif value <= per["high"] * w.get(sym, 1.0):
                status = "in"
            else:
                status = "above"
        seen = ranked.get(sym)
        out = left_out.get(sym)
        if seen:
            screen = f"ranked #{seen['rank']}, score {seen['score']:g}"
            sector = seen.get("sector")
        elif out:
            why = "; ".join(out["reasons"])
            if _is_gap(out["reasons"]):
                screen = why if why.startswith("Insufficient data") else f"Insufficient data: {why}"
            else:
                screen = f"fails a hard check: {why}"
            sector = out.get("sector")
        else:
            screen, sector = "not in the last ranking", None
        if sector:
            sectors.add(sector)
        rows.append(
            {
                "symbol": sym,
                "name": (seen or out or {}).get("name"),
                "sector": sector,
                "shares": shares,
                "held": have,
                "price": price,
                "value": None if value is None else round(value, 2),
                "pct_nlv": round(value / nlv, 4) if value is not None and nlv else None,
                "pct_target": round(value / target, 4) if value is not None and target else None,
                "target_pct": _target_pct(per, alloc, w.get(sym, 1.0)) if sym in ranked else None,
                "status": status,
                "add_to_band": None if add_low is None else {"low": add_low, "high": add_high},
                "trim_shares": trim,
                "screen": screen,
                "notes": notes,
            }
        )
    n = len(rows)
    if n and n < st.get("names_min", 10):
        warnings.append(
            f"{n} {'name' if n == 1 else 'names'}; the plan holds at least "
            f"{st.get('names_min', 10)} (a small account may use the index fund instead)"
        )
    if n > st.get("names_max", 15):
        warnings.append(f"{n} names; the plan holds at most {st.get('names_max', 15)}")
    if n and len(sectors) < 5:
        warnings.append(
            f"{len(sectors)} {'sector' if len(sectors) == 1 else 'sectors'} known across {n} "
            f"{'name' if n == 1 else 'names'}; the plan wants at least 5"
            + (" (rank the universe to fill in sectors)" if len(sectors) < n else "")
        )
    if target and total > target:
        warnings.append(
            f"Core Stocks holds {total:,.0f}, over its {target:,.0f} target: "
            "no new buying until it is back inside"
        )
    return {
        "holdings": rows,
        "total": round(total, 2),
        "names": n,
        "sectors": len(sectors),
        "gross_target": target,
        "warnings": warnings,
    }


def clean(obj):
    """JSON-safe: infinities and NaN become None."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean(v) for v in obj]
    return obj


# --- the service ----------------------------------------------------------------------------


def parse_symbols(text: str) -> list[str]:
    """Symbols from free text (spaces, commas, lines), upper-cased, in order, once each."""
    out: list[str] = []
    for tok in (text or "").replace(",", " ").split():
        sym = tok.strip().upper()
        if sym and sym not in out and len(sym) <= 10:
            out.append(sym)
    return out


class CoreRanker:
    """Reads the universe's inputs and keeps the latest ranking."""

    SEC_PAUSE_S = 0.15  # SEC allows ten requests a second; stay well under

    def __init__(self, store, source, fundamentals, universe, clock=time.time):
        self.store = store
        self.source = source
        self.fund = fundamentals
        self.uni = universe
        self.clock = clock
        self.progress = {"done": 0, "total": 0}
        self.error: str | None = None
        self.task: asyncio.Task | None = None

    async def universe(self, fetch: bool = False) -> dict:
        """The Core Universe: your settings, who will be read, who was left out by sector."""
        s = await self.uni.settings()
        m = await self.uni.members(fetch)
        return {
            "settings": s,
            "available": {k: v[0] for k, v in universe_mod.INDEXES.items()},
            "loaded": m["loaded"],
            "symbols": [x["symbol"] for x in m["symbols"]],
            "members": m["symbols"],
            "dropped": m["dropped"],
            "total": m["total"],
        }

    async def view(self) -> dict:
        saved = await self.store.get_setting(SCORES_KEY) or {}
        running = self.task is not None and not self.task.done()
        uni = await self.universe()
        uni.pop("members")
        return {
            "universe": uni,
            "result": saved.get("result"),
            "at": saved.get("at"),
            "treasury": saved.get("treasury"),
            "running": running,
            "progress": self.progress,
            "error": None if running else self.error,
        }

    def start(self) -> None:
        if self.task is not None and not self.task.done():
            return
        self.error = None
        self.progress = {"done": 0, "total": 0}

        async def go():
            try:
                await self.run()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.exception("Core ranking failed")
                self.error = f"{type(e).__name__}: {e}"[:300]

        self.task = asyncio.create_task(go())

    async def run(self) -> dict:
        uni = await self.universe(fetch=True)
        symbols = uni["symbols"]
        gics = {m["symbol"]: m["sector"] for m in uni["members"]}
        self.progress = {"done": 0, "total": len(symbols)}
        if symbols:
            # SEC's ticker list is needed for every stock: if it cannot be read, stop here with
            # SEC's own answer rather than asking again for each of them.
            await self.fund.cik(symbols[0])
        treasury = await self.fund.treasury_10y()
        quotes = await self.source.quotes(symbols) if symbols else {}
        bench = await self.source.daily_closes(BENCH, HISTORY_DAYS)
        rows = []
        for i, sym in enumerate(symbols):
            self.progress = {"done": i, "total": len(symbols)}
            note = None
            try:
                facts = await self.fund.facts(sym)
            except Exception as e:  # one symbol's failure never stops the rest
                facts, note = None, f"SEC read failed: {type(e).__name__}: {e}"
            await asyncio.sleep(self.SEC_PAUSE_S)
            price = (((quotes.get(sym) or {}).get("quote")) or {}).get("lastPrice")
            risk: dict = {}
            if facts:
                try:
                    risk = risk_figures(await self.source.daily_closes(sym, HISTORY_DAYS), bench)
                except Exception as e:
                    log.warning("Core: price history for %s failed: %s", sym, e)
            row = {
                "symbol": sym,
                "name": (facts or {}).get("name"),
                "sector": gics.get(sym),
                "facts": facts,
                "price": price,
                "risk": risk,
                "note": note,
            }
            rows.append(row)
        result = clean(rank(rows, (treasury or {}).get("yield")))
        self.progress = {"done": len(symbols), "total": len(symbols)}
        await self.store.set_setting(
            SCORES_KEY, {"result": result, "at": self.clock(), "treasury": treasury}
        )
        return result
