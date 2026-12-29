"""The core stock lens's HTTP routes, kept out of main.py: the Buffett screen and ranking, the
Core Universe, and the capital allocator's per-account settings."""

from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import allocator as alloc_mod
from . import buffett as buffett_mod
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


def build(store, portfolios: dict, source, earnings, require_login: Callable, known: Callable):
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

    async def core_allocation(account: str) -> dict:
        """The sleeves and Core's targets for an account, and its settings."""
        pf = portfolios[account]
        snap = pf.snapshot or {}
        acct = snap.get("account") or {}
        margin = acct.get("margin_type") or "reg_t"
        saved = (await store.get_setting(alloc_mod.KEY) or {}).get(account)
        st = alloc_mod.merged(saved, margin)
        prices = {u["symbol"]: u.get("price") for u in snap.get("underlyings", [])}
        held = sum(
            (prices.get(sym) or 0.0) * n for sym, n in (getattr(pf, "core", {}) or {}).items()
        )
        out = alloc_mod.allocate(
            acct.get("net_liq"),
            alloc_mod.options_bp(snap),
            (snap.get("market") or {}).get("vix"),
            st,
            margin,
            held,
        )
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

    @router.get("/api/core-stocks/candidates", dependencies=[Depends(require_login)])
    async def api_core_candidates(account: str = "sim"):
        known(account)
        saved = await store.get_setting(buffett_mod.SCORES_KEY) or {}
        alloc = await core_allocation(account)
        held = dict(getattr(portfolios[account], "core", {}) or {})
        return {
            "account": account,
            "ranked_at": saved.get("at"),
            "treasury": saved.get("treasury"),
            "buy_room": alloc["allocation"].get("buy_room"),
            "per_name": alloc["allocation"].get("per_name"),
            "allocation_ok": alloc["allocation"].get("ok"),
            **buffett_mod.candidates_view(saved.get("result"), alloc["allocation"], held),
        }

    @router.get("/api/core-stocks/holdings", dependencies=[Depends(require_login)])
    async def api_core_holdings(account: str = "sim"):
        known(account)
        pf = portfolios[account]
        snap = pf.snapshot or {}
        saved = await store.get_setting(buffett_mod.SCORES_KEY) or {}
        alloc = await core_allocation(account)
        prices, held, covered = {}, {}, {}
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

    @router.post("/api/core-stocks/cik", dependencies=[Depends(require_login)])
    async def api_core_stocks_cik(body: CikIn):
        await fundamentals.set_cik(body.symbol, body.cik, body.earlier)
        return await ranker.view()

    return router, ranker
