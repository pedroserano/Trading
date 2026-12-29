import { Fragment, useCallback, useContext, useState } from "react";
import { getJson } from "./api";
import { AccountContext } from "./context";
import CoreBoxes from "./CoreBoxes";
import { CoreOrder } from "./CoreOrder";
import { money, pct } from "./format";
import { usePolling } from "./usePolling";

interface Item {
  symbol: string;
  shares: number;
  price: number;
  cost?: number;
  proceeds?: number;
  kind?: string;
  rank?: number;
  reasons: string[];
}
interface LeapsRow {
  symbol: string;
  call_symbol: string;
  strike: number;
  expiration: string;
  dte: number;
  contracts: number;
  debit: number;
  cost: number;
  exposure: number;
  reasons: string[];
}
interface PutRow {
  symbol: string;
  put_symbol: string;
  strike: number;
  expiration: string;
  dte: number;
  contracts: number;
  credit: number | null;
  notional: number;
  reasons: string[];
}
interface Cash {
  free_cash: number;
  reserve: number;
  puts: number;
  spendable: number;
}
interface View {
  buys: Item[];
  sells: Item[];
  trims: Item[];
  cash: Cash;
  notes: string[];
  ranked_at: number | null;
  level: string;
  rebalance_days: number;
  bear: {
    active: boolean;
    known: boolean;
    drawdown?: number;
    trigger: number;
    resume_yield?: number | null;
  };
  derisk?: {
    short_by: number;
    steps: { step: number; what: string; detail: string }[];
  } | null;
  leaps: LeapsRow[];
  leaps_notes: string[];
  puts: PutRow[];
  put_notes: string[];
  entry_prices: {
    symbol: string;
    price: number | null;
    fcf_yield: number | null;
    entry_price: number | null;
  }[];
}

