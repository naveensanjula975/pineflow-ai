/** API shapes used by the web app. Money, prices and quantities are decimal strings, never numbers. */

export type Decimal = string;
export type Iso = string;
export type Mode = "PAPER" | "TESTNET" | "LIVE";
export type Direction = "LONG" | "SHORT";
export type SignalAction = "ENTER_LONG" | "ENTER_SHORT" | "EXIT_LONG" | "EXIT_SHORT";

export interface Page<T> { items: T[]; total: number }

export interface Profile { id: string; email: string; display_name: string; timezone: string; is_platform_admin: boolean; risk_disclosure_accepted_at: Iso | null }
export interface Me { user: Profile; workspace_id: string; role: string; workspaces: { id: string; name: string; role: string }[] }

export interface Conversation { id: string; title: string; strategy_id: string | null; created_at: Iso; updated_at: Iso }
export interface ChatMessage {
  id: string;
  role: "USER" | "ASSISTANT";
  kind: "TEXT" | "SPECIFICATION" | "CODE";
  content: string;
  payload: unknown;
  created_at: Iso;
}

export interface Condition { description: string }
export interface Rule { direction: Direction; conditions: Condition[] }
export interface ProtectiveRule { type: "NONE" | "PERCENT" | "ATR"; value: Decimal | null }
export interface Specification {
  name: string;
  description: string;
  market_type: string;
  symbols: string[];
  exchange: string;
  timeframe: string;
  direction: Direction | "BOTH";
  indicators: { id: string; type: string; timeframe: string | null; parameters: { name: string; value: Decimal }[] }[];
  entry_rules: Rule[];
  exit_rules: Rule[];
  stop_loss: ProtectiveRule;
  take_profit: ProtectiveRule;
  position_sizing: { type: "PERCENT_EQUITY" | "FIXED_QUANTITY"; value: Decimal };
  max_positions: number;
  pyramiding: number;
  session: string | null;
  timezone: string;
  commission_percent: Decimal;
  slippage_ticks: number;
  execution_assumptions: string[];
  unresolved_questions: string[];
}

export interface Finding { severity: "ERROR" | "WARNING"; code: string; message: string; line: number | null }
export interface StrategyVersion {
  id: string;
  strategy_id: string;
  parent_version_id: string | null;
  version_number: number;
  specification: Specification;
  pine_script: string;
  code_hash: string;
  change_summary: string;
  ai_provider: string | null;
  ai_model: string | null;
  validation_status: string;
  validation_report: Finding[];
  user_confirmed_at: Iso | null;
  created_at: Iso;
}
export interface GenerationResult { strategy_id: string; version: StrategyVersion; message: ChatMessage }

export interface Strategy {
  id: string;
  name: string;
  description: string;
  status: string;
  created_at: Iso;
  updated_at: Iso;
  latest_version: number | null;
  market_type: string | null;
  symbol: string | null;
  timeframe: string | null;
  modes: Mode[];
  realized_pnl: Decimal;
  unrealized_pnl: Decimal;
  trade_count: number;
  win_rate: Decimal | null;
  max_drawdown: Decimal;
  last_signal_time: Iso | null;
  sparkline: Decimal[];
}

export interface Deployment {
  id: string;
  strategy_id: string;
  strategy_version_id: string;
  account_id: string;
  mode: Mode;
  status: "ACTIVE" | "PAUSED" | "STOPPED";
  symbol: string;
  simulation_model: "SIGNAL_PRICE" | "MARKET_PRICE";
  order_percent: Decimal;
  fixed_quantity: Decimal | null;
  stop_loss_pct: Decimal | null;
  take_profit_pct: Decimal | null;
  last_signal_time: Iso | null;
  created_at: Iso;
}
export interface DeploymentDetail extends Deployment { strategy_name: string; version_number: number }
export interface WebhookSetup { webhook_url: string; alert_message: string }
export interface PreflightCheck { name: string; passed: boolean; detail: string }

