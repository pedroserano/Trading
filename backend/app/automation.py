"""Automanage: the management rules applied to positions on their own.

Each open trade can be switched to automanage. Each rule then acts at one of four levels:
off, notify, propose (a ready ticket waits for one tap) or auto (the app places the order).
Orders go through exactly the same ticket, guards and preview as manual ones; this module
only decides when to act and how far to chase the price.

Phase 4 runs it on the simulated account. See PLAN.md section 11.
"""

import asyncio
import copy
import logging
import math
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import reduce
from zoneinfo import ZoneInfo

from . import cash as cash_mod
from . import chain as chain_mod
from . import plain
from .strategies import (
    BOBS,
    BOXES,
    CALENDARS,
    COVERED_KINDS,
    FLIES,
    NO_TARGET,
    RATIOS,
    ZEBRAS,
    not_tasty,
    target_for,
)
from .targets import VIEWS

UNSET = object()

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
STATE_KEY = "automation"
SETTINGS_KEY = "automation_settings"
LEVELS = ("off", "propose", "auto")


def level_of(v) -> str | None:
    """A saved level as it is now: Notify (a message only) became Propose, which also sends
    the message and has the order ready. None: not a level."""
    v = "propose" if v == "notify" else v
    return v if v in LEVELS else None


RULES = {
    "profit": "Profit target",
    "quick": "Quick profit in low IV",
    "lowloss": "Loss in low IV",
    "dte": "Manage at DTE",
    "tested": "Tested short strike",
    "loss": "Loss at a multiple of credit",
    "expiry": "Expiration day, short in the money",
    "earnings": "Earnings ahead (single stocks)",
    "eplay": "Earnings play: close after the report",
    "dividend": "Ex-dividend, short call likely assigned",
}
# The account's one automation switch (the header, and Settings).
MODES = ("off", "propose", "auto")

# One-time changes to saved settings already made, by name (see merged_settings).
LOW_IV_LOSS_2 = "low_iv_loss_2"

DEFAULT_SETTINGS = {
    "upgrades": [],
    "levels": {
        "profit": "auto",
        "quick": "propose",
        "lowloss": "propose",
        "dte": "propose",
        "tested": "propose",
        "loss": "propose",
        "expiry": "propose",
        "earnings": "propose",
        "eplay": "propose",
        "dividend": "propose",
    },
    # The Schwab account's own levels: Auto is offered only with LIVE_AUTO=true in .env.
    "levels_live": {
        "profit": "propose",
        "quick": "propose",
        "lowloss": "propose",
        "dte": "propose",
        "tested": "propose",
        "loss": "propose",
        "expiry": "propose",
        "earnings": "propose",
        "eplay": "propose",
        "dividend": "propose",
    },
    # Every other Schwab account's own levels, by account key; missing: a Propose-capped copy
    # of levels_live (account_levels).
    "levels_by_account": {},
    "dte_defined_action": "close",  # or "roll"
    "roll_target_dte": 45,
    # tastytrade keeps rolling for a credit while premium is worth selling; IV rank decides.
    "min_roll_ivr": 25,
    # Low IV: IV rank at most low_ivr. There is little premium left to collapse, so a fast
    # gain is taken early: quick_pct_1 of max profit within quick_days_1 days of opening (or
    # the last roll), or quick_pct_2 within quick_days_2 (0%: that step off). Smaller wins
    # need smaller losses to keep the win rate needed the same: a loss of
    # low_iv_loss_multiple times the credit closes the trade. The default is the same 2x as
    # the loss rule: a tighter stop (1x) closes trades that often recover (The Unlucky
    # Investor's Guide: at least -200%; Klarman: a stop sells dips on the way down).
    "low_ivr": 20,
    "low_iv_loss_multiple": 2.0,
    "quick_days_1": 1,
    "quick_pct_1": 0.15,
    "quick_days_2": 7,
    "quick_pct_2": 0.30,
    "max_rolls": 0,  # 0: no limit
    "allow_inverted": False,  # rolling the untested side past the tested strike
    # A tested side, the tastytrade way: roll the untested side closer for a credit.
    "untested_target": "match",  # "match": the tested side's delta; "fixed": the tested delta
    "roll_ic_untested": True,  # iron condors roll their untested vertical, same width
    # ...only once the price reaches a short strike (tastylive rolls at the strike breach, not
    # at a delta; the loss is capped). Off: as soon as the side is tested (tested_delta).
    "ic_roll_at_strike": True,
    # A tested side must stay tested this long before its untested side is rolled, so a brief
    # spike does not move the safe side (ours, not a tastylive rule). 0: at once.
    "tested_confirm_min": 30,
    "max_untested_rolls": 2,  # per expiration; then the DTE rule takes over
    "roll_single_itm": False,
    # A single short option in the money rolls to: "same" strike, or "further" out of the
    # money, as far as the least roll credit allows (a put down and out, a call up and out).
    "single_roll_strike": "same",  # a lone short put or call in the money rolls out for a credit
    # An inverted strangle (the guts): buy the guts, sell the wings, in the same expiration.
    "guts_to_wings": True,
    "wings_delta": 0.16,
    "guts_extra_debit": 0.25,  # per unit, on top of the inversion width
    # A straddle, or a strangle whose strikes are close together, cannot roll its untested
    # side much closer; once a short is deeply tested it gets the same guts-to-wings repair.
    "guts_near": True,
    "guts_near_gap": 0.01,  # strangle strikes at most this share of the price apart
    "guts_near_delta": 0.70,  # a short this deep acts; below it the usual tested rules
    # Close single-stock trades this many sessions before the last one before the report
    # (0: on that last session itself).
    "earnings_close_sessions": 1,
    "min_roll_credit": 0.0,  # per unit; a roll for less is replaced by a close
    "step_cents": 1,
    "step_minutes": 3,
    "max_concession": 0.25,  # share of the distance from mid to natural
    "grace_minutes": 0,
    "daily_cap": 10,  # automatic orders per day
    # Stop all automation for the rest of the day once net liq is down this share since the
    # day began (0: off).
    "daily_loss_limit": 0.02,
    # Skip an automatic order, and try again later, while its bid/ask is wider than this
    # share of its mid (and more than 10 cents).
    "max_order_spread": 0.25,
    "window_start": "09:45",
    "window_end": "15:30",
    # Expiration day: shorts still in the money are closed from this time (ET), not the
    # moment they are touched; a 0 DTE trade is on its expiration day from the open.
    "expiry_close_at": "15:45",
    # ...and so are shorts out of the money but this close to their strike (share of the
    # price), which could finish in the money and be assigned.
    "expiry_pin_margin": 0.0,
    # The order ticket: "Automanage on fill" starts ticked for new trades.
    "ticket_automanage": True,
}
# Adjustable on the Settings page: (key, label, low, high, kind, unit).
SETTING_FIELDS = [
    ("low_ivr", "Low IV: IV rank at most", 0, 100, "int", "IVR"),
    ("low_iv_loss_multiple", "Low IV: close at a loss of", 0.25, 5.0, "float", "× credit"),
    ("quick_days_1", "Quick profit: within", 0, 60, "int", "days"),
    ("quick_pct_1", "Quick profit: at least", 1, 100, "percent", "% of max"),
    ("quick_days_2", "Quick profit, later: within", 0, 60, "int", "days"),
    ("quick_pct_2", "Quick profit, later: at least", 0, 100, "percent", "% of max"),
    ("roll_target_dte", "Roll out to about", 14, 120, "int", "DTE"),
    ("min_roll_ivr", "Roll only if IV rank is at least; else close", 0, 100, "int", "IVR"),
    ("max_rolls", "Close instead of rolling after (0: no limit)", 0, 20, "int", "rolls"),
    ("max_untested_rolls", "Untested-side rolls per expiration, at most", 0, 10, "int", "rolls"),
    ("tested_confirm_min", "Tested for at least", 0, 390, "int", "minutes"),
    ("wings_delta", "Guts to wings: sell the new wings at", 0.05, 0.5, "delta", "Δ"),
    (
        "guts_near_gap",
        "Narrow strangle: strikes at most this far apart, share of the price",
        0,
        10,
        "percent",
        "%",
    ),
    (
        "guts_near_delta",
        "Straddle or narrow strangle: buy the guts once a short reaches",
        0.4,
        0.95,
        "delta",
        "Δ",
    ),
    (
        "guts_extra_debit",
        "Guts to wings: pay at most the in-the-money value plus",
        0.0,
        10.0,
        "float",
        "$ per unit",
    ),
    (
        "earnings_close_sessions",
        "Close before earnings, sessions ahead of the report (0: the last session)",
        0,
        20,
        "int",
        "sessions",
    ),
    ("min_roll_credit", "Least credit to roll for, per unit", 0.0, 50.0, "float", "$"),
    ("step_cents", "Price step", 1, 25, "int", "cents"),
    ("step_minutes", "Step every", 1, 60, "int", "min"),
    ("max_concession", "Chase from mid toward natural, at most", 0, 100, "percent", "%"),
    ("grace_minutes", "Wait before an automatic order", 0, 120, "int", "min"),
    ("daily_cap", "Automatic orders per day, at most", 1, 100, "int", "orders"),
    (
        "daily_loss_limit",
        "Stop for the day once net liq is down (0: off)",
        0,
        20,
        "percent",
        "%",
    ),
    (
        "expiry_pin_margin",
        "Expiration day: also close shorts this close to their strike",
        0,
        2,
        "percent",
        "% of price",
    ),
    (
        "max_order_spread",
        "Skip while the order's bid/ask is wider than",
        1,
        200,
        "percent",
        "% of mid",
    ),
]
EARLY_CLOSE_STOP = (12, 30)  # the market closes at 13:00 ET on early-close days
EARLY_CLOSE_EXPIRY = (12, 45)
MAX_LEGS = 4
STRANGLES = ("Strangle", "Straddle")


def merged_settings(saved: dict | None) -> dict:
    s = copy.deepcopy(DEFAULT_SETTINGS)
    saved = saved or {}
    for k, v in saved.items():
        if k in ("levels", "levels_live") and isinstance(v, dict):
            s[k].update({r: level_of(lv) for r, lv in v.items() if r in RULES and level_of(lv)})
        elif k == "levels_by_account" and isinstance(v, dict):
            s[k] = {
                a: {r: level_of(lv) for r, lv in own.items() if r in RULES and level_of(lv)}
                for a, own in v.items()
                if isinstance(own, dict)
            }
        elif k in s:
            s[k] = v
    if saved and LOW_IV_LOSS_2 not in s["upgrades"] and s["low_iv_loss_multiple"] == 1.0:
        # Saved while the default was 1x: it becomes 2x once. A value set afterwards stays
        # (saving Settings records it in "upgrades").
        s["low_iv_loss_multiple"] = 2.0
    if "levels_live" not in saved and isinstance(saved.get("levels"), dict):
        # Saved before each account had its own levels: the Schwab account keeps what it did
        # then, the shared levels lowered to Propose.
        cap = LEVELS.index("propose")
        s["levels_live"] = {r: LEVELS[min(LEVELS.index(lv), cap)] for r, lv in s["levels"].items()}
    return s


def effective_levels(own: dict, mode: str, max_level: str, account: str) -> dict:
    """What each rule (or the scanner) runs at right now, after the header switch and the
    .env cap: {rule: {"set", "runs", "why"}}. why says what lowered it (None: as set). The
    header summary, its panel and Settings all read this, so they agree."""
    out = {}
    for r, lv in own.items():
        runs, why = lv, None
        if lv != "off" and mode == "off":
            runs, why = "off", "the header switch is Off"
        elif lv == "auto" and mode == "propose":
            runs, why = "propose", "the header switch is Propose only"
        elif lv == "auto" and max_level != "auto":
            runs = "propose"
            why = (
                "Schwab: no automatic orders without LIVE_AUTO=true"
                if account != "sim"
                else "automatic orders are not allowed"
            )
        out[r] = {"set": lv, "runs": runs, "why": why}
    return out


def effective_summary(eff: dict) -> str:
    """One line for the header: "3 auto · 6 propose", "All propose", "Off"."""
    counts = {lv: sum(1 for e in eff.values() if e["runs"] == lv) for lv in LEVELS}
    on = {lv: n for lv, n in counts.items() if n and lv != "off"}
    if not on:
        return "Off"
    if len(on) == 1 and not counts["off"]:
        return f"All {next(iter(on))}"
    return " · ".join(
        f"{n} {lv}" for lv, n in (("auto", on.get("auto")), ("propose", on.get("propose"))) if n
    )


def account_levels(settings: dict, account: str) -> dict:
    """An account's own automanage levels: the simulated account's, the first Schwab
    account's (levels_live), or another Schwab account's (levels_by_account), which start as
    a Propose-capped copy of the first's."""
    if account == "sim":
        return settings["levels"]
    if account == "live":
        return settings["levels_live"]
    own = settings.get("levels_by_account", {}).get(account)
    if own:
        return {**settings["levels_live"], **own}
    cap = LEVELS.index("propose")
    return {r: LEVELS[min(LEVELS.index(lv), cap)] for r, lv in settings["levels_live"].items()}


def _capped(levels: dict) -> dict:
    cap = LEVELS.index("propose")
    return {r: LEVELS[min(LEVELS.index(lv), cap)] for r, lv in levels.items()}


def as_run(settings: dict, live_auto: bool) -> dict:
    """The settings as they run: without LIVE_AUTO no Schwab account's Auto is more than
    Propose."""
    if live_auto:
        return settings
    out = dict(settings)
    out["levels_live"] = _capped(settings["levels_live"])
    out["levels_by_account"] = {
        k: _capped(v) for k, v in settings.get("levels_by_account", {}).items()
    }
    return out


def level_field(rule: str, account: str) -> str:
    """The form field for one rule's level on one account."""
    if account == "sim":
        return f"level_{rule}"
    if account == "live":
        return f"live_level_{rule}"
    return f"acct_{account}_level_{rule}"


