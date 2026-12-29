import pytest
from test_core_manage import ALLOC, ST, cash, hold, x

from app import core_bear as B
from app import core_manage as M


def closes(*vals):
    return [(i, v) for i, v in enumerate(vals)]


def test_drawdown_is_measured_from_the_high_and_needs_enough_history():
    series = closes(*([100.0] * 10 + [120.0] + [110.0] * 10 + [90.0] * 5))
    dd = B.drawdown(series)
    assert dd["high"] == 120.0 and dd["last"] == 90.0 and dd["drawdown"] == 0.25
    assert B.drawdown(closes(100.0, 90.0)) is None


def test_bear_state_triggers_at_the_setting_and_names_the_resume_yield():
    dd = {"drawdown": 0.20, "high": 100, "last": 80}
    on = B.bear_state(dd, 0.20, 0.04, 0.04)
    assert on["active"] and on["resume_yield"] == pytest.approx(0.08)
    off = B.bear_state({**dd, "drawdown": 0.19}, 0.20, 0.04, 0.04)
    assert not off["active"]
    assert B.bear_state(None, 0.2, 0.04, 0.04) == {"active": False, "known": False, "trigger": 0.2}


def test_entry_price_is_where_the_yield_reaches_the_need():
    assert B.entry_price(100.0, 0.06, 0.08) == 75.0  # 6% now; 8% needs a price a quarter lower
    assert B.entry_price(None, 0.06, 0.08) is None and B.entry_price(100.0, 0.06, 0) is None


def tq(sym, rank, y):
    r = x(sym, rank, cand=True, y=y)
    r["top_quality"] = True
    return r


def test_in_a_bear_only_top_quality_stocks_at_the_resume_yield_are_bought_and_sells_go_on():
    result = {"ranked": [tq("CHEAP", 1, 0.09), tq("OKAY", 2, 0.06), x("OUT", 90)]}
    holdings = [hold("OUT", 10)]
    bear = B.bear_state({"drawdown": 0.3, "high": 1, "last": 0.7}, 0.2, 0.04, 0.04)  # needs 8%
    out = M.propose(holdings, result, ALLOC, cash(50_000.0), 0.04, ST, None, bear)
    assert [b["symbol"] for b in out["buys"]] == ["CHEAP"]
    assert [s["symbol"] for s in out["sells"]] == ["OUT"]  # selling carries on
    assert "Bear protocol" in out["notes"][0] and "30%" in out["notes"][0]
    calm = M.propose(holdings, result, ALLOC, cash(50_000.0), 0.04, ST)
    assert {b["symbol"] for b in calm["buys"]} == {"CHEAP", "OKAY"}


def test_the_fund_is_not_bought_in_a_bear():
    alloc = {
        **ALLOC,
        "index": {
            "on": True,
            "symbol": "VOO",
            "share": 1.0,
            "target": 9e3,
            "held": 0.0,
            "room": 9e3,
        },
    }
    bear = B.bear_state({"drawdown": 0.3, "high": 1, "last": 0.7}, 0.2, 0.04, 0.04)
    out = M.propose([], {"ranked": [x("A", 1)]}, alloc, cash(5_000.0), 0.04, ST, 500.0, bear)
    assert out["buys"] == []


class Store:
    def __init__(self):
        self.d = {}

    async def get_setting(self, k):
        return self.d.get(k)

    async def set_setting(self, k, v):
        self.d[k] = v


class Ranker:
    def __init__(self):
        self.task = None
        self.started = 0

    def start(self):
        self.started += 1


class Notifier:
    def __init__(self):
        self.sent = []

    async def send(self, title, message, url="", priority=0):
        self.sent.append((title, message))


@pytest.mark.anyio
async def test_the_quarterly_check_starts_a_ranking_then_tells_what_the_plan_would_do():
    store, ranker, note, now = Store(), Ranker(), Notifier(), [1_000_000_000.0]

    async def accounts():
        return [
            ("sim", {"enabled": True, "core_level": "notify", "rebalance_days": 90}),
            ("live", {"enabled": True, "core_level": "off", "rebalance_days": 90}),
        ]

    async def summary(key):
        return f"{key}: 2 to buy, 0 to sell, 0 to trim."

    sched = B.CoreSchedule(store, ranker, accounts, summary, note, clock=lambda: now[0])
    assert await sched.check() == "ranking started" and ranker.started == 1
    assert await sched.check() is None  # not again for six hours: the first may still be running
    store.d["buffett_scores"] = {"result": {"ranked": []}, "at": now[0]}
    assert await sched.check() == "notified"
    assert note.sent == [("Core Stocks rebalance", "sim: 2 to buy, 0 to sell, 0 to trim.")]
    assert await sched.check() is None  # a fresh ranking, already told
    now[0] += 91 * 86400
    assert await sched.check() == "ranking started" and ranker.started == 2


@pytest.mark.anyio
async def test_nothing_runs_when_no_account_is_on_notify():
    ranker = Ranker()

    async def accounts():
        return [("sim", {"enabled": True, "core_level": "off", "rebalance_days": 90})]

    sched = B.CoreSchedule(Store(), ranker, accounts, None, Notifier())
    assert await sched.check() is None and ranker.started == 0
