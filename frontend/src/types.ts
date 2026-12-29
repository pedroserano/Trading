export interface Flag {
  kind: "profit" | "dte" | "tested" | "loss" | "data";
  label: string;
  detail: string;
}

export interface LegView {
  symbol: string;
  kind: "OPTION" | "EQUITY";
  put_call: "P" | "C" | null;
  strike: number | null;
  expiration: string | null;
  dte: number | null;
  quantity: number;
  avg_price: number;
  mark: number | null;
  delta: number | null;
  theta: number | null;
  iv: number | null;
}

export interface StrategyNumbers {
  open_value: number;
  credit: boolean;
  value: number | null;
  pl: number | null;
  day_pl?: number | null;
  pct_max_profit: number | null;
  exit_cost?: number | null;
  pct_after_cost?: number | null;
  max_profit: number | null;
  max_loss: number | null;
  dte: number | null;
  expiration: string | null;
  contracts: number;
  delta: number | null;
  theta: number | null;
  vega: number | null;
  /** Share gamma: how many shares of delta a $1 move adds. */
  gamma?: number | null;
  /** Shares: the average price less what covered calls have netted a share (plus, for short
   * shares and covered puts), with the dollars, how many and since when (epoch seconds). */
  adjusted_basis?: number | null;
  covered_premium?: number;
  covered_count?: number;
  covered_since?: number;
  /** This position's beta-weighted delta in SPY shares: its part of the header's β-Δ. */
  delta_bw?: number | null;
  short_deltas: (number | null)[];
  short_strikes: number[];
  /** Strangles and iron condors: points the short put sits above the short call. */
  inverted?: number | null;
  /** ZEBRAs: the shares the position moves like (negative for a put ZEBRA). */
  shares_like?: number | null;
  /** Why it is a non-standard option (adjusted after a corporate action): closing only. */
  nonstandard?: string;
  /** A covered call or put written against shares or a ZEBRA held separately. */
  covered_by?: "shares" | "ZEBRA" | null;
  /** A covered option on a ZEBRA: the ZEBRA's expiration, never rolled past. */
  cover_until?: string | null;
}

/** What a new covered call (C) or covered put (P) on one underlying can be written against:
 * shares (long for calls, short for puts) and ZEBRAs of that type, 100 shares a unit. */
export interface SideCover {
  shares: number;
  zebras: { expiration: string; shares: number }[];
}

export type Cover = Record<"C" | "P", SideCover>;

export interface StrategyView {
  /** Under All: the account the trade is in, for its actions, and its name. */
  account?: string;
  account_name?: string;
  trade_id: number | string | null;
  rolls: number;
  name: string;
  defined_risk: boolean;
  numbers: StrategyNumbers;
  flags: Flag[];
  legs: LegView[];
  /** Shares bought in several orders, shown as one row: each purchase. Frontend only. */
  lots?: StrategyView[];
}

export interface IvRank {
  /** Null while fewer than 20 days of history exist. */
  rank: number | null;
  /** Null from DoltHub, which gives the year's range but not each day. */
  percentile: number | null;
  /** Days of history; null from DoltHub. */
  days: number | null;
  low: number;
  high: number;
  /** DoltHub: its IV against its own 52-week range, until our recorded history spans a year. */
  /** "Cboe VXN" and the like: an ETF's Cboe volatility index, where DoltHub has none. */
  source: "VIX" | "recorded" | "DoltHub" | `Cboe ${string}`;
  /** DoltHub: the close it is as of, and its IV then. */
  as_of?: string;
  iv?: number;
  /** DoltHub: how many days of our own IV are recorded so far. */
  recorded_days?: number | null;
}

export interface UnderlyingView {
  symbol: string;
  price: number | null;
  change_pct: number | null;
  /** Today's change in points. */
  change?: number | null;
  /** Core Stocks (the Core Stocks) left out of the portfolio's delta, with the calls on it. */
  core?: {
    shares: number;
    calls: number;
    leaps?: number;
    delta: number | null;
  } | null;
  beta: number | null;
  ivr: IvRank | null;
  earnings?: EarningsInfo | null;
  pl: number | null;
  day_pl?: number | null;
  delta: number | null;
  delta_bw: number | null;
  theta: number | null;
  vega?: number | null;
  gamma?: number | null;
  strategies: StrategyView[];
}

