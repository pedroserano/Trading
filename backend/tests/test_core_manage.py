from app import core_manage as M


def x(sym, rank, price=50.0, cand=False, nd=0.5, y=0.07, name=None):
    return {
        "symbol": sym,
        "rank": rank,
        "price": price,
        "candidate": cand,
        "metrics": {"net_debt_ebitda": nd, "fcf_yield": y},
        "gate": {"fcf_yield": y, "needed": 0.06},
    }


def hold(sym, shares, price=50.0, status="in", trim=None):
    v = shares * price
    return {
        "symbol": sym,
        "shares": shares,
        "price": price,
        "value": v,
        "pct_nlv": v / 100_000,
        "status": status,
        "trim_shares": trim,
    }


ALLOC = {
    "ok": True,
    "per_name": {"low": 2_000.0, "high": 3_000.0},
    "name_limits": {"no_buy": 10_000.0, "trim": 15_000.0},
    "buy_room": 20_000.0,
}
ST = {"names_min": 3, "name_hard_pct": 0.15}


def cash(spend):
    return {"free_cash": spend, "reserve": 0.0, "puts": 0.0, "spendable": spend}


def test_spendable_cash_leaves_reserve_and_put_cash_and_never_borrows():
    acct = {"cash": 30_000.0, "sweep": 5_000.0, "margin_balance": 0.0}
    c = M.spendable_cash(acct, 10_000.0, 8_000.0)
    assert c["spendable"] == 17_000.0
    assert M.spendable_cash({**acct, "margin_balance": 1.0}, 0, 0)["spendable"] == 0.0
    assert M.spendable_cash({**acct, "cash": -1.0}, 0, 0)["spendable"] == 5_000.0 * 0


def test_sell_rules_follow_the_blueprint_and_a_fall_inside_the_top_forty_is_not_a_sell():
    assert M.sell_reasons(x("A", 25), 100, 0.04) == []  # rank 5 to 25 of 100: still inside 40
    assert "outside the top 40%" in M.sell_reasons(x("B", 41), 100, 0.04)[0]
    assert "net debt / EBITDA 3.5" in M.sell_reasons(x("C", 5, nd=3.5), 100, 0.04)[0]
    assert "under half the Treasury" in M.sell_reasons(x("D", 5, y=0.015), 100, 0.04)[0]
    assert M.sell_reasons(x("E", 5, y=0.02), 100, 0.04) == []  # exactly half is not under


def test_buys_top_up_below_band_first_then_new_names_in_whole_shares_inside_the_cash():
    result = {
        "ranked": [
            x("HELD", 1, cand=True),
            x("NEW1", 2, cand=True),
            x("NEW2", 3, cand=True),
            x("DEAR", 4),
        ]
    }
    holdings = [hold("HELD", 20, status="below"), hold("DEAR", 10)]
    out = M.propose(holdings, result, ALLOC, cash(4_000.0), 0.04, ST)
    by = {b["symbol"]: b for b in out["buys"]}
    assert by["HELD"]["kind"] == "top up" and by["HELD"]["shares"] == 30  # 1,500 to the 2,500 mid
    assert "NEW1" in by and by["NEW1"]["shares"] == 50 and by["NEW1"]["cost"] == 2500.0 - 0
    assert sum(b["cost"] for b in out["buys"]) <= 4_000.0  # never beyond the cash
    assert "DEAR" not in by  # held, not a candidate: no buy


def test_no_cash_means_no_buys_and_says_why_with_no_margin():
    result = {"ranked": [x("NEW", 1, cand=True)]}
    out = M.propose([], result, ALLOC, cash(0.0), 0.04, ST)
    assert out["buys"] == [] and any("No margin" in n for n in out["notes"])


def test_new_names_stop_at_the_least_number_of_names():
    result = {"ranked": [x(f"N{i}", i, cand=True) for i in range(1, 6)]}
    holdings = [hold("N1", 50), hold("N2", 50)]
    out = M.propose(holdings, result, ALLOC, cash(50_000.0), 0.04, ST)  # names_min is 3
    assert [b["symbol"] for b in out["buys"]] == ["N3"]


def test_sells_and_trims_only_screened_stocks_and_a_fund_is_left_alone():
    result = {
        "ranked": [x("OUT", 90), x("BIG", 1), x("OK", 2)] + [x(f"F{i}", 3 + i) for i in range(7)]
    }
    holdings = [
        hold("OUT", 10),
        hold("BIG", 400, status="trim", trim=100),
        hold("OK", 10),
        hold("VOO", 100, price=600.0, status=None),
    ]
    out = M.propose(holdings, result, ALLOC, cash(0.0), 0.04, ST)
    assert [s["symbol"] for s in out["sells"]] == ["OUT"]
    assert [t["symbol"] for t in out["trims"]] == ["BIG"] and out["trims"][0]["shares"] == 100
    assert not any(a["symbol"] == "VOO" for a in out["sells"] + out["trims"])


def test_no_ranking_gives_no_proposals():
    out = M.propose([], None, ALLOC, cash(1.0), 0.04, ST)
    assert out["buys"] == [] and out["notes"] == ["No ranking yet."]


