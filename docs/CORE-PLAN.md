# Plan: Buffett core lens beside the tastylive options lens

Status: draft for review. Nothing is built yet.

## 1. Idea

Two lenses on one portfolio, with different rules that complement each other.

- **Core (Buffett):** a concentrated set of 10 to 15 cheap, safe, high-quality stocks, bought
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
4. **Portfolio margin floor.** Schwab requires $125,000 of equity to open portfolio margin and
   $100,000 to keep it (schwab.com/margin/portfolio-margin). Below $100,000 the account is
   restricted to closing trades, and after about three days PM is turned off and the account
   resets to Reg-T. With a box open that reset could mean a requirement near its full face
   value. So the allocator treats a PM floor, default $150,000 of equity (a setting), as a
   hard limit: nothing that opens risk (Core buys, box opens or rolls, new options) is
   proposed if the modelled stress equity would fall below it, and a warning goes out well
   before the floor. Section 5.5 sets the order of de-risking when it nears the floor.
5. Bear market: options win (section 6).
6. Everything off until switched on. Same levels as options: Off, Notify, Propose, Auto, per
   account, with `LIVE_AUTO`, the allowlist and the contract and buying-power caps applying.

## 3. Architecture

New package `backend/app/buffett/` (existing `core.py` stays as a manual override):

| Module | Job |
|---|---|
| `universe` | Core Universe: S&P 400/600 plus large caps, kept apart from the Watchlist |
| `fundamentals` | `FundamentalsSource` interface and cache, refreshed quarterly |
| `screen` | Hard filters, then the four-pillar sector-neutral z-score (35/25/20/20) |
| `gates` | Treasury spread rule, moat confirmation note, 13F tiebreak |
| `sizing` | Equal weights of gross stock value, caps in net-liq terms, whole shares only |
| `manage` | Quarterly rescore, buy list, sell triggers, hold-through-runners |
| `leverage` | LEAPS (all accounts) and box spreads (PM), exposure caps, financing-cost check |
| `allocator` | Core, Options and Reserve sleeves; hooks into `guards.py` |

Core Universe is separate because the Watchlist pulls option chains every 15 minutes; about
1,000 names there would crowd Schwab's request budget. Core Universe needs no chains.

## 4. Data

**Primary: SEC EDGAR XBRL** (`data.sec.gov`), free and official, no key. Per-company
`companyfacts` JSON has every reported fact. The app fetches per company and caches (a
nightly bulk ZIP of all filers also exists; I did not check its size, and the app does not
need it). About 1,000 names at 10 requests a second is easy. Requirements and limits:

- A descriptive User-Agent with contact email, and at most 10 requests per second.
- History starts around 2009; the spike confirmed 10 years of FCF for every ordinary name
  tested, and the app shows how many years it could check for any name with fewer.
- No free cash flow field: compute operating cash flow less capex. Net debt/EBITDA,
  accruals, ROIC and gross profit/assets are computed from statement tags too.
- Some companies use non-standard tags, so each concept has a list of fallback tags, and a
  name with a missing input is shown as "insufficient data", never scored as zero.
- Figures can be restated; keep the as-filed value and the filing date.
- 13F holdings are also on EDGAR, so the 13F tiebreak can read them directly.