function Table({
  title,
  items,
  sell,
}: {
  title: string;
  items: Item[];
  sell?: boolean;
}) {
  return (
    <section>
      <h3>
        {title} ({items.length})
      </h3>
      {items.length === 0 ? (
        <p className="dim-text">None.</p>
      ) : (
        <div className="table-wrap">
          <table className="positions core-rank">
            <thead>
              <tr>
                <th className="l">Stock</th>
                <th className="l">Action</th>
                <th>Shares</th>
                <th>Price</th>
                <th>{sell ? "Proceeds" : "Cost"}</th>
                <th className="l why-col">Why</th>
                <th className="l">Order</th>
              </tr>
            </thead>
            <tbody>
              {items.map((x) => (
                <Fragment key={x.symbol}>
                  <tr>
                    <td className="l">
                      <a href={`#/trade/${x.symbol}`}>{x.symbol}</a>
                    </td>
                    <td className="l">
                      {sell ? "Sell" : x.kind === "top up" ? "Buy more" : "Buy"}
                    </td>
                    <td>{x.shares}</td>
                    <td>{money(x.price)}</td>
                    <td>{money((sell ? x.proceeds : x.cost) ?? 0)}</td>
                    <td className="l wrap-ok why-col">
                      {x.reasons.join("; ")}
                    </td>
                    <td className="l">
                      <CoreOrder
                        symbol={x.symbol}
                        shares={x.shares}
                        sell={!!sell}
                      />
                    </td>
                  </tr>
                  <tr className="why-row">
                    <td colSpan={7} className="l wrap-ok">
                      {x.reasons.join("; ")}
                    </td>
                  </tr>
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** Core Proposals: what the plan would buy, trim or sell today, with reasons. Reads only. */
export function Proposals() {
  const account = useContext(AccountContext);
  const [view, setView] = useState<View | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(
    async (current: () => boolean) => {
      try {
        const v = await getJson<View>(
          `/api/core-stocks/proposals?account=${encodeURIComponent(account)}`,
        );
        if (current()) {
          setView(v);
          setError(null);
        }
      } catch (e) {
        if (current()) setError((e as Error).message);
      }
    },
    [account],
  );
  usePolling(load, 30000);
  if (error) return <div className="banner warn">{error}</div>;
  if (!view) return <div className="dim-text">Loading…</div>;
  const c = view.cash;
  return (
    <div className="core-proposals">
      <p className="sub">
        Cash to spend {money(c.spendable)}: {money(c.free_cash)} cash and sweep,
        less {money(c.reserve)} Reserve and {money(c.puts)} kept for short puts.
        Never margin.
      </p>
      <p className="sub">
        Last ranked{" "}
        {view.ranked_at
          ? new Date(view.ranked_at * 1000).toLocaleDateString()
          : "never"}
        .{" "}
        {view.level === "notify"
          ? `The ranking is read again every ${view.rebalance_days} days and you are messaged what the plan would do.`
          : "Quarterly re-ranking is off for this account (Settings, Core Stocks, Automation level)."}{" "}
        {view.bear.known
          ? `The S&P 500 is ${pct(view.bear.drawdown ?? 0, 1)} below its high; the bear protocol starts at ${pct(view.bear.trigger, 0)}.`
          : "The S&P 500 drawdown is not known yet."}
      </p>
      {view.notes.map((n) => (
        <div key={n} className="msg">
          {n}
        </div>
      ))}
      <Table title="Sell" items={view.sells} sell />
      <Table title="Trim" items={view.trims} sell />
      <Table title="Buy" items={view.buys} />
      <CoreBoxes account={account} />
      {view.derisk ? (
        <section className="msg block">
          <h3>Stress equity is close to the margin floor</h3>
          <p className="sub">
            Short by about {money(view.derisk.short_by)}. Working down this
            order stops at the first step that restores it. All proposals only;
            nothing is placed for you.
          </p>
          <ol>
            {view.derisk.steps.map((x) => (
              <li key={x.step} value={x.step}>
                <b>{x.what}.</b> {x.detail}
              </li>
            ))}
          </ol>
        </section>
      ) : null}
      {view.leaps.length || view.leaps_notes.length ? (
        <section>
          <h3>LEAPS for the leverage target ({view.leaps.length})</h3>
          {view.leaps.length ? (
            <div className="table-wrap">
              <table className="positions core-rank">
                <thead>
                  <tr>
                    <th className="l">Call</th>
                    <th>Contracts</th>
                    <th>Debit</th>
                    <th>Cash</th>
                    <th>Exposure</th>
                    <th className="l why-col">Why</th>
                    <th className="l">Order</th>
                  </tr>
                </thead>
                <tbody>
                  {view.leaps.map((x) => (
                    <Fragment key={x.call_symbol}>
                      <tr>
                        <td className="l">
                          {x.symbol} {x.strike} call, {x.expiration} ({x.dte}{" "}
                          days)
                        </td>
                        <td>{x.contracts}</td>
                        <td>{money(x.debit)}</td>
                        <td>{money(x.cost)}</td>
                        <td>{money(x.exposure)}</td>
                        <td className="l wrap-ok why-col">
                          {x.reasons.join("; ")}
                        </td>
                        <td className="l">
                          <CoreOrder
                            symbol={x.call_symbol}
                            shares={x.contracts}
                            sell={false}
                            call
                          />
                        </td>
                      </tr>
                      <tr className="why-row">
                        <td colSpan={7} className="l wrap-ok">
                          {x.reasons.join("; ")}
                        </td>
                      </tr>
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {view.leaps_notes.map((n) => (
            <div key={n} className="msg">
              {n}
            </div>
          ))}
        </section>
      ) : null}
      {view.bear.active ? (
        <section>
          <h3>Cash-secured puts ({view.puts.length})</h3>
          <p className="sub">
            Puts sold at the strike where a top-quality stock reaches the resume
            yield, secured by cash you hold (never margin), scaled in as the
            market falls. Assignment buys the stock at a price that meets the
            buy rule.
          </p>
          {view.puts.length ? (
            <div className="table-wrap">
              <table className="positions core-rank">
                <thead>
                  <tr>
                    <th className="l">Put</th>
                    <th>Contracts</th>
                    <th>Credit</th>
                    <th>Cash secured</th>
                    <th className="l why-col">Why</th>
                    <th className="l">Order</th>
                  </tr>
                </thead>
                <tbody>
                  {view.puts.map((x) => (
                    <Fragment key={x.put_symbol}>
                      <tr>
                        <td className="l">
                          {x.symbol} {x.strike} put, {x.expiration} ({x.dte}{" "}
                          days)
                        </td>
                        <td>{x.contracts}</td>
                        <td>{x.credit == null ? "–" : money(x.credit)}</td>
                        <td>{money(x.notional)}</td>
                        <td className="l wrap-ok why-col">
                          {x.reasons.join("; ")}
                        </td>
                        <td className="l">
                          <CoreOrder
                            symbol={x.put_symbol}
                            shares={x.contracts}
                            sell
                            put
                          />
                        </td>
                      </tr>
                      <tr className="why-row">
                        <td colSpan={7} className="l wrap-ok">
                          {x.reasons.join("; ")}
                        </td>
                      </tr>
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="dim-text">None.</p>
          )}
          {view.put_notes.map((n) => (
            <div key={n} className="msg">
              {n}
            </div>
          ))}
        </section>
      ) : null}
      {view.bear.active && view.entry_prices.length ? (
        <section>
          <h3>Where top-quality stocks reach the resume yield</h3>
          <p className="sub">
            The price at which each stock's free cash flow yield reaches{" "}
            {pct(view.bear.resume_yield ?? 0, 1)}: where buying resumes, and the
            strike a cash-secured put would aim at. The app places no puts for
            this.
          </p>
          <div className="table-wrap">
            <table className="positions core-rank">
              <thead>
                <tr>
                  <th className="l">Stock</th>
                  <th>Price</th>
                  <th>FCF yield</th>
                  <th>Price for the resume yield</th>
                </tr>
              </thead>
              <tbody>
                {view.entry_prices.map((e) => (
                  <tr key={e.symbol}>
                    <td className="l">{e.symbol}</td>
                    <td>{e.price == null ? "–" : money(e.price)}</td>
                    <td>{e.fcf_yield == null ? "–" : pct(e.fcf_yield, 1)}</td>
                    <td>
                      {e.entry_price == null ? "–" : money(e.entry_price)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
    </div>
  );
}