def parse_settings(
    form: dict, current: dict, live_auto: bool = False, accounts: list[str] | None = None
) -> dict:
    """Validates the Settings form. Raises ValueError with a message for the page.
    live_auto: whether Schwab accounts may act at Auto (LIVE_AUTO=true); accounts: the
    Schwab account keys besides "live"."""
    out = merged_settings(current)
    for rule in RULES:
        for account in ["sim", "live", *(accounts or [])]:
            v = form.get(level_field(rule, account))
            if v is None:
                continue
            if v not in LEVELS:
                raise ValueError(f"{RULES[rule]}: unknown level")
            if account != "sim" and v == "auto" and not live_auto:
                raise ValueError(
                    f"{RULES[rule]}: Auto on a Schwab account needs LIVE_AUTO=true in .env"
                )
            if account == "sim":
                out["levels"][rule] = v
            elif account == "live":
                out["levels_live"][rule] = v
            else:
                mine = out["levels_by_account"].setdefault(account, {})
                mine.update({**account_levels(out, account), rule: v})
    # An account left at its starting levels stores nothing, so it keeps following them.
    out["levels_by_account"] = {
        k: v for k, v in out["levels_by_account"].items() if v != _capped(out["levels_live"])
    }
    if form.get("dte_defined_action") in ("close", "roll"):
        out["dte_defined_action"] = form["dte_defined_action"]
    if form.get("_form") == "automation":  # checkboxes are only sent when ticked
        out["allow_inverted"] = form.get("allow_inverted") in ("on", "true", "1")
        out["roll_ic_untested"] = form.get("roll_ic_untested") in ("on", "true", "1")
        out["ic_roll_at_strike"] = form.get("ic_roll_at_strike") in ("on", "true", "1")
        out["roll_single_itm"] = form.get("roll_single_itm") in ("on", "true", "1")
        out["guts_to_wings"] = form.get("guts_to_wings") in ("on", "true", "1")
        out["guts_near"] = form.get("guts_near") in ("on", "true", "1")
        out["ticket_automanage"] = form.get("ticket_automanage") in ("on", "true", "1")
    if form.get("single_roll_strike") in ("same", "further"):
        out["single_roll_strike"] = form["single_roll_strike"]
    elif "single_roll_strike" in form:
        raise ValueError("Single short option roll: unknown choice")
    if form.get("untested_target") in ("match", "fixed"):
        out["untested_target"] = form["untested_target"]
    for key, label, lo, hi, kind, _unit in SETTING_FIELDS:
        if key not in form:
            continue
        try:
            v = float(form[key])
        except ValueError as e:
            raise ValueError(f"{label}: not a number") from e
        if not lo <= v <= hi:
            raise ValueError(f"{label}: must be between {lo:g} and {hi:g}")
        out[key] = v / 100 if kind == "percent" else (int(v) if kind == "int" else v)
    for key in ("window_start", "window_end"):
        if key in form:
            try:
                h, m = _hm(form[key])
                assert 9 <= h <= 16 and 0 <= m < 60
            except (ValueError, AssertionError):
                raise ValueError("Trading window: times between 09:30 and 16:00") from None
            out[key] = f"{h:02d}:{m:02d}"
    if not ("09:30" <= out["window_start"] < out["window_end"] <= "16:00"):
        raise ValueError("Trading window: start before end, within 09:30 to 16:00")
    if "expiry_close_at" in form:
        try:
            h, m = _hm(form["expiry_close_at"])
            assert (15, 0) <= (h, m) < (16, 0)
        except (ValueError, AssertionError):
            raise ValueError("Expiration day close: a time from 15:00 to 15:59") from None
        out["expiry_close_at"] = f"{h:02d}:{m:02d}"
    if out["low_iv_loss_multiple"] == 1.0:  # chosen, not the old default: keep it
        out["upgrades"] = sorted({*out["upgrades"], LOW_IV_LOSS_2})
    return out


def rule_hints(rules, settings: dict) -> dict[str, str]:
    """What sets off each automanage rule and what it does then, with the current values,
    for the (i) beside its level on Settings."""

    def pct(v: float) -> str:
        return f"{v * 100:g}%"

    defined = (
        "closed" if settings["dte_defined_action"] == "close" else "rolled out like any other trade"
    )
    closes = [f"IV rank is under {settings['min_roll_ivr']}"]
    if settings["max_rolls"]:
        closes.append(f"it has been rolled {settings['max_rolls']} times")
    if settings["min_roll_credit"]:
        closes.append(f"the roll pays less than {settings['min_roll_credit']:g} a unit")
    margin = settings.get("expiry_pin_margin") or 0
    sessions = settings.get("earnings_close_sessions", 1)
    return {
        "profit": (
            f"When: credit trades at {pct(rules.profit_target)} of the credit (strangles, "
            "short puts and calls, verticals, iron condors, jade lizards); straddles and iron "
            f"flies at {pct(rules.profit_target_straddle)}; front ratios at "
            f"{pct(rules.profit_target_ratio)} of their max profit, the width plus the credit "
            f"(Tony Battista, tastylive: at least 10%); calendars and diagonals at "
            f"{pct(rules.profit_target_calendar)} of the debit, a poor man's covered call or "
            "put at "
            f"{pct(rules.profit_target)} of its estimated max profit (tastylive's strategy "
            "guide); butterflies and broken-wing butterflies at "
            f"{pct(rules.profit_target_fly)} of their max profit, the near wing's width plus "
            "any credit (tastylive: 25% to 50%); a covered call at "
            f"{pct(rules.profit_target)} of the call's credit, closing the call and keeping the "
            "shares. All set on the Rules tab. ZEBRAs are held like shares, with no target; "
            "debit verticals and long options are not tastylive trades and are left alone. "
            "Does: closes the trade. At Auto a GTC closing order rests at that price from the "
            "start; at Propose you hear once it is reached, with the order ready."
        ),
        "quick": (
            f"When: IV rank is {settings['low_ivr']} or less and a trade has made "
            f"{pct(settings['quick_pct_1'])} of its max profit within "
            f"{settings['quick_days_1']} day{'s' if settings['quick_days_1'] != 1 else ''} of "
            f"opening or its last roll, or {pct(settings['quick_pct_2'])} within "
            f"{settings['quick_days_2']} days (0%: that step off). Low IV leaves little "
            "premium to collapse, so tastylive takes fast winners sooner and redeploys. "
            "Measured like the profit target; trades the profit rule leaves alone are left "
            "alone. Does: closes the trade."
        ),
        "lowloss": (
            f"When: IV rank is {settings['low_ivr']} or less and a credit trade has lost "
            f"{settings['low_iv_loss_multiple']:g}x its credit (a ratio: the most it can "
            "make). Undefined risk only, like the loss rule: a defined-risk trade's loss is "
            "already capped and tastylive does not stop it out. Quick profits make wins "
            "smaller, so a value under the loss rule's cuts losses sooner in the same low IV "
            "to keep the win rate needed to break even about the same; by default it equals "
            "the loss rule. Does: closes the trade."
        ),
        "dte": (
            f"When: {rules.manage_dte} DTE or less (Rules tab; for calendars, the front "
            "month). Does: a defined-risk trade at a loss is left to run to expiration (its "
            "loss is capped; the expiration-day rule still closes it before an assignment). "
            "Otherwise calendars, diagonals and butterflies are closed, never rolled; a "
            f"defined-risk trade is {defined}; an undefined-risk trade (a covered call: the "
            "call only) rolls out to about "
            f"{settings['roll_target_dte']} DTE at the same strikes for a credit (a weekly "
            "when no monthly is within 30-45 DTE; closed when neither is), or closes "
            f"instead when {' or '.join(closes)}. Details under Rolling."
        ),
        "tested": (
            f"When: a short strike reaches {rules.tested_delta:.2f} delta or goes in the money "
            "(Rules tab). Does: a strangle rolls its untested side closer for a credit, at "
            f"most {settings['max_untested_rolls']} times per expiration; an iron condor "
            "rolls its untested vertical"
            + (
                f" (to the tested side's delta shifted {BIAS_SHIFT:g} toward the trade's "
                "view, or else your bias, so the roll leaves it leaning that way)"
            )
            + "; an inverted strangle, or a deeply tested straddle "
            'or narrow strangle, buys the guts and sells the wings. With "Short option in the '
            'money: roll out for a credit" ticked, these also roll out in time for a credit '
            "once in the money: a front ratio (the whole ratio) at the same strikes; a single "
            "short option "
            + (
                "down or up and out, to the furthest strike that still pays a credit; "
                if settings.get("single_roll_strike") == "further"
                else "at the same strike; "
            )
            + "a covered call's call up and out, and a jade lizard's put down "
            "and out, to the furthest strike that still pays a credit (the shares, and the "
            "lizard's call spread, stay: it holds no upside risk while the credit covers its "
            "width). Anything else is a notification. Details under Tested side and Guts to wings."
        ),
        "loss": (
            f"When: an undefined-risk trade is down {rules.loss_multiple:g}x the credit it "
            "took in (Rules tab). Does: closes the whole trade. Defined-risk trades are not "
            "checked: their loss is already capped."
        ),
        "expiry": (
            f"When: from {settings.get('expiry_close_at', '15:45')} ET on expiration day, a "
            "short still in the money"
            + (f" or within {pct(margin)} of its strike" if margin else "")
            + ". Not the moment a strike is touched: a 0 DTE trade is managed on where it "
            "finishes. Does: closes the trade, so nothing is assigned at 4:00. Runs past the "
            "trading window until the close."
        ),
        "earnings": (
            "When: a single-stock trade that expires after the next earnings report, "
            + (
                "on the last session before it"
                if not sessions
                else f"{sessions} session{'s' if sessions != 1 else ''} before the last "
                "session ahead of it"
            )
            + ". Does: closes the trade. Dates come from Nasdaq's calendar or the dates set on "
            "the Watchlist; ETFs and indexes have none."
        ),
        "eplay": (
            "When: a trade the scanner opened as an earnings play (Settings, Scanner), from "
            "the session its report reaches the price. Does: closes it, after the IV crush, "
            "as tastylive does. The earnings, DTE, tested and low-IV rules leave these trades "
            "alone; the profit target, loss and expiration-day rules still apply."
        ),
        "dividend": (
            "When: a short call in the money, expiring after the ex-dividend date, with less "
            "time value left than the dividend: it is likely to be assigned the day before. "
            "Flagged up to 10 days ahead. Does: closes the trade by the last session before "
            "the ex-date."
        ),
    }


def _hm(text: str) -> tuple[int, int]:
    h, m = str(text).split(":")
    return int(h), int(m)


def _thanksgiving(year: int) -> date:
    d = date(year, 11, 1)
    first_thu = d + timedelta(days=(3 - d.weekday()) % 7)
    return first_thu + timedelta(weeks=3)


def early_close(d: date) -> bool:
    """NYSE's regular early closes (13:00 ET): the day before Independence Day, the day after
    Thanksgiving, and Christmas Eve, when they are trading days."""
    if d.weekday() >= 5:
        return False
    if d == _thanksgiving(d.year) + timedelta(days=1):
        return True
    if (d.month, d.day) == (12, 24):
        return True
    # July 3, unless it is the observed holiday itself (July 4 on a Saturday).
    return (d.month, d.day) == (7, 3) and date(d.year, 7, 4).weekday() != 5


def scan_lapsed(day: str | None, now: datetime) -> bool:
    """A scanner find, and its proposal, last for the day it was found (ET): once the date
    changes, it is cleared."""
    return not day or day < now.astimezone(ET).date().isoformat()


def in_window(now: datetime, settings: dict) -> bool:
    et = now.astimezone(ET)
    if et.weekday() >= 5:
        return False
    t = (et.hour, et.minute)
    end = _hm(settings["window_end"])
    if early_close(et.date()):
        end = min(end, EARLY_CLOSE_STOP)
    return _hm(settings["window_start"]) <= t < end


def in_expiry_span(now: datetime, settings: dict) -> bool:
    """From the expiration-day close time to the market close (13:00 on early-close days)."""
    et = now.astimezone(ET)
    if et.weekday() >= 5:
        return False
    start = _hm(settings.get("expiry_close_at", "15:45"))
    end = (16, 0)
    if early_close(et.date()):
        start, end = min(start, EARLY_CLOSE_EXPIRY), (13, 0)
    return start <= (et.hour, et.minute) < end


@dataclass
class Action:
    rule: str
    kind: str  # target, close, roll, roll_untested, notify
    reason: str


# Deciding --------------------------------------------------------------------------------


