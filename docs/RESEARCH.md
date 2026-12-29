# Why the app trades this way

The research behind the scanner's setups and automanage's rules, gathered so you can check
it. Each section says what tastylive's research found, what the app does with it, and where
the app's numbers are its own choice rather than a study's. Every number marked as a setting
can be changed in Settings.

Most sources are tastylive episodes. Their studies are backtests, mostly on SPY, and
tastylive reports them itself; they are not independent research. Many older episode pages
are now archived and their full results tables are no longer online, so where a result
could not be read, this guide says so instead of guessing.

## Selling premium: strangles and straddles

**Straddle vs strangle** (Market Measures, SPY 2005 to 2017, closest to 45 DTE, held to
expiration, a 1 standard deviation strangle against a straddle): "On average, Straddles
produce greater P/L but with a lower success rate." The straddle earns more because it
collects more time decay, but its delta swings much further, so it carries more directional
risk. tastylive's conclusion is about balance: knowing both lets you "structure a balanced
portfolio of theta and delta exposure", not that one always wins.

**Profit targets.** tastylive manages straddles at 25% of max profit and strangles at 50%.
In their 45 DTE SPY straddle study, 25% gave the best success rate and daily P/L of the
targets tested.

**What the app does.** In very high IV (IV rank at least the *straddle* setting, 70 by
default) and with no lean in your book, the scanner sells the straddle; otherwise the
strangle. Your delta band limits the straddle's directional risk across the portfolio, and
straddles are managed at 25%, where the study held to expiration. The 70 threshold is the
app's choice: tastylive calls IV rank over 50 high, which is where the app already allows
strangles.

## Iron flies

The iron fly is the straddle with wings bought, so the loss is capped (and it is allowed in
an IRA).

- **Wings.** tastylive's "dynamic iron fly" buys the wings at the strikes nearest 16 delta,
  about one standard deviation, which follows the skew. A 2016 study comparing 10, 16 and 30
  delta wings found 10 delta wings managed at 25% had the best average P/L and P/L per day.
- **What the app does.** Wings at 10 delta by default (the *iron fly wings* setting); 16 is
  tastylive's dynamic iron fly. Wider wings collect more but can lose more and use more
  buying power. Managed at 25% of the credit, like the straddle.

## Lizards

**Jade lizard**: a short put and a short call spread, "essentially a Strangle with upside
protection". When the credit is at least the call spread's width, a rally cannot lose money.
tastylive likes it after a stock has sold off with high IV rank, as puts carry more premium
than calls.

- **Study, part 1** (SPY 2005 on): a put for about $1.50 and a $2 wide call spread for $0.50,
  held to expiration against managed at 50% of max profit. Managing at 50% was best.
- **Study, part 2**: tested taking losses at 1, 2, 3 or 4 times the credit, or holding. The
  result could not be read from the archived page.
- **Not in the study**: a profit comparison with the strangle. The lizard gives up some
  credit (the call spread costs) to remove the upside risk.
- **What the app does.** Builds it by delta, not by dollar premium: the put and call near
  the *lizard* delta (0.30), and a wing that keeps the credit above the call spread's width.
  Dollar amounts fit SPY's price at the time of the study but not a $30 or a $500 stock;
  delta keeps the same distance from the price on any stock. Proposed only when the chart
  fits (near its lows, calls rich against puts). Managed at your standard 50%, as the study
  found best.

**Big lizard**: the at-the-money straddle plus the furthest call that still leaves a credit
over the call spread's width, so no upside risk. tastylive uses it in liquid stocks with IV
rank over 50. Their SPY study found it profitable with a high success rate, especially
managed at 25%. A 2017 study of the mirror version found smaller average losses than the
straddle and a maximum loss under half the straddle's, for less credit.

**What the app does.** In very high IV when leaning bullish, in place of the straddle;
managed at 25%.

## Broken-wing butterflies

