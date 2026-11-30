import asyncio
import time
from datetime import date, datetime, timedelta

import pytest

from app import scanner as sc
from app.automation import AutomationService
from app.main import OrderIn
from app.notify import ET
from app.options import option_symbol
from app.orders import Ticket, TicketLeg, apply_quotes, prices
from app.sim import SimBroker
from app.store import MemoryStore
from app.strategies import Rules

NOW = datetime(2026, 11, 11, 10, 30, tzinfo=ET)
EXP = date(2026, 12, 18)  # 37 DTE, monthly
WEEKLY = date(2026, 12, 24)


@pytest.fixture
def anyio_backend():
    return "asyncio"


def contract(sym, pc, k, delta, mid, oi=4000):
    return {
        "symbol": sym,
        "bid": round(mid - 0.02, 2),
        "ask": round(mid + 0.02, 2),
        "mark": mid,
        "delta": delta if pc == "C" else -delta,
        "openInterest": oi,
        "volatility": 18.0,
    }


# Strike: (put delta, put mid, call delta, call mid)
BOOK = {
    550: (0.06, 0.70, 0.96, 41.0),
    560: (0.10, 1.20, 0.92, 31.0),
    565: (0.13, 1.60, 0.90, 26.5),
    570: (0.16, 2.10, 0.86, 22.0),
    590: (0.50, 7.00, 0.50, 7.00),
    610: (0.85, 21.0, 0.16, 2.00),
    615: (0.89, 25.5, 0.13, 1.50),
    620: (0.92, 30.0, 0.10, 1.10),
    630: (0.96, 40.0, 0.06, 0.60),
}


def chain(exp=EXP, oi=4000):
    key = f"{exp.isoformat()}:{(exp - NOW.date()).days}"
    puts, calls = {}, {}
    for k, (pd, pm, cd, cm) in BOOK.items():
        puts[f"{k:.1f}"] = [contract(option_symbol("SPY", exp, "P", k), "P", k, pd, pm, oi)]
        calls[f"{k:.1f}"] = [contract(option_symbol("SPY", exp, "C", k), "C", k, cd, cm, oi)]
    return {"underlyingPrice": 590.0, "putExpDateMap": {key: puts}, "callExpDateMap": {key: calls}}


def rows(exp=EXP):
    from app import chain as chain_mod

    return chain_mod.chain_rows(chain(exp))["rows"]


def test_strangle_and_iron_condor_are_built_the_tasty_way():
    s = sc.merged({})
    legs, label = sc.build_trade(rows(), True, s)
    assert label == "Strangle 570/610" and [x["quantity"] for x in legs] == [-1, -1]
    legs, label = sc.build_trade(rows(), False, s)
    # 5 wide: 2.10-1.60 + 2.00-1.50 = 1.00 credit, 20% of the width; 10 wide: 1.80, 18%.
    # Neither reaches a third.
    assert legs is None and "best 20%" in label
    legs, label = sc.build_trade(rows(), False, {**s, "min_ic_credit": 0.18})
    assert label == "Iron condor 565/570/610/615"  # the narrowest wings that collect enough
    assert [x["quantity"] for x in legs] == [1, -1, -1, 1]


def test_expiration_pick_and_form_checks():
    exps = [
        {"date": "2026-12-11", "dte": 30, "monthly": False},
        {"date": "2026-12-18", "dte": 37, "monthly": True},
        {"date": "2027-01-15", "dte": 65, "monthly": True},
    ]
    s = sc.merged({})
    assert sc.pick_expiration(exps, s)["date"] == "2026-12-18"
    assert sc.pick_expiration(exps, {**s, "max_dte": 33}) is None
    assert sc.pick_expiration(exps, {**s, "max_dte": 33, "monthly_only": False})["dte"] == 30
    # An expiration already holding over a third of the option buying power gives way to the
    # next nearest; with none other, it is still used.
    other = sc.pick_expiration(exps, {**s, "monthly_only": False}, {"2026-12-18"})
    assert other["date"] != "2026-12-18"
    only = sc.pick_expiration(exps, s, {"2026-12-18"})
    assert only["date"] in {e["date"] for e in exps if e["monthly"]}
    out = sc.parse_form(
        {"min_ivr": "35", "min_ic_credit": "30", "_form": "scanner", "monthly_only": "on"}, None
    )
    assert out["min_ivr"] == 35 and out["min_ic_credit"] == 0.30 and not out["automanage_new"]
    with pytest.raises(ValueError, match="DTE range"):
        sc.parse_form({"min_dte": "50"}, None)


class Source:
    def __init__(self, kinds):
        self.kinds = kinds

    async def quotes(self, symbols):
        return {s: {"assetMainType": "EQUITY", "assetSubType": self.kinds.get(s)} for s in symbols}

    async def expirations(self, symbol):
        return {
            "expirationList": [
                {"expirationDate": d.isoformat(), "expirationType": t}
                for d, t in ((EXP, "M"), (WEEKLY, "W"))
            ]
        }

    async def option_chain(self, symbol, start, end, strike_count=None):
        return chain(start)


class Portfolio:
    def __init__(self, ivr=60.0):
        self.snapshot = {
            "session": "open",
            "data": {"quotes_at": time.time()},
            "ivr": {"SPY": {"rank": ivr}},
            "account": {"net_liq": 100_000, "bp_ceiling_pct": 0.30},
            "underlyings": [],
        }


class Watchlist:
    async def rows(self):
        return [{"symbol": "AAPL", "ivr": {"rank": 70}}, {"symbol": "XLE", "ivr": {"rank": 10}}]

    async def row(self, symbol):
        return next((r for r in await self.rows() if r["symbol"] == symbol), None)


class LiveBroker:
    async def config(self):
        return {"symbols": ["SPY"], "max_contracts": 1}


class Prefs:
    async def watchlist(self):
        return ["AAPL", "XLE"]

    async def rules(self):
        return Rules()


def quotes_for(body_legs):
    q = {"SPY": {"quote": {"mark": 590.0}}}
    for x in rows():
        for side in ("put", "call"):
            c = x[side]
            q[c["symbol"]] = {
                "quote": {"bidPrice": c["bid"], "askPrice": c["ask"], "mark": c["mark"]}
            }
    return q


def harness(settings=None, ivr=60.0):
    store = MemoryStore()
    if settings:
        store.settings[sc.SETTINGS_KEY] = settings
    broker = SimBroker(store, 100_000, clock=lambda: NOW)
    quotes = quotes_for(None)

    async def submit(raw, place):
        body = OrderIn(**raw)
        t = Ticket(
            legs=[TicketLeg.parse(x.symbol, x.quantity, x.effect) for x in body.legs],
            intent=body.intent,
            duration=body.duration,
            limit_net=body.limit_net,
            profit_target=body.profit_target,
        )
        apply_quotes(t, quotes)
        p = prices(t)
        if not place:
            return {"errors": [], "prices": p, "bp_effect": 4000.0, "bp_used_after": 0.12}
        return await broker.place(t, quotes)

    portfolio = Portfolio(ivr)
    auto = AutomationService(
        store, portfolio, broker, None, Prefs(), None, submit, clock=lambda: NOW
    )
    live_auto = AutomationService(
        store,
        portfolio,
        broker,
        None,
        Prefs(),
        None,
        submit,
        clock=lambda: NOW,
        account="live",
        max_level="propose",
    )
    scanner = sc.Scanner(
        store,
        Source({"SPY": "ETF", "XLE": "ETF"}),
        {"sim": portfolio, "live": portfolio},
        {"sim": auto, "live": live_auto},
        Watchlist(),
        Prefs(),
        LiveBroker(),
        clock=lambda: NOW,
    )
    return scanner, auto, broker


