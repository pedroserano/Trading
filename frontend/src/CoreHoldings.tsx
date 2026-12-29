import { useCallback, useContext, useState } from "react";
import { getJson } from "./api";
import { AccountContext } from "./context";
import { money, num, pct } from "./format";
import { usePolling } from "./usePolling";

interface Row {
  symbol: string;
  name: string | null;
  sector: string | null;
  shares: number;
  held: number;
  price: number | null;
  value: number | null;
  pct_nlv: number | null;
  pct_target: number | null;
  target_pct: number | null;
  status: "below" | "in" | "above" | "no_buy" | "trim" | null;
  add_to_band: { low: number; high: number } | null;
  trim_shares: number | null;
  screen: string;
  notes: string[];
}
interface View {
  holdings: Row[];
  total: number;
  names: number;
  sectors: number;
  gross_target: number;
  warnings: string[];
}

const STATUS: Record<string, [string, string]> = {
  below: ["Below the band", ""],
  in: ["In the band", "pos"],
  above: ["Above the band", ""],
  no_buy: ["Over the buy cap", "neg"],
  trim: ["Over the hard cap", "neg"],
};

/** Core Holdings: the account's Core list read against the plan. Read only. */
export function Holdings() {
  const account = useContext(AccountContext);
  const [view, setView] = useState<View | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(
    async (current: () => boolean) => {
      try {
        const v = await getJson<View>(
          `/api/core-stocks/holdings?account=${encodeURIComponent(account)}`,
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
  usePolling(load, 15000);
  if (error) return <div className="banner warn">{error}</div>;
  if (!view) return <div className="dim-text">Loading…</div>;
  if (!view.holdings.length)
    return (
      <p className="dim-text">
        This account holds no shares. Core Stocks is read straight from the
        broker: every long share position the account holds.
      </p>
    );
  return (
    <div className="core-holdings">
      <p className="sub">
        {view.names} {view.names === 1 ? "name" : "names"} in {view.sectors}{" "}
        {view.sectors === 1 ? "sector" : "sectors"} · {money(view.total)} of a{" "}
        {money(view.gross_target)} target
      </p>
      {view.warnings.map((w) => (
        <div key={w} className="msg">
          {w}
        </div>
      ))}
      <div className="table-wrap">
        <table className="positions core-rank">
          <thead>
            <tr>
              <th className="l">Stock</th>
              <th className="l">Sector</th>
              <th>Shares</th>
              <th>Price</th>
              <th>Value</th>
              <th title="Share of net liq: the caps are in these terms">
                % net liq
              </th>
              <th title="Share of Core's stock target">% target</th>
              <th title="Its target share of your stock holdings: an equal share scaled by its score">
                Weight
              </th>
              <th className="l">Against the band</th>
              <th title="Whole shares to reach the bottom of the band, and the most that stays inside it">
                Add
              </th>
              <th className="l">In the last ranking</th>
              <th className="l">Notes</th>
            </tr>
          </thead>
          <tbody>
            {view.holdings.map((x) => {
              const [label, cls] = x.status ? STATUS[x.status] : ["–", ""];
              return (
                <tr key={x.symbol}>
                  <td className="l">
                    <a href={`#/trade/${x.symbol}`}>{x.symbol}</a>
                    <div className="sub">{x.name}</div>
                  </td>
                  <td className="l">{x.sector ?? "–"}</td>
                  <td>{num(x.shares, 0)}</td>
                  <td>{x.price == null ? "–" : money(x.price)}</td>
                  <td>{x.value == null ? "–" : money(x.value)}</td>
                  <td>{x.pct_nlv == null ? "–" : pct(x.pct_nlv, 1)}</td>
                  <td>{x.pct_target == null ? "–" : pct(x.pct_target, 1)}</td>
                  <td>{x.target_pct == null ? "–" : pct(x.target_pct, 1)}</td>
                  <td className={`l ${cls}`}>{label}</td>
                  <td>
                    {x.trim_shares
                      ? `trim ${x.trim_shares}`
                      : x.add_to_band
                        ? `${x.add_to_band.low}–${x.add_to_band.high}`
                        : ""}
                  </td>
                  <td className="l wrap-ok">{x.screen}</td>
                  <td className="l wrap-ok">{x.notes.join("; ")}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
