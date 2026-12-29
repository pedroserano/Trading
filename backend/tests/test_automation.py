import time
from datetime import date, datetime

import pytest

from app import automation as auto
from app.automation import Action, AutomationService, decide, merged_settings, parse_settings, sides
from app.main import OrderIn
from app.notify import ET
from app.options import option_symbol
from app.orders import Ticket, TicketLeg, apply_quotes, prices
from app.sim import SimBroker
from app.store import MemoryStore
from app.strategies import Rules

EXP = date(2026, 12, 18)
NEXT = date(2027, 1, 15)
NOW = datetime(2026, 11, 11, 11, 0, tzinfo=ET)


@pytest.fixture
def anyio_backend():
    return "asyncio"


def sym(pc, k, exp=EXP):
    return option_symbol("SPY", exp, pc, k)


def q(bid, ask):
    return {"quote": {"bidPrice": bid, "askPrice": ask, "mark": round((bid + ask) / 2, 4)}}


def leg(pc, k, n, delta=-0.16, exp=EXP):
    return {
        "symbol": sym(pc, k, exp),
        "kind": "OPTION",
        "put_call": pc,
        "strike": k,
        "expiration": exp.isoformat(),
        "quantity": n,
        "delta": delta,
    }


def strat(
    name="Strangle", dte=37, flags=(), defined=False, rolls=0, legs=None, tid=1, open_value=580.0
):
    legs = legs or [leg("P", 555, -1, -0.16), leg("C", 610, -1, 0.15)]
    return {
        "trade_id": tid,
        "rolls": rolls,
        "name": name,
        "defined_risk": defined,
        "flags": [{"kind": f} for f in flags],
        "legs": legs,
        "numbers": {
            "dte": dte,
            "open_value": open_value,
            "contracts": 1,
            "expiration": EXP.isoformat(),
        },
    }


ALL = {r: "auto" for r in auto.RULES}


def kinds(actions):
    return [(a.rule, a.kind) for a in actions]


# Deciding --------------------------------------------------------------------------------


def test_decide_follows_the_rules():
    s = merged_settings({})
    r = Rules()
    assert kinds(decide(strat(), 590, r, s, ALL)) == [("profit", "target")]
    assert kinds(decide(strat(dte=20), 590, r, s, ALL)) == [("dte", "roll"), ("profit", "target")]
    assert ("dte", "close") in kinds(decide(strat(dte=20, defined=True), 590, r, s, ALL))
    assert ("dte", "roll") in kinds(decide(strat(dte=20, rolls=3), 590, r, s, ALL))  # no cap
    capped = {**s, "max_rolls": 3}
    assert ("dte", "close") in kinds(decide(strat(dte=20, rolls=3), 590, r, capped, ALL))
    # IV rank decides between rolling and closing.
    low = decide(strat(dte=20), 590, r, s, ALL, ivr=12)
    assert ("dte", "close") in kinds(low) and "IV rank 12" in low[0].reason
    assert ("dte", "roll") in kinds(decide(strat(dte=20), 590, r, s, ALL, ivr=40))
    assert ("tested", "roll_untested") in kinds(decide(strat(flags=["tested"]), 590, r, s, ALL))
    ic = strat(name="Iron condor", flags=["tested"], defined=True)
    # Tested by delta only: an iron condor waits for the price to reach a short strike.
    assert not any(a.rule == "tested" for a in decide(ic, 590, r, s, ALL))
    assert ("tested", "roll_untested_vertical") in kinds(decide(ic, 612, r, s, ALL))
    at_delta = {**s, "ic_roll_at_strike": False}
    assert ("tested", "roll_untested_vertical") in kinds(decide(ic, 590, r, at_delta, ALL))
    no_ic = {**s, "roll_ic_untested": False}
    assert ("tested", "notify") in kinds(decide(ic, 590, r, no_ic, ALL))
    assert kinds(decide(strat(flags=["loss"]), 590, r, s, ALL))[0] == ("loss", "close")
    assert kinds(decide(strat(dte=0), 620, r, s, ALL))[0] == ("expiry", "close")
    assert not any(a.rule == "expiry" for a in decide(strat(dte=0), 580, r, s, ALL))
    # Profit below auto: close only once the target is reached.
    lv = {**ALL, "profit": "propose"}
    assert kinds(decide(strat(), 590, r, s, lv)) == []
    assert kinds(decide(strat(flags=["profit"]), 590, r, s, lv)) == [("profit", "close")]
    # Off means off.
    assert decide(strat(dte=20, flags=["loss"]), 590, r, s, {r_: "off" for r_ in ALL}) == []


def test_iron_condor_rolls_by_side_and_closes_whole():
    ic = strat(
        name="Iron condor",
        defined=True,
        legs=[leg("P", 550, 1), leg("P", 555, -1), leg("C", 610, -1), leg("C", 615, 1)],
    )
    assert [len(x) for x in sides(ic, "close")] == [4]
    assert [{x["put_call"] for x in side} for side in sides(ic, "roll")] == [{"P"}, {"C"}]


def test_target_expiration_stays_within_30_to_45_dte():
    exps = [
        {"date": "2026-12-04", "dte": 23, "monthly": False},
        {"date": "2026-12-11", "dte": 30, "monthly": False},
        {"date": "2026-12-18", "dte": 37, "monthly": True},
        {"date": "2026-12-24", "dte": 43, "monthly": False},
        {"date": "2027-01-15", "dte": 65, "monthly": True},
    ]
    # The monthly in the window first.
    assert auto.target_expiration(exps, "2026-12-01", 45) == "2026-12-18"
    # No later monthly within 30-45: a weekly in the window, never the 65 DTE monthly.
    assert auto.target_expiration(exps, "2026-12-18", 45) == "2026-12-24"
    # Nothing later in the window: None, and the trade closes instead.
    assert auto.target_expiration(exps, "2026-12-24", 45) is None


def test_settings_form_is_validated():
    s = auto.parse_settings(
        {
            "level_dte": "auto",
            "max_concession": "40",
            "daily_cap": "5",
            "window_start": "10:00",
            "window_end": "15:00",
        },
        None,
    )
    assert (s["levels"]["dte"], s["max_concession"], s["daily_cap"]) == ("auto", 0.4, 5)
    with pytest.raises(ValueError, match="between"):
        auto.parse_settings({"daily_cap": "0"}, None)
    with pytest.raises(ValueError, match="window"):
        auto.parse_settings({"window_start": "15:00", "window_end": "10:00"}, None)
    with pytest.raises(ValueError, match="unknown level"):
        auto.parse_settings({"level_dte": "yolo"}, None)


# Running ---------------------------------------------------------------------------------


class Prefs:
    async def rules(self):
        return Rules()


class Notifier:
    enabled = True

    def __init__(self):
        self.sent = []

    async def send(self, title, message, url="", priority=0):
        self.sent.append((title, message))


class Portfolio:
    def __init__(self, strategies, spot=590.0):
        self.snapshot = {
            "session": "open",
            "data": {"quotes_at": time.time()},
            "underlyings": [{"symbol": "SPY", "price": spot, "strategies": strategies}],
        }


class Source:
    async def expirations(self, symbol):
        return {
            "expirationList": [
                {"expirationDate": "2026-12-18", "expirationType": "M"},
                {"expirationDate": "2027-01-15", "expirationType": "M"},
            ]
        }

    async def option_chain(self, symbol, start, end, strike_count=None):
        exp = start
        key = f"{exp.isoformat()}:{(exp - NOW.date()).days}"

        def c(pc, k, d):
            return [{"symbol": sym(pc, k, exp), "bid": 1.0, "ask": 1.1, "delta": d}]

        return {
            "underlyingPrice": 590,
            "putExpDateMap": {key: {"555.0": c("P", 555, -0.16), "570.0": c("P", 570, -0.3)}},
            "callExpDateMap": {key: {"610.0": c("C", 610, 0.15)}},
        }


