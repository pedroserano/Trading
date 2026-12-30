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
from datetime import UTC, date, datetime

import httpx

log = logging.getLogger(__name__)

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
TREASURY_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
    "&field_tdr_date_value={year}&page&_format=csv"
)
# The number is the version of the reduction below: raised when its rules change, so saved
# companies are read again.
CACHE_PREFIX = "fund3:"
TICKERS_KEY = "fund_tickers"
CIK_OVERRIDE_KEY = "fund_cik"
TREASURY_KEY = "fund_treasury"
FACTS_MAX_AGE_S = 90 * 24 * 3600  # entries saved before the next-filing rule: a quarter
# Annual figures change only when a company files its next 10-K, about a year after the last.
# A saved company is kept until just before then (11 months after its latest filing), then read
# again; if nothing new has been filed, it is checked again a week later.
NEXT_FILING_AFTER_S = 330 * 24 * 3600
RECHECK_S = 7 * 24 * 3600
TREASURY_MAX_AGE_S = 12 * 3600
YEARS_KEPT = 11  # ten full years and the one in progress

# Tags tried only when the ones above stopped short of the company's latest year (a company
# that moved to another tag): cash then includes restricted cash, interest is the cash paid.
# Raise when the reading of SEC's facts improves (more tags, new rules): figures saved by an
# older reading are fetched and read again, not kept until the company's next 10-K.
PARSER_VERSION = 2

