import { useCallback, useContext, useEffect, useState } from "react";
import { getJson, postJson } from "./api";
import { CoreOrder } from "./CoreOrder";
import { AccountContext, AccountsContext } from "./context";
import { money, pct } from "./format";
import { usePolling } from "./usePolling";

interface Field {
  key: string;
  label: string;
  low: number;
  high: number;
  kind: "percent" | "float" | "int";
  unit: string;
  note: string;
}
interface Allocation {
  ok: boolean;
  nlv?: number;
  sleeves?: {
    reserve: number;
    reserve_in_fund?: number;
    reserve_short?: number;
    reserve_symbol?: string;
    options_used: number;
    options_headroom: number;
    options: number;
    box: number;
    core_equity: number;
  };
  shares_of_nlv?: {
    reserve: number;
    options: number;
    box: number;
    core: number;
  };
  leverage?: number;
  gross_target?: number;
  financing?: number;
  financing_by?: string | null;
  core_value?: number;
  buy_room?: number;
  per_name?: { low: number; high: number };
  name_limits?: { no_buy: number; trim: number };
  stress?: { drop: number; equity: number; floor: number | null };
  actual?: {
    key: string;
    name: string;
    value: number;
    share: number;
    holdings?: {
      symbol: string;
      shares: number | null;
      value: number;
      share: number;
    }[];
  }[];
  fund?: { symbol: string; price: number | null };
  maintenance?: number | null;
  index?: { on: boolean; symbol: string; target: number; held: number };
  warnings: string[];
}
interface View {
  account: string;
  margin_type: string;
  settings: Record<string, number | boolean | string | null>;
  fields: Field[];
  allocation: Allocation;
}

