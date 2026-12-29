# Nine books against the app's theory

A review for you to read, not a change to the app. Nothing in this file has been built. Each
book is summarised, then compared with `RESEARCH.md` (the options lens), `BUFFETT.md` and
`CORE-PLAN.md` (Core Stocks), and the app's code. The last section lists what I would add or
change, ranked, for you to accept or strike.

**How much I read.** The nine files hold about 1.4 million words. I read the contents pages,
every chapter summary, and the passages that bear on something the app does. I did not read
them cover to cover. Where a claim below comes from a passage I read, I say so; where it is my
own reading of the book as a whole, I say that. The two Hull books are the same material at
two lengths, so they share one entry.

## 1. The books

### Philip Fisher, *Common Stocks and Uncommon Profits* (and other writings)

Buy outstanding growth companies and hold them for decades. Judge a business by fifteen
points (growing market, management set on developing new products, research that pays,
above-average sales organisation, a worthwhile and improving profit margin, good labour and
executive relations, depth of management, cost and accounting controls, industry-specific
edges, long-range profit outlook, no dilution from raising equity, candour with shareholders
when things go badly, and integrity). Find the answers by "scuttlebutt": talk to customers,
suppliers, competitors and former employees, then to management. Own few stocks and know them.
Sell for three reasons only (read in chapter 6): you made a mistake and the facts are worse
than you thought; the company no longer meets the fifteen points; or, rarely, you have found a
clearly better use of the money. Do not sell because of a market forecast, and do not hold a
bad stock "until I get even". Pay a high price only for real growth; a low price for a poor
business is not a bargain. The "conservative investors" part adds four dimensions: low-cost
production, a strong sales organisation, research and financial skill, then the price paid.

### Seth Klarman, *Margin of Safety*

