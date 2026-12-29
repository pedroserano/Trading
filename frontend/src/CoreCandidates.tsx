import { useCallback, useContext, useState } from "react";
import { getJson, postJson } from "./api";
import { AccountContext } from "./context";
import { money, num, pct } from "./format";
import { usePolling } from "./usePolling";

interface Row {
  rank: number;
  symbol: string;
  name: string | null;
  sector: string | null;
  score: number;
  price: number | null;
  fcf_yield: number | null;
  needed: number | null;
  owned: number;
  sizing: {
    shares_low: number;
    shares_high: number;
    dollars_high: number;
    target_pct: number | null;
  } | null;
  notes: string[];
  user_note?: string;
}
interface Gap {
  symbol: string;
  name: string | null;
  sector: string | null;
  reasons: string[];
  flags: string[];
}
interface Other {
  rank: number;
  symbol: string;
  name: string | null;
  sector: string | null;
  score: number;
  fcf_yield: number | null;
  needed: number | null;
  price_ok: boolean | null;
}
interface View {
  ranked_at: number | null;
  treasury: { date: string; yield: number } | null;
  buy_room: number | null;
  per_name: { low: number; high: number } | null;
  candidates: Row[];
  waiting: Row[];
  others: Other[];
  insufficient: Gap[];
  failed: Gap[];
}

/** Your own note on a stock: why is it cheap, and Fisher's fifteen points. Saved when you
 * leave the box; Core never acts on it. */
function NoteBox({ symbol, initial }: { symbol: string; initial: string }) {
  const [text, setText] = useState(initial);
  const [saved, setSaved] = useState(initial);
  return (
    <input
      className="note-box"
      value={text}
      maxLength={2000}
      placeholder="Why is it cheap? Fisher's 15 points…"
      aria-label={`Your note on ${symbol}`}
      onChange={(e) => setText(e.target.value)}
      onBlur={async () => {
        if (text === saved) return;
        await postJson("/api/core-stocks/notes", { symbol, text });
        setSaved(text);
      }}
    />
  );
}