@pytest.mark.anyio
async def test_scan_proposes_a_strangle_and_says_why_others_were_skipped():
    scanner, auto, broker = harness()
    r = await scanner.scan("sim")
    assert [c["symbol"] for c in r["candidates"]] == ["SPY"]
    assert r["candidates"][0]["strategy"] == "Strangle" and r["acted"] == ["propose SPY"]
    reasons = {x["symbol"]: x["reason"] for x in r["skipped"]}
    assert "earnings" in reasons["AAPL"] and "IV rank 10" in reasons["XLE"]
    (p,) = (await auto.view())["proposals"]
    assert p["rule"] == "scan" and p["automanage"] is True
    # Why, in plain words, first; the figures after. The phone notification says the same.
    sent = []

    class Phone:
        enabled = True

        async def send(self, title, message, url):
            sent.append(message)

    auto.notifier = Phone()
    auto.state["notified"].clear()
    auto.state["proposals"].clear()
    await scanner.scan("sim")
    assert sent and sent[0].startswith("SPY's options are expensive right now")
    (p,) = (await auto.view())["proposals"]
    assert p["reason"].startswith("New trade. SPY's options are expensive right now (IV rank 60")
    assert "stays between the two strikes" in p["reason"] and "IV rank 60:" in p["detail"]
    # Scanning again the same day does not propose it twice.
    assert (await scanner.scan("sim"))["acted"] == []
    # Accepting places it; the fill switches automanage on for the new trade.
    await auto.accept(p["id"])
    order = broker.state["orders"][0]
    assert order["intent"] == "open" and order["status"] == "FILLED"
    await auto.tick()
    # Switched on, and managed with the view the scanner leaned with (symmetric: neutral).
    assert auto.state["trades"][str(order["trade_id"])] == {"enabled": True, "view": "neutral"}


@pytest.mark.anyio
async def test_low_ivr_buys_defined_risk_and_auto_places_on_sim():
    scanner, auto, broker = harness(
        {"level_sim": "auto", "min_ic_credit": 0.18, "min_ivr": 30}, ivr=40.0
    )
    r = await scanner.scan("sim")
    assert r["candidates"][0]["strategy"] == "Iron condor" and r["acted"] == ["place SPY"]
    assert len(broker.state["orders"][0]["legs"]) == 4


@pytest.mark.anyio
async def test_live_stops_at_propose_and_daily_limit_holds():
    scanner, _, _ = harness({"level_live": "auto", "max_new_per_day": 0})
    view = await scanner.view("live")
    assert view["level"] == "propose"
    r = await scanner.scan("live")
    assert (
        r["acted"] == [] and r["candidates"][0].get("note") == "daily limit of new trades reached"
    )


@pytest.mark.anyio
async def test_daily_scan_runs_once_after_the_scan_time():
    scanner, _, _ = harness()
    assert await scanner.tick() == ["sim"]
    assert await scanner.tick() == []
    early = harness()[0]
    early.clock = lambda: datetime(2026, 11, 11, 9, 50, tzinfo=ET)
    assert await early.tick() == []


class Earnings:
    def __init__(self, dates):
        self.dates = dates

    def is_fund(self, symbol):
        return False

    def info(self, symbol):
        from app.earnings import describe

        d = self.dates.get(symbol)
        return describe({"date": d, "time": "amc"}, NOW.date()) if d else None


@pytest.mark.anyio
async def test_single_stocks_open_when_earnings_are_known_and_far_enough():
    scanner, _, _ = harness()
    scanner.earnings = Earnings({"AAPL": "2027-01-28"})
    r = await scanner.scan("sim", act=False)
    assert "AAPL" in [c["symbol"] for c in r["candidates"]]
    scanner.earnings = Earnings({"AAPL": "2026-11-17"})  # 4 sessions away, buffer 7
    r = await scanner.scan("sim", act=False)
    reasons = {x["symbol"]: x["reason"] for x in r["skipped"]}
    assert "within the 7-session buffer" in reasons["AAPL"]
    scanner.earnings = Earnings({})
    r = await scanner.scan("sim", act=False)
    assert "no earnings date found" in {x["symbol"]: x["reason"] for x in r["skipped"]}["AAPL"]


class QuietEarnings(Earnings):
    def __init__(self, until):
        super().__init__({})
        self.until = until
        self.asked = []

    def quiet_until(self, symbol, recent, gap):
        self.asked.append((recent, gap))
        return {"last": "2026-10-29", "until": self.until} if recent and gap else None


@pytest.mark.anyio
async def test_a_stock_that_just_reported_opens_only_if_it_expires_before_the_next():
    scanner, _, _ = harness()
    scanner.earnings = QuietEarnings("2027-03-01")
    r = await scanner.scan("sim", act=False)
    assert "AAPL" in [c["symbol"] for c in r["candidates"]]
    assert scanner.earnings.asked[0] == (80, 80)  # the defaults
    scanner.earnings = QuietEarnings("2026-12-01")  # before any 45 DTE expiration
    r = await scanner.scan("sim", act=False)
    reason = {x["symbol"]: x["reason"] for x in r["skipped"]}["AAPL"]
    assert "reported 2026-10-29" in reason and "none assumed before 2026-12-01" in reason
    # Off: back to needing a date.
    scanner.store.settings[sc.SETTINGS_KEY] = {"quiet_recent_days": 0}
    r = await scanner.scan("sim", act=False)
    assert "no earnings date found" in {x["symbol"]: x["reason"] for x in r["skipped"]}["AAPL"]


class History:
    def __init__(self, values):
        self.values = values

    async def ensure(self, symbol):
        start = date(2025, 11, 1)
        from datetime import timedelta

        return [(start + timedelta(days=i), v) for i, v in enumerate(self.values)]


class QuoteSource(Source):
    def __init__(self, kinds, price, change):
        super().__init__(kinds)
        self.price, self.change = price, change

    async def quotes(self, symbols):
        out = await super().quotes(symbols)
        for s in out.values():
            s["quote"] = {"mark": self.price, "netPercentChange": self.change}
        return out


@pytest.mark.anyio
async def test_a_price_extreme_tilts_the_trade_and_ranks_first():
    # The quiet year and a -2.5% day would also read as a possible shock: off here.
    scanner, _, _ = harness({"shock_day_ratio": 1000})
    year = [600 - i * 0.05 for i in range(250)]  # drifting down to about 588
    scanner.history = History(year)
    scanner.source = QuoteSource({"SPY": "ETF", "XLE": "ETF"}, 585.0, -2.5)
    r = await scanner.scan("sim", act=False)
    (c,) = r["candidates"]
    assert c["tilt"] == "down" and "tilted bullish" in c["label"]
    # Tilting switched off: neutral as before.
    scanner.store.settings[sc.SETTINGS_KEY] = {"extreme_tilt": False, "shock_day_ratio": 1000}
    (c,) = (await scanner.scan("sim", act=False))["candidates"]
    assert c["tilt"] is None and c["label"].startswith("Strangle 570/610 (IV rank")


@pytest.mark.anyio
async def test_a_setup_that_fits_the_chart_but_not_its_credit_falls_back_and_says_so():
    scanner, _, _ = harness({"shock_day_ratio": 1000})
    scanner.history = History([600 - i * 0.05 for i in range(250)])
    scanner.source = QuoteSource({"SPY": "ETF", "XLE": "ETF"}, 585.0, -2.5)
    (c,) = (await scanner.scan("sim", act=False))["candidates"]
    # Near its lows with flat skew: a jade lizard fits, but the fake chain's 5-wide call
    # spread pays less than its width, so the usual bullish trade opens instead.
    assert "Jade lizard" in c["setup_note"] and "under the 5 spread's width" in c["setup_note"]
    assert c["tilt"] == "down" and not c.get("setup")
    scanner.store.settings[sc.SETTINGS_KEY] = {"setup_lizard": False, "shock_day_ratio": 1000}
    (c,) = (await scanner.scan("sim", act=False))["candidates"]
    assert c["setup_note"] is None


