import { useCallback, useState } from "react";
import { getJson, postJson } from "./api";
import { num, pct } from "./format";
import { Candidates } from "./CoreCandidates";
import { Holdings } from "./CoreHoldings";
import { Proposals } from "./CoreProposals";
import { Dashboard } from "./CoreSleeves";
import { usePolling } from "./usePolling";

interface Gate {
  pass: boolean | null;
  fcf_yield: number | null;
  needed: number | null;
}
interface Ranked {
  rank: number;
  symbol: string;
  name: string | null;
  sector: string | null;
  price: number | null;
  score: number;
  pillars: { quality: number; moat: number; risk: number; value: number };
  metrics: Record<string, number | null>;
  ranked_against: string;
  gate: Gate | null;
  top_quality: boolean;
  candidate: boolean;
}
interface Excluded {
  symbol: string;
  name: string | null;
  sector: string | null;
  reasons: string[];
}
interface UniverseView {
  settings: { indexes: string[]; extra: string[]; dropped_sectors: string[] };
  available: Record<string, string>;
  loaded: string[];
  symbols: string[];
  dropped: Record<string, number>;
  total: number;
}
interface Draft {
  indexes: string[];
  text: string;
  dropped: string[];
}
const SECTORS = [
  "Communication Services",
  "Consumer Discretionary",
  "Consumer Staples",
  "Energy",
  "Financials",
  "Health Care",
  "Industrials",
  "Information Technology",
  "Materials",
  "Real Estate",
  "Utilities",
];
interface View {
  universe: UniverseView;
  result: { ranked: Ranked[]; excluded: Excluded[] } | null;
  at: number | null;
  treasury: { date: string; yield: number } | null;
  running: boolean;
  progress: { done: number; total: number };
  error: string | null;
}

const PILLARS = [
  ["quality", "Quality", "35%"],
  ["moat", "Moat", "25%"],
  ["risk", "Low risk", "20%"],
  ["value", "Value", "20%"],
] as const;

/** The core stock lens: the Buffett screen and ranking of the universe you list. Read only. */
/** The value a ranking column sorts by (null sorts last either way). */
function sortValue(x: Ranked, key: string): number | string | null {
  if (key.startsWith("pillar:"))
    return x.pillars[key.slice(7) as keyof Ranked["pillars"]] ?? null;
  switch (key) {
    case "rank":
      return x.rank;
    case "symbol":
      return x.symbol;
    case "sector":
      return x.sector;
    case "score":
      return x.score;
    case "fcf":
      return x.metrics.fcf_yield ?? null;
    case "price":
      return x.gate?.pass == null ? null : x.gate.pass ? 1 : 0;
    case "verdict":
      return x.candidate ? 2 : x.top_quality ? 1 : 0;
  }
  return null;
}

