# Hull, Options, Futures and Other Derivatives (9th ed., Global), part 3 of 5 - notes

(Progress log; final sections appended at the end.)

## Chapter-by-chapter summary

### Ch. 19 (tail end): end-of-chapter problems 19.15-19.30 and Appendix (Taylor series)
The file opens mid-problem-set of "The Greek Letters". Only exercises remain: portfolio insurance on a $360m S&P-tracking
fund (puts, calls, cash-plus-risk-free, index futures; repeated with beta 1.5), gamma/vega neutralising with one traded option,
delta-hedging a sterling option book (delta 30,000 / gamma 80,000 on dollar/euro), put-call parity relations between call and put
Greeks, a 40%-of-index-return deposit note (6 months, r 8%, q 3%, vol 25%). Appendix: a Taylor expansion of portfolio value shows
delta hedging kills the first-order term, theta is deterministic, and gamma-neutrality removes the dS^2 term. With constant vol,
for a delta-neutral book dPi = theta*dt + 1/2*gamma*dS^2 (equation 19.3). If vol is itself uncertain, a vega-neutral book also
removes the d-sigma term. Exercise 19.28 notes futures-option delta is e^(-rT)N(d1). Nothing new on trading rules.

### Ch. 20 Volatility Smiles
- 20.1: Put-call parity is arbitrage-based and does not assume lognormality, so a European call and put with the same strike and
  maturity must have the same implied vol (pBS - pmkt = cBS - cmkt). Example: FX call 0.59 strike, price 0.0236 -> IV 14.5%, parity
  put 0.0419 -> IV 14.5%. So "the smile" is the same for calls and puts (approximately true for American options).
- 20.2 FX: smile is U-shaped; implied distribution has heavier tails on both sides AND is more peaked than lognormal. Table 20.1
  (12 currencies, 10 years): daily moves beyond 3 SD happened 1.34% of days vs 0.27% under normal; >4 SD 0.29% vs 0.01%;
  >5 SD 0.08% vs 0.00; >6 SD 0.03% vs 0.00 (but >1 SD only 25.04% vs 31.73%). Business Snapshot 20.1: in the mid-1980s a few
  traders who knew this bought cheap deep OTM calls and puts on many currencies and profited until the late 1980s when everyone
  priced a smile. Causes: non-constant vol and jumps; both matter less in IV as maturity lengthens, so the smile flattens with maturity.
- 20.3 Equities: no marked smile before the October 1987 crash; since then a downward skew (low strikes - OTM puts - have
  high IV, high strikes low IV). Implied distribution has a heavier left tail, lighter right tail. Two explanations: leverage
  (equity falls -> leverage up -> vol up) and "crashophobia" (Mark Rubinstein; BS 20.2: S&P declines are accompanied by
  a steeper skew, rallies by a flatter one).
- 20.4: smile moves with the underlying price (right when it rises), so people plot IV against K/S0, or K/F0, or option delta
  (50-delta = ATM). Traders often define "at the money" as K = F0.
- 20.5 Term structure and surfaces: IV tends to rise with maturity when short-dated vol is historically low and fall when it is
  historically high (mean reversion). Table 20.2 shows an FX surface (K/S0 0.90-1.10 by 1 month - 5 year; 1-month 14.2/13.0/12.0/13.1/14.5
  falling to 5-year 14.8/14.6/14.4/14.7/15.0): smile flattens with maturity. Missing cells are interpolated (9-month, K/S0 1.05 -> 13.7%).
- 20.6 Greeks with a smile: BS deltas are wrong; delta = dc_BS/dS + dc_BS/d(sigma_imp) * d(sigma_imp)/dS. For equities IV rises
  when S rises (vol is falling in K/S), so true delta is higher than BS delta. Banks try to keep exposure to common changes
  in the surface small (principal components, Ch. 22).
- 20.7 The role of the model: BS is "no more than a sophisticated interpolation tool" for pricing consistently with traded
  options; a different model would change the smile but not dollar prices of liquid options. Model matters for exotics.