class Harness:
    """A real simulated broker; quotes for previews and fills can differ to test stepping."""

    def __init__(self, strategies, quotes, fill_quotes=None, settings=None):
        self.store = MemoryStore()
        # The fake chain's next monthly is 65 DTE away (NOW is mid-November, not 21 DTE): a
        # 65 DTE roll target keeps it inside the roll window.
        self.store.settings[auto.SETTINGS_KEY] = {"roll_target_dte": 65, **(settings or {})}
        self.broker = SimBroker(self.store, 10_000, clock=lambda: NOW)
        self.quotes = quotes
        self.fill_quotes = fill_quotes or quotes
        self.notifier = Notifier()
        self.portfolio = Portfolio(strategies)
        self.svc = AutomationService(
            self.store,
            self.portfolio,
            self.broker,
            Source(),
            Prefs(),
            self.notifier,
            self.submit,
            clock=lambda: NOW,
        )

    async def submit(self, raw, place):
        body = OrderIn(**raw)
        t = Ticket(
            legs=[TicketLeg.parse(x.symbol, x.quantity, x.effect) for x in body.legs],
            intent=body.intent,
            duration=body.duration,
            limit_net=body.limit_net,
            trade_id=body.trade_id,
        )
        apply_quotes(t, self.quotes)
        p = prices(t)
        if not place:
            return {"errors": [], "prices": p}
        return await self.broker.place(t, self.fill_quotes)

    async def open_strangle(self, profit_target=None):
        t = Ticket(
            legs=[
                TicketLeg.parse(sym("P", 555), -1, "open"),
                TicketLeg.parse(sym("C", 610), -1, "open"),
            ],
            limit_net=5.80,
            profit_target=profit_target,
        )
        q0 = {
            "SPY": {"quote": {"mark": 590.0}},
            sym("P", 555): q(3.0, 3.2),
            sym("C", 610): q(2.6, 2.8),
        }
        await self.broker.place(t, q0)
        return (await self.broker.snapshot())["trades"][-1]["id"]

    def working(self):
        return [o for o in self.broker.state["orders"] if o["status"] == "WORKING"]


QUOTES = {
    "SPY": {"quote": {"mark": 590.0}},
    sym("P", 555): q(2.0, 2.2),
    sym("C", 610): q(1.8, 2.0),
    sym("P", 555, NEXT): q(4.0, 4.2),
    sym("C", 610, NEXT): q(3.6, 3.8),
}


@pytest.mark.anyio
async def test_profit_target_rests_and_is_not_duplicated():
    h = Harness([], QUOTES)
    tid = await h.open_strangle()
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid=tid)]
    await h.svc.set_trade(tid, True)
    assert await h.svc.tick() == ["target"]
    (target,) = h.working()
    assert target["limit_net"] == -2.90 and target["duration"] == "GTC"
    assert await h.svc.tick() == []  # already resting at the right price
    assert len(h.working()) == 1


@pytest.mark.anyio
async def test_a_roll_cancels_the_resting_profit_target_instead_of_clashing_with_it():
    h = Harness([], QUOTES, settings={"levels": {"dte": "auto"}, "grace_minutes": 0})
    tid = await h.open_strangle()
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid=tid)]
    await h.svc.set_trade(tid, True)
    assert await h.svc.tick() == ["target"]
    (target,) = h.working()
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid=tid, dte=20)]
    assert "place dte" in await h.svc.tick()
    working = h.working()
    assert len(working) == 1 and working[0]["intent"] in ("close", "roll")
    assert not any(o["id"] == target["id"] for o in working)
    assert (await h.svc.view())["trades"][str(tid)]["enabled"] is True
    log = (await h.svc.view(log=True))["log"]
    assert any("cancelled to make room" in x["text"] for x in log)


@pytest.mark.anyio
async def test_switched_off_trades_and_a_pause_are_left_alone():
    h = Harness([], QUOTES)
    tid = await h.open_strangle()
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid=tid)]
    assert await h.svc.tick() == []
    await h.svc.set_trade(tid, True)
    await h.svc.set_paused(True)
    assert await h.svc.tick() == []
    await h.svc.set_paused(False)
    h.portfolio.snapshot["data"]["quotes_at"] = time.time() - 600
    assert await h.svc.tick() == ["paused: stale"]
    assert (await h.svc.view())["paused"] is True


@pytest.mark.anyio
async def test_dte_roll_is_proposed_once_then_placed_on_accept():
    h = Harness([], QUOTES, settings={"levels": {"profit": "off"}})
    tid = await h.open_strangle()
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid=tid, dte=20)]
    await h.svc.set_trade(tid, True)
    assert await h.svc.tick() == ["propose dte"]
    assert await h.svc.tick() == []
    (p,) = (await h.svc.view())["proposals"]
    legs = p["bodies"][0]["legs"]
    assert {x["symbol"] for x in legs if x["effect"] == "open"} == {
        sym("P", 555, NEXT),
        sym("C", 610, NEXT),
    }
    assert len([m for m in h.notifier.sent if "Proposed" in m[1]]) == 1
    assert await h.svc.accept(p["id"]) == ["place dte"]
    roll = h.broker.state["orders"][-1]
    assert roll["intent"] == "roll" and roll["limit_net"] == pytest.approx(3.80)
    assert (await h.svc.view())["proposals"] == []
    # A dismissed proposal does not come back.
    h2 = Harness([], QUOTES, settings={"levels": {"profit": "off"}})
    tid2 = await h2.open_strangle()
    h2.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid=tid2, dte=20)]
    await h2.svc.set_trade(tid2, True)
    await h2.svc.tick()
    await h2.svc.dismiss((await h2.svc.view())["proposals"][0]["id"])
    assert await h2.svc.tick() == []


@pytest.mark.anyio
async def test_auto_close_steps_toward_natural_then_gives_up():
    # Previews see mid 4.00 debit; fills need 4.10, so the order has to chase.
    fill = {**QUOTES, sym("P", 555): q(2.0, 2.4), sym("C", 610): q(1.8, 2.0)}
    h = Harness([], QUOTES, fill_quotes=fill, settings={"levels": {"loss": "auto"}})
    tid = await h.open_strangle(profit_target=0.5)
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid=tid, flags=["loss"])]
    await h.svc.set_trade(tid, True)
    assert "place loss" in await h.svc.tick()
    (order,) = h.working()  # the closing order replaced the profit target
    assert order["limit_net"] == -4.00 and order["duration"] == "DAY"
    steps = []
    for _ in range(10):
        for info in h.svc.state["orders"].values():
            info["stepped_at"] = 0
        steps += await h.svc.tick()
    # Natural is 4.20 debit; a 25% concession allows up to 4.05: five steps, then cancel.
    assert len([x for x in steps if x.startswith("step")]) == 5
    assert any(x.startswith("cancel") for x in steps)
    # Only the profit target is back at rest.
    assert [o["duration"] for o in h.working()] == ["GTC"]
    assert any("not filled" in m[0] for m in h.notifier.sent)
    # It does not start over by itself.
    assert all(not x.startswith("place") for x in await h.svc.tick())


@pytest.mark.anyio
async def test_a_roll_without_the_minimum_credit_closes_instead():
    h = Harness(
        [], QUOTES, settings={"min_roll_credit": 5.0, "levels": {"dte": "auto", "profit": "off"}}
    )
    tid = await h.open_strangle()
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid=tid, dte=20)]
    await h.svc.set_trade(tid, True)
    assert await h.svc.tick() == ["place dte"]
    order = h.broker.state["orders"][-1]
    assert order["intent"] == "close" and len(order["legs"]) == 2
    assert any("closing instead" in x["text"] for x in h.svc.state["log"])


@pytest.mark.anyio
async def test_daily_cap_pauses_automation():
    h = Harness([], QUOTES, settings={"daily_cap": 1, "levels": {"loss": "auto", "profit": "off"}})
    tid = await h.open_strangle()
    tid2 = await h.open_strangle()
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [
        strat(tid=tid, flags=["loss"]),
        strat(tid=tid2, flags=["loss"]),
    ]
    for t in (tid, tid2):
        await h.svc.set_trade(t, True)
    done = await h.svc.tick()
    assert done.count("place loss") == 1
    assert (await h.svc.view())["paused"] is True


def test_action_is_a_plain_record():
    assert Action("loss", "close", "x").kind == "close"


class WideSource(Source):
    """A chain every $5 from 540 to 640 around 590, deltas moving 0.012 a dollar."""

    async def option_chain(self, symbol, start, end, strike_count=None):
        exp = start
        key = f"{exp.isoformat()}:{(exp - NOW.date()).days}"
        puts, calls = {}, {}
        for k in range(540, 645, 5):
            pd = -max(0.02, min(0.98, 0.5 - (590 - k) * 0.012))
            cd = max(0.02, min(0.98, 0.5 - (k - 590) * 0.012))
            puts[f"{k:.1f}"] = [{"symbol": sym("P", k, exp), "bid": 1.0, "ask": 1.1, "delta": pd}]
            calls[f"{k:.1f}"] = [{"symbol": sym("C", k, exp), "bid": 1.0, "ask": 1.1, "delta": cd}]
        return {
            "underlyingPrice": 590,
            "putExpDateMap": {key: puts},
            "callExpDateMap": {key: calls},
        }


def make_tested_svc():
    h = Harness([], QUOTES)
    h.svc.source = WideSource()
    return h.svc


def opened(body):
    return sorted(x["symbol"] for x in body["legs"] if x["effect"] == "open")


