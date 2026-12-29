"""Company-facts fixtures shared by the fundamentals and Buffett ranking tests."""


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
