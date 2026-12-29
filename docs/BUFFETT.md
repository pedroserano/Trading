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

Equal shares of the stock target, in whole shares rounded down, with a band of 15 to 20 names.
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

## The numbers that are the app's own

Reserve percentages, the 10% and 15% name caps, the 1.5-point price margin, the 2.0 and 8 hard
limits, the 40% sell line, the 20% bear trigger and the 4-point resume spread are defaults chosen
for this app, each a setting or a one-line constant. The blueprint's own rules (the pillars, their
weights, the Treasury comparison, the sell triggers) are used as written. The research behind each
choice is in `CORE-PLAN.md`. This is not investment advice; it is a rule set you can read and change.
