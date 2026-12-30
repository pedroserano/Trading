"""The capital allocator for the core stock lens (docs/CORE-PLAN.md section 5).

One pool of money, three sleeves. Reserve (T-bills or a money fund) is a share of net liq.
Options keeps the buying power its open trades hold plus room for new ones. Whatever is left is
Core's base equity E; with a leverage target L, Core's gross stock target is G = L x E.

This module only works the numbers out and warns. It places nothing and changes no options rule:
until Core Stocks buys exist, it is a read-only view. Every figure marked "modelled" is the
app's own
estimate, never a broker requirement; where the plan says Schwab's number is needed (a box
spread's buying power), the allocator treats it as unknown and keeps boxes off.
"""

import re

from . import analytics

KEY = "core_settings"  # {account key: {field: value}}

# Defaults that are the app's own choices (marked in CORE-PLAN.md section 11), by margin type.
MARGIN_DEFAULTS = {
    "reg_t": {"reserve_pct": 0.15, "max_leverage": 1.25},
    "pm": {"reserve_pct": 0.05, "max_leverage": 1.50},
}
DEFAULTS = {
    "enabled": False,  # nothing in the Core Stocks acts until this is on
    "leverage_target": 1.0,
    "min_options_reserve_pct": 0.10,  # least options headroom, share of net liq
    "pm_floor": 150000.0,  # equity floor under portfolio margin (Schwab keeps PM at 100,000)
    "pm_warning_buffer": 0.10,  # warn when stress equity is within this share of the floor
    "name_no_buy_pct": 0.10,  # no new buying in a name above this share of net liq
    "name_hard_pct": 0.15,  # a name above this share of net liq is proposed for trimming
    "stress_drop": 0.40,  # the market fall modelled
    "stress_beta": 0.75,  # how much of it the core stocks take (low-beta stocks)
    "names_min": 10,  # Klarman: 10 to 15 best ideas
    "names_max": 15,
    "bear_trigger": 0.20,  # the S&P 500 this far below its high pauses Core Stocks buying
    "bear_resume_spread": 0.04,  # ...until a top stock's FCF yield is the Treasury plus this
    "rebalance_days": 90,  # how often a Notify account has the ranking read again
    "core_level": "off",  # off or notify (every order is placed by you, so there is no auto)
    "reserve_symbol": "SGOV",  # the T-bill or money fund that is the Reserve sleeve
    "index_enabled": False,  # hold part of Core in a broad index fund (plan section 5.3)
    "index_symbol": "VOO",
    "index_share": 1.0,  # share of Core's stock target the fund takes when on
    "index_fallback": True,  # a small account that cannot fund 10 names uses the fund
    "index_rotate": False,  # propose selling fund shares to fund stock buys (off by default)
    "box_enabled": False,  # portfolio margin only; stays off until a requirement is measured
    "box_requirement": None,  # buying power a box takes, dollars, once measured (phase 0)
    "box_width": 100,  # SPX points between a box's strikes: 100 is $10,000 a box
    "box_max_spread": 0.005,  # most a box may cost over the Treasury yield, a year's rate
    "box_nlv_includes": True,  # Schwab's net liq already counts the box debt (to be checked)
}

