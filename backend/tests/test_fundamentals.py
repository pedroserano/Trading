import math
from datetime import UTC, datetime

import httpx
import pytest
from fund_fixtures import YEARS, company, flow, instant, row

from app import fundamentals as F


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
    # Through the cycle: the average of the last five years (growing 5% a year here), not the
    # latest year alone.
    latest = (280 - 60) * g
    average = sum((280 - 60) * (1 + k * 0.05) for k in range(5, 10)) / 5
    assert v["fcf_latest_yield"] == pytest.approx(latest / (50 * shares))
    assert v["fcf_yield"] == pytest.approx(average / (50 * shares))
    assert v["fcf_yield"] < v["fcf_latest_yield"]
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

    day = 24 * 3600
    now = [datetime(2025, 3, 1, tzinfo=UTC).timestamp()]  # a month after the 10-K was filed
    fund = F.Fundamentals(
        Mem(), httpx.AsyncClient(transport=httpx.MockTransport(handler)), lambda: now[0]
    )
    a = await fund.facts("acme")
    assert a["name"] == "Acme" and a["cik"] == 42
    assert await fund.facts("ACME") == a and len(calls) == 3  # tickers, facts and SIC, then cached
    assert all(agent == "Test Agent test@example.invalid" for _, agent in calls)
    assert await fund.facts("NOPE") is None

    def reads():
        return len([u for u, _ in calls if "companyfacts" in u])

    now[0] += 200 * day
    await fund.facts("ACME")
    assert reads() == 1  # the company's figures are still kept
    now[0] += 110 * day  # 340 days after the filing: the next 10-K may be out
    await fund.facts("ACME")
    assert reads() == 2  # facts read again
    # Nothing new was filed (the same company file): looked at again a week later, not daily.
    now[0] += 3 * day
    await fund.facts("ACME")
    assert reads() == 2
    now[0] += 5 * day
    await fund.facts("ACME")
    assert reads() == 3