Value investing is capital preservation first. Buy at a large discount to a conservative
estimate of business value, because valuation is imprecise, the future is unknowable and
investors err. Beta and price volatility are not risk; paying too much is (passage read).
Hold cash when nothing qualifies; sell when price reaches value or the reason you bought is
gone; look for catalysts (liquidations, spin-offs, distress) and for forced sellers. Diversify
modestly and hedge only when it is cheap. He attacks indexing as buying without looking at
price, stop-loss selling as selling the dips you should buy, and covered-call income funds as
selling cheap insurance on holdings while keeping the downside (passage read: "uninsured
homeowners"). Individuals who cannot give investing a lot of time should use good no-load
funds or managers.

### Nassim Taleb, *The Black Swan* (second edition)

Rare, high-impact events dominate outcomes, and models built on bell curves understate them.
Two worlds: "Mediocristan" (heights, where no one case matters) and "Extremistan" (wealth and
markets, where one case can). Do not trust forecasts, value-at-risk or past volatility. The
practical prescription is a **barbell**: put roughly 85 to 90 percent in extremely safe
instruments such as Treasury bills and the rest in very speculative, leveraged bets such as
options, so no surprise can hurt beyond the floor and you are exposed to positive surprises
(passage read). Avoid the middle, "medium risk" holdings, whose risk you cannot know. Prefer
positions with limited loss and open-ended gain (convex) to the reverse (selling options is
the reverse: many small gains, rare large loss). The second edition's postscript adds
fragility and antifragility: things that gain from disorder versus things that break.

### Ian Ayres and Barry Nalebuff, *Lifecycle Investing*

Young savers hold too little stock for their lifetime: their savings are small when stocks are
cheap to own for forty years and large only in the last ten, so risk is concentrated in time
instead of spread across it ("temporal diversification"). Their fix is leverage early (about
2:1) that falls as savings grow, giving the same total exposure over a lifetime with less
concentration. The cheap way to get it without margin calls is a deep in-the-money call on a
broad index (LEAPS). A 2:1 call has a strike near half the index price, and in the 2009
example its implied financing rate was about 4 percent (passage read). They are plain that it
can lose a lot: a young investor following the plan lost 64 percent in 2008, which they argue
is acceptable only because the amount at risk is small against lifetime savings and there is
time to rebuild. Options are sold in 100-share lots, so a small saver cannot size it finely.

### Euan Sinclair, *Volatility Trading* (second edition)

How to find, size and run option trades with an edge. Implied volatility is on average higher
than later realised volatility (the **variance premium**), and the premium is largely an index
effect: in a nine-year study of selling 30-delta strangles on Dow stocks the results were
mixed, with several stocks losing, while index premiums were consistent (table read). Much of
the premium is a correlation and skew premium, mostly in out-of-the-money puts. Key rules:
trade bigger when there is more edge and smaller when there is more variance or uncertainty;
fix the sizing scheme before trading; full Kelly is too aggressive and parameter error makes
it worse; the Kelly bet must be marked to market as odds change (the "Proebsting paradox"
passage). Hedging is a trade-off between variance and transaction costs. Keep detailed records
and review them; note every time a signal is overridden. Long-volatility positions lose most
days even when they work. Index implied volatility is rich, "works best when overall
volatility is low", (summary read).

### Euan Sinclair, *Positional Option Trading*

The newer, more practical companion. Four steps: find an edge backed by evidence and a reason
it exists, pick the structure that monetises it, size it, and remember how much you do not
know. Findings I read: the variance premium is **highest in short-dated options and in far
out-of-the-money puts, and nearly absent in long-dated options and OTM calls**; selling OTM
structures raises win rate and median return but makes luck harder to tell from skill. A
covered call earns from two factors, equity exposure and the variance premium, and the premium
part peaks near the money. **Stops** lower the mean and median of a profitable strategy, because
trades stopped out would have recovered (worked example read: mean 10% falls to 9.6%, median to
8.6%) and they remove most small winners. Kelly sizing must be reduced for negative skew and
for uncertainty in the estimate. Edges that matter for events: post-earnings drift continues in
the direction of the surprise for about three months (Fama calls it the one anomaly "above
suspicion"), and stocks that ran a lot before earnings tend to reverse after. The last chapter
on "meta risks" covers fraud, counterparty and currency risk, and says diversify across
institutions.

### John Hull, *Options, Futures and Other Derivatives* and *Fundamentals of Futures and Options Markets*

The standard textbook. What touches this app: put-call parity (a deep in-the-money call is
the stock minus the present value of the strike plus a small time value, so its extra cost
reveals the financing rate it embeds); an American call on a stock paying no dividend is never
worth exercising early, but one on a dividend payer can be, just before an ex-dividend date; the
early-exercise trade-off for American puts; CBOE naked-option margin formulas (a short naked
call or put needs the premium plus 20 percent of the stock price less any out-of-the-money
amount, floored at 10 percent; 15 percent for broad indexes); the volatility smile for equity
options (a fat left tail, so out-of-the-money puts carry higher implied volatility); value-at-risk
and why it understates tail risk; and a **business snapshot, "Losing Money with Box Spreads"**:
a box that is risk-free when the options are European is not when they are American, because
the short options can be exercised early, so the "free money" is not free (passage read).

### Emanuel Derman and Michael Miller, *The Volatility Smile*

How skew arises and how to model it, from Black-Scholes through local and stochastic
volatility. The practical point is that an option's true hedge ratio is not the Black-Scholes
delta: it is that delta plus vega times how implied volatility changes when the stock moves,
and models differ (sticky-strike, sticky-delta, local volatility) on how it does. No single
rule fits index markets all the time (passage read). Use the model as a quoting language, not
as truth; the market's implied volatility surface already holds information.

## 2. Where the app already agrees

| Source | Idea | Where the app has it |
| --- | --- | --- |
| Sinclair (both) | Sell premium; the premium is real, strongest in index options and OTM puts | After a sharp drop the scanner sells only the put side, outside the expected move (`RESEARCH.md`, drop signal); IV rank and IV-over-realised filters |
| Sinclair, *Positional* | Stops hurt a profitable strategy | Defined-risk losers run to expiration; 2x-credit loss rule only for undefined risk (`RESEARCH.md`, Losers) |
| Sinclair | Sizing: smaller when uncertain, smaller for negative skew | Earnings play at quarter size and only with spare buying power; shocks at half size; buying power ceilings by VIX |
| Sinclair | Keep records; plan the trade | History, trade chains, plain-language explanation on every proposal |
| Sinclair, Hull | Covered calls give equity plus premium exposure | Covered-call-first preference; shares left out of delta |
| Hull | Ex-dividend early assignment of short calls | `dividends.py`, automation closes a short call likely assigned |
| Hull | Box spreads: European only | `core_box.py` accepts SPX and XSP only; a rate cap; PM only |
| Hull, Ayres | Deep ITM call is a financed stock position | LEAPS templates, delta 0.80 and up, 12 to 24 months, premium cap, roll floor |
| Taleb | Barbell: a floor of safe assets plus a bounded speculative sleeve | Reserve in SGOV (15 percent on Reg T), options sleeve capped by buying power |
| Taleb, Klarman | Survive first; do not borrow so you can be forced to sell | "Never borrow from the brokerage", cash-only assignment, PM floor, de-risking order |
| Klarman | Cash when nothing qualifies | "Wait for the price" status; bear protocol pauses buying |
| Klarman | Price paid is the safety | Candidate needs FCF yield at or above Treasury plus 1.5 points |
| Klarman | Covered-call income funds disguise principal erosion | Already cited in `RESEARCH.md` |
| Fisher | Do not sell on market fear; sell on thesis break | Sell rules: net debt, FCF yield under half Treasury, fall out of the top 40 percent; bear protocol does not force sales |
| Fisher | Buy quality, hold for years | Four-pillar score with Quality 35 and Moat 25; trims only past the hard cap |

## 3. Where they differ

1. **Number of stocks.** Fisher holds a few he knows deeply; Klarman diversifies modestly. The
   plan holds 15 to 20, taken from the 13F "best ideas" and Buffett's-alpha research, and uses
   an index fund when it cannot reach 10 names. On a small account the
   plan's own warning (for example 1 name held, plan wants 15) already points at this. Not wrong, but the
   guide should say it is a different choice from Fisher's.
2. **Qualitative judgement.** Fisher's method is mostly what a screen cannot see: management
   candour, research that pays, labour relations. The app ranks from SEC filings only and
   says "the moat is your call". It gives you no place to record that call.
3. **When to sell on price.** Klarman sells when price reaches value; Fisher almost never
   sells for price; the app follows Fisher and Buffett (winners that drift above the band are
   not trimmed unless a cap or sell rule applies). That is a defensible choice, but a stock
   priced for perfection (FCF yield well under the Treasury) has no rule to review it except
   the 15 percent cap and the yield under half Treasury sell line.
4. **Index funds.** Klarman is against mindless indexing; the app uses an index fund as the
   fallback and for part of Core, on the Buffett blueprint. A matter of the plan's design, not
   an error; the guide could name the disagreement.
5. **Beta.** Klarman and Taleb both reject price volatility and beta as risk. The app's
   beta-weighted delta uses beta to normalise exposure across underlyings. That is fine as
   arithmetic, but it should not be read as a risk measure.
6. **Selling options is the opposite of Taleb's barbell.** A short strangle is concave: many
   small wins, a rare large loss. Sinclair says it is paid for by the premium; Taleb says the
   premium is a fair price for something you cannot measure. The app's controls (buying
   power ceilings, defined-risk share, expiration spreading, correlation warnings, shock
   rules) are the right kind, but there is no single number for "what the options book loses
   in a gap".
7. **Expiration.** Sinclair finds the premium highest in the shortest expirations and almost
   nil beyond a year. tastylive's 45 days (the app's default) trades some premium for lower
   gamma. Not a conflict, but the research guide could state the trade-off.
