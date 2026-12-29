import { useEffect, useState } from "react";
import { getJson } from "./api";
import { CoreOrder } from "./CoreOrder";
import { money, shortDate } from "./format";

interface Held {
  symbol: string;
  expiration: string;
  dte: number;
  contracts: number;
  face: number;
  credit: number;
  status: string;
  covered: boolean;
  notes: string[];
}
interface Proposal {
  expiration: string;
  dte: number;
  contracts: number;
  credit: number;
  credit_each: number;
  face: number;
  rate: number | null;
  k1: number;
  k2: number;
  limit_credit: number;
  legs: {
    symbol: string;
    quantity: number;
    put_call: string;
    strike: number;
  }[];
  blocked: string[];
}
interface View {
  enabled: boolean;
  why_off: string[];
  rolls: Held[];
  proposal: Proposal | null;
  notes: string[];
}

/** Short SPX boxes: Core's financing under portfolio margin. Shown only for those accounts. */
export default function CoreBoxes({ account }: { account: string }) {
  const [v, setV] = useState<View | null>(null);
  const [margin, setMargin] = useState<string>("reg_t");
  useEffect(() => {
    getJson<View & { margin_type: string }>(
      `/api/core-stocks/boxes?account=${encodeURIComponent(account)}`,
    )
      .then((x) => {
        setV(x);
        setMargin(x.margin_type);
      })
      .catch(() => setV(null));
  }, [account]);
  if (!v || margin !== "pm") return null;
  return (
    <section>
      <h3>Box spreads (financing)</h3>
      <p className="sub">
        A short SPX box takes in cash now and owes its face value at expiration,
        a loan at a fixed rate. The face is repaid from the Reserve, never by
        selling stock. Placed by you, one at a time.
      </p>
      {v.why_off.map((x) => (
        <div key={x} className="msg">
          {x}
        </div>
      ))}
      {v.rolls.length ? (
        <div className="table-wrap">
          <table className="positions core-rank">
            <thead>
              <tr>
                <th className="l">Box</th>
                <th>Boxes</th>
                <th>Face</th>
                <th>Days</th>
                <th className="l">Status</th>
                <th className="l">Notes</th>
              </tr>
            </thead>
            <tbody>
              {v.rolls.map((b) => (
                <tr key={b.expiration}>
                  <td className="l">
                    {b.symbol} {shortDate(b.expiration)}
                  </td>
                  <td>{b.contracts}</td>
                  <td>{money(b.face)}</td>
                  <td>{b.dte}</td>
                  <td className={`l ${b.status === "ok" ? "" : "warn-text"}`}>
                    {b.status}
                  </td>
                  <td className="l wrap-ok">{b.notes.join(" ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {v.proposal ? (
        <div>
          <p>
            Sell {v.proposal.contracts} box(es) on {v.proposal.k1} /{" "}
            {v.proposal.k2}, expiring {shortDate(v.proposal.expiration)} (
            {v.proposal.dte} days): about {money(v.proposal.credit)} in,{" "}
            {money(v.proposal.face)} owed at the end
            {v.proposal.rate == null
              ? ""
              : `, a rate of ${(v.proposal.rate * 100).toFixed(2)}% a year`}
            .
          </p>
          {v.proposal.blocked.map((x) => (
            <div key={x} className="msg warn">
              {x}
            </div>
          ))}
          {v.proposal.blocked.length === 0 ? (
            <CoreOrder
              symbol="SPX"
              shares={v.proposal.contracts}
              sell
              box={v.proposal.legs.map((l) => ({
                symbol: l.symbol,
                quantity: l.quantity,
              }))}
            />
          ) : null}
        </div>
      ) : null}
      {v.notes.map((x) => (
        <div key={x} className="msg">
          {x}
        </div>
      ))}
    </section>
  );
}