# (key, label, low, high, kind, unit, note)
FIELDS = [
    (
        "box_width",
        "Box width (SPX points)",
        10,
        1000,
        "int",
        "points",
        "100 points is $10,000 a box.",
    ),
    (
        "box_max_spread",
        "Most a box may cost over the Treasury",
        0.0,
        0.03,
        "percent",
        "points",
        "Borrowing at more than the 10-year Treasury plus this is not proposed. Default 0.5.",
    ),
    ("reserve_pct", "Reserve (T-bills or money fund)", 0.0, 0.5, "percent", "% of net liq", ""),
    (
        "leverage_target",
        "Leverage target",
        1.0,
        1.5,
        "float",
        "× equity",
        "Gross stock exposure over Core's base equity. 1.0 is no leverage.",
    ),
    (
        "min_options_reserve_pct",
        "Least room kept for options",
        0.0,
        0.8,
        "percent",
        "% of net liq",
        "Core Stocks never takes the buying power options may need; the larger of this and the "
        "room "
        "under the VIX ceiling is kept.",
    ),
    (
        "pm_floor",
        "Portfolio margin equity floor",
        100000.0,
        10000000.0,
        "float",
        "$",
        "Schwab needs $100,000 to keep portfolio margin ($125,000 to open). Nothing that opens "
        "risk is proposed if modelled stress equity would fall below this.",
    ),
    (
        "pm_warning_buffer",
        "Warn when stress equity is within",
        0.0,
        1.0,
        "percent",
        "of the floor",
        "",
    ),
    (
        "name_no_buy_pct",
        "No new buying in a name above",
        0.01,
        1.0,
        "percent",
        "% of net liq",
        "Leverage magnifies concentration, and Schwab can call it the same day, so caps are in "
        "net liq terms.",
    ),
    ("name_hard_pct", "Propose trimming a name above", 0.01, 1.0, "percent", "% of net liq", ""),
    ("stress_drop", "Market fall to model", 0.05, 0.9, "percent", "%", ""),
    ("stress_beta", "Core Stocks' beta in that fall", 0.1, 2.0, "float", "", ""),
    ("names_min", "Holdings, at least", 5, 40, "int", "names", ""),
    ("names_max", "Holdings, at most", 5, 40, "int", "names", ""),
    (
        "bear_trigger",
        "Bear protocol: S&P 500 down",
        0.05,
        0.6,
        "percent",
        "from its high",
        "Core Stocks buying pauses when the S&P 500 is this far below its high. It resumes for "
        "top-quality stocks whose free cash flow yield reaches the Treasury plus the spread below.",
    ),
    (
        "bear_resume_spread",
        "Bear protocol: resume at Treasury plus",
        0.0,
        0.2,
        "percent",
        "points",
        "",
    ),
    (
        "rebalance_days",
        "Re-read the ranking every",
        30,
        365,
        "int",
        "days",
        "Only for an account on Notify.",
    ),
    (
        "index_share",
        "Share of Core in the index fund",
        0.01,
        1.0,
        "percent",
        "% of Core",
        "Used when the fund is on (or the small-account fallback turns it on). The rest goes to "
        "screened stocks.",
    ),
]


def merged(saved: dict | None, margin_type: str) -> dict:
    """The settings: the margin type's defaults, the common ones, then what was saved."""
    out = {**DEFAULTS, **MARGIN_DEFAULTS.get(margin_type, MARGIN_DEFAULTS["reg_t"])}
    out.update({k: v for k, v in (saved or {}).items() if k in out})
    return out


def validate(form: dict, margin_type: str) -> dict:
    """The saved form as settings; ValueError names the field that is wrong."""
    out: dict = {}
    for key, label, lo, hi, kind, _unit, _note in FIELDS:
        if key not in form:
            continue
        try:
            v = float(form[key])
        except (TypeError, ValueError) as e:
            raise ValueError(f"{label}: a number") from e
        if not lo <= v <= hi:
            raise ValueError(f"{label}: between {lo:g} and {hi:g}")
        out[key] = int(v) if kind == "int" else v
    if "core_level" in form:
        if form["core_level"] not in ("off", "notify"):
            raise ValueError("Core level: off or notify")
        out["core_level"] = form["core_level"]
    for key, label in (("index_symbol", "Index fund"), ("reserve_symbol", "Reserve fund")):
        if key in form:
            sym = str(form[key] or "").strip().upper()
            if not re.fullmatch(r"[A-Z][A-Z.\-]{0,9}", sym):
                raise ValueError(f"{label}: a ticker such as VOO")
            out[key] = sym
    for key in (
        "enabled",
        "box_enabled",
        "index_enabled",
        "index_fallback",
        "index_rotate",
        "box_nlv_includes",
    ):
        if key in form:
            out[key] = bool(form[key])
    if "box_requirement" in form:
        v = form["box_requirement"]
        if v in (None, ""):
            out["box_requirement"] = None
        else:
            try:
                out["box_requirement"] = max(float(v), 0.0)
            except (TypeError, ValueError) as e:
                raise ValueError("Box requirement: a number of dollars") from e
    if out.get("box_enabled") and margin_type != "pm":
        raise ValueError("Box spreads: portfolio margin accounts only")
    merged_now = {**DEFAULTS, **out}
    if merged_now["names_min"] > merged_now["names_max"]:
        raise ValueError("Holdings: the least cannot be over the most")
    if merged_now["name_no_buy_pct"] > merged_now["name_hard_pct"]:
        raise ValueError("Names: the no-buying limit cannot be over the trimming limit")
    return out