function useAllocation(): [View | null, string | null, (v: View) => void] {
  const account = useContext(AccountContext);
  const [view, setView] = useState<View | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(
    async (current: () => boolean) => {
      try {
        const v = await getJson<View>(
          `/api/core-stocks/allocation?account=${encodeURIComponent(account)}`,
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
  return [view, error, setView];
}

const SLEEVES = [
  {
    key: "reserve",
    name: "Reserve",
    cls: "s-reserve",
    what: "Held back in cash or T-bills. Never invested in stocks.",
  },
  {
    key: "options",
    name: "Options",
    cls: "s-options",
    what: "Buying power for your options trades: what open trades use, plus room for new ones.",
  },
  {
    key: "box",
    name: "Box spreads",
    cls: "s-box",
    what: "Buying power a box spread uses to finance the stock.",
  },
  {
    key: "core",
    name: "Core Stocks",
    cls: "s-core",
    what: "What is left to own good businesses for years.",
  },
] as const;

/** The top of the Core Stocks page: where the money goes, how full the stock target is, and the
 * handful of figures that decide what to buy. Every bar says what it shows. */
export function Dashboard() {
  const [view, error] = useAllocation();
  const accounts = useContext(AccountsContext);
  const account = useContext(AccountContext);
  if (error) return <div className="banner warn">{error}</div>;
  if (!view) return null;
  const a = view.allocation;
  const name = accounts.find((x) => x.key === account)?.name ?? account;
  const kind = view.margin_type === "pm" ? "portfolio margin" : "Reg T";
  if (!a.ok || !a.sleeves || !a.shares_of_nlv)
    return (
      <section className="core-dash">
        {a.warnings.map((w) => (
          <div key={w} className="msg">
            {w}
          </div>
        ))}
      </section>
    );
  const share = a.shares_of_nlv as Record<string, number>;
  const amount: Record<string, number> = {
    reserve: a.sleeves.reserve,
    options: a.sleeves.options,
    box: a.sleeves.box,
    core: a.sleeves.core_equity,
  };
  const rows = SLEEVES.filter((x) => (share[x.key] ?? 0) > 0);
  const held = a.core_value ?? 0;
  const target = a.gross_target ?? 0;
  return (
    <section className="core-dash">
      <div className="dash-head">
        <h3>Where your {money(a.nlv)} goes</h3>
        <span className="sub">
          {name} · {kind}
        </span>
      </div>
      <div
        className="split-bar"
        role="img"
        aria-label="Net liq divided between Reserve, Options, box spreads and Core Stocks"
      >
        {rows.map((x) => (
          <span
            key={x.key}
            className={x.cls}
            style={{ width: `${share[x.key] * 100}%` }}
            title={`${x.name}: ${money(amount[x.key])} (${pct(share[x.key], 1)}). ${x.what}`}
          >
            {share[x.key] >= 0.08 ? (
              <>
                <b>{x.name}</b>
                <small>{pct(share[x.key], 0)}</small>
              </>
            ) : null}
          </span>
        ))}
      </div>
      <ul className="split-legend">
        {rows.map((x) => (
          <li key={x.key}>
            <i className={x.cls} />
            <div>
              <b>{x.name}</b> {money(amount[x.key])}{" "}
              <span className="sub">{pct(share[x.key], 1)} of net liq</span>
              <div className="sub">
                {x.what}
                {x.key === "reserve" && a.sleeves?.reserve_symbol
                  ? ` ${money(a.sleeves.reserve_in_fund ?? 0)} is in ${a.sleeves.reserve_symbol}, ${money(a.sleeves.reserve_short ?? 0)} still to hold back in cash.`
                  : ""}
                {x.key === "options"
                  ? ` ${money(a.sleeves?.options_used)} in use by the app's model (each trade's worst loss, a cash-secured put at its full strike), ${money(a.sleeves?.options_headroom)} kept as room.${
                      a.maintenance == null
                        ? ""
                        : ` Schwab's own maintenance requirement, the header's BP USED, is ${money(a.maintenance)} (${pct(a.maintenance / (a.nlv || 1), 1)}).`
                    }`
                  : ""}
              </div>
            </div>
          </li>
        ))}
      </ul>

      {a.actual ? (
        <>
          <div className="dash-head">
            <h3>What you hold right now</h3>
            <span className="sub">
              share of net liq by asset class; compare with the plan above
            </span>
          </div>
          <div
            className="split-bar"
            role="img"
            aria-label="Net liq by what is actually held"
          >
            {a.actual
              .filter((x) => x.value > 0)
              .map((x) => (
                <span
                  key={x.key}
                  className={`h-${x.key} bar-seg`}
                  style={{ width: `${x.share * 100}%` }}
                  tabIndex={0}
                >
                  {x.share >= 0.08 ? (
                    <>
                      <b>{x.name.replace(/ \(.*/, "")}</b>
                      <small>{pct(x.share, 0)}</small>
                    </>
                  ) : null}
                  <div className="seg-tip" role="tooltip">
                    <div className="seg-tip-head">
                      <b>{x.name}</b> {money(x.value)} · {pct(x.share, 1)} of
                      net liq
                    </div>
                    <table>
                      <tbody>
                        {(x.holdings ?? []).map((h) => (
                          <tr key={h.symbol}>
                            <td className="l">{h.symbol}</td>
                            <td>
                              {h.shares == null
                                ? ""
                                : `${h.shares.toLocaleString("en-US")} sh`}
                            </td>
                            <td>{money(h.value)}</td>
                            <td>{pct(h.share, 1)}</td>
                          </tr>
                        ))}
                        {!(x.holdings ?? []).length ? (
                          <tr>
                            <td className="l">Not itemised</td>
                          </tr>
                        ) : null}
                      </tbody>
                    </table>
                  </div>
                </span>
              ))}
          </div>
          <ul className="split-legend">
            {a.actual
              .filter((x) => x.value !== 0)
              .map((x) => (
                <li key={x.key}>
                  <i className={`h-${x.key}`} />
                  <div>
                    <b>{x.name}</b> {money(x.value)}{" "}
                    <span className="sub">{pct(x.share, 1)}</span>
                  </div>
                </li>
              ))}
          </ul>
          <div className="dash-head">
            <h3>Options buying power in use</h3>
            <span className="sub">
              what your open options trades tie up, against the Options share
              above
            </span>
          </div>
          <div
            className="fill-bar"
            role="img"
            aria-label={`Options use ${money(a.sleeves.options_used)} of ${money(a.sleeves.options)}`}
          >
            <span
              className="s-options"
              style={{
                width: `${Math.min(a.sleeves.options_used / (a.sleeves.options || 1), 1) * 100}%`,
              }}
            >
              <b>{money(a.sleeves.options_used)}</b>&nbsp;in use
            </span>
          </div>
          <p className="fill-note">
            <b>{pct(a.sleeves.options_used / (a.nlv || 1), 0)}</b> of net liq in
            use, {money(a.sleeves.options_headroom)} room, of{" "}
            {money(a.sleeves.options)} set aside.
            {a.maintenance == null
              ? ""
              : ` Schwab's own maintenance figure (BP USED in the header) is ${money(a.maintenance)}, ${pct(a.maintenance / (a.nlv || 1), 0)}.`}{" "}
            Short options carry no mark in the bar above, so they appear there
            only as the negative Other.
          </p>
          {held > target ? (
            <BackInLine a={a} held={held} target={target} />
          ) : (
            <p className="fill-note">
              Stock held is <b>{money(held)}</b>; the plan allots{" "}
              <b>{money(target)}</b>: <b>{money(a.buy_room)}</b> room to buy.
            </p>
          )}
        </>
      ) : null}

      <div className="tiles">
        <div
          className="tile"
          title="The most to spend on one stock before the band is full: your Core stock target divided by the number of names (best-scored names get more)."
        >
          <div className="tile-label">Per stock</div>
          <div className="tile-value">
            {a.per_name
              ? `${money(a.per_name.low)}–${money(a.per_name.high)}`
              : "–"}
          </div>
          <div className="tile-sub">target size of one holding</div>
        </div>
        <div
          className={`tile ${a.name_limits ? "" : "dim"}`}
          title="Above this share of net liq in one stock, the app stops adding; above the second figure it proposes trimming."
        >
          <div className="tile-label">One-stock limits</div>
          <div className="tile-value">
            {a.name_limits ? money(a.name_limits.no_buy) : "–"}
          </div>
          <div className="tile-sub">
            no new buying; trim over {money(a.name_limits?.trim)}
          </div>
        </div>
        {a.stress ? (
          <div
            className="tile"
            title="The app's own model of a market fall, not Schwab's figure. Core never borrows, so this checks the options side too."
          >
            <div className="tile-label">
              If stocks fall {pct(a.stress.drop, 0)}
            </div>
            <div className="tile-value">{money(a.stress.equity)}</div>
            <div className="tile-sub">
              equity left (modelled)
              {a.stress.floor ? `, floor ${money(a.stress.floor)}` : ""}
            </div>
          </div>
        ) : null}
      </div>
      {a.warnings.map((w) => (
        <div key={w} className="msg">
          {w}
        </div>
      ))}
    </section>
  );
}

/** Settings, Core: the allocator's settings for the account in use. */
export function CoreSettingsTab() {
  const [view, error, setView] = useAllocation();
  const [form, setForm] = useState<Record<string, string | boolean>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const account = useContext(AccountContext);
  useEffect(() => {
    if (!view) return;
    const f: Record<string, string | boolean> = {};
    for (const x of view.fields) {
      const v = view.settings[x.key];
      f[x.key] =
        x.kind === "percent"
          ? String(Math.round(Number(v) * 10000) / 100)
          : String(v);
    }
    f.enabled = Boolean(view.settings.enabled);
    f.box_enabled = Boolean(view.settings.box_enabled);
    f.box_nlv_includes = Boolean(view.settings.box_nlv_includes);
    f.index_enabled = Boolean(view.settings.index_enabled);
    f.index_fallback = Boolean(view.settings.index_fallback);
    f.index_rotate = Boolean(view.settings.index_rotate);
    f.index_symbol = String(view.settings.index_symbol ?? "VOO");
    f.core_level = String(view.settings.core_level ?? "off");
    f.reserve_symbol = String(view.settings.reserve_symbol ?? "SGOV");
    f.box_requirement =
      view.settings.box_requirement == null
        ? ""
        : String(view.settings.box_requirement);
    setForm(f);
    // Only when the account or its saved values change, not on every poll.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view?.account, JSON.stringify(view?.settings)]);
  if (error) return <div className="banner warn">{error}</div>;
  if (!view) return <div className="empty">Loading…</div>;
  const save = async () => {
    setErr(null);
    setMsg(null);
    const body: Record<string, unknown> = {};
    for (const x of view.fields) {
      const n = Number(form[x.key]);
      body[x.key] = x.kind === "percent" ? n / 100 : n;
    }
    body.enabled = form.enabled;
    body.box_enabled = form.box_enabled;
    body.box_nlv_includes = form.box_nlv_includes;
    body.index_enabled = form.index_enabled;
    body.index_fallback = form.index_fallback;
    body.index_rotate = form.index_rotate;
    body.index_symbol = form.index_symbol;
    body.core_level = form.core_level;
    body.reserve_symbol = form.reserve_symbol;
    body.box_requirement =
      form.box_requirement === "" ? null : Number(form.box_requirement);
    try {
      setView(
        await postJson<View>(
          `/api/core-stocks/settings?account=${encodeURIComponent(account)}`,
          body,
        ),
      );
      setMsg("Saved.");
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const pm = view.margin_type === "pm";
  return (
    <div className="core-settings">
      <h2>Core Stocks</h2>
      <p className="sub">
        For the account in use (
        {view.margin_type === "pm" ? "portfolio margin" : "Reg T margin"}; set
        in Settings, Portfolio targets). Core Stocks never borrows from the
        brokerage. See docs/CORE-PLAN.md.
      </p>
      {err ? <div className="msg warn">{err}</div> : null}
      {msg ? <div className="msg ok">{msg}</div> : null}
      <label className="check">
        <input
          type="checkbox"
          checked={Boolean(form.enabled)}
          onChange={(e) => setForm({ ...form, enabled: e.target.checked })}
        />{" "}
        Turn Core Stocks on for this account (it only proposes; every order is
        placed by you)
      </label>
      <div>
        <label htmlFor="core-level">Automation level </label>
        <select
          id="core-level"
          value={String(form.core_level ?? "off")}
          onChange={(e) => setForm({ ...form, core_level: e.target.value })}
        >
          <option value="off">Off</option>
          <option value="notify">
            Notify (read the ranking each quarter and message you)
          </option>
        </select>
        <div className="sub">
          Every order is placed by you from the Proposals tab, so there is no
          automatic level.
        </div>
      </div>
      <table className="settings-fields">
        <tbody>
          {view.fields
            .filter((x) => x.key !== "index_share")
            .map((x) => (
              <tr key={x.key}>
                <td className="l">
                  <label htmlFor={`core-${x.key}`}>{x.label}</label>
                  {x.note ? <div className="sub">{x.note}</div> : null}
                </td>
                <td>
                  <input
                    id={`core-${x.key}`}
                    type="number"
                    step="any"
                    value={String(form[x.key] ?? "")}
                    onChange={(e) =>
                      setForm({ ...form, [x.key]: e.target.value })
                    }
                  />{" "}
                  <span className="sub">{x.unit}</span>
                </td>
              </tr>
            ))}
        </tbody>
      </table>
      <div>
        <label htmlFor="core-reserve-symbol">
          Reserve fund (T-bills or money fund){" "}
        </label>
        <input
          id="core-reserve-symbol"
          value={String(form.reserve_symbol ?? "")}
          onChange={(e) => setForm({ ...form, reserve_symbol: e.target.value })}
        />
        <div className="sub">
          What you hold of it counts toward Reserve, so cash is held back only
          for what it does not cover. It is not a Core Stocks holding and is
          never ranked, bought or sold here.
        </div>
      </div>
      <h3>Index fund</h3>
      <p className="sub">
        Hold part of Core in a broad index fund instead of screened stocks.
        Whole shares, never sold just to rotate, and left out of the single-name
        and sector caps. It does not pass through the quality screen.
      </p>
      <label className="check">
        <input
          type="checkbox"
          checked={Boolean(form.index_enabled)}
          onChange={(e) =>
            setForm({ ...form, index_enabled: e.target.checked })
          }
        />{" "}
        Hold Core in an index fund
      </label>
      <div>
        <label htmlFor="core-index-symbol">Fund ticker </label>
        <input
          id="core-index-symbol"
          value={String(form.index_symbol ?? "")}
          onChange={(e) => setForm({ ...form, index_symbol: e.target.value })}
        />{" "}
        <label htmlFor="core-index_share">share of Core </label>
        <input
          id="core-index_share"
          type="number"
          step="any"
          value={String(form.index_share ?? "")}
          onChange={(e) => setForm({ ...form, index_share: e.target.value })}
        />{" "}
        <span className="sub">% (the rest goes to screened stocks)</span>
      </div>
      <label className="check">
        <input
          type="checkbox"
          checked={Boolean(form.index_fallback)}
          onChange={(e) =>
            setForm({ ...form, index_fallback: e.target.checked })
          }
        />{" "}
        Small account: use the fund when fewer than 10 ranked stocks fit a
        name's band
      </label>
      <label className="check">
        <input
          type="checkbox"
          checked={Boolean(form.index_rotate)}
          onChange={(e) => setForm({ ...form, index_rotate: e.target.checked })}
        />{" "}
        Rotate out of the fund: propose selling fund shares when stock buys lack
        cash (off by default; check the tax cost first)
      </label>
      <h3>Box spreads</h3>
      <p className="sub">
        Portfolio margin only. Off until the buying power a box takes has been
        measured with a 1-lot test (CORE-PLAN phase 0); until then none are
        used.
      </p>
      <label className="check">
        <input
          type="checkbox"
          disabled={!pm}
          checked={Boolean(form.box_enabled)}
          onChange={(e) => setForm({ ...form, box_enabled: e.target.checked })}
        />{" "}
        Allow box spreads
      </label>
      <div>
        <label htmlFor="core-box-req">
          Measured buying power a box takes, ${" "}
        </label>
        <input
          id="core-box-req"
          type="number"
          disabled={!pm}
          value={String(form.box_requirement ?? "")}
          onChange={(e) =>
            setForm({ ...form, box_requirement: e.target.value })
          }
        />
      </div>
      <label className="check">
        <input
          type="checkbox"
          disabled={!pm}
          checked={Boolean(form.box_nlv_includes)}
          onChange={(e) =>
            setForm({ ...form, box_nlv_includes: e.target.checked })
          }
        />{" "}
        Schwab's net liq already counts the box debt (untick if it does not; the
        cost of closing the boxes is then taken off)
      </label>
      <button type="button" onClick={save}>
        Save
      </button>
    </div>
  );
}

/** Over the stock allotment: what to sell to get back in line, spread across the holdings by value.
 * The plan never sells by itself; each button opens the ticket for you to review. */
function BackInLine({
  a,
  held,
  target,
}: {
  a: Allocation;
  held: number;
  target: number;
}) {
  const over = held - target;
  const rows = [
    ...(a.actual?.find((x) => x.key === "index_fund")?.holdings ?? []),
    ...(a.actual?.find((x) => x.key === "stocks")?.holdings ?? []),
  ].filter((h) => h.shares && h.value > 0);
  const total = rows.reduce((t, h) => t + h.value, 0) || 1;
  return (
    <div className="back-in-line">
      <p className="fill-note">
        Stock held is <b>{money(held)}</b> ({pct(held / (a.nlv || 1), 0)} of net
        liq); the plan allots <b>{money(target)}</b> (
        {pct(target / (a.nlv || 1), 0)}). To get back in line, sell about{" "}
        <b>{money(over)}</b>. Spread over what you hold, in proportion to value:
      </p>
      <table className="positions">
        <thead>
          <tr>
            <th className="l">Stock</th>
            <th>Held</th>
            <th>Value</th>
            <th>Sell about</th>
            <th>Order</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((h) => {
            const price = h.value / (h.shares as number);
            const n = Math.min(
              Math.round((over * (h.value / total)) / price),
              h.shares as number,
            );
            return (
              <tr key={h.symbol}>
                <td className="l">{h.symbol}</td>
                <td>{(h.shares as number).toLocaleString("en-US")}</td>
                <td>{money(h.value)}</td>
                <td>
                  {n} sh · {money(n * price)}
                </td>
                <td>
                  {n > 0 ? (
                    <CoreOrder symbol={h.symbol} shares={n} sell />
                  ) : null}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="fill-note">
        Or wait: no new stock is bought while you are over, and nothing is sold
        for you.
      </p>
    </div>
  );
}