export interface Account {
  id: string;
  name: string;
  mode: Mode;
  currency: string;
  status: string;
  entries_frozen: boolean;
  initial_balance: Decimal;
  cash_balance: Decimal;
  commission_bps: Decimal;
  spread_bps: Decimal;
  slippage_bps: Decimal;
  created_at: Iso;
}
export interface Position {
  id: string;
  strategy_id: string;
  strategy_name: string;
  deployment_id: string;
  mode: Mode;
  symbol: string;
  direction: Direction;
  quantity: Decimal;
  entry_price: Decimal;
  mark_price: Decimal;
  marked_at: Iso;
  mark_source: "MARKET" | "LAST_SIGNAL";
  stop_loss: Decimal | null;
  take_profit: Decimal | null;
  unrealized_pnl: Decimal;
  opened_at: Iso;
}
export interface Order {
  id: string;
  strategy_name: string;
  mode: Mode;
  symbol: string;
  side: "BUY" | "SELL";
  intent: "ENTRY" | "EXIT";
  order_type: "MARKET" | "LIMIT";
  quantity: Decimal;
  filled_quantity: Decimal;
  limit_price: Decimal | null;
  average_fill_price: Decimal | null;
  status: string;
  reason: string | null;
  created_at: Iso;
}
export interface Trade {
  id: string;
  strategy_name: string;
  mode: Mode;
  symbol: string;
  direction: Direction;
  quantity: Decimal;
  entry_price: Decimal;
  exit_price: Decimal;
  fees: Decimal;
  net_pnl: Decimal;
  return_pct: Decimal;
  exit_reason: string;
  opened_at: Iso;
  closed_at: Iso;
}

export interface WebhookEvent {
  id: string;
  event_id: string;
  deployment_id: string;
  strategy_name: string;
  version_number: number;
  source: "TRADINGVIEW" | "TEST";
  status: string;
  action: SignalAction | null;
  symbol: string | null;
  signal_price: Decimal | null;
  signal_time: Iso | null;
  created_at: Iso;
  completed_at: Iso | null;
  duplicate_count: number;
  error_code: string | null;
  error_detail: string | null;
}
export interface WebhookEventDetail extends WebhookEvent {
  payload: Record<string, unknown>;
  timeline: { status: string; at: Iso; note: string | null }[];
  order_ids: string[];
}
export interface SignalReceipt { status: string; event_id: string; error_code: string | null }

export interface Overview {
  currency: string;
  equity: Decimal | null;
  available: Decimal | null;
  total_return_pct: Decimal | null;
  max_drawdown_pct: Decimal | null;
  realized_pnl: Decimal;
  unrealized_pnl: Decimal;
  win_rate: Decimal | null;
  profit_factor: Decimal | null;
  average_trade: Decimal | null;
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  active_strategies: number;
  open_positions: number;
}
export interface EquityPoint { time: Iso; equity: Decimal }
export interface DrawdownPoint { time: Iso; drawdown_pct: Decimal }
export interface DailyPnl { day: string; net_pnl: Decimal; cumulative: Decimal }
export interface StrategyPerformance {
  strategy_id: string;
  name: string;
  net_pnl: Decimal;
  total_trades: number;
  win_rate: Decimal | null;
  profit_factor: Decimal | null;
}
export interface Exposure { symbol: string; notional: Decimal }

export interface RiskSettings {
  max_position_notional: Decimal;
  max_risk_per_trade_pct: Decimal;
  max_daily_trades: number;
  max_daily_loss: Decimal;
  max_total_exposure: Decimal;
  max_open_positions: number;
  max_symbol_exposure: Decimal;
  max_drawdown_pct: Decimal;
  max_signal_age_seconds: number;
  allowed_symbols: string[];
  session_start_utc: string | null;
  session_end_utc: string | null;
}
export interface KillSwitchState { global_enabled: boolean; frozen_account_ids: string[] }

export interface Backtest {
  id: string;
  strategy_id: string;
  strategy_name: string;
  strategy_version_id: string;
  version_number: number;
  filename: string;
  currency: string | null;
  initial_capital: Decimal;
  metrics: {
    total_trades: number;
    winning_trades: number;
    losing_trades: number;
    win_rate: Decimal | null;
    profit_factor: Decimal | null;
    average_trade: Decimal | null;
    net_pnl: Decimal;
    net_profit_pct: Decimal;
    max_drawdown_pct: Decimal;
    open_trades_skipped: number;
  };
  created_at: Iso;
}
export interface BacktestDetail extends Backtest { equity_curve: { trade_number: number; exit_time: string; equity: Decimal }[] }

export interface Notification {
  id: string;
  kind: string;
  severity: "INFO" | "WARNING" | "ERROR";
  title: string;
  body: string;
  read_at: Iso | null;
  created_at: Iso;
}
export interface Broker { provider: string; environment: Mode; available: boolean; note: string }
export interface AiProviderInfo { name: string; model: string; is_mock: boolean }