def test_scanner_map_follows_the_settings():
    from app import scanner as scan_mod

    s = scan_mod.merged(None)
    steps = dict(scan_mod.scan_map(s, ["SPY"], "neutral", Rules())["steps"])
    assert list(steps)[0] == "1. Which accounts, and what it does with a trade"
    worth = steps["3. Is the premium worth selling?"]
    assert any("IV rank of 30 or more" in x for x in worth)
    assert any("strangle at 0.16 delta" in x for x in steps["6. What it sells"])
    assert any(
        "Schwab account: SPY (Schwab limits)." in x for x in steps["2. Which stocks it looks at"]
    )
    assert any("at most 20% in what you could be made to buy" in x for x in steps["7. How big"])
    changed = dict(
        scan_mod.scan_map({**s, "min_ivr": 40, "scan_every": 30}, None, "contrarian")["steps"]
    )
    assert any("IV rank of 40 or more" in x for x in changed["3. Is the premium worth selling?"])
    assert any("contrarian" in x for x in changed["5. Which way it leans (the first that applies)"])
    assert any("every 30 minutes" in x for x in changed["2. Which stocks it looks at"])
    assert any(
        "Schwab account: SPY and your watchlist" in x
        for x in changed["2. Which stocks it looks at"]
    )


def test_realized_vol_and_the_volatility_checks():
    import math
    from datetime import date, timedelta

    from app import scanner as scan_mod

    # Alternating +1% / -1% days: about 1% a day, so about 15.9% a year.
    closes, p = [], 100.0
    for i in range(30):
        p *= 1.01 if i % 2 else 0.99
        closes.append((date(2026, 10, 1) + timedelta(days=i), p))
    hv = scan_mod.realized_vol(closes)
    assert hv == pytest.approx(math.sqrt(252) * 1.0, rel=0.05)
    assert scan_mod.realized_vol(closes[:5]) is None

    s = scan_mod.merged(None)
    check = scan_mod.vol_check
    assert check(45, 25.0, 18.0, s) == (None, False)  # elevated, enough premium, edge
    # A high IV rank on a tiny IV in a calm market.
    assert "tiny range" in check(62, 13.8, 10.0, s)[0]
    # Rich premium at an ordinary IV rank: admitted, defined risk only.
    assert check(20, 55.0, 40.0, s) == (None, True)
    assert "under 30" in check(20, 30.0, 20.0, s)[0]
    # Options pricing less movement than the stock is making.
    assert check(45, 18.0, 21.0, s) == (None, False)  # 0.86x: above the 0.8 floor
    assert "less movement" in check(45, 16.0, 21.0, s)[0]
    # Missing data never blocks; each check can be switched off.
    assert check(45, None, None, s) == (None, False)
    off = {**s, "min_iv30": 0, "min_iv_hv": 0, "rich_iv30": 0}
    assert check(62, 10.0, 30.0, off) == (None, False)
    assert "under 30" in check(20, 99.0, 10.0, off)[0]


@pytest.mark.anyio
async def test_extreme_vix_means_defined_risk_only():
    # The test chain's iron condors collect about a fifth of their width.
    scanner, _, _ = harness({"min_ic_credit": 0.15})
    portfolio = scanner.portfolios["sim"]
    portfolio.snapshot["market"] = {"vix": 35.0}
    (c,) = (await scanner.scan("sim", act=False))["candidates"]
    assert c["strategy"] == "Iron condor" and "VIX 35: defined risk only" in c["label"]
    portfolio.snapshot["market"] = {"vix": 20.0}
    (c,) = (await scanner.scan("sim", act=False))["candidates"]
    assert c["strategy"] == "Strangle"
    off, _, _ = harness({"defined_vix": 0})
    portfolio = off.portfolios["sim"]
    portfolio.snapshot["market"] = {"vix": 50.0}
    (c,) = (await off.scan("sim", act=False))["candidates"]
    assert c["strategy"] == "Strangle"


@pytest.mark.anyio
async def test_trades_are_spread_across_sectors():
    scanner, _, _ = harness({"max_per_sector": 2})
    portfolio = scanner.portfolios["sim"]
    # Two broad-index trades open already (QQQ and IWM): SPY would be a third.
    portfolio.snapshot["underlyings"] = [
        {"symbol": "QQQ", "strategies": [{"trade_id": 1, "numbers": {}}]},
        {"symbol": "IWM", "strategies": [{"trade_id": 2, "numbers": {}}]},
    ]
    r = await scanner.scan("sim", act=False)
    reasons = {x["symbol"]: x["reason"] for x in r["skipped"]}
    assert "already 2 open trades in Broad index" in reasons["SPY"]
    # Within one run: SPY and AAPL (here also broad index) with room for one more.
    scanner2, _, _ = harness({"max_per_sector": 1, "max_new_per_day": 5})
    scanner2.earnings = Earnings({"AAPL": "2027-01-28"})
    scanner2.earnings.industries = {"AAPL": "Broad index"}
    r = await scanner2.scan("sim")
    assert len(r["acted"]) == 1
    assert any(
        "would go over 1 trades per sector" in (c.get("note") or "") for c in r["candidates"]
    )
    # A stock of unknown sector is its own sector.
    assert scanner2._sector("ZZZZ") != scanner2._sector("YYYY")


@pytest.mark.anyio
async def test_a_bullish_bias_leans_new_trades_inside_the_band():
    scanner, _, _ = harness()
    snap = scanner.portfolios["sim"].snapshot
    snap["bands"] = {
        "bias": "bullish",
        "delta": {"value": 0.02, "min": 0.0, "max": 0.15, "state": "inside"},
        "theta": {},
    }
    (c,) = (await scanner.scan("sim", act=False))["candidates"]
    assert c["tilt"] == "down" and c["band_lean"]
    assert "tilted bullish: your bullish bias" in c["label"]
    snap["bands"]["bias"] = "neutral"
    snap["bands"]["delta"] = {"value": 0.02, "min": -0.05, "max": 0.05, "state": "inside"}
    (c,) = (await scanner.scan("sim", act=False))["candidates"]
    assert c["tilt"] is None


def _extreme_drop(scanner):
    async def ext(sym, quotes, s):
        return {"direction": "down", "reasons": ["5-session move -2.6σ"]}

    scanner._extreme = ext


@pytest.mark.anyio
async def test_contrarian_bias_sells_against_price_extremes():
    scanner, _, _ = harness({"extreme_tilt": False})
    _extreme_drop(scanner)
    snap = scanner.portfolios["sim"].snapshot
    inside = {"value": 0.0, "min": -0.05, "max": 0.05, "state": "inside"}
    snap["bands"] = {"bias": "neutral", "delta": inside, "theta": {}}
    (c,) = (await scanner.scan("sim", act=False))["candidates"]
    assert c["tilt"] is None  # neutral, extreme lean off: symmetric
    snap["bands"]["bias"] = "contrarian"
    (c,) = (await scanner.scan("sim", act=False))["candidates"]
    assert c["tilt"] == "down" and c["view"] == "bullish"
    assert "tilted bullish: against the move" in c["label"]
    # Outside the band, the book comes first.
    snap["bands"]["delta"] = {"value": 0.09, "min": -0.05, "max": 0.05, "state": "above"}
    (c,) = (await scanner.scan("sim", act=False))["candidates"]
    assert c["tilt"] == "up" and c["lean_source"] == "band"


@pytest.mark.anyio
async def test_a_report_inside_the_trade_can_mean_defined_risk_and_half_size():
    scanner, _, _ = harness(
        {
            "earnings_inside": "defined",
            "min_ic_credit": 0.15,
            "max_bp_share": 0.1,
            "setup_straddle": False,
        }
    )
    scanner.earnings = Earnings({"AAPL": "2026-12-03"})  # before the Dec 18 expiration
    r = await scanner.scan("sim", act=False)
    c = next(x for x in r["candidates"] if x["symbol"] == "AAPL")
    assert c["strategy"] == "Iron condor" and "Defined risk, half size: earnings" in c["label"]
    skip, _, _ = harness()
    skip.earnings = Earnings({"AAPL": "2026-12-03"})
    r = await skip.scan("sim", act=False)
    assert "AAPL" not in [x["symbol"] for x in r["candidates"]]