def test_the_index_fund_is_bought_after_the_stocks_from_the_cash_left_and_never_sold():
    alloc = {
        **ALLOC,
        "index": {
            "on": True,
            "symbol": "VOO",
            "share": 0.5,
            "target": 5_000.0,
            "held": 1_000.0,
            "room": 4_000.0,
        },
    }
    result = {"ranked": [x("NEW", 1, cand=True)]}
    holdings = [hold("VOO", 2, price=500.0, status=None)]
    out = M.propose(holdings, result, alloc, cash(5_000.0), 0.04, ST, 500.0)
    kinds = [b["kind"] for b in out["buys"]]
    assert kinds == ["new", "fund"]  # stock first
    fund = out["buys"][1]
    assert fund["symbol"] == "VOO" and fund["shares"] == 5  # 2,500 left, under the 4,000 room
    assert out["sells"] == [] and out["trims"] == []
    off = {**alloc, "index": {**alloc["index"], "on": False}}
    assert [
        b["kind"] for b in M.propose(holdings, result, off, cash(5_000.0), 0.04, ST, 500.0)["buys"]
    ] == ["new"]


def test_the_allocator_splits_the_stock_target_with_the_fund_and_validates_its_settings():
    from app import allocator as A

    st = {**A.merged(None, "reg_t"), "index_enabled": True, "index_share": 0.4}
    out = A.allocate(100_000.0, 10_000.0, 15.0, st, "reg_t", 20_000.0, 8_000.0)
    gross = out["gross_target"]
    assert out["index"]["target"] == round(gross * 0.4, 2) and out["stock_target"] == round(
        gross * 0.6, 2
    )
    assert out["buy_room"] == round(
        max(gross * 0.6 - 12_000.0, 0), 2
    )  # the fund's 8,000 is not stock
    assert out["per_name"]["high"] == round(gross * 0.6 / 10, 2)
    forced = A.allocate(100_000.0, 10_000.0, 15.0, A.merged(None, "reg_t"), "reg_t", 0.0, 0.0, 1.0)
    assert forced["index"]["on"] and forced["buy_room"] == 0.0
    assert A.validate({"index_symbol": " voo "}, "reg_t")["index_symbol"] == "VOO"
    import pytest

    with pytest.raises(ValueError):
        A.validate({"index_symbol": "NOT A TICKER"}, "reg_t")


def test_rotate_out_sells_fund_shares_for_the_cash_the_stock_buys_lack_only_when_on():
    alloc = {
        **ALLOC,
        "index": {
            "on": True,
            "symbol": "VOO",
            "share": 0.5,
            "target": 5_000.0,
            "held": 4_000.0,
            "room": 1_000.0,
        },
    }
    result = {"ranked": [x("NEW", 1, cand=True)]}
    holdings = [hold("VOO", 8, price=500.0, status=None)]
    on = M.propose(
        holdings, result, alloc, cash(1_000.0), 0.04, {**ST, "index_rotate": True}, 500.0
    )
    rot = [s for s in on["sells"] if s["symbol"] == "VOO"]
    assert len(rot) == 1 and rot[0]["shares"] == 3  # the stock wants 2,500; 1,500 short = 3 shares
    assert "tax cost" in rot[0]["reasons"][0]
    off = M.propose(holdings, result, alloc, cash(1_000.0), 0.04, ST, 500.0)
    assert not [s for s in off["sells"] if s["symbol"] == "VOO"]


def test_derisk_plan_orders_the_steps_and_says_how_much_cash_restores_it():
    from app import core_derisk as D

    clear = {"floor": 150_000, "equity": 200_000}
    assert D.needed(clear, 0.10) == 0 and D.plan(clear, 0.10, {}, [], None) is None
    assert D.needed({"floor": None, "equity": 1.0}, 0.10) == 0  # Reg T: no floor
    near = {"floor": 150_000, "equity": 160_000}  # floor + 10% is 165,000
    snap = {
        "underlyings": [
            {
                "symbol": "AAA",
                "strategies": [
                    {
                        "name": "Strangle",
                        "numbers": {"max_loss": None},
                        "flags": [],
                        "legs": [{"kind": "OPTION"}],
                    },
                    {
                        "name": "Short put",
                        "numbers": {"max_loss": 5_000},
                        "flags": [{"kind": "tested"}],
                        "legs": [{"kind": "OPTION"}],
                    },
                ],
            }
        ]
    }
    hold = [
        {"symbol": "X", "value": 100.0, "over_target": 0.0},
        {"symbol": "Y", "value": 50.0, "over_target": 20.0},
    ]
    p = D.plan(
        near,
        0.10,
        snap,
        hold,
        {"ranked": [{"symbol": "X", "score": 80}, {"symbol": "Y", "score": 60}]},
    )
    assert p["short_by"] == 5_000
    assert [s["step"] for s in p["steps"]] == [1, 2, 4, 5]
    assert "AAA Short put" in p["steps"][1]["detail"].split("AAA Strangle")[0]  # tested first
    assert "5,000" in p["steps"][2]["detail"]
    assert p["steps"][3]["detail"].index("Y") < p["steps"][3]["detail"].index("X")


def test_derisk_adds_the_box_steps_when_a_box_is_due():
    from app import core_derisk as D

    near = {"floor": 150_000, "equity": 160_000}
    rolls = [
        {
            "symbol": "SPX",
            "expiration": "2027-03-19",
            "dte": 40,
            "status": "repay",
            "covered": False,
            "face": 20_000.0,
        }
    ]
    p = D.plan(near, 0.10, {}, [], None, rolls)
    steps = [s["step"] for s in p["steps"]]
    assert steps == [1, 2, 3, 6, 4, 5]  # a box that cannot roll is repaid before cash and trims
    assert "SPX 2027-03-19" in p["steps"][2]["detail"]
    assert D.plan(near, 0.10, {}, [], None, [{**rolls[0], "status": "ok"}])["steps"][2]["step"] == 4