def decide(
    st: dict,
    spot: float | None,
    rules,
    settings: dict,
    levels: dict,
    ivr: float | None = None,
    earnings: dict | None = None,
    now: datetime | None = None,
    assign_ok: bool = False,
) -> list[Action]:
    """What the rules call for on one strategy (the Positions snapshot's JSON), by priority.
    assign_ok: a Would own trade whose short puts the account's cash covers; the expiration-
    day rule then leaves them to be assigned (short calls are still closed).

    Pure: no orders, no state. Levels decide later whether an action is only a
    notification, a proposal or an order. With now, the expiration-day rule waits for its
    close time; without it (tests, previews) it acts at any time.
    """
    n = st["numbers"]
    shorts = [x for x in st["legs"] if x["kind"] == "OPTION" and x["quantity"] < 0]
    out: list[Action] = []
    if not shorts or n.get("nonstandard") or st["name"] in BOXES:
        # A non-standard option is closing only and never priced as 100 shares: its flag
        # is notified, and the rest is yours.
        return out
    dte = n["dte"]
    flags = {f["kind"] for f in st["flags"]}
    # An earnings play from the scanner holds through its report on purpose and lives a few
    # days: closed the session the report reaches the price; the earnings, DTE, tested and
    # low-IV rules leave it alone.
    eplay = is_play(st.get("play"))
    itm = any(
        spot is not None
        and x["strike"] is not None
        and (spot < x["strike"] if x["put_call"] == "P" else spot > x["strike"])
        for x in shorts
    )
    margin = settings.get("expiry_pin_margin", 0.0) or 0.0
    at_risk = [x for x in shorts if not (assign_ok and x["put_call"] == "P")]
    exp_itm = any(
        spot is not None
        and x["strike"] is not None
        and (spot < x["strike"] if x["put_call"] == "P" else spot > x["strike"])
        for x in at_risk
    )
    # A long option expiring in the money is exercised automatically (OCC exercise by
    # exception, $0.01 or more): a debit spread between its strikes would buy (call) or sell
    # short (put) the shares, on margin. A long put covered by shares only sells them.
    shares = sum(x["quantity"] for x in st["legs"] if x["kind"] == "EQUITY")
    long_itm = any(
        spot is not None
        and x["strike"] is not None
        and x.get("dte") == 0
        and (spot > x["strike"] if x["put_call"] == "C" else spot < x["strike"])
        and not (x["put_call"] == "P" and shares >= 100 * x["quantity"])
        for x in st["legs"]
        if x["kind"] == "OPTION" and x["quantity"] > 0
    )
    near = (
        not exp_itm
        and margin > 0
        and any(
            spot is not None
            and x["strike"] is not None
            and abs(spot - x["strike"]) <= spot * margin
            for x in at_risk
        )
    )
    if (
        levels.get("expiry", "off") != "off"
        and dte == 0
        and (exp_itm or near or long_itm)
        and (now is None or in_expiry_span(now, settings))
    ):
        out.append(
            Action(
                "expiry",
                "close",
                "Expiration day with a short strike in the money"
                if exp_itm
                else "Expiration day with a long option in the money: close before it is "
                "exercised into shares"
                if long_itm
                else "Expiration day with a short strike near the money: close before "
                "it can be assigned",
            )
        )
    if eplay and levels.get("eplay", "off") != "off":
        reaction = st["play"].split(":", 1)[1]
        today = (now or datetime.now(ET)).astimezone(ET).date().isoformat()
        if today >= reaction:
            out.append(
                Action(
                    "eplay",
                    "close",
                    f"Earnings play: the report reached the price on {reaction}; close "
                    "after the IV crush, as tastylive does",
                )
            )
    if (
        not eplay
        and levels.get("earnings", "off") != "off"
        and earnings
        and 0 <= earnings["sessions_left"] <= settings.get("earnings_close_sessions", 1)
        and date.fromisoformat(earnings["date"]) <= _exp(st)
    ):
        out.append(
            Action(
                "earnings",
                "close",
                f"Earnings {earnings['date']} {earnings['label']}: close by {earnings['exit_by']}",
            )
        )
    if levels.get("dividend", "off") != "off" and "dividend" in flags:
        f = next(f for f in st["flags"] if f["kind"] == "dividend")
        out.append(
            Action(
                "dividend",
                "close",
                "Short call likely assigned before the ex-dividend date: "
                f"close by {f.get('act_by')}",
            )
        )
    if levels.get("loss", "off") != "off" and "loss" in flags:
        out.append(Action("loss", "close", f"Loss reached {rules.loss_multiple:g}x the credit"))
    # A ZEBRA is a stock replacement: no 21-DTE roll (its short is never "tested").
    if (
        not eplay
        and levels.get("dte", "off") != "off"
        and dte is not None
        and 0 < dte <= rules.manage_dte
        and st["name"] not in ZEBRAS
    ):
        pl = n.get("pl")
        if st["defined_risk"] and pl is not None and pl < 0:
            # The Unlucky Investor's Guide (Julia Spina): a defined-risk loser is better left
            # to expire, as its loss is capped and it may recover. The expiration-day rule
            # still closes it before an assignment.
            out.append(
                Action(
                    "dte",
                    "notify",
                    f"{dte} DTE at a loss: defined risk, so left to run to expiration (its loss "
                    "is capped and it may recover)",
                )
            )
        elif st["name"] in CALENDARS:
            out.append(
                Action(
                    "dte", "close", f"Front month at {dte} DTE: calendars are closed, not rolled"
                )
            )
        elif st["name"] in FLIES:
            out.append(Action("dte", "close", f"{dte} DTE: butterflies are closed, not rolled"))
        elif st["name"] in BOBS:
            out.append(Action("dte", "close", f"{dte} DTE: a Bob on Fire is closed, not rolled"))
        elif st["defined_risk"] and settings["dte_defined_action"] == "close":
            out.append(Action("dte", "close", f"{dte} DTE: defined-risk trades are closed"))
        elif settings["max_rolls"] and st.get("rolls", 0) >= settings["max_rolls"]:
            out.append(Action("dte", "close", f"{dte} DTE after {st['rolls']} rolls: close"))
        elif ivr is not None and ivr < settings["min_roll_ivr"]:
            out.append(
                Action(
                    "dte",
                    "close",
                    f"{dte} DTE with IV rank {ivr:.0f}, under {settings['min_roll_ivr']}: "
                    "close instead of rolling",
                )
            )
        else:
            out.append(Action("dte", "roll", f"{dte} DTE: roll out for a credit"))
    if not eplay and levels.get("tested", "off") != "off" and "tested" in flags:
        name = st["name"]
        put = next((x for x in shorts if x["put_call"] == "P"), None)
        call = next((x for x in shorts if x["put_call"] == "C"), None)
        if (
            name == "Strangle"
            and put
            and call
            and put["strike"] > call["strike"]
            and settings.get("guts_to_wings", True)
        ):
            out.append(
                Action(
                    "tested",
                    "guts_to_wings",
                    f"Inverted by {put['strike'] - call['strike']:g}: buy the guts, sell the "
                    "wings to re-centre the trade",
                )
            )
        elif (near := guts_near(st, spot, put, call, settings)) is not None:
            out.append(
                Action(
                    "tested",
                    "guts_to_wings",
                    f"{name} deeply tested (short delta {near:.2f}): buy the guts, sell the "
                    "wings to re-centre the trade",
                )
            )
        elif name in STRANGLES:
            out.append(
                Action(
                    "tested",
                    "roll_untested",
                    "A short strike is tested: roll the untested side closer",
                )
            )
        elif (
            name == "Iron condor"
            and settings.get("roll_ic_untested", True)
            and settings.get("ic_roll_at_strike", True)
            and not itm
        ):
            # Tested by delta only: flagged, and the flag notified; nothing to do until the
            # price reaches a short strike.
            pass
        elif name == "Iron condor" and settings.get("roll_ic_untested", True):
            out.append(
                Action(
                    "tested",
                    "roll_untested_vertical",
                    "A short strike is tested: roll the untested vertical closer",
                )
            )
        elif name in ("Short put", "Short call") and itm and settings.get("roll_single_itm"):
            out.append(
                Action(
                    "tested",
                    "roll",
                    "The short strike is in the money: roll out in time for a credit",
                )
            )
        elif name in RATIOS and itm and settings.get("roll_single_itm"):
            out.append(
                Action(
                    "tested",
                    "roll",
                    "The ratio's short strike is in the money: roll the ratio out in time for "
                    "a credit",
                )
            )
        elif name in ("Covered call", "Collar") and itm and settings.get("roll_single_itm"):
            out.append(
                Action(
                    "tested",
                    "roll_calls",
                    "The covered call is in the money: roll the call up and out for a credit; "
                    "the shares or ZEBRA stay"
                    if name == "Covered call"
                    else "The collar's call is in the money: roll the call up and out for a "
                    "credit; the shares and the put stay",
                )
            )
        elif name == "Covered put" and itm and settings.get("roll_single_itm"):
            out.append(
                Action(
                    "tested",
                    "roll_puts",
                    "The covered put is in the money: roll the put down and out for a credit; "
                    "the ZEBRA or short shares stay",
                )
            )
        elif (
            name == "Jade lizard"
            and put
            and spot is not None
            and spot < put["strike"]
            and settings.get("roll_single_itm")
        ):
            out.append(
                Action(
                    "tested",
                    "roll_puts",
                    "The lizard's short put is in the money: roll the put down and out for a "
                    "credit; the call spread stays",
                )
            )
        else:
            out.append(Action("tested", "notify", "A short strike is tested"))
    if eplay:
        return [_within_cover(st, a) for a in out] + _profit_actions(st, levels, flags)
    if levels.get("lowloss", "off") != "off" and (why := low_iv_loss(st, ivr, settings)):
        out.append(Action("lowloss", "close", why))
    if levels.get("quick", "off") != "off" and (why := quick_profit(st, ivr, settings, now)):
        out.append(Action("quick", "close", why))
    out += _profit_actions(st, levels, flags)
    return [_within_cover(st, a) for a in out]


def _profit_actions(st: dict, levels: dict, flags: set) -> list[Action]:
    if levels.get("profit", "off") != "off" and profit_basis(st) is not None:
        if levels["profit"] == "auto":
            return [Action("profit", "target", "Profit target order resting at the broker")]
        if "profit" in flags:
            return [Action("profit", "close", "Profit target reached")]
    return []


ROLLS = ("roll", "roll_calls", "roll_puts")


def is_play(play) -> bool:
    """An earnings play's tag: "earnings:<ISO date the report reaches the price>"."""
    if not isinstance(play, str) or not play.startswith("earnings:"):
        return False
    try:
        date.fromisoformat(play.split(":", 1)[1])
    except ValueError:
        return False
    return True


def low_iv_loss(st: dict, ivr: float | None, settings: dict) -> str | None:
    """Why a credit trade in low IV should be closed for its loss, or None.

    Quick profits make the average win smaller; to keep the win rate needed to break even
    where it was, losses are cut sooner in the same low IV. Against the credit (a ratio:
    the most it can make), on the same trades as the loss rule: undefined risk only, as
    tastylive does not stop out a defined-risk trade (its loss is already capped). Not once
    the loss rule's own multiple is reached (it acts), nor on covered calls and puts,
    calendars or debit trades.
    """
    if ivr is None or ivr > settings.get("low_ivr", 20):
        return None
    flags = {f["kind"] for f in st.get("flags", [])}
    n = st["numbers"]
    pl = n.get("pl")
    name = st["name"]
    if st.get("defined_risk") or "loss" in flags or pl is None or name in COVERED_KINDS:
        return None
    basis = profit_basis(st)
    if basis is None or name in CALENDARS:
        return None
    limit = settings.get("low_iv_loss_multiple", 2.0) * basis[0]
    if limit <= 0 or pl > -limit:
        return None
    return (
        f"Loss of {-pl:,.0f} is {-pl / basis[0]:.1f}x the credit with IV rank {ivr:.0f} "
        f"(at most {settings.get('low_ivr', 20)}): cut it, as quick profits are taken here"
    )


def quick_profit(st: dict, ivr: float | None, settings: dict, now=None) -> str | None:
    """Why a fast gain in low IV should be taken now, or None.

    tastylive: with little premium left to collapse in low IV, taking profits sooner makes
    sense, and quick winners closed and redeployed did best. Measured as a share of max
    profit, like the profit target, from the last open or roll; never once the target
    itself is reached (the profit rule closes it).
    """
    if ivr is None or ivr > settings.get("low_ivr", 20):
        return None
    pct, since = st["numbers"].get("pct_max_profit"), st.get("since")
    flags = {f["kind"] for f in st.get("flags", [])}
    if pct is None or not since or "profit" in flags or profit_basis(st) is None:
        return None
    today = (now or datetime.now(ET)).astimezone(ET).date()
    age = (today - datetime.fromtimestamp(since, ET).date()).days
    for n in (1, 2):
        days, want = settings.get(f"quick_days_{n}", 0), settings.get(f"quick_pct_{n}", 0)
        if want > 0 and age <= days and pct >= want:
            when = "today" if age == 0 else f"in {age} day{'s' if age != 1 else ''}"
            return (
                f"Quick profit: {pct * 100:.0f}% of max {when} with IV rank {ivr:.0f} "
                f"(at most {settings.get('low_ivr', 20)}): take it"
            )
    return None


def _within_cover(st: dict, a: Action) -> Action:
    """A covered call or put on a ZEBRA is never rolled past the ZEBRA's expiration (unlike
    shares, it expires): with no later expiration left before it, the roll becomes a close."""
    until = st["numbers"].get("cover_until")
    current = st["numbers"].get("expiration")
    if a.kind in ROLLS and until and current and until <= current:
        return Action(
            a.rule,
            "close",
            f"{a.reason.split(':')[0]}: close instead of rolling, as no expiration is left "
            f"before the ZEBRA's ({until})",
        )
    return a


def guts_near(st: dict, spot, put, call, settings: dict) -> float | None:
    """The deepest short delta when a straddle, or a strangle with its strikes within the set
    share of the price, is tested past the guts-near delta; else None."""
    if not (settings.get("guts_near", True) and put and call and spot):
        return None
    if st["name"] == "Strangle":
        if call["strike"] - put["strike"] > settings.get("guts_near_gap", 0.01) * spot + 1e-9:
            return None
    elif st["name"] != "Straddle":
        return None
    deltas = [abs(x["delta"]) for x in (put, call) if x.get("delta") is not None]
    if not deltas or max(deltas) < settings.get("guts_near_delta", 0.70):
        return None
    return max(deltas)


def intrinsic(spot: float | None, put: dict, call: dict) -> float:
    """What the short put and call are worth at expiration at this price, per unit: an
    inverted strangle never less than its inversion width."""
    width = max(0.0, put["strike"] - call["strike"])
    if spot is None:
        return width
    return max(width, max(0.0, put["strike"] - spot) + max(0.0, spot - call["strike"]))


def _exp(st: dict) -> date:
    """The latest option expiration in the strategy: a report after it does not matter."""
    days = [x["expiration"] for x in st["legs"] if x["kind"] == "OPTION" and x["expiration"]]
    return date.fromisoformat(max(days)) if days else date.max


def profit_target(st: dict, rules) -> float:
    return target_for(st["name"], rules, bool(st["numbers"].get("pmcc")))