export interface Snapshot {
  pending?: boolean;
  generated_at: number;
  mode: "live" | "sim";
  connection: {
    connected: boolean;
    expires_in_days: number | null;
    detail: string | null;
    visible_accounts: number | null;
  };
  needs: { what: "connect" | "select_account"; message: string } | null;
  error: string | null;
  session: "open" | "closed";
  data: {
    quotes_at: number | null;
    positions_at: number | null;
    source?: "stream" | "poll";
    stream_detail?: string | null;
  };
  market: {
    vix: number | null;
    spy: number | null;
    spy_change_pct: number | null;
  };
  account: {
    last4: string;
    type: string | null;
    net_liq: number | null;
    cash: number | null;
    buying_power: number | null;
    maintenance: number | null;
    bp_used_pct: number | null;
    bp_ceiling_pct: number | null;
    margin_type?: "reg_t" | "pm";
  } | null;
  underlyings: UnderlyingView[];
  totals: {
    pl: number | null;
    day_pl?: number | null;
    theta: number | null;
    theta_pct_nl: number | null;
    delta_bw: number | null;
    vega?: number | null;
    gamma?: number | null;
    flags: number;
  };
  ivr: { SPY: IvRank | null };
  bands?: Bands;
}

export interface Band {
  value: number | null;
  min: number;
  max: number;
  state: "below" | "inside" | "above" | null;
}

/** Portfolio targets as shares of net liq: beta-weighted delta and daily theta. */
export interface Bands {
  bias: "neutral" | "bullish" | "bearish";
  delta: Band;
  theta: Band;
}

/** The float from Schwab's fundamentals: shares free to trade. */
export interface FloatInfo {
  shares: number;
  /** The float as a share of all shares outstanding. */
  pct_of_outstanding: number | null;
  /** Average daily volume (10 days) as a share of the float. */
  turnover: number | null;
  /** Under 20 million shares. */
  low: boolean;
}

export interface WatchRow {
  /** None for funds and indexes. */
  float?: FloatInfo | null;
  /** Put skew in vol points: the 25-delta put's IV less the 25-delta call's. */
  skew?: number | null;
  /** Why the stock may have had an unscheduled shock lately (the scanner then uses defined risk, half size). */
  shock?: string | null;
  symbol: string;
  price: number | null;
  change_pct: number | null;
  iv30: number | null;
  ivr: IvRank | null;
  expected_move: number | null;
  expiration: string | null;
  dte: number | null;
  spread_pct: number | null;
  atm_oi: number | null;
  spread_width?: number | null;
  /** 1 to 5 stars from the at-the-money spread and open interest. */
  liquidity?: number | null;
  earnings?: EarningsInfo | null;
  /** Your own date for this stock (set on the Watchlist), which wins over the sources. */
  earnings_mine?: boolean;
  would_own?: number | null; // the most shares you would own: cash-secured puts up to it
  would_own_price?: number | null; // the most you would pay a share: the put is struck at or under it
  /** No coming date known, but a report in the last few weeks: none assumed before `until`. */
  earnings_quiet?: { last: string; until: string } | null;
  /** A fund or index: no earnings. */
  fund?: boolean;
  extreme?: PriceExtreme | null;
  error: string | null;
  held: boolean;
  position_delta: number | null;
  position_theta: number | null;
}

export interface Expiration {
  date: string;
  dte: number;
  monthly: boolean;
}

export interface Contract {
  symbol: string;
  bid: number | null;
  ask: number | null;
  mark: number | null;
  delta: number | null;
  gamma: number | null;
  theta: number | null;
  vega: number | null;
  iv: number | null;
  oi: number | null;
  volume: number | null;
}

export interface ChainRow {
  strike: number;
  call: Contract | null;
  put: Contract | null;
}