@pytest.mark.anyio
async def test_the_drop_signal_sells_puts_outside_the_move_and_ranks_first():
    scanner, _, _ = harness({"shock_day_ratio": 1000})
    _extreme_drop(scanner)
    import app.scanner as scmod

    scmod_skew = scmod.skew
    scmod.skew = lambda rows: 9.0
    try:
        (c,) = (await scanner.scan("sim", act=False))["candidates"]
    finally:
        scmod.skew = scmod_skew
    assert c["drop_signal"] and c["label"].startswith("Drop signal (IV rank 60, put skew 9.0")
    assert c["strategy"] == "Short put" and "outside the" in c["label"]


@pytest.mark.anyio
async def test_over_the_notional_limit_the_scanner_opens_a_spread_instead():
    scanner, auto, _ = harness({"min_ic_credit": 0.15})
    first = auto.submit

    async def submit(raw, place):
        out = await first(raw, place)
        naked = all(x["quantity"] < 0 for x in raw["legs"])
        if not place and naked:
            out["errors"] = ["... above the 20% notional limit; use a defined-risk spread"]
        return out

    auto.submit = submit
    (c,) = (await scanner.scan("sim", act=False))["candidates"]
    assert c["strategy"] == "Iron condor"


@pytest.mark.anyio
async def test_a_proposed_find_leaves_the_list_once_placed_or_dismissed():
    scanner, auto, _ = harness()
    await scanner.scan("sim")
    (c,) = (await scanner.view("sim"))["last"]["candidates"]
    (p,) = (await auto.view())["proposals"]
    # The find carries its proposal, the order to review, and its reasons apart.
    assert c["proposal_id"] == p["id"] and c["body"]["legs"]
    assert c["title"].startswith("Strangle") and c["detail"] and c["title"] not in c["detail"]
    # Placed from the ticket on Positions: off the list here too, and not proposed again.
    await auto.placed_from_ticket(p["id"])
    assert (await scanner.view("sim"))["last"]["candidates"] == []
    assert (await auto.view())["proposals"] == []


@pytest.mark.anyio
async def test_dismissing_a_find_dismisses_its_proposal_and_survives_a_rescan():
    scanner, auto, _ = harness()
    await scanner.scan("sim")
    await scanner.dismiss("sim", "SPY")
    assert (await scanner.view("sim"))["last"]["candidates"] == []
    assert (await auto.view())["proposals"] == []
    await scanner.scan("sim")
    assert (await scanner.view("sim"))["last"]["candidates"] == []


@pytest.mark.anyio
async def test_a_low_float_means_defined_risk_at_half_size():
    scanner, _, _ = harness({"min_ic_credit": 0.15, "max_bp_share": 0.1, "setup_straddle": False})
    scanner.earnings = Earnings({"AAPL": "2027-01-28"})
    asked = []

    def float_cached(sym):  # the float as the watchlist last read it: never fetched
        asked.append(sym)
        return {"shares": 7.2e6, "low": True} if sym == "AAPL" else None

    r = await scanner.scan("sim", act=False)
    c = next(x for x in r["candidates"] if x["symbol"] == "AAPL")
    assert c["strategy"] == "Strangle"
    scanner.watchlist.float_cached = float_cached
    r = await scanner.scan("sim", act=False)
    c = next(x for x in r["candidates"] if x["symbol"] == "AAPL")
    assert c["strategy"] == "Iron condor"
    assert "Defined risk, half size: low float (7.2 million shares)" in c["label"]
    # Funds have no float to check.
    assert "XLE" not in asked and "SPY" not in asked


# Earnings play and post-earnings fade ------------------------------------------------


class EarningsAt(Earnings):
    """Reports with a time, and the last report already past."""

    def __init__(self, dates, time_="amc", last=None):
        super().__init__(dates)
        self.time_, self.last = time_, last or {}

    def info(self, symbol):
        from app.earnings import describe

        d = self.dates.get(symbol)
        return describe({"date": d, "time": self.time_}, NOW.date()) if d else None

    def last_report(self, symbol):
        return self.last.get(symbol)


@pytest.mark.anyio
async def test_earnings_play_is_off_by_default_then_sells_into_the_report():
    scanner, _, _ = harness({"min_ic_credit": 0.15})
    scanner.earnings = EarningsAt({"AAPL": "2026-11-11"})  # after today's close
    r = await scanner.scan("sim", act=False)
    assert "AAPL" not in [c["symbol"] for c in r["candidates"]]
    assert "buffer" in {x["symbol"]: x["reason"] for x in r["skipped"]}["AAPL"]

    # A play may take a quarter of the per-trade buying power: 4,000 is over 2.5%.
    scanner.store.settings[sc.SETTINGS_KEY] = {
        "min_ic_credit": 0.15,
        "max_bp_share": 0.1,
        "earnings_play": True,
    }
    r = await scanner.scan("sim", act=False)
    assert "over 2.5% of net liq" in {x["symbol"]: x["reason"] for x in r["skipped"]}["AAPL"]
    scanner.store.settings[sc.SETTINGS_KEY] = {
        "min_ic_credit": 0.15,
        "max_bp_share": 0.2,
        "earnings_play": True,
    }
    r = await scanner.scan("sim", act=False)
    c = next(x for x in r["candidates"] if x["symbol"] == "AAPL")
    assert "Quarter size, spare capital only" in c["label"]
    # Spare capital only: within 5 points of the VIX ceiling (12% after, ceiling 15%).
    scanner.portfolios["sim"].snapshot["account"]["bp_ceiling_pct"] = 0.15
    r = await scanner.scan("sim", act=False)
    assert "spare capital only" in {x["symbol"]: x["reason"] for x in r["skipped"]}["AAPL"]
    scanner.portfolios["sim"].snapshot["account"]["bp_ceiling_pct"] = 0.30
    assert c["play"] == "earnings:2026-11-12" and c["strategy"] == "Iron condor"
    assert c["label"].startswith("Earnings play: ")
    assert "closed on 2026-11-12 after the IV crush" in c["label"]
    # The move options price for the report is remembered for the fade.
    assert (await scanner._state())["pre_em"]["AAPL"]["report"] == "2026-11-11"

    scanner.store.settings[sc.SETTINGS_KEY] = {
        "min_ic_credit": 0.15,
        "max_bp_share": 0.2,
        "earnings_play": True,
        "earnings_play_risk": "undefined",
        # The test chain's strikes stop at 550/630: half the ±33.81 expected move away.
        "earnings_play_em": 0.5,
    }
    c = next(
        x for x in (await scanner.scan("sim", act=False))["candidates"] if x["symbol"] == "AAPL"
    )
    assert c["strategy"] == "Strangle"
    assert c["title"] == "Strangle 570/610 (0.5× the ±33.81 expected move)"
    # IV rank under the play's floor, or no report time: skipped, saying why.
    scanner.store.settings[sc.SETTINGS_KEY] = {"earnings_play": True, "earnings_play_ivr": 80}
    r = await scanner.scan("sim", act=False)
    assert (
        "earnings play: IV rank 70, under 80"
        in {x["symbol"]: x["reason"] for x in r["skipped"]}["AAPL"]
    )
    scanner.earnings = EarningsAt({"AAPL": "2026-11-11"}, time_=None)
    scanner.store.settings[sc.SETTINGS_KEY] = {"earnings_play": True}
    r = await scanner.scan("sim", act=False)
    assert "time" in {x["symbol"]: x["reason"] for x in r["skipped"]}["AAPL"]