@pytest.mark.anyio
async def test_untested_side_rolls_to_the_tested_delta_or_a_fixed_one():
    svc = make_tested_svc()
    await svc.load()
    st = strat(legs=[leg("P", 555, -1, -0.08), leg("C", 600, -1, 0.38)], flags=["tested"])
    u = {"symbol": "SPY", "price": 596}
    base = {"account": "sim", "trade_id": 1, "duration": "DAY"}
    act = Action("tested", "roll_untested", "x")
    (b,) = await svc._untested_bodies(st, u, act, merged_settings({}), base)
    assert opened(b) == [sym("P", 580)]  # 0.38 delta, matching the tested call
    (b,) = await svc._untested_bodies(
        st, u, act, merged_settings({"untested_target": "fixed"}), base
    )
    assert opened(b) == [sym("P", 575)]  # nearest 0.30


@pytest.mark.anyio
async def test_iron_condor_rolls_its_untested_vertical_at_the_same_width():
    svc = make_tested_svc()
    await svc.load()
    st = strat(
        name="Iron condor",
        defined=True,
        flags=["tested"],
        legs=[
            leg("P", 545, 1, -0.04),
            leg("P", 555, -1, -0.08),
            leg("C", 600, -1, 0.38),
            leg("C", 610, 1, 0.26),
        ],
    )
    u = {"symbol": "SPY", "price": 596}
    base = {"account": "sim", "trade_id": 1, "duration": "DAY"}
    (b,) = await svc._untested_bodies(
        st, u, Action("tested", "roll_untested_vertical", "x"), merged_settings({}), base
    )
    assert len(b["legs"]) == 4 and opened(b) == sorted([sym("P", 570), sym("P", 580)])
    closed = {x["symbol"]: x["quantity"] for x in b["legs"] if x["effect"] == "close"}
    assert closed == {sym("P", 555): 1, sym("P", 545): -1}


@pytest.mark.anyio
async def test_untested_rolls_stop_at_the_limit_for_the_expiration():
    svc = make_tested_svc()
    await svc.load()
    st = strat(legs=[leg("P", 555, -1, -0.08), leg("C", 600, -1, 0.38)], flags=["tested"])
    svc.state["untested"] = {f"1:{EXP.isoformat()}": 2}
    done = []
    await svc._handle(
        st,
        {"symbol": "SPY", "price": 596},
        Action("tested", "roll_untested", "x"),
        "auto",
        merged_settings({}),
        Rules(),
        done,
    )
    assert done == [] and any("roll limit" in x["text"] for x in svc.state["log"])


def test_a_lone_short_option_in_the_money_rolls_out_only_when_switched_on():
    s = merged_settings({})
    put = strat(name="Short put", legs=[leg("P", 595, -1, -0.55)], flags=["tested"])
    assert ("tested", "notify") in kinds(decide(put, 590, Rules(), s, ALL))
    on = {**s, "roll_single_itm": True}
    assert ("tested", "roll") in kinds(decide(put, 590, Rules(), on, ALL))
    # Tested by delta but not in the money: no roll out yet.
    otm = strat(name="Short put", legs=[leg("P", 585, -1, -0.35)], flags=["tested"])
    assert ("tested", "notify") in kinds(decide(otm, 590, Rules(), on, ALL))


@pytest.mark.anyio
async def test_placing_an_untested_roll_counts_toward_the_limit():
    h = Harness([], QUOTES)
    tid = await h.open_strangle()
    await h.svc.load()
    body = {
        "account": "sim",
        "trade_id": tid,
        "duration": "DAY",
        "intent": "roll",
        "_expiration": EXP.isoformat(),
        "legs": [
            {"symbol": sym("P", 555), "quantity": 1, "effect": "close"},
            {"symbol": sym("P", 555, NEXT), "quantity": -1, "effect": "open"},
        ],
    }
    done = []
    await h.svc._place_all(
        tid, Action("tested", "roll_untested", "x"), [body], merged_settings({}), done
    )
    assert done == ["place tested"]
    assert h.svc.state["untested"] == {f"{tid}:{EXP.isoformat()}": 1}


def test_tested_side_settings_from_the_form():
    from app import automation as a

    s = a.parse_settings(
        {
            "_form": "automation",
            "untested_target": "fixed",
            "roll_single_itm": "on",
            "max_untested_rolls": "3",
        },
        None,
    )
    assert s["untested_target"] == "fixed" and s["roll_single_itm"] is True
    assert s["roll_ic_untested"] is False  # unticked on that form
    assert s["ic_roll_at_strike"] is False
    assert s["max_untested_rolls"] == 3


def test_an_inverted_strangle_buys_the_guts_and_sells_the_wings():
    s = merged_settings({})
    inv = strat(legs=[leg("P", 600, -1, -0.62), leg("C", 585, -1, 0.56)], flags=["tested"])
    assert ("tested", "guts_to_wings") in kinds(decide(inv, 592, Rules(), s, ALL))
    off = {**s, "guts_to_wings": False}
    assert ("tested", "roll_untested") in kinds(decide(inv, 592, Rules(), off, ALL))
    # Not inverted: the untested side rolls as before.
    plain = strat(legs=[leg("P", 555, -1, -0.08), leg("C", 600, -1, 0.38)], flags=["tested"])
    assert ("tested", "roll_untested") in kinds(decide(plain, 596, Rules(), s, ALL))


@pytest.mark.anyio
async def test_guts_to_wings_order_and_its_debit_limit():
    svc = make_tested_svc()
    await svc.load()
    inv = strat(legs=[leg("P", 600, -1, -0.62), leg("C", 585, -1, 0.56)], flags=["tested"])
    base = {"account": "sim", "trade_id": 1, "duration": "DAY"}
    (b,) = await svc._guts_bodies(inv, {"symbol": "SPY", "price": 592}, merged_settings({}), base)
    assert opened(b) == sorted([sym("P", 560), sym("C", 620)])  # the 16-delta wings
    assert len(b["legs"]) == 4 and b["_max_debit"] == 15.25  # width 15 plus 0.25

    placed = []

    async def submit(raw, place, mid=-14.10):
        if not place:
            return {"errors": [], "prices": {"mid": submit.mid, "natural": submit.mid - 0.2}}
        placed.append(raw["limit_net"])
        return {"id": len(placed)}

    svc.submit = submit
    act = Action("tested", "guts_to_wings", "x")
    submit.mid = -16.00  # dearer than the width plus allowance: not placed
    done = []
    await svc._place_all(1, act, [b], merged_settings({}), done)
    assert placed == [] and any("over the 15.25 limit" in x["text"] for x in svc.state["log"])
    submit.mid = -14.10  # within it: placed at mid, not turned into a close
    await svc._place_all(1, act, [b], merged_settings({}), done)
    assert placed == [-14.10] and done == ["place tested"]


def test_guts_settings_from_the_form():
    from app import automation as a

    s = a.parse_settings({"_form": "automation", "guts_extra_debit": "0.5"}, None)
    assert s["guts_to_wings"] is False and s["guts_extra_debit"] == 0.5
    s = a.parse_settings({"_form": "automation", "guts_to_wings": "on"}, None)
    assert s["guts_to_wings"] is True and s["wings_delta"] == 0.16


def test_ticket_automanage_default_is_a_checkbox():
    cur = merged_settings(None)
    assert cur["ticket_automanage"] is True
    off = parse_settings({"_form": "automation"}, cur)
    assert off["ticket_automanage"] is False
    assert parse_settings({"_form": "automation", "ticket_automanage": "on"}, off)[
        "ticket_automanage"
    ]


# Expiration day ---------------------------------------------------------------------------


def test_expiry_rule_waits_for_its_close_time():
    s, r = merged_settings(None), Rules()
    zero = strat(dte=0)  # 555 put / 610 call
    at = lambda h, m, d=11: datetime(2026, 11, d, h, m, tzinfo=ET)  # noqa: E731
    # Touched mid-afternoon: a 0 DTE trade is not closed for it.
    assert not any(a.rule == "expiry" for a in decide(zero, 554, r, s, ALL, now=at(13, 0)))
    assert ("expiry", "close") in kinds(decide(zero, 554, r, s, ALL, now=at(15, 46)))
    # The day after Thanksgiving closes at 13:00: the rule acts from 12:45.
    assert not any(a.rule == "expiry" for a in decide(zero, 554, r, s, ALL, now=at(12, 40, 27)))
    assert ("expiry", "close") in kinds(decide(zero, 554, r, s, ALL, now=at(12, 46, 27)))
    # Pin margin: also close a short just out of the money, not one well out of it.
    pin = {**s, "expiry_pin_margin": 0.001}
    assert not any(a.rule == "expiry" for a in decide(zero, 555.3, r, s, ALL, now=at(15, 46)))
    (near,) = [a for a in decide(zero, 555.3, r, pin, ALL, now=at(15, 46)) if a.rule == "expiry"]
    assert "near the money" in near.reason
    assert not any(a.rule == "expiry" for a in decide(zero, 557, r, pin, ALL, now=at(15, 46)))