export interface Chain {
  symbol: string;
  expiration: string;
  underlying_price: number | null;
  change?: number | null;
  change_pct?: number | null;
  dte: number | null;
  atm_iv: number | null;
  expected_move: number | null;
  skew?: number | null;
  ivr: IvRank | null;
  rows: ChainRow[];
  liquidity?: {
    stars: number | null;
    spread_pct: number | null;
    width: number | null;
    oi: number | null;
  };
}

export interface BuildLeg {
  symbol: string;
  put_call: "P" | "C";
  strike: number;
  expiration: string;
  quantity: number;
  price: number;
  iv: number | null;
  delta: number | null;
  theta: number | null;
  vega: number | null;
}

export interface Analysis {
  net: number;
  credit: boolean;
  price_per_unit: number | null;
  units: number;
  max_profit: number | null;
  max_loss: number | null;
  unlimited_profit: boolean;
  unlimited_loss: boolean;
  breakevens: number[];
  pop: number;
  dte: number;
  vol: number;
  expected_move: number;
  delta: number | null;
  theta: number | null;
  vega: number | null;
  bp_estimate: number;
  bp_exact: boolean;
  beta: number | null;
  curve: { x: number[]; expiry: number[]; today: number[] };
  portfolio_after: {
    delta_bw: number | null;
    theta: number | null;
    bp_used_pct: number | null;
    bp_ceiling_pct: number | null;
  };
}

export interface OrderLeg {
  symbol: string;
  quantity: number;
  effect: "open" | "close";
}

export interface Preview {
  account: string;
  intent: string;
  strategy: string;
  underlying: string;
  spot: number | null;
  units: number;
  /** Dollars per point of the price, per unit: 100 for options, 1 for shares. */
  multiplier?: number;
  prices: { natural: number | null; mid: number | null; far: number | null };
  limit_net: number | null;
  duration: "DAY" | "GTC" | "GTC_EXT";
  legs: {
    symbol: string;
    instruction: string;
    quantity: number;
    bid: number | null;
    ask: number | null;
    mark: number | null;
    put_call: string;
    strike: number;
    expiration: string | null;
  }[];
  bp_effect: number | null;
  /** Probability of profit at expiration and break-evens, at the limit set; opening trades. */
  pop?: number | null;
  breakevens?: number[] | null;
  /** The profit and loss chart at the limit set; opening trades. */
  payoff?: Pick<
    Analysis,
    "curve" | "breakevens" | "dte" | "expected_move"
  > | null;
  defined_risk: boolean;
  bp_used_after: number | null;
  commission: number;
  errors: string[];
  warnings: string[];
  live_blocks?: string[];
  schwab_json: unknown;
  schwab_preview: {
    ok: boolean;
    error?: string;
    fields: Record<string, number>;
    messages: { level: string; text: string }[];
  } | null;
}

export interface SimOrder {
  /** Under All: the account the order is in. */
  account?: string;
  account_name?: string;
  id: number | string;
  created_at: number | null;
  status:
    "WORKING" | "FILLED" | "CANCELED" | "EXPIRED" | "REJECTED" | "REPLACED";
  schwab_status?: string;
  placed_by_app?: boolean;
  /** The name of the API key that placed the order, when a key did. */
  placed_by_key?: string;
  replaces?: (number | string)[];
  intent: string;
  trade_id: number | string | null;
  underlying: string;
  strategy: string;
  legs: OrderLeg[];
  units: number;
  limit_net: number;
  duration: "DAY" | "GTC" | "GTC_EXT";
  fill_net: number | null;
  filled_at: number | null;
  reason: string | null;
  schwab_json: unknown;
}

export interface TradeEvent {
  at: number;
  kind:
    | "open"
    | "close"
    | "roll"
    | "adjust"
    | "expire"
    | "settle"
    | "assign"
    | "exercise"
    | "carried";
  order_id: number | string | null;
  group?: string | null;
  note?: string | null;
  auto_linked?: boolean;
  net: number;
  commission: number;
  legs: { symbol: string; quantity: number; price: number }[];
}