def auto_fields(
    settings: dict, live_auto: bool = False, accounts: list[tuple[str, str]] | None = None
) -> dict:
    """Automanage's settings as plain.Field, for the step list (values and defaults).
    live_auto: whether Auto is offered for Schwab accounts (LIVE_AUTO=true); accounts: the
    Schwab accounts as (key, name), first "live"."""
    d = DEFAULT_SETTINGS
    out = {
        key: plain.Field(kind, settings[key], d[key], lo, hi)
        for key, _label, lo, hi, kind, _unit in SETTING_FIELDS
    }
    levels = [(lv, lv.capitalize()) for lv in LEVELS]
    for rule in RULES:
        out[f"level_{rule}"] = plain.Field(
            "select", settings["levels"][rule], d["levels"][rule], options=levels, id=f"a-{rule}"
        )
        group = [("simulated", f"level_{rule}")]
        for key, name in accounts or [("live", "Schwab")]:
            lv = account_levels(settings, key)[rule]
            if lv == "auto" and not live_auto:
                lv = "propose"  # what runs: no Auto on Schwab without LIVE_AUTO
            field = level_field(rule, key)
            out[field] = plain.Field(
                "select",
                lv,
                account_levels(d, key)[rule],
                options=[x for x in levels if live_auto or x[0] != "auto"],
                id=f"a-live-{rule}" if key == "live" else f"a-{key}-{rule}",
            )
            group.append((name, field))
        out[f"levels:{rule}"] = plain.Group(group)
    out["dte_defined_action"] = plain.Field(
        "select",
        settings["dte_defined_action"],
        d["dte_defined_action"],
        options=[("close", "closed"), ("roll", "rolled out too")],
    )
    out["untested_target"] = plain.Field(
        "select",
        settings["untested_target"],
        d["untested_target"],
        options=[("match", "the tested side's delta"), ("fixed", "the tested delta")],
    )
    out["single_roll_strike"] = plain.Field(
        "select",
        settings.get("single_roll_strike", "same"),
        d["single_roll_strike"],
        options=[("same", "the same strike"), ("further", "the furthest strike that still pays")],
    )
    for key in ("window_start", "window_end", "expiry_close_at"):
        out[key] = plain.Field("time", settings[key], d[key])
    for key in (
        "ticket_automanage",
        "roll_ic_untested",
        "ic_roll_at_strike",
        "allow_inverted",
        "roll_single_itm",
        "guts_to_wings",
        "guts_near",
    ):
        out[key] = plain.Field("check", settings[key], d[key])
    return out


AUTO_STEPS = [
    (
        "1. Take profits early",
        [
            "Close a credit trade at ⟦rules:profit_target⟧ of what it can make; straddles and "
            "iron flies at ⟦rules:profit_target_straddle⟧; front ratios at "
            "⟦rules:profit_target_ratio⟧ of the width plus the credit; calendars at "
            "⟦rules:profit_target_calendar⟧ of the debit, a poor man's covered call or put at "
            "⟦rules:profit_target⟧ of its estimated max profit; butterflies and broken-wing "
            "butterflies at ⟦rules:profit_target_fly⟧ of their max profit; a Bob on Fire at "
            "⟦rules:profit_target_bob⟧ of its max profit; a covered call at "
            "⟦rules:profit_target⟧ of the call's credit, keeping the shares "
            "(⟦levels:profit⟧; at Auto a closing order "
            "rests at the target from the start).",
            "In low IV, IV rank ⟦low_ivr⟧ or less, take a fast winner sooner: "
            "⟦quick_pct_1⟧% of max within ⟦quick_days_1⟧ days of opening or the last roll, "
            "or ⟦quick_pct_2⟧% within ⟦quick_days_2⟧ days (0%: off). Little premium is left "
            "to collapse, so it is closed and redeployed. Acts at: ⟦levels:quick⟧",
            "Smaller wins need smaller losses, or the win rate needed to break even climbs: "
            "in the same low IV, close an undefined-risk trade once it has lost "
            "⟦low_iv_loss_multiple⟧× its credit (defined risk is never stopped out: its loss "
            "is capped). The default equals the loss rule's multiple; a smaller number cuts "
            "losses sooner, but tight stops close trades that often recover. Acts at: "
            "⟦levels:lowloss⟧",
            "Debit spreads and long options are not tastylive trades and are left alone.",
            "⟦?ticket_automanage⟧ The order ticket starts with Automanage on fill ticked.",
        ],
    ),
    (
        "2. Manage time",
        [
            "At ⟦rules:manage_dte⟧ days to expiration (⟦levels:dte⟧): roll an "
            "undefined-risk trade out to about ⟦roll_target_dte⟧ days for a credit, at the "
            "same strikes, landing within 30 to ⟦roll_target_dte⟧ days: the monthly first, a "
            "weekly when no monthly fits, and a close when neither does. Close it instead "
            "when IV rank is under ⟦min_roll_ivr⟧, after "
            "⟦max_rolls⟧ rolls (0: no limit), or when the roll pays under ⟦min_roll_credit⟧ a "
            "unit.",
            "Defined-risk trades are ⟦dte_defined_action⟧; calendars and butterflies are always "
            "closed. A defined-risk trade at a loss is left to run to expiration instead: its "
            "loss is capped and it may recover (The Unlucky Investor's Guide to Options "
            "Trading). The expiration-day rule still closes it before an assignment.",
            "An earnings play from the scanner is closed the session its report reaches the "
            "price, after the IV crush; the earnings, DTE, tested and low-IV rules leave it "
            "alone. Acts at: ⟦levels:eplay⟧",
        ],
    ),
    (
        "3. Defend a tested side, calmly",
        [
            "When a short strike reaches ⟦rules:tested_delta⟧ delta (⟦levels:tested⟧): "
            "roll the safe side closer for a credit, to ⟦untested_target⟧, at most "
            "⟦max_untested_rolls⟧ times per expiration, leaving the trade leaning with its "
            "view or your bias.",
            "⟦?roll_ic_untested⟧ Iron condors roll their untested spread, at the same width.",
            "⟦?ic_roll_at_strike⟧ An iron condor waits until the price reaches a short strike "
            "before rolling (tastylive rolls at the strike, and the loss is capped).",
            "A side must stay tested for ⟦tested_confirm_min⟧ minutes before the untested side "
            "rolls, so a brief spike does not move it. A trade whose view (else your bias) "
            "expects the move to reverse is held instead: bearish with the calls tested, or "
            "bullish with the puts tested.",
            "⟦?allow_inverted⟧ A strangle may go inverted (the safe side past the tested one).",
            "⟦?guts_to_wings⟧ An inverted strangle buys the guts and sells new wings at "
            "⟦wings_delta⟧ delta, paying at most the in-the-money value plus "
            "⟦guts_extra_debit⟧ a unit.",
            "⟦?guts_near⟧ So does a straddle, or a strangle with strikes within "
            "⟦guts_near_gap⟧% of the price, once a short reaches ⟦guts_near_delta⟧ delta.",
            "⟦?roll_single_itm⟧ When a short goes in the money, roll it out in time for a "
            "credit: a single option to ⟦single_roll_strike⟧, a ratio whole, a covered call "
            "up and out, a jade lizard's put down and out.",
            "No panic exits: a loss of ⟦rules:loss_multiple⟧ the credit (⟦levels:loss⟧).",
        ],
    ),
    (
        "4. Expiration day",
        [
            "From ⟦expiry_close_at⟧ ET (⟦levels:expiry⟧), "
            "close any short still in the "
            "money, or within ⟦expiry_pin_margin⟧% of its strike (0: in the money only), so "
            "nothing is assigned by surprise. Also a spread whose long option expires in the "
            "money: it would be exercised automatically into shares.",
            "Except a Would own put you can pay for: it is left to be assigned, so you buy the "
            "shares at your price, only when your cash and sweep cover it after your other "
            "Would own puts. Never margin: without the cash it is closed and you are told why "
            "(and warned earlier, the first time it goes in the money).",
        ],
    ),
    (
        "5. Earnings and dividends",
        [
            "Close a single-stock trade ⟦earnings_close_sessions⟧ sessions before the last "
            "session ahead of an earnings report inside it (⟦levels:earnings⟧).",
            "Close a short call likely to be assigned before an ex-dividend date "
            "(⟦levels:dividend⟧).",
        ],
    ),
    (
        "6. Limits and pauses",
        [
            "Acts from ⟦window_start⟧ to ⟦window_end⟧ ET, at most ⟦daily_cap⟧ automatic "
            "orders a day, each first waiting ⟦grace_minutes⟧ minutes as a proposal you can "
            "dismiss.",
            "Each order starts at mid and steps ⟦step_cents⟧¢ every ⟦step_minutes⟧ minutes "
            "toward natural, at most ⟦max_concession⟧% of the way, and waits while its bid/ask "
            "is wider than ⟦max_order_spread⟧% of mid.",
            "Pauses itself on stale prices, once net liq is down ⟦daily_loss_limit⟧% in a day "
            "(0: off), and while the Schwab sign-in has under a day left. Schwab orders go out "
            "by themselves only with LIVE_AUTO=true in .env; "
            "without it, Auto is not offered for Schwab accounts.",
        ],
    ),
]


def auto_rules_values(rules) -> dict[str, tuple[str, str]]:
    """Rules-tab values the step list shows: key -> (shown value, where to change it)."""

    def pct(v: float) -> str:
        return f"{round(v * 100, 2):g}%"

    return {
        "profit_target": (pct(rules.profit_target), "r-profit_target"),
        "profit_target_straddle": (pct(rules.profit_target_straddle), "r-profit_target_straddle"),
        "profit_target_ratio": (pct(rules.profit_target_ratio), "r-profit_target_ratio"),
        "profit_target_calendar": (pct(rules.profit_target_calendar), "r-profit_target_calendar"),
        "profit_target_fly": (pct(rules.profit_target_fly), "r-profit_target_fly"),
        "profit_target_bob": (pct(rules.profit_target_bob), "r-profit_target_bob"),
        "manage_dte": (str(rules.manage_dte), "r-manage_dte"),
        "tested_delta": (f"{rules.tested_delta:.2f}", "r-tested_delta"),
        "loss_multiple": (f"{rules.loss_multiple:g}×", "r-loss_multiple"),
    }


def rules_map(rules, settings: dict, accounts: list[tuple[str, str]] | None = None) -> dict:
    """Every automanage rule on one page, from the current values: the levels, a grid of
    what each rule does for each kind of trade, the rules every trade shares, and the limits
    over all of it. For the Rules map on Settings. accounts: the Schwab accounts as (key,
    name). A rule is greyed only when it is Off on every account."""
    levels = settings["levels"]
    accounts = accounts or [("live", "Schwab")]
    per = [levels] + [account_levels(settings, k) for k, _ in accounts]

    def pct(v: float) -> str:
        return f"{v * 100:g}%"

    ivr, rolls, least = settings["min_roll_ivr"], settings["max_rolls"], settings["min_roll_credit"]
    instead = [f"IV rank is under {ivr}"]
    if rolls:
        instead.append(f"the trade has been rolled {rolls} times")
    instead.append(f"the roll pays under {least:g} credit" if least else "the roll pays no credit")
    roll_note = "closes instead when " + ", or ".join(instead)
    out_to = f"Roll out to ~{settings['roll_target_dte']} DTE, same strikes"
    defined = (
        "Close" if settings["dte_defined_action"] == "close" else "Roll out, same strikes"
    ) + "; at a loss, run to expiration"
    switch = settings.get("roll_single_itm", False)
    single = (
        "down/up and out, furthest strike that pays"
        if settings.get("single_roll_strike") == "further"
        else "same strike"
    )
    untested = settings["max_untested_rolls"]
    loss = f"{rules.loss_multiple:g}× credit"
    bias = getattr(rules, "delta_bias", "neutral")
    if settings.get("untested_target", "match") != "match":
        bias_note = ""
    elif bias in ("bullish", "bearish"):
        bias_note = (
            f", leaning {'long' if bias == 'bullish' else 'short'} with the trade's view, "
            f"else your {bias} bias"
        )
    else:
        bias_note = ", leaning with the trade's view if it has one"

    def itm(text: str) -> str:
        return text if switch else f"{text} (switch off: notify)"

    trades = [
        (
            "Strangle",
            f"{pct(rules.profit_target)} of credit",
            out_to,
            f"Roll untested side closer (≤{untested} per expiration){bias_note}; inverted: "
            "guts to wings",
            "As tested",
            loss,
        ),
        (
            "Straddle",
            f"{pct(rules.profit_target_straddle)} of credit",
            out_to,
            f"Roll untested side; short past {settings['guts_near_delta']:.2f}Δ: guts to wings",
            "As tested",
            loss,
        ),
        (
            "Iron condor",
            f"{pct(rules.profit_target)} of credit",
            defined,
            "Roll untested vertical, same width"
            + (
                ", once a short strike is reached"
                if settings.get("ic_roll_at_strike", True)
                else ""
            )
            + bias_note
            if settings.get("roll_ic_untested", True)
            else "Alert only",
            "As tested",
            "— (defined risk)",
        ),
        (
            "Iron fly",
            f"{pct(rules.profit_target_straddle)} of credit",
            defined,
            "Alert only",
            "Alert only",
            "— (defined risk)",
        ),
        (
            "Credit vertical",
            f"{pct(rules.profit_target)} of credit",
            defined,
            "Alert only",
            "Alert only",
            "— (defined risk)",
        ),
        (
            "Short put / call",
            f"{pct(rules.profit_target)} of credit",
            "Roll out, same strike",
            "Alert only",
            itm(f"Roll out, {single}"),
            loss,
        ),
        (
            "Ratio 1×2",
            f"{pct(rules.profit_target_ratio)} of width + credit",
            out_to,
            "Alert only",
            itm("Roll the whole ratio, same strikes"),
            f"{rules.loss_multiple:g}× max profit",
        ),
        (
            "Jade lizard",
            f"{pct(rules.profit_target)} of credit",
            out_to,
            "Alert only",
            itm("Put down and out; call spread stays"),
            loss,
        ),
        (
            "Covered call",
            f"{pct(rules.profit_target)} of the call's credit (closes the call; on shares or a "
            "call ZEBRA)",
            "Roll the call out, same strike; on a ZEBRA never past its expiration",
            "Alert only",
            itm("Call up and out; the shares or ZEBRA stay"),
            "—",
        ),
        (
            "Covered put",
            f"{pct(rules.profit_target)} of the put's credit (closes the put; on a put ZEBRA "
            "or short shares)",
            "Roll the put out, same strike; never past the ZEBRA's expiration",
            "Alert only",
            itm("Put down and out; the ZEBRA stays"),
            "—",
        ),
        (
            "Big lizard / reverse big lizard",
            f"{pct(rules.profit_target_straddle)} of credit",
            out_to,
            "Alert only",
            "Alert only",
            loss,
        ),
        (
            "Reverse jade lizard",
            f"{pct(rules.profit_target)} of credit",
            out_to,
            "Alert only",
            "Alert only",
            loss,
        ),
        (
            "Collar",
            f"{pct(rules.profit_target)} of the call's credit (closes the call; the shares and "
            "put stay)",
            "Roll the call and put out, same strikes",
            "Alert only",
            itm("Call up and out; the shares and put stay"),
            "— (the put is the floor)",
        ),
        (
            "Super bull / super bear / delta buster",
            "None: tastylive gives no target",
            out_to,
            "Alert only",
            "Alert only",
            "—",
        ),
        (
            "Back ratio (put or call)",
            "None: tastylive does not trade them",
            defined,
            "Alert only",
            "Alert only",
            "— (defined risk)",
        ),
        (
            "Calendar / diagonal",
            f"{pct(rules.profit_target_calendar)} of debit; a poor man's covered call or put "
            f"{pct(rules.profit_target)} of its estimated max profit",
            "Close (front month); at a loss, run to expiration",
            "Alert only",
            "Alert only",
            "— (defined risk)",
        ),
        (
            "Bob on Fire",
            f"{pct(rules.profit_target_bob)} of max profit",
            "Close, never rolled",
            "Not defended",
            "Not defended",
            "No loss rule",
        ),
        (
            "Butterfly / broken-wing butterfly",
            f"{pct(rules.profit_target_fly)} of max profit",
            "Close, never rolled; at a loss, run to expiration",
            "Alert only",
            "Alert only",
            "— (defined risk)",
        ),
        (
            "ZEBRA",
            "None: held like 100 shares a unit",
            "Not rolled",
            "— (the short sits at the money by design)",
            "—",
            "— (defined risk)",
        ),
        ("Debit vertical, long option", "Not managed: not tastylive trades", "—", "—", "—", "—"),
    ]
    margin = settings.get("expiry_pin_margin") or 0
    sessions = settings.get("earnings_close_sessions", 1)
    return {
        "accounts": ["Simulated"] + [name for _, name in accounts],
        "levels": [(r, RULES[r], [lv.get(r, "off") for lv in per]) for r in RULES],
        "level_of": {
            r: next((lv[r] for lv in per if lv.get(r, "off") != "off"), "off") for r in RULES
        },
        "columns": [
            ("profit", "Profit target"),
            ("dte", f"At {rules.manage_dte} DTE"),
            ("tested", f"Tested (≥{rules.tested_delta:.2f}Δ)"),
            ("tested", "In the money"),
            ("loss", "Loss"),
        ],
        "trades": trades,
        "roll_note": f"A roll at {rules.manage_dte} DTE {roll_note}.",
        "itm_switch": switch,
        # In-the-money rolls set up, but the Tested level only notifies.
        "common": [
            (
                "expiry",
                f"Expiration day: from {settings.get('expiry_close_at', '15:45')} ET, a short "
                "still in the money"
                + (f" or within {pct(margin)} of its strike" if margin else "")
                + ", or a spread's long option in the money (it would be exercised into "
                "shares), is closed (12:45 on early-close days)",
            ),
            (
                "earnings",
                "Earnings: a single-stock trade expiring after the report closes "
                + (
                    "on the last session before it"
                    if not sessions
                    else f"{sessions} session{'s' if sessions != 1 else ''} before the last "
                    "session ahead of it"
                ),
            ),
            (
                "dividend",
                "Ex-dividend: an in-the-money short call likely assigned early closes by the "
                "last session before the ex-date",
            ),
        ],
        "limits": [
            f"Acts {settings['window_start']} to {settings['window_end']} ET (the "
            "expiration-day close runs until the market closes)",
            f"At most {settings['daily_cap']} automatic orders a day; each starts at mid and "
            f"steps {settings['step_cents']}¢ every {settings['step_minutes']} min toward "
            f"natural, up to {pct(settings['max_concession'])} of the way",
            "Pauses itself on stale prices"
            + (
                f", once net liq is down {pct(settings['daily_loss_limit'])} for the day"
                if settings["daily_loss_limit"]
                else ""
            )
            + ", and while the Schwab sign-in has under a day left",
            "Schwab orders go out by themselves only with LIVE_AUTO=true in .env; without it, "
            "Auto is not offered for the Schwab account",
        ],
    }