@pytest.mark.anyio
async def test_a_proposed_earnings_play_carries_its_tag():
    scanner, auto, _ = harness(
        {"min_ic_credit": 0.15, "max_bp_share": 0.2, "earnings_play": True, "level": "propose"}
    )
    scanner.earnings = EarningsAt({"AAPL": "2026-11-11"})
    await scanner.scan("sim", act=True)
    p = next(x for x in (await auto.load())["proposals"] if x["underlying"] == "AAPL")
    assert p["play"] == "earnings:2026-11-12"


def test_fade_signal():
    s = sc.merged({"fade": True})
    flat = [(date(2026, 10, 1 + i), 100.0 + (i % 2) * 0.5) for i in range(25)]
    today = date(2026, 11, 11)
    # Down 8% since the close before the report, against a recorded 5% expected move.
    f = sc.fade_signal(flat, 92.46, "2026-11-10", today, s, {"report": "2026-11-10", "em": 0.05})
    assert f["direction"] == "down" and f["basis"] == "its 5.0% expected move"
    # Inside the expected move: no fade.
    assert (
        sc.fade_signal(flat, 97.0, "2026-11-10", today, s, {"report": "2026-11-10", "em": 0.05})
        is None
    )
    # No move recorded: against 3x the usual day (about 0.5%).
    f = sc.fade_signal(flat, 103.0, "2026-11-10", today, s, None)
    assert f["direction"] == "up" and "usual" in f["basis"]
    # Too long after the report, or on the report day itself.
    assert sc.fade_signal(flat, 92.0, "2026-11-03", today, s, None) is None
    assert sc.fade_signal(flat, 92.0, "2026-11-11", today, s, None) is None


@pytest.mark.anyio
async def test_post_earnings_fade_sells_against_the_move_when_on():
    class Priced(Source):
        async def quotes(self, symbols):
            out = await super().quotes(symbols)
            out["AAPL"]["quote"] = {"mark": 560.0, "netPercentChange": -1.0}
            return out

    def setup(settings):
        scanner, _, _ = harness(settings)
        scanner.source = Priced({"SPY": "ETF", "XLE": "ETF"})
        scanner.history = History([600.0 + (i % 2) for i in range(30)])
        scanner.earnings = EarningsAt({"AAPL": "2027-02-01"}, last={"AAPL": "2026-11-10"})
        return scanner

    off = setup(
        {
            "min_ic_credit": 0.15,
            "extreme_tilt": False,
            "shock_day_ratio": 1000,
            "setup_straddle": False,
        }
    )
    c = next(x for x in (await off.scan("sim", act=False))["candidates"] if x["symbol"] == "AAPL")
    assert c["fade"] is None and c["strategy"] == "Strangle"

    on = setup(
        {"min_ic_credit": 0.15, "extreme_tilt": False, "shock_day_ratio": 1000, "fade": True}
    )
    c = next(x for x in (await on.scan("sim", act=False))["candidates"] if x["symbol"] == "AAPL")
    assert c["fade"]["direction"] == "down" and c["strategy"] == "Short put"
    assert c["label"].startswith("Post-earnings fade (down 6.8% since the 2026-11-10 report")
    assert "against the post-earnings move" in c["label"]


def test_an_earnings_strangle_sits_twice_the_expected_move_away_by_default():
    s = sc.merged({})
    assert s["earnings_play_em"] == 2.0
    # Spot 590, expected move 10: strikes at or beyond 570 and 610.
    legs, label = sc.build_trade(rows(), True, s, None, (590.0, 10.0, s["earnings_play_em"]))
    assert label == "Strangle 570/610 (2× the ±10.00 expected move)"
    assert [x["quantity"] for x in legs] == [-1, -1]
    legs, label = sc.build_trade(rows(), True, s, None, (590.0, 30.0, 2.0))
    assert legs is None and "no strikes 2× the ±30.00 expected move away" in label


@pytest.mark.anyio
async def test_a_post_earnings_fade_is_never_proposed_under_iv_rank_20():
    class Priced(Source):
        async def quotes(self, symbols):
            out = await super().quotes(symbols)
            out["AAPL"]["quote"] = {"mark": 560.0, "netPercentChange": -1.0}
            return out

    class LowIv(Watchlist):
        async def rows(self):
            return [{"symbol": "AAPL", "ivr": {"rank": 15}}, {"symbol": "XLE", "ivr": {"rank": 10}}]

    scanner, _, _ = harness(
        {
            "min_ic_credit": 0.15,
            "extreme_tilt": False,
            "shock_day_ratio": 1000,
            "fade": True,
            "rich_iv30": 1,  # rich enough at any IV rank: still no fade under 20
        }
    )
    scanner.source = Priced({"SPY": "ETF", "XLE": "ETF"})
    scanner.watchlist = LowIv()
    scanner.history = History([600.0 + (i % 2) for i in range(30)])
    scanner.earnings = EarningsAt({"AAPL": "2027-02-01"}, last={"AAPL": "2026-11-10"})
    r = await scanner.scan("sim", act=False)
    assert "AAPL" not in [c["symbol"] for c in r["candidates"]]
    assert "IV rank 15, under 20" in {x["symbol"]: x["reason"] for x in r["skipped"]}["AAPL"]
    assert sc.merged({})["fade_min_ivr"] == 20
    with pytest.raises(ValueError, match="between 20"):
        sc.parse_form({"fade_min_ivr": "10"}, None)


@pytest.mark.anyio
async def test_a_scan_by_hand_runs_in_the_background_with_progress():
    scanner, _, _ = harness()
    release = asyncio.Event()
    real = scanner._check

    async def slow(*a, **k):
        await release.wait()
        return await real(*a, **k)

    scanner._check = slow
    scanner.start("sim", act=False)
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    v = await scanner.view("sim")
    assert v["running"]["total"] >= 1 and v["running"]["done"] == 0
    scanner.start("sim", act=False)  # a second press while running starts nothing new
    release.set()
    await scanner.tasks["sim"]
    v = await scanner.view("sim")
    assert v["running"] is None and v["error"] is None and v["last"] is not None

    async def broken(*a, **k):
        raise RuntimeError("Schwab said no")

    scanner._check = broken
    scanner.start("sim", act=False)
    await scanner.tasks["sim"]
    assert "Schwab said no" in (await scanner.view("sim"))["error"]


@pytest.mark.anyio
async def test_the_scan_reads_stored_price_history_without_asking_schwab():
    from app.extremes import PriceHistory
    from app.store import MemoryStore

    class NoSchwab:
        async def daily_closes(self, symbol, days):
            raise AssertionError("the scan must not fetch price history")

    store = MemoryStore()
    today = datetime(2026, 11, 19, 12, tzinfo=sc.ET)
    await store.upsert_prices("AAPL", [(date(2026, 11, 17), 230.0), (date(2026, 11, 18), 231.0)])
    h = PriceHistory(store, NoSchwab(), None, clock=lambda: today)
    assert await h.cached("AAPL") == [(date(2026, 11, 17), 230.0), (date(2026, 11, 18), 231.0)]
    assert await h.cached("MSFT") is None


@pytest.mark.anyio
async def test_the_scan_uses_what_the_app_already_holds():
    """Quotes, expirations, liquidity and float from the app's own reads; Schwab is asked only
    for the full chain of a symbol that passed everything else."""
    scanner, _, _ = harness()
    scanner.earnings = Earnings({"AAPL": "2027-01-28"})
    calls = []
    src = scanner.source

    class Counting:
        async def quotes(self, symbols):
            calls.append(("quotes", tuple(symbols)))
            return await src.quotes(symbols)

        async def expirations(self, symbol):
            calls.append(("expirations", symbol))
            return await src.expirations(symbol)

        async def option_chain(self, symbol, *a, **k):
            calls.append(("chain", symbol))
            return await src.option_chain(symbol, *a, **k)

    scanner.source = Counting()
    held = await src.quotes(["SPY", "AAPL", "XLE"])
    for q in held.values():
        q["quote"] = {"mark": 100.0}
    scanner.portfolios["sim"].quotes = held
    at = NOW.timestamp()
    scanner.watchlist.cache = {
        sym: {"at": at, "exp_dates": [EXP.isoformat(), WEEKLY.isoformat()]}
        for sym in ("SPY", "AAPL", "XLE")
    }
    # AAPL too thin by the watchlist's own read of the same expiration: never fetched.
    scanner.watchlist.cache["AAPL"].update(
        {"expiration": EXP.isoformat(), "spread_pct": 0.2, "atm_oi": 5000}
    )
    r = await scanner.scan("sim", act=False)
    reasons = {x["symbol"]: x["reason"] for x in r["skipped"]}
    assert "spread 20.0% is too wide" in reasons["AAPL"]
    # Only SPY, which passed every local check, needed Schwab: its full chain.
    assert calls == [("chain", "SPY")]


