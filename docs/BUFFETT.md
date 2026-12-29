# How Core Stocks works

Core Stocks is the app's second way of investing, beside the options lens: own a few excellent
businesses, bought only when the price is right, held for years. It never borrows from the broker,
never short, and only places an order when you press Place. Sections 1 to 8 of `CORE-PLAN.md` hold
the full design; this page says what the app does and which numbers are the app's own choice rather
than researched ones.

## The money

One pool of money, three sleeves. **Reserve** (default 15% of net liq on Reg T, 5% on portfolio
margin) stays in cash or T-bills. **Options** keeps the buying power the open options trades hold,
plus room for new ones (at least 10% of net liq, or what the VIX ceiling allows). **Core** gets
what is left. With a leverage target of 1.0 the stock target is that equity; nothing is borrowed.
Core Stocks buys only with cash and sweep, less Reserve and the cash unprotected short puts would need if
assigned. The Sleeves panel on the Core Stocks page shows every figure.

## Choosing stocks

1. **Universe.** S&P 500, 400 and 600 members (you choose), less Financials, Utilities and Real Estate
   by default, plus any you add by hand. Figures come from the company's own SEC filings.
2. **Hard checks.** Net debt over 2 times EBITDA, interest cover under 8 times, free cash flow
   positive in fewer than 8 of 10 years, or shares growing more than 2% a year all fail a stock.
   A stock whose figures are missing is "Insufficient data", not failed.
3. **Score.** Four pillars compared against the stock's own sector: Quality 35%, Moat 25%, Low
   risk 20%, Valuation 20%. Each metric becomes a z-score (clipped at 3), the pillars are averaged
   and scaled to 0 to 100, with 50 average.
4. **Price.** A stock is a candidate only if it is in the top tenth by score (at most 30) and its
   free cash flow yield, the lower of the latest year and the five-year average, is at least the
   10-year Treasury yield plus 1.5 points. A great business at a dear price is "wait for the price".

## Sizing

Ten to fifteen names (Klarman: concentrate on the best ideas), in whole shares rounded down. Each
name's size is the equal share of the stock target (a band from 1/15 to 1/10) scaled by its score (shown as Weight on Candidates and Holdings):
the score above 50 as a share of the average above 50 among the top-scoring names, held between half
and one and a half times an equal share. So the best-scoring names get up to half again as much and
the weakest of the group about half. The score is quality, moat, low risk and price together, so it
ranks the best businesses at an acceptable price, not the widest bargains; the price test is the
separate free cash flow gate.
Caps are in net-liq terms: no new buying in a name above 10% of net liq, and a trim back to 15%.
Winners that drift above the band are not trimmed unless a cap or sell rule applies. An index fund
(Settings, Core Stocks) can take any share of Core; it is exempt from the caps and never sold. A
small account that cannot fund 10 names in the bands uses the fund instead.

## Buying and selling

The Proposals tab lists, with reasons, what the plan would do now. **Buy**: held stocks below their
band first, then new candidates while you hold fewer than 15. **Sell**: a held stock that has fallen
out of the top 40% of the ranked universe, has net debt over 3 times EBITDA, or has a free cash flow
yield under half the Treasury yield. Falling from rank 5 to rank 25 is not a sell. **Trim**: only
past the hard cap. Stocks that were never ranked (funds, anything you added elsewhere) are left alone.

## Bear markets

When the S&P 500 is 20% below its two-year high (a setting), Core Stocks buys nothing, except top-quality
stocks whose yield has reached the Treasury plus 4 points. Selling goes on. The Proposals tab shows
the price at which each top-quality stock reaches that yield. Cash-secured puts at those prices are
proposed when the put plan is on (see CORE-PLAN.md section 6).

## What the screen cannot judge: Fisher's fifteen points

Philip Fisher judged a business by fifteen points, most of them qualitative and learned by asking
customers, suppliers and competitors ("scuttlebutt"). The screen measures only a few: margins
(points 5 and 6), dilution (13) and parts of 1 and 3. The rest are yours to answer before you press
Place:

1. Products or services with room to grow sales for years.
2. Management determined to develop new products when current ones are exhausted.
3. Research and development effective for the company's size.
4. An above-average sales organisation.
5. A worthwhile profit margin.
6. What the company is doing to keep or improve margins.
7. Outstanding labour and personnel relations.
8. Outstanding executive relations.
9. Depth of management.
10. Good cost analysis and accounting controls.
11. Industry-specific points that give clues to how it stands against competitors.
12. A short- or long-range view of profits.
13. Whether growth will need equity financing that dilutes owners.
14. Management that talks freely when things go wrong.
15. Management of unquestionable integrity.

Fisher sold for three reasons only: a mistake, the company no longer meets the points, or a clearly
better use of the money. He never sold for market fear, "overpriced" or "it has gone up". The app's
sell rules are the first two in numbers (rank, leverage, yield). Seth Klarman's rule, to sell when
price reaches value and rotate to the best bargain, is one the app deliberately does not use: it
holds a quality stock through a rise and acts only on a broken thesis or a cap.

## Risk, in this app and in the books

The Low risk pillar (20% of the score) is beta, 12-month volatility and 5-year downside capture. That
is price behaviour. Klarman says risk is permanent loss of capital, not volatility; Taleb distrusts
standard deviation where the tails matter; Hull notes the capital asset pricing model is a poor
predictor for single stocks. The app keeps the pillar as the blueprint wrote it (your decision), and
relies on the hard checks above (net debt, interest cover, free cash flow history, dilution) for
leverage and solvency, which price behaviour does not measure.

The sleeves follow Taleb's barbell loosely: a safe Reserve in T-bills and a stock sleeve. Taleb would
call a stock sleeve the "middle" he says to avoid, so it is the Reserve and the stress test, not the
screen, that protect the account. Two cautions about the screened set: it is picked with today's
index membership and carries survivorship (only 74 of the 1957 S&P 500 were still in the index 40
years later), and a 40 to 50 percent fall in even an excellent single stock is "not uncommon"
(Fisher).

## The numbers that are the app's own

Reserve percentages, the 10% and 15% name caps, the 1.5-point price margin, the 2.0 and 8 hard
limits, the 40% sell line, the 20% bear trigger and the 4-point resume spread are defaults chosen
for this app, each a setting or a one-line constant. The blueprint's own rules (the pillars, their
weights, the Treasury comparison, the sell triggers) are used as written. The research behind each
choice is in `CORE-PLAN.md`. This is not investment advice; it is a rule set you can read and change.
