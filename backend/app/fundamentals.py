"""Company fundamentals for the core stock lens, from SEC EDGAR (free, no key), and the
10-year Treasury yield from the Treasury's own yield-curve file.

EDGAR's "company facts" file holds every figure a company has filed in XBRL. Each is reduced
here to one value per fiscal year (annual reports only), for the handful of line items the
Buffett rules need. The reduced series is small, so it is cached in the settings table and read
again once a quarter. A line item a company never filed is simply missing; the metrics then say
"no data" and the stock is left out rather than guessed.

Only ticker symbols (and the CIK number they map to) are ever sent. SEC asks that a client say
who it is: set SEC_USER_AGENT (for example "Your Name your@email") on the server. Without it a
generic client name is sent.
"""

import csv
import io
import logging
import math
import os
import statistics
import time
from datetime import date, datetime

import httpx

log = logging.getLogger(__name__)

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
TREASURY_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
    "&field_tdr_date_value={year}&page&_format=csv"
)
CACHE_PREFIX = "fund:"
TICKERS_KEY = "fund_tickers"
CIK_OVERRIDE_KEY = "fund_cik"
TREASURY_KEY = "fund_treasury"
FACTS_MAX_AGE_S = 90 * 24 * 3600  # re-read once a quarter
TREASURY_MAX_AGE_S = 12 * 3600
YEARS_KEPT = 11  # ten full years and the one in progress