BIAS_SHIFT = 0.05


UNTESTED_ROLLS = ("roll_untested", "roll_untested_vertical")


def tested_move(st: dict, spot: float | None, tested_delta: float) -> str | None:
    """Which way the price has gone against a trade: "up" when a short call is tested (at or
    past tested_delta, or in the money), "down" for a short put; the deeper one if both."""
    best, move = -1.0, None
    for x in st["legs"]:
        if x["kind"] != "OPTION" or x["quantity"] >= 0 or x.get("strike") is None:
            continue
        d = abs(x.get("delta") or 0.0)
        itm = spot is not None and (
            spot < x["strike"] if x["put_call"] == "P" else spot > x["strike"]
        )
        if (itm or d >= tested_delta) and (d + (1 if itm else 0)) > best:
            best, move = d + (1 if itm else 0), "up" if x["put_call"] == "C" else "down"
    return move


def steady_tested(
    acts: list,
    st: dict,
    spot: float | None,
    view: str,
    tested_since: float | None,
    now_ts: float,
    settings: dict,
    tested_delta: float,
) -> list:
    """Untested-side rolls, held back: until the side has stayed tested for
    tested_confirm_min, and for good while the trade's view (else the bias) expects the move
    to reverse (bearish with the calls tested, bullish or would own with the puts tested),
    when a notice says so instead."""
    out = []
    for a in acts:
        if a.rule != "tested" or a.kind not in UNTESTED_ROLLS:
            out.append(a)
            continue
        move = tested_move(st, spot, tested_delta)
        against = (move == "up" and view == "bearish") or (
            move == "down" and view in ("bullish", "would_own")
        )
        if against:
            safe = "puts up" if move == "up" else "calls down"
            label = "would own" if view == "would_own" else view
            out.append(
                Action(
                    "tested",
                    "notify",
                    f"The {'calls' if move == 'up' else 'puts'} are tested, but your {label} "
                    f"view expects the move to reverse: holding, not rolling the {safe}",
                )
            )
            continue
        wait = (settings.get("tested_confirm_min") or 0) * 60
        if wait and (tested_since is None or now_ts - tested_since < wait):
            continue  # not tested long enough yet
        out.append(a)
    return out


def untested_target(tested_delta: float, untested_pc: str, bias: str) -> float:
    """The delta to roll the untested side to: the tested side's (re-centring the trade to
    neutral), shifted a little toward a bullish or bearish bias so the roll leaves the trade
    leaning that way. A short put adds long delta, a short call short delta."""
    target = min(tested_delta, 0.5)
    if bias not in ("bullish", "bearish", "would_own"):
        return target
    toward = (untested_pc == "P") == (bias in ("bullish", "would_own"))
    shifted = target + BIAS_SHIFT if toward else target - BIAS_SHIFT
    return round(min(max(shifted, 0.10), 0.5), 4)


def roll_strike(rows: list[dict], side: str, short: dict, settings: dict) -> dict | None:
    """The chain row to roll a short to in the new expiration: as far out of the money as a
    credit allows (a put down, a call up), never closer to the money than its strike now.

    The credit is the new option's mid less the old one's mark, per unit, and must be at least
    the least roll credit set (and above zero). None when no strike pays: the roll then keeps
    the strike, and the least-credit check closes it instead.
    """
    old = short.get("mark")
    if old is None:
        return None
    least = max(settings.get("min_roll_credit", 0.0), 0.01)
    k = short["strike"]
    paying = [
        r
        for r in rows
        if r[side].get("mark") is not None
        and (r["strike"] <= k if side == "put" else r["strike"] >= k)
        and r[side]["mark"] - old >= least - 1e-9
    ]
    if not paying:
        return None
    return (
        min(paying, key=lambda r: r["strike"])
        if side == "put"
        else max(paying, key=lambda r: r["strike"])
    )


def target_limit(st: dict, rules) -> float | None:
    """The net per order unit that closes the trade with its profit target made: negative a
    debit to pay (credit trades), positive a credit to sell for (calendars)."""
    basis = profit_basis(st)
    if basis is None:
        return None
    target_of, opened = basis
    opts = [x for x in st["legs"] if x["kind"] == "OPTION"]
    # Prices are per unit of the order: a 1x2 ratio is one unit of one long and two shorts.
    units = reduce(math.gcd, (abs(int(x["quantity"])) for x in opts), 0) or 1
    return round((profit_target(st, rules) * target_of - opened) / (units * 100), 2)


def profit_basis(st: dict) -> tuple[float, float] | None:
    """(what the target is a share of, the net it was opened for), both in dollars, for the
    trades automanage takes profit on; None for the rest.

    Credit trades: max profit (the credit; for a ratio the width plus the credit). A covered
    call: the call's credit, the shares left out. Calendars and diagonals: the debit paid.
    Debit verticals and long options are not tastylive trades and are left alone.
    """
    n = st["numbers"]
    name, opened = st["name"], n["open_value"]
    if not_tasty(name, opened) or name in NO_TARGET:
        return None
    if name in COVERED_KINDS:
        opt = n.get("option_open_value")
        return (opt, opt) if opt and opt > 0 else None
    mp = n.get("max_profit")
    if n.get("pmcc"):
        # A poor man's covered call or put: a share of its estimated max profit (tastylive's guide).
        return (mp, opened) if mp and mp > 0 and opened < 0 else None
    if name in CALENDARS:
        return (-opened, opened) if opened < 0 else None
    # Ratios and butterflies (debit or credit): a share of the most they can make.
    if opened > 0 or ((name in RATIOS or name in FLIES or name in BOBS) and mp):
        return (mp if mp and mp > 0 else opened, opened)
    return None


def sides(st: dict, kind: str) -> list[list[dict]]:
    """The option legs to act on, split by put and call side when one order would exceed
    four legs (a roll closes and reopens every leg, doubling the count)."""
    opts = [x for x in st["legs"] if x["kind"] == "OPTION"]
    if st["name"] == "Collar" and kind == "close":
        # A collar closes its call alone: the shares and the put (the floor) stay.
        opts = [x for x in opts if x["quantity"] < 0]
    factor = 2 if kind == "roll" else 1
    if len(opts) * factor <= MAX_LEGS:
        return [opts]
    out = []
    for pc in ("P", "C"):
        side = [x for x in opts if x["put_call"] == pc]
        if side and len(side) * factor <= MAX_LEGS:
            out.append(side)
    return out


ROLL_MIN_DTE = 30  # rolls land in 30-45 DTE; 45-70 DTE wins too rarely


def target_expiration(exps: list[dict], current: str, target_dte: int) -> str | None:
    """The expiration a roll goes to: later than the current one, within ROLL_MIN_DTE to
    target_dte days, the monthly nearest the target first, else a weekly in that window
    (the next monthly is often past 45 DTE when the 21 DTE rule fires). None: nothing fits,
    and the trade is closed instead."""
    lo = min(ROLL_MIN_DTE, target_dte)
    later = [e for e in exps if e["date"] > current and lo <= e["dte"] <= target_dte]
    pool = [e for e in later if e["monthly"]] or later
    if not pool:
        return None
    return min(pool, key=lambda e: abs(e["dte"] - target_dte))["date"]


# Running ---------------------------------------------------------------------------------


