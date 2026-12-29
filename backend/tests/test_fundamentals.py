import math

import httpx
import pytest

from app import fundamentals as F


def row(end, val, start=None, form="10-K", fp="FY", filed="2025-02-01"):
    r = {"end": end, "val": val, "form": form, "fp": fp, "filed": filed}
    if start:
        r["start"] = start
    return r


def flow(name, by_year, **kw):
    rows = [row(f"{y}-12-31", v, f"{y}-01-01", **kw) for y, v in by_year.items()]
    return {name: {"units": {"USD": rows}}}


def instant(name, by_year):
    return {name: {"units": {"USD": [row(f"{y}-12-31", v) for y, v in by_year.items()]}}}


YEARS = range(2015, 2025)


def company(**over):
    """A healthy company's facts: ten years, growing a little."""
    g = {y: 1 + (y - 2015) * 0.05 for y in YEARS}
    facts = {}
    facts.update(flow("Revenues", {y: 1000 * g[y] for y in YEARS}))
    facts.update(flow("CostOfRevenue", {y: 400 * g[y] for y in YEARS}))
    facts.update(flow("OperatingIncomeLoss", {y: 300 * g[y] for y in YEARS}))
    facts.update(flow("NetIncomeLoss", {y: 220 * g[y] for y in YEARS}))
    facts.update(flow("NetCashProvidedByUsedInOperatingActivities", {y: 280 * g[y] for y in YEARS}))
    facts.update(flow("PaymentsToAcquirePropertyPlantAndEquipment", {y: 60 * g[y] for y in YEARS}))
    facts.update(flow("DepreciationDepletionAndAmortization", {y: 50 * g[y] for y in YEARS}))
    facts.update(flow("InterestExpense", {y: 10 * g[y] for y in YEARS}))
    facts.update(flow("ResearchAndDevelopmentExpense", {y: 80 * g[y] for y in YEARS}))
    facts.update(
        flow(
            "WeightedAverageNumberOfDilutedSharesOutstanding",
            {y: 100 - (y - 2015) * 0.5 for y in YEARS},
        )
    )
    facts.update(instant("Assets", {y: 1500 * g[y] for y in YEARS}))
    facts.update(instant("StockholdersEquity", {y: 900 * g[y] for y in YEARS}))
    facts.update(instant("PropertyPlantAndEquipmentNet", {y: 250 * g[y] for y in YEARS}))
    facts.update(instant("CashAndCashEquivalentsAtCarryingValue", {y: 150 * g[y] for y in YEARS}))
    facts.update(instant("LongTermDebt", {y: 200 * g[y] for y in YEARS}))
    facts.update(over)
    return {"entityName": "Acme", "facts": {"us-gaap": facts}}


