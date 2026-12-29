import { useCallback, useContext, useState } from "react";
import { getJson } from "./api";
import { AccountContext } from "./context";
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
                <th className="l">Why</th>
                <th className="l">Order</th>
              </tr>
            </thead>
            <tbody>
              {items.map((x) => (
                <tr key={x.symbol}>
                  <td className="l">
                    <a href={`#/trade/${x.symbol}`}>{x.symbol}</a>
                  </td>
                  <td className="l">
                    {sell ? "Sell" : x.kind === "top up" ? "Buy more" : "Buy"}
                  </td>
                  <td>{x.shares}</td>
                  <td>{money(x.price)}</td>
                  <td>{money((sell ? x.proceeds : x.cost) ?? 0)}</td>
                  <td className="l wrap-ok">{x.reasons.join("; ")}</td>
                  <td className="l">
                    <CoreOrder
                      symbol={x.symbol}
                      shares={x.shares}
                      sell={!!sell}
                    />
                  </td>
                </tr>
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
        Never margin. These are what the plan would do on the last ranking;
        nothing is placed.
      </p>
      <p className="sub">
        Last ranked{" "}
        {view.ranked_at
          ? new Date(view.ranked_at * 1000).toLocaleDateString()
          : "never"}
        .{" "}
        {view.level === "notify"
          ? `The ranking is read again every ${view.rebalance_days} days and you are messaged what the plan would do.`
          : "Quarterly re-ranking is off for this account (Settings, Core stocks, Automation level)."}{" "}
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
