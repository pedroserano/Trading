"""The core stock lens's HTTP routes, kept out of main.py: the Buffett screen and ranking, the
Core Universe, and the capital allocator's per-account settings."""

from collections.abc import Callable
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import allocator as alloc_mod
from . import buffett as buffett_mod
from . import cash as cash_mod
from . import chain as chain_mod
from . import core as core_mod
from . import core_bear, core_box, core_derisk, core_leaps, core_manage, core_puts
from . import universe as universe_mod
from .fundamentals import Fundamentals
from .strategies import COVERED_KINDS


class UniverseIn(BaseModel):
    text: str = Field("", max_length=20000)  # symbols added by hand
    indexes: list[str] = Field(default_factory=list, max_length=3)
    dropped_sectors: list[str] | None = Field(None, max_length=20)


class CikIn(BaseModel):
    symbol: str = Field(max_length=10)
    cik: int
    earlier: list[int] = Field(default_factory=list, max_length=5)  # predecessors, oldest first


def build(
    store, portfolios: dict, source, earnings, require_login: Callable, known: Callable, notifier
):
    """The router and the ranker (kept on app.state). Called once from create_app."""
    router = APIRouter()
    fundamentals = Fundamentals(store)
    core_universe = universe_mod.CoreUniverse(store, earnings)
    ranker = buffett_mod.CoreRanker(store, source, fundamentals, core_universe)

    @router.get("/api/core-stocks", dependencies=[Depends(require_login)])
    async def api_core_stocks():
        return await ranker.view()

    @router.post("/api/core-stocks/universe", dependencies=[Depends(require_login)])
    async def api_core_stocks_universe(body: UniverseIn):
        try:
            await core_universe.save(
                body.indexes, buffett_mod.parse_symbols(body.text), body.dropped_sectors
            )
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return await ranker.view()

    @router.post("/api/core-stocks/run", dependencies=[Depends(require_login)])
    async def api_core_stocks_run():
        ranker.start()
        return await ranker.view()

    async def stock_held(account: str) -> tuple[dict, dict, dict, float]:
        """(prices, long shares held, shares with covered calls, shares of the Reserve holding)
        read from the account. The Reserve holding (SGOV or the like) is not a Core Stocks
        holding, so it is left out of the shares held."""
        snap = portfolios[account].snapshot or {}
        saved = (await store.get_setting(alloc_mod.KEY) or {}).get(account) or {}
        reserve_sym = saved.get("reserve_symbol") or alloc_mod.DEFAULTS["reserve_symbol"]
        prices: dict = {}
        held: dict = {}
        covered: dict = {}
        for u in snap.get("underlyings", []):
            prices[u["symbol"]] = u.get("price")
            for stg in u.get("strategies", []):
                for leg in stg.get("legs", []):
                    if leg.get("kind") == "EQUITY" and leg.get("quantity", 0) > 0:
                        held[u["symbol"]] = held.get(u["symbol"], 0.0) + leg["quantity"]
                    elif (
                        stg.get("name") in COVERED_KINDS
                        and leg.get("kind") == "OPTION"
                        and leg.get("put_call") == "C"
                        and leg.get("quantity", 0) < 0
                    ):
                        covered[u["symbol"]] = covered.get(u["symbol"], 0.0) - 100 * leg["quantity"]
        return prices, held, covered, held.pop(reserve_sym, 0.0)

    async def core_allocation(account: str, index_share: float | None = None) -> dict:
        """The sleeves and Core's targets for an account, and its settings."""
        pf = portfolios[account]
        snap = pf.snapshot or {}
        acct = snap.get("account") or {}
        margin = acct.get("margin_type") or "reg_t"
        saved = (await store.get_setting(alloc_mod.KEY) or {}).get(account)
        st = alloc_mod.merged(saved, margin)
        prices, shares, _, reserve_shares = await stock_held(account)
        held = sum((prices.get(sym) or 0.0) * n for sym, n in shares.items())
        fund = st["index_symbol"]
        fund_value = (prices.get(fund) or 0.0) * shares.get(fund, 0.0)
        nlv = acct.get("net_liq")
        if nlv and st["box_enabled"] and not st["box_nlv_includes"]:
            # Schwab's net liq does not count the box debt: take the cost of closing them off.
            nlv -= core_box.liability(core_box.held_boxes(snap, pf.clock().date()))
        out = alloc_mod.allocate(
            nlv,
            alloc_mod.options_bp(snap),
            (snap.get("market") or {}).get("vix"),
            st,
            margin,
            held,
            fund_value,
            index_share,
            (prices.get(st["reserve_symbol"]) or 0.0) * reserve_shares,
            *core_leaps.stress(
                core_leaps.held(snap, core_mod.LEAPS_MIN_DTE),
                st["stress_drop"] * st["stress_beta"],
            ),
        )
        if out.get("ok"):
            fund_held = (out.get("index") or {}).get("held", 0.0)
            out["actual"] = alloc_mod.actual_mix(
                out["nlv"],
                out["sleeves"]["reserve_in_fund"],
                fund_held,
                max(held - fund_held, 0.0),
                acct.get("cash") or 0.0,
                acct.get("sweep") or 0.0,
                alloc_mod.options_bp(snap),
            )
            nlv_ = out["nlv"] or 1.0
            fund = st["index_symbol"]

            def line(sym, n, value):
                return {
                    "symbol": sym,
                    "shares": n,
                    "value": round(value, 2),
                    "share": round(value / nlv_, 4),
                }

            parts: dict[str, list] = {
                "reserve_fund": [
                    line(
                        st["reserve_symbol"],
                        reserve_shares,
                        (prices.get(st["reserve_symbol"]) or 0.0) * reserve_shares,
                    )
                ]
                if reserve_shares
                else [],
                "index_fund": [line(fund, shares[fund], fund_held)] if shares.get(fund) else [],
                "stocks": sorted(
                    (
                        line(sym, n, (prices.get(sym) or 0.0) * n)
                        for sym, n in shares.items()
                        if sym != fund
                    ),
                    key=lambda x: -x["value"],
                ),
                "cash": [
                    line(label, None, v)
                    for label, v in (
                        ("Cash", max(acct.get("cash") or 0.0, 0.0)),
                        ("Sweep", max(acct.get("sweep") or 0.0, 0.0)),
                    )
                    if v
                ],
                "other": sorted(
                    (
                        line(
                            f"{u['symbol']} options",
                            None,
                            sum(
                                (leg.get("mark") or 0.0) * leg["quantity"] * 100
                                for stg in u.get("strategies", [])
                                for leg in stg.get("legs", [])
                                if leg.get("kind") == "OPTION"
                            ),
                        )
                        for u in snap.get("underlyings", [])
                        if any(
                            leg.get("kind") == "OPTION"
                            for stg in u.get("strategies", [])
                            for leg in stg.get("legs", [])
                        )
                    ),
                    key=lambda x: x["value"],
                ),
            }
            bp = out["sleeves"]["options_used"]
            by_cash = min(
                bp, max(acct.get("cash") or 0.0, 0.0) + max(acct.get("sweep") or 0.0, 0.0)
            )
            by_fund = min(bp - by_cash, out["sleeves"]["reserve_in_fund"])
            parts["options"] = [
                line("In use in total", None, bp),
                line("held back from cash and sweep", None, by_cash),
                line(f"held back from {st['reserve_symbol']}", None, by_fund),
            ]
            if bp - by_cash - by_fund > 0.5:
                parts["options"].append(
                    line("resting on stock (not taken out above)", None, bp - by_cash - by_fund)
                )
            for row in out["actual"]:
                row["holdings"] = parts.get(row["key"], [])
            out["fund"] = {"symbol": fund, "price": prices.get(fund)}
            out["maintenance"] = acct.get("maintenance")
        return {
            "account": account,
            "margin_type": margin,
            "settings": st,
            "fields": [
                {"key": k, "label": lb, "low": lo, "high": hi, "kind": kd, "unit": un, "note": nt}
                for k, lb, lo, hi, kd, un, nt in alloc_mod.FIELDS
            ],
            "allocation": out,
        }

    @router.get("/api/core-stocks/allocation", dependencies=[Depends(require_login)])
    async def api_core_allocation(account: str = "sim"):
        known(account)
        return await core_allocation(account)

    @router.post("/api/core-stocks/settings", dependencies=[Depends(require_login)])
    async def api_core_settings(body: dict, account: str = "sim"):
        known(account)
        margin = ((portfolios[account].snapshot or {}).get("account") or {}).get(
            "margin_type"
        ) or "reg_t"
        try:
            clean_in = alloc_mod.validate(body, margin)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        everyone = dict(await store.get_setting(alloc_mod.KEY) or {})
        everyone[account] = {**(everyone.get(account) or {}), **clean_in}
        await store.set_setting(alloc_mod.KEY, everyone)
        return await core_allocation(account)

    NOTES_KEY = "core_notes"

    @router.post("/api/core-stocks/notes", dependencies=[Depends(require_login)])
    async def api_core_note(body: dict):
        """Your own note on a stock (why it is cheap, Fisher's points). Core never acts on it."""
        symbol = str(body.get("symbol") or "").strip().upper()
        text = str(body.get("text") or "").strip()[:2000]
        if not symbol or len(symbol) > 12:
            raise HTTPException(status_code=400, detail="a symbol is needed")
        notes = dict(await store.get_setting(NOTES_KEY) or {})
        if text:
            notes[symbol] = text
        else:
            notes.pop(symbol, None)
        await store.set_setting(NOTES_KEY, notes)
        return {"symbol": symbol, "text": text}

    @router.get("/api/core-stocks/candidates", dependencies=[Depends(require_login)])
    async def api_core_candidates(account: str = "sim"):
        known(account)
        saved = await store.get_setting(buffett_mod.SCORES_KEY) or {}
        alloc = await core_allocation(account)
        held = (await stock_held(account))[1]
        notes = await store.get_setting(NOTES_KEY) or {}
        view = buffett_mod.candidates_view(saved.get("result"), alloc["allocation"], held)
        for key in ("candidates", "waiting"):
            for row in view.get(key) or []:
                row["user_note"] = notes.get(row["symbol"], "")
        return {
            "account": account,
            "ranked_at": saved.get("at"),
            "treasury": saved.get("treasury"),
            "buy_room": alloc["allocation"].get("buy_room"),
            "per_name": alloc["allocation"].get("per_name"),
            "allocation_ok": alloc["allocation"].get("ok"),
            **view,
        }

    @router.get("/api/core-stocks/holdings", dependencies=[Depends(require_login)])
    async def api_core_holdings(account: str = "sim"):
        known(account)
        saved = await store.get_setting(buffett_mod.SCORES_KEY) or {}
        alloc = await core_allocation(account)
        prices, held, covered, _ = await stock_held(account)
        # Core is what the account holds: every long share position, read live from the
        # broker, so a sold stock leaves the list by itself.
        return {
            "account": account,
            **buffett_mod.holdings_view(
                dict(held),
                held,
                prices,
                saved.get("result"),
                alloc["allocation"],
                alloc["settings"],
                covered,
            ),
        }

    async def bear_for(settings: dict, treasury: float | None) -> dict:
        try:
            closes = await source.daily_closes("SPY", core_bear.BEAR_DAYS)
        except Exception:  # the market data being down must not block the page
            closes = []
        return core_bear.bear_state(
            core_bear.drawdown(closes),
            settings["bear_trigger"],
            treasury,
            settings["bear_resume_spread"],
        )

    async def bear_puts(account, result, alloc, bear, cash, entry, held, prices, snap):
        """Cash-secured puts on top-quality stocks at the strike where the resume yield is met."""
        today = portfolios[account].clock().date()
        per_high = alloc["allocation"]["per_name"]["high"]
        wts = buffett_mod.weights(result, (alloc["allocation"].get("names") or {}).get("max"))
        scale = core_puts.scale(bear["drawdown"])
        total_left = min(alloc["allocation"].get("buy_room") or 0.0, cash["spendable"])
        out, notes = [], []
        mine = {
            u["symbol"]: sum(cash_mod.put_cost(x) for x in u.get("strategies", []))
            for u in snap.get("underlyings", [])
        }
        for e in entry[:12]:
            sym = e["symbol"]
            if not e["entry_price"] or not e["price"] or e["entry_price"] >= e["price"]:
                continue  # already at the resume yield: a buy, not a put
            budget = (
                scale * per_high * wts.get(sym, 1.0)
                - (held.get(sym, 0.0) * (prices.get(sym) or 0.0))
                - mine.get(sym, 0.0)
            )
            try:
                exps = chain_mod.expirations(await source.expirations(sym), today)
                exp = core_puts.pick_expiration(exps)
                if exp is None:
                    notes.append(f"{sym}: no expiration 30 to 60 days out.")
                    continue
                d = date.fromisoformat(exp["date"])
                rows = chain_mod.chain_rows(
                    await source.option_chain(sym, d, d, strike_count=None) or {}
                )["rows"]
            except Exception as ex:  # one name's chain failing never hides the rest
                notes.append(f"{sym}: option chain unavailable ({type(ex).__name__}).")
                continue
            row = core_puts.pick_put(rows, e["entry_price"])
            if row is None:
                notes.append(f"{sym}: no put strike at or under {e['entry_price']:,.2f}.")
                continue
            n, why = core_puts.size(
                row["strike"],
                budget,
                total_left,
                cash["spendable"] - sum(p["notional"] for p in out),
            )
            if n < 1:
                notes.append(f"{sym}: {why}.")
                continue
            put = row["put"]
            mid = put.get("mark") if put.get("mark") is not None else None
            total_left -= n * row["strike"] * 100
            out.append(
                {
                    "symbol": sym,
                    "put_symbol": put["symbol"],
                    "strike": row["strike"],
                    "expiration": exp["date"],
                    "dte": exp["dte"],
                    "contracts": n,
                    "credit": mid,
                    "notional": n * row["strike"] * 100,
                    "reasons": [
                        f"strike {row['strike']:g} is at or under {e['entry_price']:,.2f}, "
                        f"where the yield reaches {bear['resume_yield']:.1%}; assignment "
                        "means the buy rule was met",
                        f"{bear['drawdown']:.0%} market fall: {scale:.0%} of a name's "
                        "budget is open",
                    ],
                }
            )
        return out, notes

    async def leaps_plan(account, result, alloc, cash, held, prices, snap):
        """LEAPS to reach the leverage target (accounts whose leverage target is above 1.0),
        and the LEAPS already held that are inside the roll floor."""
        a = alloc["allocation"]
        today = portfolios[account].clock().date()
        out, notes, rolls = [], [], []
        exposure = 0.0
        for u in snap.get("underlyings", []):
            for stg in u.get("strategies", []):
                for leg in stg.get("legs", []):
                    if (
                        leg.get("kind") == "OPTION"
                        and leg.get("put_call") == "C"
                        and leg.get("quantity", 0) > 0
                        and (leg.get("dte") or 0) >= 90
                    ):
                        exposure += (
                            (leg.get("delta") or 0.0)
                            * 100
                            * leg["quantity"]
                            * (u.get("price") or 0.0)
                        )
                        if core_leaps.needs_roll(leg["dte"]):
                            rolls.append(
                                f"{u['symbol']} {leg['strike']:g} call, {leg['dte']} days left: "
                                f"inside the {core_leaps.ROLL_FLOOR_DTE}-day roll floor. Roll it "
                                "from the Positions page; a roll opens a position."
                            )
        if not (a.get("financing_by") == "LEAPS" and a.get("financing", 0) > 0):
            return out, notes, rolls
        need = core_leaps.exposure_needed(a["financing"], exposure)
        premium_left = core_leaps.PREMIUM_SHARE * (a["sleeves"]["core_equity"]) - 0.0
        cash_left = cash["spendable"]
        treasury = (
            (await store.get_setting(buffett_mod.SCORES_KEY) or {}).get("treasury") or {}
        ).get("yield")
        names = [x for x in result["ranked"] if x["symbol"] in held or x.get("candidate")]
        for x in names[:8]:
            if need <= 0:
                break
            sym, price = x["symbol"], x.get("price")
            if not price:
                continue
            try:
                exps = chain_mod.expirations(await source.expirations(sym), today)
                exp = core_leaps.pick_expiration(exps)
                if exp is None:
                    notes.append(f"{sym}: no expiration 12 to 24 months out.")
                    continue
                d = date.fromisoformat(exp["date"])
                raw = await source.option_chain(sym, d, d, strike_count=None) or {}
                rows = chain_mod.chain_rows(raw)["rows"]
            except Exception as ex:
                notes.append(f"{sym}: option chain unavailable ({type(ex).__name__}).")
                continue
            row = core_leaps.pick_call(rows)
            if row is None:
                notes.append(f"{sym}: no call with delta 0.80 or more.")
                continue
            c = row["call"]
            try:
                fund = ((await source.quotes([sym])).get(sym) or {}).get("fundamental") or {}
                div_yield = float(fund.get("divYield") or 0.0) / 100
            except Exception:
                div_yield = 0.0
            rate = core_leaps.financing_rate(price, row["strike"], c["mark"], exp["dte"], div_yield)
            if rate is not None and rate >= core_leaps.EQUITY_RETURN:
                notes.append(
                    f"{sym}: the call's implied financing rate {rate:.1%} is at or over "
                    f"{core_leaps.EQUITY_RETURN:.0%}, what stocks are assumed to return: no "
                    "gain from borrowing this way."
                )
                continue
            n, why = core_leaps.size(need, price, c["delta"], c["mark"], premium_left, cash_left)
            if n < 1:
                notes.append(f"{sym}: {why}.")
                continue
            cost = n * c["mark"] * 100
            exp_added = n * c["delta"] * 100 * price
            need -= exp_added
            premium_left -= cost
            cash_left -= cost
            out.append(
                {
                    "symbol": sym,
                    "call_symbol": c["symbol"],
                    "strike": row["strike"],
                    "expiration": exp["date"],
                    "dte": exp["dte"],
                    "contracts": n,
                    "debit": c["mark"],
                    "cost": round(cost, 2),
                    "delta": c["delta"],
                    "exposure": round(exp_added, 2),
                    "financing_rate": None if rate is None else round(rate, 4),
                    "reasons": [
                        f"delta {c['delta']:.2f} call adds {exp_added:,.0f} of stock exposure for "
                        f"{cost:,.0f} of cash toward the {a['leverage']:.2f}x leverage target",
                        *(
                            []
                            if rate is None
                            else [
                                f"implied financing {rate:.1%} a year, dividends forgone included"
                                + (
                                    f" ({(rate - treasury) * 100:+.1f} points against the "
                                    f"{treasury:.1%} Treasury)"
                                    if treasury
                                    else ""
                                )
                                + (
                                    ": dear"
                                    if treasury and rate - treasury > core_leaps.WARN_OVER_TREASURY
                                    else ""
                                )
                            ]
                        ),
                    ],
                }
            )
        return out, notes, rolls

    async def proposals_for(account: str) -> dict:
        snap = portfolios[account].snapshot or {}
        saved = await store.get_setting(buffett_mod.SCORES_KEY) or {}
        alloc = await core_allocation(account)
        prices, held, covered, _ = await stock_held(account)
        result = saved.get("result")
        treasury = (saved.get("treasury") or {}).get("yield")  # saved as {"date", "yield"}
        fallback = None
        st = alloc["settings"]
        if st["index_fallback"] and not st["index_enabled"] and result:
            # A small account that cannot fund 10 names in the bands uses the fund instead.
            hi = (alloc["allocation"].get("per_name") or {}).get("high") or 0.0
            fundable = [x for x in result["ranked"] if x.get("price") and x["price"] <= hi]
            if len(fundable) < 10:
                fallback = (
                    f"Only {len(fundable)} ranked stocks cost less than the top of a name's band "
                    f"({hi:,.0f}), fewer than 10: the index fund is used instead."
                )
                alloc = await core_allocation(account, 1.0)
        bear = await bear_for(alloc["settings"], treasury)
        fund = alloc["settings"]["index_symbol"]
        fund_price = prices.get(fund)
        if fund_price is None and alloc["allocation"].get("index", {}).get("on"):
            q = await source.quotes([fund])
            fund_price = (((q.get(fund) or {}).get("quote")) or {}).get("lastPrice")
        view = buffett_mod.holdings_view(
            dict(held),
            held,
            prices,
            result,
            alloc["allocation"],
            alloc["settings"],
            covered,
        )
        puts = sum(
            cash_mod.put_cost(x)
            for u in snap.get("underlyings", [])
            for x in u.get("strategies", [])
            # Only puts nothing protects would be assigned for cash: a spread's long put
            # limits what it can cost, and the app's options rules close those first.
            if not any(
                leg.get("kind") == "OPTION" and leg.get("put_call") == "P" and leg["quantity"] > 0
                for leg in x.get("legs", [])
            )
        )
        # Reserve held in the fund (SGOV) is already set aside; cash covers only what is short.
        reserve = (alloc["allocation"].get("sleeves") or {}).get("reserve_short") or 0.0
        cash = core_manage.spendable_cash(snap.get("account"), reserve, puts)
        out = core_manage.propose(
            view["holdings"],
            result,
            alloc["allocation"],
            cash,
            treasury,
            alloc["settings"],
            fund_price,
            bear,
        )
        if fallback:
            out["notes"].insert(0, fallback)
        entry = []
        if bear["active"] and bear.get("resume_yield") and result:
            for x in result["ranked"]:
                if x.get("top_quality"):
                    y = (x.get("gate") or {}).get("fcf_yield")
                    entry.append(
                        {
                            "symbol": x["symbol"],
                            "price": x.get("price"),
                            "fcf_yield": y,
                            "entry_price": core_bear.entry_price(
                                x.get("price"), y, bear["resume_yield"]
                            ),
                        }
                    )
        puts, put_notes = [], []
        if bear["active"] and result and alloc["allocation"].get("per_name"):
            puts, put_notes = await bear_puts(
                account, result, alloc, bear, cash, entry, held, prices, snap
            )
        leaps, leaps_notes, leaps_rolls = [], [], []
        if result and not bear["active"]:
            leaps, leaps_notes, leaps_rolls = await leaps_plan(
                account, result, alloc, cash, held, prices, snap
            )
        derisk = core_derisk.plan(
            alloc["allocation"].get("stress") or {},
            alloc["settings"]["pm_warning_buffer"],
            snap,
            view["holdings"],
            result,
            (await boxes_for(account))["rolls"],
        )
        if derisk:
            # Step 1: nothing that opens risk is proposed while the floor is close.
            out["buys"], puts, leaps = [], [], []
            out["notes"].insert(0, "Stress equity is close to the portfolio margin floor.")
        return {
            "account": account,
            "ranked_at": saved.get("at"),
            "bear": bear,
            "derisk": derisk,
            "leaps": leaps,
            "leaps_notes": leaps_notes + leaps_rolls,
            "puts": puts,
            "put_notes": put_notes,
            "entry_prices": entry,
            "level": alloc["settings"]["core_level"],
            "rebalance_days": alloc["settings"]["rebalance_days"],
            **out,
        }

    async def boxes_for(account: str) -> dict:
        """Short SPX boxes: what is held with its roll plan, and a proposal for a new one when
        the allocator wants box financing. Portfolio margin only, and only once the requirement
        has been measured (CORE-PLAN phase 0)."""
        pf = portfolios[account]
        snap = pf.snapshot or {}
        acct = snap.get("account") or {}
        alloc = await core_allocation(account)
        st, a = alloc["settings"], alloc["allocation"]
        today = pf.clock().date()
        held = core_box.held_boxes(snap, today)
        out: dict = {
            "account": account,
            "margin_type": alloc["margin_type"],
            "enabled": False,
            "why_off": [],
            "held": held,
            "rolls": [],
            "proposal": None,
            "notes": [],
        }
        if alloc["margin_type"] != "pm":
            out["why_off"].append("Box spreads are for portfolio margin accounts only.")
        if not st["box_enabled"]:
            out["why_off"].append("Switched off (Settings, Core Stocks).")
        if st["box_requirement"] is None:
            out["why_off"].append(
                "The buying power a box takes has not been measured (CORE-PLAN phase 0): place a "
                "1-lot narrow box in thinkorswim, read the requirement, and enter it in Settings."
            )
        _, _, _, reserve_shares = await stock_held(account)
        prices = (await stock_held(account))[0]
        reserve_value = (prices.get(st["reserve_symbol"]) or 0.0) * reserve_shares
        cash = cash_mod.free_cash(acct) if acct else 0.0
        restricted = (acct.get("net_liq") or 0.0) < core_box.PM_MINIMUM
        out["rolls"] = core_box.roll_plan(
            held, reserve_value, cash, acct.get("net_liq") or 0.0, restricted
        )
        if out["why_off"]:
            return out
        out["enabled"] = True
        saved = await store.get_setting(buffett_mod.SCORES_KEY) or {}
        treasury = (saved.get("treasury") or {}).get("yield")
        if treasury is None:
            out["notes"].append("Run the ranking once so the Treasury yield is known.")
            return out
        want = a.get("financing") or 0.0
        have = sum(abs(b["credit"]) for b in held)
        if want <= have or restricted:
            out["notes"].append(
                "Box financing is in place." if not restricted else "Net liq is under the minimum."
            )
            return out
        try:
            exps = chain_mod.expirations(await source.expirations("$SPX"), today)
            exp = core_box.pick_expiration(exps, [b["expiration"] for b in held])
            if exp is None:
                out["notes"].append("No SPX expiration 270 to 400 days out.")
                return out
            d = date.fromisoformat(exp["date"])
            raw = await source.option_chain("$SPX", d, d, strike_count=None) or {}
            chain = chain_mod.chain_rows(raw)
            ks = core_box.pick_strikes(
                chain["rows"], chain["underlying_price"] or 0, st["box_width"]
            )
            priced = ks and core_box.price_box(chain["rows"], *ks)
        except Exception as ex:
            out["notes"].append(f"SPX option chain unavailable ({type(ex).__name__}).")
            return out
        if not priced:
            out["notes"].append("No box on listed strikes with quotes in that expiration.")
            return out
        face = st["box_width"] * 100.0
        credit = (priced["credit_natural"] or priced["credit_mid"]) * 100.0
        r = core_box.rate(credit, face, exp["dte"])
        n = core_box.size(want, credit, face, have)
        cap = treasury + st["box_max_spread"]
        mats = core_box.maturities(held)
        reasons = []
        if r is None:
            reasons.append("The price implies no positive rate.")
        elif r > cap:
            reasons.append(
                f"The box costs {r:.2%} a year, over the cap of {cap:.2%} "
                f"(Treasury {treasury:.2%} plus {st['box_max_spread']:.2%})."
            )
        if n < 1:
            reasons.append("The financing wanted is under one box.")
        elif not core_box.ladder_ok(mats, exp["date"], n * face):
            reasons.append("That would put over a third of the box debt in one maturity.")
        out["proposal"] = {
            **priced,
            "expiration": exp["date"],
            "dte": exp["dte"],
            "contracts": n,
            "credit": round(credit * n, 2),
            "credit_each": round(credit, 2),
            "face": round(face * n, 2),
            "rate": r,
            "limit_credit": priced["credit_natural"] or priced["credit_mid"],
            "blocked": reasons,
        }
        return out

    @router.get("/api/core-stocks/boxes", dependencies=[Depends(require_login)])
    async def api_core_boxes(account: str = "sim"):
        known(account)
        return await boxes_for(account)

    @router.get("/api/core-stocks/proposals", dependencies=[Depends(require_login)])
    async def api_core_proposals(account: str = "sim"):
        known(account)
        return await proposals_for(account)

    async def schedule_accounts() -> list[tuple[str, dict]]:
        return [(k, (await core_allocation(k))["settings"]) for k in portfolios]

    async def schedule_summary(account: str) -> str | None:
        p = await proposals_for(account)
        n = (len(p["buys"]), len(p["sells"]), len(p["trims"]))
        bear = " Bear protocol: buying paused." if p["bear"]["active"] else ""
        if not any(n) and not bear:
            return None
        return f"{account}: {n[0]} to buy, {n[1]} to sell, {n[2]} to trim.{bear}"

    @router.post("/api/core-stocks/cik", dependencies=[Depends(require_login)])
    async def api_core_stocks_cik(body: CikIn):
        await fundamentals.set_cik(body.symbol, body.cik, body.earlier)
        return await ranker.view()

    ranker.core_allocation = core_allocation
    ranker.schedule = core_bear.CoreSchedule(
        store, ranker, schedule_accounts, schedule_summary, notifier
    )
    return router, ranker