def options_bp(snap: dict) -> float:
    """Buying power the open options trades hold (the Portfolio screen's own figure per trade);
    trades of shares alone are left out. Modelled where the trade is undefined risk."""
    from .portfolio_view import strategy_bp

    total = 0.0
    for u in snap.get("underlyings", []):
        for st in u.get("strategies") or []:
            if not any(x["kind"] == "OPTION" for x in st.get("legs") or []):
                continue
            if st.get("name") in ("Short box", "Long box"):
                continue  # a loan, counted on its own line (the box sleeve)
            total += strategy_bp(st, u.get("price")) or 0.0
    return total


def allocate(
    nlv: float | None,
    opt_bp: float,
    vix: float | None,
    s: dict,
    margin_type: str,
    core_value: float = 0.0,
    index_value: float = 0.0,
    index_share: float | None = None,
    reserve_value: float = 0.0,
    leaps_exposure: float = 0.0,
    leaps_loss: float = 0.0,
) -> dict:
    """The sleeves and Core's targets. s: merged settings. core_value: all stock held;
    index_value: the part of it in the index fund; index_share: the fund's share of the stock
    target, when something other than the setting decides (the small-account fallback).
    reserve_value: what the Reserve fund (SGOV) is worth; it counts toward Reserve, so the
    cash held back for it is only what the fund does not cover. leaps_exposure and leaps_loss:
    the delta-equivalent dollars of LEAPS held and what a market fall costs them repriced at
    the stressed price (core_leaps.stress); they replace the linear loss on that exposure."""
    warnings: list[str] = []
    if not nlv or nlv <= 0:
        return {"ok": False, "warnings": ["Net liquidating value is not known yet."]}
    pm = margin_type == "pm"
    reserve = s["reserve_pct"] * nlv
    ceiling = analytics.bp_ceiling(vix, 0.5 if pm else 1.0)
    ceiling_room = max(ceiling * nlv - opt_bp, 0.0) if ceiling is not None else 0.0
    headroom = max(s["min_options_reserve_pct"] * nlv, ceiling_room)
    options = opt_bp + headroom
    box_on = bool(pm and s["box_enabled"] and s["box_requirement"] is not None)
    box_req = float(s["box_requirement"]) if box_on else 0.0
    if pm and s["box_enabled"] and s["box_requirement"] is None:
        warnings.append(
            "Box spreads are switched on, but the buying power a box takes has not been measured "
            "(CORE-PLAN phase 0), so none are used."
        )
    equity = nlv - reserve - options - box_req
    if equity <= 0:
        warnings.append("Reserve and options leave nothing for Core Stocks.")
        equity = 0.0
    cap = s["max_leverage"] if (not pm or box_on) else min(s["max_leverage"], 1.25)
    lev = min(s["leverage_target"], cap)
    if s["leverage_target"] > cap + 1e-9:
        warnings.append(
            f"Leverage target {s['leverage_target']:.2f}× is over what this account can use "
            f"({cap:.2f}×: "
            + ("deep in-the-money LEAPS only" if not box_on else "the cap")
            + "); using the cap."
        )
    gross = lev * equity
    # The stress cap: a market fall hits the stock (never the box debt, which is fixed).
    loss_per_dollar = s["stress_drop"] * s["stress_beta"]
    stress_equity = nlv - loss_per_dollar * max(gross - leaps_exposure, core_value) - leaps_loss
    floor_note = None
    if pm:
        need = s["pm_floor"]
        if gross and nlv - loss_per_dollar * (gross - leaps_exposure) - leaps_loss < need:
            cap_g = max((nlv - need - leaps_loss) / loss_per_dollar + leaps_exposure, 0.0)
            after = nlv - loss_per_dollar * (gross - leaps_exposure) - leaps_loss
            floor_note = (
                f"A {s['stress_drop']:.0%} fall would take equity to {after:,.0f}, under the "
                f"{need:,.0f} floor, so the stock target is cut to {cap_g:,.0f}."
            )
            warnings.append(floor_note)
            gross = min(gross, cap_g)
            stress_equity = (
                nlv - loss_per_dollar * max(gross - leaps_exposure, core_value) - leaps_loss
            )
        if nlv < need * (1 + s["pm_warning_buffer"]):
            warnings.append(
                f"Net liq {nlv:,.0f} is within {s['pm_warning_buffer']:.0%} of the "
                f"{need:,.0f} portfolio margin floor: nothing that opens risk is proposed."
            )
        elif stress_equity < need * (1 + s["pm_warning_buffer"]):
            warnings.append(
                f"Modelled stress equity {stress_equity:,.0f} is close to the {need:,.0f} floor."
            )
    elif stress_equity <= 0:
        warnings.append("Modelled stress equity is not positive; the stock target is too high.")
    financing = max(gross - equity, 0.0)
    share = (
        index_share
        if index_share is not None
        else (s["index_share"] if s["index_enabled"] else 0.0)
    )
    index_target = gross * share
    stock_target = gross - index_target  # screened stocks: bands, caps and the room to buy
    stock_value = max(core_value - index_value, 0.0)
    n_lo, n_hi = s["names_min"], s["names_max"]
    per_hi = stock_target / n_lo if n_lo else 0.0
    per_lo = stock_target / n_hi if n_hi else 0.0
    out = {
        "ok": True,
        "nlv": round(nlv, 2),
        "sleeves": {
            "reserve": round(reserve, 2),
            "reserve_held": round(min(reserve_value, reserve), 2),
            "reserve_in_fund": round(reserve_value, 2),
            "reserve_short": round(max(reserve - reserve_value, 0.0), 2),
            "reserve_symbol": s["reserve_symbol"],
            "options_used": round(opt_bp, 2),
            "options_headroom": round(headroom, 2),
            "options": round(options, 2),
            "box": round(box_req, 2),
            "core_equity": round(equity, 2),
        },
        "shares_of_nlv": {
            "reserve": round(reserve / nlv, 4),
            "options": round(options / nlv, 4),
            "box": round(box_req / nlv, 4),
            "core": round(equity / nlv, 4),
        },
        "leverage": round(lev, 3),
        "gross_target": round(gross, 2),
        "financing": round(financing, 2),
        "financing_by": (None if financing <= 0 else "box" if box_on else "LEAPS"),
        "core_value": round(core_value, 2),
        "buy_room": round(max(stock_target - stock_value, 0.0), 2),
        "stock_target": round(stock_target, 2),
        "index": {
            "on": share > 0,
            "symbol": s["index_symbol"],
            "share": share,
            "target": round(index_target, 2),
            "held": round(index_value, 2),
            "room": round(max(index_target - index_value, 0.0), 2),
        },
        "per_name": {"low": round(per_lo, 2), "high": round(per_hi, 2)},
        "names": {"min": n_lo, "max": n_hi},
        "name_limits": {
            "no_buy": round(s["name_no_buy_pct"] * nlv, 2),
            "trim": round(s["name_hard_pct"] * nlv, 2),
        },
        "stress": {
            "drop": s["stress_drop"],
            "equity": round(stress_equity, 2),
            "floor": s["pm_floor"] if pm else None,
            "cut_to_floor": floor_note is not None,
        },
        "vix_ceiling": ceiling,
        "warnings": warnings,
    }
    if core_value > gross + 1e-9 and gross >= 0:
        out["warnings"].append(
            "Core Stocks held is above the target. A lower target never causes a sale; it only "
            "stops new Core Stocks buying."
        )
    return out


