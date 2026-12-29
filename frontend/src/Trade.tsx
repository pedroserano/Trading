import {
  lazy,
  Suspense,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import Stars, { liquidityTitle } from "./Stars";
import { useMediaQuery } from "./useMediaQuery";

import { AccountContext, TicketContext } from "./context";
import { MAX_LEGS } from "./OrderTicket";
import { usePolling } from "./usePolling";
import { getJson, postJson } from "./api";
import {
  ivrTitle,
  money,
  num,
  pct,
  shortDate,
  signed,
  strike,
  tone,
} from "./format";
import PayoffChart from "./PayoffChart";
import type {
  Analysis,
  BuildLeg,
  Chain,
  ChainRow,
  Contract,
  Cover,
  Expiration,
  SideCover,
} from "./types";

// The chart library is large: load it only when the Trade screen opens.
const PriceChart = lazy(() => import("./PriceChart"));

type Side = "call" | "put";

function legFrom(
  c: Contract,
  row: ChainRow,
  side: Side,
  exp: string,
  qty: number,
): BuildLeg {
  return {
    symbol: c.symbol,
    put_call: side === "put" ? "P" : "C",
    strike: row.strike,
    expiration: exp,
    quantity: qty,
    price: c.mark ?? ((c.bid ?? 0) + (c.ask ?? 0)) / 2,
    iv: c.iv,
    delta: c.delta,
    theta: c.theta,
    vega: c.vega,
  };
}

function byDelta(
  rows: ChainRow[],
  side: Side,
  target: number,
): ChainRow | null {
  let best: ChainRow | null = null;
  for (const r of rows) {
    const d = r[side]?.delta;
    if (d === null || d === undefined) continue;
    if (
      !best ||
      Math.abs(Math.abs(d) - target) <
        Math.abs(Math.abs(best[side]!.delta!) - target)
    )
      best = r;
  }
  return best;
}

function wing(
  rows: ChainRow[],
  from: ChainRow,
  side: Side,
  width: number,
): ChainRow | null {
  // Further out of the money by about `width` dollars.
  const want = side === "put" ? from.strike - width : from.strike + width;
  const pool = rows.filter(
    (r) =>
      r[side] &&
      (side === "put" ? r.strike < from.strike : r.strike > from.strike),
  );
  if (!pool.length) return null;
  return pool.reduce((a, b) =>
    Math.abs(b.strike - want) < Math.abs(a.strike - want) ? b : a,
  );
}

function mid(c: Contract | null | undefined): number | null {
  if (!c) return null;
  if (c.mark !== null && c.mark !== undefined) return c.mark;
  if (
    c.bid === null ||
    c.bid === undefined ||
    c.ask === null ||
    c.ask === undefined
  )
    return null;
  return (c.bid + c.ask) / 2;
}

/** A ZEBRA (zero extrinsic back ratio, Liz and Jenny at tastylive): sells one option at the
 * money and buys two deeper in the money, at the strike where the two longs carry about the
 * short's extrinsic value, so the position moves like 100 shares with almost no time decay. */
function zebra(
  rows: ChainRow[],
  exp: string,
  side: Side,
  spot: number,
): BuildLeg[] | null {
  const priced = rows.filter((r) => mid(r[side]) !== null);
  if (!priced.length) return null;
  const atm = priced.reduce((a, b) =>
    Math.abs(b.strike - spot) < Math.abs(a.strike - spot) ? b : a,
  );
  const intrinsic = (k: number) =>
    Math.max(side === "call" ? spot - k : k - spot, 0);
  const extrinsic = (r: ChainRow) =>
    Math.max(mid(r[side])! - intrinsic(r.strike), 0);
  const deeper = priced.filter((r) =>
    side === "call" ? r.strike < atm.strike : r.strike > atm.strike,
  );
  if (!deeper.length) return null;
  const want = extrinsic(atm);
  const long = deeper.reduce((a, b) =>
    Math.abs(2 * extrinsic(b) - want) < Math.abs(2 * extrinsic(a) - want)
      ? b
      : a,
  );
  return [
    legFrom(long[side]!, long, side, exp, 2),
    legFrom(atm[side]!, atm, side, exp, -1),
  ];
}

interface Params {
  strangle: number;
  vertical: number;
  condor: number;
  width: number;
}

type Builder = {
  name: string;
  /** The trade's direction, shown as an arrow on its button. */
  dir: "bull" | "bear" | "neutral";
  title?: string;
  /** cover: shares-equivalent free for this builder's covered side (calls or puts). */
  build: (
    rows: ChainRow[],
    exp: string,
    p: Params,
    spot: number,
    cover: number,
  ) => BuildLeg[] | null;
};

const BUILDERS: Builder[] = [
  {
    name: "Strangle",
    dir: "neutral",
    build: (rows, exp, p) => {
      const sp = byDelta(rows, "put", p.strangle);
      const sc = byDelta(rows, "call", p.strangle);
      if (!sp || !sc) return null;
      return [
        legFrom(sp.put!, sp, "put", exp, -1),
        legFrom(sc.call!, sc, "call", exp, -1),
      ];
    },
  },
  {
    name: "Straddle",
    dir: "neutral",
    build: (rows, exp, _p, spot) => {
      const atm = rows.reduce((a, b) =>
        Math.abs(b.strike - spot) < Math.abs(a.strike - spot) ? b : a,
      );
      if (!atm.put || !atm.call) return null;
      return [
        legFrom(atm.put, atm, "put", exp, -1),
        legFrom(atm.call, atm, "call", exp, -1),
      ];
    },
  },
  {
    name: "Short put",
    dir: "bull",
    title: "Cash-secured when the account holds the strike's value in cash",
    build: (rows, exp, p) => {
      const sp = byDelta(rows, "put", p.vertical);
      return sp ? [legFrom(sp.put!, sp, "put", exp, -1)] : null;
    },
  },
  {
    name: "Covered call",
    dir: "bull",
    title:
      "Sells one call at the short delta for every 100 shares, or call ZEBRA expiring no sooner, this account holds",
    build: (rows, exp, p, _spot, cover) => {
      const n = Math.floor(cover / 100);
      const sc = byDelta(rows, "call", p.vertical);
      if (n < 1 || !sc) return null;
      return [legFrom(sc.call!, sc, "call", exp, -n)];
    },
  },
  {
    name: "Covered put",
    dir: "bear",
    title:
      "Sells one put at the short delta for every put ZEBRA (expiring no sooner), or 100 shares short, this account holds",
    build: (rows, exp, p, _spot, cover) => {
      const n = Math.floor(cover / 100);
      const sp = byDelta(rows, "put", p.vertical);
      if (n < 1 || !sp) return null;
      return [legFrom(sp.put!, sp, "put", exp, -n)];
    },
  },
  {
    name: "Put vertical",
    dir: "bull",
    build: (rows, exp, p) => {
      const sp = byDelta(rows, "put", p.vertical);
      const lp = sp && wing(rows, sp, "put", p.width);
      if (!sp || !lp) return null;
      return [
        legFrom(sp.put!, sp, "put", exp, -1),
        legFrom(lp.put!, lp, "put", exp, 1),
      ];
    },
  },
  {
    name: "Call vertical",
    dir: "bear",
    build: (rows, exp, p) => {
      const sc = byDelta(rows, "call", p.vertical);
      const lc = sc && wing(rows, sc, "call", p.width);
      if (!sc || !lc) return null;
      return [
        legFrom(sc.call!, sc, "call", exp, -1),
        legFrom(lc.call!, lc, "call", exp, 1),
      ];
    },
  },
  {
    name: "Iron condor",
    dir: "neutral",
    build: (rows, exp, p) => {
      const sp = byDelta(rows, "put", p.condor);
      const sc = byDelta(rows, "call", p.condor);
      const lp = sp && wing(rows, sp, "put", p.width);
      const lc = sc && wing(rows, sc, "call", p.width);
      if (!sp || !sc || !lp || !lc) return null;
      return [
        legFrom(lp.put!, lp, "put", exp, 1),
        legFrom(sp.put!, sp, "put", exp, -1),
        legFrom(sc.call!, sc, "call", exp, -1),
        legFrom(lc.call!, lc, "call", exp, 1),
      ];
    },
  },
  {
    name: "Put ratio 1×2",
    dir: "bull",
    title:
      "Buys one put at the short delta and sells two at the strangle delta (a front ratio)",
    build: (rows, exp, p) => {
      const lp = byDelta(rows, "put", p.vertical);
      const sp = byDelta(rows, "put", p.strangle);
      if (!lp || !sp || sp.strike >= lp.strike) return null;
      return [
        legFrom(lp.put!, lp, "put", exp, 1),
        legFrom(sp.put!, sp, "put", exp, -2),
      ];
    },
  },
  {
    name: "Call ratio 1×2",
    dir: "bear",
    title:
      "Buys one call at the short delta and sells two at the strangle delta (a front ratio)",
    build: (rows, exp, p) => {
      const lc = byDelta(rows, "call", p.vertical);
      const sc = byDelta(rows, "call", p.strangle);
      if (!lc || !sc || sc.strike <= lc.strike) return null;
      return [
        legFrom(lc.call!, lc, "call", exp, 1),
        legFrom(sc.call!, sc, "call", exp, -2),
      ];
    },
  },
  {
    name: "LEAPS call",
    dir: "bull",
    title:
      "Stock replacement: buys one deep in-the-money call at about 0.80 delta. Pick an expiration 12 to 24 months out. Pays a debit, risks only that debit",
    build: (rows, exp) => {
      const lc = byDelta(rows, "call", 0.8);
      return lc ? [legFrom(lc.call!, lc, "call", exp, 1)] : null;
    },
  },
  {
    name: "LEAPS put",
    dir: "bear",
    title:
      "Short replacement: buys one deep in-the-money put at about 0.80 delta. Pick an expiration 12 to 24 months out. Pays a debit, risks only that debit",
    build: (rows, exp) => {
      const lp = byDelta(rows, "put", 0.8);
      return lp ? [legFrom(lp.put!, lp, "put", exp, 1)] : null;
    },
  },
  {
    name: "Bob on Fire",
    dir: "bull",
    title:
      "Long-term bullish (tastylive, from a viewer called Bob): buys an at-the-money LEAPS call, sells a higher call costing about half as much, and sells two out-of-the-money puts to pay for the spread, so the trade is opened for a credit. Pick an expiration about 290 days out. Risk is below the put strike, where you would take 200 shares; the puts tie up cash or margin. Not a recommendation",
    build: (rows, exp, _p, spot) => {
      const px = mid;
      const lc = rows.reduce((a, b) =>
        Math.abs(b.strike - spot) < Math.abs(a.strike - spot) ? b : a,
      );
      const lcPx = lc && px(lc.call);
      if (!lc || !lcPx) return null;
      // The short call: the higher strike whose price is nearest half the long call's.
      let sc: ChainRow | null = null;
      for (const r of rows) {
        const m = px(r.call);
        if (r.strike <= lc.strike || !m) continue;
        if (!sc || Math.abs(m - lcPx / 2) < Math.abs(px(sc.call)! - lcPx / 2))
          sc = r;
      }
      if (!sc) return null;
      const debit = lcPx - px(sc.call)!;
      // Two short puts below the price: the highest strike whose credit covers the debit.
      // Bob's rule is to collect a credit, so none that does means no trade.
      const puts = rows.filter((r) => r.strike < spot && px(r.put));
      const covers = puts.filter((r) => 2 * px(r.put)! >= debit);
      const sp = covers.length
        ? covers.reduce((a, b) => (b.strike > a.strike ? b : a))
        : null;
      if (!sp) return null;
      return [
        legFrom(lc.call!, lc, "call", exp, 1),
        legFrom(sc.call!, sc, "call", exp, -1),
        legFrom(sp.put!, sp, "put", exp, -2),
      ];
    },
  },
  {
    name: "Call ZEBRA",
    dir: "bull",
    title:
      "Stock replacement (Liz and Jenny, tastylive): sells one call at the money and buys two in the money, where the two carry about the short's extrinsic value. Moves like 100 shares, for the debit",
    build: (rows, exp, _p, spot) => zebra(rows, exp, "call", spot),
  },
  {
    name: "Put ZEBRA",
    dir: "bear",
    title:
      "The bearish ZEBRA: sells one put at the money and buys two in the money. Moves like 100 shares short, for the debit",
    build: (rows, exp, _p, spot) => zebra(rows, exp, "put", spot),
  },
  {
    name: "Jade lizard",
    dir: "bull",
    build: (rows, exp, p) => {
      const sp = byDelta(rows, "put", p.vertical);
      const sc = byDelta(rows, "call", p.condor);
      const lc = sc && wing(rows, sc, "call", p.width);
      if (!sp || !sc || !lc) return null;
      return [
        legFrom(sp.put!, sp, "put", exp, -1),
        legFrom(sc.call!, sc, "call", exp, -1),
        legFrom(lc.call!, lc, "call", exp, 1),
      ];
    },
  },
  {
    name: "Reverse jade lizard",
    dir: "bear",
    title:
      "Sells a call and a put spread below it: no downside risk when the credit covers the put spread's width",
    build: (rows, exp, p) => {
      const sc = byDelta(rows, "call", p.vertical);
      const sp = byDelta(rows, "put", p.condor);
      const lp = sp && wing(rows, sp, "put", p.width);
      if (!sc || !sp || !lp) return null;
      return [
        legFrom(lp.put!, lp, "put", exp, 1),
        legFrom(sp.put!, sp, "put", exp, -1),
        legFrom(sc.call!, sc, "call", exp, -1),
      ];
    },
  },
  {
    name: "Big lizard",
    dir: "bull",
    title: "A short straddle with a long call above it: no upside risk",
    build: (rows, exp, p, spot) => {
      const atm = rows.reduce((a, b) =>
        Math.abs(b.strike - spot) < Math.abs(a.strike - spot) ? b : a,
      );
      const lc = wing(rows, atm, "call", p.width);
      if (!atm.put || !atm.call || !lc) return null;
      return [
        legFrom(atm.put, atm, "put", exp, -1),
        legFrom(atm.call, atm, "call", exp, -1),
        legFrom(lc.call!, lc, "call", exp, 1),
      ];
    },
  },
  {
    name: "Reverse big lizard",
    dir: "bear",
    title: "A short straddle with a long put below it: no downside risk",
    build: (rows, exp, p, spot) => {
      const atm = rows.reduce((a, b) =>
        Math.abs(b.strike - spot) < Math.abs(a.strike - spot) ? b : a,
      );
      const lp = wing(rows, atm, "put", p.width);
      if (!atm.put || !atm.call || !lp) return null;
      return [
        legFrom(lp.put!, lp, "put", exp, 1),
        legFrom(atm.put, atm, "put", exp, -1),
        legFrom(atm.call, atm, "call", exp, -1),
      ];
    },
  },
  {
    name: "Iron butterfly",
    dir: "neutral",
    title:
      "A short straddle with a long put and call a width away on each side",
    build: (rows, exp, p, spot) => {
      const atm = rows.reduce((a, b) =>
        Math.abs(b.strike - spot) < Math.abs(a.strike - spot) ? b : a,
      );
      const lp = wing(rows, atm, "put", p.width);
      const lc = wing(rows, atm, "call", p.width);
      if (!atm.put || !atm.call || !lp || !lc) return null;
      return [
        legFrom(lp.put!, lp, "put", exp, 1),
        legFrom(atm.put, atm, "put", exp, -1),
        legFrom(atm.call, atm, "call", exp, -1),
        legFrom(lc.call!, lc, "call", exp, 1),
      ];
    },
  },
];

const DIR_ARROW = { bull: "↑", bear: "↓", neutral: "↔" } as const;
const DIR_LABEL = {
  bull: "Bullish",
  bear: "Bearish",
  neutral: "Neutral",
} as const;

const NO_COVER: Cover = {
  C: { shares: 0, zebras: [] },
  P: { shares: 0, zebras: [] },
};

/** Shares-equivalent cover for an option expiring on exp: free shares, then ZEBRAs that
 * expire no sooner. */
function coverFor(
  cover: SideCover,
  exp: string,
): { total: number; zebra: number } {
  const zebra = cover.zebras
    .filter((z) => z.expiration >= exp)
    .reduce((a, z) => a + z.shares, 0);
  return { total: cover.shares + zebra, zebra };
}

export default function Trade({
  symbol,
  cover = NO_COVER,
}: {
  symbol: string;
  cover?: Cover;
}) {
  const [input, setInput] = useState(symbol);
  const [exps, setExps] = useState<Expiration[]>([]);
  const [exp, setExp] = useState<string | null>(null);
  const [chain, setChain] = useState<Chain | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [legs, setLegs] = useState<BuildLeg[]>([]);
  // Shares already held that a covered call (positive) or covered put (negative, short
  // shares) is written against: in the payoff, not the order.
  const [covered, setCovered] = useState(0);
  const [tradeLots, setTradeLots] = useState(1);
  // Whether that cover is a ZEBRA (counted as shares in the payoff).
  const [coveredByZebra, setCoveredByZebra] = useState(false);
  const coveredNow = legs.length ? covered : 0;
  useEffect(() => {
    if (!legs.length) setCovered(0);
  }, [legs.length]);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [anaError, setAnaError] = useState<string | null>(null);
  const [params, setParams] = useState<Params>({
    strangle: 0.16,
    vertical: 0.3,
    condor: 0.2,
    width: 5,
  });
  // Phones hide the OI columns (styles.css).
  const phone = useMediaQuery("(max-width: 700px)");
  const scroller = useRef<HTMLDivElement>(null);
  const openTicket = useContext(TicketContext);
  const account = useContext(AccountContext);
  const centred = useRef<string | null>(null);

  useEffect(() => setInput(symbol), [symbol]);

  // Expirations for the symbol.
  useEffect(() => {
    let stop = false;
    setExps([]);
    setExp(null);
    setChain(null);
    setLegs([]);
    setAnalysis(null);
    setError(null);
    getJson<{ expirations: Expiration[]; default: string }>(
      `/api/trade/${encodeURIComponent(symbol)}/expirations`,
    )
      .then((r) => {
        if (stop) return;
        setExps(r.expirations);
        setExp(r.default);
      })
      .catch((e) => !stop && setError((e as Error).message));
    return () => {
      stop = true;
    };
  }, [symbol]);

  // Chain for the chosen expiration, refreshed every 10 seconds while the screen is visible.
  const loadChain = useCallback(
    async (current: () => boolean) => {
      if (!exp) return;
      try {
        const c = await getJson<Chain>(
          `/api/trade/${encodeURIComponent(symbol)}/chain?expiration=${exp}`,
        );
        if (!current()) return;
        setChain(c);
        setError(null);
        // Reprice legs from this expiration at the new mids.
        const bySym = new Map<string, Contract>();
        for (const r of c.rows)
          for (const k of [r.call, r.put]) if (k) bySym.set(k.symbol, k);
        setLegs((prev) =>
          prev.map((l) => {
            const k = bySym.get(l.symbol);
            return k && k.mark !== null
              ? {
                  ...l,
                  price: k.mark,
                  iv: k.iv,
                  delta: k.delta,
                  theta: k.theta,
                  vega: k.vega,
                }
              : l;
          }),
        );
      } catch (e) {
        if (current()) setError((e as Error).message);
      }
    },
    [symbol, exp],
  );
  usePolling(loadChain, 10000);

  // Keep the at-the-money strike in view when a new chain arrives.
  useEffect(() => {
    if (!chain || !scroller.current) return;
    const key = `${chain.symbol}:${chain.expiration}`;
    if (centred.current === key) return;
    centred.current = key;
    const el = scroller.current.querySelector<HTMLElement>("tr.atm");
    if (el)
      scroller.current.scrollTop =
        el.offsetTop - scroller.current.clientHeight / 2;
  }, [chain]);

  // Analysis, debounced.
  useEffect(() => {
    if (!legs.length || !chain?.underlying_price) {
      setAnalysis(null);
      return;
    }
    const t = window.setTimeout(async () => {
      try {
        const body = {
          symbol,
          spot: chain.underlying_price,
          vol: chain.atm_iv,
          legs: legs.map(({ symbol: _s, ...l }) => l),
          held_shares: Math.max(coveredNow, 0),
          held_short_shares: Math.max(-coveredNow, 0),
          account,
        };
        let a = await postJson<Analysis>("/api/analyze", body);
        if (coveredNow) {
          // The order is only the calls; the payoff is the covered position, shares at today's
          // price. Cost, buying power and the portfolio after stay the order's own.
          const held = await postJson<Analysis>("/api/analyze", {
            ...body,
            legs: [
              ...body.legs,
              {
                put_call: null,
                strike: null,
                expiration: null,
                quantity: coveredNow,
                price: chain.underlying_price,
              },
            ],
          });
          a = {
            ...a,
            curve: held.curve,
            max_profit: held.max_profit,
            max_loss: held.max_loss,
            unlimited_profit: held.unlimited_profit,
            unlimited_loss: held.unlimited_loss,
            breakevens: held.breakevens,
            pop: held.pop,
          };
        }
        setAnalysis(a);
        setAnaError(null);
      } catch (e) {
        setAnaError((e as Error).message);
      }
    }, 250);
    return () => window.clearTimeout(t);
  }, [legs, coveredNow, chain?.underlying_price, chain?.atm_iv, symbol]);

  // Tapping a price selects that contract; tapping it again deselects it. Tapping the other
  // side of a selected contract switches it between buy and sell. Quantity is set in the leg list.
  const toggleLeg = useCallback((leg: BuildLeg) => {
    setLegs((prev) => {
      const i = prev.findIndex((l) => l.symbol === leg.symbol);
      if (i < 0) {
        if (prev.length >= MAX_LEGS) {
          setAnaError(
            `An order can have at most ${MAX_LEGS} legs (Schwab's limit).`,
          );
          return prev;
        }
        return [...prev, leg];
      }
      const cur = prev[i];
      if (Math.sign(cur.quantity) === Math.sign(leg.quantity))
        return prev.filter((_, j) => j !== i);
      return prev.map((l, j) =>
        j === i ? { ...l, quantity: -l.quantity } : l,
      );
    });
  }, []);

  const spot = chain?.underlying_price ?? null;
  const atmStrike = useMemo(() => {
    if (!chain || spot === null || !chain.rows.length) return null;
    return chain.rows.reduce((a, b) =>
      Math.abs(b.strike - spot) < Math.abs(a.strike - spot) ? b : a,
    ).strike;
  }, [chain, spot]);
  const inBuild = new Map(legs.map((l) => [l.symbol, l.quantity]));

  const buildTrade = (b: Builder) => {
    if (!chain || !exp || spot === null) return;
    const pc = b.name === "Covered put" ? "P" : "C";
    const isCovered = b.name === "Covered call" || b.name === "Covered put";
    const free = coverFor(cover[pc], exp);
    const built = b.build(chain.rows, exp, params, spot, free.total);
    if (built) {
      // Lots multiply every leg; a covered trade is sized by the shares held, not by lots.
      const sized = isCovered
        ? built
        : built.map((l) => ({ ...l, quantity: l.quantity * tradeLots }));
      setLegs(sized);
      const n = isCovered ? Math.abs(built[0].quantity) * 100 : 0;
      setCovered(pc === "P" ? -n : n);
      setCoveredByZebra(n > cover[pc].shares);
      setAnaError(null);
    } else if (isCovered) {
      setAnaError(
        pc === "C"
          ? `A covered call needs 100 shares of ${symbol}, or a call ZEBRA expiring on or after this date, per contract; free now: ${free.total}.`
          : `A covered put needs a put ZEBRA on ${symbol} expiring on or after this date (or 100 shares short) per contract; free now: ${free.total}.`,
      );
    } else
      setAnaError(
        `Not enough strikes in this chain for a ${b.name.toLowerCase()}.`,
      );
  };

  const go = (e: React.FormEvent) => {
    e.preventDefault();
    const s = input.trim().toUpperCase();
    if (s) window.location.hash = `#/trade/${encodeURIComponent(s)}`;
  };

  const cell = (
    c: Contract | null,
    row: ChainRow,
    side: Side,
    kind: "bid" | "ask",
  ) => {
    if (!c || c[kind] === null) return <td className="q">–</td>;
    const qty = kind === "bid" ? -1 : 1;
    const held = inBuild.get(c.symbol);
    const selected = held !== undefined && Math.sign(held) === qty;
    return (
      <td className={`q click ${kind}`}>
        <button
          type="button"
          aria-pressed={selected}
          className={selected ? "selected" : ""}
          title={
            selected
              ? `Remove the ${strike(row.strike)} ${side}`
              : `${kind === "bid" ? "Sell" : "Buy"} the ${strike(row.strike)} ${side}`
          }
          onClick={() => exp && toggleLeg(legFrom(c, row, side, exp, qty))}
        >
          {num(c[kind], 2)}
        </button>
      </td>
    );
  };

  return (
    <div className="trade">
      <div className="trade-head">
        <form onSubmit={go} className="sym-form">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            aria-label="Symbol"
            spellCheck={false}
            autoCapitalize="characters"
          />
          <button type="submit">Go</button>
        </form>
        <div className="trade-stats">
          <span className="big">{num(spot, 2)}</span>
          <span
            className={`chg big ${tone(chain?.change ?? chain?.change_pct)}`}
            title="Today's move from the last close, in points and percent"
          >
            {chain?.change != null ? signed(chain.change, 2) : "–"}
            {chain?.change_pct != null
              ? ` (${signed(chain.change_pct, 2)}%)`
              : ""}
          </span>
          <span>
            IV {num(chain?.atm_iv ?? null, 1)}
            <span className="sub"> at {exp ? shortDate(exp) : "–"}</span>
          </span>
          <span title={ivrTitle(chain?.ivr)}>
            IVR{" "}
            {chain?.ivr && chain.ivr.rank !== null
              ? Math.round(chain.ivr.rank)
              : "–"}
          </span>
          <span title="Put skew: the 25-delta put's implied volatility less the 25-delta call's, in volatility points. High means puts are dear relative to calls.">
            Skew {chain?.skew != null ? signed(chain.skew, 1) : "–"}
          </span>
          <span className="liq">
            Liquidity{" "}
            <Stars
              n={chain?.liquidity?.stars ?? null}
              title={liquidityTitle(chain?.liquidity, exp)}
            />
          </span>
          <span>
            Exp. move ±{num(chain?.expected_move ?? null, 2)}
            {chain?.expected_move && spot ? (
              <span className="sub"> {pct(chain.expected_move / spot, 1)}</span>
            ) : null}
          </span>
        </div>
      </div>
      {error ? <div className="banner warn">{error}</div> : null}
      <Suspense
        fallback={
          <div className="price-chart chart-loading">Loading chart…</div>
        }
      >
        <PriceChart
          symbol={symbol}
          spot={spot}
          expiration={exp}
          expectedMove={chain?.expected_move ?? null}
        />
      </Suspense>
      <div className="exps" role="tablist" aria-label="Expiration">
        {exps.map((e) => (
          <button
            key={e.date}
            role="tab"
            aria-selected={e.date === exp}
            className={e.monthly ? "monthly" : ""}
            onClick={() => setExp(e.date)}
            title={e.monthly ? "Monthly" : "Weekly"}
          >
            {shortDate(e.date)}
            <span className="sub"> {e.dte}d</span>
          </button>
        ))}
      </div>

      <div className="trade-grid">
        <div className="chain-wrap" ref={scroller}>
          <table className="chain">
            <thead>
              <tr>
                <th colSpan={phone ? 3 : 4} className="side">
                  Calls
                </th>
                <th />
                <th colSpan={phone ? 3 : 4} className="side">
                  Puts
                </th>
              </tr>
              <tr>
                <th>OI</th>
                <th>Δ</th>
                <th>Bid</th>
                <th>Ask</th>
                <th className="k">Strike</th>
                <th>Bid</th>
                <th>Ask</th>
                <th>Δ</th>
                <th>OI</th>
              </tr>
            </thead>
            <tbody>
              {(chain?.rows ?? []).map((r) => {
                const callItm = spot !== null && r.strike < spot;
                const putItm = spot !== null && r.strike > spot;
                const held = [r.call?.symbol, r.put?.symbol].some(
                  (s) => s && inBuild.has(s),
                );
                return (
                  <tr
                    key={r.strike}
                    className={`${r.strike === atmStrike ? "atm" : ""} ${held ? "inbuild" : ""}`}
                  >
                    <td className={callItm ? "itm" : ""}>
                      {r.call?.oi?.toLocaleString("en-US") ?? "–"}
                    </td>
                    <td className={callItm ? "itm" : ""}>
                      {num(r.call?.delta ?? null, 2)}
                    </td>
                    {cell(r.call, r, "call", "bid")}
                    {cell(r.call, r, "call", "ask")}
                    <td className="k">
                      {strike(r.strike)}
                      {r.call && inBuild.has(r.call.symbol) ? (
                        <span className="tag">
                          C{signed(inBuild.get(r.call.symbol)!)}
                        </span>
                      ) : null}
                      {r.put && inBuild.has(r.put.symbol) ? (
                        <span className="tag">
                          P{signed(inBuild.get(r.put.symbol)!)}
                        </span>
                      ) : null}
                    </td>
                    {cell(r.put, r, "put", "bid")}
                    {cell(r.put, r, "put", "ask")}
                    <td className={putItm ? "itm" : ""}>
                      {num(r.put?.delta ?? null, 2)}
                    </td>
                    <td className={putItm ? "itm" : ""}>
                      {r.put?.oi?.toLocaleString("en-US") ?? "–"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!chain && !error ? (
            <div className="empty">Loading chain…</div>
          ) : null}
        </div>

        <div className="builder">
          <div className="quick">
            <label className="lots">
              Lots
              <input
                type="number"
                min={1}
                max={999}
                value={tradeLots}
                aria-label="Lots to build"
                onChange={(e) =>
                  setTradeLots(
                    Math.max(
                      1,
                      Math.min(999, Math.round(Number(e.target.value)) || 1),
                    ),
                  )
                }
              />
            </label>
            <select
              aria-label="Build a trade"
              value=""
              disabled={!chain || !exp || spot === null}
              onChange={(e) => {
                const b = BUILDERS.find((x) => x.name === e.target.value);
                if (b) buildTrade(b);
              }}
            >
              <option value="">Build a trade…</option>
              {(["neutral", "bull", "bear"] as const).map((d) => (
                <optgroup key={d} label={`${DIR_LABEL[d]} ${DIR_ARROW[d]}`}>
                  {BUILDERS.filter((b) => b.dir === d).map((b) => (
                    <option key={b.name} value={b.name} title={b.title}>
                      {b.name}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </div>
          <div className="params">
            <label>
              Strangle Δ
              <input
                type="number"
                step="0.01"
                min="0.05"
                max="0.5"
                value={params.strangle}
                onChange={(e) =>
                  setParams({ ...params, strangle: Number(e.target.value) })
                }
              />
            </label>
            <label>
              Short Δ
              <input
                type="number"
                step="0.01"
                min="0.05"
                max="0.5"
                value={params.vertical}
                onChange={(e) =>
                  setParams({ ...params, vertical: Number(e.target.value) })
                }
              />
            </label>
            <label>
              Condor Δ
              <input
                type="number"
                step="0.01"
                min="0.05"
                max="0.5"
                value={params.condor}
                onChange={(e) =>
                  setParams({ ...params, condor: Number(e.target.value) })
                }
              />
            </label>
            <label>
              Width $
              <input
                type="number"
                step="1"
                min="0.5"
                value={params.width}
                onChange={(e) =>
                  setParams({ ...params, width: Number(e.target.value) })
                }
              />
            </label>
          </div>

          {legs.length ? (
            <table className="legs">
              <tbody>
                {legs.map((l, i) => (
                  <tr key={l.symbol}>
                    <td className="qty">
                      <button
                        type="button"
                        aria-label="Decrease"
                        onClick={() =>
                          setLegs(
                            legs
                              .map((x, j) =>
                                j === i
                                  ? { ...x, quantity: x.quantity - 1 }
                                  : x,
                              )
                              .filter((x) => x.quantity !== 0),
                          )
                        }
                      >
                        −
                      </button>
                      <span className={tone(l.quantity)}>
                        {signed(l.quantity)}
                      </span>
                      <button
                        type="button"
                        aria-label="Increase"
                        onClick={() =>
                          setLegs(
                            legs
                              .map((x, j) =>
                                j === i
                                  ? { ...x, quantity: x.quantity + 1 }
                                  : x,
                              )
                              .filter((x) => x.quantity !== 0),
                          )
                        }
                      >
                        +
                      </button>
                    </td>
                    <td className="l">
                      {shortDate(l.expiration)} {strike(l.strike)}{" "}
                      {l.put_call === "P" ? "Put" : "Call"}
                    </td>
                    <td>{num(l.price, 2)}</td>
                    <td className="sub">Δ {num(l.delta, 2)}</td>
                    <td>
                      <button
                        type="button"
                        className="x"
                        aria-label="Remove leg"
                        onClick={() => setLegs(legs.filter((_, j) => j !== i))}
                      >
                        ×
                      </button>
                    </td>
                  </tr>
                ))}
                {coveredNow ? (
                  <tr>
                    <td className="qty">
                      <span className={tone(coveredNow)}>
                        {signed(coveredNow)}
                      </span>
                    </td>
                    <td className="l" colSpan={4}>
                      {coveredByZebra
                        ? `${coveredNow > 0 ? "call" : "put"} ZEBRA, counted as ${coveredNow > 0 ? "" : "short "}shares`
                        : coveredNow > 0
                          ? "shares held"
                          : "shares short"}{" "}
                      <span className="sub">
                        (in the payoff, not in the order)
                      </span>
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          ) : (
            <p className="hint">
              Pick a strategy above, or tap a bid to sell and an ask to buy; tap
              again to remove. Set quantities here. Legs are priced at mid.
            </p>
          )}
          {legs.length ? (
            <button
              type="button"
              className="link clear"
              onClick={() => setLegs([])}
            >
              Clear
            </button>
          ) : null}
          {anaError ? <div className="banner warn">{anaError}</div> : null}
          {legs.length ? (
            <button
              type="button"
              className="primary review"
              onClick={() =>
                openTicket({
                  title: `Open ${symbol} trade`,
                  account,
                  intent: "open",
                  underlying: symbol,
                  tradeId: null,
                  legs: legs.map((l) => ({
                    symbol: l.symbol,
                    quantity: l.quantity,
                    effect: "open" as const,
                  })),
                })
              }
            >
              Review order
            </button>
          ) : null}
          {analysis && spot !== null ? (
            <Summary a={analysis} spot={spot} />
          ) : null}
        </div>
      </div>
    </div>
  );
}

function Summary({ a, spot }: { a: Analysis; spot: number }) {
  const after = a.portfolio_after;
  const over =
    after.bp_used_pct !== null &&
    after.bp_ceiling_pct !== null &&
    after.bp_used_pct > after.bp_ceiling_pct;
  const rob =
    a.max_profit !== null && a.bp_estimate > 0
      ? a.max_profit / a.bp_estimate
      : null;
  return (
    <>
      <div className="summary">
        <div>
          <span className="lbl">{a.credit ? "Credit" : "Debit"}</span>
          <span className="val">
            {a.price_per_unit !== null
              ? num(a.price_per_unit, 2)
              : money(Math.abs(a.net))}
            <span className="sub"> {money(Math.abs(a.net))} total</span>
          </span>
        </div>
        <div>
          <span className="lbl">Max profit</span>
          <span className="val pos">
            {a.unlimited_profit ? "Unlimited" : money(a.max_profit)}
          </span>
        </div>
        <div>
          <span className="lbl">Max loss</span>
          <span className="val neg">
            {a.unlimited_loss ? "Unlimited" : money(a.max_loss)}
          </span>
        </div>
        <div>
          <span className="lbl">Breakevens</span>
          <span className="val">
            {a.breakevens.length
              ? a.breakevens.map((b) => num(b, 2)).join(" / ")
              : "–"}
          </span>
        </div>
        <div>
          <span
            className="lbl"
            title="Probability of any profit at the first expiration, from at-the-money IV"
          >
            POP
          </span>
          <span className="val">{pct(a.pop)}</span>
        </div>
        <div>
          <span
            className="lbl"
            title={
              a.bp_exact
                ? "Defined risk: the max loss"
                : "Reg T estimate; Schwab's preview in phase 3 is authoritative"
            }
          >
            BP effect{a.bp_exact ? "" : " ≈"}
          </span>
          <span className="val">
            {money(a.bp_estimate)}
            {rob !== null ? (
              <span className="sub"> {pct(rob, 1)} on BP</span>
            ) : null}
          </span>
        </div>
        <div>
          <span className="lbl">Δ / Θ / Vega</span>
          <span className="val">
            <span className={tone(a.delta)}>{signed(a.delta, 0)}</span>
            {" / "}
            <span className={tone(a.theta)}>{signed(a.theta, 0)}</span>
            {" / "}
            {signed(a.vega, 0)}
          </span>
        </div>
        <div>
          <span className="lbl" title="Portfolio after this trade">
            Portfolio after
          </span>
          <span className="val">
            β-Δ {signed(after.delta_bw, 0)} · Θ {signed(after.theta, 0)} ·{" "}
            <span className={over ? "warn-text" : ""}>
              BP {pct(after.bp_used_pct)}
            </span>
            {after.bp_ceiling_pct !== null ? (
              <span className="sub"> / {pct(after.bp_ceiling_pct)}</span>
            ) : null}
          </span>
        </div>
      </div>
      <PayoffChart a={a} spot={spot} />
    </>
  );
}
