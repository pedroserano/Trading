# Plan: Core stocks, the Buffett lens, beside the tastylive options lens

Status: a plan for review. Nothing here is built. The open questions are at the end.

## 1. The idea in one paragraph

The app gets a second lens on the same account. The options lens (tastylive mechanics) stays
as it is. The core lens (Buffett mechanics) picks, sizes, buys, holds and trims a concentrated
set of quality stocks. The two share one account and one pool of money, split by a simple rule:
**core positions take cash first, and options work with the buying power that is left.** Each
lens has its own rules, its own page, its own settings and its own explanation text. Neither
changes how the other behaves, except through the shared money.

## 2. How it stays out of the way

| Today | After |
|---|---|
| Positions page: every position is an options trade or loose shares | Shares tagged **Core** show in their own block above the options trades. Loose shares stay as they are. |
| Watchlist: one list, drives the options scanner | The same list, plus a **Core universe** (section 5). The options scanner keeps reading only the Watchlist. |
| Scanner page: options finds | A **Core** tab beside it: ranked stocks and "buy now" candidates. Options finds are untouched. |
| Settings: tabs | A new **Core** settings tab. Existing tabs gain no core settings, except where a setting is shared (section 6). |
| Automation: per-trade levels | Core positions get their own small rule set (section 7), with the same four levels: off, notify, propose, auto. |
| Explanation text per rule | A **Core mechanics** explanation page, written the same way as the tastylive one, with the research cited. |

The Core tab and the Core settings are the only new top-level places. Nothing in Positions,
History, Trade or the ticket loses a feature. A core stock is still a stock position, so
covered calls, collars and the Would own list keep working on it.

## 3. What the Buffett mechanics are (the rules the app encodes)

From the blueprint you supplied, in the order the app applies them.

1. **Hard exclusions.** Net debt / EBITDA over 2.0, interest coverage under 8.0, free cash flow
   positive in fewer than 8 of the last 10 years, diluted shares growing over 2% a year.
   Regulated utilities and financials are judged on the alternatives in the blueprint
   (Tier 1 capital and ROE), not these.
2. **Composite score, 0 to 100 within each GICS sector.** Quality 35%, Intangible moat 25%,
   Low risk 20%, Valuation 20%, each the equal-weighted mix of the metrics listed.
3. **Gatekeeper on the top 30.** Free cash flow yield must beat the 10-year Treasury by at
   least 1.5 points. A moat note you confirm by hand (the app cannot judge a moat; it asks).
4. **Portfolio.** 15 to 20 holdings, 5.0% to 6.5% each at purchase, at least 5 sectors, never
   over 20% in one name.
5. **Hold through runners.** No trimming because a winner grew. Trim only past the single-stock
   cap, or when its FCF yield falls under half the 10-year Treasury.
6. **Sell rules, checked quarterly.** Out of the top 40% of the universe, net debt / EBITDA over
   3.0, or FCF yield under 0.5x the Treasury. Falling from rank 5 to rank 25 is not a sell.
7. **Bear market protocol.** S&P 500 down 20% or more: no new core buying until yields on the
   top-ranked stocks reach Treasury + 4%.
8. **Leverage.** Per the margin type (section 6).

## 4. Data: the part that needs a decision

Schwab does not serve the fundamentals these rules need (ROIC, R&D, gross margin history,
10 years of free cash flow, share counts). Beta and volatility can come from price history the
app already reads. So the core lens needs one new data source:

- **SEC EDGAR "company facts"** (free, no key, XBRL filings). It carries the statements the
  metrics are built from, for every US filer. It is slow-moving data, read once a quarter and
  cached in Postgres. It also carries 13F holdings for the confirmation step.
- **10-year Treasury yield**: the Treasury's own daily yield-curve file (free), or FRED.
- Only ticker symbols are ever sent to these services, never account, name or position data.

Alternative: a paid fundamentals API. Cleaner data, but a key to hold and a monthly bill. I
recommend EDGAR first. The cost is that I write the metric definitions myself (tag mapping for
revenue, R&D, capex and so on), and some companies will have gaps, which the app shows as
"not enough data" and excludes rather than guesses.

## 5. The universe (the second watchlist)