**Filter the universe before fetching.** Financials and utilities (and, proposed, real
estate and REITs, which are judged on FFO, not FCF) are dropped before any EDGAR call, so
they cost no requests and never show a false "insufficient data". The primary filter is the
GICS sector from the index list, which the sector-neutral scoring needs anyway. EDGAR's SIC
code (in each company's submissions data) is a cross-check only: SIC and GICS disagree for
some names, so a disagreement is shown as a flag in Candidates, not silently resolved.

**Cross-check and gaps: Finnhub** (already in the app) for sector and company profile, and
its basic metrics as a sanity check on EDGAR-derived ratios. Which Finnhub endpoints a free
key allows is unconfirmed. Paid fundamentals vendors were not researched.

**Elsewhere:** price history and beta from Schwab (`analytics.beta`); 10-year Treasury yield
from Treasury or FRED; sector and index membership from index lists.

### Spike results (December 2026, 20 tickers, `edgar_spike.py`)

Of 20 tickers (large and mid caps plus a utility, a bank and an oil company), EDGAR gave
usable inputs for the 18 ordinary non-financial companies (17 plus Exxon once its legacy and
successor CIKs were merged), with these findings:

- **Works:** 10 years of free cash flow for all 17 (so the 8-of-10 filter is checkable;
  Intel correctly showed 6 of 10 and would fail it), accruals 19 of 20, dilution 18, net
  debt/EBITDA 16, revenue/PP&E 19, SG&A 17, a 5-year ROIC approximation 17.
- **Tag changes:** companies switched revenue tags around 2018, so tags must be merged
  across a fallback list per period, not first-match (fixed in the spike script).
- **Gross profit is structurally absent** for companies that report no cost of revenue
  (Visa, Old Dominion, Expeditors, Landstar, Texas Roadhouse). EDGAR gross margins matched
  Finnhub's where both existed (within rounding; Costco differs by definition), but
  Finnhub's figures for those same no-COGS companies (for example 90% for a trucker) are not
  meaningful gross margins, so Finnhub does not fill this gap safely.
- **Interest coverage** is missing where the interest line is untagged (Apple, Microsoft and
  others), and R&D is absent for most companies, which is normal.
- **Negative equity** (Domino's) breaks the equity-based ROIC approximation.
- **Successor registrants:** Exxon showed no annual facts because EDGAR's ticker file now
  points XOM at ExxonMobil Holdings Corp (CIK 0002115436), which became the public parent and
  successor registrant on July 1, 2026 and has filed no 10-K of its own yet. The history sits
  under the legacy Exxon Mobil Corp (CIK 0000034088). This will recur with any holding-company
  reorganization, merger or spin-off. The bank (JPM) lacks capex and operating income as
  expected. The utility (NEE) uses utility-specific revenue tags and no standard capex tag we
  could find, likely custom.
- **Finnhub** (with the key used) returned beta, annual gross margin, ROI and an EV/FCF
  figure for all 20 tickers, including Exxon, but no ROIC and no net-debt field.

**Rules this adds to the screen (proposed, to confirm):**
1. Each pillar scores the metrics it has, equal-weighted within the pillar. A pillar needs at
   least 2 of its metrics, otherwise the name is "insufficient data" and is not scored (never
   scored as zero). Revenue, operating cash flow, capex, assets, equity and diluted shares
   are required inputs.
2. Missing R&D counts as zero R&D, flagged "not reported". Missing interest expense with no
   debt counts as "no debt" (coverage passes).
3. Where gross profit is unavailable, the Quality pillar uses operating margin stability and
   operating income / assets instead, and the "gross margin above 40%" brand test is skipped
   for that name (flagged).
4. Negative or near-zero invested capital: ROIC is "not meaningful" (flagged), and the pillar
   relies on its other metrics.
5. Financials, regulated utilities, and real estate and REITs are excluded from the first
   version of the screen (the blueprint evaluates the first two on different metrics, and
   REITs are judged on FFO; section 3 notes the exception), with a setting and a flag, applied before fetching (see "Filter the universe before fetching"). They can be added later with their own metrics. Names with no usable annual facts (such as Exxon) appear in Candidates as "insufficient data".
6. Beta for the Low-Risk pillar comes from Schwab price history, as planned; Finnhub's beta
   is a cross-check only.
7. **No operating income line** (oil producers and some others): EBIT is approximated as
   pre-tax income plus interest expense, flagged "EBIT approximated". Exxon, run with its
   legacy and successor CIKs merged, then showed 17 years of revenue, 10 years of FCF (9
   positive, so it passes the 8-of-10 filter) and complete accruals, SG&A and R&D; its
   remaining gaps (gross profit, operating income) are structural.
8. **Predecessor CIKs.** The ticker-to-CIK map has an editable override table of
   predecessor and successor CIKs per ticker (oldest first), with facts merged across them
   (the spike script's `OVERRIDES`, seeded with XOM). Any name whose newest CIK has fewer
   than 10 years of 10-K facts is flagged "possible successor registrant, check the
   predecessor CIK" in Candidates, and shown as insufficient data until resolved.
9. **Share counts across loss years.** The 5-year dilution test needs 6 annual share counts.
   Years where the diluted tag is missing (net-loss years can be tagged differently, since
   diluted equals basic then) fall back to the combined basic-and-diluted tag, then to basic.
   Names that needed the fallback are flagged "mixed share tags" (a small bias, well under the
   2% test), and fewer than 6 years of any share count means "insufficient data" for that
   test only. Confirmed on Exxon: its diluted-shares tag covered most years and the basic
   tag filled the rest, giving a dilution rate of +0.16% a year (flagged "mixed share tags").

## 5. Capital allocator and sizing

The blueprint's percentages ("5.0 to 6.5% of net equity", 15 to 20 names; the app now uses 10 to 15, section 5.2) only add up with no
leverage: 20 names at 5% is already 100% of net equity. With leverage, and with options and
box spreads using buying power, sizing is done in two layers: first how much money Core gets,
then how it is split into whole shares.

### 5.1 How much Core gets

Definitions: NLV is true net equity after accounting for the short box liability. Because a short box is an options position, Schwab's reported liquidationValue may already net out the box's negative mark-to-market value. Phase 0 records how Schwab's liquidationValue treats an open box so the allocator computes NLV cleanly (either using liquidationValue directly if it already reflects the box, or subtracting the box's accrued/face liability if it does not) without double-counting. Every requirement below is the broker's reported figure where Schwab gives one, and a what-if from Schwab's preview otherwise; the app never assumes a formula for a broker requirement.

1. **Reserve** R: a share of NLV held in T-bills or money market (10 to 20% under Reg-T,
   smaller under PM; setting).
2. **Options sleeve** O: the buying-power requirement of open options trades, plus headroom
   for new ones (the larger of the minimum options reserve setting and the VIX-ceiling room
   the options rules would use). Existing options limits are unchanged.
3. **Box requirement** B: the buying power the open box spreads actually take (section 8).
   Zero is never assumed; until measured, boxes are not used.
4. **Core base equity:** `E = NLV - R - O - B`.
5. **Gross stock target:** `G = L x E`, with L the leverage target (PM: 1.35 to 1.45, cap
   1.50; Reg-T: 1.0 to 1.25 through LEAPS). **Gross exposure = share market value + LEAPS
   delta-equivalent notional (delta x 100 x price x contracts) + short-put assignment value
   (section 6)**, and L = gross exposure / E. The cap applies to that, never to cash outlay,
   because a LEAPS call's premium is a fraction of its delta exposure (section 5.4).
6. **Financing:** under PM, the box face value PV needed is `G - E`. Under Reg-T there is no
   box, and LEAPS cost comes out of cash, never margin.
7. **Stress cap:** model a 40% market drop on core stock, LEAPS, options and boxes together
   with the broker's own stress method where available. LEAPS and options are repriced at the
   stressed price (a long call is worth intrinsic value, zero if out of the money), never at
   linear delta; if excess liquidity would not stay
   positive, G is cut until it does. This is usually the binding limit. The same test must
   keep modelled equity above the PM floor (hard rule 4), counting any box liability against
   equity until Schwab's own figures show otherwise.

When options use more buying power (a bigger book, a higher VIX ceiling), E falls and the
Core target falls with it. A lower target alone never causes a sale: it only stops new Core
buying until the target catches up or Core is back inside it. Selling happens only for the
sell rules or, when stress equity nears the PM floor, the de-risking order in section 5.5.

Illustration, not a recommendation: NLV $200,000, Reserve 5% ($10,000), options requirement
plus headroom $30,000, box requirement B measured as $0 (an assumption; it is unknown until
measured), L = 1.40. Then E = $160,000, G = $224,000, and the box must supply $64,000.

### 5.2 How Core is split

- Weights are **shares of G**, not net equity. **Changed after the books review (your choice,
  Klarman):** 10 to 15 names, so the equal share is 1/15 to 1/10 of G (6.7 to 10% each), and each
  name's band is scaled by its score: (score - 50) over the average of that excess among the top
  scoring names, held between 0.5 and 1.5. The caps below still bind: at the top of the range a name
  can reach the 10% of NLV no-buy line before its band is full.
- **Caps are in NLV terms**, because leverage magnifies them and Schwab can issue same-day
  security concentration calls. No new buying in a name above 10% of NLV; a hard cap of 15%
  of NLV, above which the app proposes trimming back to the cap. At L = 1.4 a name at 6.5%
  of G is about 9% of NLV, and 15% of NLV is about 11% of G, roughly twice the target
  weight. The blueprint's 18 to 20% was written for unlevered equity, so it is scaled down;
  both numbers are settings and my defaults, not researched figures.
- At least 5 sectors, and the blueprint's tax-friendly low turnover rules unchanged.
- Money goes first to names below the band, then to new names only while the count is under
  15; winners that drift above the band are not trimmed unless a cap or sell rule applies.

### 5.3 Whole shares only

Schwab does not offer fractional shares, so every order is a whole number of shares.

- **Round down.** `shares = floor(target dollars / price)`, so a buy never exceeds the cap
  or the cash. Rounded weight must stay inside a tolerance (default: one share either side,
  and still inside the single-name NLV cap).
- **Leftover cash** smaller than one share of the cheapest candidate stays in Reserve and
  goes to the next buy, not into a sub-band position.
- **Unaffordable names:** if one share alone is more than the top of the band, the name is
  skipped and flagged "unaffordable at this account size" in Candidates.
- **Index fund switch (any account size).** A setting, "Hold Core in an S&P 500 index fund",
  can be turned on at any size. It has a symbol (default VOO), whole shares like everything
  else, and a share of Core to put in it (default 100% when on; any value from 1 to 100%,
  with the rest in screened stocks). Off by default.
- **Small accounts, automatic fallback** (a separate on/off, on by default), by what G can
  fund within tolerance when the switch is off:
  1. **15 or more names:** full Core, as above.
  2. **10 to 14 names** (in at least 5 sectors): hold that many and show a warning.
  3. **Fewer than 10:** the app proposes the index fund instead, treated as the switch being
     on at 100% until the account can fund 10 names. With the fallback off, Core stays off
     below 10 names.

  **Index fund rules, however it is turned on:**
  - Unleveraged by default (no box, no LEAPS). A leverage target for the index share can be
    set, and must be lower than the stock target and inside the PM floor and stress tests
    (the fund has a beta near 1, higher than the screened low-beta stocks). Puts to enter
    positions only if the fund's options pass the app's liquidity rules.
  - Exempt from the single-name and sector caps because it is broad, and counted as Core (left
    out of beta-weighted delta, like `core.py` shares today).
  - The quality screen and Treasury spread rule do not apply to it.
  - The index share counts toward gross exposure and the single-name net-liq cap only through the
    leverage and stress rules above, not the single-name rule.
  - Reserve sleeve and the never-borrow rule are unchanged.

  **Graduating or mixing:** with a share below 100%, or when a small account grows to 10
  names, new cash and dividends fill the stock side first. The app never sells the fund just
  to rotate (low turnover, tax lots); an optional "rotate" setting, off by default, proposes
  trimming it and shows the tax cost first.
- **LEAPS** come in contracts of 100 shares, so exposure moves in steps of about
  `0.8 x 100 x price` per contract; small accounts may only be able to hold one or two.
- Covered calls on Core need 100 shares of the name; Core does not round up to 100 just to
  allow one.

### 5.4 LEAPS exposure

- The leverage cap applies to delta-equivalent notional (section 5.1, step 5). The cash
  outlay comes from the Core sleeve, never margin.
- Illustration only (check against live quotes): a 0.80-delta two-year call on a $200 stock
  might cost about $50 to $60 a share, so roughly $5,000 to $6,000 a contract for about
  $16,000 of delta exposure, around three times the cash spent. In a 40% fall the stock is
  $120, below a strike near $160, so the call keeps little beyond leftover time value while
  shares lose 40%. That is why the stress test reprices LEAPS and why their premium is
  capped: LEAPS premium at risk is at most a share of E (default 10%, a setting; my default).
- **Roll floor:** roll or close a LEAPS when it falls below a days-to-expiration floor
  (default 180, a setting; my default), since decay speeds up and delta falls. A roll is an
  opening trade, so it is blocked in a closing-only account; plan rolls well ahead.

- **Where this comes from, and where the app differs.** Ayres and Nalebuff (*Lifecycle
  Investing*) use two-year deep in-the-money index calls as financed stock: no margin call, loss
  capped at the premium, a ceiling of 2:1, rebalance by selling after a move of more than 10
  percent, never double down. Their implied financing rate is (call + strike - price) plus
  forgone dividends plus commissions, annualised (about 4 percent on average, 1996 to 2008). They
  also tie leverage to age and lifetime wealth and ramp it down; this app does not, and holds the
  leverage target you set. Their backtest uses overlapping cohorts and monthly resets that LEAPS
  do not give, and it backs index exposure, not stock picking. They list contraindications: card
  debt, earmarked money, income that moves with markets.

### 5.5 De-risking when stress equity nears the PM floor

"No forced selling" cannot be absolute: a box is a term loan that must be repaid or rolled,
and below the $100,000 minimum the account can only close positions. So when modelled stress
equity comes within a warning buffer of the PM floor (hard rule 4; buffer is a setting), the
app works down this order and stops at the first step that restores it:

1. **Stop new risk:** no Core buys, new options, or put entries, including the bear
   protocol's put ladder.
2. **Close options risk:** highest buying power for the credit and most-tested trades first,
   using the options rules' own closing logic (cheapest, most liquid risk to remove).
3. **Protect the box roll:** box maturities are laddered so no single maturity is more than
   a set share of total box debt (default one third; my default), and roll feasibility is
   checked at 90, 60 and 30 days. A roll that does not fit is flagged early.
4. **Add cash:** notify the user that a deposit would restore the margin. This is the only
   step that sells nothing.
5. **Trim stock last:** names above target weight first, then the lowest composite score,
   selling the minimum needed, with the tax lots shown.
6. If a box matures before it can be rolled, repay it from Reserve first, then continue down
   this order.

Core sells from this order are Propose only, never Auto, unless the user turns Auto on for
de-risking. Schwab may liquidate on its own before the app acts, and the plan lowers that
risk (ladder, floor, early warnings) without removing it.

## 6. Bear protocol

When the S&P is down by the trigger (default 20%, a setting; a rule of thumb, not a
researched number), options win. Premium is usually richest then, though not always: implied
volatility has run above realized almost every year except 2008. Cboe's cash-secured put
index fell less than the S&P 500 in its worst stretch (32.7% against 50.9% maximum drawdown)
but still fell, so these puts carry real downside.

- The Options sleeve may use the full VIX ceiling, which rises with VIX, but only while
  stress equity stays clear of the PM floor and its warning buffer; section 5.5 overrides.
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
  sleeve split, options reserve, index fund (switch, symbol, share of Core, rotate) and small-account fallback (on or off),
  bear-protocol trigger, leverage target, automation level.
  Account type follows the existing margin setting.
- **Explainer:** `docs/BUFFETT.md` registered in `guides.py`, in the RESEARCH.md style: what
  the research found, what the app does, which numbers are our own choice.

## 8. Box spreads and buying power

A short box is two credit spreads (a call spread and a put spread) on the same two strikes.
Its payoff at expiration is fixed, so economically it is a loan, but a broker's margin system
may treat it as two spreads. This must be measured, not assumed.

**What Schwab says** (schwab.com/margin/portfolio-margin, read December 2026):
- PM needs $125,000 to open and a $100,000 regulatory minimum to keep. Below it: closing
  trades only, and PM is typically turned off after the third day, resetting to Reg-T.
- Requirements come from stressing each underlying's portfolio at 10 or more valuation
  points; the account total is the greater of the sum per underlying and Schwab's alternate
  calculations.
- Margin calls: standard maintenance and minimum-equity calls typically due by the end of the
  second business day; concentration calls (sector, security, vega, account-wide) are
  typically due the same day; Schwab may liquidate without notice and may raise house
  requirements at any time.
- Concentration calls matter for Core: 10 to 15 stocks with sector and single-name limits
  helps, but the app should treat sector and name concentration as live limits, not only
  at purchase time.

**What forum reports say (unofficial, 8 to 60 months old, partly conflicting):** under Reg-T,
Schwab treats a box as two credit spreads, so the requirement is about its face value; under
PM, several users report a near-zero requirement for the box itself, while one reports a short
box shows as a negative borrowed amount in equity, reducing buying power. Treat this as
unverified until measured.

**What is unknown until tested (Schwab):**
- The buying power or maintenance requirement a box takes under portfolio margin, and under
  Reg-T (where the plan already forbids it). Under Reg-T, a spread's requirement is its
  width, so a box can look like its full face value.
- Whether a box affects excess liquidity or margin-call distance in a stress scenario.
- Whether SPX box orders go through as `OPTION` orders at all (PLAN.md section 2).
- Whether Schwab's reported liquidationValue already deducts the negative mark-to-market value of an open short box, or whether the app must subtract the box liability separately when computing NLV.

**Measure first:** a 1-lot, narrow box (for example 10 points wide, $1,000 at expiration),
read the requirement from Schwab's preview and from the account balances before and after,
and record it. Size nothing until those figures are known. Do this as Core phase 0, before
any code: a manual preview and 1-lot test in thinkorswim, plus a separate Schwab API preview
call to see whether a box can be sent as an `OPTION` order. The allocator reads B from the
account, so its design does not depend on the answer; the answer decides the leverage design.
If the API rejects boxes, they are placed manually in thinkorswim and the app only
recognises and tracks them as their own trade kind. If the measured requirement is large,
PM leverage falls back to LEAPS only, as for Reg-T.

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
- A roll opens the new box 30 to 45 days before expiry, and a roll is an opening trade, so it is blocked if the account is restricted to closing trades (below the PM minimum). For a short time both exist, so the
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
| 0 | Manual, before any code: 1-lot box measurement in thinkorswim and an API preview test (section 8); PM accounts only | Measured requirement recorded; API acceptance known |
| 1 | Allocator, Core tab skeleton, guard hooks | Options behave exactly as before |
| 2 | EDGAR spike and `FundamentalsSource`, Core Universe | Scores match a hand-checked sample |
| 3 | Read-only screener and Candidates tab | Candidate list reviewed against the research rules |
| 4 | Holdings and sizing flags, replacing typed core lists | Existing core lists import cleanly |
| 5 | Buy and sell proposals on the simulated account, then live at Propose; CSP entry | A month simulated with every action reviewed |
| 6 | Quarterly rebalance and bear protocol | Replay of a past drawdown behaves as section 6 |
| 7 | LEAPS, then box spreads (placed by the app only if the API accepts them) | Stress test (section 5.1, step 7) shows positive excess liquidity |

## 11. Open items

- My defaults to review (all settings): single-name limits (10% of NLV no new buying, 15%
  hard), LEAPS premium cap (10% of E), LEAPS roll floor (180 days), box ladder share (one
  third), box roll checkpoints (90, 60, 30 days), PM warning buffer.
- Whether to exclude real estate and REITs from the first version (proposed yes).

Parked, not part of this plan: tax cost and tax-loss harvesting, in
`docs/TAX-PLAN-FUTURE.md`.

- Phase 0 Schwab box verification (section 8 & 10): Confirm via manual thinkorswim 1-lot test and Schwab API preview whether SPX box orders are accepted as OPTION orders, what buying power B they consume under PM, and how liquidationValue reflects the open box liability. Until measured, B in section 5.1 has no value and boxes stay off.
- Box tax treatment (Section 1256) is contested; show it as a caveat, never as a benefit in
  the math. The financing check uses the implied rate against Treasury only.
- Whether successor registrants can be detected automatically (for example from the successor's 10-Q wording or EDGAR's submissions data); until then the override table is manual.
- Whether to add financials and utilities later, with their own metrics.
- Tag gaps left after the spike (interest expense for some large caps, diluted shares for Visa); a `--diagnose` run on those names lists the right tags.
- Whether Schwab's preview or account fields give a usable what-if requirement for the stress test (section 5.1, step 7).

## 12. Build status (what exists, and where it departs from this plan)

Built early, ahead of phases 0 and 1, so the data and scoring could be looked at first:
`backend/app/fundamentals.py` (EDGAR facts reduced to one value per fiscal year, cached a
quarter; Treasury 10-year yield; the four hard exclusions), `backend/app/buffett.py` (risk
figures from Schwab history, the four-pillar score, the Treasury gate, a background run) and a
read-only Core tab. They are flat modules, not the `buffett/` package of section 3; moving them
into it is a rename.

Departures to resolve, in the order they matter:
1. **Pillar rule.** Built: a pillar needs more than half of its metrics. Section 4 rule 1: at
   least 2. Missing R&D is counted as zero, as in rule 2.
2. **Not yet built from section 4:** the fallback metrics when gross profit is absent (rule
   3), negative-capital ROIC as "not meaningful" (rule 4), EBIT approximated from pre-tax
   income (rule 7), the predecessor and successor CIK table (rule 8), the share-count tag
   fallbacks (rule 9), keeping the as-filed value with its filing date, and the SIC cross-check.
   Only a plain manual CIK override exists.
3. **Exclusions are applied after fetching,** by the Nasdaq sector (Finance and Utilities).
   The plan filters by GICS sector from an index list before any EDGAR call, and also drops real
   estate and REITs. Needs the index lists of the Core Universe (phase 2).
4. **Scoring.** Now sector-neutral z-scores as the blueprint says (clipped at 3, scaled 0 to
   100, 50 is average), decided with you.
5. **Universe.** One typed list on the Core tab, not yet the separate Core Universe, and not the
   Holdings, Rebalance or How it works tabs.
6. **No allocator, sizing, sells, leverage, box or bear protocol yet** (phases 1 and 4 to 7).
   Phase 0, the 1-lot box measurement, is still the first gate for any leverage work.
7. An earlier, simpler note proposed a fixed 60% Core share. Superseded by section 5.1: Core
   gets what is left after Reserve, the Options sleeve and the box requirement.

**Phase 1 (allocator), built:** `backend/app/allocator.py` works out Reserve, Options (open
options buying power plus the larger of the minimum room and the room under the VIX ceiling),
the box requirement (zero and off until measured), Core equity E, the gross stock target G = L x
E, the financing needed, per-name dollar bands and caps in net-liq terms, the modelled stress
equity and the portfolio margin floor cut. Per-account settings live in Settings, Core stocks;
the figures show on the Core page under Sleeves. It is read only: no guard hook exists yet
because no Core buy exists yet (the hook lands with phase 5), so options behave exactly as
before. Defaults that are the app's own choices: reserve 15% (Reg T) or 5% (PM), least options
room 10% of net liq, stress beta 0.75. Open: the plan's Reg T and PM leverage caps are applied
(1.25x with LEAPS, 1.50x only once a box is measured and allowed), but LEAPS sizing itself waits
for phase 7.

**Phase 2 (data rules and the Core Universe), built:** the section 4 rules now in code: gross-profit
fallback to operating margin (brand test skipped, flagged), ROIC "not meaningful" flagged, EBIT
approximated from pre-tax income plus interest, predecessor registrants merged (a built-in table
holds XOM; a CIK and its earlier CIKs can be set by hand), mixed share tags flagged, as-filed
filing dates kept, a thin ten-year history flagged as a possible successor, "Insufficient data"
when a required input is missing, and a pillar needs at least two of its metrics. The Core Universe
(`backend/app/universe.py`) is separate from the Watchlist: tick S&P 500 / 400 / 600 (members and
GICS sectors read from Wikipedia once a week), add symbols by hand, and whole sectors (Financials,
Utilities and Real Estate by default) are dropped before any SEC or Schwab request. Still open: the
SIC cross-check, and the Holdings / Rebalance / How it works tabs.

**Gate fix (from a six-stock test):** the gate only tested price, so AAPL and MSFT failed (dear)
and MU passed (a peak year's free cash flow, and every stock in a small list faced the gate). Now
(1) the free cash flow yield uses the lower of the latest year and the five-year average, (2) only
the top 30 (or the top tenth of a small universe, at least one) by composite can be candidates,
and a cheap price never rescues a stock outside them, (3) the page shows Price (cheap enough / too
dear) and Verdict (Candidate / wait for the price / not top quality) separately.

**Code audit (12/4/26 flags), outcome:** fixed: no resting profit target on a trade split across two
orders, inverted iron condors keep their type (a box never counts as one), a GTC order's fills
merge per day. The Core routes moved to `backend/app/core_api.py` (a router). Left alone on
purpose: the put-spread assignment cost and covered-short buying power both err on the safe
side. Still to do inside the phases that need them: stock opening and the sim's stock handling,
a sleeve argument on the guards, Core spendable cash, effective core shares.

**Phase 3 (read-only screener and Candidates), built:** the Core page has two tabs. Candidates
(`/api/core-stocks/candidates?account=`) reads the saved ranking for the account in use: Candidates
(top quality and cheap enough), "Excellent, but wait for the price", and Insufficient data (missing
inputs, or a thin history flagged as a possible successor registrant), with whole shares the
per-name band buys at today's price, "unaffordable at this account size" and the single-name cap
note. Ranking holds the universe and the full table. Nothing buys. Holdings, Rebalance and How it
works arrive with their phases. Still open from section 4: the SIC cross-check.

**Data fixes from the first full S&P 500 run:** (1) Share dilution is now read as year-over-year
changes inside one filing, so a stock split is no longer counted as 20-300% dilution (WMT, AVGO,
CMG, NVDA, ORLY, GRMN, HSY and about 40 more had been wrongly failed). (2) Operating income a
company stopped tagging (JNJ, TJX, GPC, PPG) is filled from pre-tax income plus interest, flagged
"EBIT approximated". (3) More tags for capex (LLY, ADP, EOG, GLW, SNA), depreciation (WMT), cash
and interest, tried only when the main tag has stopped. (4) A check that cannot be made for want
of figures is "Insufficient data", never "failed a hard check". (5) The saved company cache is
versioned (fund2), so the next run reads every company again. Known gaps left: companies that tag
no share count (BKR, STZ) and net-cash tags some use (PCAR).

**Phase 4 (holdings and sizing), built:** the Core page's first tab, Holdings, reads the account's
existing Core shares list (Settings, Portfolio, "SYMBOL SHARES" per account, which also keeps
those shares out of beta-weighted delta) against the plan: value, % of net liq and of the stock
target, position against the per-name band and the two caps, whole shares to add (to the band's
bottom, and the most that stays inside) or to trim back to the hard cap, how the last ranking sees
the name, and flags (list versus shares really held, fewer than the least number of names, fewer than 5 sectors,
Core over its target). The typed list still sets what is Core; nothing was converted or removed,
so existing lists work unchanged. Buying and selling arrive in phase 5.

**Phase 4 revised (holdings are detected, not typed):** the Holdings tab no longer reads the
typed Core shares list. Core is every long share position the account holds, read from the broker
on each refresh, so a stock sold at Schwab leaves the tab by itself. Shares that have covered
calls written are noted (covered versus uncovered). The typed list stays only for what the
beta-weighted delta leaves out.

**Phase 5, first part (proposals, read only):** `backend/app/core_manage.py` and the Core page's
Proposals tab list what the plan would sell, trim and buy today, each with its reason, and place
nothing. Cash to spend is cash and sweep (never margin) less the Reserve sleeve and the cash
unprotected short puts would need if assigned. Buys are whole shares, rounded down, toward the middle
of the per-name band: held names below the band first, then new candidates while there are fewer
than the least number of names. Sells use the blueprint's rules (outside the top 40% of the ranked
universe, net debt / EBITDA over 3.0, or FCF yield under half the Treasury); a fall inside the top 40%
is not a sell. Trims only past the hard cap. Stocks not in the ranking (index funds, unscreened) are
never bought, sold or trimmed, and get no band or caps. Holdings, Candidates and the sleeves now all
read the shares the account really holds. The Ranking table sorts on every column. Not built: placing
the orders (stock opening on tickets, sim stock fills, the guard hook, Propose level), the bear protocol
(phase 6) and CSP entry.

**Index fund setting (section 5.3), built:** Settings, Core stocks, Index fund: a switch (off by
default), the fund's ticker (default VOO), its share of Core (default 100%) and the small-account
fallback (on). The fund takes its share of the stock target; screened stocks get the rest, with their
bands and per-name caps computed on that rest. The fund is recognised by its ticker wherever it is held
(Holdings), is never sold or trimmed, is bought after the stocks from the cash they leave, and is exempt
from the caps. Fallback: with the switch off, fewer than 10 ranked stocks that fit a name's band means
the fund is used at 100% for the proposals. Not built: a leverage target for the fund, and the optional
rotate-out setting.

**Phase 5, second part (placing orders), built, live accounts only:** each Proposals row has "Review
order…", which runs the ordinary preview (guards, live gates, Schwab's own preview) and shows errors,
warnings and the limit (editable, starting at the mid price); "Place order" sends it only when nothing
blocks. Shares are bought to open only from the Core page (`core: true` on the order), long only, as a
limit order, and only when the Core lens is on for the account and the cost is within cash and sweep (no
margin). Sells are the ordinary closing share order. The live allowlist, `LIVE_TRADING` and the
one-tap-per-order rule apply as for options. Departure from this plan: the simulated account holds no
stock and had no share fills, so "simulate a month first" was not possible at first; see the next note. Not built: the Off/Notify/Propose/Auto automation level for Core (every order is a tap), the
guard hook that refuses an options trade because Core needs the money, and stock fills in the simulator.

**Shares in the simulated account, built:** the simulator now buys and sells shares (a share is one
dollar per point, not a hundred, and carries no commission). Shares bought from the Core page open one
"Stock" trade per symbol; more shares of the same symbol join it, and a sell closes against it (partly
or fully) without needing a trade id. Cash is the simulator's own balance and a buy is refused beyond it.
The simulated positions carry assetType EQUITY like Schwab's, so Holdings, Candidates, the sleeves and
Proposals read them the same way. Schwab's preview is skipped for simulated shares. Not simulated: stock
maintenance margin, dividends and splits.

**Phase 6 (bear protocol and quarterly schedule), built:** `backend/app/core_bear.py`. Bear: SPY down
by the trigger (default 20%) from its two-year high pauses all Core buying, fund included, except
top-quality stocks whose through-the-cycle FCF yield has reached the Treasury plus 4 points (settings:
trigger and spread); sells and trims go on. A table shows the price at which each top-quality stock
reaches that yield (the strike a cash-secured put would aim at); the app places no puts. Schedule:
with Automation level on Notify (Settings, Core stocks), the ranking is read again every 90 days (a
setting) and a message says how many buys, sells and trims the plan has per account; the level cannot
be automatic because every order is a tap. Bug fixed on the way: Proposals failed with HTTP 500 when
the account held a ranked stock, because the saved Treasury (a date and a yield) was used as a number.
Not built: cash-secured put entry for Core, the scale-in by drawdown level (-20, -30, -40%), the
gross-exposure cap counting put assignment, and the PM-floor de-risking order (section 5.5).

**Round of remaining items, built:** (1) The Reserve fund (default SGOV): its market value counts
toward Reserve, cash is held back only for what it does not cover, and it is not Core stock. (2)
`docs/BUFFETT.md` is a guide in the app (`/guide/buffett`), linked from the Core page. (3) A company that
tags no share count gets one from net income over diluted EPS, read inside one filing so splits cancel
(flag "share count derived from net income and EPS"); the company cache is versioned fund3. (4)
Optional rotate-out of the index fund (off): when stock buys lack cash, propose selling fund shares,
with the tax-lot caveat. (5) `core_puts.py`: in a bear, cash-secured puts on top-quality stocks at the
strike where the resume yield is met, a third of a name's budget per drawdown level (-20, -30, -40%),
capped by room and by free cash. (6) `core_leaps.py`: with a leverage target above 1.0 on a LEAPS account,
deep in-the-money calls (delta 0.80 or more, 12 to 24 months) sized to the exposure the target asks for
within a premium cap of 10% of Core equity and free cash; held LEAPS inside 180 days are flagged for a
roll. Not built, and why: short box spreads (the buying power a box takes has not been measured, plan
phase 0, and boxes are portfolio margin only); the portfolio margin floor de-risking order (section
5.5, portfolio margin only, unverifiable without such an account); the stress test repricing LEAPS at
the stressed price; excluding Core LEAPS' delta from the portfolio delta; a leverage target for the
index fund; the SIC cross-check; the guard that refuses an options trade because Core needs the money;
Bob on Fire and LEAPS as scanner trade types.

**Last round, built:** (1) A guard in the order check: with the Core lens on, an options trade is
refused when its buying power would use cash the Reserve still needs (`reserve_short`). (2) SIC cross-check:
each company's SIC code is read from EDGAR's submissions file (one small request, added to saved
companies as they are next used) and a disagreement with the index sector, for financial, real estate
and utility names, is shown as a flag; it never drops or keeps a stock. (3) Long LEAPS calls (180 days
or more, a single long call) on a core symbol are left out of the portfolio's beta-weighted delta, like
core shares. (4) The stress test reprices held LEAPS at the stressed price (intrinsic value only, so a
call that ends out of the money is worth zero) rather than at linear delta (`core_leaps.stress`). (5)
Portfolio margin only: `core_derisk.py` lists the section 5.5 order when stress equity is within the
warning buffer of the floor: stop new risk (Proposals shows none), options to close, the cash that would
restore it, then stock to trim, all proposals. Not built: short box spreads and their roll ladder and
repayment (steps 3 and 6 of 5.5), which wait on the phase 0 measurement and a portfolio margin account;
a leverage target for the index fund (the plan does not say what it would do).

**Box spreads, built (portfolio margin only):** `core_box.py` and the Core page's Box spreads section.
A short SPX box is recognised as its own trade kind ("Short box" / "Long box", index options only, never an
inverted iron condor) with its face value; it is left out of options buying power and every automanage rule.
When the allocator wants box financing and the account is portfolio margin, boxes are switched on and the
measured requirement is entered (phase 0, still yours to do), Proposals shows a box on strikes near the money
`box_width` points apart about a year out (a new maturity first, so they ladder, no maturity over a third of the
debt), priced at the natural credit, with the rate it implies; it is blocked above the 10-year Treasury plus
`box_max_spread` (0.5 points, my default). The order is placed from the Core page (a four-leg order with the
box flag: portfolio margin, measured and on, the right shape, net liq over the $100,000 minimum). Held boxes
get a roll plan: flagged early at 90, 60 and 30 days, a roll proposed from 45 days out, "repay" when a roll
cannot be opened, and a check that the Reserve plus cash covers the face, so stock is never sold to repay.
A setting says whether Schwab's net liq already counts the box debt (assumed yes; untick if it does not and
the cost of closing the boxes is taken off). The de-risking order (5.5) now includes the roll and repay steps.
None of it is verified against a portfolio margin account: Schwab's requirement for a box, and whether SPX
box orders are accepted, remain the phase 0 test. The Core leverage target already sets how much stock Core
owns (G = L x E); a separate index fund leverage target is not built because nothing asks for one.

**Cleanup:** the typed Core shares list (Settings, Portfolio) is gone. With Core stocks on for an account,
the stocks the screen ranks, the index fund and the reserve fund are Core automatically: their shares, the
covered calls on them and long LEAPS calls (180 days or more) are left out of the beta-weighted delta, and the
scanner writes no covered calls on those shares. The old saved `core_shares` setting is no longer read. The
page and nav tab are named "Core stocks", the money split sits in a collapsible line above the tabs.