def test_expiry_rule_closes_a_spread_whose_long_option_finishes_in_the_money():
    s, r = merged_settings(None), Rules()
    late = datetime(2026, 11, 11, 15, 46, tzinfo=ET)

    def spread(pc, lo, hi, n=1):
        a, b = leg(pc, lo, n), leg(pc, hi, -n)
        return strat("Vertical", dte=0, defined=True, legs=[{**a, "dte": 0}, {**b, "dte": 0}])

    # Debit call spread 600/610 at 605: the long call would be exercised into shares.
    (a,) = [
        a for a in decide(spread("C", 600, 610), 605, r, s, ALL, now=late) if a.rule == "expiry"
    ]
    assert a.kind == "close" and "exercised" in a.reason
    # Below both strikes nothing expires in the money.
    assert not any(
        a.rule == "expiry" for a in decide(spread("C", 600, 610), 595, r, s, ALL, now=late)
    )
    # Debit put spread 560/550 at 555: the long put would sell shares short.
    put = spread("P", 550, 560)
    put["legs"] = [{**put["legs"][0], "quantity": -1}, {**put["legs"][1], "quantity": 1}]
    assert ("expiry", "close") in kinds(decide(put, 555, r, s, ALL, now=late))
    # A long put on shares it covers only sells them: left alone.
    shares = {"kind": "EQUITY", "put_call": None, "strike": None, "quantity": 100}
    collar = strat(
        "Collar",
        dte=0,
        legs=[shares, {**leg("P", 560, 1), "dte": 0}, {**leg("C", 620, -1), "dte": 0}],
    )
    assert not any(a.rule == "expiry" for a in decide(collar, 555, r, s, ALL, now=late))
    # A diagonal's long expiring later is not exercised today.
    diag = strat(
        "Diagonal",
        dte=0,
        legs=[{**leg("C", 600, 1), "dte": 30}, {**leg("C", 610, -1), "dte": 0}],
    )
    assert not any(a.rule == "expiry" for a in decide(diag, 605, r, s, ALL, now=late))


def test_expiry_close_settings_are_validated():
    s = parse_settings({"expiry_close_at": "15:50", "expiry_pin_margin": "0.1"}, None)
    assert (s["expiry_close_at"], s["expiry_pin_margin"]) == ("15:50", pytest.approx(0.001))
    with pytest.raises(ValueError, match="Expiration day close"):
        parse_settings({"expiry_close_at": "14:00"}, None)


@pytest.mark.anyio
async def test_after_the_window_only_the_expiry_close_acts():
    h = Harness([], QUOTES, settings={"levels": {"loss": "auto"}})
    tid = await h.open_strangle()
    h.portfolio.snapshot["underlyings"][0]["price"] = 550.0  # the 555 put is in the money
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid=tid, dte=0, flags=["loss"])]
    await h.svc.set_trade(tid, True)
    h.svc.clock = lambda: datetime(2026, 11, 11, 15, 50, tzinfo=ET)  # window ends 15:30
    assert await h.svc.tick() == ["propose expiry"]
    h.svc.clock = lambda: datetime(2026, 11, 11, 16, 0, tzinfo=ET)
    assert await h.svc.tick() == []


def test_every_level_has_a_hint_with_the_current_values():
    s = {**merged_settings(None), "expiry_close_at": "15:50", "expiry_pin_margin": 0.001}
    hints = auto.rule_hints(Rules(loss_multiple=3), s)
    assert set(hints) == set(auto.RULES)
    assert "15:50" in hints["expiry"] and "0.1%" in hints["expiry"]
    assert "3x" in hints["loss"] and "50%" in hints["profit"] and "21 DTE" in hints["dte"]


# Every tastylive trade ---------------------------------------------------------------------


def test_profit_targets_per_kind_of_trade():
    r = Rules()
    strangle = strat(open_value=580.0)
    assert auto.target_limit(strangle, r) == -2.90  # buy back at half the credit
    ratio = strat(
        name="Put ratio 1×2",
        legs=[leg("P", 580, 1), leg("P", 575, -2)],
        open_value=50.0,
    )
    ratio["numbers"]["max_profit"] = 550.0
    assert auto.target_limit(ratio, r) == 0.05  # 10% of 550 made: close for a 0.05 credit
    cal = strat(name="Calendar", open_value=-200.0, legs=[leg("P", 580, -1), leg("P", 580, 1)])
    assert auto.target_limit(cal, r) == 2.20  # 10% on the 2.00 debit
    cc = strat(name="Covered call", open_value=-19800.0, legs=[leg("C", 610, -1)])
    cc["numbers"]["option_open_value"] = 200.0
    assert auto.target_limit(cc, r) == -1.00
    dv = strat(name="Put vertical", open_value=-200.0, legs=[leg("P", 580, 1), leg("P", 575, -1)])
    assert auto.target_limit(dv, r) is None
    assert not any(a.rule == "profit" for a in decide(dv, 590, r, merged_settings(None), ALL))


def test_calendars_close_at_dte_whatever_the_defined_risk_action():
    s = {**merged_settings(None), "dte_defined_action": "roll"}
    cal = strat(name="Calendar", dte=20, defined=True, open_value=-200.0)
    assert ("dte", "close") in kinds(decide(cal, 590, Rules(), s, ALL))


def test_tested_ratio_covered_call_and_lizard_roll_with_the_switch():
    on = {**merged_settings(None), "roll_single_itm": True}
    off = merged_settings(None)
    ratio = strat(
        name="Put ratio 1×2",
        legs=[leg("P", 580, 1, -0.6), leg("P", 575, -2, -0.55)],
        flags=["tested"],
    )
    assert ("tested", "roll") in kinds(decide(ratio, 570, Rules(), on, ALL))
    assert ("tested", "notify") in kinds(decide(ratio, 570, Rules(), off, ALL))
    cc = strat(name="Covered call", legs=[leg("C", 580, -1, 0.7)], flags=["tested"])
    assert ("tested", "roll_calls") in kinds(decide(cc, 590, Rules(), on, ALL))
    lizard = strat(
        name="Jade lizard",
        legs=[leg("P", 590, -1, -0.6), leg("C", 610, -1, 0.1), leg("C", 612, 1, 0.08)],
        flags=["tested"],
    )
    assert ("tested", "roll_puts") in kinds(decide(lizard, 585, Rules(), on, ALL))
    # The calls being tested is no reason to roll the put.
    assert ("tested", "notify") in kinds(decide(lizard, 611, Rules(), on, ALL))


@pytest.mark.anyio
async def test_lizard_put_roll_leaves_the_call_spread():
    h = Harness([], QUOTES)
    lizard = strat(
        name="Jade lizard",
        legs=[leg("P", 555, -1, -0.6), leg("C", 610, -1, 0.1), leg("C", 615, 1, 0.08)],
    )
    u = {"symbol": "SPY", "price": 550.0}
    (body,) = await h.svc._bodies(
        lizard, u, Action("tested", "roll_puts", "x"), merged_settings({"roll_target_dte": 65})
    )
    assert body["intent"] == "roll"
    assert {x["symbol"] for x in body["legs"]} == {sym("P", 555), sym("P", 555, NEXT)}


def test_roll_strike_goes_as_far_out_as_a_credit_allows():
    def row(k, mark):
        return {"strike": k, "put": {"mark": mark}, "call": {"mark": mark}}

    # The old put is worth 4.00; in the new expiration 555 pays 6.00, 545 4.30, 540 3.90.
    rows = [row(540, 3.9), row(545, 4.3), row(550, 5.1), row(555, 6.0), row(560, 7.2)]
    s = merged_settings(None)
    put = {"strike": 555, "mark": 4.0}
    assert auto.roll_strike(rows, "put", put, s)["strike"] == 545  # down as far as pays
    assert auto.roll_strike(rows, "put", put, {**s, "min_roll_credit": 1.0})["strike"] == 550
    assert auto.roll_strike(rows, "put", {**put, "mark": 9.0}, s) is None  # nothing pays
    assert auto.roll_strike(rows, "put", {"strike": 555, "mark": None}, s) is None
    # A covered call goes up: the old call worth 4.00 rolls to the highest strike paying.
    calls = [row(600, 7.0), row(605, 5.0), row(610, 4.2), row(615, 3.0)]
    assert auto.roll_strike(calls, "call", {"strike": 600, "mark": 4.0}, s)["strike"] == 610


