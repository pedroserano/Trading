from datetime import UTC, date, datetime, timedelta

import pytest
from fake_source import ConnectedSchwab, DemoDataSource, _demo_history, _demo_txn
from fastapi.testclient import TestClient

from app import chains
from app.chain_service import ChainService
from app.config import Settings
from app.main import create_app
from app.notify import ET
from app.options import option_symbol
from app.portfolio import PortfolioService
from app.store import MemoryStore

TODAY = date(2026, 11, 11)
EXP = date(2026, 12, 18)
NEXT = date(2027, 1, 15)
T0 = datetime(2026, 10, 1, 15, tzinfo=UTC)


def sym(pc, k, exp=EXP, u="SPY"):
    return option_symbol(u, exp, pc, k)


def at(minutes):
    return T0 + timedelta(minutes=minutes)


def groups(*txns):
    return chains.merge([g for t in txns if (g := chains.normalize(t)) is not None])


def by_strategy(result):
    return {c["strategy"]: c for c in result["chains"]}


# Parsing --------------------------------------------------------------------------------


def test_normalize_reads_direction_effect_and_fees():
    t = _demo_txn(7, at(0), [(sym("P", 555), -1, 4.85, "open"), (sym("P", 550), 1, 4.0, "open")])
    g = chains.normalize(t)
    assert g.key == "70" and g.kind == "trade" and g.fees == 1.30
    assert [(f.quantity, f.effect, f.price) for f in g.fills] == [
        (-1, "open", 4.85),
        (1, "open", 4.0),
    ]
    assert chains.normalize({"type": "DIVIDEND_OR_INTEREST"}) is None
    exp = _demo_txn(
        8,
        at(0),
        [(sym("P", 555), 1, 0.0, "close")],
        kind="RECEIVE_AND_DELIVER",
        desc="OPTION EXPIRATION",
    )
    assert chains.normalize(exp).kind == "expire"


def test_timestamps_in_schwab_formats():
    assert chains._ts("2026-10-01T15:00:00+0000") == T0.timestamp()
    assert chains._ts("2026-10-01T15:00:00Z") == T0.timestamp()
    assert chains._ts(T0.timestamp() * 1000) == T0.timestamp()


# Building -------------------------------------------------------------------------------


def test_open_then_roll_in_one_order_is_one_chain_with_cumulative_credit():
    r = chains.build(
        groups(
            _demo_txn(
                1, at(0), [(sym("P", 545), -1, 3.10, "open"), (sym("C", 600), -1, 2.80, "open")]
            ),
            _demo_txn(
                2,
                at(60 * 24 * 20),
                [
                    (sym("P", 545), 1, 1.20, "close"),
                    (sym("C", 600), 1, 3.60, "close"),
                    (sym("P", 555, NEXT), -1, 4.85, "open"),
                    (sym("C", 610, NEXT), -1, 3.95, "open"),
                ],
            ),
        ),
        {sym("P", 555, NEXT): {"quantity": -1}, sym("C", 610, NEXT): {"quantity": -1}},
    )
    (c,) = r["chains"]
    assert c["strategy"] == "Strangle" and c["status"] == "open"
    assert [e["kind"] for e in c["events"]] == ["open", "roll"]
    assert chains.trade_info(r["chains"])[c["id"]] == {
        "strategy": "Strangle",
        "net": pytest.approx(590 - 480 + 880),
        "rolls": 1,
        "opened_at": c["opened_at"],
        # The current position began at the roll.
        "since": c["events"][1]["at"],
    }
    assert c["holdings"] == {sym("P", 555, NEXT): -1, sym("C", 610, NEXT): -1}
    assert r["mismatches"] == []


def test_roll_as_two_orders_is_linked_and_can_be_split_or_linked_by_hand():
    txns = (
        _demo_txn(1, at(0), [(sym("P", 545), -1, 3.10, "open")]),
        _demo_txn(2, at(60), [(sym("P", 545), 1, 1.20, "close")]),
        _demo_txn(3, at(65), [(sym("P", 545, NEXT), -1, 3.40, "open")]),
    )
    pos = {sym("P", 545, NEXT): {"quantity": -1}}
    r = chains.build(groups(*txns), pos)
    (c,) = r["chains"]
    assert [e["kind"] for e in c["events"]] == ["open", "close", "roll"]
    assert c["events"][-1]["auto_linked"] and "15 minutes" in c["events"][-1]["note"]
    split = chains.build(groups(*txns), pos, {"split": ["30"]})
    assert [x["status"] for x in split["chains"]] == ["closed", "open"]
    # Hours later the same day, closed at 66 DTE for a profit: a finished trade, a new one.
    late = (txns[0], txns[1], _demo_txn(3, at(180), [(sym("P", 545, NEXT), -1, 3.4, "open")]))
    r = chains.build(groups(*late), pos)
    assert len(r["chains"]) == 2 and r["proposals"] == []
    first = r["chains"][0]["id"]
    linked = chains.build(groups(*late), pos, {"link": {"30": first}})
    (c,) = linked["chains"]
    assert c["events"][-1]["note"] == "Linked by you" and c["status"] == "open"