function Table({ rows, why, buy }: { rows: Row[]; why: string; buy: boolean }) {
  if (!rows.length) return <p className="dim-text">{why}</p>;
  return (
    <div className="table-wrap">
      <table className="positions core-rank">
        <thead>
          <tr>
            <th>#</th>
            <th className="l">Stock</th>
            <th className="l">Sector</th>
            <th>Score</th>
            <th>Price</th>
            <th title="Free cash flow over market value, through the cycle">
              FCF yield
            </th>
            <th title="The least yield that clears the 10-year Treasury plus 1.5 points">
              Needs
            </th>
            {buy ? (
              <th title="Its target share of your stock holdings: an equal share scaled by its score">
                Weight
              </th>
            ) : null}
            {buy ? (
              <th title="Whole shares the per-name band buys at today's price">
                Shares to buy
              </th>
            ) : null}
            <th>Held</th>
            <th
              className="l"
              title="Your own note, saved when you leave the box. Fisher's fifteen points and 'why is it cheap?' are in the Buffett guide."
            >
              Your note
            </th>
            <th className="l">Notes</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((x) => (
            <tr key={x.symbol}>
              <td>{x.rank}</td>
              <td className="l">
                <a href={`#/trade/${x.symbol}`}>{x.symbol}</a>
                <div className="sub">{x.name}</div>
              </td>
              <td className="l">{x.sector ?? "–"}</td>
              <td>
                <b>{num(x.score, 1)}</b>
              </td>
              <td>{x.price == null ? "–" : money(x.price)}</td>
              <td
                className={
                  x.needed != null &&
                  x.fcf_yield != null &&
                  x.fcf_yield >= x.needed
                    ? "pos"
                    : "neg"
                }
              >
                {x.fcf_yield == null ? "–" : pct(x.fcf_yield, 1)}
              </td>
              <td>{x.needed == null ? "–" : pct(x.needed, 1)}</td>
              {buy ? (
                <td>
                  {x.sizing?.target_pct == null
                    ? "–"
                    : pct(x.sizing.target_pct, 1)}
                </td>
              ) : null}
              {buy ? (
                <td>
                  {x.sizing
                    ? x.sizing.shares_high < 1
                      ? "0"
                      : `${x.sizing.shares_low}–${x.sizing.shares_high}`
                    : "–"}
                  {x.sizing && x.sizing.shares_high >= 1 ? (
                    <div className="sub">
                      up to {money(x.sizing.dollars_high)}
                    </div>
                  ) : null}
                </td>
              ) : null}
              <td>{x.owned ? num(x.owned, 0) : ""}</td>
              <td className="l">
                <NoteBox symbol={x.symbol} initial={x.user_note ?? ""} />
              </td>
              <td className="l wrap-ok">{x.notes.join("; ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Core Candidates: the ranking read for the account in use. Read only. */
export function Candidates({ onRank }: { onRank: () => void }) {
  const account = useContext(AccountContext);
  const [view, setView] = useState<View | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(
    async (current: () => boolean) => {
      try {
        const v = await getJson<View>(
          `/api/core-stocks/candidates?account=${encodeURIComponent(account)}`,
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
  if (!view.ranked_at)
    return (
      <p className="dim-text">
        Nothing has been ranked yet. Choose the universe and run the ranking on
        the{" "}
        <button type="button" className="linkish" onClick={onRank}>
          Ranking
        </button>{" "}
        tab.
      </p>
    );
  return (
    <div className="core-candidates">
      <p className="sub">
        Ranked {new Date(view.ranked_at * 1000).toLocaleString()}
        {view.treasury
          ? ` · 10-year Treasury ${pct(view.treasury.yield, 2)}`
          : ""}{" "}
        · room to buy {money(view.buy_room)}
        {view.per_name
          ? ` · per name ${money(view.per_name.low)}–${money(view.per_name.high)}`
          : ""}
      </p>
      <h3>Candidates ({view.candidates.length})</h3>
      <Table
        rows={view.candidates}
        buy
        why="None right now: nothing among the best is also cheap enough. That is the discipline working."
      />
      <h3>Excellent, but wait for the price ({view.waiting.length})</h3>
      <Table
        rows={view.waiting}
        buy={false}
        why="No top-quality stock is priced too high."
      />
      {view.insufficient.length ? (
        <>
          <h3>Insufficient data ({view.insufficient.length})</h3>
          <div className="table-wrap">
            <table className="positions">
              <tbody>
                {view.insufficient.map((g) => (
                  <tr key={g.symbol}>
                    <td className="l">
                      <b>{g.symbol}</b>
                      <div className="sub">{g.name}</div>
                    </td>
                    <td className="l wrap-ok">
                      {[...g.reasons, ...g.flags].join("; ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}
      {view.others.length ? (
        <details>
          <summary>
            Ranked, but not among the best ({view.others.length})
          </summary>
          <div className="table-wrap">
            <table className="positions">
              <thead>
                <tr>
                  <th>#</th>
                  <th className="l">Stock</th>
                  <th>Score</th>
                  <th>FCF yield</th>
                  <th>Needs</th>
                  <th className="l">Price</th>
                </tr>
              </thead>
              <tbody>
                {view.others.map((o) => (
                  <tr key={o.symbol}>
                    <td>{o.rank}</td>
                    <td className="l">
                      <b>{o.symbol}</b>
                      <div className="sub">{o.name}</div>
                    </td>
                    <td>{num(o.score, 1)}</td>
                    <td>{o.fcf_yield == null ? "–" : pct(o.fcf_yield, 1)}</td>
                    <td>{o.needed == null ? "–" : pct(o.needed, 1)}</td>
                    <td className={o.price_ok ? "pos l" : "neg l"}>
                      {o.price_ok == null
                        ? "?"
                        : o.price_ok
                          ? "Cheap enough"
                          : "Too dear"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      ) : null}
      {view.failed.length ? (
        <details>
          <summary>Failed a hard check ({view.failed.length})</summary>
          <div className="table-wrap">
            <table className="positions">
              <tbody>
                {view.failed.map((g) => (
                  <tr key={g.symbol}>
                    <td className="l">
                      <b>{g.symbol}</b>
                      <div className="sub">{g.name}</div>
                    </td>
                    <td className="l wrap-ok">{g.reasons.join("; ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      ) : null}
    </div>
  );
}