class PricedSource(Source):
    """Puts priced by strike: 555 at 6.00, 550 at 5.10, 545 at 4.30, 540 at 3.90."""

    async def option_chain(self, symbol, start, end, strike_count=None):
        exp = start
        key = f"{exp.isoformat()}:{(exp - NOW.date()).days}"
        marks = {540: 3.9, 545: 4.3, 550: 5.1, 555: 6.0}

        def c(k, m):
            return [{"symbol": sym("P", k, exp), "bid": m - 0.05, "ask": m + 0.05, "delta": -0.3}]

        return {
            "underlyingPrice": 550,
            "putExpDateMap": {key: {f"{k:.1f}": c(k, m) for k, m in marks.items()}},
            "callExpDateMap": {},
        }


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("choice", "rule", "strike"),
    [("further", "tested", 545), ("same", "tested", 555), ("further", "dte", 555)],
)
async def test_single_short_roll_strike_is_a_setting(choice, rule, strike):
    h = Harness([], QUOTES)
    h.svc.source = PricedSource()
    put = {**leg("P", 555, -1, -0.6), "mark": 4.0}
    st = strat(name="Short put", legs=[put])
    s = {**merged_settings({"roll_target_dte": 65}), "single_roll_strike": choice}
    (body,) = await h.svc._bodies(
        st, {"symbol": "SPY", "price": 550.0}, Action(rule, "roll", "x"), s
    )
    opened = [x["symbol"] for x in body["legs"] if x["effect"] == "open"]
    assert opened == [sym("P", strike, NEXT)]


def test_single_roll_strike_setting_is_validated():
    assert (
        parse_settings({"single_roll_strike": "further"}, None)["single_roll_strike"] == "further"
    )
    with pytest.raises(ValueError, match="unknown choice"):
        parse_settings({"single_roll_strike": "sideways"}, None)


def test_rules_map_follows_the_settings():
    s = merged_settings(None)
    m = auto.rules_map(Rules(), s)
    names = [row[0] for row in m["trades"]]
    assert {"Strangle", "Ratio 1×2", "Jade lizard", "Covered call", "Calendar / diagonal"} <= set(
        names
    )
    assert all(len(row) == len(m["columns"]) + 1 for row in m["trades"])
    ratio = dict((row[0], row) for row in m["trades"])["Ratio 1×2"]
    assert ratio[1] == "10% of width + credit" and "switch off" in ratio[4]
    on = {**s, "roll_single_itm": True, "single_roll_strike": "further"}
    m2 = auto.rules_map(Rules(profit_target_ratio=0.2), on)
    rows = {row[0]: row for row in m2["trades"]}
    assert rows["Ratio 1×2"][1] == "20% of width + credit"
    assert "furthest strike" in rows["Short put / call"][4]
    m3 = auto.rules_map(Rules(), {**on, "levels": {**on["levels"], "tested": "propose"}})
    assert m3["level_of"]["tested"] == "propose"


@pytest.mark.anyio
async def test_live_entry_fill_switches_on_the_trade_holding_its_legs_any_time():
    # A Schwab fill can land in a trade named after an earlier one (linked as a roll), so
    # the trade is found by its legs, and this happens paused and outside the window too.
    h = Harness([], QUOTES)
    h.svc.account = "live"
    h.svc.clock = lambda: datetime(2026, 11, 11, 16, 30, tzinfo=ET)
    order = {
        "id": 777,
        "status": "FILLED",
        "intent": "open",
        "trade_id": "c-777",
        "fill_net": 1.0,
        "legs": [
            {"symbol": sym("P", 555), "quantity": -1},
            {"symbol": sym("C", 610), "quantity": -1},
        ],
    }
    h.broker.state = {"orders": [order]}
    await h.svc.watch_entry(order)
    await h.svc.set_paused(True)
    h.portfolio.snapshot["underlyings"][0]["strategies"] = []
    await h.svc.tick()  # filled, but not in the positions yet
    assert "c-123" not in h.svc.state["trades"]
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid="c-123")]
    await h.svc.tick()
    assert h.svc.state["trades"]["c-123"] == {"enabled": True}
    assert not h.svc.state["enable_pending"]


@pytest.mark.anyio
async def test_sim_entry_fill_after_hours_is_switched_on_and_saved():
    h = Harness([], QUOTES)
    t = Ticket(
        legs=[
            TicketLeg.parse(sym("P", 555), -1, "open"),
            TicketLeg.parse(sym("C", 610), -1, "open"),
        ],
        limit_net=5.80,
    )
    order = await h.broker.place(
        t,
        {"SPY": {"quote": {"mark": 590.0}}, sym("P", 555): q(3.0, 3.2), sym("C", 610): q(2.6, 2.8)},
    )
    assert order["status"] == "FILLED"
    await h.svc.watch_entry(order)
    tid = str(order["trade_id"])
    assert h.svc.state["trades"][tid] == {"enabled": True}  # at once, no wait for a pass
    h.svc.clock = lambda: datetime(2026, 11, 11, 18, 0, tzinfo=ET)
    h.portfolio.snapshot["session"] = "closed"
    await h.svc.tick()
    assert h.svc.state["trades"][tid] == {"enabled": True}
    saved = h.store.settings[h.svc.state_key]
    assert saved["trades"][tid] == {"enabled": True}


def test_untested_roll_leans_toward_the_bias():
    t = auto.untested_target
    assert t(0.35, "P", "neutral") == 0.35 and t(0.35, "C", "neutral") == 0.35
    assert t(0.35, "P", "bullish") == 0.40  # a call tested: the put rolls up past neutral
    assert t(0.35, "C", "bullish") == 0.30  # a put tested: the call rolls a little less
    assert t(0.35, "C", "bearish") == 0.40 and t(0.35, "P", "bearish") == 0.30
    assert t(0.60, "P", "bullish") == 0.5 and t(0.12, "C", "bullish") == 0.10
    m = auto.rules_map(Rules(delta_bias="bullish"), merged_settings(None))
    assert (
        "leaning long with the trade's view, else your bullish bias"
        in (dict((r[0], r) for r in m["trades"])["Strangle"][3])
    )


@pytest.mark.anyio
async def test_a_trade_view_survives_toggling_and_steers_its_rolls():
    h = Harness([], QUOTES)
    svc = h.svc
    await svc.set_trade(7, True, view="bearish")
    await svc.set_trade(7, False)
    await svc.set_trade(7, True)
    assert svc.state["trades"]["7"] == {"enabled": True, "view": "bearish"}
    # The trade's own view beats the portfolio bias; without one, the bias.
    assert svc.trade_view(7, Rules(delta_bias="bullish")) == "bearish"
    await svc.set_trade(7, view=None)
    assert svc.trade_view(7, Rules(delta_bias="bullish")) == "bullish"
    assert svc.trade_view(7, Rules(delta_bias="contrarian")) == "neutral"
    with pytest.raises(ValueError):
        await svc.set_trade(7, view="sideways")


# Would own: assignment only with cash and sweep, never margin ---------------------------


def test_free_cash_is_cash_and_sweep_only():
    from app import cash

    assert cash.free_cash({"cash": 9_000.0, "sweep": 6_000.0, "buying_power": 90_000}) == 15_000
    assert cash.free_cash({"cash": -500.0, "sweep": 6_000.0}) == 0  # already borrowing
    assert cash.free_cash({"cash": 9_000.0, "margin_balance": 1_000.0}) == 0
    assert cash.free_cash(None) == 0
    covered, avail = cash.allot(20_000, [("a", 15_000), ("b", 8_000)])
    assert covered == {"a"} and avail["b"] == pytest.approx(20_000 - 25 - 15_000)


def test_a_would_own_put_is_left_to_assignment_only_when_covered():
    r, s = Rules(), merged_settings(None)
    put_only = strat(name="Short put", dte=0, legs=[leg("P", 555, -1)])
    assert ("expiry", "close") in kinds(decide(put_only, 550, r, s, ALL))
    assert not any(a.rule == "expiry" for a in decide(put_only, 550, r, s, ALL, assign_ok=True))
    # A short call in the money is still closed, even when the put may be assigned.
    both = strat(dte=0, legs=[leg("P", 555, -1), leg("C", 560, -1)])
    assert ("expiry", "close") in kinds(decide(both, 565, r, s, ALL, assign_ok=True))