def actual_mix(
    nlv: float,
    reserve_fund: float,
    index_fund: float,
    stocks: float,
    cash: float,
    sweep: float,
    options_bp: float = 0.0,
) -> list[dict]:
    """What the account holds right now, as shares of net liq, by asset class: the Reserve fund
    (SGOV), the index fund, Core's individual stocks, cash and the sweep, and everything else
    (options' value, other holdings; it may be negative, short options being owed). Classes sum
    to net liq."""
    cash_total = max(cash, 0.0) + max(sweep, 0.0)
    # Buying power in use is backed by what the account holds, so it is carved out of the cash
    # first, then the Reserve fund; stock is never reduced, so its share stays comparable with
    # the stock allotment. Any buying power beyond that rests on stock and is not carved.
    from_cash = min(options_bp, cash_total)
    from_reserve = min(options_bp - from_cash, reserve_fund)
    rows = [
        ("reserve_fund", "Reserve fund", reserve_fund - from_reserve),
        ("index_fund", "Index fund", index_fund),
        ("stocks", "Individual stocks", stocks),
        ("options", "Options buying power", from_cash + from_reserve),
        ("cash", "Cash and sweep", cash_total - from_cash),
    ]
    other = nlv - sum(v for _, _, v in rows)
    rows.append(("other", "Other (options, other holdings)", other))
    return [
        {"key": k, "name": n, "value": round(v, 2), "share": round(v / nlv, 4) if nlv else 0.0}
        for k, n, v in rows
    ]