class AutomationService:
    """Applies automanage to the simulated account's trades."""

    TICK_S = 30

    def __init__(
        self,
        store,
        portfolio,
        broker,
        source,
        preferences,
        notifier,
        submit,
        app_url: str = "",
        clock=lambda: datetime.now(ET),
        account: str = "sim",
        max_level: str = "auto",
        name=None,
    ):
        # The account's name in Schwab, for notifications ("[Joint] Profit target placed").
        self.name = name or (lambda: "Simulated" if account == "sim" else "Live")
        self.store = store
        self.portfolio = portfolio
        self.broker = broker
        self.source = source
        self.preferences = preferences
        self.notifier = notifier
        self.submit = submit  # async (order body dict, place: bool) -> dict
        self.app_url = app_url
        self.clock = clock
        self.account = account
        # The highest level any rule may act at here: live automanage stops at propose.
        self.max_level = max_level
        self.state_key = STATE_KEY if account == "sim" else f"{STATE_KEY}_{account}"
        self.lock = asyncio.Lock()
        self.state: dict | None = None

    # State -----------------------------------------------------------------------------

    async def load(self) -> dict:
        if self.state is None:
            self.state = await self.store.get_setting(self.state_key) or {}
        self.state.setdefault("paused", False)
        # The account's one switch: off (nothing automatic), propose (every rule and the
        # scanner at most propose), auto (each as set under Advanced). Before the switch, a
        # pause was Off and anything else Auto.
        self.state.setdefault("mode", "off" if self.state["paused"] else "auto")
        self.state.setdefault("trades", {})
        self.state.setdefault("proposals", [])
        self.state.setdefault("orders", {})
        self.state.setdefault("log", [])
        self.state.setdefault("counts", {})
        self.state.setdefault("notified", [])
        self.state.setdefault("acted", {})
        return self.state

    async def _save(self) -> None:
        self.state["log"] = self.state["log"][-500:]
        self.state["notified"] = self.state["notified"][-2000:]
        week = time.time() - 7 * 86400
        self.state["acted"] = {k: v for k, v in self.state["acted"].items() if v > week}
        self.state["proposals"] = [
            p for p in self.state["proposals"] if p["status"] == "pending" or p["created_at"] > week
        ]
        await self.store.set_setting(self.state_key, self.state)

    async def settings(self) -> dict:
        return merged_settings(await self.store.get_setting(SETTINGS_KEY))

    def _log(self, trade_id, rule: str | None, text: str, **extra) -> None:
        self.state["log"].append(
            {"at": time.time(), "trade_id": trade_id, "rule": rule, "text": text, **extra}
        )
        log.info("Automation (%s): trade %s %s: %s", self.account, trade_id, rule, text)

    def _refusing(self, tid, on: bool) -> bool:
        """Marks that automanage's order for this trade is being refused (or, with on False,
        no longer). Returns True only the first time, so the reason is logged once and not on
        every pass."""
        marks = self.state.setdefault("refusing", {})
        if not on:
            marks.pop(str(tid), None)
            return False
        fresh = str(tid) not in marks
        marks[str(tid)] = True
        return fresh

    async def set_trade(self, trade_id, enabled: bool | None = None, view=UNSET) -> None:
        """Switches automanage on or off for one trade, and/or sets its view (bullish,
        bearish, neutral; None follows the portfolio bias). The rules come from Settings."""
        if view is not UNSET and view is not None and view not in VIEWS:
            raise ValueError("View: neutral, bullish, bearish or would_own")
        async with self.lock:
            st = await self.load()
            t = st["trades"].setdefault(str(trade_id), {"enabled": False})
            if enabled is not None:
                t["enabled"] = enabled
                self.state.setdefault("refusing", {}).pop(str(trade_id), None)
            if view is not UNSET:
                if view is None:
                    t.pop("view", None)
                else:
                    t["view"] = view
            await self._save()

    def _switch_on(self, tid, view: str | None, play: str | None = None) -> None:
        """Automanage on for a new trade, keeping anything already stored for it. play: an
        earnings play ("earnings:<the session the report reaches the price>"), closed then."""
        t = self.state["trades"].setdefault(str(tid), {})
        t["enabled"] = True
        if view in VIEWS:
            t["view"] = view
        if is_play(play):
            t["play"] = play

    def trade_view(self, tid, rules) -> str:
        """The direction automanage leans this trade's rolls: its own view, else the
        portfolio bias (contrarian counts as neutral here: its view is set per trade)."""
        own = (self.state or {}).get("trades", {}).get(str(tid), {}).get("view")
        if own in VIEWS:
            return own
        bias = getattr(rules, "delta_bias", "neutral")
        return bias if bias in VIEWS else "neutral"

    async def watch_entry(
        self, order: dict, view: str | None = None, play: str | None = None
    ) -> None:
        """An opening order placed from the ticket with "Automanage on fill" ticked: the new
        trade is switched to automanage once it fills. The order itself is left as placed."""
        async with self.lock:
            await self.load()
            self.state["orders"][str(order["id"])] = {
                "trade_id": order.get("trade_id"),
                "rule": "entry",
                "automanage_on_fill": True,
                "placed_at": time.time(),
                "view": view if view in VIEWS else None,
                "play": play if is_play(play) else None,
            }
            self._log(None, "entry", f"Order #{order['id']}: automanage switches on when it fills")
            # Already filled (the simulated account fills at once): switch on now, not on the
            # next pass.
            if self.broker.state:
                self._record_fills()
                self._enable_pending(self.portfolio.snapshot or {})
            await self._save()

    async def entry(self, order_id) -> dict | None:
        """An order's "automanage on fill" (its view and play), if it was placed with it."""
        async with self.lock:
            e = (await self.load())["orders"].get(str(order_id))
            return dict(e) if e and e.get("automanage_on_fill") else None

    async def forget_entry(self, order_id) -> None:
        """A replaced order's "automanage on fill" is dropped; its replacement has its own."""
        async with self.lock:
            st = await self.load()
            e = st["orders"].get(str(order_id))
            if e and e.get("automanage_on_fill"):
                del st["orders"][str(order_id)]
                await self._save()

    async def set_mode(self, mode: str) -> None:
        """The account's switch: off, propose or auto (auto only where orders may go out by
        themselves)."""
        if mode not in MODES:
            raise ValueError("Automation: off, propose or auto")
        if mode == "auto" and self.max_level != "auto":
            raise ValueError(
                "Auto needs LIVE_TRADING=true and LIVE_AUTO=true in .env for a Schwab account"
            )
        async with self.lock:
            st = await self.load()
            if st["mode"] != mode or st["paused"] != (mode == "off"):
                st["mode"] = mode
                st["paused"] = mode == "off"
                self._log(None, None, f"Automation set to {mode.capitalize()} by you")
                await self._save()

    def mode_cap(self) -> str:
        """The highest level anything may act at on this account: the switch, within the
        .env cap."""
        mode = (self.state or {}).get("mode", "auto")
        top = {"off": "off", "propose": "propose"}.get(mode, self.max_level)
        return LEVELS[min(LEVELS.index(top), LEVELS.index(self.max_level))]

    async def set_paused(self, paused: bool, why: str = "by you") -> None:
        async with self.lock:
            st = await self.load()
            if why == "by you":
                # The old pause switch: paused is Off; resumed is back to Auto (or Propose).
                st["mode"] = (
                    "off" if paused else ("auto" if self.max_level == "auto" else "propose")
                )
            if st["paused"] != paused:
                st["paused"] = paused
                self._log(None, None, f"Automation {'paused' if paused else 'resumed'} {why}")
                await self._save()

    async def placed_from_ticket(self, proposal_id: str) -> None:
        """A proposal's order was sent from the order ticket: it is done, and the rule or
        scan that made it does not propose it again."""
        async with self.lock:
            st = await self.load()
            for p in st["proposals"]:
                if p["id"] == proposal_id and p["status"] == "pending":
                    p["status"] = "placed"
                    st.setdefault("acted", {})[p["key"]] = time.time()
                    self._log(p["trade_id"], p["rule"], "Proposal placed by you from the ticket")
            await self._save()

    async def dismiss(self, proposal_id: str) -> None:
        async with self.lock:
            st = await self.load()
            for p in st["proposals"]:
                if p["id"] == proposal_id and p["status"] == "pending":
                    p["status"] = "dismissed"
                    self._log(p["trade_id"], p["rule"], "Proposal dismissed by you")
            await self._save()

    async def view(self, log: bool = True) -> dict:
        st = await self.load()
        settings = await self.settings()
        today = self.clock().date().isoformat()
        return {
            "paused": st["paused"],
            # Auto where orders may not go out by themselves acts as Propose: shown so.
            "mode": "propose" if st["mode"] == "auto" and self.max_level != "auto" else st["mode"],
            "settings": {**settings, "levels": self.levels(settings)},
            "rule_labels": RULES,
            "effective": effective_levels(
                account_levels(settings, self.account),
                "off" if st["paused"] else st["mode"],
                self.max_level,
                self.account,
            ),
            "max_level": self.max_level,
            # The header's Auto switch means something only where orders can go out by
            # themselves: always on the simulated account, on Schwab only with the .env.
            "auto_possible": self.account == "sim" or self.max_level == "auto",
            "auto_why": None
            if self.account == "sim" or self.max_level == "auto"
            else "automatic Schwab orders need LIVE_TRADING=true and LIVE_AUTO=true in .env",
            "account": self.account,
            "trades": st["trades"],
            # The scanner's from an earlier day are left out even before a pass clears them.
            "proposals": [
                p
                for p in st["proposals"]
                if p["status"] == "pending"
                and not (
                    p["rule"] == "scan" and scan_lapsed(p["key"].rsplit(":", 1)[-1], self.clock())
                )
            ],
            "log": st["log"][-150:][::-1] if log else [],
            "orders_today": st["counts"].get(today, 0),
            "in_window": in_window(self.clock(), settings),
            "early_close": early_close(self.clock().astimezone(ET).date()),
            "blocked": self.blocked(),
            "halted": st.get("halted_on") == today,
        }

    # Loop ------------------------------------------------------------------------------

    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Automation tick failed")
            await asyncio.sleep(self.TICK_S)

    async def tick(self) -> list[str]:
        """One pass over every automanaged trade. Returns what was done, for tests."""
        async with self.lock:
            st = await self.load()
            settings = await self.settings()
            done: list[str] = []
            snap = self.portfolio.snapshot or {}
            now = self.clock()
            # The scanner's new trades last for the day they were found: cleared once the
            # date changes, paused or not, in the window or not.
            lapsed = False
            for p in st["proposals"]:
                if (
                    p["status"] == "pending"
                    and p["rule"] == "scan"
                    and scan_lapsed(p["key"].rsplit(":", 1)[-1], now)
                ):
                    p["status"] = "expired"
                    lapsed = True
            if lapsed:
                await self._save()
            if not self.broker.state:
                return done
            # Fills are recorded, and new trades switched on, at any time: paused or not, in
            # the window or not.
            recorded = self._record_fills()
            if self._enable_pending(snap) or recorded:
                await self._save()
            if st["paused"]:
                return done
            # After the trading window, only the expiration-day close still acts, until the
            # market closes.
            expiry_only = not in_window(now, settings) and in_expiry_span(now, settings)
            if snap.get("session") != "open" or not (in_window(now, settings) or expiry_only):
                return done
            quotes_at = (snap.get("data") or {}).get("quotes_at")
            if not quotes_at or time.time() - quotes_at > 90:
                st["paused"] = True
                self._log(None, None, "Automation paused: prices are stale")
                await self._notify(
                    "pause-stale",
                    "Automation paused",
                    "Prices stopped updating, so automation paused itself.",
                )
                await self._save()
                return ["paused: stale"]
            hold = await self._hold(snap, settings, now)
            if hold:
                await self._save()
                return [f"held: {hold}"]
            rules = await self.preferences.rules()
            await self._step_orders(settings, done, only=("expiry",) if expiry_only else None)
            covered, avail, needs = await self._own_cash(snap)
            open_ids = set()
            for u in snap.get("underlyings", []):
                for s in u["strategies"]:
                    tid = s.get("trade_id")
                    if tid is None:
                        continue
                    open_ids.add(str(tid))
                    if not st["trades"].get(str(tid), {}).get("enabled"):
                        continue
                    try:
                        levels = self.levels(settings)
                        ivr = (u.get("ivr") or {}).get("rank")
                        own_today = str(tid) in needs and s["numbers"].get("dte") == 0
                        play = st["trades"].get(str(tid), {}).get("play")
                        acts = decide(
                            {**s, "play": play} if play else s,
                            u["price"],
                            rules,
                            settings,
                            levels,
                            ivr,
                            u.get("earnings"),
                            now,
                            assign_ok=own_today and str(tid) in covered,
                        )
                        if own_today and str(tid) not in covered:
                            # Would own, but the cash is not there: closed as usual, and said why.
                            acts = [
                                Action(
                                    a.rule,
                                    a.kind,
                                    f"Would own {u['symbol']}, but "
                                    f"{needs[str(tid)]:,.0f} is needed and only "
                                    f"{avail.get(str(tid), 0):,.0f} of cash and sweep is "
                                    "free: closed instead, no margin used",
                                )
                                if a.rule == "expiry"
                                else a
                                for a in acts
                            ]
                        t = st["trades"][str(tid)]
                        if any(f["kind"] == "tested" for f in s["flags"]):
                            t.setdefault("tested_since", now.timestamp())
                        else:
                            t.pop("tested_since", None)
                        acts = steady_tested(
                            acts,
                            s,
                            u["price"],
                            self.trade_view(tid, rules),
                            t.get("tested_since"),
                            now.timestamp(),
                            settings,
                            rules.tested_delta,
                        )
                        if expiry_only:
                            acts = [a for a in acts if a.rule == "expiry"]
                        for action in acts:
                            await self._handle(
                                s, u, action, levels[action.rule], settings, rules, done
                            )
                    except Exception as e:
                        # One trade failing must not stop automanage on the rest: said once on
                        # that trade's history, and in the server log.
                        log.exception("Automation (%s): trade %s failed", self.account, tid)
                        if self._refusing(f"{tid}:error", True):
                            self._log(
                                tid,
                                None,
                                f"Automanage hit an error on this trade and skipped it: "
                                f"{type(e).__name__}: {e}. The other trades go on.",
                            )
                    else:
                        self._refusing(f"{tid}:error", False)
            # Proposals for trades that have closed no longer apply (the scanner's own are
            # cleared by date, above).
            for p in st["proposals"]:
                if p["status"] == "pending" and p["rule"] != "scan":
                    if p["trade_id"] not in open_ids:
                        p["status"] = "expired"
            await self._save()
            return done

    def blocked(self) -> str | None:
        """Why nothing may be placed automatically right now: paused, stopped for the day by
        the loss limit, or held while the Schwab sign-in is about to lapse."""
        st = self.state or {}
        if st.get("paused"):
            return "automation is paused"
        if st.get("halted_on") == self.clock().date().isoformat():
            return "stopped for the day: the daily loss limit was reached"
        days = ((self.portfolio.snapshot or {}).get("connection") or {}).get("expires_in_days")
        if days is not None and days < 1:
            return "the Schwab sign-in has less than a day left"
        return None

    async def _hold(self, snap: dict, settings: dict, now: datetime) -> str | None:
        """Checks the daily loss limit and the sign-in, once per tick. Returns a reason to act
        on nothing this tick, or None."""
        st = self.state
        today = now.date().isoformat()
        nl = (snap.get("account") or {}).get("net_liq")
        start = st.get("day_start") or {}
        if nl and start.get("day") != today:
            st["day_start"] = start = {"day": today, "net_liq": nl}
        limit = settings.get("daily_loss_limit") or 0
        if st.get("halted_on") == today:
            return "daily loss limit"
        if limit and nl and start.get("net_liq"):
            loss = start["net_liq"] - nl
            if loss > limit * start["net_liq"]:
                st["halted_on"] = today
                self._log(
                    None,
                    None,
                    f"Automation stopped for the day: net liq down {loss:,.0f} "
                    f"({loss / start['net_liq']:.1%}), over the {limit:.1%} daily loss limit",
                )
                await self._notify(
                    f"loss-limit:{today}",
                    "Automation stopped for the day",
                    f"Net liq is down {loss / start['net_liq']:.1%} today, over the "
                    f"{limit:.1%} daily loss limit. It starts again tomorrow.",
                )
                return "daily loss limit"
        days = (snap.get("connection") or {}).get("expires_in_days")
        if days is not None and days < 1:
            if await self._notify(
                f"signin-hold:{today}",
                "Automation on hold",
                "The Schwab sign-in has less than a day left, so automation is holding until "
                "you sign in again (Settings).",
            ):
                self._log(None, None, "Automation on hold: the Schwab sign-in is about to lapse")
            return "sign-in"
        return None

    def levels(self, settings: dict) -> dict:
        """This account's levels. The cap is only a safety net: without LIVE_AUTO the
        Settings page never offers Auto for the Schwab account."""
        own = account_levels(settings, self.account)
        cap = LEVELS.index(self.max_level)
        if (self.state or {}).get("mode") == "propose":
            cap = min(cap, LEVELS.index("propose"))
        return {r: LEVELS[min(LEVELS.index(lv), cap)] for r, lv in own.items()}

    def _working(self, trade_id) -> list[dict]:
        return [
            o
            for o in (self.broker.state or {}).get("orders", [])
            if o["status"] == "WORKING" and str(o["trade_id"]) == str(trade_id)
        ]

    async def _handle(self, s, u, action: Action, level: str, settings, rules, done) -> None:
        tid = s["trade_id"]
        key = f"{tid}:{action.rule}:{s['numbers']['expiration']}:{s.get('rolls', 0)}"
        if action.kind == "notify":
            if await self._notify(f"auto:{key}", f"{u['symbol']} {s['name']}", action.reason):
                self._log(tid, action.rule, f"Notified: {action.reason}")
                done.append(f"notify {action.rule}")
            return
        if action.kind == "target":
            await self._ensure_target(s, u, rules, done)
            return
        if action.kind.startswith("roll_untested"):
            made = self.state.setdefault("untested", {}).get(
                f"{tid}:{s['numbers']['expiration']}", 0
            )
            if made >= settings.get("max_untested_rolls", 2):
                if await self._notify(
                    f"untested-cap:{tid}:{s['numbers']['expiration']}",
                    f"{u['symbol']} {s['name']}",
                    f"Still tested after {made} untested-side rolls this expiration; "
                    "no more rolls until the DTE rule acts",
                ):
                    self._log(tid, action.rule, "Untested-side roll limit reached; notified")
                return
        # Close, roll and roll-untested act once per key (trade, rule, expiration, rolls),
        # and only when no automatic order is already working on the trade.
        if self._busy(tid):
            return
        acted = self.state.setdefault("acted", {})
        if key in acted:
            return
        existing = next((p for p in self.state["proposals"] if p["key"] == key), None)
        if existing is not None:
            if (
                existing["status"] == "pending"
                and existing.get("due_at")
                and time.time() >= existing["due_at"]
            ):
                existing["status"] = "placed"
                acted[key] = time.time()
                if await self._place_all(tid, action, existing["bodies"], settings, done) == "wide":
                    existing["status"] = "pending"
                    acted.pop(key, None)
            return
        bodies = await self._bodies(s, u, action, settings)
        if (
            bodies
            and action.kind.startswith("roll")
            and all(b.get("intent") == "close" for b in bodies)
        ):
            lo = min(ROLL_MIN_DTE, settings["roll_target_dte"])
            action = Action(
                action.rule,
                "close",
                f"{action.reason}; no expiration {lo}-{settings['roll_target_dte']} DTE to "
                "roll to, so closing instead",
            )
        if not bodies:
            if await self._notify(
                f"auto-none:{key}",
                f"{u['symbol']} {s['name']}",
                f"{action.reason}, but no order could be built",
            ):
                self._log(tid, action.rule, f"{action.reason}; no order could be built")
            return
        grace = int(settings.get("grace_minutes") or 0)
        if level == "propose" or (level == "auto" and grace):
            due = time.time() + grace * 60 if level == "auto" else None
            self.state["proposals"].append(
                {
                    "id": f"p{int(time.time() * 1000)}{len(self.state['proposals'])}",
                    "key": key,
                    "trade_id": str(tid),
                    "rule": action.rule,
                    "kind": action.kind,
                    "underlying": u["symbol"],
                    "strategy": s["name"],
                    "reason": action.reason,
                    "bodies": bodies,
                    "status": "pending",
                    "created_at": time.time(),
                    "due_at": due,
                }
            )
            self._log(
                tid,
                action.rule,
                f"Proposed: {action.reason}"
                + (f" (placing in {grace} min unless dismissed)" if due else ""),
            )
            await self._notify(
                f"prop:{key}",
                f"{u['symbol']} {s['name']}",
                f"Proposed: {action.reason}. Open the app to review.",
            )
            done.append(f"propose {action.rule}")
            return
        if level == "auto":
            acted[key] = time.time()
            if await self._place_all(tid, action, bodies, settings, done) == "wide":
                acted.pop(key, None)  # tried again on a later tick

    def _busy(self, tid) -> bool:
        return any(
            self.state["orders"].get(str(o["id"]), {}).get("rule") not in (None, "profit", "entry")
            for o in self._working(tid)
        )

    async def accept(self, proposal_id: str) -> list[str]:
        """Places a pending proposal now, at mid, stepping like an automatic order."""
        async with self.lock:
            st = await self.load()
            p = next((x for x in st["proposals"] if x["id"] == proposal_id), None)
            if p is None or p["status"] != "pending":
                raise ValueError("That proposal is no longer pending")
            if self._busy(p["trade_id"]):
                raise ValueError("An automatic order is already working on this trade")
            settings = await self.settings()
            done: list[str] = []
            p["status"] = "placed"
            st.setdefault("acted", {})[p["key"]] = time.time()
            self._log(p["trade_id"], p["rule"], "Proposal accepted by you")
            await self._place_all(
                p["trade_id"],
                Action(p["rule"], p.get("kind", "close"), p["reason"]),
                p["bodies"],
                settings,
                done,
                manual=True,
                automanage=p.get("automanage", False),
                view=p.get("view"),
                play=p.get("play"),
            )
            await self._save()
            return done

    async def _place_all(
        self,
        tid,
        action,
        bodies,
        settings,
        done,
        manual=False,
        automanage=False,
        view=None,
        play=None,
    ) -> str | None:
        """Places each body at mid. Returns "wide" when an automatic order was skipped for
        its bid/ask spread, so the caller can try again later."""
        today = self.clock().date().isoformat()
        if bodies and not await self._clear_targets(tid, action.rule):
            return
        for body in bodies:
            if not manual and self.state["counts"].get(today, 0) >= settings["daily_cap"]:
                self.state["paused"] = True
                self._log(None, None, "Automation paused: daily order cap reached")
                await self._notify(
                    f"cap:{today}",
                    "Automation paused",
                    f"The daily cap of {settings['daily_cap']} automatic orders was reached.",
                )
                return
            try:
                preview = await self.submit({**body, "limit_net": None}, False)
                if preview["errors"]:
                    raise ValueError("; ".join(preview["errors"]))
                mid = preview["prices"]["mid"]
                natural = preview["prices"]["natural"]
                far = preview["prices"].get("far")
                if not manual and mid is not None and natural is not None and far is not None:
                    spread = abs(far - natural)
                    cap = settings.get("max_order_spread", 0.25)
                    if spread > 0.10 + 1e-9 and spread > cap * abs(mid) + 1e-9:
                        self._log(
                            tid,
                            action.rule,
                            f"Skipped for now: bid/ask {spread:.2f} is wider than "
                            f"{cap:.0%} of the {abs(mid):.2f} mid; trying again later",
                        )
                        await self._notify(
                            f"wide:{tid}:{action.rule}:{today}",
                            "Automatic order waiting",
                            f"{action.reason}, but the bid/ask ({spread:.2f}) is too wide "
                            "for now; it will try again.",
                        )
                        return "wide"
                if body.get("_max_debit") is not None:
                    # Buying the guts costs a debit; only up to their in-the-money value plus a
                    # little.
                    if mid is None or -mid > body["_max_debit"] + 1e-9:
                        cost = "unknown" if mid is None else f"{-mid:.2f}"
                        self._log(
                            tid,
                            action.rule,
                            f"Guts to wings would cost {cost}, over the "
                            f"{body['_max_debit']:.2f} limit; not placed",
                        )
                        await self._notify(
                            f"guts-cost:{tid}:{today}",
                            "Guts to wings too dear",
                            f"It would cost {cost} a unit, over the {body['_max_debit']:.2f} "
                            "limit (the in-the-money value plus your allowance).",
                        )
                        return
                elif (
                    body["intent"] == "roll"
                    and mid is not None
                    and mid < settings["min_roll_credit"]
                ):
                    # No roll for the credit wanted: close the same contracts instead.
                    self._log(
                        tid,
                        action.rule,
                        f"Roll would be {mid:+.2f}, below the {settings['min_roll_credit']:.2f} "
                        "minimum credit; closing instead",
                    )
                    body = {
                        **body,
                        "intent": "close",
                        "legs": [x for x in body["legs"] if x["effect"] == "close"],
                    }
                    preview = await self.submit({**body, "limit_net": None}, False)
                    if preview["errors"]:
                        raise ValueError("; ".join(preview["errors"]))
                    mid = preview["prices"]["mid"]
                    natural = preview["prices"]["natural"]
                if mid is None:
                    raise ValueError("No quotes for these contracts")
                order = await self.submit({**body, "limit_net": mid}, True)
            except ValueError as e:
                self.state["trades"].setdefault(str(tid), {})["enabled"] = False
                self._log(
                    tid,
                    action.rule,
                    f"Stopped: the order was refused ({e}). "
                    "Automanage switched off for this trade.",
                )
                await self._notify(f"refused:{tid}:{today}", "Automatic order refused", str(e))
                return
            self.state["counts"][today] = self.state["counts"].get(today, 0) + 1
            if action.kind.startswith("roll_untested"):
                exp_key = body.get("_expiration")
                if exp_key:
                    k = f"{tid}:{exp_key}"
                    u = self.state.setdefault("untested", {})
                    u[k] = u.get(k, 0) + 1
            self.state["orders"][str(order["id"])] = {
                "trade_id": str(tid),
                "rule": action.rule,
                "body": body,
                "mid": mid,
                "natural": natural,
                "placed_at": time.time(),
                "stepped_at": time.time(),
                # A new trade from the scanner: switch automanage on once it fills.
                "automanage_on_fill": automanage,
                "view": view,
                "play": play,
            }
            self._log(
                tid,
                action.rule,
                f"Placed order #{order['id']} at {mid:.2f} "
                f"({'credit' if mid > 0 else 'debit'}): {action.reason}",
                order_id=order["id"],
            )
            await self._notify(
                f"placed:{order['id']}",
                "Automatic order placed",
                f"{action.reason}. Order #{order['id']}.",
            )
            done.append(f"place {action.rule}")

    async def _clear_targets(self, tid, rule) -> bool:
        """A close or roll cannot go in while the resting profit target holds the same
        contracts (Schwab refuses a second closing order), so the target is cancelled first
        and put back by the next tick if the trade is still there. False: it could not be
        cancelled, so nothing is placed this time and the rule tries again."""
        for o in self._working(tid):
            info = self.state["orders"].get(str(o["id"]), {})
            if info.get("rule") != "profit":
                continue
            try:
                await self.broker.cancel(o["id"])
            except Exception as e:  # noqa: BLE001 - any failure leaves the target in place
                self._log(tid, rule, f"Could not cancel the resting profit target #{o['id']}: {e}")
                return False
            self.state["orders"].pop(str(o["id"]), None)
            self._log(
                tid,
                rule,
                f"Profit target #{o['id']} cancelled to make room for the {rule} order",
            )
        return True

    async def _ensure_target(self, s, u, rules, done) -> None:
        """Keeps one GTC closing order resting at the profit target: the net that closes the
        trade with the target share of its basis made (see profit_basis)."""
        tid = s["trade_id"]
        limit = target_limit(s, rules)
        if limit is None:
            return
        if len(sides(s, "close")) > 1:
            return  # one net target cannot be split across two orders without paying it twice
        working = self._working(tid)
        if self._busy(tid):
            return  # another automatic order is working on this trade
        targets = [o for o in working if o["intent"] == "close" and o["duration"] == "GTC"]
        if targets and all(abs(o["limit_net"] - limit) < 0.005 for o in targets):
            self._refusing(tid, False)
            return
        for legs in sides(s, "close"):
            body = {
                "account": self.account,
                "intent": "close",
                "trade_id": tid,
                "duration": "GTC",
                "limit_net": limit,
                "legs": [
                    {"symbol": x["symbol"], "quantity": -int(x["quantity"]), "effect": "close"}
                    for x in legs
                ],
            }
            try:
                order = await self.submit(body, True)
            except ValueError as e:
                # Tried again every pass, so logged once, on the trade's history.
                if self._refusing(tid, True):
                    self._log(tid, "profit", f"Profit target order refused: {e}")
                return
            self._refusing(tid, False)
            self.state["orders"][str(order["id"])] = {
                "trade_id": str(tid),
                "rule": "profit",
                "body": body,
                "mid": limit,
                "natural": limit,
                "placed_at": time.time(),
                "stepped_at": time.time(),
            }
            self._log(
                tid,
                "profit",
                f"Profit target order #{order['id']} resting at {abs(limit):.2f} "
                f"{'credit' if limit > 0 else 'debit'} "
                f"({round(profit_target(s, rules) * 100)}% target)",
                order_id=order["id"],
            )
            done.append("target")

    async def _own_cash(self, snap: dict) -> tuple[set, dict, dict]:
        """Would own trades with a short put in the money: what assignment would cost, which
        of them the account's cash and sweep cover (shared out, never counting the same
        dollars twice, never margin), and a notification the first time one is not covered,
        so there is time to add cash."""
        needs: dict[str, float] = {}
        names: dict[str, str] = {}
        for u in snap.get("underlyings", []):
            for x in u["strategies"]:
                tid = x.get("trade_id")
                t = self.state["trades"].get(str(tid), {}) if tid is not None else {}
                if not t.get("enabled") or t.get("view") != "would_own":
                    continue
                price = u.get("price")
                itm = price is not None and any(
                    leg["kind"] == "OPTION"
                    and leg["put_call"] == "P"
                    and leg["quantity"] < 0
                    and leg["strike"] is not None
                    and price < leg["strike"]
                    for leg in x["legs"]
                )
                if itm:
                    needs[str(tid)] = cash_mod.put_cost(x)
                    names[str(tid)] = u["symbol"]
        free = cash_mod.free_cash(snap.get("account"))
        covered, avail = cash_mod.allot(free, list(needs.items()))
        for tid, need in needs.items():
            if tid not in covered:
                await self._notify(
                    f"own-cash:{tid}",
                    f"{names[tid]}: not enough cash to be assigned",
                    f"Your Would own put is in the money. Assignment needs {need:,.0f}; "
                    f"{avail.get(tid, 0):,.0f} of cash and sweep is free. Without more cash it "
                    "will be closed on expiration day rather than bought on margin.",
                )
        return covered, avail, needs

    def _record_fills(self) -> bool:
        """Forgets automatic orders that are no longer working, logging fills; a filled order
        ticked "Automanage on fill" queues its new trade to be switched on (_enable_pending).
        An entry order not seen at the broker yet is kept a while, in case its list lags.
        Returns whether anything changed."""
        changed = False
        for oid, info in list(self.state["orders"].items()):
            order = next((o for o in self.broker.state["orders"] if str(o["id"]) == oid), None)
            if order is not None and order["status"] == "WORKING":
                continue
            if order is None and info["rule"] == "entry":
                if time.time() - info.get("placed_at", time.time()) < 2 * 86400:
                    info.setdefault("placed_at", time.time())
                    continue
            self.state["orders"].pop(oid)
            changed = True
            if order is None or order["status"] != "FILLED":
                continue
            known = order.get("trade_id")
            if (
                info.get("automanage_on_fill")
                and self.account == "sim"
                and known is not None
                and not str(known).startswith("new:")
            ):
                # The simulated account names the trade on the order itself.
                self._switch_on(known, info.get("view"), info.get("play"))
                self._log(known, info["rule"], "New trade filled; automanage on")
            elif info.get("automanage_on_fill"):
                opened = [
                    x["symbol"]
                    for x in order.get("legs", [])
                    if x.get("effect", "open") == "open" or order.get("intent") == "open"
                ]
                self.state.setdefault("enable_pending", {})[oid] = {
                    "symbols": sorted(set(opened)),
                    "at": time.time(),
                    "rule": info["rule"],
                    "view": info.get("view"),
                    "play": info.get("play"),
                }
            if order.get("intent") == "close" and info["rule"] not in ("entry", None):
                # Which rule closed the trade, for the Dashboard's Closed by breakdown.
                self.state.setdefault("closed_by", {})[str(info["trade_id"])] = info["rule"]
            fill = order.get("fill_net")
            self._log(
                info["trade_id"],
                info["rule"],
                f"Order #{oid} filled"
                + (
                    f" at {abs(fill):.2f} {'credit' if fill > 0 else 'debit'}"
                    if fill is not None
                    else ""
                ),
                order_id=order["id"],
            )
        return changed

    def _enable_pending(self, snap: dict) -> bool:
        """Switches automanage on for new trades from fills queued by _record_fills, once the
        positions show them: the trade holding the order's legs, whatever its ID (a Schwab
        trade can be filed under an earlier one it was linked to). Gives up after 3 days."""
        pending = self.state.get("enable_pending") or {}
        changed = False
        for oid, p in list(pending.items()):
            want = set(p["symbols"])
            # The trades holding the order's legs (usually one; legs grouped by shape can
            # split across two).
            found, held = [], set()
            for u in snap.get("underlyings", []):
                for x in u["strategies"]:
                    have = {leg["symbol"] for leg in x["legs"]} & want
                    if x.get("trade_id") is not None and have:
                        found.append(str(x["trade_id"]))
                        held |= have
            if want and held == want:
                for tid in found:
                    self._switch_on(tid, p.get("view"), p.get("play"))
                    self._log(tid, p["rule"], f"New trade filled (order #{oid}); automanage on")
                pending.pop(oid)
                changed = True
            elif time.time() - p["at"] > 3 * 86400:
                pending.pop(oid)
                self._log(
                    None,
                    p["rule"],
                    f"Order #{oid}: its trade never showed; automanage not switched on",
                )
                changed = True
        return changed

    async def _step_orders(
        self, settings: dict, done: list[str], only: tuple[str, ...] | None = None
    ) -> None:
        """Moves working automatic orders a step toward natural, up to the concession cap.
        With only, just those rules' orders move (fills are still recorded for all)."""
        every = settings["step_minutes"] * 60
        step = settings["step_cents"] / 100
        self._record_fills()
        for oid, info in list(self.state["orders"].items()):
            order = next((o for o in self.broker.state["orders"] if str(o["id"]) == oid), None)
            if order is None or order["status"] != "WORKING":
                continue
            if info["rule"] in ("profit", "entry"):
                continue  # resting orders: never repriced
            if only is not None and info["rule"] not in only:
                continue
            if time.time() - info["stepped_at"] < every:
                continue
            mid, natural = info["mid"], info["natural"]
            floor = (
                mid - settings["max_concession"] * (mid - natural)
                if natural is not None
                else mid - 0.10
            )
            new = round(order["limit_net"] - step, 2)
            if new < floor - 1e-9:
                await self.broker.cancel(order["id"])
                self.state["orders"].pop(oid)
                self._log(
                    info["trade_id"],
                    info["rule"],
                    f"Order #{oid} not filled after stepping to the limit; cancelled",
                )
                await self._notify(
                    f"nofill:{oid}",
                    "Automatic order not filled",
                    f"Order #{oid} reached its price limit without filling and was cancelled.",
                )
                done.append(f"cancel {oid}")
                continue
            try:
                placed = await self.submit({**info["body"], "limit_net": new}, True)
            except ValueError as e:
                self._log(info["trade_id"], info["rule"], f"Could not reprice #{oid}: {e}")
                continue
            self.state["orders"].pop(oid)
            self.state["orders"][str(placed["id"])] = {**info, "stepped_at": time.time()}
            self._log(
                info["trade_id"],
                info["rule"],
                f"Repriced #{oid} to {new:.2f} as #{placed['id']}",
                order_id=placed["id"],
            )
            done.append(f"step {oid}")

    async def _bodies(self, s, u, action: Action, settings: dict) -> list[dict]:
        tid = s["trade_id"]
        base = {"account": self.account, "trade_id": tid, "duration": "DAY"}
        if action.kind == "close":
            return [
                {
                    **base,
                    "intent": "close",
                    "legs": [
                        {"symbol": x["symbol"], "quantity": -int(x["quantity"]), "effect": "close"}
                        for x in legs
                    ],
                }
                for legs in sides(s, "close")
            ]
        if action.kind in ("roll", "roll_puts", "roll_calls"):
            exps = chain_mod.expirations(
                await self.source.expirations(u["symbol"]), self.clock().date()
            )
            until = s["numbers"].get("cover_until")
            if until:
                # On a ZEBRA: never past the ZEBRA's expiration.
                exps = [e for e in exps if e["date"] <= until]
            target = target_expiration(
                exps, s["numbers"]["expiration"], settings["roll_target_dte"]
            )
            if target is None:
                # No expiration in the roll window: close what would have rolled.
                only = {"roll_puts": "P", "roll_calls": "C"}.get(action.kind)
                groups = (
                    [[x for x in s["legs"] if x["kind"] == "OPTION" and x["put_call"] == only]]
                    if only
                    else sides(s, "close")
                )
                return [
                    {
                        **base,
                        "intent": "close",
                        "legs": [
                            {
                                "symbol": x["symbol"],
                                "quantity": -int(x["quantity"]),
                                "effect": "close",
                            }
                            for x in legs
                        ],
                    }
                    for legs in groups
                    if legs
                ]
            chain = chain_mod.chain_rows(
                await self.source.option_chain(
                    u["symbol"],
                    date.fromisoformat(target),
                    date.fromisoformat(target),
                    strike_count=None,
                )
                or {}
            )
            out = []
            only = {"roll_puts": "P", "roll_calls": "C"}.get(action.kind)
            groups = (
                [[x for x in s["legs"] if x["kind"] == "OPTION" and x["put_call"] == only]]
                if only
                else sides(s, "roll")
            )
            for legs in groups:
                body_legs = []
                for x in legs:
                    side = "call" if x["put_call"] == "C" else "put"
                    rows = [r for r in chain["rows"] if r[side] and r[side].get("symbol")]
                    if not rows:
                        return []
                    row = min(rows, key=lambda r: abs(r["strike"] - x["strike"]))
                    further = (
                        action.rule == "tested"
                        and s["name"] in ("Short put", "Short call")
                        and settings.get("single_roll_strike") == "further"
                    )
                    if (only or further) and x["quantity"] < 0:
                        row = roll_strike(rows, side, x, settings) or row
                    body_legs.append(
                        {"symbol": x["symbol"], "quantity": -int(x["quantity"]), "effect": "close"}
                    )
                    body_legs.append(
                        {
                            "symbol": row[side]["symbol"],
                            "quantity": int(x["quantity"]),
                            "effect": "open",
                        }
                    )
                out.append({**base, "intent": "roll", "legs": body_legs})
            return out
        if action.kind in ("roll_untested", "roll_untested_vertical"):
            return await self._untested_bodies(s, u, action, settings, base)
        if action.kind == "guts_to_wings":
            return await self._guts_bodies(s, u, settings, base)
        return []

    async def _guts_bodies(self, s, u, settings: dict, base: dict) -> list:
        """Closes the guts (an inverted strangle, a straddle, or a narrow strangle deeply
        tested) and sells a new strangle at the wings delta in the same expiration, as one
        four-leg order. The guts can never be worth less than their in-the-money value (for an
        inverted strangle, at least the inversion width), so the order may pay up to that
        value plus the set allowance."""
        shorts = [x for x in s["legs"] if x["kind"] == "OPTION" and x["quantity"] < 0]
        put = next((x for x in shorts if x["put_call"] == "P"), None)
        call = next((x for x in shorts if x["put_call"] == "C"), None)
        if not put or not call or put["quantity"] != call["quantity"]:
            return []
        exp = date.fromisoformat(put["expiration"])
        chain = chain_mod.chain_rows(
            await self.source.option_chain(u["symbol"], exp, exp, strike_count=None) or {}
        )
        target = settings.get("wings_delta", 0.16)

        def pick(side):
            rows = [r for r in chain["rows"] if r[side] and r[side].get("delta") is not None]
            return min(rows, key=lambda r: abs(abs(r[side]["delta"]) - target)) if rows else None

        new_put, new_call = pick("put"), pick("call")
        if not new_put or not new_call or new_put["strike"] >= new_call["strike"]:
            return []
        if {new_put["put"]["symbol"], new_call["call"]["symbol"]} & {put["symbol"], call["symbol"]}:
            return []
        n = int(put["quantity"])
        worth = intrinsic(u.get("price"), put, call)
        return [
            {
                **base,
                "intent": "roll",
                "legs": [
                    {"symbol": put["symbol"], "quantity": -n, "effect": "close"},
                    {"symbol": call["symbol"], "quantity": -n, "effect": "close"},
                    {"symbol": new_put["put"]["symbol"], "quantity": n, "effect": "open"},
                    {"symbol": new_call["call"]["symbol"], "quantity": n, "effect": "open"},
                ],
                "_max_debit": round(worth + settings.get("guts_extra_debit", 0.25), 2),
            }
        ]

    async def _untested_bodies(self, s, u, action: Action, settings: dict, base: dict) -> list:
        """Rolls the untested side closer for a credit: a strangle's untested short, or an
        iron condor's untested vertical at the same width. The target is the tested side's
        delta (re-centring the trade) or the fixed tested delta, and the untested short never
        crosses the tested strike unless going inverted is allowed."""
        opts = [x for x in s["legs"] if x["kind"] == "OPTION"]
        shorts = [x for x in opts if x["quantity"] < 0]
        if len(shorts) != 2 or any(x["delta"] is None for x in shorts):
            return []
        untested = min(shorts, key=lambda x: abs(x["delta"]))
        tested = next(x for x in shorts if x is not untested)
        rules = await self.preferences.rules()
        if settings.get("untested_target", "match") == "match":
            target = untested_target(
                abs(tested["delta"]), untested["put_call"], self.trade_view(s["trade_id"], rules)
            )
        else:
            target = rules.tested_delta
        exp = date.fromisoformat(untested["expiration"])
        chain = chain_mod.chain_rows(
            await self.source.option_chain(u["symbol"], exp, exp, strike_count=None) or {}
        )
        side = "call" if untested["put_call"] == "C" else "put"
        rows = {r["strike"]: r for r in chain["rows"] if r[side] and r[side].get("symbol")}
        cands = [r for r in rows.values() if r[side]["delta"] is not None]
        if not settings.get("allow_inverted"):
            cands = [
                r
                for r in cands
                if (
                    r["strike"] <= tested["strike"]
                    if side == "put"
                    else r["strike"] >= tested["strike"]
                )
            ]
        if not cands:
            return []
        best = min(cands, key=lambda r: abs(abs(r[side]["delta"]) - target))
        if best[side]["symbol"] == untested["symbol"]:
            return []
        n = int(untested["quantity"])
        legs = [
            {"symbol": untested["symbol"], "quantity": -n, "effect": "close"},
            {"symbol": best[side]["symbol"], "quantity": n, "effect": "open"},
        ]
        if action.kind == "roll_untested_vertical":
            long_leg = next(
                (x for x in opts if x["quantity"] > 0 and x["put_call"] == untested["put_call"]),
                None,
            )
            if long_leg is None:
                return []
            width = abs(untested["strike"] - long_leg["strike"])
            k = best["strike"] - width if side == "put" else best["strike"] + width
            wing = rows.get(k)
            if wing is None:
                return []  # no strike at the same width
            m = int(long_leg["quantity"])
            legs += [
                {"symbol": long_leg["symbol"], "quantity": -m, "effect": "close"},
                {"symbol": wing[side]["symbol"], "quantity": m, "effect": "open"},
            ]
        return [{**base, "intent": "roll", "legs": legs, "_expiration": s["numbers"]["expiration"]}]

    async def _notify(self, key: str, title: str, message: str) -> bool:
        """Sends a notification once per key. Returns whether it was new."""
        if key in self.state["notified"]:
            return False
        self.state["notified"].append(key)
        if self.notifier is not None and self.notifier.enabled:
            try:
                prefix = f"[{self.name()}]"
                await self.notifier.send(f"{prefix} {title}", message, self.app_url)
            except Exception as e:
                log.warning("Automation notification failed: %s", e)
        return True