@pytest.mark.anyio
async def test_would_own_at_expiration_uses_cash_never_margin():
    h = Harness([], QUOTES, settings={"levels": {"expiry": "propose", "profit": "off"}})
    tid = await h.open_strangle()
    put = strat(name="Short put", dte=0, tid=tid, legs=[leg("P", 555, -1)])
    h.portfolio.snapshot["underlyings"][0]["price"] = 550.0
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [put]
    await h.svc.set_trade(tid, True, view="would_own")
    h.svc.clock = lambda: datetime(2026, 11, 11, 15, 50, tzinfo=ET)
    # Plenty of buying power, but only 9,800 of cash: closed, with the reason.
    h.portfolio.snapshot["account"] = {"cash": 9_800.0, "sweep": 0.0, "buying_power": 200_000}
    assert await h.svc.tick() == ["propose expiry"]
    (p,) = (await h.svc.view())["proposals"]
    assert "55,500 is needed" in p["reason"] and "no margin used" in p["reason"]
    assert any("not enough cash" in t for t, _ in h.notifier.sent)
    # With cash and sweep covering it: left to be assigned.
    h2 = Harness([], QUOTES, settings={"levels": {"expiry": "propose", "profit": "off"}})
    tid2 = await h2.open_strangle()
    put2 = strat(name="Short put", dte=0, tid=tid2, legs=[leg("P", 555, -1)])
    h2.portfolio.snapshot["underlyings"][0]["price"] = 550.0
    h2.portfolio.snapshot["underlyings"][0]["strategies"] = [put2]
    await h2.svc.set_trade(tid2, True, view="would_own")
    h2.svc.clock = lambda: datetime(2026, 11, 11, 15, 50, tzinfo=ET)
    h2.portfolio.snapshot["account"] = {"cash": 30_000.0, "sweep": 30_000.0}
    assert await h2.svc.tick() == []


def plain_summary(rules, settings):
    """The step list as plain text, as Settings shows it."""
    fields = auto.auto_fields(settings, False)
    rv = {k: v for k, (v, _) in auto.auto_rules_values(rules).items()}
    return [
        (title, [auto.plain.as_text(x, fields, rv) for x in lines])
        for title, lines in auto.AUTO_STEPS
    ]


def test_the_plain_summary_follows_the_settings():
    s = merged_settings(None)
    steps = dict(plain_summary(Rules(), s))
    assert len(steps) == 6
    first = steps["1. Take profits early"][0]
    assert "at 50% of what it can make" in first and "(simulated Auto, Schwab Propose;" in first
    assert "to the same strike" in steps["3. Defend a tested side, calmly"][7]
    assert "Never margin" in steps["4. Expiration day"][1]
    on = {**s, "single_roll_strike": "further"}
    assert (
        "the furthest strike that still pays"
        in dict(plain_summary(Rules(), on))["3. Defend a tested side, calmly"][7]
    )


def test_each_account_runs_its_own_levels_and_old_settings_carry_over():
    # Saved before the Schwab account had its own levels: it keeps what it did, lowered to
    # Propose; the simulated account keeps the saved levels.
    s = auto.merged_settings({"levels": {"profit": "auto", "dte": "notify"}})
    assert s["levels"]["profit"] == "auto" and s["levels_live"]["profit"] == "propose"
    # Notify is gone: saved as Notify, it runs at Propose (which also sends the message).
    assert s["levels_live"]["dte"] == "propose" and s["levels"]["dte"] == "propose"
    s["levels_live"]["profit"] = "auto"
    assert auto.as_run(s, live_auto=False)["levels_live"]["profit"] == "propose"
    assert auto.as_run(s, live_auto=True)["levels_live"]["profit"] == "auto"
    h = Harness([], QUOTES)
    assert h.svc.levels(s)["dte"] == "propose"
    h.svc.account, h.svc.max_level = "live", "auto"
    assert h.svc.levels(s)["profit"] == "auto"
    s["levels"]["profit"] = "off"
    assert h.svc.levels(s)["profit"] == "auto"  # the simulated level does not touch Schwab
    with pytest.raises(ValueError, match="LIVE_AUTO"):
        auto.parse_settings({"live_level_profit": "auto"}, {}, live_auto=False)
    assert (
        auto.parse_settings({"live_level_profit": "auto"}, {}, live_auto=True)["levels_live"][
            "profit"
        ]
        == "auto"
    )


def test_a_zebra_is_not_rolled_at_21_dte_but_still_closed_on_expiration_day():
    s = merged_settings({})
    r = Rules()
    z = strat(
        name="Call ZEBRA",
        defined=True,
        open_value=-3500.0,
        legs=[leg("C", 570, 2, 0.75), leg("C", 590, -1, -0.5)],
    )
    assert kinds(decide({**z, "numbers": {**z["numbers"], "dte": 20}}, 600, r, s, ALL)) == []
    expiring = {**z, "numbers": {**z["numbers"], "dte": 0}}
    assert kinds(decide(expiring, 600, r, s, ALL)) == [("expiry", "close")]


def test_a_call_or_put_on_a_zebra_is_never_rolled_past_the_zebra():
    from app.automation import ROLLS, profit_basis

    s = {**merged_settings({}), "roll_single_itm": True}
    r = Rules()

    def covered(name, pc, exp, until, flags=()):
        st = strat(name=name, legs=[leg(pc, 600 if pc == "C" else 580, -1, 0.6)], flags=flags)
        st["numbers"] = {
            **st["numbers"],
            "dte": 20,
            "expiration": exp,
            "cover_until": until,
            "option_open_value": 200.0,
            "open_value": 200.0,
        }
        return st

    # The ZEBRA expires later: the 21-DTE roll stays a roll.
    cc = covered("Covered call", "C", "2026-12-04", "2026-12-18")
    assert ("dte", "roll") in kinds(decide(cc, 590, r, s, ALL))
    assert profit_basis(cc) == (200.0, 200.0)
    # Same expiration as the ZEBRA: nothing left to roll to, so it closes.
    last = covered("Covered call", "C", "2026-12-18", "2026-12-18")
    acts = decide(last, 590, r, s, ALL)
    assert ("dte", "close") in kinds(acts) and not any(a.kind in ROLLS for a in acts)
    assert "ZEBRA" in next(a.reason for a in acts if a.rule == "dte")
    # In the money: a covered put rolls down and out, but also not past the ZEBRA.
    cp = covered("Covered put", "P", "2026-12-04", "2026-12-18", flags=["tested"])
    assert ("tested", "roll_puts") in kinds(decide(cp, 570, r, s, ALL))
    cp_last = covered("Covered put", "P", "2026-12-18", "2026-12-18", flags=["tested"])
    assert ("tested", "close") in kinds(decide(cp_last, 570, r, s, ALL))
    # Covered by shares (no ZEBRA): rolls as before.
    shares = covered("Covered call", "C", "2026-12-18", None)
    assert ("dte", "roll") in kinds(decide(shares, 590, r, s, ALL))


def test_quick_profit_takes_a_fast_winner_only_in_low_iv():
    r, s = Rules(), merged_settings(None)
    now = datetime(2026, 11, 19, 11, 0, tzinfo=ET)
    day = 86400

    def q(pct, age_days, flags=()):
        st = strat(flags=flags)
        st["numbers"].update(pct_max_profit=pct, max_profit=580.0)
        st["since"] = now.timestamp() - age_days * day
        return st

    # 15% the day after opening, IV rank 20: take it.
    acts = decide(q(0.16, 1), 590, r, s, ALL, ivr=20, now=now)
    assert ("quick", "close") in kinds(acts)
    assert "16% of max in 1 day with IV rank 20" in acts[0].reason
    # Same gain, IV rank 45: not low, wait for the target.
    assert ("quick", "close") not in kinds(decide(q(0.16, 1), 590, r, s, ALL, ivr=45, now=now))
    # No IV rank known: nothing.
    assert ("quick", "close") not in kinds(decide(q(0.16, 1), 590, r, s, ALL, now=now))
    # 3 days in: 15% is not enough, 30% is.
    assert ("quick", "close") not in kinds(decide(q(0.2, 3), 590, r, s, ALL, ivr=20, now=now))
    assert ("quick", "close") in kinds(decide(q(0.31, 3), 590, r, s, ALL, ivr=20, now=now))
    # After a week, only the profit target.
    assert ("quick", "close") not in kinds(decide(q(0.45, 9), 590, r, s, ALL, ivr=20, now=now))
    # Target reached: the profit rule closes it, not this one.
    assert ("quick", "close") not in kinds(
        decide(q(0.55, 1, flags=("profit",)), 590, r, s, ALL, ivr=20, now=now)
    )
    # Off, or a step turned off with 0%.
    off = {**ALL, "quick": "off"}
    assert ("quick", "close") not in kinds(decide(q(0.16, 1), 590, r, s, off, ivr=20, now=now))
    s2 = {**s, "quick_pct_1": 0.0}
    assert ("quick", "close") not in kinds(decide(q(0.16, 1), 590, r, s2, ALL, ivr=20, now=now))
    assert ("quick", "close") in kinds(decide(q(0.31, 1), 590, r, s2, ALL, ivr=20, now=now))