def test_presets_set_how_boldly_it_sells_and_leave_the_rest():
    from app import scanner as scan_mod

    s = scan_mod.merged({})
    assert scan_mod.preset_of(s) == "standard"
    saved = {"contracts": 2, "scan_time": "11:00"}
    c = scan_mod.merged(scan_mod.apply_preset(saved, "conservative"))
    assert scan_mod.preset_of(c) == "conservative"
    assert c["min_ivr"] == 40 and c["contracts"] == 2 and c["scan_time"] == "11:00"
    # Defined risk only: no cash-secured puts; the other presets turn them back on.
    assert c["setup_csp"] is False and c["undefined_ivr"] == 100
    e = scan_mod.merged(scan_mod.apply_preset(c, "earnings"))
    assert e["earnings_play"] and e["fade"] and e["min_ivr"] == 30 and e["setup_csp"]
    assert scan_mod.preset_of({**e, "min_ivr": 35}) is None  # Custom


@pytest.mark.anyio
async def test_finds_moving_with_a_big_holding_are_noted_and_placed_last(monkeypatch):
    scanner, _, _ = harness({"min_ic_credit": 0.15})

    class Stub:
        async def moves_with(self, symbol, big):
            assert big == {"QQQ": 0.2}
            return [("QQQ", 0.91, 0.2)] if symbol == "SPY" else []

    scanner.correlations = Stub()
    monkeypatch.setattr(sc.portfolio_view, "bp_by_underlying", lambda snap: {"QQQ": 20_000.0})
    r = await scanner.scan("sim", act=False)
    spy = next(c for c in r["candidates"] if c["symbol"] == "SPY")
    assert spy["moves_with"] == [{"symbol": "QQQ", "correlation": 0.91}]
    assert "moves with QQQ (0.91)" in spy["label"]
    others = [c for c in r["candidates"] if c["symbol"] != "SPY"]
    assert all(c["moves_with"] == [] for c in others)


@pytest.mark.anyio
async def test_a_saved_quiet_gap_of_60_becomes_80_once():
    scanner, _, _ = harness({"quiet_gap_days": 60, "contracts": 2})
    s = await scanner.settings()
    assert s["quiet_gap_days"] == 80 and s["contracts"] == 2
    # A value set after the upgrade stays, 60 too.
    saved = scanner.store.settings[sc.SETTINGS_KEY]
    saved["quiet_gap_days"] = 60
    assert (await scanner.settings())["quiet_gap_days"] == 60
    # Any other saved value is left as it was.
    other, _, _ = harness({"quiet_gap_days": 90})
    assert (await other.settings())["quiet_gap_days"] == 90


@pytest.mark.anyio
async def test_low_iv_and_range_bound_proposes_an_at_the_money_calendar():
    scanner, auto, _ = harness(ivr=20.0)
    back = date(2027, 1, 15)
    src = scanner.source

    class WithBackMonth:
        async def quotes(self, symbols):
            return await src.quotes(symbols)

        async def expirations(self, symbol):
            out = await src.expirations(symbol)
            out["expirationList"].append(
                {"expirationDate": back.isoformat(), "expirationType": "M"}
            )
            return out

        async def option_chain(self, symbol, start, end, strike_count=None):
            c = chain(start)
            if start == back:  # the later month costs more: a debit
                for side in ("putExpDateMap", "callExpDateMap"):
                    for strikes in c[side].values():
                        for (x,) in strikes.values():
                            x.update(mark=x["mark"] + 1.5, bid=x["bid"] + 1.5, ask=x["ask"] + 1.5)
            return c

    class Sideways:
        async def cached(self, symbol):
            return [
                (date(2026, 10, 1) + timedelta(days=i), 590 + (3 if i % 2 else -3))
                for i in range(30)
            ]

    scanner.source, scanner.history = WithBackMonth(), Sideways()
    r = await scanner.scan("sim")
    (c,) = [c for c in r["candidates"] if c["symbol"] == "SPY"]
    assert c["strategy"] == "Calendar", r
    assert c["tilt"] is None and "range-bound" in c["label"]
    # Sell the front month, buy the next monthly, at the strike nearest the price (590).
    legs = c["body"]["legs"]
    assert [x["symbol"] for x in legs] == ["SPY   261218P00590000", "SPY   270115P00590000"]
    assert [x["quantity"] for x in legs] == [-1, 1]
    assert "debit 1.50" in c["label"]
    assert "propose SPY" in r["acted"]


@pytest.mark.anyio
async def test_a_saved_calendar_ivr_of_25_becomes_tastylives_35_once():
    scanner, _, _ = harness({"calendar_max_ivr": 25})
    assert (await scanner.settings())["calendar_max_ivr"] == 35
    scanner.store.settings[sc.SETTINGS_KEY]["calendar_max_ivr"] = 25
    assert (await scanner.settings())["calendar_max_ivr"] == 25  # set after: kept
    other, _, _ = harness({"calendar_max_ivr": 20})
    assert (await other.settings())["calendar_max_ivr"] == 20


@pytest.mark.anyio
async def test_finds_and_their_proposals_are_cleared_once_the_date_changes():
    scanner, auto, _ = harness()
    await scanner.scan("sim")
    assert (await scanner.view("sim"))["last"]["candidates"]
    later = datetime(2026, 11, 11, 23, 59, tzinfo=ET)  # after the close, the same day: kept
    scanner.clock = auto.clock = lambda: later
    assert (await scanner.view("sim"))["last"]["candidates"]
    await auto.tick()
    assert (await auto.view())["proposals"]
    nxt = datetime(2026, 11, 12, 0, 1, tzinfo=ET)  # the next day, market closed: cleared
    scanner.clock = auto.clock = lambda: nxt
    assert (await scanner.view("sim"))["last"]["candidates"] == []
    assert (await auto.view())["proposals"] == []  # left out before any pass
    await auto.tick()
    assert [p["status"] for p in (await auto.load())["proposals"]] == ["expired"]
    assert (await auto.view())["proposals"] == []


@pytest.mark.anyio
async def test_a_setup_that_builds_replaces_the_trade(monkeypatch):
    from app import setups
    from app.options import option_symbol

    def lizard(key, rows_, s, nd, mid):
        return [
            {"symbol": option_symbol("SPY", EXP, "P", 570), "quantity": -1, "effect": "open"},
            {"symbol": option_symbol("SPY", EXP, "C", 610), "quantity": -1, "effect": "open"},
            {"symbol": option_symbol("SPY", EXP, "C", 615), "quantity": 1, "effect": "open"},
        ], "Jade lizard 570P / 610-615C: credit 5.10 > 5 width, no upside risk"

    monkeypatch.setattr(setups, "build", lizard)
    scanner, _, _ = harness({"shock_day_ratio": 1000})
    scanner.history = History([600 - i * 0.05 for i in range(250)])
    scanner.source = QuoteSource({"SPY": "ETF", "XLE": "ETF"}, 585.0, -2.5)
    (c,) = (await scanner.scan("sim", act=False))["candidates"]
    assert c["setup"] == "lizard" and c["strategy"] == "Jade lizard"
    assert c["title"] == "Jade lizard 570P / 610-615C"
    detail = sc._detail(c)
    assert "no upside risk" in detail and "near its lows" in detail
    assert c["view"] == "bullish" and len(c["body"]["legs"]) == 3


