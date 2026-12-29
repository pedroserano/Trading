"""Keeps a live picture of the selected account and pushes it to browsers.

Positions and balances are refreshed every `positions_interval_s`; quotes and greeks for
every held contract, the underlyings, SPY and VIX every `quote_interval_s` while the market
is open, and once a minute when it is closed. Everything is one REST call per refresh, well
inside Schwab's limits.
"""

import asyncio
import json
import logging
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import analytics, dividends, targets
from . import cash as cash_mod
from . import chains as chains_mod
from . import core as core_mod
from . import ivref as ivref_mod
from .datasource import VIX, DataSource
from .options import Leg, leg_from_schwab_position
from .preferences import MARGIN_SCALE
from .schwab_service import SchwabAuthError, SchwabError, SchwabNotConnected
from .strategies import (
    Rules,
    Strategy,
    cover_calls,
    evaluate,
    group,
    group_all,
    name_of,
    nonstandard_strategy,
)

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
BENCH = "SPY"
MIN_IVR_DAYS = 20


class NeedsSetup(Exception):
    def __init__(self, what: str, message: str):
        super().__init__(message)
        self.what = what


def market_session(now: datetime, open_today: bool | None) -> str:
    """'open', 'closed'. Uses the exchange calendar answer when known."""
    et = now.astimezone(ET)
    if open_today is False or et.weekday() >= 5:
        return "closed"
    minutes = et.hour * 60 + et.minute
    return "open" if 9 * 60 + 30 <= minutes < 16 * 60 + 15 else "closed"


