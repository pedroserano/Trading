import { useContext } from "react";
import { AccountContext, TicketContext } from "./context";

/** One Core order, reviewed and placed on the same ticket as every other order in the app: shares
 * to buy or sell, a cash-secured put, a LEAPS call, or a short box's four legs. */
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
  const openTicket = useContext(TicketContext);
  if (account === "sim" && !box)
    return <span className="sub">the simulated account holds no stock</span>;
  const open = () => {
    if (box)
      return openTicket({
        title: `Sell ${shares} box${shares === 1 ? "" : "es"} on ${symbol}`,
        account,
        intent: "open",
        underlying: symbol,
        tradeId: null,
        legs: box.map((x) => ({
          symbol: x.symbol,
          quantity: x.quantity * shares,
          effect: "open" as const,
        })),
        box: true,
      });
    const closing = sell && !put;
    openTicket({
      title: put
        ? `Sell ${shares} ${symbol} put${shares === 1 ? "" : "s"} (cash-secured)`
        : call
          ? `Buy ${shares} ${symbol} LEAPS call${shares === 1 ? "" : "s"}`
          : `${sell ? "Sell" : "Buy"} ${shares} ${symbol}`,
      account,
      intent: closing ? "close" : "open",
      underlying: symbol,
      tradeId: null,
      legs: [
        {
          symbol,
          quantity: sell || put ? -shares : shares,
          effect: closing ? ("close" as const) : ("open" as const),
        },
      ],
      core: !put && !call,
      ...(put ? { view: "would_own" } : {}),
    });
  };
  return (
    <button type="button" className="small primary" onClick={open}>
      Review order
    </button>
  );
}