A separate **Core universe**, not the options Watchlist, for three reasons: it is a different
size (hundreds of stocks the blueprint wants across S&P 400 and 600, where most options
underlyings are mega caps), different columns (score, FCF yield, sector, not IV rank), and the
options scanner must not start trading names just because they were added for research.

- Starts from an index list you choose (S&P 500, 400, 600) plus any symbols you add.
- A stock can be on both lists. The Core universe shows a badge when a symbol is also on the
  options Watchlist, and the Watchlist shows one for Core holdings.
- No cap on either list, same as the Watchlist today.

## 6. Money, margin and the settings that overlap

**One pool, two sleeves.** Core's share is a setting, 60% of net liquidating value by default
(about 10 to 12 holdings at 5 to 6%), with a 10% reserve and 30% left for options. Options see what is left, and every
existing options limit (the VIX-based buying-power ceiling, the notional cap, the correlation
warnings) works on that remainder. The reserve (T-bill or money-market, 10 to 20% under Reg T)
is a floor neither lens spends.

**The margin type setting you already have** (Reg T or portfolio margin) drives the core lens
the way your notes say:

| | Reg T / cash | Portfolio margin |
|---|---|---|
| Target exposure | 1.0x, up to 1.25x via LEAPS | 1.0x, up to 1.35x to 1.45x with a box spread |
| Box spreads | not offered | offered, hard cap 1.50x |
| Leverage tool | deep ITM LEAPS (0.80+ delta, 12 to 24 months) | box spread, or LEAPS |
| Reserve | 10 to 20% | smaller, 5 to 10% |

**Your standing rule: no margin, only cash and sweep count.** The blueprint's box spread
borrows. I will build the box spread tool last and keep it off by default, so the default
behaviour of every account matches your rule. See question 1.

Other settings that will be respected where they overlap: the daily loss limit and the
sign-in-lapse hold (both pause core automation too), the cash and sweep accounting used for
Would own, the earnings calendar (a core purchase is not blocked by earnings, but the screen
shows the date), and the per-account structure (each Schwab account has its own core settings).

## 7. Automation for core, by level

Same engine, same four levels, same refusal-and-history logging as options.

- **Rank** (quarterly, plus on demand): rebuild scores; list what fell out of the top 40%.
- **Buy**: new cash, dividends and freed capital go to the top-ranked names that pass the
  Treasury spread rule and have room under the 20% cap. Orders at mid, stepped like the
  options orders. Defaults to **propose**, never auto, until you change it.
- **Sell**: only the three sell rules. Always **propose** by default.
- **Trim**: only past the single-stock cap or the yield rule.
- **Bear protocol**: pauses the Buy rule on an S&P drop of 20%.
- Every action has a plain-language reason in the trade's history, as the options ones do.

## 8. Options trade types on your list (separate from the core lens)

LEAPS and Bob on Fire are options trades, not Buffett value investing. They belong to the
options lens, get their own builder on the Trade page and their own management rules, and are
built after the core lens, on their own schedule. Only one use of LEAPS belongs to core: the
deep in-the-money call (0.80 delta or more, 12 to 24 months) as the Reg T leverage tool the
blueprint names. No further Bob on Fire rules exist beyond your notes, so it is built as the
structure with your settings and the standard undefined-risk limits, and no special automation.

## 9. Build order

1. Data layer: EDGAR facts, Treasury yield, Postgres cache, with tests on real filings.
2. Metrics and the score, exclusions, gatekeeper. A read-only **Core** tab to look at ranks.
3. Core universe list and the badges on both lists.
4. Core positions: tagging, weights, the 20% cap, sector counts. Positions page block.
5. Settings tab and the explanation page.
6. Core automation at notify and propose only. Then auto, if you want it.
7. Deep ITM LEAPS as the Reg T leverage tool, with its roll rule.
8. Bob on Fire.
9. Box spread tool, PM only, off by default (if you want it at all).

Each step is a separate push and leaves the options side untouched. Steps 1 and 2 are the
ones to look at before going further: if the scores do not look like what you would pick, the
rest is wasted.

## 10. Decisions

1. Box spreads: yes, portfolio margin only, off by default, priced against the Treasury curve.
2. Fundamentals: SEC EDGAR.
3. Bob on Fire and LEAPS: options lens, not core.
4. Core share: 60% of net liquidating value by default (10% reserve, 30% options), a setting.
5. Liquidity screener: not built (the scanner already screens, and stars show on manual lookups).
