# Twelve books against the app's theory

A review for you to read, not a change to the app. Nothing here has been built. It replaces my
first draft, which was based on chapter summaries and selected passages and not on a full
reading (see section 1).

## 1. How this was read, and what went wrong the first time

You sent 13 files; 12 are different books (the second copy of Hull's *Fundamentals of Futures
and Options Markets*, the 8th edition, is byte-for-byte identical to the first, so it was read
once). My first draft read the contents pages, chapter summaries and a few passages, and I said
so only at the end. This version had every book read in full, in order, by 22 separate readers
(long books split into parts so each part fit in one reader's memory). Each wrote notes: coverage,
a chapter-by-chapter summary, the ideas that bear on the app (marked SAME, DIFFERENT or NEW), and
cautions. **The 22 notes files are in `docs/book-notes/`.**

What I did myself: read the readers' reports, and read the "ideas" sections of the notes for
Fisher, Klarman, Ayres and both Sinclair books in full. For the other books I rely on the
readers' reports and have not re-read their notes in detail. I did not re-read the books. The
readers worked from epub text with the figures, tables and many formulas lost, and said so where it
mattered. Where a reader's comparison with the app rested on only part of the app's guides, I
re-checked it below or marked it.

| Book | Read | Left out by the reader |
| --- | --- | --- |
| Fisher, *Common Stocks and Uncommon Profits* | Preface to appendix, all chapters | A page-number list, index |
| Klarman, *Margin of Safety* | Introduction to ch. 14 | Index, acknowledgements |
| Taleb, *The Black Swan* | All text, two readers | Bibliography entries |
| Ayres, *Lifecycle Investing* | Introduction to ch. 9, notes | Index |
| Sinclair, *Volatility Trading* | All 15 chapters, references | Index, website instructions |
| Sinclair, *Positional Option Trading* | Intro to appendices, references | Index, licence |
| Hull, *Options, Futures and Other Derivatives* | All five parts | Number tables (N(x)), exchange lists, indexes |
| Hull, *Fundamentals of Futures and Options Markets* | All three parts | Index and repeated contents lists |
| Derman and Miller, *The Volatility Smile* | All text, two readers | Index |
| Natenberg, *Option Volatility and Pricing* | All text, two readers | Back of the index |
| Taleb, *Dynamic Hedging* | All text, two readers | Bibliography |
| Passarelli, *Trading Options: Greeks* | Front matter to ch. 17 | Index, licence |

Corrections to my first draft, found by the readers: Sinclair's two claims I had put under
*Volatility Trading* (premium highest in the shortest expirations, stops hurt) are in *Positional
Option Trading*; Ayres' 64 percent loss was for a monthly-rebalanced 2:1 portfolio, and I had
omitted that his leverage is tied to human capital and ramps down; I wrongly said the scanner
prefers indexes and ETFs first. I also said the Dow study showed "several stocks losing", which
is right, but the book's point is wider: the premium is mostly an index effect.

## 2. The books in brief

**Fisher, *Common Stocks and Uncommon Profits* (with *Conservative Investors Sleep Well* and
*Developing an Investment Philosophy*).** Buy outstanding growth companies and hold them for
decades. Fifteen points judge a business; most are qualitative (research that pays, management
candour, labour relations, depth of management) and are learned by "scuttlebutt", asking
customers, suppliers and competitors. Own few stocks (over twenty is "financial incompetence",
ten or twelve usually better). Sell for three reasons only: a mistake, the company no longer meets
the points, or a clearly better use of the money; never for forecasts or because the price has
risen. Dividends matter little. Buy during a company-specific temporary setback. Do not quibble
over small price differences for a truly outstanding company. Cautions: 1950s to 1970s examples,
survivorship in the stocks he reports, no data behind his performance claims, and the book
contradicts itself on selling overpriced stocks.

**Klarman, *Margin of Safety*.** Capital preservation first. The margin of safety is in the price
paid, set against a conservative value estimate; hold cash when nothing qualifies; sell when price
reaches value or the reason you bought is gone; compare each holding with the best new bargain.
Risk is permanent loss, not volatility or beta. EBITDA is "nonsensical" because it ignores
capex; use free cash flow. Be wary of intangible "franchise" value. Hold 10 to 15 names; leave room
to average down. Stop-losses and mechanical sell rules are criticised; so are index funds and
covered-call income funds. Cautions: 1991, mostly his own winners, no backtests, no number for the
required discount, and his anti-indexing predictions did not hold.

**Taleb, *The Black Swan*.** Rare, high-impact events dominate and bell-curve models understate them.
Short-premium selling is a "negative Black Swan" business: it can look safe for years and then lose
everything; win rate is the wrong scoreboard and the size of the worst loss matters. His barbell is
about 85 to 90 percent in the safest assets and 10 to 15 percent in capped-loss speculative bets;
avoid the "medium risk" middle. Distrust value-at-risk, correlation and Sharpe ratios as measures of
risk. Cautions: anecdote and blow-ups he chose, the barbell numbers are illustrative, no usable
numeric rules.

**Ayres and Nalebuff, *Lifecycle Investing*.** Future savings are bond-like, so young savers hold too
little stock; use leverage early (about 2:1, never more), ramping down as savings grow, to spread
exposure across a lifetime. Backtest: 96 overlapping working lives on US data (1871 to 2009); a
200/83 plan beat the 75/75 and 90/50 benchmarks in every cohort. The tool is a two-year deep
in-the-money index call (strike about half the price), whose financing rate they compute as
(call + strike - price) plus forgone dividends plus commissions, annualised, about 4 percent over
1996 to 2008. Rebalance by selling when the market moves more than 10 percent; never double down.
A cautionary case was wiped out by 4:1 leverage, naked puts and concentration. Cautions:
overlapping cohorts, cheap borrowing assumed, the backtest assumes monthly resets that LEAPS do not
give, the book backs index exposure and not stock picking.

**Sinclair, *Volatility Trading* (2nd edition).** The edge is the gap between implied and forecast
realised volatility, captured with cost-aware hedging and sound sizing. The variance premium is
mostly an index effect and not present for individual equities (Dow stocks, 30-delta strangles,
2002 to 2010: from -11 percent to +93 percent total, several with 80 to 90 percent drawdowns). It is
about 28 percent of realised volatility when VIX is under 20 and shrinks to negative above 50.
Never stop out just because you lost money; size by edge and variance (trade smaller when
uncertain); shrink estimates; margin is not a risk measure. Keep records; note every override.
Earnings: short front straddle won 64 percent with win/loss size 0.69 (73 stocks, 2005 to 2010).
Cautions: 2000 to 2012 samples, 2-cent spreads and weekly delta hedging assumed, curve-fit filters.

**Sinclair, *Positional Option Trading*.** Find an edge with evidence and a reason it exists, pick
the structure, size it, remember what you do not know. The variance premium is highest in
short-dated options and in far out-of-the-money puts, almost absent in long-dated options and OTM
calls. Strangles win more often than straddles (78 versus 57 percent) but their worst case is much
worse; "there is no magic in selling strangles". Stops lower mean and median in simulation (10 to
9.6 percent, median 8.6). Covered calls earn two factors, equity exposure and the premium.
Post-earnings drift continues about three months; earnings-induced reversals; sell volatility in
contango; weekend and overnight decay; crash grid of -10/-20/-30 percent with IV at 30/80/120
percent; premium is best at mid-level VIX, not at the highest. Kelly must be cut for negative skew
and uncertainty. Cautions: simulations on one-year options on a $100 stock; some conflicts
between chapters on which stocks carry the richest premium; the 45-day and 50 percent rules are not
discussed.

**Hull, *Options, Futures and Other Derivatives* and *Fundamentals of Futures and Options Markets*.**
The dealer-oriented standard text: futures and swaps, parity and bounds, early exercise, strategies,
Greeks, binomial and Black-Scholes, smiles, value-at-risk, credit and exotic options, rate models,
and a chapter of derivatives mishaps. Most pages do not touch a retail Reg T account. What does:
a box is risk-free only with European options; American calls are exercised early only just before an
ex-dividend date; ordinary cash dividends do not adjust option terms; delta-only value-at-risk
understates short-option risk, so reprice the whole book; correlations rise in stress; LTCM,
Metallgesellschaft, Orange County and Lehman failed on leverage and funding; employee stock options
are a real shareholder cost. Cautions: 2012 to 2014 data, LIBOR, dated margin rules, no evidence for
any of the app's numbers.

**Derman and Miller, *The Volatility Smile*.** Skew from Black-Scholes through local and stochastic
volatility. Skew is steepest at short expirations; the extra premium on OTM puts is largely crash
insurance; a short option's profit is gamma times the gap between realised and implied variance;
the true hedge ratio is the Black-Scholes delta plus vega times the change in implied volatility
when the stock moves, and models disagree on it (BSM delta overstates the right hedge ratio when skew
is negative, 0.54 versus 0.46 in one example); index put skew is structural but single-stock skew
is more symmetric. Cautions: no trading rules and no backtests; the text has scrambled equations.

**Natenberg, *Option Volatility and Pricing* (2nd edition).** Professional market-maker view.
Straddles and strangles are "the riskiest of all spreads"; size by margin for error in volatility
points; compare implied with expected realised volatility; short at-the-money premium near expiry
is the highest gap-risk position; vegas across expirations must be weighted (a book with zero total
vega can be short vega); 25-delta put minus call implied volatility is the standard skew gauge; a short
box is borrowing and has an effective rate; early-assignment tests for calls and puts; VIX predicted
the next 30 days of realised volatility only weakly (+0.16 in 2003 to 2012). Cautions: no evidence
that selling premium has positive expectancy (he says both that options are usually overpriced and
that models undervalue them because of gaps).

**Taleb, *Dynamic Hedging*.** Delta is a local, misleading number; judge risk by repricing the whole
book under large moves; theta per unit of gamma is the same at every expiry at a flat volatility, so
shorter expiry does not pay more per unit of risk; a short-option seller can lose more than the
premium, especially delta-hedged into a trend; stops fill badly in gaps and cluster at recent highs
and lows; correlations break in stress; a covered write was the classic broker trick, so show the
capped upside next to the premium. Cautions: 1997, institutional currency, rates and exotics; his own
studies cited without tables.

**Passarelli, *Trading Options: Greeks*.** A tutorial on how the Greeks behave, with no backtests.
Says neither systematic buying nor selling of options has a statistical edge; selling one-standard-
deviation condors loses in the long run unless realised volatility comes in under implied; buy
calendars when back-month implied volatility is low and keep them off earnings; close before expiry
to avoid pin risk; check ex-dividend early assignment on short calls; portfolio margin is far more
favourable than Reg T. Cautions: 2012, rules of thumb that contradict each other.

## 3. Where the books agree with the app

- **Defined-risk losers run, wide stops on the rest.** Sinclair (*Positional*, stops cut a profitable
  strategy), Spina, Klarman (already cited). The app's 2x-credit rule sits at the loose end.
- **Never borrow, keep a floor of safe assets, survive first.** Klarman, Taleb (both books), Ayres
  (ceiling 2:1 and never margin-call exposure), Hull's mishaps. Reserve in SGOV, no broker margin,
  cash-only assignment, PM floor.
- **Sell premium against rich implied volatility, put side after drops, small size for events.**
  Derman, Natenberg, Sinclair (both books), Passarelli (but see differences).
- **Close near-expiry at-the-money risk.** Natenberg, Taleb (*Dynamic Hedging*), Hull (gamma and
  theta): the theory behind the 21-day rule, though none names 21 or 45 days.
- **Box spreads on SPX/XSP only.** Hull, Natenberg, Passarelli: European, cash-settled.
- **Covered call and short put are close cousins; the premium plus equity exposure.** Sinclair, Hull.
- **Free cash flow as the price test, no stops, sell on thesis break, no market-timed exits.**
  Klarman, Fisher.
- **LEAPS as financed stock without a margin call; cash for buying power.** Ayres, Sinclair (deep ITM
  calls are the only long calls that stay profitable when premium is rich).
- **Keep records, log overrides, plan the trade.** Sinclair (*Volatility Trading*).
- **Exclude areas the screen cannot analyse.** Klarman on banks and insurers; the app's default
  exclusion of Financials, Utilities and Real Estate.

## 4. Where they differ from the app

Ranked by how much they should worry you.

1. **The VIX buying-power ceilings run the opposite way to the evidence.** The app allows a larger
   share of net liq in use as VIX rises (25 percent under VIX 15 up to 50 percent above 40, half
   under PM). Two Sinclair books say the *proportional* premium is thinnest at high VIX
   (28 percent under 20, 14 percent at 30 to 40, negative above 50) and best at mid levels, and
   Natenberg found VIX a weak predictor of realised volatility (+0.16). The ceilings cap exposure and
   do not make you open more, and tastylive's argument is that rich IV pays; but the app should say
   it is choosing risk capacity over measured edge, and may want a ceiling that stops rising past
   about VIX 30.
2. **Selling premium on single stocks.** Sinclair: the premium is mostly an index effect and was
   weak or negative in several Dow stocks. Passarelli: no edge unless you hold a view that realised
   will come in under implied. The app sells single names by IV rank and IV over realised; History
   can tell you whether single names have paid.
3. **The 45-day entry.** Sinclair: premium highest in the shortest options and far OTM puts, almost
   absent beyond a year. Taleb: theta per unit of gamma is flat across expiries, so the edge is the
   richness of implied volatility, not the expiry. tastylive trades some premium for lower gamma.
   The research guide should state the trade-off.
4. **Strangle as the default.** Natenberg: strangles and straddles are the riskiest spreads.
   Sinclair: strangles win more often with a much worse worst case; "there is no magic" in them.
   The app defaults to strangles and limits straddles to very high IV. Defensible, but the win rate is
   not the right scoreboard (Taleb, Sinclair).
5. **No single "loss in a gap" number for the options book.** Taleb (both), Sinclair, Natenberg,
   Hull: reprice the whole book, not net Greeks; Sinclair gives a ready grid (-10/-20/-30 percent with
   IV 30/80/120 percent). The Core lens has a 40 percent model; the options lens has none.
6. **Fixed profit targets and mechanical rolls** (Klarman for stocks; Sinclair: "never exit a position
   when a trader with the same strategy and no position would want to enter"). Neither tests option
   exits, so this is a question about unproven numbers, not a refutation.
7. **Earnings fade ignores the surprise.** Sinclair: post-earnings drift for about three months;
   earnings-induced reversals. The app does not store the surprise.
8. **EBITDA in the hard checks** (net debt over 2 times EBITDA fails, over 3 times sells). Klarman
   calls EBITDA "nonsensical" because it ignores capex; he also wants capex checked against depreciation.
9. **Stock count and weighting.** Fisher ten or twelve, Klarman 10 to 15 best ideas weighted by
   bargain; the app 15 to 20 equal. Caps and equal weighting are the plan's choice from the 13F
   research.
10. **When to sell.** Klarman rotates to the best bargain and sells when price reaches value; Fisher
    sells only for fundamental reasons; the app sells on thesis break and a relative-rank line. A
    stock priced for perfection has no review rule beyond the caps.
11. **Bear markets.** Fisher and Klarman buy panics; the app pauses buying at an S&P drop of 20
    percent except for top-quality names at Treasury plus 4 points. Taleb says a fixed stress case
    anchored on past drops is a "suckers' method".
12. **Leverage.** Ayres' leverage is tied to age and savings and ramps down; the app holds the
    target fixed. Klarman and Taleb are against leverage altogether; Ayres thinks 2:1 is the ceiling.
13. **Beta and volatility as risk.** Klarman and Taleb reject them. Check which inputs the Low risk
    pillar uses.
14. **Indexing.** Klarman rejects it; Ayres favours it. The app uses it as a fallback and for part of
    Core.
15. **Dilution.** Hull treats employee options as a real cost; the app's share-growth check uses the
    reported count and does not adjust free cash flow for stock-based compensation.

## 5. Proposals

Ranked by value for effort. **doc** means only the guides change. Nothing is built.

### Options lens

1. **doc: a "what the evidence says" section in `RESEARCH.md`** covering items 1 to 4 and 6 of
   section 4, with Sinclair, Natenberg, Taleb and Passarelli cited. Label each rule a risk premium
   (persistent) or an inefficiency (decays), as Sinclair does, and state that the app's numbers are
   tastylive's, untested by these books.
2. **App: a gap-loss figure** on the Positions header: reprice every open trade at -10, -20 and -30
   percent with IV at 30, 80 and 120 percent (Sinclair's grid), as a share of net liq, with a warning
   past a limit set in Settings. Show worst loss beside win probability on the ticket (Taleb,
   Sinclair).
3. **App: reconsider the top of the VIX table.** Hold the ceiling at its VIX 30 level instead of
   rising to 50 percent, or make the cap a setting with an explanatory note. This is a risk-capacity
   decision, so it should be yours.
4. **App: IV against realised volatility next to IV rank, with earnings days removed from the realised
   window** (Sinclair, Passarelli, Derman). A stock that just reported shows inflated realised
   volatility for a month, so the filter misjudges it.
5. **App: earnings fade reads the surprise.** Store actual versus expected EPS and lean away from the
   drift side, or skip names with a large surprise.
6. **App: portfolio Greeks view and a price by volatility by days scenario grid** (Hull, Natenberg,
   Passarelli, Taleb), with vega weighted across expirations before netting (Natenberg).
7. **App: net the exit slippage and spread widening out of the 50 percent target, and show a gap-cost
   line** (Taleb, *Dynamic Hedging*).
8. **App: log proposals you skip and score them after 30 and 90 days; report drawdown duration and a
   Calmar-type ratio; shrink win rates from few trades** (Sinclair, *Volatility Trading*).
9. **App (small): ex-dividend early assignment** (Hull, Natenberg, Passarelli). The app already
   closes a short call likely assigned; the readers could not confirm it also covers deep in-the-money
   short puts when interest on the strike exceeds extrinsic value. Check before assuming.
10. **App (optional): sell volatility in contango, and a VVIX filter** (Sinclair, *Positional*; both
    rated medium confidence by him).

### Core Stocks

1. **doc: put Fisher's fifteen points beside "the moat is your call"** in `BUFFETT.md`, say the screen
   cannot judge about ten of them, and list them as questions to answer before pressing Place. Cite
   Fisher's three sell reasons beside the app's sell rules and name Klarman's "sell when price
   reaches value" as the rule the app deliberately does not use.
2. **App: a notes field on each Candidate** with the fifteen points as a prompt, plus a "why is it
   cheap" line (Klarman, Fisher). Core never acts on it.
3. **App: show the financing rate embedded in each LEAPS proposal**, including forgone dividends
   (Ayres' formula), against the Treasury yield, and warn when it is far above (Ayres, Hull,
   Natenberg: deep ITM options carry the most rate sensitivity). Block or warn when it approaches
   expected equity return.
4. **App: a free-cash-flow-based leverage test beside net debt over EBITDA, and a capex versus
   depreciation check** (Klarman). Adjust free cash flow for stock-based compensation (Hull).
5. **App: a second, harsher stress case** (55 percent fall, correlations at 1), a single-stock -40
   to -50 percent case (Fisher), and an absolute floor on the required free cash flow yield when
   Treasury yields are low (Klarman: a fixed +1.5 points implies very high multiples when Treasuries
   are at 2 percent; the floor is my suggestion, not his number).
6. **doc: cite Ayres in `CORE-PLAN.md` 5.4** (no margin call, loss capped at premium, ceiling 2:1,
   rebalance by selling after a 10 percent move, never double down), and say plainly that the app does
   not use his age-based glide.
7. **doc: name the barbell** in `BUFFETT.md` and say that the stock sleeve is the "middle" Taleb
   would avoid, so the Reserve and the stress test, not the screen, protect it.
8. **App (only if you ask): a "do not risk" amount and a glide setting for leverage**, and a
   question about whether your income is tied to markets (Ayres).

### Not recommended

- **A Kelly sizing engine.** Sinclair supports Kelly with big caveats; the app's buying-power ceilings
  already give a defined size.
- **Delta hedging with shares or futures** (Sinclair, Hull, Natenberg). The delta band does the work
  for this account, and hedging adds commissions and spreads.
- **Option pricing models beyond Schwab's quotes** (Derman, Hull). Market implied volatility is the
  quote.
- **Portfolio-insurance style "sell as it falls" overlays** (Hull, Natenberg, Klarman): they failed
  in 1987.
- **Adding to losing volatility trades** (Sinclair allows it only when the mean has not changed);
  the app would need a no-news gate first.

## 6. What I need from you

1. Which of the section 5 proposals do you want built? The doc-only ones I can do now.
2. Whether to change the VIX buying-power ceilings (proposal 3 for options).
3. Whether the Core stock count (15 to 20 equal-weight) is a choice you want kept given Fisher's
   and Klarman's smaller numbers; it is your plan, so I have not touched it.

## 7. Sources

- Philip A. Fisher, *Common Stocks and Uncommon Profits and Other Writings* (Wiley Investment Classics, 1996)
- Seth A. Klarman, *Margin of Safety* (1991)
- Nassim Nicholas Taleb, *The Black Swan*, second edition; *Dynamic Hedging* (1997)
- Ian Ayres and Barry Nalebuff, *Lifecycle Investing* (2010)
- Euan Sinclair, *Volatility Trading*, second edition (2013); *Positional Option Trading* (Wiley Trading, 2020)
- John C. Hull, *Options, Futures and Other Derivatives* (9th edition) and *Fundamentals of Futures and Options Markets* (8th edition)
- Emanuel Derman and Michael B. Miller, *The Volatility Smile* (2016)
- Sheldon Natenberg, *Option Volatility and Pricing*, second edition
- Dan Passarelli, *Trading Options Greeks* (Bloomberg Financial, 2nd edition)