def test_rolls_are_decided_without_asking():
    near = date(2026, 10, 16)  # 15 DTE on the day of the close

    def case(close_price, open_legs, minutes=180, exp=near):
        txns = (
            _demo_txn(1, at(0), [(sym("P", 545, exp), -1, 3.10, "open")]),
            _demo_txn(2, at(60), [(sym("P", 545, exp), 1, close_price, "close")]),
            _demo_txn(3, at(minutes), open_legs),
        )
        held = {symbol: {"quantity": n} for symbol, n, _, _ in open_legs}
        return chains.build(groups(*txns), held)

    new_put = [(sym("P", 540, NEXT), -2, 3.4, "open")]
    # Closed inside 21 DTE, a short put reopened that afternoon (other strike, size): a roll.
    (c,) = case(1.20, new_put)["chains"]
    assert c["events"][-1]["kind"] == "roll" and "15 DTE" in c["events"][-1]["note"]
    # Closed at a loss, far from expiration, reopened the same day: a roll.
    (c,) = case(5.00, new_put, exp=EXP)["chains"]
    assert "at a loss" in c["events"][-1]["note"]
    # A different position (a short call) is a new trade, whatever the timing.
    r = case(1.20, [(sym("C", 600, NEXT), -1, 2.0, "open")], minutes=65)
    assert len(r["chains"]) == 2
    # The next day: a new trade.
    assert len(case(1.20, new_put, minutes=60 * 24 + 60)["chains"]) == 2
    # Within 15 minutes, a winner far from expiration still counts: same position, a roll.
    (c,) = case(1.20, new_put, minutes=70, exp=EXP)["chains"]
    assert "15 minutes" in c["events"][-1]["note"]
    assert case(1.20, new_put)["proposals"] == []


def test_expiration_and_partial_close():
    r = chains.build(
        groups(
            _demo_txn(1, at(0), [(sym("P", 545), -2, 3.10, "open")]),
            _demo_txn(2, at(10), [(sym("P", 545), 1, 1.00, "close")]),
            _demo_txn(
                3,
                at(20),
                [(sym("P", 545), 1, 0.0, "close")],
                kind="RECEIVE_AND_DELIVER",
                desc="REMOVAL OF OPTION DUE TO EXPIRATION",
            ),
        ),
        {},
    )
    (c,) = r["chains"]
    assert [e["kind"] for e in c["events"]] == ["open", "close", "expire"]
    assert c["status"] == "closed"
    assert c["realized_pl"] == pytest.approx(620 - 100 - 1.30 - 0.65)


def test_assignment_shares_join_the_option_chain():
    put = sym("P", 545)
    shares = {
        "activityId": 9,
        "orderId": None,
        "time": at(30).isoformat(),
        "type": "RECEIVE_AND_DELIVER",
        "description": "ASSIGNMENT",
        "netAmount": -54500,
        "transferItems": [
            {
                "instrument": {"assetType": "EQUITY", "symbol": "SPY"},
                "amount": 100,
                "cost": -54500,
                "price": 545,
                "positionEffect": "OPENING",
            }
        ],
    }
    r = chains.build(
        groups(
            _demo_txn(1, at(0), [(put, -1, 3.10, "open")]),
            _demo_txn(
                2,
                at(30),
                [(put, 1, 0.0, "close")],
                kind="RECEIVE_AND_DELIVER",
                desc="OPTION ASSIGNMENT",
            ),
            shares,
        ),
        {"SPY": {"quantity": 100, "underlying": "SPY"}},
    )
    (c,) = r["chains"]
    assert [e["kind"] for e in c["events"]] == ["open", "assign", "assign"]
    assert c["holdings"] == {"SPY": 100} and c["status"] == "open"
    assert r["mismatches"] == []