8. **Single stocks.** Sinclair's Dow study found the premium is mostly an index effect; the
   scanner also sells single stocks. His point is about averages; the app's IV rank and
   IV-over-realised filters are partly the answer. Your own History can show whether single
   names have actually paid.
9. **Leverage level.** Ayres recommends up to 2:1 early in life, falling with age and savings.
   The plan's cap is 1.25x on Reg T (1.5x gross with puts), set by the Core plan from
   stress tests and the margin floor. Ayres' leverage falls as savings grow; the app holds
   the target fixed and has no concept of age, future savings or a glide path.
10. **Earnings fade.** The post-earnings fade assumes the move is over. Sinclair cites the
    post-earnings drift: price tends to keep going the way the surprise pointed for about
    three months. A premium-selling fade is not the same as a directional bet, but it sells the
    side the drift is moving toward if the app does not look at the surprise.

## 4. Proposals

Ranked by value for effort. None is built. Items marked **doc** change only the guides.

### Options lens

1. **doc: cite the books where they are already used.** In `RESEARCH.md` Sources and the
   matching sections: Sinclair (stops, the variance premium by expiration and strike, Kelly
   under skew) beside *The Unlucky Investor's Guide*; Hull's box snapshot in the box section of
   `CORE-PLAN.md`; Hull's ex-dividend note beside the expiration-day section.
2. **App: a gap-loss number for the options book.** Reprice every open trade for an
   instant fall of 10 percent and 20 percent with implied volatility up, and show "loss in
   a gap, as a share of net liq" on the Positions header, with a warning past a set limit
   (settings). Reasons: Taleb, Sinclair on skew, Hull on VaR's weakness; the Core lens
   already has a 40 percent model. The options lens has buying-power ceilings but no loss
   scenario.
