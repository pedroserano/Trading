# Future plan: tax cost and tax-loss harvesting

Status: parked. Not part of the Core lens or any current phase. Nothing here is built, and
nothing in `docs/CORE-PLAN.md` depends on it. Not tax advice; Schwab's 1099-B and a tax
preparer are the authority.

## Why parked

Full tax accounting (wash-sale basis adjustments across lots, options and accounts) is hard
to get right and duplicates the broker's 1099-B. Only three narrow pieces are worth building,
and only after the Core lens is running.

## Pieces, in priority order

1. **Wash-sale guard** (`guards.py`). After a loss is harvested on a symbol, block opening
   trades on that symbol and on symbols marked substantially identical, for the 61-day window
   (30 days before and 30 days after the sale). It must stop the scanner, automanage and
   rolls, and warn on manual tickets. Contracts or options to acquire the stock count, so
   long calls, LEAPS and ZEBRAs are blocked, and a short put that could be assigned is
   flagged. Purchases in the last 30 days before a sale also count, so a check on any
   planned harvest looks back as well as forward.
2. **Tax view, read-only.** Year-to-date realized gains and losses from the trade history the
   app already keeps, the offset a loss would give against those gains, and the estimated tax
   cost of selling a lot. Uses a bracket setting and is labelled an estimate. This also gives
   the Core index-fund "rotate" setting its tax-cost display (CORE-PLAN.md section 5.3).
3. **Harvest candidates.** Lots with unrealized losses, what each would offset, the date its
   wash window would end, and symbols blocked meanwhile.

## Known complications

- Index options (for example SPX) and equity options are taxed differently.
- Lot matching has to follow Schwab's cost-basis method for each account.
- Wash sales apply across all of the taxpayer's accounts, including IRAs and a spouse's;
  the app sees only the accounts ticked at Schwab sign-in.
- "Substantially identical" is not formally defined for funds, so any mapping of similar
  funds is a user-editable list with a risk note, not a rule.
- A fund that holds a physical commodity (for example gold) may be taxed differently from an
  ordinary stock fund; unverified here, so ask a preparer before relying on any estimate.
- The app should never record a wash-sale adjustment itself; it shows warnings and estimates
  only.

## Revisit when

The Core lens is live through phase 5, and a year of trade history is in the app.