def test_positions_from_before_the_history_are_carried_in_and_closable():
    pos = {
        sym("P", 470): {"quantity": 1, "avg_price": 2.1, "underlying": "QQQ"},
        sym("P", 475): {"quantity": -1, "avg_price": 2.75, "underlying": "QQQ"},
    }
    r = chains.build([], pos)
    (c,) = r["chains"]
    assert c["carried_in"] and c["strategy"] == "Put vertical"
    assert c["events"][0]["net"] == pytest.approx(65.0)
    # A close of something bought before the history starts: the position it closed is
    # reconstructed as a carried-in chain, which this order then closes.
    closing = _demo_txn(
        1, at(0), [(sym("P", 470), -1, 0.5, "close"), (sym("P", 475), 1, 0.9, "close")]
    )
    r = chains.build(groups(closing), {})
    (c,) = r["chains"]
    assert c["carried_in"] and c["status"] == "closed" and r["unmatched"] == []
    assert [e["kind"] for e in c["events"]] == ["carried", "close"]
    assert "opening price is unknown" in c["events"][0]["note"]
    from app.sim import stats

    assert stats(r["chains"]) == []  # excluded from results by strategy


def test_mismatch_reported_when_schwab_disagrees():
    r = chains.build(
        groups(_demo_txn(1, at(0), [(sym("P", 545), -1, 3.10, "open")])),
        {sym("P", 545): {"quantity": -2}},
    )
    # One contract is carried in to make up the difference, so nothing is lost.
    assert sum(abs(q) for c in r["chains"] for q in c["holdings"].values()) == 2
    assert r["mismatches"] == []


# Demo history, service and positions ----------------------------------------------------


@pytest.fixture
def anyio_backend():
    return "asyncio"


def demo_setup():
    store = MemoryStore()
    demo = DemoDataSource(today=TODAY)
    s = Settings(
        _env_file=None,
        app_password="p" * 12,
        secret_key="s" * 32,
        schwab_app_key="k",
        schwab_app_secret="s",
    )

    async def resolver():
        return DemoDataSource.HASH

    pf = PortfolioService(
        demo,
        store,
        s,
        lambda: {},
        resolver,
        "demo",
        clock=lambda: datetime(2026, 11, 11, 11, tzinfo=ET),
    )
    svc = ChainService(demo, store, pf, resolver)
    pf.trade_info, pf.chain_holdings = svc.trade_info, svc.holdings
    return store, demo, pf, svc


@pytest.mark.anyio
async def test_demo_history_builds_expected_chains_and_feeds_positions():
    store, demo, pf, svc = demo_setup()
    await pf.tick()  # loads positions
    assert len(_demo_history(demo)) == 6
    assert await svc.sync() == 6
    assert await svc.sync() == 0  # idempotent
    res = svc.result
    assert res["mismatches"] == [] and res["unmatched"] == []
    names = sorted(
        (c["underlying"], c["strategy"], c["status"], c["carried_in"]) for c in res["chains"]
    )
    assert names == [
        ("AAPL", "Covered call", "open", True),
        ("IWM", "Short put", "open", False),
        ("QQQ", "Iron condor", "open", True),
        ("SPY", "Iron condor", "closed", False),
        ("SPY", "Put vertical", "open", False),
        ("SPY", "Strangle", "open", False),
    ]
    strangle = next(c for c in res["chains"] if c["strategy"] == "Strangle")
    assert [e["kind"] for e in strangle["events"]] == ["open", "roll"]
    await pf.tick()
    spy = next(u for u in pf.snapshot["underlyings"] if u["symbol"] == "SPY")
    st = next(s for s in spy["strategies"] if s["name"] == "Strangle")
    assert st["trade_id"] == strangle["id"] and st["rolls"] == 1
    assert st["numbers"]["open_value"] == pytest.approx(590 - 480 + 880)


def test_chain_api_link_split_and_activity(tmp_path):
    s = Settings(
        _env_file=None,
        app_password="p" * 12,
        secret_key="s" * 32,
        schwab_app_key="k",
        schwab_app_secret="s",
        cookie_secure=False,
        data_dir=tmp_path,
    )
    app = create_app(
        s,
        ConnectedSchwab(),
        store=MemoryStore(),
        start_background=False,
        static_dir=tmp_path / "x",
        source=DemoDataSource(today=TODAY),
    )
    with TestClient(app, follow_redirects=False) as c:
        c.post("/login", data={"password": "p" * 12})
        assert c.get("/api/chains").json()["chains"] == []
        assert c.get("/api/chains?account=sim").json()["chains"] == []
        act = c.get("/api/activity?account=live").json()
        assert act["account"] == "live" and act["orders"] == []
        assert c.post("/api/chains/link", json={"group": "1", "chain": "nope"}).status_code == 400
        assert c.post("/api/chains/split", json={"group": "1"}).json() == {"ok": True}