A butterfly whose far wing is wider than its near wing, opened for a credit so there is no
risk on the side it leans to. tastylive always routes them for a credit and prefers high IV.
In their backtest against at-the-money butterflies, the broken wing had a higher probability
of profit but a lower maximum profit and a larger maximum loss.

**What the app does.** For one-sided, defined-risk trades (against a sharp move, after an
earnings move, or a chart setup's defined version): two short at the *extreme* delta (0.25),
the near wing one strike closer to the money, and the narrowest far wing that still pays a
credit, which keeps the far-side risk smallest. Those strike choices are the app's;
tastylive's own strike widths could not be confirmed. A vertical when no wing pays.

## Calendars and the poor man's covered call (low IV)

**Calendars.** tastylive's base calendar is neutral: sell the at-the-money option near 45 DTE
(their backtest) and buy the next monthly at the same strike, in low IV, IV rank under about
35, with the two months' IV close together. A calendar earns most with the price at its strike.

**What the app does.** When IV rank is too low to sell (at most the *calendar* setting, 35)
and the stock is range-bound, an at-the-money calendar with puts or calls, whichever costs
less. Not when the back month's IV is well above the front's, or a report falls before the
back month. "Range-bound" uses the scanner's own thresholds (a 20-session move under 3%, no
outsized day); tastylive does not define it. Directional calendars were removed: a trend as
the trigger was not tastylive's.

**Poor man's covered call.** tastylive's study bought a 70 delta call further out in time and
sold a 30 delta call against it, a stand-in for 100 shares at a fraction of the cost.

**What the app does.** In low IV when your book leans bullish: the 70/30 structure, for a
debit under the gap between the strikes (otherwise a big rally would still lose money).

## The wheel: cash-secured puts and covered calls

tastylive treats a covered call and a short put at the same strike as nearly the same risk.
In their SPY study of covered calls and the synthetic version, success rates and average P/L
were very similar, and the short put used much less buying power, so a higher return on
capital. tastylive also describes turning an assigned put into a covered call (the wheel).

**What the app does.**

- **Cash-secured puts** only on stocks with a Would own limit on the Watchlist, only when your
  cash and sweep pay for the shares after your other Would own puts (never margin), and sized
  so shares held plus puts that could be assigned stay within your limit. If you set a
  price too (*Pay ≤* on the Watchlist), the put is struck at or under it, even when the delta
  alone would pick a higher strike: Seth Klarman's margin of safety is in the price paid, not
  only the odds. Your price is yours; the app does not value the stock.
- **Covered calls** on each 100 shares with no call against them (core shares left alone),
  never under what the shares cost.
- Both at the *wheel* delta, 0.30. That figure is common in wheel guides; tastylive's own
  could not be confirmed.

## Which trade first

Where more than one trade fits a stock, the scanner tries them in your order (Settings,
Scanner). tastylive has no study ranking these for the same stock at the same moment, so
the order is a preference:

- **Straddle before strangle** fits the study above: more P/L, its directional risk held by
  your delta band, and only when IV is very high and your book is neutral.
- **Chart setups before strangle**: a lizard gives up a little credit to remove the rally
  risk, in the conditions tastylive suggests it for.
- **Covered call first**: the shares are already there, the wheel's next step; tastylive's
  research puts covered calls and short puts close on results.

Events always come first: an earnings play, or a fade after the report.

## Managing open trades

The sections above were checked against tastylive's pages this week. The ones from here to
*Expiration day* are as the app cites them in its own rules and Settings text, gathered in
earlier work; their sources were not all re-checked for this guide.

**Profit targets** (Settings, Rules), as a share of the most a trade can make unless noted:

- **50%**: strangles, short puts and calls, verticals, iron condors, jade lizards (tastylive).
- **25%**: straddles, iron flies, big lizards (tastylive's straddle studies).
- **10%**: front ratios (1x2). Tony Battista: at least 10%, as their max profit needs the
  price at the short strike in the last days.
- **10% of the debit**: calendars, diagonals, double calendars (tastylive's calendar research
  and SPX double calendar study).
- **25%**: butterflies and broken-wing butterflies. tastylive: 25% to 50%, as max profit needs
  the price at the body at expiration.
- **50% of its estimated max profit**: the poor man's covered call (tastylive's strategy guide).
- **50% of the call's credit**: a covered call; the shares are kept.