# High IV at the money, the wheel, broken wings, low-IV diagonals ----------------------------


def _spy(r):
    return next(c for c in r["candidates"] if c["symbol"] == "SPY")


@pytest.mark.anyio
async def test_very_high_iv_sells_a_straddle_or_an_iron_fly(monkeypatch):
    scanner, _, _ = harness({"min_ic_credit": 0.1}, ivr=80.0)
    c = _spy(await scanner.scan("sim", act=False))
    assert c["strategy"] == "Straddle" and c["title"] == "Straddle 590"
    syms = [x["symbol"] for x in c["body"]["legs"]]
    assert syms == ["SPY   261218P00590000", "SPY   261218C00590000"]
    assert c["body"]["profit_target"] == 0.25  # tastylive: straddles at 25%
    assert "very expensive" in c["plain"] and "stays near that price" in c["plain"]
    # Defined risk only (undefined needs IV rank 90 here): the iron fly, wings at 10 delta.
    fly, _, _ = harness({"min_ic_credit": 0.1, "undefined_ivr": 90}, ivr=80.0)
    c = _spy(await fly.scan("sim", act=False))
    assert c["strategy"] == "Iron fly" and c["title"] == "Iron fly 560/590/620"
    # Under the straddle's IV rank: the strangle, as before.
    low, _, _ = harness(ivr=60.0)
    assert _spy(await low.scan("sim", act=False))["strategy"] == "Strangle"


@pytest.mark.anyio
async def test_very_high_iv_leaning_bullish_is_a_big_lizard(monkeypatch):
    scanner, _, _ = harness(ivr=80.0)
    snap = scanner.portfolios["sim"].snapshot
    snap["bands"] = {
        "bias": "neutral",
        "delta": {"value": -0.09, "min": -0.05, "max": 0.05, "state": "below"},
        "theta": {},
    }
    # No call here leaves a credit over its width: the usual trade, and the card says why.
    c = _spy(await scanner.scan("sim", act=False))
    assert c["strategy"] == "Strangle" and "Big lizard: no call" in c["setup_note"]
    # A 592 call at 6.00: 14.00 - 6.00 = 8.00 over its 2 width.
    monkeypatch.setitem(BOOK, 592, (0.55, 9.0, 0.45, 6.0))
    c = _spy(await scanner.scan("sim", act=False))
    assert c["strategy"] == "Big lizard" and c["title"] == "Big lizard 590/592C"
    assert "no risk if SPY rises" in c["plain"]


@pytest.mark.anyio
async def test_would_own_sells_a_cash_secured_put_only_with_the_cash():
    scanner, _, _ = harness()
    await scanner.store.set_setting(sc.WOULD_OWN_KEY, {"SPY": 100})
    # Without the cash: the next trade in your order, and the card says why.
    c = _spy(await scanner.scan("sim", act=False))
    assert c["strategy"] == "Strangle"
    assert "Would own, but a 570 put needs 57,000 of cash" in c["setup_note"]
    scanner.portfolios["sim"].snapshot["account"]["cash"] = 60_000.0
    c = _spy(await scanner.scan("sim", act=False))
    assert c["strategy"] == "Cash-secured put" and c["view"] == "would_own"
    assert [x["quantity"] for x in c["body"]["legs"]] == [-1]
    assert "you said you would own" in c["plain"] and "never margin" in c["plain"]


@pytest.mark.anyio
async def test_shares_with_no_call_get_a_covered_call_over_their_cost():
    scanner, _, _ = harness()
    snap = scanner.portfolios["sim"].snapshot
    stock = {
        "kind": "EQUITY",
        "symbol": "XLE",
        "quantity": 250,
        "avg_price": 600.0,
        "mark": 600.0,
        "put_call": None,
        "strike": None,
    }
    snap["underlyings"] = [
        {
            "symbol": "XLE",
            "price": 600.0,
            "core": {"shares": 50},
            "strategies": [
                {
                    "name": "Stock",
                    "trade_id": None,
                    "legs": [stock],
                    "numbers": {},
                    "flags": [],
                    "defined_risk": False,
                }
            ],
        }
    ]
    r = await scanner.scan("sim", act=False)
    c = next(x for x in r["candidates"] if x["strategy"] == "Covered call")
    # 250 shares less 50 core: two calls, at 610 (30 delta is 590, under the 600 cost).
    assert c["symbol"] == "XLE" and c["title"] == "Covered call 610"
    assert [x["quantity"] for x in c["body"]["legs"]] == [-2]
    assert "200 shares of XLE with no call" in c["plain"]
    off, _, _ = harness({"setup_covered_call": False})
    off.portfolios["sim"].snapshot["underlyings"] = snap["underlyings"]
    r = await off.scan("sim", act=False)
    assert not any(x["strategy"] == "Covered call" for x in r["candidates"])


@pytest.mark.anyio
async def test_low_iv_leaning_bullish_buys_a_poor_mans_covered_call():
    scanner, _, _ = harness(ivr=20.0)
    back = date(2027, 1, 15)
    src = scanner.source

    class WithBackMonth:
        async def quotes(self, symbols):
            return await src.quotes(symbols)

        async def expirations(self, symbol):
            out = await src.expirations(symbol)
            out["expirationList"].append(
                {"expirationDate": back.isoformat(), "expirationType": "M"}
            )
            return out

        async def option_chain(self, symbol, start, end, strike_count=None):
            c = chain(start)
            if start == back:
                for side in ("putExpDateMap", "callExpDateMap"):
                    for strikes in c[side].values():
                        for (x,) in strikes.values():
                            x.update(mark=x["mark"] + 1.5, bid=x["bid"] + 1.5, ask=x["ask"] + 1.5)
            return c

    class Rising:  # trending up: not range-bound, so no calendar
        async def cached(self, symbol):
            return [(date(2026, 10, 1) + timedelta(days=i), 560 * 1.002**i) for i in range(30)]

    scanner.source, scanner.history = WithBackMonth(), Rising()
    snap = scanner.portfolios["sim"].snapshot
    snap["bands"] = {
        "bias": "neutral",
        "delta": {"value": -0.09, "min": -0.05, "max": 0.05, "state": "below"},
        "theta": {},
    }
    c = _spy(await scanner.scan("sim", act=False))
    assert c["strategy"] == "Poor man's covered call"
    assert [x["symbol"] for x in c["body"]["legs"]] == [
        "SPY   261218C00610000",  # sell the front 30-delta-ish call
        "SPY   270115C00570000",  # buy the back 70-delta-ish call
    ]
    assert "stand-in for 100 shares" in c["plain"] and "cheap right now" in c["plain"]
    # Not leaning bullish: nothing in low IV unless range-bound.
    snap["bands"]["delta"]["state"] = "inside"
    r = await scanner.scan("sim", act=False)
    assert not any(x["symbol"] == "SPY" for x in r["candidates"])


@pytest.mark.anyio
async def test_one_side_defined_risk_is_a_broken_wing_butterfly_first(monkeypatch):
    scanner, _, _ = harness({"undefined_ivr": 90, "extreme_tilt": True})
    _extreme_drop(scanner)
    # Two short 575 puts (0.25 delta), the near wing 580, the far wing the narrowest wider
    # one that pays: 565, for 2 x 2.70 - 3.50 - 1.60 = 0.30.
    monkeypatch.setitem(BOOK, 575, (0.20, 2.70, 0.80, 17.5))
    monkeypatch.setitem(BOOK, 580, (0.30, 3.50, 0.70, 13.5))
    c = _spy(await scanner.scan("sim", act=False))
    assert c["strategy"] == "Put broken-wing butterfly", c["label"]
    assert c["title"] == "Put broken-wing butterfly 565/575/580"
    qs = [(x["symbol"][-8:], x["quantity"]) for x in c["body"]["legs"]]
    assert qs == [("00580000", 1), ("00575000", -2), ("00565000", 1)]
    assert "no risk if SPY rises" in c["plain"] and "leans bullish" in c["plain"]
    off, _, _ = harness({"undefined_ivr": 90, "extreme_tilt": True, "setup_bwb": False})
    _extreme_drop(off)
    r = await off.scan("sim", act=False)
    # Switched off: the vertical, as before (here none pays a third of its width).
    skip = next(x for x in r["skipped"] if x["symbol"] == "SPY")
    assert "no put spread" in skip["reason"]