def test_history_counts_order_and_stats_follow_each_sync(tmp_path):
    s = Settings(
        _env_file=None,
        app_password="p" * 12,
        secret_key="s" * 32,
        schwab_app_key="k",
        schwab_app_secret="s",
        cookie_secure=False,
        data_dir=tmp_path,
    )
    app = create_app(
        s,
        ConnectedSchwab(),
        store=MemoryStore(),
        start_background=False,
        static_dir=tmp_path / "x",
        source=DemoDataSource(today=TODAY),
    )

    def chain(i, status, closed, source="schwab", pl=10.0):
        return {
            "id": str(i), "status": status, "closed_at": closed, "opened_at": 1,
            "source": source, "strategy": "Strangle", "realized_pl": pl,
        }  # fmt: skip

    cs = app.state.accounts["chains"]["live"]
    base = {"proposals": [], "unmatched": [], "mismatches": []}
    with TestClient(app, follow_redirects=False) as c:
        c.post("/login", data={"password": "p" * 12})
        cs.result = {
            **base,
            "chains": [
                chain(1, "closed", 90000),
                chain(2, "open", None),
                chain(3, "closed", 190000, "sheet"),
            ],
        }
        act = c.get("/api/activity?account=live").json()
        assert [t["id"] for t in act["trades"]] == ["2", "3", "1"]
        assert act["trade_counts"] == {"all": 3, "schwab": 2, "sheet": 1}
        assert act["stats"][0]["trades"] == 2 and act["stats"][0]["total_pl"] == 20.0
        assert [t["id"] for t in c.get("/api/activity?account=live&limit=1").json()["trades"]] == [
            "2"
        ]
        only = c.get("/api/activity?account=live&source=sheet").json()
        assert [t["id"] for t in only["trades"]] == ["3"] and only["trades_shown_of"] == 1
        # A sync replaces the result: the next read sees the new trades.
        cs.result = {**base, "chains": [chain(7, "open", None, pl=-4.0)]}
        act = c.get("/api/activity?account=live").json()
        assert [t["id"] for t in act["trades"]] == ["7"] and act["stats"] == []


def test_a_strangle_of_two_filled_in_pieces_is_still_a_strangle_not_custom():
    """Two contracts per leg fill as two lots a leg (different prices): the legs group as two
    strangles, which is one kind of trade, not Custom."""

    def fill(sym, put_call, strike, q, price):
        return chains.Fill(
            option_symbol("SPY", date(2027, 1, 15), put_call, strike),
            "SPY",
            q,
            price,
            "open",
            100,
            put_call,
        )

    pieces = [
        fill("P", "P", 555, -1, 3.0),
        fill("P", "P", 555, -1, 3.1),
        fill("C", "C", 610, -1, 2.0),
        fill("C", "C", 610, -1, 2.1),
    ]
    assert chains._name(pieces) == "Strangle"
    assert chains._name(pieces[:1] + pieces[2:3]) == "Strangle"  # one contract a leg
    # Different kinds of trade in one order stay Custom: 2 puts and 1 call are a strangle and
    # a short put.
    assert chains._name(pieces[:3]) == "Custom"
    mixed = [fill("P", "P", 555, -1, 3.0), fill("C", "C", 610, 1, 2.0)]
    assert chains._name(mixed) != "Strangle"


def test_a_two_lot_order_is_named_for_its_kind_on_the_ticket_too():
    from app.orders import Ticket, TicketLeg, strategy_name

    exp = date(2027, 1, 15)
    t = Ticket(
        legs=[
            TicketLeg.parse(option_symbol("SPY", exp, "P", 555), -2, "open"),
            TicketLeg.parse(option_symbol("SPY", exp, "C", 610), -2, "open"),
        ],
        intent="open",
        duration="DAY",
        limit_net=5.0,
    )
    assert strategy_name(t) == "Strangle"


def test_chain_carries_the_days_move_in_points_and_percent():
    from app.chain import chain_rows

    raw = {"underlyingPrice": 102.0, "underlying": {"close": 100.0}}
    out = chain_rows(raw)
    assert out["change"] == 2.0 and out["change_pct"] == 2.0
    raw = {"underlyingPrice": 99.0, "underlying": {"change": -1.0, "percentChange": -1.0}}
    out = chain_rows(raw)
    assert out["change"] == -1.0 and out["change_pct"] == -1.0
    assert chain_rows({"underlyingPrice": 5.0})["change"] is None


def test_a_gtc_order_filling_over_several_days_is_one_group_a_day():
    legs = [(sym("P", 560), -1, 2.0, "open"), (sym("C", 610), -1, 2.0, "open")]
    d1 = _demo_txn(1, at(0), legs)
    same_day = _demo_txn(2, at(30), legs)
    next_day = _demo_txn(3, at(0) + timedelta(days=1), legs)
    for t in (same_day, next_day):
        t["orderId"] = d1["orderId"]
    merged = groups(d1, same_day, next_day)
    assert len(merged) == 2
    assert merged[0].time < merged[1].time
    assert len(merged[0].fills) == 4 and len(merged[1].fills) == 2