**21 DTE** (Settings, Rules). At that many days to expiration the app rolls a trade out for
a credit, or closes it: calendars (by the front month) and butterflies are closed, not
rolled, and a defined-risk trade at a loss is left to run (below).

**Losers.** tastylive does not stop out a defined-risk trade, as its loss is already capped.
*The Unlucky Investor's Guide to Options Trading* (Julia Spina) goes further: a defined-risk
loser is better left to run to expiration, as it may recover. Undefined-risk trades are closed
at a multiple of their credit (Settings, Rules).

**Tested trades.** An iron condor's untested side is rolled once the price reaches a short
strike, as tastylive rolls at the strike breach, not at a delta. Waiting a few minutes before
rolling, so a brief spike does not move the safe side, is the app's own rule.

**Low IV.** With little premium left to collapse, tastylive takes fast winners sooner and
redeploys. The app pairs that with a low-IV loss limit, an idea of its own: smaller wins
need smaller losses to keep the win rate needed to break even. The limit defaults to the same
2x as the loss rule, because tight stops close trades that often recover (*The Unlucky
Investor's Guide*: a stop of at least -200% of the credit, since -50% is too tight; Klarman
calls stop-loss selling a sale of the dips you should be buying). A smaller number in
Settings, Rules cuts losses sooner in low IV.

## Building the portfolio

- **Buying power by VIX.** tastylive's commonly cited ceilings for the share of net liq in
  use: 25% with VIX under 15, 30% under 20, 35% under 30, 40% under 40, 50% above (half under
  portfolio margin, in the app).
- **Undefined vs defined risk.** *The Unlucky Investor's Guide*: of the buying power in short
  premium, at least 75% in undefined-risk trades and at most 25% in defined-risk ones. The
  ticket warns above that.
- **Spread across underlyings.** The same book calls diversifying underlyings the most
  important defence against outlier losses: in its data, when a SPY strangle took an outlier
  loss a QQQ strangle did too 67% of the time, while gold and bonds (GLD, TLT) rarely did. The
  app uses a year of daily-return correlation to flag a new trade that moves with a big
  holding, and the scanner places those last.
- **Mix the kinds of trade.** tastylive's "strategic diversification" (Dr. Jim Schultz) layers
  different volatility bets over diversified underlyings: short premium where IV rank is
  high, long premium where volatility has dropped, since the two gain from opposite moves. A
  tasty BITES segment is summarised as finding straddles and strangles highly correlated and
  a short call spread and a short put negatively correlated (the episode itself could not be
  read). Neither sets a limit per strategy, so the app uses a soft preference, switchable in
  Settings: when one kind (short undefined risk, short defined risk, long volatility) holds
  more than half of at least four open trades, a new trade of that kind goes after the
  others and is never skipped. The grouping and the four-trade floor are the app's own.