# Line items: the first concept a company filed wins. kind: "flow" (a year's total) or
# "instant" (a balance at year end).
CONCEPTS: dict[str, tuple[str, list[str]]] = {
    "revenue": (
        "flow",
        [
            "Revenues",
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "SalesRevenueNet",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
        ],
    ),
    "cost_of_revenue": ("flow", ["CostOfRevenue", "CostOfGoodsAndServicesSold"]),
    "gross_profit": ("flow", ["GrossProfit"]),
    "operating_income": ("flow", ["OperatingIncomeLoss"]),
    "net_income": ("flow", ["NetIncomeLoss", "ProfitLoss"]),
    "pretax_income": (
        "flow",
        [
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        ],
    ),
    "operating_cash_flow": (
        "flow",
        [
            "NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        ],
    ),
    "capex": (
        "flow",
        ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    ),
    "depreciation": (
        "flow",
        ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "Depreciation"],
    ),
    "interest_expense": (
        "flow",
        ["InterestExpense", "InterestExpenseDebt", "InterestExpenseNonoperating"],
    ),
    "rd_expense": (
        "flow",
        [
            "ResearchAndDevelopmentExpense",
            "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
        ],
    ),
    "sga_expense": ("flow", ["SellingGeneralAndAdministrativeExpense"]),
    "diluted_shares": (
        "flow",
        [
            "WeightedAverageNumberOfDilutedSharesOutstanding",
            "WeightedAverageNumberOfSharesOutstandingBasic",
        ],
    ),
    "assets": ("instant", ["Assets"]),
    "equity": (
        "instant",
        [
            "StockholdersEquity",
            "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        ],
    ),
    "ppe_net": ("instant", ["PropertyPlantAndEquipmentNet"]),
    "cash": (
        "instant",
        ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsAndShortTermInvestments"],
    ),
    "long_debt": (
        "instant",
        ["LongTermDebt", "LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"],
    ),
    "short_debt": ("instant", ["LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings"]),
}


def _day(s: str) -> date:
    return datetime.strptime(s[:10], "%Y-%m-%d").date()


def reduce_facts(raw: dict) -> dict:
    """One value per fiscal year for each line item, from a company-facts file:
    {"name", "items": {item: {"2023": value}}, "filed": {item: {"2023": "2024-02-01"}},
    "flags": [...]}. Annual reports (form 10-K, fiscal year period) only; where a year was
    filed twice, the latest filing wins and its date is kept. Flags say where the figures needed
    a workaround (CORE-PLAN section 4)."""
    facts = (raw.get("facts") or {}).get("us-gaap") or {}
    items: dict[str, dict[str, float]] = {}
    filed_on: dict[str, dict[str, str]] = {}
    flags: list[str] = []
    for item, (kind, names) in CONCEPTS.items():
        found: list[tuple[dict[str, float], dict[str, str]]] = []
        for name in names:
            units = (facts.get(name) or {}).get("units") or {}
            rows = units.get("USD") or units.get("shares") or []
            best: dict[str, tuple[str, float]] = {}  # fiscal year-end date -> (filed, value)
            for r in rows:
                if r.get("form") not in ("10-K", "10-K/A") or r.get("fp") != "FY":
                    continue
                end, val = r.get("end"), r.get("val")
                if not end or val is None:
                    continue
                if kind == "flow":
                    start = r.get("start")
                    if not start or not 340 <= (_day(end) - _day(start)).days <= 380:
                        continue
                filed = r.get("filed") or ""
                if end not in best or filed >= best[end][0]:
                    best[end] = (filed, float(val))
            if best:
                # Keyed by the year the fiscal year ends in (a late-January end counts as
                # the year before).
                out: dict[str, float] = {}
                dates: dict[str, str] = {}
                for e in sorted(best):
                    d = _day(e)
                    year = d.year - 1 if d.month == 1 or (d.month == 2 and d.day <= 7) else d.year
                    out[str(year)] = best[e][1]
                    dates[str(year)] = best[e][0]
                found.append((out, dates))
        if not found:
            continue
        # The tag filed most recently wins (companies change tags); a year only an older tag
        # has fills in for flows (a balance's tags mean different things, so never mixed).
        found.sort(key=lambda o: (max(o[0]), len(o[0])), reverse=True)
        merged, dates = dict(found[0][0]), dict(found[0][1])
        mixed = False
        if kind == "flow":
            for other, other_dates in found[1:]:
                for y, v in other.items():
                    if y not in merged:
                        merged[y], dates[y] = v, other_dates[y]
                        mixed = True
        if mixed and item == "diluted_shares":
            flags.append("mixed share tags")
        keep = sorted(merged)[-YEARS_KEPT:]
        items[item] = {y: merged[y] for y in keep}
        filed_on[item] = {y: dates[y] for y in keep}
    # No operating income line (oil producers and some others): EBIT is pre-tax income plus
    # interest expense.
    if "operating_income" not in items and "pretax_income" in items:
        interest = items.get("interest_expense", {})
        items["operating_income"] = {
            y: v + abs(interest.get(y, 0.0)) for y, v in items["pretax_income"].items()
        }
        filed_on["operating_income"] = filed_on["pretax_income"]
        flags.append("EBIT approximated")
    return {"name": raw.get("entityName"), "items": items, "filed": filed_on, "flags": flags}


def merge_registrants(parts: list[dict]) -> dict:
    """Facts of a company and its predecessor registrants (oldest first) as one: a year in
    several takes the newest registrant's figure."""
    out = {"name": parts[-1].get("name"), "items": {}, "filed": {}, "flags": []}
    for part in parts:
        for key in ("items", "filed"):
            for item, series in (part.get(key) or {}).items():
                out[key].setdefault(item, {}).update(series)
        out["flags"] += [f for f in part.get("flags", []) if f not in out["flags"]]
    for item in out["items"]:
        keep = sorted(out["items"][item])[-YEARS_KEPT:]
        out["items"][item] = {y: out["items"][item][y] for y in keep}
        out["filed"][item] = {y: out["filed"][item][y] for y in keep if y in out["filed"][item]}
    if len(parts) > 1:
        out["flags"].append("predecessor registrant merged")
    return out


def _series(f: dict, item: str) -> dict[str, float]:
    return (f.get("items") or {}).get(item) or {}


def _years(f: dict, *needed: str, last: int | None = None) -> list[str]:
    """Fiscal years in which every named item exists, oldest first (the last few, if asked)."""
    sets = [set(_series(f, n)) for n in needed]
    common = sorted(set.intersection(*sets)) if sets else []
    return common[-last:] if last else common


def _debt(f: dict, y: str) -> float:
    return _series(f, "long_debt").get(y, 0.0) + _series(f, "short_debt").get(y, 0.0)


def free_cash_flow(f: dict) -> dict[str, float]:
    """Operating cash flow less capital spending, by year."""
    ocf, capex = _series(f, "operating_cash_flow"), _series(f, "capex")
    return {y: ocf[y] - abs(capex[y]) for y in ocf if y in capex}


def fcf_positive_years(f: dict, of: int = 10) -> tuple[int, int]:
    """(years with positive free cash flow, years known) among the last `of`."""
    fcf = free_cash_flow(f)
    ys = sorted(fcf)[-of:]
    return sum(1 for y in ys if fcf[y] > 0), len(ys)


def dilution_per_year(f: dict, years: int = 5) -> float | None:
    """Annualised growth of the diluted share count over the last `years`, or None."""
    sh = _series(f, "diluted_shares")
    ys = sorted(sh)
    if len(ys) < 2:
        return None
    ys = ys[-(years + 1) :]
    n = len(ys) - 1
    first, last = sh[ys[0]], sh[ys[-1]]
    if first <= 0 or last <= 0:
        return None
    return (last / first) ** (1 / n) - 1


def net_debt_to_ebitda(f: dict) -> float | None:
    """Latest year: (debt - cash) / (operating income + depreciation). None without the
    figures; a company with no positive EBITDA gets infinity, so it fails a limit."""
    ys = _years(f, "operating_income", "depreciation", "cash")
    if not ys:
        return None
    y = ys[-1]
    ebitda = _series(f, "operating_income")[y] + abs(_series(f, "depreciation")[y])
    net = _debt(f, y) - _series(f, "cash")[y]
    if net <= 0:
        return 0.0
    return math.inf if ebitda <= 0 else net / ebitda


def interest_coverage(f: dict) -> float | None:
    """Latest year: operating income / interest expense. No interest at all: infinity."""
    if not _series(f, "interest_expense"):
        return math.inf if _series(f, "operating_income") else None
    ys = _years(f, "operating_income", "interest_expense")
    if not ys:
        return None
    y = ys[-1]  # the latest year the company tagged both (some stop tagging interest)
    interest = abs(_series(f, "interest_expense")[y])
    return math.inf if interest == 0 else _series(f, "operating_income")[y] / interest


def roic_average(f: dict, years: int = 5) -> float | None:
    """Average of operating income after a 21% tax over invested capital (equity + debt - cash),
    for up to the last `years`."""
    out = []
    for y in _years(f, "operating_income", "equity", "cash", last=years):
        capital = _series(f, "equity")[y] + _debt(f, y) - _series(f, "cash")[y]
        if capital > 0:
            out.append(_series(f, "operating_income")[y] * 0.79 / capital)
    return statistics.fmean(out) if out else None


def _gross_profit(f: dict, y: str) -> float | None:
    gp = _series(f, "gross_profit")
    if y in gp:
        return gp[y]
    rev, cost = _series(f, "revenue"), _series(f, "cost_of_revenue")
    return rev[y] - cost[y] if y in rev and y in cost else None


def gross_profit_to_assets(f: dict) -> float | None:
    """Novy-Marx quality: gross profit / total assets, latest year."""
    for y in reversed(sorted(_series(f, "assets"))):
        gp = _gross_profit(f, y)
        if gp is not None:
            return gp / _series(f, "assets")[y]
    return None


def accruals_ratio(f: dict) -> float | None:
    """(Net income - operating cash flow) / total assets, latest year. Lower is better."""
    ys = _years(f, "net_income", "operating_cash_flow", "assets")
    if not ys:
        return None
    y = ys[-1]
    return (_series(f, "net_income")[y] - _series(f, "operating_cash_flow")[y]) / _series(
        f, "assets"
    )[y]


def gross_margin_stability(f: dict, years: int = 5) -> float | None:
    """Mean over standard deviation of the gross margin, last `years`. Higher is steadier."""
    rev = _series(f, "revenue")
    margins = []
    for y in sorted(rev)[-years:]:
        gp = _gross_profit(f, y)
        if gp is not None and rev[y] > 0:
            margins.append(gp / rev[y])
    if len(margins) < 3:
        return None
    sd = statistics.pstdev(margins)
    return statistics.fmean(margins) / sd if sd > 1e-9 else 100.0


def op_margin_stability(f: dict, years: int = 5) -> float | None:
    """Mean over standard deviation of the operating margin: the stand-in for gross margin
    stability where a company reports no cost of revenue."""
    rev, op = _series(f, "revenue"), _series(f, "operating_income")
    margins = [op[y] / rev[y] for y in sorted(set(rev) & set(op))[-years:] if rev[y] > 0]
    if len(margins) < 3:
        return None
    sd = statistics.pstdev(margins)
    return statistics.fmean(margins) / sd if sd > 1e-9 else 100.0


def op_income_to_assets(f: dict) -> float | None:
    """Operating income over total assets, latest year: the stand-in for gross profit over
    assets."""
    ys = _years(f, "operating_income", "assets")
    return _series(f, "operating_income")[ys[-1]] / _series(f, "assets")[ys[-1]] if ys else None


# Inputs every company needs for any score at all (CORE-PLAN section 4, rule 1).
REQUIRED = ["revenue", "operating_cash_flow", "capex", "assets", "equity", "diluted_shares"]


def missing_required(f: dict) -> list[str]:
    return [n for n in REQUIRED if not _series(f, n)]


def ratio_to_revenue(f: dict, item: str) -> float | None:
    """An expense over revenue, latest year both exist."""
    rev, num = _series(f, "revenue"), _series(f, item)
    ys = sorted(set(rev) & set(num))
    return num[ys[-1]] / rev[ys[-1]] if ys and rev[ys[-1]] > 0 else None


def gross_margin(f: dict) -> float | None:
    rev = _series(f, "revenue")
    for y in reversed(sorted(rev)):
        gp = _gross_profit(f, y)
        if gp is not None and rev[y] > 0:
            return gp / rev[y]
    return None


def asset_light(f: dict) -> float | None:
    """Revenue / net property, plant and equipment, latest year. Higher is lighter."""
    ys = _years(f, "revenue", "ppe_net")
    if not ys:
        return None
    ppe = _series(f, "ppe_net")[ys[-1]]
    return _series(f, "revenue")[ys[-1]] / ppe if ppe > 0 else None


NORMAL_YEARS = 5


def valuation(f: dict, price: float | None) -> dict:
    """Yields at a price: free cash flow yield (on the market value), the R&D-adjusted yield
    and EBIT over enterprise value. The enterprise value is the diluted share count at the
    price plus net debt (latest year)."""
    out = {"fcf_yield": None, "adj_fcf_yield": None, "ebit_ev": None, "ev": None}
    sh = _series(f, "diluted_shares")
    fcf = free_cash_flow(f)
    if not price or not sh or not fcf:
        return out
    y = sorted(sh)[-1]
    ev = price * sh[y] + _debt(f, y) - _series(f, "cash").get(y, 0.0)
    if ev <= 0:
        return out
    fy = sorted(fcf)[-1]
    out["ev"] = ev
    # Through the cycle: the lower of the latest year and the average of the last five, so a
    # peak year (a memory maker's, a miner's) cannot make a stock look cheap.
    recent = [fcf[k] for k in sorted(fcf)[-NORMAL_YEARS:]]
    normal = min(fcf[fy], statistics.fmean(recent))
    out["fcf_latest_yield"] = fcf[fy] / (price * sh[y])
    out["fcf_yield"] = normal / (price * sh[y])
    out["adj_fcf_yield"] = (normal + abs(_series(f, "rd_expense").get(fy, 0.0))) / ev
    op = _series(f, "operating_income")
    if fy in op:
        out["ebit_ev"] = op[fy] / ev
    return out


# The blueprint's hard exclusions.
EXCLUSIONS = {
    "max_net_debt_ebitda": 2.0,
    "min_interest_coverage": 8.0,
    "min_fcf_years": 8,
    "max_dilution": 0.02,
}


def exclusions(f: dict, limits: dict | None = None) -> list[str]:
    """Why a company fails the baseline safety checks; empty when it passes. A check whose
    figures are missing is a failure too (no data is not a pass)."""
    lim = {**EXCLUSIONS, **(limits or {})}
    why = []
    nd = net_debt_to_ebitda(f)
    if nd is None:
        why.append("Net debt / EBITDA: no data")
    elif nd > lim["max_net_debt_ebitda"]:
        why.append(f"Net debt / EBITDA {nd:.1f} is over {lim['max_net_debt_ebitda']:g}")
    ic = interest_coverage(f)
    if ic is None:
        why.append("Interest coverage: no data")
    elif ic < lim["min_interest_coverage"]:
        why.append(f"Interest coverage {ic:.1f} is under {lim['min_interest_coverage']:g}")
    pos, known = fcf_positive_years(f)
    if known < lim["min_fcf_years"]:
        why.append(f"Free cash flow: only {known} years of data")
    elif pos < lim["min_fcf_years"]:
        why.append(
            f"Free cash flow positive in {pos} of {known} years; {lim['min_fcf_years']} needed"
        )
    dil = dilution_per_year(f)
    if dil is None:
        why.append("Share count: no data")
    elif dil > lim["max_dilution"]:
        why.append(f"Shares grew {dil:.1%} a year, over {lim['max_dilution']:.0%}")
    return why


def parse_treasury(text: str) -> tuple[str, float] | None:
    """The newest 10-year yield (as a fraction, 0.0504 for 5.04%) and its date, from the
    Treasury's yield-curve CSV."""
    best: tuple[date, float] | None = None
    for row in csv.DictReader(io.StringIO(text)):
        try:
            d = datetime.strptime(row["Date"], "%m/%d/%Y").date()
            v = float(row["10 Yr"]) / 100
        except (KeyError, ValueError, TypeError):
            continue
        if best is None or d > best[0]:
            best = (d, v)
    return None if best is None else (best[0].isoformat(), best[1])


# Registrants that changed: oldest first. SEC's ticker file points at the newest, whose history
# starts at the reorganisation (ExxonMobil Holdings Corp became the public parent in 2026).
PREDECESSORS = {"XOM": [34088, 2115436]}


def _norm(symbol: str) -> str:
    """A symbol as SEC's ticker list writes it (BRK-B)."""
    return symbol.upper().replace("/", "-").replace(".", "-")


def _page_title(resp: httpx.Response) -> str:
    """What SEC's refusal page says, as one short line (its HTML title)."""
    text = resp.text or ""
    a, b = text.lower().find("<title>"), text.lower().find("</title>")
    title = text[a + 7 : b].strip() if 0 <= a < b else text.strip()[:80]
    return " ".join(title.split())[:100]


def agent_state() -> str:
    """Whether SEC_USER_AGENT reached the app, for error messages (never its value)."""
    return (
        "SEC_USER_AGENT is set" if os.environ.get("SEC_USER_AGENT") else "SEC_USER_AGENT is not set"
    )


def _agent() -> str:
    return os.environ.get("SEC_USER_AGENT") or "TradingApp research client"


class Fundamentals:
    """Reads and caches company facts and the Treasury yield. store: the settings store."""

    def __init__(self, store, client: httpx.AsyncClient | None = None, clock=time.time):
        self.store = store
        self.client = client
        self.clock = clock

    async def _get(self, url: str, sec: bool = True) -> httpx.Response:
        headers = {"User-Agent": _agent(), "Accept-Encoding": "gzip"} if sec else {}
        if self.client is not None:
            return await self.client.get(url, headers=headers)
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
            return await c.get(url, headers=headers)

    async def cik(self, symbol: str) -> int | None:
        """A symbol's CIK from SEC's ticker list (read once a week)."""
        symbol = _norm(symbol)
        cache = await self.store.get_setting(TICKERS_KEY) or {}
        if not cache.get("map") or self.clock() - cache.get("at", 0) > 7 * 24 * 3600:
            resp = await self._get(TICKERS_URL)
            if resp.status_code >= 300:
                if cache.get("map"):
                    return cache["map"].get(symbol)
                raise RuntimeError(
                    f"SEC's ticker list answered HTTP {resp.status_code} "
                    f"({_page_title(resp)}); {agent_state()} in the app. SEC wants every client "
                    "to say who it is (SEC_USER_AGENT=Your Name your@email in the server's .env, "
                    "then restart the app); a title of rate limit means too many requests too "
                    "fast, so try again in a few minutes. You can also enter a CIK by hand."
                )
            data = resp.json()
            cache = {
                "at": self.clock(),
                "map": {
                    _norm(v["ticker"]): int(v["cik_str"]) for v in data.values() if v.get("ticker")
                },
            }
            await self.store.set_setting(TICKERS_KEY, cache)
        return cache["map"].get(symbol)

    async def ciks(self, symbol: str) -> tuple[list[int], bool]:
        """The registrants whose filings make up a symbol's history, oldest first, and whether
        they were set by hand (or by the built-in table) rather than from SEC's ticker list."""
        symbol = _norm(symbol)
        manual = await self.store.get_setting(CIK_OVERRIDE_KEY) or {}
        chain = manual.get(symbol) or PREDECESSORS.get(symbol)
        if chain:
            return [int(c) for c in (chain if isinstance(chain, list) else [chain])], True
        cik = await self.cik(symbol)
        return ([] if cik is None else [cik]), False

    async def set_cik(self, symbol: str, cik: int, earlier: list[int] | None = None) -> None:
        """Pins a symbol's registrants: any earlier ones (oldest first), then the current."""
        manual = await self.store.get_setting(CIK_OVERRIDE_KEY) or {}
        manual[_norm(symbol)] = [int(c) for c in (earlier or [])] + [int(cik)]
        await self.store.set_setting(CIK_OVERRIDE_KEY, manual)

    async def facts(self, symbol: str, force: bool = False) -> dict | None:
        """The reduced facts for a symbol, from the cache when under a quarter old. None when
        SEC has no company for the symbol (an ETF, a new listing)."""
        key = CACHE_PREFIX + symbol.upper()
        cached = await self.store.get_setting(key)
        if cached and not force and self.clock() - cached.get("at", 0) < FACTS_MAX_AGE_S:
            return cached
        ciks, pinned = await self.ciks(symbol)
        if not ciks:
            return None
        parts = []
        for cik in ciks:
            resp = await self._get(FACTS_URL.format(cik=cik))
            if resp.status_code == 404:
                continue
            if resp.status_code >= 300:
                if cached:
                    return cached  # the old figures beat none
                raise RuntimeError(
                    f"SEC company facts for {symbol}: HTTP {resp.status_code} "
                    f"({_page_title(resp)}); {agent_state()}"
                )
            parts.append(reduce_facts(resp.json()))
        if not parts:
            return None
        merged = merge_registrants(parts) if len(parts) > 1 else parts[0]
        known = len(free_cash_flow(merged))
        if not pinned and known < 10:
            merged["flags"].append("possible successor registrant, check the predecessor CIK")
        out = {**merged, "at": self.clock(), "cik": ciks[-1]}
        await self.store.set_setting(key, out)
        return out

    async def treasury_10y(self) -> dict | None:
        """{"date": ..., "yield": 0.0504}: the newest 10-year Treasury yield."""
        cached = await self.store.get_setting(TREASURY_KEY)
        if cached and self.clock() - cached.get("at", 0) < TREASURY_MAX_AGE_S:
            return cached
        year = datetime.fromtimestamp(self.clock()).year
        resp = await self._get(TREASURY_URL.format(year=year), sec=False)
        parsed = parse_treasury(resp.text) if resp.status_code < 300 else None
        if parsed is None:
            return cached
        out = {"date": parsed[0], "yield": parsed[1], "at": self.clock()}
        await self.store.set_setting(TREASURY_KEY, out)
        return out