- 20.8 A single anticipated large jump: stock $50 going to $42 or $58 in a month (r 12%) gives a frown, not a smile: IV 58.8% at
  K=44, 69.5% at 48, 69.2% at 50, 49.0% at 56 (Table 20.3). Relevant to event/earnings pricing.
- Practice questions (20.1-20.26) cover IV differences between calls/puts, crashophobia, a binary-lawsuit stock ($60 -> $75 or $50;
  vol 25% vs 40% after), a stock with a liquidation floor, a central-bank band on FX, and "options on volatility".
- Appendix: Breeden-Litzenberger: risk-neutral density g(K) = e^(rT) d2c/dK2, approximated by a butterfly spread
  g(K) ~ e^(rT)(c1+c3-2c2)/delta^2. Example 20A.1 ($10 stock, 3-month IVs 30% at $6 to 22% at $14): implied probability of $6-$7
  is 0.0057 vs 0.0031 lognormal; $13-$14 is 0.0113 vs 0.0167.

### Ch. 21 Basic Numerical Procedures
- 21.1 Binomial trees (CRR): u = e^(sigma*sqrt(dt)), d = 1/u, p = (a-d)/(u-d), a = e^((r-q)dt). Worked American put (S=K=50, r 10%, vol 40%,
  5 months, 5 steps) = $4.49; converges to 4.28 with 500 steps (30 steps ~ 4.263). Early exercise is checked at each node (at one node
  exercise is worth 10.31 vs holding 9.90; at another holding 10.36 beats exercise 10.31 - "not always best to exercise early when in the money").
  Delta, gamma, theta can be read off the tree (delta ~ -0.41, gamma 0.03, theta -0.012/day in the example); vega and rho need a re-run.
- 21.2 Same tree for indices (q = dividend yield), currencies (q = foreign rate), futures (q = r). Examples: American index-futures call
  (F=K=300, r 8%, vol 30%) 19.16 at 4 steps -> 20.22 at 100; GBP American put 0.0710 -> 0.0738.
- 21.3 Dividends: known yield simple; known dollar dividends make the tree non-recombining; practitioners instead model S minus PV of
  dividends (Section 15.12). Example: 5-month American put, $2.06 dividend, price 4.44 at 5 steps, 4.21 at 100. Control variate: use the same tree
  for the European option, correct by BSM-minus-tree error (American 4.49 + (4.08-4.32) = 4.25, vs true 4.278).
- 21.4-21.5: alternative trees (p = 0.5, trinomial, adaptive mesh), time-dependent r, q, sigma (via forward rates / variances).
- 21.6 Monte Carlo: simulate risk-neutral paths, average discounted payoff; standard error = omega/sqrt(M), so doubling accuracy costs 4x trials.
  Pi-by-darts and BSM-in-Excel snapshots. Good for path-dependent payoffs and 3+ variables; bad for early exercise.
  Cholesky decomposition for correlated normals. Asian-option example off the tree.