- **Spread across expirations.** Positions in one cycle swing together near expiration (the
  same book), so the scanner prefers expirations that do not already hold much of the buying
  power (more than a third counts as crowded, the app's figure).
- **Bias.** Neutral is tastylive's default: new trades symmetric, a tested trade rolled back
  to neutral. Contrarian is the "pot odds" idea from Tom Sosnoff and Tony Battista: after an
  outsized move the stock has already used much of its expected range, so sell the side
  against the move.

## Selling into sharp moves and earnings

- **The drop signal** (tastylive). A sharp drop with an IV rank spike and steep put skew is
  when puts are most expensive. Don't call the bottom: sell the put side outside the expected
  move, so the trade works if the stock rallies, stalls or falls a little further.
- **Unscheduled shocks.** A big move that is not a scheduled report (a CEO leaving, an
  investigation) means part of the IV is real gap risk: defined risk and smaller size. That
  reading is the app's, built on the drop signal.
- **The earnings play** (tastylive, off by default). On the last session before a single
  stock's report, sell premium outside the expected move in the first expiration after it, and
  close it the session the report reaches the price, after the IV crush. At a quarter size and
  only with spare buying power: *The Unlucky Investor's Guide* keeps binary events
  "exceptionally small".

## Liquidity

tastylive's rule of thumb: a tight market is a penny to a nickel wide, and open interest runs
in the thousands. The app's 1 to 5 liquidity stars score the at-the-money spread and open
interest against that; the formula is the app's own, as tastytrade does not publish theirs.

## Trades the app recognises but does not open

- **ZEBRAs** (zero extrinsic back ratios, from tastylive's Liz and Jenny): stock replacements,
  held like shares, so automanage leaves them alone until expiration day.
- **Delta busters and super bears** (also Liz and Jenny), **super bulls** and **back
  ratios**: recognised with their risk, but tastylive gives no profit target, so none is set.
- **Debit verticals and long options** are not tastylive trades and are not managed.

## Where IV rank comes from

The app records each stock's 30-day IV daily from Schwab, but Schwab has no history, so a
rank of its own takes a year. Until then it uses DoltHub's free options database (each day's
IV against its 52-week range). DoltHub carries few ETFs, so for those it lacks the app uses
the matching Cboe volatility index against its past year: VIX for SPY, VXN for QQQ, RVX for
IWM, VXD for DIA, GVZ for GLD, OVX for USO, and others for EEM, SLV, GDX, FXI, EWZ, TLT, HYG,
SMH and EFA. Those show a "C" marker on the Watchlist.

## Expiration day

A long option that finishes $0.01 or more in the money is exercised automatically (the OCC's
exercise by exception), so a debit spread between its strikes would buy or short the shares.
Automanage closes such a spread on expiration day, as it closes a short still in the money,
so nothing is assigned or exercised by surprise.

## What the evidence says

Twelve books were read against this guide (`BOOKS-REVIEW.md`). None tests the app's own numbers
(45 days, 50% and 25% targets, 21 days, 2x credit): those are tastylive's, and their studies are
backtests mostly on SPY. What the books add:

- **The premium is a risk premium, not free money.** Implied volatility usually exceeds what is
  later realised, but sellers are paid for bearing crash risk (Hull, Derman and Miller, Sinclair).
  Passarelli and Natenberg say neither buying nor selling options has a proven net edge. Taleb calls
  short premium a "negative Black Swan" business: it can look safe for years and then lose a great
  deal. Win rate is the wrong scoreboard; look at the size of the worst loss.
- **It is thinner in single stocks.** Sinclair found the variance premium is mostly an index effect:
  Dow stocks sold as 30-delta strangles (2002 to 2010) ranged from -11% to +93% total, with 80 to 90%
  drawdowns. Your History page is the test for your own account.
- **It is thinner at high VIX, in proportion.** Premium as a share of realised volatility, Sinclair:
  27.75% under VIX 20, 19.78% at 20 to 30, 13.73% at 30 to 40, 9.26% at 40 to 50, negative above 50.
  Natenberg found VIX a weak predictor of the next month's realised volatility (+0.16, 2003 to 2012).
  The app answers by switching to iron condors only above `defined_vix`; the buying-power ceilings
  that rise with VIX are a choice about risk capacity, not a claim about edge.
- **45 days is a trade-off.** Sinclair finds the premium highest in short-dated options and almost
  absent beyond a year. Taleb shows theta per unit of gamma is the same at every expiry at a given
  volatility, so a shorter expiry does not pay more per unit of risk. Hull and Natenberg: gamma
  grows near expiry, which is why the 21-day rule closes before it.
- **Strangles win more often, and lose more.** Sinclair: 78% against 57% for straddles, with a much
  worse worst case ("no magic in selling strangles"). Natenberg: straddles and strangles are the
  riskiest spreads.
- **Delta is an approximation of probability.** It is risk-neutral, so it ignores the size of the
  loss and, with put skew, understates how often puts finish in the money (Hull, Derman, Natenberg,
  Taleb, Passarelli).
- **Short runs prove little.** A 60% hit rate is "doing well", and with 16 traders one will profit
  four quarters in a row by luck (Hull). Judge by many trades and by the worst loss.
- **It is a crowded trade.** Hull's mishap chapter: strategies everyone follows fail together when
  everyone must buy back at once.
- **Gaps and exits.** Stops and closing orders fill worse in gaps, and stops cluster at recent highs
  and lows (Taleb). Repricing the whole book at a large move says more than net Greeks (Taleb, Sinclair,
  Natenberg).
- **Covered calls.** They carry the premium and equity exposure (Sinclair) and cap the upside: look at
  what you give up, not only what you collect (Taleb, Passarelli).

**Would I do it now?** At a roll or close (21 days, a loss rule, a profit target), Passarelli's test
is the plain question: if I did not hold this position, would I open it today at today's prices? If
not, close it. The 21-day review in the app is that question with numbers.

## Sources

- tastylive, [Calendar spread](https://www.tastylive.com/concepts-strategies/calendar-spread) and [Calendars in low IV](https://tastylive.com/shows/market-measures/episodes/calendars-in-low-iv-03-21-2016)
- tastylive, [Managing straddles at 25%](https://www.tastylive.com/shows/market-measures/episodes/managing-straddles-at-25-percent-10-29-2019)
- tastylive, [Straddles vs strangles, varying IVR](https://tastylive.com/shows/market-measures/episodes/straddles-vs-strangles-varying-ivr-06-05-2018) (archived)
- tastylive, [Setting up and managing iron flies](https://www.tastylive.com/shows/market-measures/episodes/setting-up-and-managing-iron-flies-10-05-2016) and [Dynamic iron flies](https://tastylive.com/shows/strategies-for-ira/episodes/dynamic-iron-flies-05-31-2016)
- tastylive, [Jade lizard](https://www.tastylive.com/concepts-strategies/jade-lizard); Jade Lizards part 1 and 2, Market Measures, March 2016 (archived)
- tastylive, [Big lizard](https://www.tastylive.com/shows/market-measures/episodes/big-lizard-12-22-2014), [Straddles with long calls](https://www.tastylive.com/shows/market-measures/episodes/straddles-with-long-calls-05-19-2016), [Reverse big lizard performance](https://tastylive.com/shows/options-workshop/episodes/reverse-big-lizard-performance-10-16-2017)
- tastylive, [Broken wing butterfly](https://www.tastylive.com/concepts-strategies/broken-wing-butterfly)
- tastylive, [Poor man's covered call explained](https://tastylive.com/news-insights/poor-mans-covered-call-explained)
- Julia Spina, *The Unlucky Investor's Guide to Options Trading* (cited for the portfolio rules, losers and earnings size)
- Sheldon Natenberg, *Option Volatility and Pricing*, 2nd ed. (vega across expirations; adjusting, pin and early-exercise risk; VIX and realised volatility)
- Seth Klarman, *Margin of Safety* (the price paid, cash when nothing qualifies, the criticism of stop-losses and covered-call income funds)
- Euan Sinclair, *Volatility Trading* (2nd ed.) and *Positional Option Trading*; John Hull, *Options, Futures and Other Derivatives* and *Fundamentals of Futures and Options Markets*; Emanuel Derman and Michael Miller, *The Volatility Smile*; Nassim Taleb, *Dynamic Hedging* and *The Black Swan*; Dan Passarelli, *Trading Options Greeks* (the evidence section; see `BOOKS-REVIEW.md`)
- Cboe, volatility indexes (VIX, VXN, RVX and others), and DoltHub's options database, for IV rank
- tastylive, [Synthetic covered call](https://www.tastylive.com/shows/best-practices/episodes/synthetic-covered-call-09-24-2018) and [Converting a short put into a covered call](https://tastylive.com/news-insights/how-to-convert-a-short-put-into-a-covered-call)