function Screen() {
  const [view, setView] = useState<View | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [showOut, setShowOut] = useState(false);
  const [sort, setSort] = useState<{ key: string; desc: boolean }>({
    key: "rank",
    desc: false,
  });

  const load = useCallback(async (current: () => boolean) => {
    try {
      const v = await getJson<View>("/api/core-stocks");
      if (current()) setView(v);
    } catch (e) {
      if (current()) setError((e as Error).message);
    }
  }, []);
  usePolling(load, 4000);

  const act = async (fn: () => Promise<View>) => {
    setError(null);
    try {
      setView(await fn());
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const save = () =>
    act(async () => {
      const v = await postJson<View>("/api/core-stocks/universe", {
        indexes: draft?.indexes,
        text: draft?.text,
        dropped_sectors: draft?.dropped,
      });
      setDraft(null);
      return v;
    });
  const run = () => act(() => postJson<View>("/api/core-stocks/run", {}));

  if (!view) return <div className="dim-text">{error ?? "Loading…"}</div>;
  const cur: Draft = draft ?? {
    indexes: view.universe.settings.indexes,
    text: view.universe.settings.extra.join(" "),
    dropped: view.universe.settings.dropped_sectors,
  };
  const r = view.result;
  const sortedRanked = [...(r?.ranked ?? [])].sort((a, b) => {
    const x = sortValue(a, sort.key);
    const y = sortValue(b, sort.key);
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1;
    const c = x < y ? -1 : x > y ? 1 : 0;
    return sort.desc ? -c : c;
  });
  const th = (key: string, label: string, title?: string, left?: boolean) => (
    <th
      key={key}
      title={title}
      className={`sortable ${left ? "l" : ""}`}
      aria-sort={
        sort.key === key ? (sort.desc ? "descending" : "ascending") : "none"
      }
      onClick={() =>
        setSort({
          key,
          // Text and rank start low to high; every figure starts with the biggest.
          desc:
            sort.key === key
              ? !sort.desc
              : !["rank", "symbol", "sector"].includes(key),
        })
      }
    >
      {label}
      {sort.key === key ? (sort.desc ? " ↓" : " ↑") : ""}
    </th>
  );
  const when = view.at ? new Date(view.at * 1000).toLocaleString() : null;
  return (
    <div className="core-stocks">
      {error ? <div className="banner warn">{error}</div> : null}
      {view.error ? (
        <div className="msg warn">The ranking stopped: {view.error}</div>
      ) : null}
      <div className="core-bar">
        <button
          type="button"
          onClick={run}
          disabled={view.running || !view.universe.symbols.length}
        >
          {view.running
            ? `Reading ${view.progress.done} of ${view.progress.total}…`
            : "Rank the universe"}
        </button>
        <span className="sub">
          {view.treasury
            ? `10-year Treasury ${pct(view.treasury.yield, 2)} (${view.treasury.date})`
            : "10-year Treasury not read yet"}
          {when ? ` · ranked ${when}` : ""}
        </span>
      </div>
      <details open={!view.universe.symbols.length}>
        <summary>
          Universe ({view.universe.symbols.length} stocks to read
          {view.universe.total > view.universe.symbols.length
            ? `, ${view.universe.total - view.universe.symbols.length} left out by sector`
            : ""}
          )
        </summary>
        <p className="sub">
          Kept apart from your Watchlist, so a large list never slows the option
          chains. Tick the indexes to include (their members and sectors are
          read from Wikipedia once a week), and add any other stocks by hand.
        </p>
        <div className="universe-box">
          {Object.entries(view.universe.available).map(([key, label]) => (
            <label key={key} className="check">
              <input
                type="checkbox"
                checked={cur.indexes.includes(key)}
                onChange={(e) =>
                  setDraft({
                    ...cur,
                    indexes: e.target.checked
                      ? [...cur.indexes, key]
                      : cur.indexes.filter((k) => k !== key),
                  })
                }
              />{" "}
              {label}
              {cur.indexes.includes(key) &&
              !view.universe.loaded.includes(key) ? (
                <span className="sub">
                  {" "}
                  (list is read when you rank or save)
                </span>
              ) : null}
            </label>
          ))}
        </div>
        <div className="sub">
          Leave out these sectors (judged on other figures than the ones used
          here):
        </div>
        <div className="universe-box sectors">
          {SECTORS.map((sec) => (
            <label key={sec} className="check">
              <input
                type="checkbox"
                checked={cur.dropped.includes(sec)}
                onChange={(e) =>
                  setDraft({
                    ...cur,
                    dropped: e.target.checked
                      ? [...cur.dropped, sec]
                      : cur.dropped.filter((k) => k !== sec),
                  })
                }
              />{" "}
              {sec}
              {view.universe.dropped[sec] ? (
                <span className="sub"> ({view.universe.dropped[sec]})</span>
              ) : null}
            </label>
          ))}
        </div>
        <textarea
          rows={3}
          aria-label="Stocks added by hand"
          value={cur.text}
          onChange={(e) => setDraft({ ...cur, text: e.target.value })}
          placeholder="Other stocks to add: AAPL MSFT BRK-B …  (spaces, commas or lines)"
        />
        <button type="button" onClick={save} disabled={draft === null}>
          Save the universe
        </button>
        <span className="sub">
          {" "}
          A first read takes a moment per stock (SEC and Schwab); later runs use
          what is saved.
        </span>
      </details>
      {r ? (
        <>
          <div className="table-wrap">
            <table className="positions core-rank">
              <thead>
                <tr>
                  {th("rank", "#")}
                  {th("symbol", "Stock", undefined, true)}
                  {th("sector", "Sector", undefined, true)}
                  {th("score", "Score")}
                  {PILLARS.map(([k, name, w]) =>
                    th(`pillar:${k}`, name, `${name}: ${w} of the score`),
                  )}
                  {th(
                    "fcf",
                    "FCF yield",
                    "Free cash flow over market value, at today's price",
                  )}
                  {th(
                    "price",
                    "Price",
                    "Is the price low enough: free cash flow yield (through the cycle) at least the 10-year Treasury plus 1.5 points?",
                  )}
                  {th(
                    "verdict",
                    "Verdict",
                    "A candidate is among the best by score AND passes the price test. Great business at a dear price: wait.",
                  )}
                </tr>
              </thead>
              <tbody>
                {sortedRanked.map((x) => (
                  <tr key={x.symbol}>
                    <td>{x.rank}</td>
                    <td className="l" title={x.name ?? undefined}>
                      <a href={`#/trade/${encodeURIComponent(x.symbol)}`}>
                        {x.symbol}
                      </a>
                    </td>
                    <td
                      className="l"
                      title={`Ranked against ${x.ranked_against}`}
                    >
                      {x.sector ?? "–"}
                      {x.ranked_against === "all stocks" ? " *" : ""}
                    </td>
                    <td>
                      <b>{num(x.score, 1)}</b>
                    </td>
                    {PILLARS.map(([k]) => (
                      <td key={k}>{num(x.pillars[k], 0)}</td>
                    ))}
                    <td>
                      {x.metrics.fcf_yield == null
                        ? "–"
                        : pct(x.metrics.fcf_yield, 1)}
                    </td>
                    <td
                      className={
                        x.gate?.pass === true
                          ? "pos"
                          : x.gate?.pass === false
                            ? "neg"
                            : ""
                      }
                      title={
                        x.gate?.needed != null
                          ? `Needs ${pct(x.gate.needed, 1)}; has ${x.gate.fcf_yield == null ? "no figure" : pct(x.gate.fcf_yield, 1)}`
                          : undefined
                      }
                    >
                      {x.gate == null || x.gate.pass === null
                        ? "?"
                        : x.gate.pass
                          ? "Cheap enough"
                          : "Too dear"}
                    </td>
                    <td className={x.candidate ? "pos" : ""}>
                      {x.candidate
                        ? "Candidate"
                        : x.top_quality
                          ? "Wait for the price"
                          : "Not top quality"}
                    </td>
                  </tr>
                ))}
                {!r.ranked.length ? (
                  <tr>
                    <td colSpan={10} className="l dim-text">
                      Nothing ranked yet. See why below.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
          {r.ranked.some((x) => x.ranked_against === "all stocks") ? (
            <p className="sub">
              * A sector with fewer than five stocks that passed is ranked
              against all of them.
            </p>
          ) : null}
          <button
            type="button"
            className="link"
            onClick={() => setShowOut(!showOut)}
          >
            {showOut ? "Hide" : "Show"} the {r.excluded.length} left out, and
            why
          </button>
          {showOut ? (
            <div className="table-wrap">
              <table className="positions core-out">
                <tbody>
                  {r.excluded.map((x) => (
                    <tr key={x.symbol}>
                      <td className="l">{x.symbol}</td>
                      <td className="l">{x.sector ?? "–"}</td>
                      <td className="l">{x.reasons.join("; ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </>
      ) : (
        <p className="dim-text">List the stocks to consider, then rank them.</p>
      )}
    </div>
  );
}

const TABS = [
  ["today", "Today"],
  ["screen", "Full ranking and universe"],
] as const;

/** One titled block of the Today page. */
function Block({
  n,
  title,
  sub,
  children,
}: {
  n: number;
  title: string;
  sub: string;
  children: React.ReactNode;
}) {
  return (
    <section className="core-block">
      <h3 className="block-title">
        <span className="block-n">{n}</span> {title}
      </h3>
      <p className="sub">{sub}</p>
      {children}
    </section>
  );
}

/** The core stock lens: everything to act on is on Today; the ranking behind it is a tab. */
export default function CoreStocks() {
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("today");
  return (
    <div className="core-stocks">
      <h2>
        Core Stocks{" "}
        <a
          className="sub guide-link"
          href="/guide/buffett"
          target="_blank"
          rel="noreferrer"
        >
          How it works
        </a>
      </h2>
      <Dashboard />
      <div className="settings-tabs" role="tablist" aria-label="Core Stocks">
        {TABS.map(([key, label]) => (
          <button
            key={key}
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === "today" ? (
        <>
          <Block
            n={1}
            title="What to do now"
            sub="Buys, sells and trims the plan proposes today, each with its reason. You place every order."
          >
            <Proposals />
          </Block>
          <Block
            n={2}
            title="What you hold"
            sub="Each stock against its target size, and how the last ranking sees it."
          >
            <Holdings />
          </Block>
          <Block
            n={3}
            title="What could be bought"
            sub="Top-quality stocks, and which are cheap enough right now."
          >
            <Candidates onRank={() => setTab("screen")} />
          </Block>
        </>
      ) : null}
      {tab === "screen" ? <Screen /> : null}
    </div>
  );
}