def test_quick_profit_settings_save():
    s = parse_settings(
        {"low_ivr": "15", "quick_pct_1": "10", "quick_days_2": "5"}, merged_settings(None)
    )
    assert s["low_ivr"] == 15 and s["quick_pct_1"] == 0.10 and s["quick_days_2"] == 5


def test_the_low_iv_loss_default_is_2x_and_a_saved_1x_moves_up_once():
    assert merged_settings(None)["low_iv_loss_multiple"] == 2.0
    # Saved while the default was 1x: 2x once; a 1x chosen after (recorded by saving) stays.
    assert merged_settings({"low_iv_loss_multiple": 1.0})["low_iv_loss_multiple"] == 2.0
    saved = parse_settings({"low_iv_loss_multiple": "1"}, {"low_iv_loss_multiple": 1.0})
    assert saved["low_iv_loss_multiple"] == 1.0 and "low_iv_loss_2" in saved["upgrades"]
    assert merged_settings(saved)["low_iv_loss_multiple"] == 1.0


def test_low_iv_loss_cuts_losses_only_in_low_iv():
    r = Rules()
    s = merged_settings({"low_iv_loss_multiple": 1.0, "upgrades": ["low_iv_loss_2"]})
    assert s["low_ivr"] == 20 and s["low_iv_loss_multiple"] == 1.0

    def lost(pl, defined=False, flags=()):
        st = strat(defined=defined, flags=flags)
        st["numbers"]["pl"] = pl
        return st

    acts = decide(lost(-600), 590, r, s, ALL, ivr=15)
    assert ("lowloss", "close") in kinds(acts)
    assert acts[0].reason.startswith("Loss of 600 is 1.0x the credit with IV rank 15")
    # Never defined risk: its loss is capped, and tastylive does not stop it out.
    assert ("lowloss", "close") not in kinds(
        decide(lost(-600, defined=True), 590, r, s, ALL, ivr=15)
    )
    # Not low IV, not lost enough, or the 2x loss rule already acting.
    assert ("lowloss", "close") not in kinds(decide(lost(-600), 590, r, s, ALL, ivr=25))
    assert ("lowloss", "close") not in kinds(decide(lost(-500), 590, r, s, ALL, ivr=15))
    assert ("lowloss", "close") not in kinds(
        decide(lost(-1200, flags=("loss",)), 590, r, s, ALL, ivr=15)
    )
    off = {**ALL, "lowloss": "off"}
    assert ("lowloss", "close") not in kinds(decide(lost(-600), 590, r, s, off, ivr=15))


@pytest.mark.anyio
async def test_the_rule_that_closed_a_trade_is_recorded():
    h = Harness(
        [],
        QUOTES,
        settings={
            "levels": {"profit": "off", "lowloss": "auto"},
            "low_iv_loss_multiple": 1.0,
            "upgrades": ["low_iv_loss_2"],
        },
    )
    tid = await h.open_strangle()
    st = strat(tid=tid)
    st["numbers"]["pl"] = -600.0
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [st]
    h.portfolio.snapshot["underlyings"][0]["ivr"] = {"rank": 12}
    await h.svc.set_trade(tid, True)
    assert "place lowloss" in await h.svc.tick()
    await h.svc.tick()  # the fill is recorded
    assert h.svc.state["closed_by"] == {str(tid): "lowloss"}


def test_an_earnings_play_is_closed_after_its_report_and_nothing_else_meddles():
    r, s = Rules(), merged_settings(None)
    st = strat(dte=3, flags=("tested",))
    st["play"] = "earnings:2026-11-12"
    report = {"date": "2026-11-11", "label": "after the close", "exit_by": "2026-11-11"}
    before = datetime(2026, 11, 11, 11, 0, tzinfo=ET)
    acts = kinds(
        decide(st, 590, r, s, ALL, ivr=10, earnings={**report, "sessions_left": 0}, now=before)
    )
    # Held through the report on purpose: no earnings close, no 21-DTE roll, no defence.
    assert acts == [("profit", "target")]
    after = datetime(2026, 11, 12, 10, 0, tzinfo=ET)
    acts = decide(st, 590, r, s, ALL, ivr=10, now=after)
    assert kinds(acts)[0] == ("eplay", "close")
    assert "reached the price on 2026-11-12" in acts[0].reason
    # The same trade without the tag is closed before the report as usual.
    plain = strat(dte=3)
    assert ("earnings", "close") in kinds(
        decide(plain, 590, r, s, ALL, earnings={**report, "sessions_left": 0}, now=before)
    )
    assert auto.is_play("earnings:2026-11-12") and not auto.is_play("earnings:soon")


@pytest.mark.anyio
async def test_switching_on_keeps_a_valid_earnings_play_tag_only():
    h = Harness([], QUOTES)
    h.svc.state = await h.svc.load()
    h.svc._switch_on(7, None, "earnings:2026-11-12")
    h.svc._switch_on(8, "bullish", "nonsense")
    assert h.svc.state["trades"]["7"] == {"enabled": True, "play": "earnings:2026-11-12"}
    assert h.svc.state["trades"]["8"] == {"enabled": True, "view": "bullish"}


def test_butterflies_take_a_share_of_max_profit_and_are_never_rolled():
    r = Rules()
    s = {**merged_settings(None), "dte_defined_action": "roll"}
    legs = [leg("C", 590, 1, 0.6), leg("C", 600, -2, 0.4), leg("C", 610, 1, 0.2)]
    st = strat(name="Call butterfly", legs=legs, defined=True, open_value=-100.0, dte=20)
    st["numbers"]["max_profit"] = 900.0
    # 25% of the 900 it can make, on top of the 100 paid: sell it for 3.25.
    assert auto.profit_basis(st) == (900.0, -100.0)
    assert auto.target_limit(st, r) == 3.25
    acts = decide(st, 600, r, s, ALL)
    assert ("dte", "close") in kinds(acts) and ("dte", "roll") not in kinds(acts)
    assert "butterflies are closed, not rolled" in acts[0].reason


def test_untested_rolls_wait_for_a_steady_test_and_respect_the_view():
    s = merged_settings(None)
    assert s["tested_confirm_min"] == 30 and s["ic_roll_at_strike"] is True
    # SPY up through the 610 call: the calls are tested.
    st = strat(
        name="Iron condor",
        flags=["tested"],
        defined=True,
        legs=[leg("P", 555, -1, -0.08), leg("C", 610, -1, 0.55)],
    )
    roll = Action("tested", "roll_untested_vertical", "A short strike is tested")
    other = Action("profit", "target", "x")
    assert auto.tested_move(st, 612, 0.30) == "up"
    t0 = 1_000_000.0
    # Just tested: wait. Tested 30 minutes: roll. Other actions pass untouched.
    assert kinds(auto.steady_tested([roll, other], st, 612, "neutral", t0, t0 + 60, s, 0.30)) == [
        ("profit", "target")
    ]
    assert auto.steady_tested([roll], st, 612, "neutral", t0, t0 + 1800, s, 0.30) == [roll]
    assert auto.steady_tested([roll], st, 612, "bullish", t0, t0 + 1800, s, 0.30) == [roll]
    # A bearish view expects SPY back down: hold the puts, and say so.
    (held,) = auto.steady_tested([roll], st, 612, "bearish", t0, t0 + 1800, s, 0.30)
    assert held.kind == "notify" and "bearish view" in held.reason and "puts up" in held.reason
    # Puts tested with a bullish (or would own) view: hold the calls.
    down = strat(
        name="Strangle", flags=["tested"], legs=[leg("P", 555, -1, -0.45), leg("C", 610, -1, 0.05)]
    )
    r2 = Action("tested", "roll_untested", "x")
    for v in ("bullish", "would_own"):
        (h,) = auto.steady_tested([r2], down, 560, v, t0, t0 + 1800, s, 0.30)
        assert h.kind == "notify" and "calls down" in h.reason
    # No wait when set to 0.
    assert auto.steady_tested(
        [r2], down, 560, "neutral", None, t0, {"tested_confirm_min": 0}, 0.30
    ) == [r2]