export interface SimTrade {
  /** Under All: the account the trade is in. */
  account?: string;
  account_name?: string;
  id: number | string;
  carried_in?: boolean;
  holdings?: Record<string, number>;
  underlying: string;
  strategy: string;
  opened_at: number;
  closed_at: number | null;
  status: "open" | "closed";
  events: TradeEvent[];
  realized_pl: number | null;
  /** What automanage did or could not do on this trade, oldest first (the last few lines). */
  automation?: { at: number; rule: string | null; text: string }[];
}

export interface StatRow {
  strategy: string;
  trades: number;
  win_rate: number;
  total_pl: number;
  avg_pl: number;
  avg_days: number;
  pl_per_day: number;
}

export interface Proposal {
  group: string;
  chain: string;
  reason: string;
}

export interface Mismatch {
  symbol: string;
  chains: number;
  schwab: number;
}

export interface Activity {
  account: string;
  cash?: number;
  start_cash?: number;
  net_liq?: number | null;
  proposals?: Proposal[];
  mismatches?: Mismatch[];
  synced_at?: number | null;
  error?: string | null;
  orders: SimOrder[];
  trades: SimTrade[];
  trade_counts?: Record<string, number>;
  trades_shown_of?: number;
  sheet?: { rows: number; error: string | null };
  live?: LiveStatus;
  stats: StatRow[];
}

export type AutoLevel = "off" | "propose" | "auto";

/** What a rule (or the scanner, "scan") runs at now, after the header switch and the .env cap. */
export interface EffectiveLevel {
  set: AutoLevel;
  runs: AutoLevel;
  why: string | null;
}

export interface AutoProposal {
  id: string;
  trade_id: string;
  rule: string;
  underlying: string;
  strategy: string;
  reason: string;
  created_at: number;
  due_at: number | null;
  bodies: ProposalBody[];
  automanage?: boolean;
  view?: string | null;
  play?: string | null;
}

export interface ProposalBody {
  intent: string;
  legs: { symbol: string; quantity: number; effect: string }[];
}

export interface AutoLogEntry {
  at: number;
  trade_id: string | number | null;
  rule: string | null;
  text: string;
  order_id?: number;
}

export interface AutomationView {
  account: string;
  max_level: AutoLevel;
  auto_possible?: boolean;
  auto_why?: string | null;
  paused: boolean;
  /** The account's one switch: off, propose, or auto (each rule as set). */
  mode?: "off" | "propose" | "auto";
  settings: {
    levels: Record<string, AutoLevel>;
    window_start: string;
    window_end: string;
    daily_cap: number;
  };
  rule_labels?: Record<string, string>;
  effective?: Record<string, EffectiveLevel>;
  /** "3 auto · 6 propose", "All propose" or "Off". */
  effective_summary?: string;
  /** view: the trade's own direction for automanage's rolls; absent follows the portfolio bias. */
  trades: Record<
    string,
    { enabled: boolean; view?: "neutral" | "bullish" | "bearish" | "would_own" }
  >;
  proposals: AutoProposal[];
  /** Empty when asked with log=0, as the app's own poll does. */
  log: AutoLogEntry[];
  orders_today: number;
  in_window: boolean;
  early_close?: boolean;
  /** Why nothing is placed automatically right now, if anything stops it. */
  blocked?: string | null;
  halted?: boolean;
}

export interface LiveStatus {
  symbols: string[];
  all_symbols: boolean;
  max_contracts: number;
  max_bp_share: number;
  server_allowed: boolean;
  on: boolean;
  refreshed_at: number | null;
  error: string | null;
}

export interface EarningsInfo {
  date: string;
  time: "bmo" | "amc" | null;
  label: string;
  source: string | null;
  days: number;
  exit_by: string;
  sessions_left: number;
}

export interface PriceExtreme {
  range_pos: number | null;
  high: number | null;
  low: number | null;
  move_z: number | null;
  move_days: number;
  day_ratio: number | null;
  direction: "down" | "up" | null;
  extreme: boolean;
  reasons: string[];
}

export interface EarningsStatus {
  provider: string;
  refreshed_at: number | null;
  error: string | null;
  known: number; // a coming report date is known
  recent: number; // none yet, but reported lately: none assumed for a while after it
  backlog?: number; // past days of the calendar still being read
  stocks: number;
}
