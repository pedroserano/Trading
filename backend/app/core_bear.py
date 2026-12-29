"""The bear protocol and the quarterly schedule for the Core Stocks (CORE-PLAN section 6).

Bear: the S&P 500 (SPY) is down by the trigger (default 20%) from its high of the last two years.
While it is, Core Stocks buys no stock, except top-quality stocks whose free cash flow
yield has reached
the Treasury plus 4 points (the resume rule). Selling rules and trims go on as usual. The price
at which a stock would reach that yield is shown, as the strike a cash-secured put would target;
the app places no puts for it.

Schedule: with the account's Core level on Notify, the ranking is read again once a quarter and
a message lists what the plan would do. It places nothing.
"""

from __future__ import annotations

import asyncio
import logging
import time

log = logging.getLogger(__name__)

BEAR_DAYS = 800  # history read to find the high
STATE_KEY = "core_schedule"
CHECK_EVERY_S = 3600
RETRY_S = 6 * 3600  # a ranking that failed is tried again after this long


def drawdown(closes: list) -> dict | None:
    """{drawdown (0.25 = down 25%), high, last} from (date, close) pairs, or None."""
    vals = [c for _, c in closes if c]
    if len(vals) < 20:
        return None
    high, last = max(vals), vals[-1]
    return {"drawdown": round(1 - last / high, 4), "high": high, "last": last}


def bear_state(dd: dict | None, trigger: float, treasury: float | None, spread: float) -> dict:
    """The protocol's state for the proposals: active, how far down, and the yield that
    resumes buying (Treasury plus the spread)."""
    if dd is None:
        return {"active": False, "known": False, "trigger": trigger}
    return {
        "active": dd["drawdown"] >= trigger,
        "known": True,
        "drawdown": dd["drawdown"],
        "trigger": trigger,
        "resume_yield": None if treasury is None else treasury + spread,
    }


def entry_price(price: float | None, fcf_yield: float | None, need: float | None) -> float | None:
    """The price at which the stock's free cash flow yield reaches `need` (the target strike
    for a cash-secured put under the bear protocol)."""
    if not price or not fcf_yield or not need or need <= 0:
        return None
    return round(price * fcf_yield / need, 2)


class CoreSchedule:
    """Reads the ranking again once a quarter for accounts on Notify, and tells you what the
    plan would do. `summary(account)` returns that account's text, or None."""

    def __init__(self, store, ranker, accounts, summary, notifier, clock=time.time):
        self.store = store
        self.ranker = ranker
        self.accounts = accounts  # () -> list of (account key, settings dict)
        self.summary = summary
        self.notifier = notifier
        self.clock = clock

    async def check(self) -> str | None:
        """One pass: start a ranking when one is due, tell of a finished one. Returns what it
        did, for the tests."""
        on = [
            (k, s)
            for k, s in await self.accounts()
            if s.get("enabled") and s["core_level"] != "off"
        ]
        if not on or (self.ranker.task is not None and not self.ranker.task.done()):
            return None
        from .buffett import SCORES_KEY

        saved = await self.store.get_setting(SCORES_KEY) or {}
        state = await self.store.get_setting(STATE_KEY) or {}
        now = self.clock()
        every = min(s["rebalance_days"] for _, s in on) * 86400
        at = saved.get("at") or 0
        if at > state.get("notified_at", 0) and saved.get("result"):
            lines = []
            for key, _ in on:
                text = await self.summary(key)
                if text:
                    lines.append(text)
            state["notified_at"] = at
            await self.store.set_setting(STATE_KEY, state)
            if lines:
                await self.notifier.send("Core Stocks rebalance", "\n".join(lines))
                return "notified"
            return "nothing to do"
        if now - at >= every and now - state.get("attempt_at", 0) >= RETRY_S:
            state["attempt_at"] = now
            await self.store.set_setting(STATE_KEY, state)
            self.ranker.start()
            return "ranking started"
        return None

    async def run(self) -> None:
        while True:
            try:
                await self.check()
            except Exception:
                log.exception("Core schedule check failed")
            await asyncio.sleep(CHECK_EVERY_S)