def test_collars_act_on_the_call_and_super_bulls_and_back_ratios_have_no_target():
    on = {**merged_settings(None), "roll_single_itm": True}
    collar = strat(
        name="Collar",
        legs=[
            {
                "symbol": "SPY",
                "kind": "EQUITY",
                "put_call": None,
                "strike": None,
                "expiration": None,
                "quantity": 100,
                "delta": 1.0,
            },
            leg("P", 570, 1, -0.2),
            leg("C", 600, -1, 0.7),
        ],
        flags=["tested"],
    )
    collar["numbers"].update(option_open_value=500.0, open_value=-58600.0)
    # In the money: the call rolls up and out; the shares and the put stay.
    acts = decide(collar, 605, Rules(), on, ALL)
    assert ("tested", "roll_calls") in kinds(acts)
    # Its profit target is on the call's credit; closing it closes the call alone.
    assert auto.profit_basis(collar) == (500.0, 500.0)
    assert [[x["symbol"] for x in side] for side in sides(collar, "close")] == [[sym("C", 600)]]
    # Rolling at 21 DTE rolls the put with the call.
    assert len(sides(collar, "roll")[0]) == 2
    for name, legs in (
        ("Super bull", [leg("P", 570, -1), leg("C", 590, 1, 0.5), leg("C", 600, -1, 0.3)]),
        ("Call back ratio", [leg("C", 600, -1, 0.3), leg("C", 610, 2, 0.2)]),
        ("Put back ratio", [leg("P", 580, -1, -0.3), leg("P", 570, 2, -0.2)]),
        (
            "Delta buster",
            [leg("P", 580, -1), leg("P", 590, 1), leg("C", 610, -1, 0.2), leg("C", 615, 1, 0.1)],
        ),
    ):
        st = strat(name=name, legs=legs, flags=["profit"], open_value=100.0)
        st["numbers"]["max_profit"] = 1100.0
        assert auto.profit_basis(st) is None
        assert ("profit", "close") not in kinds(decide(st, 590, Rules(), on, ALL))


def test_big_lizards_and_double_calendars_take_their_targets():
    from app.strategies import target_for

    r = Rules()
    assert target_for("Big lizard", r) == target_for("Straddle", r) == 0.25
    assert target_for("Reverse big lizard", r) == 0.25
    assert target_for("Double calendar", r) == target_for("Double diagonal", r) == 0.10
    dc = strat(
        name="Double calendar",
        dte=20,
        defined=True,
        open_value=-400.0,
        legs=[
            leg("P", 570, -1),
            leg("P", 570, 1, exp=NEXT),
            leg("C", 610, -1, 0.2),
            leg("C", 610, 1, 0.2, exp=NEXT),
        ],
    )
    assert auto.profit_basis(dc) == (400.0, -400.0)
    # At 21 DTE the front month is closed, never rolled, like a calendar.
    assert ("dte", "close") in kinds(decide(dc, 590, r, merged_settings(None), ALL))


def test_poor_mans_covered_call_target_order_is_half_its_estimated_max_profit():
    st = strat(
        name="Diagonal",
        defined=True,
        open_value=-9500.0,
        legs=[leg("C", 500, 1, 0.9, exp=NEXT), leg("C", 620, -1, 0.2)],
    )
    st["numbers"].update(pmcc=True, max_profit=2700.0)
    assert auto.profit_basis(st) == (2700.0, -9500.0)
    # Sells the diagonal back for the debit plus half the estimated max profit.
    assert auto.target_limit(st, Rules()) == round((0.5 * 2700 + 9500) / 100, 2)
    plain = strat(name="Diagonal", defined=True, open_value=-400.0, legs=st["legs"])
    assert auto.profit_basis(plain) == (400.0, -400.0)


def test_defined_risk_losers_run_to_expiration_winners_are_managed():
    r, s = Rules(), merged_settings(None)
    ic = strat(name="Iron condor", dte=20, defined=True)
    ic["numbers"]["pl"] = -150.0
    acts = decide(ic, 590, r, s, ALL)
    assert ("dte", "notify") in kinds(acts) and "run to expiration" in acts[0].reason
    assert not any(a.kind in ("close", "roll") for a in acts if a.rule == "dte")
    ic["numbers"]["pl"] = 80.0
    assert ("dte", "close") in kinds(decide(ic, 590, r, s, ALL))
    # A calendar at a loss runs too; undefined risk at a loss is still rolled.
    cal = strat(name="Calendar", dte=20, defined=True, open_value=-300.0)
    cal["numbers"]["pl"] = -40.0
    assert ("dte", "notify") in kinds(decide(cal, 590, r, s, ALL))
    st = strat(dte=20)
    st["numbers"]["pl"] = -200.0
    assert ("dte", "roll") in kinds(decide(st, 590, r, s, ALL))


@pytest.mark.anyio
async def test_roll_with_no_expiration_in_the_window_closes_instead():
    h = Harness([], QUOTES)
    h.svc.source = PricedSource()
    put = {**leg("P", 555, -1, -0.6), "mark": 4.0}
    st = strat(name="Short put", legs=[put])
    # Default window 30-45 DTE: the fake's next expiration is 65 DTE away.
    (body,) = await h.svc._bodies(
        st, {"symbol": "SPY", "price": 550.0}, Action("dte", "roll", "x"), merged_settings(None)
    )
    assert body["intent"] == "close"
    assert [x["effect"] for x in body["legs"]] == ["close"]


def test_effective_levels_say_what_runs_and_why():
    own = {"profit": "auto", "dte": "propose", "loss": "off"}
    as_set = auto.effective_levels(own, "auto", "auto", "sim")
    assert {r: e["runs"] for r, e in as_set.items()} == own
    assert auto.effective_summary(as_set) == "1 auto · 1 propose"
    held = auto.effective_levels(own, "propose", "auto", "sim")
    assert held["profit"] == {
        "set": "auto",
        "runs": "propose",
        "why": "the header switch is Propose only",
    }
    assert auto.effective_summary(held) == "2 propose"
    live = auto.effective_levels(own, "auto", "propose", "live")
    assert "LIVE_AUTO" in live["profit"]["why"]
    off = auto.effective_levels(own, "off", "auto", "sim")
    assert auto.effective_summary(off) == "Off" and off["loss"]["why"] is None
    assert auto.effective_summary(
        auto.effective_levels({"a": "propose"}, "auto", "auto", "sim")
    ) == ("All propose")


def test_saved_notify_levels_become_propose():
    s = auto.merged_settings(
        {"levels": {"tested": "notify"}, "levels_by_account": {"x": {"loss": "notify"}}}
    )
    assert s["levels"]["tested"] == "propose"
    assert s["levels_by_account"]["x"]["loss"] == "propose"
    assert "notify" not in auto.LEVELS


@pytest.mark.anyio
async def test_a_refused_profit_target_is_logged_once_for_the_trade_until_it_rests():
    h = Harness([], QUOTES)
    tid = await h.open_strangle()
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid=tid)]
    await h.svc.set_trade(tid, True)
    real = h.svc.submit

    async def refuse(body, place):
        if place:
            raise ValueError("Limit 0.56 debit is beyond the far side 0.93 debit")
        return await real(body, place)

    h.svc.submit = refuse
    for _ in range(3):  # tried again every pass
        await h.svc.tick()
    refusals = [x for x in h.svc.state["log"] if "refused" in x["text"]]
    assert len(refusals) == 1 and refusals[0]["trade_id"] == tid  # not one a pass
    assert "beyond the far side" in refusals[0]["text"]
    # Once it is accepted it rests; a later refusal would be said again.
    h.svc.submit = real
    await h.svc.tick()
    assert len(h.working()) == 1 and "refusing" in h.svc.state
    assert str(tid) not in h.svc.state["refusing"]


@pytest.mark.anyio
async def test_one_trade_failing_does_not_stop_automanage_on_the_others(monkeypatch):
    h = Harness([], QUOTES)
    bad = await h.open_strangle()
    good = await h.open_strangle()
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid=bad), strat(tid=good)]
    await h.svc.set_trade(bad, True)
    await h.svc.set_trade(good, True)
    real = auto.decide

    def decide_or_fail(st, *a, **k):
        if st["trade_id"] == bad:
            raise KeyError("greeks")
        return real(st, *a, **k)

    monkeypatch.setattr(auto, "decide", decide_or_fail)
    assert await h.svc.tick() == ["target"]  # the other trade still got its order
    assert [o["trade_id"] for o in h.working()] == [good]
    await h.svc.tick()
    errors = [x for x in h.svc.state["log"] if "hit an error" in x["text"]]
    assert len(errors) == 1 and errors[0]["trade_id"] == bad  # said once, on its trade
    assert "KeyError" in errors[0]["text"]


@pytest.mark.anyio
async def test_no_resting_profit_target_for_a_trade_split_across_two_orders():
    h = Harness([], QUOTES)
    tid = await h.open_strangle()
    wide = [
        leg("P", 555, -1),
        leg("P", 545, 1),
        leg("P", 535, -1),
        leg("C", 610, -1),
        leg("C", 620, 1),
        leg("C", 630, -1),
    ]
    assert len(auto.sides(strat(legs=wide), "close")) == 2
    h.portfolio.snapshot["underlyings"][0]["strategies"] = [strat(tid=tid, legs=wide)]
    await h.svc.set_trade(tid, True)
    assert await h.svc.tick() == []  # a whole-trade target on each half would pay it twice
    assert h.working() == []