def test_reduce_keeps_annual_filings_only_and_the_latest_filing_of_a_year():
    raw = company()
    rev = raw["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
    rev.append(row("2024-06-30", 1, "2024-04-01", form="10-Q", fp="Q2"))  # a quarter
    rev.append(row("2024-12-31", 5, "2024-10-01"))  # a three-month figure inside the 10-K
    rev.append(row("2024-12-31", 2222.0, "2024-01-01", filed="2025-03-01"))  # a restatement
    f = F.reduce_facts(raw)
    assert f["name"] == "Acme"
    assert f["items"]["revenue"]["2024"] == 2222.0
    assert len(f["items"]["revenue"]) == 10


def test_a_newer_tag_wins_and_older_years_fill_in_for_flows():
    raw = company()
    old = flow("SalesRevenueNet", {y: 1.0 for y in range(2010, 2015)})
    new = flow(
        "RevenueFromContractWithCustomerExcludingAssessedTax", {y: 7.0 for y in range(2022, 2025)}
    )
    raw["facts"]["us-gaap"].pop("Revenues")
    raw["facts"]["us-gaap"].update(old)
    raw["facts"]["us-gaap"].update(new)
    rev = F.reduce_facts(raw)["items"]["revenue"]
    assert rev["2024"] == 7.0 and rev["2012"] == 1.0


def test_a_january_year_end_belongs_to_the_year_before():
    raw = {"facts": {"us-gaap": {"Assets": {"units": {"USD": [row("2024-01-28", 5.0)]}}}}}
    assert F.reduce_facts(raw)["items"]["assets"] == {"2023": 5.0}


def test_a_healthy_company_passes_every_exclusion():
    f = F.reduce_facts(company())
    assert F.exclusions(f) == []
    assert F.fcf_positive_years(f) == (10, 10)
    assert F.dilution_per_year(f) < 0
    assert F.net_debt_to_ebitda(f) == pytest.approx(50 / 350)
    assert F.interest_coverage(f) == pytest.approx(30.0)


def test_each_exclusion_names_its_reason():
    raw = company()
    us = raw["facts"]["us-gaap"]
    us.update(instant("LongTermDebt", {y: 5000.0 for y in YEARS}))
    us.update(flow("InterestExpense", {y: 100.0 for y in YEARS}))
    us.update(
        flow(
            "WeightedAverageNumberOfDilutedSharesOutstanding",
            {y: 100 * 1.05 ** (y - 2015) for y in YEARS},
        )
    )
    us.update(
        flow(
            "NetCashProvidedByUsedInOperatingActivities",
            {y: (10.0 if y < 2022 else 900.0) for y in YEARS},
        )
    )
    why = " | ".join(F.exclusions(F.reduce_facts(raw)))
    assert "Net debt / EBITDA" in why and "Interest coverage" in why
    assert "Shares grew" in why and "Free cash flow positive in 3 of 10" in why


def test_missing_figures_fail_rather_than_pass():
    why = F.exclusions(F.reduce_facts({"facts": {"us-gaap": {}}}))
    assert len(why) == 4 and all("no data" in w or "only 0 years" in w for w in why)


def test_no_interest_expense_filed_means_unlimited_coverage():
    raw = company()
    raw["facts"]["us-gaap"].pop("InterestExpense")
    assert F.interest_coverage(F.reduce_facts(raw)) == math.inf


def test_quality_and_moat_metrics():
    f = F.reduce_facts(company())
    assert F.gross_profit_to_assets(f) == pytest.approx(600 / 1500)
    assert F.gross_margin(f) == pytest.approx(0.6)
    assert F.ratio_to_revenue(f, "rd_expense") == pytest.approx(0.08)
    assert F.asset_light(f) == pytest.approx(4.0)
    assert F.accruals_ratio(f) == pytest.approx((220 - 280) / 1500)
    assert F.gross_margin_stability(f) == 100.0  # a constant margin
    assert F.roic_average(f) > 0.2


def test_valuation_at_a_price():
    f = F.reduce_facts(company())
    v = F.valuation(f, 50.0)
    g = 1 + 9 * 0.05
    shares = 100 - 9 * 0.5
    assert v["fcf_yield"] == pytest.approx((280 - 60) * g / (50 * shares))
    assert v["adj_fcf_yield"] > v["fcf_yield"] and v["ebit_ev"] > 0
    assert F.valuation(f, None)["fcf_yield"] is None


def test_treasury_csv_takes_the_newest_ten_year():
    text = 'Date,"2 Yr","10 Yr"\n12/23/2026,4.35,4.99\n12/28/2026,4.40,5.04\n11/02/2026,4.1,4.5\n'
    assert F.parse_treasury(text) == ("2026-12-28", pytest.approx(0.0504))
    assert F.parse_treasury("nothing") is None


class Mem:
    def __init__(self):
        self.d = {}

    async def get_setting(self, k):
        return self.d.get(k)

    async def set_setting(self, k, v):
        self.d[k] = v


@pytest.mark.anyio
async def test_facts_are_fetched_once_cached_and_sent_with_a_declared_agent(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "Test Agent test@example.invalid")
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((str(req.url), req.headers["user-agent"]))
        if "company_tickers" in str(req.url):
            return httpx.Response(200, json={"0": {"cik_str": 42, "ticker": "ACME", "title": "x"}})
        if "CIK0000000042" in str(req.url):
            return httpx.Response(200, json=company())
        return httpx.Response(404)

    now = [1000.0]
    fund = F.Fundamentals(
        Mem(), httpx.AsyncClient(transport=httpx.MockTransport(handler)), lambda: now[0]
    )
    a = await fund.facts("acme")
    assert a["name"] == "Acme" and a["cik"] == 42
    assert await fund.facts("ACME") == a and len(calls) == 2  # tickers + facts, then cached
    assert all(agent == "Test Agent test@example.invalid" for _, agent in calls)
    assert await fund.facts("NOPE") is None
    now[0] += F.FACTS_MAX_AGE_S + 1
    await fund.facts("ACME")
    assert len(calls) == 4  # the quarter passed: facts read again, ticker list still fresh


@pytest.mark.anyio
async def test_a_refused_ticker_list_explains_and_a_manual_cik_works():
    def handler(req: httpx.Request) -> httpx.Response:
        if "company_tickers" in str(req.url):
            return httpx.Response(403)
        return httpx.Response(200, json=company())

    fund = F.Fundamentals(Mem(), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with pytest.raises(RuntimeError, match="SEC_USER_AGENT"):
        await fund.facts("ACME")
    await fund.set_cik("ACME", 42)
    assert (await fund.facts("ACME"))["cik"] == 42


@pytest.mark.anyio
async def test_treasury_is_cached_and_keeps_the_old_value_if_the_read_fails():
    state = {"ok": True}

    def handler(req):
        if not state["ok"]:
            return httpx.Response(500)
        return httpx.Response(200, text='Date,"10 Yr"\n12/28/2026,5.04\n')

    now = [1_800_000_000.0]
    fund = F.Fundamentals(
        Mem(), httpx.AsyncClient(transport=httpx.MockTransport(handler)), lambda: now[0]
    )
    first = await fund.treasury_10y()
    assert first["yield"] == pytest.approx(0.0504)
    state["ok"] = False
    now[0] += F.TREASURY_MAX_AGE_S + 1
    assert (await fund.treasury_10y())["yield"] == pytest.approx(0.0504)