def _hold_spy(scanner, shares, put_contracts=0):
    snap = scanner.portfolios["sim"].snapshot
    stock = {
        "kind": "EQUITY",
        "symbol": "SPY",
        "quantity": shares,
        "avg_price": 580.0,
        "mark": 590.0,
        "put_call": None,
        "strike": None,
    }
    sts = [
        {
            "name": "Stock",
            "trade_id": None,
            "legs": [stock],
            "numbers": {},
            "flags": [],
            "defined_risk": False,
        }
    ]
    if put_contracts:
        put = {
            "kind": "OPTION",
            "symbol": "SPY   261218P00560000",
            "quantity": -put_contracts,
            "avg_price": 1.0,
            "mark": 1.2,
            "put_call": "P",
            "strike": 560.0,
            "expiration": "2026-11-20",
        }
        sts.append(
            {
                "name": "Short put",
                "trade_id": None,
                "legs": [put],
                "numbers": {"expiration": "2026-11-20"},
                "flags": [],
                "defined_risk": False,
            }
        )
    snap["underlyings"] = [{"symbol": "SPY", "price": 590.0, "strategies": sts}]
    snap["account"]["cash"] = 500_000.0


@pytest.mark.anyio
async def test_one_trade_per_stock_in_your_order_and_puts_sized_to_your_share_limit():
    # 100 SPY held, Would own up to 400: one find for SPY, the first in your order.
    scanner, _, _ = harness({"contracts": 3})
    await scanner.store.set_setting(sc.WOULD_OWN_KEY, {"SPY": 400})
    _hold_spy(scanner, 100)
    r = await scanner.scan("sim", act=False)
    spy = [c for c in r["candidates"] if c["symbol"] == "SPY"]
    assert len(spy) == 1 and spy[0]["strategy"] == "Covered call"
    # Puts first: sized to the limit, 400 less the 100 held, so 3 contracts.
    scanner2, _, _ = harness({"contracts": 5, "setup_order": ["csp"]})
    await scanner2.store.set_setting(sc.WOULD_OWN_KEY, {"SPY": 400})
    _hold_spy(scanner2, 100)
    c = _spy(await scanner2.scan("sim", act=False))
    assert c["strategy"] == "Cash-secured put"
    assert [x["quantity"] for x in c["body"]["legs"]] == [-3]
    # A short put that could be assigned counts too: 400 - 100 - 200 leaves 1 contract.
    _hold_spy(scanner2, 100, put_contracts=2)
    c = _spy(await scanner2.scan("sim", act=False))
    assert c["strategy"] == "Cash-secured put" and c["body"]["legs"][0]["quantity"] == -1
    # At the limit: no put; the next in your order instead.
    _hold_spy(scanner2, 400)
    c = _spy(await scanner2.scan("sim", act=False))
    assert c["strategy"] != "Cash-secured put"


def test_the_trade_order_is_saved_from_settings_each_trade_once():
    out = sc.parse_form({"setup_order_1": "standard", "setup_order_2": "csp"}, None)
    assert out["setup_order"][:2] == ["standard", "csp"] and len(out["setup_order"]) == 6
    with pytest.raises(ValueError, match="each trade once"):
        sc.parse_form({"setup_order_1": "csp", "setup_order_2": "csp"}, None)
    fields = sc.scan_fields(sc.merged({}))
    html = str(sc.plain.as_html("⟦setup_order⟧", fields, None, "s"))
    assert html.count("<select") == 6 and 'name="setup_order_1"' in html
    assert sc.plain.as_text("⟦setup_order⟧", fields).startswith("Covered call on shares you hold")


def test_trades_are_grouped_by_the_volatility_bet_they_make():
    k = sc.kind_of
    assert k("Strangle") == k("Straddle") == k("Short put") == "short, undefined risk"
    assert k("Iron condor") == k("Iron fly") == k("Put spread") == "short, defined risk"
    assert k("Big lizard") == k("Put broken-wing butterfly") == "short, defined risk"
    assert k("Calendar") == k("Diagonal") == k("Poor man's covered call") == "long volatility"
    assert k("Covered call") is None and k("Cash-secured put") is None and k("Stock") is None


def test_a_kind_is_crowded_past_half_of_four_or_more_open_trades():
    assert sc.crowded_kinds(["Strangle", "Straddle", "Strangle"]) == {}  # under four
    assert sc.crowded_kinds(["Strangle", "Straddle", "Short put", "Iron condor"]) == {
        "short, undefined risk": (3, 4)
    }
    assert sc.crowded_kinds(["Strangle", "Strangle", "Iron condor", "Calendar"]) == {}  # half
    assert sc.crowded_kinds(["Covered call"] * 5 + ["Strangle"]) == {}  # shares do not count


@pytest.mark.anyio
async def test_a_crowded_kind_is_noted_and_placed_last_unless_switched_off():
    def strat(i, name):
        return {"trade_id": i, "name": name, "numbers": {}}

    held = [strat(1, "Strangle"), strat(2, "Strangle"), strat(3, "Straddle"), strat(4, "Calendar")]
    scanner, _, _ = harness({"min_ic_credit": 0.15})
    scanner.portfolios["sim"].snapshot["underlyings"] = [{"symbol": "ZZZ", "strategies": held}]
    r = await scanner.scan("sim", act=False)
    crowded = [c for c in r["candidates"] if c["crowded_kind"]]
    assert crowded and all(c["strategy"] == "Strangle" for c in crowded)
    assert all(
        "3 of your 4 open trades are already short, undefined risk" in c["label"] for c in crowded
    )
    off, _, _ = harness({"min_ic_credit": 0.15, "mix_setups": False})
    off.portfolios["sim"].snapshot["underlyings"] = [{"symbol": "ZZZ", "strategies": held}]
    r = await off.scan("sim", act=False)
    assert not any(c["crowded_kind"] for c in r["candidates"])


def test_mixing_setups_is_a_setting_on_by_default():
    assert sc.merged({})["mix_setups"] is True
    form = {"_form": "scanner"}
    assert sc.parse_form(form, sc.merged({}))["mix_setups"] is False
    assert sc.parse_form({**form, "mix_setups": "on"}, sc.merged({}))["mix_setups"] is True


@pytest.mark.anyio
async def test_a_saved_30_day_just_reported_window_moves_to_80_once():
    scanner, _, _ = harness({"quiet_recent_days": 30, "quiet_gap_days": 80})
    assert (await scanner.settings())["quiet_recent_days"] == 80
    # Set again afterwards, it stays.
    saved = await scanner.store.get_setting(sc.SETTINGS_KEY)
    saved["quiet_recent_days"] = 30
    await scanner.store.set_setting(sc.SETTINGS_KEY, saved)
    assert (await scanner.settings())["quiet_recent_days"] == 30


@pytest.mark.anyio
async def test_a_saved_45_day_window_end_moves_to_60_once():
    scanner, _, _ = harness({"max_dte": 45})
    assert (await scanner.settings())["max_dte"] == 60
    saved = await scanner.store.get_setting(sc.SETTINGS_KEY)
    saved["max_dte"] = 45
    await scanner.store.set_setting(sc.SETTINGS_KEY, saved)
    assert (await scanner.settings())["max_dte"] == 45
    assert sc.DEFAULTS["max_dte"] == 60