- 21.7 Variance reduction: antithetic variables, control variate, importance sampling, stratified sampling, moment matching, quasi-random (Sobol') sequences
  (error ~1/M instead of 1/sqrt(M)).
- 21.8 Finite differences: implicit (robust, solve M-1 equations), explicit (equivalent to a trinomial tree; can give negative "probabilities"
  and nonsense - Table 20.5 shows negative prices - unless gridded in ln S), hopscotch, Crank-Nicolson. American put example: implicit 4.07 (control variate 4.24),
  explicit 4.26.
- Summary and problems: choose by payoff; MC forward and flexible, trees/finite-difference backward and handle American exercise.
  (About 1,700 lines of the file between 3,839 and 6,167 are plotted Sobol points and grid numbers, no text.)

### Ch. 22 Value at Risk (part read so far)
- 22.1 VaR = "I am X percent certain there will not be a loss of more than V dollars in the next N days." Regulators: N=10, X=99 (Basel 1996
  Amendment; capital = k x VaR, k >= 3.0; Basel II.5 added stressed VaR; May 2012 discussion paper on moving to expected shortfall).
  Two portfolios can have the same VaR but very different tail losses (Fig 22.1 vs 22.2); expected shortfall = expected loss given the loss exceeds VaR.
  N-day VaR = 1-day VaR x sqrt(N) (exact only for iid normal, mean zero).
- 22.2 Historical simulation: 501 days of data -> 500 scenarios; 99% 1-day VaR ~ fifth-worst loss. Example $10m in DJIA/FTSE/CAC/Nikkei on 25 Sep 2008 (4/3/1/2 $m):
  1-day 99% VaR $253,385, 10-day $801,274; worst scenario was the Lehman-day move ($477,841 loss).
- 22.3 Model building: daily vol = annual / sqrt(252) (~6% of annual). $10m Microsoft at 2%/day: 1-day 99% VaR = 2.326 x $200,000 = $465,300; 10-day $1.47m.
  Add $5m AT&T (1%/day, correlation 0.3): portfolio sd $220,200, 10-day VaR $1.62m; diversification benefit $219,000 vs the sum of stand-alone VaRs.
- 22.4 Linear model: portfolio variance = sum rho_ij*alpha_i*alpha_j*sigma_i*sigma_j (covariance matrix form a'Ca); bonds via cash-flow mapping;
  options approximated by delta: dP = S*delta*dx (continued below).

- 22.4 (cont.): Options via delta only: dP = S*delta*dx; Example 22.1 (Microsoft options delta 1,000 at $120, AT&T delta 20,000 at $30,
  vols 2%/1%, corr 0.3): sd $7.099k, 5-day 95% VaR $26,110. Interest-rate books use cash-flow mapping to standard zero maturities.
- 22.5 Quadratic model: add gamma (dP = S*delta*dx + 1/2*S^2*gamma*dx^2). A long-gamma book has a positively skewed P&L (thinner left tail,
  so a normal/linear VaR is too HIGH); a short-gamma book (e.g., a short call) has a negatively skewed P&L with a heavier left tail, so the linear VaR is too LOW.
  Cornish-Fisher expansion turns the moments into percentiles.
- 22.6 Monte Carlo VaR: sample 5,000 one-day moves; 99% VaR = 50th-worst outcome. Slow because the whole book is revalued; "partial simulation" uses delta-gamma instead.
- 22.7 Comparison: model-building is fast and works with volatility updating but assumes multivariate normality (contradicted by Table 20.1) and "tends to give poor results
  for low-delta portfolios" (a delta-neutral book has near-zero linear VaR). Historical simulation uses the real joint distribution but is slow and cannot easily update vol.
- 22.8 Stress testing and back testing: re-run the book through the worst historical days (19 Oct 1987: S&P moved 22.3 SD; 8 Jan 1988: 6.8 SD; UK 10-yr yields 10 Apr 1992: 7.7 SD) or
  management-brainstormed scenarios. A 5-SD daily move "happens about once every 7,000 years" under normality, but "not uncommon to see ... once or twice every 10 years" in practice.
  Stressed VaR (post-2008) uses a crisis window. Back-test: a 1-day 99% VaR should be exceeded on about 1% of days; 7% of days means the method is suspect.
- 22.9 Principal components: for 8 swap rates (2,780 days, 2000-2011) PC1 (parallel shift, sd 17.55 bp) explains 90.9% of variance, PC1+PC2 (twist, 4.77 bp) 97.7%, PC3 (bow) a further 1.3%.
  Example: a book with +10m/+4m/-8m/-7m/+2m per bp at 3/4/5/7/10 yr has almost zero PC1 exposure (0.05) but 3.87 to PC2; 1-day 99% VaR $42.99m.
  Using duration/one factor would badly understate VaR. Also usable for groups of correlated indices.
- Summary: VaR is the loss that is not exceeded with X% confidence over N days; two methods; options make P&L nonlinear (gamma).

### Ch. 23 Estimating Volatilities and Correlations
- 23.1: unbiased variance estimate uses m-1; for monitoring, use percentage returns, zero mean, divide by m (maximum likelihood). Equal weights are poor because they ignore
  how recent the data is; the weighted form sigma_n^2 = sum alpha_i u_(n-i)^2 gives recent data more weight; ARCH(m) adds a long-run variance V_L.
- 23.2 EWMA: sigma_n^2 = lambda*sigma_(n-1)^2 + (1-lambda)*u_(n-1)^2. Example: lambda 0.9, prior vol 1%, a 2% move -> new vol 1.14%. Needs only last variance and last return. JPMorgan RiskMetrics (1994)
  used lambda = 0.94, which gave forecasts closest to realized variance (average of next 25 days' squared returns). Low lambda = jumpy estimates; high lambda = slow.
- 23.3 GARCH(1,1): sigma_n^2 = gamma*V_L + alpha*u^2 + beta*sigma^2, weights sum to 1; EWMA is the special case gamma=0. Stable only if alpha + beta < 1. Example: omega 0.000002, alpha 0.13, beta 0.86 -> V_L 0.0002 (1.4%/day);
  from 1.6% prior vol and a 1% move, new vol 1.53%. Equivalent to a mean-reverting variance process with reversion rate 1-alpha-beta.
- 23.4: variance rates do mean-revert, so GARCH is theoretically better than EWMA; if fitted omega is negative, fall back to EWMA.
- 23.5 Maximum likelihood fitting. S&P 500 5-year data (18 Jul 2005 - 13 Aug 2010): omega 0.0000013465, alpha 0.083394, beta 0.910116, long-run vol 1.4404%/day (about 22.9%/yr; the text says only 1.44%/day).
  Peaks near 5%/day in the credit crisis. EWMA best lambda 0.9374. Variance targeting is a more robust alternative. Ljung-Box test: raw u^2 autocorrelation (statistic ~1,566) is largely removed by GARCH (21.7; threshold 25 at 15 lags).
- 23.6 Forecasting: E[sigma^2_(n+t)] = V_L + (alpha+beta)^t (sigma_n^2 - V_L). Example S&P: alpha+beta 0.9935, V_L 0.0002075, current variance 0.0003 (1.73%/day): in 10 days 1.72%, in 500 days 1.45%.
  Implied volatility term structure for 10/30/50/100/500-day options: 27.36/27.10/26.87/26.35/24.32%. A 1-point rise in instantaneous vol raises option vol by 0.97/0.92/0.87/0.77/0.33 points
  across those lives - so vega exposure for short-dated options should be scaled up and for long-dated options scaled down.
- 23.7 Correlations: EWMA covariance update cov_n = lambda*cov_(n-1) + (1-lambda)*x*y; matrices must be positive-semidefinite (use the same weighting for variances and covariances).
- 23.8 Four-index application (25 Sep 2008): equal-weighted 500-day sd gave 1-day 99% VaR $217,757; EWMA (lambda 0.94) gave $471,025, more than double the equal-weight result and nearer the historical-simulation figure of $253,385.
  Reason: EWMA vol DJIA 2.19% vs 1.11% equal-weight; FTSE 3.21% vs 1.42%; and correlations rose (FTSE-CAC 0.971 vs 0.918). Hull: "correlations tend to increase in adverse market conditions."

### Ch. 24 Credit Risk (up to the file's end; the file stops mid-way through Table 24.5, line 13708)
- 24.1-24.2 Ratings and default tables (Moody's 1970-2012): cumulative default Aaa 1.104% over 20 years, Baa 0.177% 1-yr / 4.740% 10-yr, Ba 19.708% 10-yr, B 41.947% 10-yr, Caa-C 69.483% 10-yr.
  Hazard rates: Q(t) = 1 - e^(-lambda*t). Investment-grade default risk rises with time; for poor ratings it falls with time.
- 24.3 Recovery: senior secured 51.6%, senior unsecured 37.0%, subordinated ~31%, junior subordinated 24.7%. Recovery rates fall when default rates rise (good year ~60%, bad year ~30%): "a bad year for defaults is doubly bad".
- 24.4 Spreads imply hazard = spread/(1-R) (spreads 150/180/195 bp, R 40% -> 2.5%/3.0%/3.25%). Bootstrapped from bond prices: 2.46%, 3.48%, 3.74%. Treasury yields are too low as the risk-free proxy; swap rate minus 10bp used.
- 24.5 Historical hazard rates are far below bond-implied ones (A: 0.21% vs 1.15%; Aaa ratio 17x; Ba 2.27 vs 4.67; B 5.67 vs 8.02). Excess return after expected defaults: A 57 bp, Baa 102 bp, Ba 150 bp, Caa 354 bp.
  Reasons: liquidity (small), subjective depression scenarios, and mostly systematic default clustering (annual default rate ranged from 0.09% in 1979 to 3.97% in 2001 and 5.35% in 2009) plus skewed, hard-to-diversify bond returns.
  Use risk-neutral probabilities for valuation, real-world for scenario loss analysis.
- 24.6 Merton model: equity = call on assets with strike = debt; solve for asset value/vol from equity value and equity vol. Example: equity $3m, equity vol 80%, debt $10m due in 1 year, r 5% -> assets $12.40m, asset vol 21.23%, default probability 12.7%.
  Good at ranking defaults (Moody's KMV EDFs, CreditGrades); Enron (BS 24.1) showed equity prices and model-based default probability moved before ratings did, and downgrade triggers can accelerate a bankruptcy.
- 24.7 Derivatives credit risk: ISDA netting (three trades +10, +30, -25 -> exposure 15 not 40), collateral with haircuts and a 10-20 day margin period of risk, CVA/DVA, peak exposure, wrong-way risk. Special cases: an uncollateralized option is
  discounted at the counterparty's credit spread (3 x e^(-0.015x2) = $2.91); a gold forward example gives CVA 5.77 on a no-default value of 90.48.
- 24.8 Default correlation: reduced-form vs structural models; Gaussian copula with a one-factor structure x_i = a_i F + sqrt(1-a_i^2) Z_i; copula correlation often proxied by equity return correlation.
- 24.9 Credit VaR (Vasicek): worst-case default rate V(X,T) = N[(N^-1(Q) + sqrt(rho) N^-1(X))/sqrt(1-rho)]; $100m retail book, PD 2%, R 60%, rho 0.1 -> 99.9% default rate 12.8%, credit VaR $5.13m. CreditMetrics simulates rating transitions
  (Table 24.5 one-year Moody's transition matrix; first rows are Aaa 90.59% stay, Baa 88.43% stay) and the file ends there.

Skipped / not meaningful: about 2,300 lines (3,839-6,167) are a printed Sobol scatter plot (dots only) and the 3,600-7,430 range holds large number grids (Tables 21.4, 21.5). I scanned them and they carry no text beyond the table captions. No index, legal or bibliography pages were in this part (only per-chapter "Further reading" lists, which I read and ignored).

## Coverage
- File: /tmp/claude-0/s/310614889919/scratchpad/books/parts/hull_ofod_3of5.txt - 13,708 lines, 344,284 characters; read in full, in order (lines 1-13708), in about nine reads.
- First heading seen: end of Chapter 19 (The Greek Letters), problems 19.15-19.30 and the Taylor-series appendix (book pp. 449-452). Last heading seen: Chapter 24 Credit Risk, Section 24.9 CreditMetrics and Table 24.5 (page 588). Chapters in this part: 20 Volatility Smiles, 21 Basic Numerical Procedures, 22 Value at Risk, 23 Estimating Volatilities and Correlations, 24 Credit Risk (partial).
- This is a general derivatives textbook (not a trading-strategy book). It has no discussion of premium-selling rules, DTE, profit targets, or retail buying power. It touches the app only through volatility skew, IV term structure, tail risk/VaR, correlation clustering, and vol forecasting.

## Ideas that bear on the app

1. Skew means OTM puts carry more IV than OTM calls on equities since 1987 (Ch. 20.3, "volatility decreases as the strike price increases"), explained by leverage and crashophobia; skew steepens when the S&P falls. 
   SAME as the app's drop signal ("steep put skew is when puts are most expensive" in RESEARCH.md) and its preference to sell puts after sell-offs / jade-lizard rationale (puts richer than calls). Hull supplies the academic basis and the fact that skew steepens on declines. NEW: the app could cite Hull Ch. 20.3 for why a 16-delta put has higher IV than a 16-delta call and why strangles are not symmetric in IV.
2. Implied vol of a call and a put with the same strike/expiry must be identical by parity (Ch. 20.1, "The volatility smile is the same for European calls and puts"). 
   NEW (a small data check): when the app reads Schwab chains, a call/put IV gap at the same strike is quote noise, early-exercise/dividend effect or a stale quote, not information; use OTM side or mid-of-both for IV and for the 30-day IV that feeds IV rank.
3. The smile is better described in K/F0 or delta than in strike and shifts with the price (Ch. 20.4); ATM is properly K = forward, and 50-delta is ATM. 
   DIFFERENT/NEW: the app measures "30-day IV" and delta-based strikes (16 delta, 30 delta); using the forward (not spot) for ATM and delta-based moneyness is consistent. A note in the guide that "ATM IV" for rank should be taken at K near forward would be a small precision gain.
4. Term structure: IV is upward sloping when short-dated vol is historically low and downward sloping when high (Ch. 20.5, 23.6). 
   SAME in spirit as the app's calendars-in-low-IV (front month sold when IV rank low, back-month IV not well above front) and its "no calendar when back-month IV much higher than front" check. NEW: Hull gives the mechanism (mean reversion) and a quantitative GARCH term-structure example (27.4% at 10 days vs 24.3% at 500 days when current vol is above long-run).
5. Vol mean-reverts (GARCH; reversion rate 1-alpha-beta; S&P alpha+beta = 0.9935, i.e., a half-life of roughly 100 days since 0.9935^t = 0.5 at t of about 106 - my arithmetic, not stated in the text) (Ch. 23.3-23.6). 
   SAME as the premium-selling premise (IV rank high -> sell, because IV falls back). NEW: a quantitative forecast; a 45-DTE trade sees almost all of the reversion in the first third of its life; the app's 21-DTE roll/close rule is consistent with most of the vol reversion being harvested early. The text does not state this about 21 DTE; it is my inference.
6. Short-dated options respond more to a change in current vol than long-dated options: a 1-point change in instantaneous vol moves 10-day options by 0.97 points and 500-day options by 0.33 (Table 23.4). 
   NEW for the app: vega/volatility exposure should be weighted by expiry - near-dated short premium is more exposed to a vol spike per point of IV than LEAPS; Hull's "scaled vega" rule is a fix for any aggregated vega figure the app shows. Also relevant to LEAPS leverage on the Core lens: LEAPS are comparatively insensitive to IV spikes.
7. Tail risk in real data: daily FX moves beyond 3 SD occur 1.34% of days versus 0.27% under normal, 5 SD 0.08% vs ~0, and a 5-SD day "not uncommon ... once or twice every 10 years" (Ch. 20.2, 22.8). 
   SAME in spirit as the app's strong tail/stress-testing emphasis (undefined-risk multiple-of-credit loss rules, buying power caps, stress tests in Core). DIFFERENT: the app's strangle sizing based on delta/probabilities implicitly uses near-normal tail odds; Hull's data says short strikes at 1-SD are exposed to heavier tails than a lognormal model says. Supports keeping VIX-based ceilings and defined-risk share.
8. Short-gamma (short options) books have a negatively skewed P&L; a normal-based VaR understates the left tail, a long-gamma book's is overstated (Ch. 22.5, "a negative gamma portfolio tends to have a heavier left tail"). 
   NEW/SAME: supports the app's 75/25 undefined/defined risk rule only partly (that rule is from Unlucky Investor's Guide, not Hull), and supports using stress scenarios rather than a parametric VaR for a short-premium book. An app "stress" view for the options lens (reprice all open positions under e.g. a -10% / vol-doubling scenario) would fit; Hull's full-revaluation Monte Carlo/historical VaR is the standard approach.
9. Linear/delta-only VaR "tends to give poor results for low-delta portfolios" (Ch. 22.7). 
   NEW: the app's delta band (net portfolio delta) says nothing about tail loss for near-delta-neutral strangle books; a delta-neutral book can still have a large gamma/vega loss. Do not treat a small beta-weighted delta as low risk.
10. Stress test using worst historical days (19 Oct 1987, 22.3 SD; 8 Jan 1988) and management-brainstormed scenarios (Ch. 22.8); back-test VaR against actual exceedance frequency. 
    SAME: the app already has stress tests in the Core lens (BUFFETT.md). NEW: suggests running the same historical-day shocks over the open options book (short strangles), and a back-test log to see how often losses exceeded the stated worst case.
11. Estimating current volatility: weight recent data more (EWMA lambda 0.94 from RiskMetrics; GARCH(1,1)) rather than equal weights (Ch. 23). Four-index example: equal-weight 500-day VaR $217,757 vs EWMA $471,025 vs historical simulation $253,385 on a crisis day. 
    DIFFERENT: the app computes "a year of daily-return correlation" with equal weights to flag a new trade that moves with a big holding. Hull shows equal-weight correlations and vols lag a regime change; an EWMA (lambda 0.94) or shorter window correlation would react faster in stress, which is exactly when the app's correlation flag matters.
12. Correlations rise in adverse markets (Ch. 23.8: FTSE-CAC 0.918 to 0.971, DJIA-FTSE 0.489 to 0.611; footnote "correlations tend to increase in adverse market conditions"). 
    SAME as the app's use of correlation to spread underlyings and the Unlucky Investor's data (SPY and QQQ outliers coincide 67% of the time), but a caution that diversification benefit shrinks in a crisis: the app's expiration/underlying spreading should not be treated as full protection.
13. Diversification benefit is real but smaller than the sum (Ch. 22.3: stand-alone 10-day VaRs $1.47m + $0.37m vs $1.62m together at 0.3 correlation). 
    SAME as the app's underlying-diversification rule and Core's 15-20 names; Hull quantifies it with the correlation formula and offers a portfolio-variance calculation the app could use to show a "diversified" risk figure.
14. Systematic default clustering: bond defaults are not independent; annual default rate ranged from 0.09% (1979) to 5.35% (2009), recovery falls when defaults rise (Ch. 24.3-24.5). 
    NEW for Core: supports the hard checks (net debt/EBITDA, interest cover) and the Reserve/bear protocol (losses come together, in bad years, when recovery is worst); a cautionary note that credit quality screens work best on a through-the-cycle basis. Also relevant to sizing: SAME as "never borrow from the broker".
15. Merton model: equity is a call on assets, so leverage raises equity volatility and probability of default (Ch. 24.6; 20.3 leverage explanation of skew). Example: equity $3m, vol 80%, debt $10m -> 12.7% default probability. 
    SAME as the Core hard checks (net debt over 2x EBITDA fails; sell if over 3x) and the "Low risk" pillar: a theory-based reason why high leverage is penalized and why equity vol rises as price falls (also the reason skew exists). NEW: a Merton-style distance-to-default could be an additional Low-risk metric for Core, using market cap, equity vol and debt from filings.
16. Credit ratings change slowly; equity prices carry more up-to-date information about default risk (Ch. 24.6; Enron, BS 24.1). 
    NEW/SAME: Core's sell-on-thesis-break using rank/net-debt/FCF yield could add a market-signal check (equity vol and price drawdown) as an early warning; the app is rating-agnostic (SEC filings), so SAME on the premise and an addition on market data.
17. Real-world vs risk-neutral probabilities: market-implied default probabilities are several times the historical ones (Ch. 24.5, Aaa 17x; A 5.5x; ratio shrinks to ~1.4-2 for B/Caa), meaning investors are paid an excess return for bearing systematic default risk (A: 57 bp excess, Ba 150 bp). 
    SAME in spirit as the variance risk premium behind short premium selling (implied > realized vol), although Hull does not make the equity-vol claim in this part; the text only shows it for default probabilities. Cautious analogy only.
18. Binary events: a stock that will jump to one of two prices produces a "frown" not a smile (Table 20.3; 69% IV at the money, 49% at K=56) (Ch. 20.8). 
    NEW for the earnings play: pre-event option prices embed a bimodal outcome; IV measured from ATM overstates the vol of a normal-ish move and implied-move (straddle price) is the better scale for strike distance; the app's rule to sell outside the expected move and close after the IV crush is consistent. No Hull rule on earnings exists in this part.
19. Binomial/American pricing: exercising an in-the-money American put early is sometimes optimal, but not always (Ch. 21.1, node B 10.36 vs 10.31). 
    SAME/NEW: relevant to the app's expiration-day and early-assignment handling (RESEARCH.md mentions Natenberg for early exercise); Hull offers no new rule; nothing for dividends beyond ex-dividend modelling. Not a trading rule.
20. Black-Scholes as an interpolation tool, with model choice mattering mostly for exotics (Ch. 20.7). 
    SAME: the app treats Schwab IV and chain data as inputs rather than computing model prices; no change. Supports not over-engineering pricing models.

## Cautions

- This part is a pricing/risk-management textbook for dealers. None of its numbers are trading rules for retail premium sellers, and nothing here tests tastylive-style rules (DTE, profit targets, IV rank). Any "support" for the app is by analogy only; I flag the analogies in the list above (items 5, 6, 8, 17) as my inference.
- The empirical tail table (20.1) is for 12 currency pairs over 10 years, from a 1998 paper; the volatility-surface table (20.2) is an illustrative FX example, not market data; the equity-smile discussion is qualitative (Figures 20.3-20.4 have no numbers). Do not read FX figures as equity-option facts.
- GARCH numbers (S&P 500, July 2005-Aug 2010) cover the 2008 crisis; long-run vol 1.44%/day is inflated by it. Hull himself finds equal-weight and EWMA VaR differing by 2x on one day (Sept 2008), so conclusions depend heavily on window choice.
- VaR itself is criticized in the chapter (same VaR, very different tails; expected shortfall proposed; Basel considering the switch). The Table 22.1-22.4 historical simulation relies on a single crisis day as the worst scenario.
- The chapter text says a 5-SD move "once every 7,000 years" under normality (Ch. 22.8); that is Hull's statement. The text elsewhere gives the 5-SD empirical frequency only for currencies.
- Credit-risk chapters (24) concern bonds and bank counterparty exposure; link to Core stock quality screens is only conceptual (Merton leverage idea), and the Merton example is a made-up firm.
- In Ch. 20 the claim that implied vols of calls and puts are equal is exact for European options; for American options it is "approximately true" and breaks for deep ITM puts or around dividends - relevant to the app's Schwab data, which is American-style.
- The extraction of the file is imperfect: math symbols are dropped (Greek letters, exponents), so some formulas above are my reading of the surrounding words; numbers quoted were read from the text and examples, not recomputed except where noted (the half-life remark in item 5 is my own arithmetic).
- Lines 3,839-6,167 are a plotted-points figure and 6,549-7,431 grids (Tables 21.4, 21.5), skipped for content; the file ends mid-Table 24.5 (credit transition matrix), so the remainder of Ch. 24 (credit derivatives are Ch. 25) is in part 4.
