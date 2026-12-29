# Twelve books against the app's theory

A review for you to read, not a change to the app. Nothing here has been built.

## 1. What I read, and what I did not

You sent 13 files. Twelve are different books: the second copy of Hull's *Fundamentals of Futures
and Options Markets* (8th edition) is byte-for-byte identical to the first and was read once.

**How the work was split.** I did not read the twelve books myself. 22 readers each read one part of
a book from the epub text (long books were split so each part fit in one reader's memory) and wrote
notes: coverage, a chapter-by-chapter summary, ideas that bear on the app (marked SAME, DIFFERENT or
NEW) and cautions. Those 22 notes files are in `docs/book-notes/` (838 KB).

**What I read myself.** All 22 notes files, in full: every chapter summary, every list of ideas and
every list of cautions. My first two drafts of this review did not do that. The first used contents
pages and a few passages; the second used the readers' short reports and the "ideas" sections of five
notes files. You were right to object to both. This version is written from the full notes.

**What I checked against the app.** The readers compared each book with only parts of the app's
guides, so their SAME/DIFFERENT/NEW labels were provisional. I checked the ones that matter against
the code (`scanner.py`, `automation.py`, `dividends.py`, `buffett.py`, `fundamentals.py`,
`core_leaps.py`, `core_box.py`, `portfolio_view.py`, `guards.py`). Section 4 lists where that
changed the answer: several things the readers called new are already built.

**What I did not do.** I did not re-read the books, so a reader's quote or number is only as good as
their reading. The extraction lost almost all figures, tables and formulas, which the readers said
wherever it mattered. Where readers skipped material, it was:

| Book | Skipped by the reader | Other limits |
| --- | --- | --- |
| Fisher | A page-number list, index | |
| Klarman | Index, acknowledgements | |
| Taleb, *Black Swan* | Bibliography entries | Two readers, one per half |
| Ayres and Nalebuff | Index | |
| Sinclair, *Volatility Trading* | Index, website instructions | |
| Sinclair, *Positional Option Trading* | Index, licence | |
| Hull, *Options, Futures and Other Derivatives* | N(x) tables, exchange lists, author and subject indexes | Five readers; part 3 stops mid Ch. 24, part 4 mid Ch. 32 |
| Hull, *Fundamentals* | N(x) tables, indexes, repeated contents lists | Three readers |
| Derman and Miller | Index | Two readers |
| Natenberg | Index after its first 365 lines | Figures lost; Ch. 21 butterfly example garbled |
| Taleb, *Dynamic Hedging* | Bibliography (skimmed) | Two readers; tables and formulas missing |
| Passarelli | Index, licence | Exhibits of Greeks not reproduced |

Corrections to the first draft that still stand: two Sinclair claims I had put under *Volatility
Trading* (premium highest in short-dated options; stops hurt) are in *Positional Option Trading*;
Ayres' 64 percent loss was for a monthly-rebalanced 2:1 portfolio; I wrongly said the scanner
prefers indexes and ETFs first.

## 2. The books in brief

Each entry says what the book argues, the figures worth knowing, and the cautions the readers
recorded. Dates and sample sizes matter, so they are given.

### Fisher, *Common Stocks and Uncommon Profits* (with *Conservative Investors Sleep Well* and *Developing an Investment Philosophy*)

Buy outstanding growth companies and hold them for decades. Fifteen points judge a business; most
are qualitative (research that pays, management candour, labour relations, depth of management)
and are learned by "scuttlebutt": asking customers, suppliers, competitors and former employees. A
screen of figures can measure only a few of them: points 5 and 6 (margins), 13 (dilution) and parts
of 1 and 3.
- **Holdings.** Ten or twelve is better; over twenty is "financial incompetence". Five large growth
  stocks at up to 20 percent each is enough.
- **Selling.** Three reasons only: a mistake, the company no longer meets the points, or a clearly
  better use of the money. Never for market fear, "overpriced" or "it has gone up". His test for
  stalled growth: will per-share earnings at the next cycle peak exceed today's by at least as much
  as today's exceeded the last peak?
- **Buying.** Buy during temporary, company-specific trouble; stagger purchases; do not quibble over
  eighths; give each stock three years before judging.
- **Drawdowns.** A 40 to 50 percent fall in even the best stock in a depression is "not uncommon".
  Texas Instruments fell 80 percent from its 1962 peak and then more than doubled it.
- **Cautions.** 1950s to 1970s examples, survivorship in the stocks he reports, no data behind his
  performance claims, and the book contradicts itself on selling overpriced stocks and on
  diversification.

### Klarman, *Margin of Safety* (1991)

Capital preservation first. The margin of safety is in the price paid against a conservative value
estimate; hold cash when nothing qualifies (cash floats with the opportunity set); sell when price
reaches value; compare each holding with the best new bargain.
- **Risk** is permanent loss, not volatility or beta. Stop-losses are "crazy". EBITDA is
  "nonsensical" because it ignores capex; prefer free cash flow, guard against FCF flattered by capex
  cuts, and compare capex with depreciation.
- **Portfolio.** 10 to 15 holdings, best ideas weighted more. Do not buy a full position at once;
  leave room to average down.
- **Indexing and covered-call income funds.** He calls indexing "mindless" and says covered-call
  income funds erode capital. His predictions about indexing did not hold; the covered-call point is
  overstated.
- **Cautions.** 1991; mostly his own winners; no backtests; no number for the required discount. A
  fixed +1.5-point spread over Treasuries (the app's gate) implies a very high multiple when
  Treasury yields are low, so an absolute floor on required FCF yield is my suggestion, not his.

### Taleb, *The Black Swan* (second edition)

Rare, high-impact events dominate, and bell-curve measures (standard deviation, correlation, Sharpe,
value-at-risk) are unreliable where the tails matter ("Fourth Quadrant").
- **Short premium** is a "negative Black Swan" business: it can look safe for years and then lose
  everything. Win rate is the wrong scoreboard. Show probability together with consequence.
- **Barbell.** 85 to 90 percent in the safest assets (T-bills) and 10 to 15 percent in capped-loss
  convex bets; avoid "medium risk". Debt is fragility. Fixed stress tests anchored on past losses are
  "suckers' methods"; "big events don't have big parents".
- **Reading of his Table 1:** an unlevered stock portfolio is not Fourth Quadrant; short options,
  LEAPS leverage and boxes are. Covered writes are "a sucker's game" (one line, no data).
- **Survivorship.** Only 74 of the 1957 S&P 500 were still in it 40 years later, so any screened set
  carries survivorship.
- **Cautions.** Anecdotes and chosen blow-ups; the barbell numbers are illustrative; his own
  performance claims are unaudited.

### Ayres and Nalebuff, *Lifecycle Investing* (2010)

Future savings are bond-like, so young savers hold too little stock. Use leverage early (2:1 is the
ceiling), ramping down as savings grow, to spread equity exposure across a lifetime.
- **Tool.** A two-year deep in-the-money index call. Implied financing rate = (call + strike - spot)
  plus forgone dividends plus commissions, annualised: about 4 percent on average 1996 to 2008; 5.75
  percent in one example when VIX was above 40. Block when it approaches expected return.
- **Rebalance** by selling after a move of more than 10 percent; never double down. Monthly-rebalanced
  2:1 lost 64 percent in 2008 (73 percent unrebalanced).
- **Contraindications:** card debt, earmarked money, income correlated with markets, under about
  $4,000. The cautionary case ("MT") sold naked puts, concentrated in Citi and used card debt.
- **Caution on the evidence.** 96 overlapping 44-year cohorts (not independent); assumes cheap
  borrowing and monthly resets that LEAPS do not give; the CAPE adjustment is weak (59 of 86 cohorts)
  and he recommends only about ±10 percent. The book backs index exposure, not 15 to 20 stock picks.

### Sinclair, *Volatility Trading* (second edition, 2013)

The edge is the gap between implied and forecast realised volatility, captured with cost-aware
hedging and sound sizing.
- **Variance premium is mostly an index effect.** Dow stocks, 30-delta strangles, 2002 to 2010: from
  -11 percent to +93 percent total with 80 to 90 percent drawdowns. Premium as a percentage of
  realised volatility shrinks as VIX rises: under 20, 27.75 percent; 20 to 30, 19.78; 30 to 40,
  13.73; 40 to 50, 9.26; over 50, -11.52.
- **Rules.** No arbitrary stops; exit when the edge is gone; add to a vol trade against you only if
  your estimate of the mean has not changed. Size by Kelly with shrinkage; margin is not a risk
  measure.
- **Records.** Log overrides and rejected trades; report drawdown duration and Calmar. Judge implied
  against its own percentile and vol cone, and subtract the usual spread (VIX minus 30-day realised
  averaged 3.09 points). Mask earnings days from realised volatility.
- **Earnings.** Short front straddle: 64 percent win rate but win/loss size 0.69 (73 stocks, 2005
  to 2010, 2-cent spread). QQQ strangle tests: 10-delta Sharpe 1.32, 20-delta 1.21, 30-delta 1.14,
  ATM straddle 1.14.
- **Cautions.** 2000 to 2012 samples; weekly delta hedging assumed; a curve-fit EWMA filter.

### Sinclair, *Positional Option Trading* (2020)

Find an edge with evidence and a reason it exists, pick the structure, size it, remember what you do
not know.
- **Where the premium sits.** Highest in short-dated and far out-of-the-money puts, almost absent in
  long-dated options and OTM calls ("vega wounds but gamma kills"). Best at mid-level VIX: mean
  variance premium 2.61 at VIX under 13 and 5.87 above 24, with tails growing.
- **Strangle vs straddle.** Strangles win 78 percent against 57 for straddles, but the worst case is
  much worse; "no magic in selling strangles".
- **Stops and repair.** Stops lower mean and median (10 to 9.6 percent, median 8.6; trailing 9.4 and
  8.0). Broken-wing logic is wrong, because up and down tails are equal. "Repair is a misnomer".
  Calendars need overall IV overpriced.
- **Covered calls** work (BXM) and carry two factors (equity exposure and the premium).
- **Signals, with his own confidence ratings (out of 5):** post-earnings drift about three months (3);
  sell volatility in contango (3); earnings-induced reversals (1); overnight and weekend decay;
  VVIX; FOMC.
- **Sizing.** Kelly adjusted for negative skew and parameter uncertainty (about 0.05 times raw for a
  10 percent chance of over-betting). Crash grid: -10, -20, -30 percent with IV at 30, 80, 120.
- **Risk premia versus inefficiencies.** Risk premia persist; inefficiencies decay (alpha decay up to
  58 percent). Rules of Three and Five. Meta-risks: custody, Barings, Madoff. Execution: do not miss
  a trade over a nickel.
- **Cautions.** One-year GBM simulations on a $100 stock; his factor study contradicts his own
  Ch. 4 and 8 on which stocks have the richest premium; the book never tests 45 DTE, 50 percent or
  21 DTE; a Ch. 9 typo.

### Hull, *Options, Futures and Other Derivatives* (9th edition, Global) and *Fundamentals of Futures and Options Markets* (8th edition)

The dealer-oriented standard text, written for banks and corporates. Most of it is plumbing
(futures, swaps, credit, interest-rate models, exotics, weather and energy, real options). What
bears on the app:
- **Mechanics of options (Fundamentals Ch. 9-11; OFOD Ch. 10-13).** Put-call parity; a covered call
  is a short put; a box is risk-free only with European options (the $55/$60 box sold for $5.10,
  theoretical $4.93, is worth $5.26 as American); an American call on a non-dividend stock is never
  exercised early; with dividends it is exercised only just before ex-dividend, and not if
  D <= K(1 - e^-rΔt). Ordinary cash dividends do not adjust listed option terms; splits do. CBOE
  naked-option margin formulas (premium plus 20 percent of stock less OTM amount; 15 percent for
  broad index) are the 2012 minimums. Options over 9 months may be 25 percent borrowed (the app does
  not use it). N(d2), not delta, is the risk-neutral probability of finishing in the money.
- **Greeks (OFOD Ch. 19; Fundamentals Ch. 17).** For a delta-neutral book the change in value is
  theta times time plus half gamma times the move squared; theta and gamma are the same coin. Gamma
  is highest for short-dated at-the-money options. The "nightmare scenario" is short options staying
  near the money into expiry. Stop-loss hedging is a poor hedge (cost standard deviation stays near
  0.76 of the option price however often you monitor); delta hedging improves steadily. Banks set
  limits per Greek and run scenario grids of price and volatility.
- **Smile and tails (OFOD Ch. 20).** Since October 1987 equity skew is steeper on declines
  ("crashophobia" and leverage). Real daily moves beyond 3 SD: 1.34 percent of days against 0.27
  under a normal (12 currencies, 10 years). A 5-SD day is "not uncommon ... once or twice every 10
  years". Implied volatility rises with maturity when short-dated vol is low and falls when it is
  high. A single known jump (a binary event) gives a "frown", with implied vol peaking at the money.
  Calls and puts at the same strike must have the same implied vol (parity).
- **Risk measures (OFOD Ch. 22-23).** Value-at-risk: same VaR, very different tails. A
  negative-gamma (short-option) book has a heavier left tail than normal VaR shows, and linear VaR
  "tends to give poor results for low-delta portfolios". Equal-weight and EWMA gave VaR of $217,757
  and $471,025 on the same day; correlations rose in the crisis (FTSE-CAC 0.918 to 0.971).
- **VIX (OFOD 26.16).** Since 2004, VIX is a model-free variance-swap rate from a strip of OTM
  options weighted 1/K², not an average of ATM implied vols.
- **Credit (OFOD Ch. 24-25; Fundamentals Ch. 23).** Defaults cluster: annual default rate ranged from
  0.09 percent (1979) to 5.35 percent (2009); recoveries fall when defaults rise. Risk-neutral default
  probabilities are several times the historical ones, so investors are paid for systematic risk (the
  same logic as the variance premium). Merton: equity is a call on assets, so leverage raises equity
  volatility.
- **Mishaps (OFOD Ch. 36; Fundamentals Ch. 25).** LTCM, Metallgesellschaft, Orange County, Lehman,
  Barings, Allied Lyons (lost $150m selling dollar-sterling calls). Limits must bind even when a breach
  makes money. A 60 percent direction hit rate is "doing well"; with 16 traders, one will make money
  four quarters running by luck (1 in 16 each). Twenty stocks each 10 percent return, 30 percent
  volatility, correlation 0.2 give 10 percent return at 14.7 percent volatility. Beware crowded
  strategies and liquidity risk. A hedge looks worse than no hedge about half the time.
- **Other.** Employee stock options are a real cost; dilution is priced in at the grant. Portfolio
  insurance failed on 19 October 1987. A 10-year "stocks beat bonds" guarantee is a put worth about 17
  percent of the fund. Treasury yields are a slightly low proxy for the risk-free rate. A box's
  "profit" is a financing rate (Kidder Peabody booked financing cost as profit). T-bill discount
  quotes understate the true yield.
- **Cautions.** 2012 to 2014 data, LIBOR, T+3, January-only LEAPS; most of the book is institutional;
  the book offers no evidence for any of the app's numbers (45 DTE, 50 percent, 21 DTE, IV rank,
  Treasury plus 1.5). It never asserts or tests that implied exceeds realised.

### Derman and Miller, *The Volatility Smile* (2016)

From Black-Scholes through local and stochastic volatility.
- A delta-hedged position's P&L is half gamma times S² times (realised minus implied variance);
  theta is the price of convexity.
- Implied usually exceeds realised (asserted, with no data). Index skew is structural, crash insurance
  steepest at short expiries; single-stock smiles are more symmetric.
- The true hedge ratio is Black-Scholes delta plus vega times the change in implied vol per move in
  the stock (a 0.54 call delta becomes about 0.46; reality sits between sticky strike and local vol,
  about 1.5 on the Kamal-Gatheral scale). The jump-diffusion fit needs a 45 percent jump, which is a
  crash premium. Delta is a risk-neutral, not real-world, probability.
- No-arbitrage bounds can sanity-check quotes. VIX is a variance-swap strike. Models are a quoting
  language; none fits time-invariantly.
- **Cautions.** No backtests; nothing on 45 DTE, 50 percent or 21 DTE; the XOM sticky-delta example
  is garbled in the text.

### Natenberg, *Option Volatility and Pricing* (second edition, 2015)

A market maker's text, theory and worked examples, no empirical studies.
- **Risk.** Straddles and strangles are "the riskiest of all spreads", long or short; butterflies and
  condors the least; size by margin for error in volatility points ("a 2 percentage point margin for
  error may be no margin for error at all"); do not enlarge a position while adjusting.
- **Volatility.** Compare implied with expected realised, not with its own range. The longer a trade
  is held, the more realised volatility matters. In 2003 to 2012 the change in VIX predicted the next
  30 days of realised volatility only weakly (+0.16); VIX and the S&P moved -0.74 together.
- **Greeks.** ATM options near expiry in low volatility are "among the riskiest options one can
  trade". Vega is not additive across expirations (a book with zero total vega was short 4.08 per
  point of front-month IV). Greeks are a snapshot; graph the position over price, vol and time.
- **Skew.** 25-delta put IV minus 25-delta call IV is the usual gauge; with skew a -20 delta put
  behaves like -15 when the stock rises.
- **Early exercise.** A call is an early-exercise candidate only if dividend exceeds volatility value
  plus interest value, and only the day before ex-dividend; a put when interest on the strike exceeds
  volatility value plus dividend. "If I owned this option, would I logically exercise it now?"
  Margin may not cover early assignment, so a cash squeeze can force liquidation.
- **Pin risk and boxes.** Short ATM into expiry is a pin risk (cash-settled index options have none).
  With European cash-settled options a box is lending or borrowing; selling at 9.70 instead of 9.80
  for three months is borrowing at about 12 percent instead of 8.
- **Other.** Lambda (elasticity) measures LEAPS leverage. Four managers with average returns 9, 10,
  12, 8 percent compound to 44.3, 37.5, 33.2, 46.9: volatility drag. Buying cheap ATM options in the
  last days is a gap bet ("most will lose").
- **Cautions.** Says options are usually overpriced (implied above realised up to 10 points for much
  of 2002 to 2010, but misses of -50 and +20 in 2008) and also that models undervalue them because of
  gaps; he gives no net edge for selling premium. The VIX-futures material is dated (2012).

### Taleb, *Dynamic Hedging* (1997)

Institutional, mostly currency, rates and exotics.
- Delta is local and misleading; stress by repricing the whole book under large moves ("lock delta":
  what the book is worth if every option is exercised); firms that survive large shocks are those
  that did not trust "scientific" risk managers.
- Theta per gamma ("alpha") is the quality measure and is the same at every expiry at a flat vol, so
  selling very short options does not collect more per unit of risk.
- A seller can lose more than the premium: a 20-delta 30-day call sold for $190,000 lost $440,000 when
  delta-hedged into a daily rally.
- Stops and stop-hedges cause liquidity holes; stops cluster at recent highs and lows; exit slippage
  is where edge disappears (4,000 yen calls slipped 5.25 ticks).
- Correlation is volatile. Do not use Sharpe on nonlinear strategies or on linear ones traded with
  stops. Track records: "nobody counts the monkeys".
- Delta is not the probability of finishing in the money once there is skew; the covered write was the
  broker's classic trick, so show the capped upside beside the premium.
- **Cautions.** 1997; his own unpublished studies cited without tables; the second half is almost all
  exotics; dismisses GARCH without a test; his "decay at fair vol is zero in expectation" conflicts
  with the app's premise that selling premium has an edge, which he neither supports nor refutes.

### Passarelli, *Trading Options: Greeks* (second edition, 2012)

A "how-come, not how-to" tutorial, no backtests.
- States that neither systematic buying nor selling has a statistical edge, because the market prices
  implied volatility ("fair game"). Selling one-standard-deviation condors loses in the long run
  unless you believe realised will come in below implied; max loss is 3 to 5 times max profit.
- Compare IV with 30-day realised volatility (nine chart patterns). Short puts get a "double whammy"
  when a fall lifts IV. "Would I do it now?": close any position you would not open today at current
  prices.
- Do not sell a 45-55 two-month strangle for 0.10 ("risking dollars to make a dime"). Close only the
  short leg of a far-in-profit spread and keep the cheap wing.
- Calendars: back-month IV in the lower third of its 12-month range, off earnings, prefer OTM; "rolling
  for a free call" is "Russian roulette".
- Check ex-dividend early assignment; portfolio margin is far more favourable than Reg T; net
  portfolio Greeks and the P&L at set moves up and down matter more than single-trade Greeks.
- **Cautions.** 2012; rules of thumb that contradict each other (no edge, yet sell when IV is 5 to 10
  points over realised; take losses quickly, yet "nobody ever went broke taking a profit").

## 3. Where the books agree with the app

- **Never borrow from the broker, keep a floor of safe assets, survive first.** Klarman, Taleb (both
  books), Ayres (2:1 ceiling, no margin-call exposure), Hull's mishaps, Natenberg ("how much margin
  might be required to maintain it"). The Reserve in SGOV, cash-only assignment, no margin and the PM
  floor are all in line.
- **Close near-expiry at-the-money risk.** Natenberg, Hull, Taleb (*Dynamic Hedging*), Passarelli: the
  theory behind the 21-day rule, though none of them names 21 or 45 days or tests them.
- **Short options are a risk premium, not an arbitrage, and the app does not claim otherwise.** Hull
  (risk-neutral versus real-world), Sinclair, Derman. But see section 5 on what the evidence does and
  does not say.
- **Defined-risk losers run to expiry; no mechanical stops on those.** Sinclair (*Positional*), Klarman,
  Taleb on stop-loss cascades, Hull (stop-loss hedging).
- **Box spreads on SPX/XSP only.** Hull, Natenberg, Passarelli: European and cash-settled, so no early
  exercise and no pin risk. The app's `core_box.py` already computes the implied annual rate, which is
  exactly Natenberg's and Hull's point that a box is borrowing.
- **Covered call and short put at one strike carry nearly the same risk.** Hull, Natenberg, Passarelli,
  Sinclair.
- **Free cash flow as the price test; sell on thesis break, not on market moves or price stops.**
  Klarman, Fisher.
- **Do not hold the screen's blind spots.** Klarman on banks and insurers; the app excludes Financials,
  Utilities and Real Estate by default.
- **Correlation and expiration spreading, small event sizes, spare capital only.** Hull (diversification
  arithmetic), Natenberg, Taleb.
- **Calendars when IV is low, with back-month IV not well above front, kept off earnings.** Passarelli,
  Natenberg, Hull.
- **Selling is better after a drop, and the put side is richer.** Hull and Derman on skew and its
  steepening in falls; Passarelli's "double whammy" is a caution, not a contradiction.
- **Cash-secured puts at a price you would pay.** Natenberg and Passarelli frame the strike minus the
  premium as the effective purchase price, which is the app's "Pay <=".

## 4. What the app already has that the readers called new

The readers saw only parts of the app. I checked these in the code.

- **Ex-dividend early assignment of short calls.** `dividends.py` and `automation.py` flag a short call
  in the money, expiring after the ex-date, with less time value than the dividend, and close it. Hull,
  Natenberg and Passarelli all describe this rule. The gap that remains is the other half of
  Natenberg's rule: short deep in-the-money **puts** whose extrinsic value is below the interest on the
  strike (the code handles only calls).
- **IV against realised volatility.** `scanner.py` has `min_iv_hv` (default 0.8) and `realized_vol`
  (21 sessions, mean-removed sample standard deviation) as a veto and a ranking term. Passarelli,
  Natenberg and Sinclair all want this. What is missing is Sinclair's mask of earnings days and the
  uncentred or decay-weighted estimate Taleb and Hull prefer.
- **Undefined risk switches off at high VIX.** The scanner opens iron condors only once VIX reaches
  `defined_vix` (30 by default, 25 in a preset). This changes the earlier worry about the VIX ceilings
  (section 5, item 1).
- **A minimum credit for iron condors** (`min_ic_credit`, one third of the width). Passarelli's "dime"
  rule has no counterpart for strangles.
- **Delta, theta and vega per underlying** on the Portfolio view (`portfolio_view.py`). There is no
  gamma, no whole-book scenario grid and no weighting of vega across expirations.
- **Interest coverage (8 times)** as a hard check, with net debt over EBITDA. Free cash flow is
  computed after capex, but there is no capex-against-depreciation test and no adjustment for
  stock-based compensation.
- **A box's implied annual rate** (`core_box.py`). There is no equivalent for LEAPS; `core_leaps.py`
  has a stress that reprices each call at intrinsic value after a market fall, which is a cautious
  loss estimate.
- **A Low risk pillar built from beta, 12-month volatility and 5-year downside capture** (`buffett.py`).
  This is what Klarman and Taleb say risk is not. See section 5, item 13.
- **Value from FCF + R&D yield and EBIT/EV**, and a moat pillar from R&D over revenue, SG&A over revenue
  and revenue over net PP&E. Adding back R&D flatters the free cash flow of research-heavy firms; no
  book says whether that is right.

## 5. Where they differ from the app

Ranked by how much they should worry you.

1. **The VIX buying-power ceilings and what the books say about high VIX.** The app allows a larger
   share of net liq in use as VIX rises (25 percent under VIX 15, up to 50 percent above 40, half
   under PM). Sinclair finds the proportional premium thinnest at high VIX (27.75 percent of realised
   volatility under VIX 20, 13.73 at 30 to 40, negative above 50); his second book finds the best
   premium at mid-level VIX. Natenberg found VIX a weak predictor of realised volatility (+0.16, one
   decade). **Mitigated by what the code does:** above VIX 30 (25 in a preset) the scanner proposes
   iron condors only, so the higher ceilings govern defined-risk trades, whose loss is capped. The
   remaining question is narrow: do you want a defined-risk book allowed to use 50 percent of net
   liq above VIX 40? That is a choice about risk capacity, not about edge. I downgraded this from my
   earlier "opposite to the evidence" because I had not allowed for the iron-condor-only switch.
2. **Selling premium on single stocks.** Sinclair: the premium is mostly an index effect and was
   weak or negative in several Dow stocks. Passarelli: no edge unless you hold a view that realised
   will come in under implied. Derman: single-stock smiles are more symmetric. The app sells single
   names by IV rank plus the IV/realised check. The History page can tell you whether single names
   have paid in your own account, which none of the books can.
3. **The 45-day entry.** Sinclair: premium highest in short-dated options. Taleb: theta per unit of
   gamma is flat across expiries at a given vol, so shorter expiry does not pay more per unit of
   risk. Hull and Natenberg: gamma explodes near expiry. None tests 45 days. The research guide
   should state the trade-off plainly: 45 days is chosen for lower gamma at some cost in premium.
4. **Strangle as the default.** Natenberg: straddles and strangles are the riskiest spreads. Sinclair:
   strangles win more often with a much worse worst case. Passarelli: the short straddle is "one of the
   riskiest positions". The app defaults to strangles and limits straddles to very high IV rank; that
   is defensible, but win rate is the wrong scoreboard (Taleb, Sinclair, Natenberg's "wins 9 of 10 and
   still loses").
5. **No single "loss in a gap" number for the options book.** Taleb (both), Sinclair, Natenberg,
   Hull, Passarelli all say reprice the whole book rather than quote net Greeks. Sinclair gives a grid
   (-10, -20, -30 percent with IV at 30, 80, 120). The Core lens has a 40 percent stress model and
   the LEAPS stress; the options lens has none.
6. **Fixed profit targets and mechanical closes.** Sinclair: exit when the edge is gone. Passarelli
   uses trader-chosen prices and "would I do it now?". The books do not test 50 or 25 percent and
   cannot refute them; they only show that those numbers are tastylive's and untested here.
7. **Earnings fade ignores the surprise.** Sinclair: post-earnings drift lasts about three months
   (confidence 3) and earnings-induced reversals are weak (confidence 1). The app stores no surprise.
   Passarelli adds that earnings are "one of the most difficult to trade", which fits your opt-in,
   quarter-size choice.
8. **EBITDA in the hard checks** (net debt over 2 times EBITDA fails, over 3 sells). Klarman calls
   EBITDA "nonsensical". The app's interest-coverage and free-cash-flow checks cover part of this.
9. **Stock count and weighting.** Fisher: ten or twelve. Klarman: 10 to 15, best ideas weighted more.
   Hull's diversification arithmetic: 20 names at correlation 0.2 give about half a single stock's
   risk. The app: 15 to 20 equal-weight. It is your plan's choice.
10. **When to sell.** Klarman rotates into the best bargain and sells when price reaches value; Fisher
    sells only for fundamental reasons. The app sells on thesis break and a relative-rank line. A stock
    priced for perfection has no review rule beyond the caps.
11. **Bear markets.** Fisher and Klarman buy panics; the app pauses buying at an S&P drop of 20
    percent except for top-quality names at Treasury plus 4 points. Taleb says a fixed stress case
    anchored on past drops is a "suckers' method" and that debt is fragility. Fisher says a 40 to 50
    percent fall in one stock is "not uncommon".
12. **Leverage.** Ayres' leverage is tied to age and lifetime wealth and ramps down; the app's target
    is fixed. Klarman and Taleb oppose leverage; Ayres sets 2:1 as the ceiling. The app's LEAPS
    implied financing rate is not shown (Ayres' formula).
13. **Beta and volatility as risk.** The Low risk pillar (20 percent of the score) is beta, volatility
    and downside capture. Klarman: risk is permanent loss, not volatility. Taleb: standard deviation
    is unreliable in the tails. Hull: CAPM is "unbiased but not particularly good" for single stocks.
    The pillar is price-based and does not measure leverage or loss of principal; the hard checks
    (net debt, interest cover, FCF history) do that.
14. **Indexing.** Klarman rejects it; Ayres favours it. The app uses VOO as a fallback and part of Core.
15. **Dilution and stock-based compensation.** Hull treats employee options as a real shareholder cost;
    the app's share-growth check uses reported diluted shares and does not adjust free cash flow for
    stock-based compensation.
16. **Delta as probability.** Hull, Derman, Passarelli (footnote), Natenberg, Taleb: delta is a
    risk-neutral approximation and ignores size of loss. The app picks strikes by delta and shows a
    probability of profit. Both are fine as approximations if labelled.
17. **Covered calls shown without the capped upside.** Taleb and Passarelli: show what you give up. I
    did not check whether the proposal card does.

## 6. Proposals

Ranked by value for effort. **doc** means only the guides change. Nothing is built. Every item says
which books support it and whether the app already has part of it.

### Options lens

1. **doc: a "what the evidence says" section in `RESEARCH.md`.** It would state, with sources: the
   premium is a risk premium that pays for tail risk (Hull, Derman, Sinclair), is thinner in
   single stocks (Sinclair), is not free (Passarelli, Natenberg: both say no net edge is proven), and
   win rate and short streaks are not evidence of skill (Hull's 1-in-16, Taleb's "monkeys"); the 45 DTE
   trade-off (item 3 of section 5); strangle versus straddle; that delta is a risk-neutral approximation
   and skew changes it; that selling premium is a crowded retail trade (Hull Ch. 36); that the app's
   numbers (45, 50, 25, 21, 2x) are tastylive's and none of these books tests them.
2. **App: a gap-loss figure.** Reprice every open trade at -10, -20, -30 percent with IV at 30, 80 and
   120 (Sinclair's grid) as a share of net liq, shown on Positions, and put the worst loss next to the
   win probability on the ticket. Add a "net shares if everything is exercised" line (Taleb's lock
   delta, Natenberg's net contract position) and gamma (the Portfolio view has none). A warning limit
   would be a Settings value.
3. **App: IV against realised, refined.** Keep `min_iv_hv`. Mask earnings days from the realised
   window (Sinclair), and show IV30 beside realised at the candidate (Passarelli). A stock that just
   reported has inflated realised volatility for a month. Optionally switch to an uncentred or
   decay-weighted estimate (Taleb, Hull). I did not check whether the UI already shows IV30/HV.
4. **App: ex-dividend and interest early assignment for short puts.** The rule for calls exists.
   Natenberg's put test (interest on the strike greater than extrinsic plus dividend, deep in the
   money) is the missing half, relevant to strangle put legs and unprotected shorts. Small.
5. **App: earnings fade reads the surprise.** Store actual against expected EPS and lean away from the
   drift side, or skip large surprises (Sinclair, with his own low confidence on reversals).
6. **App: portfolio view with gamma and a scenario grid; vega weighted across expirations** (Natenberg,
   Taleb, Hull, Passarelli). Before netting vega, weight each month by how much its IV moves per point
   of front-month IV.
7. **App: net exit slippage out of the 50 percent target and show a gap-cost line** (Taleb on slippage
   and gaps). Counterweight: Sinclair, "don't miss a trade over a nickel". A short strangle's close
   order can fill worse than its trigger in a gap.
8. **App: a journal.** Log overrides of rules and ceilings, whether profitable or not (Hull Ch. 36,
   Sinclair); log proposals you skip and score them after 30 and 90 days; report drawdown duration;
   caption win rates as unproven from few trades.
9. **doc/UI: "Would I do it now?" at roll and close** (Passarelli): the 21-DTE decision as a plain
   question, stated on the proposal.
10. **App (small): show the capped upside** next to the premium on covered-call proposals, if not
    shown already (Taleb, Passarelli, Klarman's covered-call criticism).
11. **App (optional): skew gauge** (25-delta put IV minus 25-delta call IV, Natenberg), **IV term
    structure or contango filter** (Sinclair, Hull) and **VVIX filter** (Sinclair), each rated only
    medium confidence by the books.
12. **App (optional): a minimum credit relative to risk for strangles**, the counterpart of
    `min_ic_credit` (Passarelli). Probably unnecessary because the scanner's other filters already
    reject thin premium.
13. **doc: VIX ceilings.** Do not change the table without your decision. The one question is whether a
    defined-risk book should be allowed 50 percent of net liq above VIX 40 (section 5, item 1).

### Core Stocks

1. **doc: put Fisher's fifteen points beside "the moat is your call"** in `BUFFETT.md`; say the screen
   can measure only about five of them and list the rest as questions to answer before Place. Cite his
   three sell reasons and his stalled-growth test next to the sell rules, and name Klarman's "sell when
   price reaches value" as the rule the app deliberately does not use.
2. **App: a notes field on each Candidate** with the fifteen points as a prompt, plus a "why is it
   cheap" line (Klarman, Fisher). Core never acts on it. Possibly a "first buy at half size, scale in"
   hint (Fisher, Klarman).
3. **App: show each LEAPS proposal's implied financing rate**, including forgone dividends (Ayres'
   formula), against Treasury; warn when it is far above and block when it approaches expected equity
   return. `core_box.py` already does this for boxes.
4. **App: a free-cash-flow leverage test beside net debt over EBITDA** (Klarman), and a capex against
   depreciation check, plus **free cash flow adjusted for stock-based compensation** (Hull). The data
   already lists capex and share counts.
5. **App: a harsher stress case** (55 percent fall, correlations at 1; Hull on correlations in stress,
   Taleb on fixed anchors) and a single-stock -40 to -50 percent case (Fisher). Plus an absolute floor
   on required FCF yield when Treasury yields are low (my suggestion from Klarman's logic).
6. **doc: cite Ayres in `CORE-PLAN.md` 5.4** (no margin call, loss capped at premium, ceiling 2:1,
   rebalance by selling after a 10 percent move, never double down; contraindications), and say
   plainly the app does not use his age-based glide.
7. **doc: name the barbell** in `BUFFETT.md`: the stock sleeve is the "middle" Taleb would avoid, so the
   Reserve and the stress test, not the screen, protect it. Also add a survivorship caveat (only 74 of
   the 1957 S&P 500 remained 40 years later).
8. **doc: a note on the Low risk pillar** that it measures price behaviour, which Klarman and Taleb
   reject as risk, and that the hard checks carry the leverage and solvency tests. Whether to
   change the pillar is your call.
9. **App (only if you ask): a "do not risk" amount and a leverage glide setting**, with a question
   about whether your income moves with markets (Ayres).

### Not recommended

- **A Kelly sizing engine.** Sinclair supports Kelly only with large cuts; the buying-power ceilings
  already size trades.
- **Delta hedging with shares or futures** (Sinclair, Hull, Natenberg). The delta band does the work
  for this account, and hedging adds commissions and spreads.
- **Option pricing models beyond Schwab's quotes** (Derman, Hull). Market implied volatility is the
  quote; models are a quoting language.
- **Portfolio-insurance style "sell as it falls" overlays** (Hull, Natenberg, Taleb, Klarman): they
  failed in 1987.
- **Adding to losing volatility trades** (Sinclair allows it only if your view has not changed): needs a
  no-news gate first.
- **Long volatility products** (VIX futures, backspreads as tail hedges): expensive in contango
  (Natenberg), and none of the books shows they pay.
- **Exotics, barriers, digitals** (Hull, Taleb): the app trades vanillas and defined spreads.

## 7. What I need from you

**Your answers (after the first version of this list):** build the doc-only proposals now (done);
keep the VIX ceilings as they are; on the stock count you like Klarman's (10 to 15, best ideas
weighted more), which needs a plan change not yet made; keep the Low risk pillar as it is.

The original questions:


1. Which section 6 proposals to build. The doc-only ones I can do now: options 1 and 9; Core 1, 6, 7
   and 8.
2. Whether to change the VIX buying-power ceilings above VIX 30 (option 13). It is a risk-capacity
   decision.
3. Whether to keep the Core stock count (15 to 20 equal-weight) given Fisher's and Klarman's smaller
   numbers. It is your plan, so I have not touched it.
4. Whether the Low risk pillar should keep beta and volatility (Core 8).

## 8. Sources

- Philip A. Fisher, *Common Stocks and Uncommon Profits and Other Writings* (Wiley Investment Classics, 1996)
- Seth A. Klarman, *Margin of Safety* (1991)
- Nassim Nicholas Taleb, *The Black Swan*, second edition; *Dynamic Hedging* (1997)
- Ian Ayres and Barry Nalebuff, *Lifecycle Investing* (2010)
- Euan Sinclair, *Volatility Trading*, second edition (2013); *Positional Option Trading* (Wiley Trading, 2020)
- John C. Hull, *Options, Futures and Other Derivatives* (9th edition, Global) and *Fundamentals of Futures and Options Markets* (8th edition, Global)
- Emanuel Derman and Michael B. Miller, *The Volatility Smile* (2016)
- Sheldon Natenberg, *Option Volatility and Pricing*, second edition (2015)
- Dan Passarelli, *Trading Options Greeks*, second edition (2012)
