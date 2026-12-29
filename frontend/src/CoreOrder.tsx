import { useContext, useState } from "react";
import { postJson } from "./api";
import { AccountContext } from "./context";
import { money } from "./format";

interface Preview {
  errors: string[];
  warnings: string[];
  live_blocks: string[];
  limit_net: number | null;
  prices: { natural: number | null; mid: number | null };
  schwab_preview: { ok: boolean; error?: string } | null;
}

/** Review and place one Core share order: the same preview, guards and live gates as the ticket. */
export function CoreOrder({
  symbol,
  shares,
  sell,
  put,
  call,
  box,
}: {
  symbol: string;
  shares: number;
  sell: boolean;
  put?: boolean;
  call?: boolean;
  /** A short box's four legs (symbol, signed quantity per box), placed for a credit. */
  box?: { symbol: string; quantity: number }[];
}) {
  const account = useContext(AccountContext);
  const [open, setOpen] = useState(false);
  const [pv, setPv] = useState<Preview | null>(null);
  const [limit, setLimit] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  // A put is sold to open (a credit, "would own" so automanage never uses margin for it);
  // shares are bought to open (a debit) or sold to close (a credit).
  const body = (price: string) =>
    box
      ? {
          account,
          intent: "open",
          legs: box.map((x) => ({
            symbol: x.symbol,
            quantity: x.quantity * shares,
            effect: "open",
          })),
          limit_net: price === "" ? null : Number(price),
          duration: "DAY",
          box: true,
        }
      : {
          account,
          intent: sell && !put ? "close" : "open",
          legs: [
            {
              symbol,
              quantity: sell || put ? -shares : shares,
              effect: sell && !put ? "close" : "open",
            },
          ],
          limit_net:
            price === "" ? null : (sell || put ? 1 : -1) * Number(price),
          duration: "DAY",
          core: !put && !call,
          ...(put ? { view: "would_own" } : {}),
        };
  const review = async (price: string) => {
    setErr(null);
    setMsg(null);
    try {
      const v = await postJson<Preview>("/api/orders/preview", body(price));
      setPv(v);
      setLimit(v.limit_net == null ? "" : String(Math.abs(v.limit_net)));
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  if (account === "sim" && !box)
    return <span className="sub">the simulated account holds no stock</span>;
  if (!open)
    return (
      <button
        type="button"
        onClick={() => {
          setOpen(true);
          void review("");
        }}
      >
        Review order…
      </button>
    );
  const blocked = !pv || pv.errors.length > 0 || pv.live_blocks.length > 0;
  return (
    <div className="core-order">
      <div>
        {box ? "Sell" : sell || put ? "Sell" : "Buy"} {shares}{" "}
        {put || box ? "box(es) on " : ""}
        {symbol} at a limit of{" "}
        <input
          aria-label="Limit price per share"
          type="number"
          step="0.01"
          value={limit}
          onChange={(e) => setLimit(e.target.value)}
          style={{ width: "6em" }}
        />{" "}
        <button type="button" onClick={() => void review(limit)}>
          Update preview
        </button>
        {pv?.prices.natural != null ? (
          <span className="sub">
            {" "}
            market {money(Math.abs(pv.prices.natural))} (natural)
          </span>
        ) : null}
      </div>
      {err ? <div className="msg warn">{err}</div> : null}
      {pv?.errors.map((x) => (
        <div key={x} className="msg warn">
          {x}
        </div>
      ))}
      {pv?.live_blocks.map((x) => (
        <div key={x} className="msg warn">
          {x}
        </div>
      ))}
      {pv?.warnings.map((x) => (
        <div key={x} className="msg">
          {x}
        </div>
      ))}
      {pv?.schwab_preview ? (
        <div className={`msg ${pv.schwab_preview.ok ? "ok" : "warn"}`}>
          {pv.schwab_preview.ok
            ? "Schwab's preview accepts it."
            : `Schwab's preview: ${pv.schwab_preview.error ?? "see warnings"}`}
        </div>
      ) : null}
      {msg ? <div className="msg ok">{msg}</div> : null}
      <button
        type="button"
        disabled={blocked || limit === ""}
        onClick={async () => {
          setErr(null);
          try {
            const o = await postJson<{ id: string | number }>(
              "/api/orders",
              body(limit),
            );
            setMsg(`Placed as order #${o.id}.`);
            setPv(null);
          } catch (e) {
            setErr((e as Error).message);
          }
        }}
      >
        Place order
      </button>{" "}
      <button type="button" onClick={() => setOpen(false)}>
        Close
      </button>
    </div>
  );
}