class PortfolioService:
    def __init__(
        self,
        source: DataSource,
        store,
        settings,
        connection: Callable[[], dict],
        account_resolver: Callable,
        mode: str,
        rules: Rules | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(ET),
        preferences=None,
        notifier=None,
        include_watchlist: bool = True,
        extra_symbols=None,
        after_quotes=None,
        trade_info=None,
        chain_holdings=None,
        chain_list=None,
        account: str = "",
        name=None,
    ):
        # Which account, for notification keys and titles (empty: the first Schwab account
        # or the simulated one, whose keys predate several accounts).
        self.account = account
        self.core: dict[str, int] = {}  # core symbols (the Core Stocks)
        self.name = name
        self.source = source
        self.store = store
        self.settings = settings
        self.connection = connection
        self.resolve_account = account_resolver
        self.mode = mode
        self.rules = rules or Rules()
        self._balances_logged = False
        self.clock = clock
        self.earnings = None  # symbol -> next earnings report, set by the app
        self.ivref = None  # symbol -> DoltHub's IV rank, until our own history spans a year
        self.preferences = preferences
        self.notifier = notifier
        self.include_watchlist = include_watchlist
        # Hooks used by the simulated account.
        self.extra_symbols = extra_symbols  # async () -> set of symbols to quote
        self.after_quotes = after_quotes  # async (quotes) -> number of fills
        self.trade_info = trade_info  # () -> {trade_id: {strategy, net, rolls}}
        # () -> {chain_id: {symbol: quantity}}, for accounts whose legs carry no trade id.
        self.chain_holdings = chain_holdings
        # () -> every trade chain (open and closed): covered calls adjust the shares' basis.
        self.chain_list = chain_list
        self._covered_memo: tuple[object, dict] = (None, {})
        self.stream = None  # StreamService, attached when streaming is available
        self.watchlist: list[str] = []
        self._symbols: set[str] = set()
        self._full_poll_at = 0.0
        self._extras: dict = {}
        self._dirty = False
        self._subscribers: set[asyncio.Queue] = set()
        # The snapshot as sent to browsers, made once however many are connected.
        self._text: tuple[dict, str] | None = None
        self._wake = asyncio.Event()

        self.account_raw: dict | None = None
        self.legs: list[Leg] = []
        self.quotes: dict = {}
        self.quotes_at: float | None = None
        self.positions_at: float | None = None
        self.error: str | None = None
        self.needs: dict | None = None
        self.open_today: tuple[date, bool | None] | None = None
        self.vix_history: tuple[date, list[float]] | None = None
        self.snapshot: dict = {}

    # Subscribers -----------------------------------------------------------------------

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=2)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def snapshot_text(self) -> str:
        """The current snapshot as JSON, serialised once per snapshot."""
        snap = self.snapshot
        if self._text is None or self._text[0] is not snap:
            self._text = (snap, json.dumps(snap, default=str))
        return self._text[1]

    def _publish(self) -> None:
        if not self._subscribers:
            return
        text = self.snapshot_text()
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(text)

    def wanted_symbols(self) -> set[str]:
        """Everything that needs live quotes; used by the streamer."""
        return set(self._symbols)

    def on_stream_quotes(self, batch: dict[str, dict]) -> None:
        for sym, fields in batch.items():
            entry = self.quotes.setdefault(sym, {})
            entry.setdefault("quote", {}).update(fields)
        self.quotes_at = time.time()
        self._dirty = True

    async def publisher(self) -> None:
        """Pushes streamed updates to browsers at most once a second."""
        while True:
            await asyncio.sleep(1)
            if self._dirty and self.snapshot:
                self._dirty = False
                try:
                    self._build_and_publish(self._extras)
                except Exception:
                    log.exception("Publishing a streamed update failed")

    def streaming(self) -> bool:
        return self.stream is not None and self.stream.status == "live"

    def refresh_soon(self) -> None:
        """Forces a positions refresh on the next loop, e.g. after an account change."""
        self.positions_at = None
        self._wake.set()

    # Loop ----------------------------------------------------------------------------

    async def run(self) -> None:
        while True:
            # Cleared before the tick, so a refresh requested during it is not lost.
            self._wake.clear()
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Portfolio refresh failed unexpectedly")
                self.error = "Internal error while refreshing; see the app log."
                try:
                    self._build_and_publish()
                except Exception:
                    log.exception("Publishing after a failed refresh also failed")
            interval = (
                self.settings.quote_interval_s
                if self._session() == "open"
                else max(60.0, self.settings.quote_interval_s)
            )
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=interval)
            except TimeoutError:
                pass

    @property
    def key(self) -> str:
        """This account's key in the account picker: "live", "sim" or another account's."""
        return self.account or ("sim" if self.mode == "sim" else "live")

    def _session(self) -> str:
        open_today = None
        if self.open_today and self.open_today[0] == self.clock().date():
            open_today = self.open_today[1]
        return market_session(self.clock(), open_today)

    async def tick(self) -> None:
        self.needs = None
        # Core stock for this account: left out of the portfolio's delta.
        self.core = await core_mod.auto(self.store, self.key)
        if self.preferences is not None:
            self.rules = await self.preferences.rules()
            if self.include_watchlist:
                self.watchlist = await self.preferences.watchlist()
        try:
            account_hash = await self.resolve_account()
            today = self.clock().date()
            if not self.open_today or self.open_today[0] != today:
                try:
                    self.open_today = (today, await self.source.market_open(today))
                except SchwabError:
                    self.open_today = (today, None)
            due = self.positions_at is None or (
                time.time() - self.positions_at >= self.settings.positions_interval_s
            )
            if due:
                self.account_raw = await self.source.account(account_hash)
                acct = (self.account_raw or {}).get("securitiesAccount", {})
                self.legs = []
                for p in acct.get("positions", []):
                    leg = leg_from_schwab_position(p)
                    if leg is None:
                        continue
                    if p.get("tradeId") is not None:
                        leg.extra["trade_id"] = p["tradeId"]
                    self.legs.append(leg)
                self.positions_at = time.time()
            symbols = (
                {leg.symbol for leg in self.legs}
                | {leg.underlying for leg in self.legs}
                | {BENCH, VIX}
                | set(self.watchlist)
            )
            if self.extra_symbols is not None:
                symbols |= await self.extra_symbols()
            self._symbols = symbols
            now = time.time()
            full = not self.streaming() or now - self._full_poll_at >= 60
            if full:
                poll = sorted(symbols)
            else:
                # Streamed symbols are fresh already; poll only the rest (e.g. VIX).
                poll = sorted(s for s in symbols if not self.stream.fresh(s, now))
            if poll:
                fetched = await self.source.quotes(poll)
                if full:
                    self.quotes = {k: v for k, v in self.quotes.items() if k in symbols}
                    self._full_poll_at = now
                for sym, q in fetched.items():
                    entry = self.quotes.setdefault(sym, {})
                    entry.update({k: v for k, v in q.items() if k != "quote"})
                    entry.setdefault("quote", {}).update(q.get("quote", {}))
            self.quotes_at = time.time()
            if self.after_quotes is not None and await self.after_quotes(self.quotes):
                # Something filled or settled: reload positions on the next pass.
                self.positions_at = None
                self._wake.set()
            await self._refresh_vix_history(today)
            self.error = None
        except NeedsSetup as e:
            self.needs = {"what": e.what, "message": str(e)}
        except SchwabNotConnected:
            self.needs = {"what": "connect", "message": "Schwab is not connected."}
        except SchwabAuthError as e:
            self.needs = {"what": "connect", "message": str(e)}
        except SchwabError as e:
            self.error = str(e)
        await self._build_and_publish_async()

    async def _refresh_vix_history(self, today: date) -> None:
        if self.vix_history and self.vix_history[0] == today:
            return
        try:
            closes = await self.source.daily_closes(VIX, 370)
            self.vix_history = (today, [c for _, c in closes])
        except SchwabError as e:
            log.warning("VIX history unavailable: %s", e)
            self.vix_history = (today, [])

    # Snapshot ------------------------------------------------------------------------

    def _quote(self, symbol: str) -> dict:
        return (self.quotes.get(symbol) or {}).get("quote", {})

    def _price(self, symbol: str) -> float | None:
        q = self._quote(symbol)
        for k in ("mark", "lastPrice", "closePrice"):
            if q.get(k):
                return float(q[k])
        return None

    def _apply_quotes(self) -> None:
        for leg in self.legs:
            q = self._quote(leg.symbol)
            if not q:
                continue
            close = _num(q.get("closePrice"))
            if close:
                leg.extra["close"] = close
            if leg.is_option:
                leg.mark = _num(q.get("mark"), leg.mark)
                leg.delta = _num(q.get("delta"))
                leg.gamma = _num(q.get("gamma"))
                leg.theta = _num(q.get("theta"))
                leg.vega = _num(q.get("vega"))
                leg.iv = _num(q.get("volatility"))
                bid, ask = _num(q.get("bidPrice")), _num(q.get("askPrice"))
                if bid is not None and ask is not None and ask >= bid:
                    leg.extra["spread"] = ask - bid
            else:
                leg.mark = self._price(leg.symbol) or leg.mark

    def _adjust_basis(self, underlying: str, strategies: list[dict]) -> None:
        """Shares' cost basis adjusted by the covered calls written against them (covered
        puts for short shares) since the oldest shares still held were bought."""
        if not self.chain_list or not self.trade_info:
            return
        shares = [
            s for s in strategies if s["legs"] and all(x["kind"] == "EQUITY" for x in s["legs"])
        ]
        if not shares:
            return
        chains = self.chain_list() or []
        # Chains change only when they sync (a new list); the snapshot is rebuilt every
        # second. Holding the list itself means a new one is never mistaken for it.
        if self._covered_memo[0] is not chains:
            self._covered_memo = (chains, {})
        memo = self._covered_memo[1]
        info = self.trade_info()
        for side in ("long", "short"):
            sts = [s for s in shares if (s["legs"][0]["quantity"] > 0) == (side == "long")]
            ids = tuple(sorted(str(s["trade_id"]) for s in sts if s["trade_id"] is not None))
            untraced = any(s["trade_id"] is None for s in sts)
            k = (underlying, side, ids, untraced)
            if k not in memo:
                # When the shares came in (bought, or assigned into a put's chain); the
                # trades' own open dates if their chains are not in the list. Shares no
                # trade accounts for were held before what the history shows: from its start.
                since = chains_mod.shares_arrived(chains, ids, side)
                if untraced:
                    starts = [
                        c.get("opened_at") or 0 for c in chains if c.get("underlying") == underlying
                    ]
                    if starts:
                        since = min([*starts, *([since] if since is not None else [])])
                if since is None:
                    opened = [(info.get(s["trade_id"]) or {}).get("opened_at") for s in sts]
                    opened = [t for t in opened if t]
                    since = min(opened) if opened else None
                memo[k] = (
                    None
                    if since is None
                    else {
                        **chains_mod.covered_premium(chains, underlying, side, since, ids),
                        "since": since,
                    }
                )
            if memo[k] is None:
                continue
            cov = memo[k]
            if not cov["chains"]:
                continue
            q = sum(x["quantity"] for s in sts for x in s["legs"])
            cost = sum(x["quantity"] * x["avg_price"] for s in sts for x in s["legs"])
            if not q:
                continue
            per = cov["premium"] / abs(q)
            avg = cost / q
            # Long shares: premium taken in lowers what they cost. Short shares: it raises
            # what they were effectively sold at.
            adjusted = avg - per if side == "long" else avg + per
            for s in sts:
                s["numbers"]["adjusted_basis"] = round(adjusted, 4)
                s["numbers"]["covered_premium"] = cov["premium"]
                s["numbers"]["covered_count"] = len(cov["chains"])
                s["numbers"]["covered_since"] = cov["since"]

    async def _build_and_publish_async(self) -> None:
        # IV rank for non-index underlyings and betas come from the store.
        extras = {}
        unders = sorted({leg.underlying for leg in self.legs} | {BENCH})
        since = self.clock().date() - timedelta(days=366)
        for u in unders:
            b = await self.store.get_beta(u)
            dated = await self.store.iv_history(u, since)
            extras[u] = {
                "beta": 1.0 if u == BENCH else (b[0] if b else None),
                "iv_hist": [v for _, v in dated],
                "iv_since": dated[0][0] if dated else None,
            }
        self._extras = extras
        self._build_and_publish(extras)
        await self._notify_flags()
        await self._band_notices()

    async def _notify_flags(self) -> None:
        """One push notification per flag per strategy, the first time it appears."""
        if self.mode != "live" or not self.rules.notify_flags:
            return
        if self.notifier is None or not self.notifier.enabled:
            return
        for u in self.snapshot.get("underlyings", []):
            for st in u["strategies"]:
                n = st["numbers"]
                strikes = "/".join(
                    f"{x['strike']:g}{x['put_call']}" for x in st["legs"] if x["strike"]
                )
                ident = f"{u['symbol']}|{st['name']}|{n['expiration']}|{strikes}"
                for f in st["flags"]:
                    if f["kind"] == "data":
                        continue
                    scope = f"{self.account}:" if self.account else ""
                    if not await self.store.mark_notified(f"flag:{scope}{ident}:{f['kind']}"):
                        continue
                    title = f"{u['symbol']} {st['name']} {n['expiration'] or ''}".strip()
                    try:
                        await self.notifier.send(
                            title, f"{f['detail']}. {strikes}", self.settings.app_url
                        )
                    except Exception as e:
                        log.warning("Flag notification failed: %s", e)

    async def _band_notices(self) -> None:
        """A notification when delta or theta is outside its portfolio band, at most once a day
        for each band and side. The correction is left to you and the scanner's lean."""
        if not self.rules.notify_flags or self.notifier is None or not self.notifier.enabled:
            return
        if self._session() != "open":
            return
        bands = self.snapshot.get("bands") or {}
        today = self.clock().date().isoformat()
        scope = f":{self.account}" if self.account else ""
        for key, what, fmt in (("delta", "Beta-weighted delta", "+.1%"), ("theta", "Theta", ".2%")):
            b = bands.get(key) or {}
            if b.get("state") not in ("below", "above"):
                continue
            marker = f"band:{self.mode}{scope}:{key}:{b['state']}:{today}"
            if not await self.store.mark_notified(marker):
                continue
            hint = ""
            if key == "delta":
                hint = " The scanner leans new trades " + (
                    "bullish (puts closer)." if b["state"] == "below" else "bearish (calls closer)."
                )
            elif b["state"] == "above":
                hint = " The scanner opens no new trades until it is back inside."
            try:
                await self.notifier.send(
                    f"{what} {b['state']} its band",
                    f"{what} is {b['value']:{fmt}} of net liq, outside "
                    f"{b['min']:{fmt}} to {b['max']:{fmt}}.{hint}",
                    self.settings.app_url,
                )
            except Exception as e:
                log.warning("Band notification failed: %s", e)

    def _tagged_legs(self) -> list[Leg]:
        """Legs labelled with the chain they belong to.

        Simulated legs arrive labelled. Schwab legs are split across chains by the chains'
        holdings; anything the chains do not account for stays unlabelled.
        """
        holdings = self.chain_holdings() if self.chain_holdings else {}
        out = []
        for leg in self.legs:
            if leg.extra.get("trade_id") is not None or not holdings:
                out.append(leg)
                continue
            left = leg.quantity
            for cid, held in holdings.items():
                q = held.get(leg.symbol, 0.0)
                if q * left <= 0:
                    continue
                take = q if abs(q) <= abs(left) else left
                part = leg.with_quantity(take)
                part.extra["trade_id"] = cid
                out.append(part)
                left -= take
            if abs(left) > 1e-9:
                out.append(leg.with_quantity(left))
        return out

    def strategies_for(self, underlying: str) -> list[Strategy]:
        """The strategies held on one underlying, grouped as on the Positions page."""
        groups = self._group_by_trade() if self.trade_info else group_all(self.legs)
        return groups.get(underlying, [])

    def _group_by_trade(self) -> dict:
        """Positions grouped exactly, by the trade chain each leg belongs to.

        Legs that belong to no known chain are grouped by their shape instead.
        """
        info = self.trade_info()
        by_trade: dict = {}
        loose: list[Leg] = []
        for leg in self._tagged_legs():
            tid = leg.extra.get("trade_id")
            if tid is None:
                loose.append(leg)
            else:
                by_trade.setdefault(tid, []).append(leg)
        out: dict[str, list[Strategy]] = {}
        for tid, legs in by_trade.items():
            # A non-standard option stands alone, outside its trade: closing only.
            for x in legs:
                if x.extra.get("nonstandard"):
                    out.setdefault(x.underlying, []).append(nonstandard_strategy(x))
            legs = [x for x in legs if not x.extra.get("nonstandard")]
            if not legs:
                continue
            guess = group(legs)
            t = info.get(tid, {})
            name = name_of(guess) or t.get("strategy", "Custom")
            defined = all(g.defined_risk for g in guess)
            st = Strategy(
                name,
                legs[0].underlying,
                [x.with_quantity(x.quantity) for x in legs],
                defined,
                open_override=t.get("net"),
                meta={"trade_id": tid, "rolls": t.get("rolls", 0), "since": t.get("since")},
            )
            out.setdefault(legs[0].underlying, []).append(st)
        for under, strategies in group_all(loose).items():
            out.setdefault(under, []).extend(strategies)
        for strategies in out.values():
            # A call sold in its own order against shares or a call ZEBRA held separately.
            cover_calls(strategies)
        return dict(sorted(out.items()))

    def _build_and_publish(self, extras: dict | None = None) -> None:
        extras = extras or {}
        self._apply_quotes()
        today = self.clock().date()
        conn = self.connection()
        snap: dict = {
            "generated_at": time.time(),
            "mode": self.mode,
            "connection": conn,
            "needs": self.needs,
            "error": self.error,
            "session": self._session(),
            "data": {
                "quotes_at": self.quotes_at,
                "positions_at": self.positions_at,
                "source": "stream" if self.streaming() else "poll",
                "stream_detail": None if self.stream is None else self.stream.detail,
            },
        }
        vix = self._price(VIX)
        spy = self._price(BENCH)
        vix_hist = self.vix_history[1] if self.vix_history else []
        spy_ivr = analytics.iv_rank(vix, vix_hist)
        if spy_ivr:
            spy_ivr["source"] = "VIX"
        snap["market"] = {
            "vix": vix,
            "spy": spy,
            "spy_change_pct": _num(self._quote(BENCH).get("netPercentChange")),
        }

        acct = (self.account_raw or {}).get("securitiesAccount")
        if acct:
            bal = acct.get("currentBalances", {})
            nl = _num(bal.get("liquidationValue"))
            maint = _num(bal.get("maintenanceRequirement"))
            snap["account"] = {
                "last4": str(acct.get("accountNumber", ""))[-4:],
                "type": acct.get("type"),
                "net_liq": nl,
                "cash": _num(bal.get("cashBalance")),
                # The sweep vehicle (a money fund or bank sweep), and any margin loan: with the
                # cash, all that counts when paying for shares (never buying power).
                "sweep": _num(bal.get("moneyMarketFund")),
                "margin_balance": _num(bal.get("marginBalance")),
                "buying_power": _num(bal.get("buyingPower")),
                "maintenance": maint,
                "bp_used_pct": (maint / nl) if (maint is not None and nl) else None,
                "bp_ceiling_pct": analytics.bp_ceiling(
                    vix, MARGIN_SCALE.get(self.rules.margin_type, 1.0)
                ),
                "margin_type": self.rules.margin_type,
            }
            snap["account"]["free_cash"] = cash_mod.free_cash(snap["account"])
            if not self._balances_logged:
                # Once, in full: to confirm which field carries this account's sweep.
                self._balances_logged = True
                log.info("Account balances (first read): %s", bal)
        else:
            snap["account"] = None

        groups = self._group_by_trade() if self.trade_info else group_all(self.legs)
        underlyings = []
        tot = {"pl": 0.0, "day_pl": 0.0, "theta": 0.0, "delta_bw": 0.0, "vega": 0.0, "gamma": 0.0}
        missing = {k: False for k in tot}
        for u, strategies in groups.items():
            price = self._price(u)
            q = self._quote(u)
            ex = extras.get(u, {})
            beta = ex.get("beta")
            if u == BENCH:
                ivr = spy_ivr
            else:
                hist = ex.get("iv_hist") or []
                ivr = analytics.iv_rank(hist[-1], hist) if hist else None
                if ivr:
                    ivr["source"] = "recorded"
                    if ivr["days"] < MIN_IVR_DAYS:
                        # A rank over a few days is noise; show only how much history exists.
                        ivr["rank"] = ivr["percentile"] = None
                ref = self.ivref(u) if self.ivref else None
                ivr = ivref_mod.choose(ivr, ex.get("iv_since"), ref, today)
            div = dividends.info(self.quotes.get(u), today, u)
            u_tot = {
                "pl": 0.0,
                "day_pl": 0.0,
                "delta": 0.0,
                "theta": 0.0,
                "vega": 0.0,
                "gamma": 0.0,
            }
            # Beta-weighted to SPY: each position's share of the header's β-Δ.
            bw = beta * price / spy if (beta is not None and price and spy) else None
            u_missing = {k: False for k in u_tot}
            out_strats = []
            for st in strategies:
                evaluate(st, today, price, self.rules)
                n = st.numbers
                for k, nk in (
                    ("pl", "pl"),
                    ("day_pl", "day_pl"),
                    ("delta", "delta"),
                    ("theta", "theta"),
                    ("vega", "vega"),
                    ("gamma", "gamma"),
                ):
                    if n[nk] is None and n.get("nonstandard") and k != "pl" and k != "day_pl":
                        continue  # not priced as 100 shares; left out of the totals
                    if n[nk] is None:
                        u_missing[k] = True
                    else:
                        u_tot[k] += n[nk]
                sj = _strategy_json(st, today)
                sj["numbers"]["delta_bw"] = (
                    None if bw is None or n["delta"] is None else round(n["delta"] * bw, 1)
                )
                risky = dividends.at_risk(sj["legs"], price, div, today)
                if risky:
                    sj["flags"] = [*sj["flags"], dividends.flag(risky, div)]
                risky_puts = dividends.put_at_risk(sj["legs"], price, today)
                if risky_puts:
                    sj["flags"] = [*sj["flags"], dividends.put_flag(risky_puts)]
                out_strats.append(sj)
            # Core shares, the calls on them and long LEAPS calls: left out of the delta.
            core = core_mod.excluded(strategies, self.core.get(u, 0), today)
            delta_bw = None
            if (
                not u_missing["delta"]
                and bw is not None
                and (core is None or core["delta"] is not None)
            ):
                delta_bw = (u_tot["delta"] - (core["delta"] if core else 0.0)) * bw
            for k, v in (
                ("pl", u_tot["pl"]),
                ("day_pl", u_tot["day_pl"]),
                ("theta", u_tot["theta"]),
                ("vega", u_tot["vega"]),
                ("gamma", u_tot["gamma"]),
                ("delta_bw", delta_bw),
            ):
                if v is None or (k != "delta_bw" and u_missing[k]):
                    missing[k] = True
                else:
                    tot[k] += v
            self._adjust_basis(u, out_strats)
            out_strats.sort(key=lambda s: (s["numbers"]["dte"] is None, s["numbers"]["dte"]))
            underlyings.append(
                {
                    "symbol": u,
                    "price": price,
                    "change_pct": _num(q.get("netPercentChange")),
                    # Today, in points: from the price and the last close, which the stream
                    # keeps current (it does not carry Schwab's netChange).
                    "change": (
                        round(price - close, 2)
                        if price is not None and (close := _num(q.get("closePrice")))
                        else _num(q.get("netChange"))
                    ),
                    "beta": None if beta is None else round(beta, 2),
                    "ivr": ivr,
                    "earnings": self.earnings(u) if self.earnings else None,
                    "dividend": div,
                    "pl": None if u_missing["pl"] else round(u_tot["pl"], 2),
                    "day_pl": None if u_missing["day_pl"] else round(u_tot["day_pl"], 2),
                    "delta": None if u_missing["delta"] else round(u_tot["delta"], 1),
                    "delta_bw": None if delta_bw is None else round(delta_bw, 1),
                    "core": core,
                    "theta": None if u_missing["theta"] else round(u_tot["theta"], 2),
                    "vega": None if u_missing["vega"] else round(u_tot["vega"], 1),
                    "gamma": None if u_missing["gamma"] else round(u_tot["gamma"], 2),
                    "strategies": out_strats,
                }
            )
        snap["underlyings"] = underlyings
        nl = (snap["account"] or {}).get("net_liq")
        snap["totals"] = {
            "pl": None if missing["pl"] else round(tot["pl"], 2),
            "day_pl": None if missing["day_pl"] else round(tot["day_pl"], 2),
            "theta": None if missing["theta"] else round(tot["theta"], 2),
            "theta_pct_nl": (tot["theta"] / nl) if (nl and not missing["theta"]) else None,
            "delta_bw": None if missing["delta_bw"] else round(tot["delta_bw"], 1),
            "vega": None if missing["vega"] else round(tot["vega"], 1),
            "gamma": None if missing["gamma"] else round(tot["gamma"], 2),
            "flags": sum(len(s["flags"]) for u in underlyings for s in u["strategies"]),
        }
        snap["ivr"] = {"SPY": spy_ivr}
        snap["bands"] = targets.bands(snap["totals"], snap["account"], spy, self.rules)
        self.snapshot = snap
        self._publish()


def _strategy_json(st, today: date) -> dict:
    return {
        "trade_id": st.meta.get("trade_id"),
        "rolls": st.meta.get("rolls", 0),
        # When the current position began (its last open or roll), epoch seconds.
        "since": st.meta.get("since"),
        "name": st.name,
        "defined_risk": st.defined_risk,
        "numbers": st.numbers,
        "flags": st.flags,
        "legs": [
            {
                "symbol": leg.symbol,
                "kind": leg.kind,
                "put_call": leg.put_call,
                "strike": leg.strike,
                "expiration": leg.expiration.isoformat() if leg.expiration else None,
                "dte": leg.dte(today),
                "quantity": leg.quantity,
                "avg_price": round(leg.avg_price, 4),
                "mark": None if leg.mark is None else round(leg.mark, 4),
                "delta": leg.delta,
                "theta": leg.theta,
                "iv": leg.iv,
            }
            for leg in st.legs
        ],
    }


def _num(v, default=None):
    try:
        if v is None:
            return default
        f = float(v)
        return default if f != f else f  # NaN
    except (TypeError, ValueError):
        return default