3. **App: a per-trade and per-name maximum loss as a share of net liq** on the order ticket
   (Sinclair: trade smaller when uncertain; negative-skew trades smaller than Kelly says).
   Defined risk has an exact figure; undefined risk could use the 2x-credit loss rule or a
   20 percent gap loss. Only a warning at first.
4. **App: log proposals you skip.** Sinclair asks that every override be noted so you can
   score the overrides later. The app can already tell which proposals were placed; store the
   ones dismissed and show, after 30 and 90 days, how they would have done.
5. **App: earnings play and fade should read the surprise.** For the fade, when a stock has
   reported a surprise in one direction, put the premium on the side away from the drift, or
   skip names where the drift is large. Needs the actual-versus-expected EPS figure, which the app does not store today; whether the
   Nasdaq calendar it already reads carries an estimate would need checking.
6. **doc: a short "what the options lens does not do" note.** No Kelly sizing, no
   gap-loss limit (until item 2), no hedging with shares, and the variance premium is judged
   by IV rank and IV over realised volatility, not a forecast.
7. **App (small): realised-volatility estimate.** The filters use 30-day realised volatility.
   Sinclair prefers a blend of estimators (a slow and a fast average) over one window. A
   low-cost change, with low urgency.

### Core Stocks

1. **doc: put Fisher's fifteen points beside "the moat is your call".** In `BUFFETT.md`, say
   the screen cannot judge points 2 to 4, 7 to 10 and 13 to 15, and list them as the
   questions to answer before pressing Place. Cite Fisher's three reasons to sell next to the
   app's sell rules, and Klarman's "sell when price reaches value" as the rule the app
   deliberately does not use, with the reason (tax, and the plan's hold-for-years aim).
2. **App: a notes field on each Candidate**, kept in the app, with the fifteen points as a
   prompt you can fill in. Core never acts on it; it is the place for your scuttlebutt.
3. **App: show the financing rate embedded in each LEAPS proposal.** From put-call parity,
   a deep in-the-money call's extra cost over intrinsic value implies a yearly rate. Show it
   against the Treasury yield and warn when it is far above (Ayres' 2009 figure was
   about 4 percent; Hull's parity shows how to compute it). This is the cleanest test of
   whether a LEAPS is cheap leverage or an expensive one.
4. **App: a second, harsher stress case.** Taleb: do not trust one scenario. Add a "55
   percent fall with correlations at 1" line beside the 40 percent line, and keep the PM floor
   warning on the worse of the two.
5. **doc: cite Ayres in `CORE-PLAN.md` 5.4** for why LEAPS are the right form of leverage (no
   margin call, fixed loss) and for his warning that a 64 percent loss was possible, which
   matches the app's premium cap and roll floor. State plainly that the app does not use his
   age-based glide.
6. **doc: name the barbell** in `BUFFETT.md` "The money": Reserve plus the options sleeve plus
   Core resembles Taleb's floor and speculative layer, but the app's Core is the middle he
   would avoid, so the Reserve and the stress test, not the screen, are what protect it.
7. **App (optional, only if you ask): a glide setting for leverage** that lowers the
   leverage target by year or by net-liq milestone. The plan today holds it fixed.

### Not recommended

- **A Kelly sizing engine.** Sinclair himself warns it is fragile when the edge is estimated
  poorly, and the app's buying-power ceilings already give a defined size.
- **Hedging with futures or shares (Hull, Sinclair on delta hedging).** The delta band does
  the work for this account size; delta hedging costs commissions and spreads.
- **Option pricing models beyond what Schwab quotes (Derman).** The app uses market
  implied volatility and Schwab's Greeks; a local-volatility model adds work and no answer
  you cannot check.

## 5. Sources

- Philip A. Fisher, *Common Stocks and Uncommon Profits and Other Writings* (Wiley Investment Classics, 1996)
- Seth A. Klarman, *Margin of Safety: Risk-Averse Value Investing Strategies for the Thoughtful Investor* (1991)
- Nassim Nicholas Taleb, *The Black Swan*, second edition
- Ian Ayres and Barry Nalebuff, *Lifecycle Investing* (2010)
- Euan Sinclair, *Volatility Trading*, second edition (2013)
- Euan Sinclair, *Positional Option Trading* (Wiley Trading, 2020)
- John C. Hull, *Options, Futures and Other Derivatives* and *Fundamentals of Futures and Options Markets*
- Emanuel Derman and Michael B. Miller, *The Volatility Smile* (2016)