FALLBACKS: dict[str, list[str]] = {
    "cash": ["CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "interest_expense": [
        "InterestAndDebtExpense",
        "InterestExpenseLongTermDebt",
        "InterestExpenseDebt",
        "InterestPaidNet",
    ],
}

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
        [
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
            "PaymentsToAcquireOtherPropertyPlantAndEquipment",
            "PaymentsForCapitalImprovements",
            "PaymentsToAcquireOilAndGasPropertyAndEquipment",
            "PaymentsToExploreAndDevelopOilAndGasProperties",
        ],
    ),
    "depreciation": (
        "flow",
        [
            "DepreciationDepletionAndAmortization",
            "DepreciationAndAmortization",
            "Depreciation",
            "DepreciationAmortizationAndAccretionNet",
        ],
    ),
    "sbc": ("flow", ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"]),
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


def _fy_year(end: str) -> int:
    """The fiscal year a period end belongs to (a late-January or early-February end counts as
    the year before)."""
    d = _day(end)
    return d.year - 1 if d.month == 1 or (d.month == 2 and d.day <= 7) else d.year


def _one_tag(facts: dict, name: str, kind: str):
    """(by year, filed dates) of one concept's annual figures, or None. A year filed twice takes
    the latest filing."""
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
    if not best:
        return None
    out: dict[str, float] = {}
    dates: dict[str, str] = {}
    for e in sorted(best):
        year = str(_fy_year(e))
        out[year] = best[e][1]
        dates[year] = best[e][0]
    return out, dates


def _reduce_tags(facts: dict, names: list[str], kind: str):
    """One concept over its tags: the tag filed most recently wins (companies change tags); a
    year only an older tag has fills in for flows (a balance's tags mean different things, so
    never mixed). (by year, filed dates, mixed) or None."""
    found = [r for r in (_one_tag(facts, n, kind) for n in names) if r is not None]
    if not found:
        return None
    found.sort(key=lambda o: (max(o[0]), len(o[0])), reverse=True)
    merged, dates = dict(found[0][0]), dict(found[0][1])
    mixed = False
    if kind == "flow":
        for other, other_dates in found[1:]:
            for y, v in other.items():
                if y not in merged:
                    merged[y], dates[y] = v, other_dates[y]
                    mixed = True
    return merged, dates, mixed


def _ratios(by_filing: dict[str, dict[str, float]], filed_of: dict[str, str]) -> dict[str, float]:
    """Year-over-year ratios inside each filing; the latest filing wins a year."""
    best: dict[str, tuple[str, float]] = {}  # fiscal year -> (filed, ratio)
    for acc, ends in by_filing.items():
        for end, val in ends.items():
            prior = [e for e in ends if 350 <= (_day(end) - _day(e)).days <= 380 and ends[e] > 0]
            if not prior:
                continue
            year = str(_fy_year(end))
            if year not in best or filed_of[acc] >= best[year][0]:
                best[year] = (filed_of[acc], val / ends[prior[0]])
    return {y: v[1] for y, v in best.items()}


def _annual_rows(rows: list[dict], unit_ok=lambda v: v > 0):
    """(accn, end, value, filed) for fiscal-year duration rows of 10-Ks."""
    for r in rows:
        if r.get("form") not in ("10-K", "10-K/A") or r.get("fp") != "FY":
            continue
        start, end, val, acc = r.get("start"), r.get("end"), r.get("val"), r.get("accn")
        if not (start and end and acc) or val is None or not unit_ok(val):
            continue
        if not 340 <= (_day(end) - _day(start)).days <= 380:
            continue
        yield acc, end, float(val), r.get("filed") or ""


def share_changes(facts: dict, names: list[str]) -> dict[str, float]:
    """Year-over-year change in the share count (this year over last: 1.02 is 2% more shares),
    each taken inside ONE filing, which states its years on one footing. Comparing years from
    different filings misreads every stock split (and a change of units) as dilution."""
    best: dict[str, tuple[str, float]] = {}
    for name in names:
        rows = ((facts.get(name) or {}).get("units") or {}).get("shares") or []
        by_filing: dict[str, dict[str, float]] = {}
        filed_of: dict[str, str] = {}
        for acc, end, val, filed in _annual_rows(rows):
            by_filing.setdefault(acc, {})[end] = val
            filed_of[acc] = filed
        for y, ratio in _ratios(by_filing, filed_of).items():
            best.setdefault(y, ("", ratio))
    return {y: v[1] for y, v in best.items()}


def implied_shares(facts: dict) -> tuple[dict[str, float], dict[str, str], dict[str, float]]:
    """For a company that tags no share count: shares as net income over diluted EPS, taken
    inside one filing (so a split restates both alike). Returns (shares by fiscal year from the
    latest filing, the filing date of each, the split-proof yearly ratios)."""
    ni_rows = list(
        _annual_rows(
            ((facts.get("NetIncomeLoss") or {}).get("units") or {}).get("USD") or [], lambda v: True
        )
    )
    eps_units = (facts.get("EarningsPerShareDiluted") or {}).get("units") or {}
    eps_rows = list(_annual_rows(eps_units.get("USD/shares") or [], lambda v: True))
    ni = {(a, e): v for a, e, v, _ in ni_rows}
    by_filing: dict[str, dict[str, float]] = {}
    filed_of: dict[str, str] = {}
    for acc, end, eps, filed in eps_rows:
        if (acc, end) in ni and eps != 0 and ni[(acc, end)] / eps > 0:
            by_filing.setdefault(acc, {})[end] = ni[(acc, end)] / eps
            filed_of[acc] = filed
    level: dict[str, tuple[str, float]] = {}
    for acc, ends in by_filing.items():
        for end, val in ends.items():
            year = str(_fy_year(end))
            if year not in level or filed_of[acc] >= level[year][0]:
                level[year] = (filed_of[acc], val)
    return (
        {y: v[1] for y, v in level.items()},
        {y: v[0] for y, v in level.items()},
        _ratios(by_filing, filed_of),
    )


def reduce_facts(raw: dict) -> dict:
    """One value per fiscal year for each line item, from a company-facts file:
    {"name", "items": {item: {"2023": value}}, "filed": {item: {"2023": "2024-02-01"}},
    "flags": [...]}. Annual reports (form 10-K, fiscal year period) only; where a year was
    filed twice, the latest filing wins and its date is kept. Flags say where the figures needed
    a workaround (CORE-PLAN section 4). items["share_change"] holds the split-proof yearly
    change in the share count."""
    facts = (raw.get("facts") or {}).get("us-gaap") or {}
    items: dict[str, dict[str, float]] = {}
    filed_on: dict[str, dict[str, str]] = {}
    flags: list[str] = []

    def keep(item: str, merged: dict, dates: dict) -> None:
        ys = sorted(merged)[-YEARS_KEPT:]
        items[item] = {y: merged[y] for y in ys}
        filed_on[item] = {y: dates[y] for y in ys}

    for item, (kind, names) in CONCEPTS.items():
        got = _reduce_tags(facts, names, kind)
        if got is None:
            continue
        merged, dates, mixed = got
        if mixed and item == "diluted_shares":
            flags.append("mixed share tags")
        keep(item, merged, dates)
    # A company that moved to another tag for cash or interest: use the newer tag.
    anchor = max(items.get("operating_cash_flow") or items.get("revenue") or {"0": 0}, key=int)
    for item, names in FALLBACKS.items():
        have = items.get(item)
        if have and int(max(have)) >= int(anchor) - 1:
            continue
        kind = CONCEPTS[item][0]
        got = _reduce_tags(facts, names, kind)
        if got and (not have or int(max(got[0])) > int(max(have))):
            merged, dates, _ = got
            if have and kind == "flow":
                merged = {**merged, **have}  # your own tag's years win where both exist
                dates = {**dates, **filed_on.get(item, {})}
            keep(item, merged, dates)
    # Operating income the company stopped tagging (JNJ, TJX) or never tagged (oil producers):
    # EBIT is pre-tax income plus interest expense, for the years without it.
    pre = items.get("pretax_income")
    if pre:
        have = items.get("operating_income", {})
        last = max(have, key=int) if have else None
        gap = {y: v for y, v in pre.items() if last is None or int(y) > int(last)}
        if gap:
            interest = items.get("interest_expense", {})
            filled = {y: v + abs(interest.get(y, 0.0)) for y, v in gap.items()}
            keep(
                "operating_income",
                {**have, **filled},
                {
                    **filed_on.get("operating_income", {}),
                    **{y: filed_on["pretax_income"][y] for y in gap},
                },
            )
            flags.append("EBIT approximated")
    ratios = share_changes(facts, CONCEPTS["diluted_shares"][1])
    if not items.get("diluted_shares"):
        # No share count tagged (BKR, STZ): net income over diluted EPS stands in for it.
        level, dates, implied = implied_shares(facts)
        if level:
            keep("diluted_shares", level, dates)
            ratios = ratios or implied
            flags.append("share count derived from net income and EPS")
    if ratios:
        items["share_change"] = dict(sorted(ratios.items())[-YEARS_KEPT:])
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


def _stale(f: dict, year: str) -> bool:
    """A figure from a year more than two before the company's latest says nothing about it now."""
    op = _series(f, "operating_income")
    return bool(op) and int(year) < int(max(op, key=int)) - 2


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
    """Annualised growth of the diluted share count over the last `years`, or None. Taken from
    changes measured inside single filings (a stock split is not dilution); the raw counts from
    different years only when no filing gave a change."""
    ch = _series(f, "share_change")
    if ch:
        ys = sorted(ch, key=int)[-years:]
        if len(ys) < 2:
            return None
        growth = 1.0
        for y in ys:
            growth *= ch[y]
        return growth ** (1 / len(ys)) - 1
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
    if not ys or _stale(f, ys[-1]):
        return None
    y = ys[-1]
    ebitda = _series(f, "operating_income")[y] + abs(_series(f, "depreciation")[y])
    net = _debt(f, y) - _series(f, "cash")[y]
    if net <= 0:
        return 0.0
    return math.inf if ebitda <= 0 else net / ebitda


# Warnings beside the hard checks (Klarman, Hull): they flag a candidate, never exclude it.
WARN_DEBT_FCF_YEARS = 5.0  # net debt more than this many years of free cash flow
WARN_CAPEX_DEPRECIATION = 0.7  # three-year capex under this share of depreciation
WARN_SBC_SHARE_OF_FCF = 0.15  # stock compensation over this share of free cash flow


def debt_to_fcf(f: dict) -> float | None:
    """Latest year: net debt over free cash flow, in years of cash flow to repay it (Klarman
    calls EBITDA "nonsensical" because it ignores the capital a business must spend). Zero with
    no net debt; infinity on no free cash flow. None without the figures."""
    fcf = free_cash_flow(f)
    ys = [y for y in _years(f, "cash") if y in fcf]
    if not ys or _stale(f, ys[-1]):
        return None
    y = ys[-1]
    net = _debt(f, y) - _series(f, "cash")[y]
    if net <= 0:
        return 0.0
    return math.inf if fcf[y] <= 0 else net / fcf[y]


def capex_to_depreciation(f: dict, years: int = 3) -> float | None:
    """Capital spending over depreciation, summed over the last `years` both are known: well
    under 1 can mean the business is not replacing what it uses, so its cash flow is flattered."""
    ys = _years(f, "capex", "depreciation", last=years)
    if len(ys) < years:
        return None
    dep = sum(abs(_series(f, "depreciation")[y]) for y in ys)
    return None if dep <= 0 else sum(abs(_series(f, "capex")[y]) for y in ys) / dep


def sbc_share_of_fcf(f: dict) -> float | None:
    """Latest year: stock-based compensation over free cash flow (Hull: employee stock is a
    real cost to shareholders that cash flow does not show). None without both."""
    fcf = free_cash_flow(f)
    ys = [y for y in _years(f, "sbc") if y in fcf]
    if not ys or fcf[ys[-1]] <= 0:
        return None
    return abs(_series(f, "sbc")[ys[-1]]) / fcf[ys[-1]]


def warnings(f: dict) -> list[str]:
    out = []
    d = debt_to_fcf(f)
    if d is not None and d > WARN_DEBT_FCF_YEARS:
        out.append(
            f"net debt is more than {WARN_DEBT_FCF_YEARS:g} years of free cash flow"
            if math.isinf(d)
            else f"net debt is {d:.1f} years of free cash flow"
        )
    c = capex_to_depreciation(f)
    if c is not None and c < WARN_CAPEX_DEPRECIATION:
        out.append(f"capex is {c:.0%} of depreciation over 3 years: is it under-investing?")
    sb = sbc_share_of_fcf(f)
    if sb is not None and sb > WARN_SBC_SHARE_OF_FCF:
        out.append(f"stock compensation is {sb:.0%} of free cash flow")
    return out


def interest_coverage(f: dict) -> float | None:
    """Latest year: operating income / interest expense. No interest ever tagged: infinity.
    Interest tagged long ago only (a company that moved tags, or repaid its debt): infinity when
    no borrowing is recorded now, else None (it cannot be judged)."""
    op = _series(f, "operating_income")
    ints = _series(f, "interest_expense")
    if not ints:
        return math.inf if op else None
    if op and int(max(ints, key=int)) < int(max(op, key=int)) - 2:
        debt_years = sorted(set(_series(f, "long_debt")) | set(_series(f, "short_debt")), key=int)
        return None if debt_years and _debt(f, debt_years[-1]) > 0 else math.inf
    ys = _years(f, "operating_income", "interest_expense")
    if not ys or _stale(f, ys[-1]):
        return None
    y = ys[-1]  # the latest year the company tagged both (some stop tagging interest)
    interest = abs(ints[y])
    return math.inf if interest == 0 else op[y] / interest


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
    near = [y for y in op if int(fy) - 1 <= int(y) <= int(fy)]
    if near:
        out["ebit_ev"] = op[max(near, key=int)] / ev
    return out


# The blueprint's hard exclusions.
EXCLUSIONS = {
    "max_net_debt_ebitda": 2.0,
    "min_interest_coverage": 8.0,
    "min_fcf_years": 8,
    "max_dilution": 0.02,
}


def checks(f: dict, limits: dict | None = None) -> tuple[list[str], list[str]]:
    """(failures, gaps) of the baseline safety checks: what the company fails, and what could
    not be checked for want of figures. A company that fails nothing and has gaps is judged
    "insufficient data", not a failure."""
    lim = {**EXCLUSIONS, **(limits or {})}
    fails: list[str] = []
    gaps: list[str] = []
    nd = net_debt_to_ebitda(f)
    if nd is None:
        gaps.append("Net debt / EBITDA: no data")
    elif nd > lim["max_net_debt_ebitda"]:
        fails.append(f"Net debt / EBITDA {nd:.1f} is over {lim['max_net_debt_ebitda']:g}")
    ic = interest_coverage(f)
    if ic is None:
        gaps.append("Interest coverage: no data")
    elif ic < lim["min_interest_coverage"]:
        fails.append(f"Interest coverage {ic:.1f} is under {lim['min_interest_coverage']:g}")
    pos, known = fcf_positive_years(f)
    if known < lim["min_fcf_years"]:
        gaps.append(f"Free cash flow: only {known} years of data")
    elif pos < lim["min_fcf_years"]:
        fails.append(
            f"Free cash flow positive in {pos} of {known} years; {lim['min_fcf_years']} needed"
        )
    dil = dilution_per_year(f)
    if dil is None:
        gaps.append("Share count: no data")
    elif dil > lim["max_dilution"]:
        fails.append(f"Shares grew {dil:.1%} a year, over {lim['max_dilution']:.0%}")
    return fails, gaps


def exclusions(f: dict, limits: dict | None = None) -> list[str]:
    """Why a company fails the baseline safety checks, or could not be checked; empty when it
    passes (no data is not a pass)."""
    fails, gaps = checks(f, limits)
    return fails + gaps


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


# SIC code ranges (the SEC's own) for the kinds of company the screen does not score.
SIC_FINANCIAL = (6000, 6799)  # banks, insurers, brokers, funds, real estate
SIC_UTILITY = (4900, 4991)  # electric, gas, water and sanitary services


def sic_conflict(sic: str | int | None, desc: str | None, sector: str | None) -> str | None:
    """A note where EDGAR's SIC code and the index's sector disagree about a financial, real
    estate or utility company, the kinds the screen drops. A cross-check only: it is shown, never
    used to drop or keep a stock."""
    if sic in (None, "") or not sector:
        return None
    try:
        code = int(sic)
    except (TypeError, ValueError):
        return None
    kind = (
        "financial"
        if SIC_FINANCIAL[0] <= code <= SIC_FINANCIAL[1]
        else "utility"
        if SIC_UTILITY[0] <= code <= SIC_UTILITY[1]
        else None
    )
    sec = sector.lower()
    is_fin = any(k in sec for k in ("financ", "real estate", "finance"))
    is_util = "utilit" in sec
    ok = (kind == "financial" and is_fin) or (kind == "utility" and is_util)
    if kind is None and not (is_fin or is_util):
        return None
    if ok:
        return None
    what = f"SIC {code}" + (f" ({desc})" if desc else "")
    return f"{what} disagrees with the index sector {sector}"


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

    async def _sic(self, cik: int) -> dict:
        """The company's SIC code and what it means, from its submissions file; empty values
        when SEC does not answer (the cross-check then simply has nothing to say)."""
        try:
            resp = await self._get(SUBMISSIONS_URL.format(cik=int(cik)))
            if resp.status_code < 300:
                j = resp.json()
                return {"sic": str(j.get("sic") or ""), "sic_description": j.get("sicDescription")}
        except Exception as e:  # a cross-check never stops a ranking
            log.info("SIC lookup for CIK %s failed: %s", cik, e)
        return {}  # no "sic" key saved, so the next use tries again

    async def facts(self, symbol: str, force: bool = False) -> dict | None:
        """The reduced facts for a symbol, kept until the company's next annual report is due
        (see NEXT_FILING_AFTER_S). None when SEC has no company for the symbol (an ETF, a new
        listing)."""
        key = CACHE_PREFIX + symbol.upper()
        cached = await self.store.get_setting(key)
        if cached and cached.get("parser") != PARSER_VERSION:
            force = True  # saved by an older reading of the facts: read them again
        if cached and not force:
            due = cached.get("recheck_at")
            if due is None:
                due = cached.get("at", 0) + FACTS_MAX_AGE_S
            if self.clock() < due:
                if "sic" not in cached and cached.get("cik"):
                    # Saved before the SIC cross-check: add the code, one small request.
                    got = await self._sic(cached["cik"])
                    if got:
                        cached = {**cached, **got}
                        await self.store.set_setting(key, cached)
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
        now = self.clock()
        newest = max(
            (d for series in merged["filed"].values() for d in series.values()), default=""
        )
        due = (
            datetime.strptime(newest[:10], "%Y-%m-%d").replace(tzinfo=UTC).timestamp()
            + NEXT_FILING_AFTER_S
            if newest
            else 0
        )
        if cached and newest and newest <= (cached.get("newest") or ""):
            due = now + RECHECK_S  # nothing new filed yet: look again next week
        if due <= now:
            due = now + RECHECK_S
        out = {
            **merged,
            "at": now,
            "cik": ciks[-1],
            "newest": newest,
            "recheck_at": due,
            "parser": PARSER_VERSION,
            **await self._sic(ciks[-1]),
        }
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
