# Plan: Buffett core lens beside the tastylive options lens

Status: draft for review. Nothing is built yet.

## 1. Idea

Two lenses on one portfolio, with different rules that complement each other.

- **Core (Buffett):** a concentrated set of 15 to 20 cheap, safe, high-quality stocks, bought
  by a multi-factor screen, held for years, sold only on thesis breaks. Replaces today's
  typed-in `core.py` list as the way core positions are found, sized and managed.
- **Options (tastylive):** unchanged. It trades what is left after Core and Reserve.

Sources: Frazzini, Kabiller and Pedersen (Buffett's Alpha), Kai Wu (intangible value), Martin
and Puthenpurackal and Hughes et al. (13F), Anton, Cohen and Polk (best ideas).

## 2. Hard rules

1. **Never borrow from the brokerage.** A margin loan or negative cash is never used to buy
   stock, in any mode. This keeps `cash.py`'s rule: free cash is cash plus sweep, only when
   cash is positive and `margin_balance` is zero. Every Core buy checks it, and the order
   guards refuse a Core buy that would take cash negative.
2. **The one allowed form of leverage is a short SPX box spread (PM only).** It is borrowing
   at a fixed, Treasury-linked rate through options, and it turns into positive cash before
   stock is bought. The app tells the two apart: box proceeds are tagged as term financing;
   a negative cash balance or margin balance is brokerage margin and blocks buying.
3. Reg-T accounts get no box spreads: deep ITM LEAPS (0.80+ delta) up to 1.25x, or 1.0x.
4. Bear market: options win (section 6).
5. Everything off until switched on. Same levels as options: Off, Notify, Propose, Auto, per
   account, with `LIVE_AUTO`, the allowlist and the contract and buying-power caps applying.

## 3. Architecture

New package `backend/app/buffett/` (existing `core.py` stays as a manual override):

| Module | Job |
|---|---|
| `universe` | Core Universe: S&P 400/600 plus large caps, kept apart from the Watchlist |
| `fundamentals` | `FundamentalsSource` interface and cache, refreshed quarterly |
| `screen` | Hard filters, then the four-pillar sector-neutral z-score (35/25/20/20) |
| `gates` | Treasury spread rule, moat confirmation note, 13F tiebreak |
| `sizing` | 15 to 20 names, 5 to 6.5% each, 5+ sectors, 20% cap |
| `manage` | Quarterly rescore, buy list, sell triggers, hold-through-runners |
| `leverage` | LEAPS (all accounts) and box spreads (PM), exposure caps, financing-cost check |
| `allocator` | Core, Options and Reserve sleeves; hooks into `guards.py` |

Core Universe is separate because the Watchlist pulls option chains every 15 minutes; about
1,000 names there would crowd Schwab's request budget. Core Universe needs no chains.

## 4. Data

**Primary: SEC EDGAR XBRL** (`data.sec.gov`), free and official, no key. Per-company
`companyfacts` JSON has every reported fact; a nightly bulk ZIP covers all filers, so about
1,000 names is easy. Requirements and limits:

- A descriptive User-Agent with contact email, and at most 10 requests per second.
- History starts around 2009, so the 10-of-10-years FCF filter works but only just; until
  about 2019 the app should say how many years it could check.
- No free cash flow field: compute operating cash flow less capex. Net debt/EBITDA,
  accruals, ROIC and gross profit/assets are computed from statement tags too.
- Some companies use non-standard tags, so each concept has a list of fallback tags, and a
  name with a missing input is shown as "insufficient data", never scored as zero.
- Figures can be restated; keep the as-filed value and the filing date.
- 13F holdings are also on EDGAR, so the 13F tiebreak can read them directly.

**Cross-check and gaps: Finnhub** (already in the app) for sector and company profile, and
its basic metrics as a sanity check on EDGAR-derived ratios. Which Finnhub endpoints a free
key allows is unconfirmed. Paid fundamentals vendors were not researched.

**Elsewhere:** price history and beta from Schwab (`analytics.beta`); 10-year Treasury yield
from Treasury or FRED; sector and index membership from index lists.

Phase 2 starts with a spike: pull 20 known tickers from EDGAR, compare the computed ratios
with Finnhub's, and list what is missing.

## 5. Capital allocator

- Net liq is split into Core, Options and Reserve (T-bill or money market).
- Core fills with available cash first, never margin (rule 1).
- Options size against the remainder, with the existing VIX buying-power ceiling, delta and
  theta bands and per-underlying limits unchanged.
- Setting: minimum Options reserve, so Core cannot starve Options in a calm market.
- Core shares stay out of beta-weighted delta as today; covered calls on them are managed by
  the options rules.

## 6. Bear protocol

When the S&P is down by the trigger (default 20%, a setting; a rule of thumb, not a
researched number), options win. Premium is usually richest then, though not always: implied
volatility has run above realized almost every year except 2008. Cboe's cash-secured put
index fell less than the S&P 500 in its worst stretch (32.7% against 50.9% maximum drawdown)
but still fell, so these puts carry real downside.

- The Options sleeve may use the full VIX ceiling, which rises with VIX.
- Core stock buying pauses except through cash-secured puts on Core Candidates (the "would
  own" wheel). Assignment only when cash and sweep cover it (hard rule 1).
- **Strike choice:** the strike nearest the price at which the stock's FCF yield reaches the
  target (Treasury + 4%), so assignment means the buy rule was met.
- **Scale in by drawdown level** (default -20%, -30%, -40%), with a cap on put notional per
  name (the existing notional limit) and in total.
- **Gross exposure includes put assignment value.** Short-put notional counts toward the
  1.50x cap, so a crash cannot push the account past it.
- Core puts are the one deliberate exception to the defined-risk-at-VIX-30 scanner rule, with
  their own sizing.
- Direct Core stock buys resume when top-decile quality names reach Treasury + 4% FCF yield.
  Dividends accumulate as cushion; discretionary withdrawals stop.

## 7. UI and settings

- **Core page:** Holdings, Candidates, Rebalance, How it works. Options screens untouched.
- **Settings, new Core tab:** filter thresholds, pillar weights, spread (1.5%), sell triggers,
  sleeve split, options reserve, bear-protocol trigger, leverage target, automation level.
  Account type follows the existing margin setting.
- **Explainer:** `docs/BUFFETT.md` registered in `guides.py`, in the RESEARCH.md style: what
  the research found, what the app does, which numbers are our own choice.

## 8. Box spreads and buying power

A short box is two credit spreads (a call spread and a put spread) on the same two strikes.
Its payoff at expiration is fixed, so economically it is a loan, but a broker's margin system
may treat it as two spreads. This must be measured, not assumed.

**What is unknown until tested (Schwab):**
- The buying power or maintenance requirement a box takes under portfolio margin, and under
  Reg-T (where the plan already forbids it). Under Reg-T, a spread's requirement is its
  width, so a box can look like its full face value.
- Whether a box affects excess liquidity or margin-call distance in a stress scenario.
- Whether SPX box orders go through as `OPTION` orders at all (PLAN.md section 2).

**Measure first:** a 1-lot, narrow box (for example 10 points wide, $1,000 at expiration),
read the requirement from Schwab's preview and from the account balances before and after,
and record it. Size nothing until those figures are known. Deliver this as the first step of
phase 7.

**What the app must do so a box does not break the options lens:**
- Recognise a box as its own trade kind in `strategies.py`, never as two credit spreads.
- Exclude it from options buying power, the VIX ceiling, `max_underlying_bp` and
  `max_index_bp` (SPX, 25% under PM), the notional limit, delta and theta bands, scanner
  ranking, and the "one trade per underlying" and "held underlyings" skips, so holding a box
  never blocks SPX options trades.
- Report the broker's actual requirement for it in the allocator, as its own line, and
  deduct that from Options buying power, so the lenses cannot double-count.
- Exempt it from automanage rules (profit target, 21 DTE, tested-side, expiration-day close,
  ex-dividend). It is European and cash-settled, so no early assignment and no dividend risk.
- Treat the unpaid face value as debt: gross exposure is stock plus put assignment value over
  net liq after the box liability, never over net liq before it.

**Cash and rolls:**
- Proceeds are positive cash, so hard rule 1 holds: `margin_balance` stays zero.
- The face value is due at expiration and must be covered by the Reserve sleeve or T-bills,
  not by selling stock.
- A roll opens the new box 30 to 45 days before expiry. For a short time both exist, so the
  allocator checks buying power for both before the old one is closed.
- Stress test before sizing: model the PM requirement on Core stocks in a 40% market drop,
  with the box requirement included, and require positive excess liquidity.

## 9. Margin type

| | Portfolio margin | Reg-T |
|---|---|---|
| Leverage | Short SPX box, 1.35x to 1.45x, cap 1.50x | Deep ITM LEAPS up to 1.25x, or 1.0x |
| Reserve | smaller T-bill sleeve | 10 to 20% |
| Screening, sizing, selling | same | same |

## 10. Phases

| Phase | Scope | Exit test |
|---|---|---|
| 1 | Allocator, Core tab skeleton, guard hooks | Options behave exactly as before |
| 2 | EDGAR spike and `FundamentalsSource`, Core Universe | Scores match a hand-checked sample |
| 3 | Read-only screener and Candidates tab | Candidate list reviewed against the research rules |
| 4 | Holdings and sizing flags, replacing typed core lists | Existing core lists import cleanly |
| 5 | Buy and sell proposals on the simulated account, then live at Propose; CSP entry | A month simulated with every action reviewed |
| 6 | Quarterly rebalance and bear protocol | Replay of a past drawdown behaves as section 6 |
| 7 | LEAPS, then box spreads, starting with the 1-lot buying-power measurement (section 8) | Measured requirement recorded; stress test shows positive excess liquidity |

## 11. Open items

- Whether Schwab accepts SPX box orders as `OPTION` is untested (see PLAN.md section 2);
  check with a preview call before any box code.
- Box tax treatment (Section 1256) is contested; show it as a caveat, never as a benefit in
  the math. The financing check uses the implied rate against Treasury only.
- Which Finnhub endpoints a free key allows, and whether EDGAR tag coverage is good enough (phase 2 spike).
- Box buying-power treatment at Schwab under PM (section 8).