@pytest.mark.anyio
async def test_a_refused_ticker_list_explains_and_a_manual_cik_works():
    def handler(req: httpx.Request) -> httpx.Response:
        if "company_tickers" in str(req.url):
            return httpx.Response(403, text="<html><title>SEC.gov | Request Rate Threshold</title>")
        return httpx.Response(200, json=company())

    fund = F.Fundamentals(Mem(), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with pytest.raises(RuntimeError, match="Request Rate Threshold.*SEC_USER_AGENT"):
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


def test_no_operating_income_line_uses_pretax_income_plus_interest_and_says_so():
    raw = company()
    us = raw["facts"]["us-gaap"]
    us.pop("OperatingIncomeLoss")
    us.update(
        flow(
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            {y: 290.0 for y in YEARS},
        )
    )
    f = F.reduce_facts(raw)
    assert f["items"]["operating_income"]["2024"] == pytest.approx(290 + 10 * (1 + 9 * 0.05))
    assert "EBIT approximated" in f["flags"]


def test_mixed_share_tags_are_flagged_and_filing_dates_kept():
    raw = company()
    us = raw["facts"]["us-gaap"]
    us.update(
        flow("WeightedAverageNumberOfSharesOutstandingBasic", {y: 7.0 for y in range(2014, 2015)})
    )
    f = F.reduce_facts(raw)
    assert f["items"]["diluted_shares"]["2014"] == 7.0
    assert "mixed share tags" in f["flags"]
    assert f["filed"]["revenue"]["2024"] == "2025-02-01"


def test_predecessor_registrants_merge_with_the_newest_winning_a_shared_year():
    old = F.reduce_facts(company())
    new_raw = company()
    new_raw["facts"]["us-gaap"].update(flow("Revenues", {2024: 5.0}))
    new = F.reduce_facts({**new_raw, "entityName": "Acme Holdings"})
    for key in list(new["items"]):
        if key != "revenue":
            new["items"].pop(key)
    new["items"]["revenue"] = {"2024": 5.0}
    merged = F.merge_registrants([old, new])
    assert merged["name"] == "Acme Holdings" and merged["items"]["revenue"]["2024"] == 5.0
    assert merged["items"]["revenue"]["2016"] == old["items"]["revenue"]["2016"]
    assert "predecessor registrant merged" in merged["flags"]


@pytest.mark.anyio
async def test_a_pinned_chain_fetches_each_registrant_and_a_thin_history_is_flagged():
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        if "company_tickers" in str(req.url):
            return httpx.Response(200, json={"0": {"cik_str": 9, "ticker": "THIN", "title": "x"}})
        thin = company()
        for k in list(thin["facts"]["us-gaap"]):
            for r in thin["facts"]["us-gaap"][k]["units"]["USD"]:
                r["end"] = r["end"] if r["end"] >= "2022" else "1900-01-01"
        return httpx.Response(200, json=thin if "CIK0000000009" in str(req.url) else company())

    fund = F.Fundamentals(Mem(), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    thin = await fund.facts("THIN")
    assert "possible successor registrant, check the predecessor CIK" in thin["flags"]
    await fund.set_cik("PIN", 20, earlier=[10])
    pinned = await fund.facts("PIN")
    assert [u for u in seen if "companyfacts/CIK00000000" in u][-2:] == [
        "https://data.sec.gov/api/xbrl/companyfacts/CIK0000000010.json",
        "https://data.sec.gov/api/xbrl/companyfacts/CIK0000000020.json",
    ]
    assert "predecessor registrant merged" in pinned["flags"]
    assert not any("possible successor" in x for x in pinned["flags"])
    xom, pinned_flag = await fund.ciks("XOM")
    assert xom == [34088, 2115436] and pinned_flag is True


def test_required_inputs_and_the_operating_stand_ins():
    raw = company()
    raw["facts"]["us-gaap"].pop("CostOfRevenue")
    f = F.reduce_facts(raw)
    assert F.missing_required(f) == []
    assert F.gross_margin(f) is None
    assert F.op_income_to_assets(f) == pytest.approx(300 / 1500)
    assert F.op_margin_stability(f) == 100.0
    raw["facts"]["us-gaap"].pop("Assets")
    assert F.missing_required(F.reduce_facts(raw)) == ["assets"]


def _shares(rows):
    """Diluted share rows (year, value, accn, filed) in SEC's shape, one per fiscal year."""
    return {
        "WeightedAverageNumberOfDilutedSharesOutstanding": {
            "units": {
                "shares": [
                    {
                        "end": f"{y}-12-31",
                        "start": f"{y}-01-01",
                        "val": v,
                        "form": "10-K",
                        "fp": "FY",
                        "accn": acc,
                        "filed": filed,
                    }
                    for y, v, acc, filed in rows
                ]
            }
        }
    }


def test_a_stock_split_is_not_dilution_because_changes_are_read_inside_one_filing():
    raw = company()
    raw["facts"]["us-gaap"].update(
        _shares(
            [  # the 2021 filing, then the 2022 one that restates for a 4-for-1 split
                (2019, 100.0, "A", "2022-02-01"),
                (2020, 100.0, "A", "2022-02-01"),
                (2021, 100.0, "A", "2022-02-01"),
                (2020, 400.0, "B", "2023-02-01"),
                (2021, 400.0, "B", "2023-02-01"),
                (2022, 400.0, "B", "2023-02-01"),
            ]
        )
    )
    f = F.reduce_facts(raw)
    assert f["items"]["diluted_shares"]["2019"] == 100.0  # the raw counts do jump (100 to 400)
    assert F.dilution_per_year(f) == pytest.approx(0.0)
    # Real dilution inside the filing is still seen: 3% more shares each year.
    raw["facts"]["us-gaap"].update(
        _shares([(2020, 100.0, "C", "x"), (2021, 103.0, "C", "x"), (2022, 106.09, "C", "x")])
    )
    assert F.dilution_per_year(F.reduce_facts(raw)) == pytest.approx(0.03)


def test_operating_income_the_company_stopped_tagging_is_filled_from_pretax_income():
    raw = company()
    us = raw["facts"]["us-gaap"]
    us.update(flow("OperatingIncomeLoss", {y: 300.0 for y in range(2015, 2020)}))
    us.update(
        flow(
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            {y: 290.0 for y in YEARS},
        )
    )
    f = F.reduce_facts(raw)
    assert f["items"]["operating_income"]["2019"] == 300.0  # its own figure kept
    assert f["items"]["operating_income"]["2024"] > 290  # pre-tax plus interest
    assert "EBIT approximated" in f["flags"]
    assert F.net_debt_to_ebitda(f) is not None and F.interest_coverage(f) not in (None,)


def test_a_company_that_changed_its_cash_tag_uses_the_newer_one_only_when_needed():
    raw = company()
    us = raw["facts"]["us-gaap"]
    us.update(
        instant("CashAndCashEquivalentsAtCarryingValue", {y: 150.0 for y in range(2015, 2019)})
    )
    us.update(
        instant(
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
            {y: 160.0 for y in YEARS},
        )
    )
    assert F.reduce_facts(raw)["items"]["cash"]["2024"] == 160.0
    # With the main tag current, the restricted-cash one is never used.
    fresh = company()
    fresh["facts"]["us-gaap"].update(
        instant(
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
            {y: 999.0 for y in YEARS},
        )
    )
    assert F.reduce_facts(fresh)["items"]["cash"]["2024"] != 999.0


def test_missing_figures_are_gaps_not_failures_and_real_failures_stay_failures():
    f = F.reduce_facts(company())
    assert F.checks(f) == ([], [])
    f["items"].pop("depreciation")
    fails, gaps = F.checks(f)
    assert fails == [] and gaps == ["Net debt / EBITDA: no data"]
    f["items"]["share_change"] = {str(y): 1.10 for y in range(2020, 2025)}
    fails, gaps = F.checks(f)
    assert any("Shares grew" in x for x in fails) and gaps
    assert F.exclusions(f) == fails + gaps


def test_interest_untagged_for_years_is_none_when_debt_remains_and_infinite_when_none():
    raw = company()
    us = raw["facts"]["us-gaap"]
    us.update(flow("InterestExpense", {y: 10.0 for y in range(2015, 2018)}))
    assert F.interest_coverage(F.reduce_facts(raw)) is None  # debt remains, interest untagged
    us.pop("LongTermDebt")
    assert F.interest_coverage(F.reduce_facts(raw)) == float("inf")


def test_a_company_with_no_share_tag_gets_shares_from_net_income_over_eps_and_splits_cancel():
    raw = company()
    us = raw["facts"]["us-gaap"]
    us.pop("WeightedAverageNumberOfDilutedSharesOutstanding")

    def rows(vals, unit, acc, filed):
        return [
            {
                "start": f"{y}-01-01",
                "end": f"{y}-12-31",
                "val": v,
                "form": "10-K",
                "fp": "FY",
                "accn": acc,
                "filed": filed,
            }
            for y, v in vals.items()
        ]

    # Net income 100 each year; EPS 1.00, 0.97, 0.94 (3% fewer shares each year) in one filing...
    ni = rows({2020: 100.0, 2021: 100.0, 2022: 100.0}, "USD", "A", "2023-02-01")
    eps = rows({2020: 1.0, 2021: 1.0 / 0.97, 2022: 1.0 / 0.94}, "USD/shares", "A", "2023-02-01")
    us["NetIncomeLoss"] = {"units": {"USD": ni}}
    us["EarningsPerShareDiluted"] = {"units": {"USD/shares": eps}}
    f = F.reduce_facts(raw)
    assert "share count derived from net income and EPS" in f["flags"]
    assert f["items"]["diluted_shares"]["2020"] == pytest.approx(100.0)
    assert F.dilution_per_year(f) == pytest.approx(-0.03, abs=0.005)
    # A later 4-for-1 split restates both EPS and the older years: no change in the ratios.
    ni2 = rows({2021: 100.0, 2022: 100.0, 2023: 100.0}, "USD", "B", "2024-02-01")
    eps2 = rows(
        {2021: 0.25 / 0.97, 2022: 0.25 / 0.94, 2023: 0.25 / 0.91}, "USD/shares", "B", "2024-02-01"
    )
    us["NetIncomeLoss"]["units"]["USD"] += ni2
    us["EarningsPerShareDiluted"]["units"]["USD/shares"] += eps2
    assert F.dilution_per_year(F.reduce_facts(raw)) == pytest.approx(-0.03, abs=0.005)


def test_sic_cross_check_flags_a_financial_or_utility_the_index_calls_something_else():
    assert F.sic_conflict("6021", "National Commercial Banks", "Financials") is None
    assert F.sic_conflict("4911", "Electric Services", "Utilities") is None
    assert F.sic_conflict("3571", "Computers", "Technology") is None
    assert "disagrees" in F.sic_conflict("6199", "Finance Services", "Technology")
    assert "disagrees" in F.sic_conflict("4931", "Electric & Other Services", "Industrials")
    assert "disagrees" in F.sic_conflict("3711", "Motor Vehicles", "Financials")  # the reverse
    assert (
        F.sic_conflict("", None, "Technology") is None and F.sic_conflict("x", None, "Tech") is None
    )
