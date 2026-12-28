-- Statements are separated by blank lines; 0001_initial.py runs them one at a time.

CREATE TABLE users (
    id uuid PRIMARY KEY,
    email text NOT NULL UNIQUE,
    display_name text NOT NULL,
    timezone text NOT NULL,
    is_platform_admin boolean NOT NULL,
    risk_disclosure_accepted_at timestamptz,
    created_at timestamptz NOT NULL
);

CREATE TABLE workspaces (
    id uuid PRIMARY KEY,
    name text NOT NULL,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL
);

CREATE TABLE workspace_members (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    user_id uuid NOT NULL REFERENCES users (id),
    role text NOT NULL,
    created_at timestamptz NOT NULL,
    UNIQUE (workspace_id, user_id)
);

CREATE TABLE strategies (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    created_by uuid NOT NULL REFERENCES users (id),
    name text NOT NULL,
    description text NOT NULL,
    status text NOT NULL,
    updated_at timestamptz NOT NULL,
    archived_at timestamptz,
    created_at timestamptz NOT NULL
);

CREATE TABLE conversations (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    user_id uuid NOT NULL REFERENCES users (id),
    strategy_id uuid REFERENCES strategies (id),
    title text NOT NULL,
    updated_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE messages (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    conversation_id uuid NOT NULL REFERENCES conversations (id),
    role text NOT NULL,
    kind text NOT NULL,
    content text NOT NULL,
    payload jsonb,
    created_at timestamptz NOT NULL
);

CREATE TABLE ai_generation_requests (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    user_id uuid NOT NULL REFERENCES users (id),
    conversation_id uuid REFERENCES conversations (id),
    kind text NOT NULL,
    provider text NOT NULL,
    model text NOT NULL,
    status text NOT NULL,
    error text,
    completed_at timestamptz,
    created_at timestamptz NOT NULL
);

CREATE TABLE ai_usage_records (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    request_id uuid NOT NULL REFERENCES ai_generation_requests (id),
    model text NOT NULL,
    input_tokens integer NOT NULL,
    output_tokens integer NOT NULL,
    cost_usd numeric(28,8),
    created_at timestamptz NOT NULL
);

CREATE TABLE strategy_versions (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    strategy_id uuid NOT NULL REFERENCES strategies (id),
    parent_version_id uuid REFERENCES strategy_versions (id),
    version_number integer NOT NULL,
    specification jsonb NOT NULL,
    pine_script text NOT NULL,
    code_hash text NOT NULL,
    change_summary text NOT NULL,
    ai_provider text,
    ai_model text,
    validation_status text NOT NULL,
    validation_report jsonb NOT NULL,
    user_confirmed_at timestamptz,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL,
    UNIQUE (strategy_id, version_number)
);

CREATE TABLE broker_connections (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    provider text NOT NULL,
    label text NOT NULL,
    environment text NOT NULL,
    encrypted_credentials bytea NOT NULL,
    status text NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE trading_accounts (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    broker_connection_id uuid REFERENCES broker_connections (id),
    name text NOT NULL,
    mode text NOT NULL,
    currency text NOT NULL,
    status text NOT NULL,
    entries_frozen boolean NOT NULL,
    initial_balance numeric(28,8) NOT NULL,
    cash_balance numeric(28,8) NOT NULL,
    peak_equity numeric(28,8) NOT NULL,
    commission_bps numeric(12,4) NOT NULL,
    spread_bps numeric(12,4) NOT NULL,
    slippage_bps numeric(12,4) NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE strategy_deployments (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    strategy_id uuid NOT NULL REFERENCES strategies (id),
    strategy_version_id uuid NOT NULL REFERENCES strategy_versions (id),
    account_id uuid NOT NULL REFERENCES trading_accounts (id),
    mode text NOT NULL,
    status text NOT NULL,
    symbol text NOT NULL,
    simulation_model text NOT NULL,
    order_percent numeric(12,4) NOT NULL,
    fixed_quantity numeric(28,8),
    stop_loss_pct numeric(12,4),
    take_profit_pct numeric(12,4),
    max_additions integer NOT NULL,
    last_signal_time timestamptz,
    created_by uuid NOT NULL REFERENCES users (id),
    updated_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE backtest_runs (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    strategy_version_id uuid NOT NULL REFERENCES strategy_versions (id),
    filename text NOT NULL,
    currency text,
    initial_capital numeric(28,8) NOT NULL,
    metrics jsonb NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE backtest_trades (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    backtest_run_id uuid NOT NULL REFERENCES backtest_runs (id),
    trade_number integer NOT NULL,
    direction text NOT NULL,
    entry_time timestamp NOT NULL,
    exit_time timestamp NOT NULL,
    entry_price numeric(28,8) NOT NULL,
    exit_price numeric(28,8) NOT NULL,
    quantity numeric(28,8) NOT NULL,
    net_profit numeric(28,8) NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE risk_profiles (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    account_id uuid NOT NULL UNIQUE REFERENCES trading_accounts (id),
    max_position_notional numeric(28,8) NOT NULL,
    max_risk_per_trade_pct numeric(12,4) NOT NULL,
    max_daily_trades integer NOT NULL,
    max_daily_loss numeric(28,8) NOT NULL,
    max_total_exposure numeric(28,8) NOT NULL,
    max_open_positions integer NOT NULL,
    max_symbol_exposure numeric(28,8) NOT NULL,
    max_drawdown_pct numeric(12,4) NOT NULL,
    max_signal_age_seconds integer NOT NULL,
    allowed_symbols jsonb NOT NULL,
    session_start_utc text,
    session_end_utc text,
    updated_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE webhook_events (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    deployment_id uuid NOT NULL REFERENCES strategy_deployments (id),
    event_id text NOT NULL,
    source text NOT NULL,
    status text NOT NULL,
    action text,
    symbol text,
    signal_price numeric(28,8),
    signal_time timestamptz,
    payload jsonb NOT NULL,
    timeline jsonb NOT NULL,
    duplicate_count integer NOT NULL,
    completed_at timestamptz,
    error_code text,
    error_detail text,
    created_at timestamptz NOT NULL,
    UNIQUE (deployment_id, event_id)
);

CREATE TABLE orders (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    account_id uuid NOT NULL REFERENCES trading_accounts (id),
    deployment_id uuid NOT NULL REFERENCES strategy_deployments (id),
    webhook_event_id uuid REFERENCES webhook_events (id),
    client_order_id text NOT NULL UNIQUE,
    symbol text NOT NULL,
    side text NOT NULL,
    direction text NOT NULL,
    intent text NOT NULL,
    order_type text NOT NULL,
    quantity numeric(28,8) NOT NULL,
    filled_quantity numeric(28,8) NOT NULL,
    limit_price numeric(28,8),
    reference_price numeric(28,8) NOT NULL,
    average_fill_price numeric(28,8),
    status text NOT NULL,
    reason text,
    updated_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE risk_reservations (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    account_id uuid NOT NULL REFERENCES trading_accounts (id),
    order_id uuid NOT NULL UNIQUE REFERENCES orders (id),
    symbol text NOT NULL,
    amount numeric(28,8) NOT NULL,
    status text NOT NULL,
    released_at timestamptz,
    created_at timestamptz NOT NULL
);

CREATE TABLE risk_decisions (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    account_id uuid NOT NULL REFERENCES trading_accounts (id),
    deployment_id uuid NOT NULL REFERENCES strategy_deployments (id),
    webhook_event_id uuid REFERENCES webhook_events (id),
    approved boolean NOT NULL,
    reason_code text NOT NULL,
    detail text NOT NULL,
    snapshot jsonb NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE webhook_endpoints (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    deployment_id uuid NOT NULL REFERENCES strategy_deployments (id),
    token_hash text NOT NULL UNIQUE,
    revoked_at timestamptz,
    created_at timestamptz NOT NULL
);

CREATE TABLE outbox_events (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    topic text NOT NULL,
    aggregate_id uuid NOT NULL,
    ordering_key uuid NOT NULL,
    status text NOT NULL,
    attempts integer NOT NULL,
    available_at timestamptz NOT NULL,
    processed_at timestamptz,
    last_error text,
    created_at timestamptz NOT NULL
);

CREATE TABLE order_events (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    order_id uuid NOT NULL REFERENCES orders (id),
    from_status text,
    to_status text NOT NULL,
    reason text,
    created_at timestamptz NOT NULL
);

CREATE TABLE fills (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    order_id uuid NOT NULL REFERENCES orders (id),
    price numeric(28,8) NOT NULL,
    quantity numeric(28,8) NOT NULL,
    fee numeric(28,8) NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE positions (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    account_id uuid NOT NULL REFERENCES trading_accounts (id),
    deployment_id uuid NOT NULL REFERENCES strategy_deployments (id),
    symbol text NOT NULL,
    direction text NOT NULL,
    quantity numeric(28,8) NOT NULL,
    entry_price numeric(28,8) NOT NULL,
    entry_fees numeric(28,8) NOT NULL,
    additions integer NOT NULL,
    mark_price numeric(28,8) NOT NULL,
    marked_at timestamptz NOT NULL,
    stop_loss numeric(28,8),
    take_profit numeric(28,8),
    status text NOT NULL,
    closed_at timestamptz,
    created_at timestamptz NOT NULL
);

CREATE TABLE trades (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    account_id uuid NOT NULL REFERENCES trading_accounts (id),
    deployment_id uuid NOT NULL REFERENCES strategy_deployments (id),
    position_id uuid NOT NULL REFERENCES positions (id),
    symbol text NOT NULL,
    direction text NOT NULL,
    quantity numeric(28,8) NOT NULL,
    entry_price numeric(28,8) NOT NULL,
    exit_price numeric(28,8) NOT NULL,
    fees numeric(28,8) NOT NULL,
    gross_pnl numeric(28,8) NOT NULL,
    net_pnl numeric(28,8) NOT NULL,
    return_pct numeric(12,4) NOT NULL,
    exit_reason text NOT NULL,
    opened_at timestamptz NOT NULL,
    closed_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE ledger_entries (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    account_id uuid NOT NULL REFERENCES trading_accounts (id),
    order_id uuid REFERENCES orders (id),
    kind text NOT NULL,
    amount numeric(28,8) NOT NULL,
    balance_after numeric(28,8) NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE balance_snapshots (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    account_id uuid NOT NULL REFERENCES trading_accounts (id),
    cash_balance numeric(28,8) NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE equity_snapshots (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    account_id uuid NOT NULL REFERENCES trading_accounts (id),
    cash_balance numeric(28,8) NOT NULL,
    unrealized_pnl numeric(28,8) NOT NULL,
    equity numeric(28,8) NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE notifications (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    kind text NOT NULL,
    severity text NOT NULL,
    title text NOT NULL,
    body text NOT NULL,
    read_at timestamptz,
    created_at timestamptz NOT NULL
);

CREATE TABLE audit_logs (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES workspaces (id),
    actor_user_id uuid REFERENCES users (id),
    action text NOT NULL,
    target_type text NOT NULL,
    target_id text NOT NULL,
    detail jsonb NOT NULL,
    correlation_id text,
    created_at timestamptz NOT NULL
);

CREATE TABLE system_settings (
    key text PRIMARY KEY,
    value jsonb NOT NULL,
    updated_at timestamptz NOT NULL
);

CREATE INDEX ix_workspace_members_user_id ON workspace_members (user_id);

CREATE INDEX ix_strategies_workspace_id ON strategies (workspace_id);

CREATE INDEX ix_conversations_workspace_id ON conversations (workspace_id);

CREATE INDEX ix_messages_workspace_id ON messages (workspace_id);

CREATE INDEX ix_messages_conversation_id ON messages (conversation_id);

CREATE INDEX ix_ai_generation_requests_workspace_id ON ai_generation_requests (workspace_id);

CREATE INDEX ix_ai_usage_records_workspace_id ON ai_usage_records (workspace_id);

CREATE INDEX ix_strategy_versions_workspace_id ON strategy_versions (workspace_id);

CREATE INDEX ix_broker_connections_workspace_id ON broker_connections (workspace_id);

CREATE INDEX ix_trading_accounts_workspace_id ON trading_accounts (workspace_id);

CREATE INDEX ix_strategy_deployments_workspace_id ON strategy_deployments (workspace_id);

CREATE INDEX ix_strategy_deployments_strategy_id ON strategy_deployments (strategy_id);

CREATE INDEX ix_strategy_deployments_account_id ON strategy_deployments (account_id);

CREATE INDEX ix_backtest_runs_workspace_id ON backtest_runs (workspace_id);

CREATE INDEX ix_backtest_runs_strategy_version_id ON backtest_runs (strategy_version_id);

CREATE INDEX ix_backtest_trades_workspace_id ON backtest_trades (workspace_id);

CREATE INDEX ix_backtest_trades_backtest_run_id ON backtest_trades (backtest_run_id);

CREATE INDEX ix_risk_profiles_workspace_id ON risk_profiles (workspace_id);

CREATE INDEX ix_webhook_events_workspace_id ON webhook_events (workspace_id);

CREATE INDEX ix_webhook_events_workspace_received ON webhook_events (workspace_id, created_at);

CREATE INDEX ix_orders_workspace_id ON orders (workspace_id);

CREATE INDEX ix_orders_account_id ON orders (account_id);

CREATE INDEX ix_orders_deployment_id ON orders (deployment_id);

CREATE INDEX ix_risk_reservations_workspace_id ON risk_reservations (workspace_id);

CREATE INDEX ix_risk_reservations_account_id ON risk_reservations (account_id);

CREATE INDEX ix_risk_decisions_workspace_id ON risk_decisions (workspace_id);

CREATE INDEX ix_risk_decisions_account_id ON risk_decisions (account_id);

CREATE INDEX ix_webhook_endpoints_workspace_id ON webhook_endpoints (workspace_id);

CREATE INDEX ix_webhook_endpoints_deployment_id ON webhook_endpoints (deployment_id);

CREATE INDEX ix_outbox_events_workspace_id ON outbox_events (workspace_id);

CREATE INDEX ix_outbox_events_ordering_key ON outbox_events (ordering_key);

CREATE INDEX ix_outbox_events_due ON outbox_events (status, available_at);

CREATE INDEX ix_order_events_workspace_id ON order_events (workspace_id);

CREATE INDEX ix_order_events_order_id ON order_events (order_id);

CREATE INDEX ix_fills_workspace_id ON fills (workspace_id);

CREATE INDEX ix_fills_order_id ON fills (order_id);

CREATE INDEX ix_positions_workspace_id ON positions (workspace_id);

CREATE INDEX ix_positions_account_id ON positions (account_id);

CREATE UNIQUE INDEX uq_positions_one_open_per_deployment ON positions (deployment_id) WHERE status = 'OPEN';

CREATE INDEX ix_trades_workspace_id ON trades (workspace_id);

CREATE INDEX ix_trades_account_id ON trades (account_id);

CREATE INDEX ix_trades_deployment_id ON trades (deployment_id);

CREATE INDEX ix_trades_workspace_closed ON trades (workspace_id, closed_at);

CREATE INDEX ix_ledger_entries_workspace_id ON ledger_entries (workspace_id);

CREATE INDEX ix_ledger_entries_account_id ON ledger_entries (account_id);

CREATE INDEX ix_balance_snapshots_workspace_id ON balance_snapshots (workspace_id);

CREATE INDEX ix_balance_snapshots_account_id ON balance_snapshots (account_id);

CREATE INDEX ix_equity_snapshots_workspace_id ON equity_snapshots (workspace_id);

CREATE INDEX ix_equity_snapshots_account_created ON equity_snapshots (account_id, created_at);

CREATE INDEX ix_notifications_workspace_id ON notifications (workspace_id);

CREATE INDEX ix_audit_logs_workspace_id ON audit_logs (workspace_id);

ALTER TABLE workspace_members ADD CONSTRAINT ck_workspace_members_role CHECK (role IN ('MEMBER', 'ADMIN'));

ALTER TABLE strategies ADD CONSTRAINT ck_strategies_status CHECK (status IN ('DRAFT', 'GENERATED', 'VALIDATION_REQUIRED', 'READY', 'ACTIVE', 'PAUSED', 'ARCHIVED', 'ERROR'));

ALTER TABLE strategy_versions ADD CONSTRAINT ck_strategy_versions_validation CHECK (validation_status IN ('GENERATED', 'STATIC_CHECK_PASSED', 'STATIC_CHECK_FAILED', 'TRADINGVIEW_VERIFICATION_REQUIRED', 'USER_CONFIRMED_COMPILED'));

ALTER TABLE strategy_deployments ADD CONSTRAINT ck_strategy_deployments_mode CHECK (mode IN ('PAPER', 'TESTNET', 'LIVE'));

ALTER TABLE strategy_deployments ADD CONSTRAINT ck_strategy_deployments_status CHECK (status IN ('ACTIVE', 'PAUSED', 'STOPPED'));

ALTER TABLE strategy_deployments ADD CONSTRAINT ck_strategy_deployments_sizing CHECK (order_percent > 0 AND order_percent <= 100);

ALTER TABLE trading_accounts ADD CONSTRAINT ck_trading_accounts_mode CHECK (mode IN ('PAPER', 'TESTNET', 'LIVE'));

ALTER TABLE trading_accounts ADD CONSTRAINT ck_trading_accounts_balance CHECK (initial_balance > 0);

ALTER TABLE trading_accounts ADD CONSTRAINT ck_trading_accounts_costs CHECK (commission_bps >= 0 AND spread_bps >= 0 AND slippage_bps >= 0);

ALTER TABLE orders ADD CONSTRAINT ck_orders_quantity CHECK (quantity > 0 AND filled_quantity >= 0 AND filled_quantity <= quantity);

ALTER TABLE orders ADD CONSTRAINT ck_orders_status CHECK (status IN ('CREATED', 'OPEN', 'PARTIALLY_FILLED', 'FILLED', 'CANCELLED', 'REJECTED'));

ALTER TABLE fills ADD CONSTRAINT ck_fills_positive CHECK (price > 0 AND quantity > 0 AND fee >= 0);

ALTER TABLE positions ADD CONSTRAINT ck_positions_status CHECK ((status = 'OPEN' AND quantity > 0) OR (status = 'CLOSED' AND quantity = 0));

ALTER TABLE positions ADD CONSTRAINT ck_positions_direction CHECK (direction IN ('LONG', 'SHORT'));

ALTER TABLE risk_reservations ADD CONSTRAINT ck_risk_reservations_status CHECK (status IN ('HELD', 'RELEASED') AND amount >= 0);

ALTER TABLE webhook_events ADD CONSTRAINT ck_webhook_events_status CHECK (status IN ('RECEIVED', 'VALIDATED', 'QUEUED', 'PROCESSING', 'EXECUTED', 'DUPLICATE', 'REJECTED', 'FAILED', 'RECONCILIATION_REQUIRED'));

ALTER TABLE outbox_events ADD CONSTRAINT ck_outbox_events_status CHECK (status IN ('PENDING', 'PROCESSED', 'DEAD'));

CREATE FUNCTION reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
END
$$;

CREATE TRIGGER ledger_entries_append_only BEFORE UPDATE OR DELETE ON ledger_entries FOR EACH ROW EXECUTE FUNCTION reject_change();

CREATE TRIGGER fills_append_only BEFORE UPDATE OR DELETE ON fills FOR EACH ROW EXECUTE FUNCTION reject_change();

CREATE TRIGGER trades_append_only BEFORE UPDATE OR DELETE ON trades FOR EACH ROW EXECUTE FUNCTION reject_change();

CREATE TRIGGER order_events_append_only BEFORE UPDATE OR DELETE ON order_events FOR EACH ROW EXECUTE FUNCTION reject_change();

CREATE TRIGGER risk_decisions_append_only BEFORE UPDATE OR DELETE ON risk_decisions FOR EACH ROW EXECUTE FUNCTION reject_change();

CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION reject_change();

CREATE FUNCTION protect_strategy_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE'
        OR NEW.pine_script IS DISTINCT FROM OLD.pine_script
        OR NEW.specification IS DISTINCT FROM OLD.specification
        OR NEW.code_hash IS DISTINCT FROM OLD.code_hash
        OR NEW.version_number IS DISTINCT FROM OLD.version_number
        OR NEW.strategy_id IS DISTINCT FROM OLD.strategy_id THEN
        RAISE EXCEPTION 'strategy versions are immutable';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER strategy_versions_immutable BEFORE UPDATE OR DELETE ON strategy_versions FOR EACH ROW EXECUTE FUNCTION protect_strategy_version();

ALTER TABLE strategies ENABLE ROW LEVEL SECURITY;

ALTER TABLE strategies FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON strategies
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;

ALTER TABLE conversations FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON conversations
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE messages ENABLE ROW LEVEL SECURITY;

ALTER TABLE messages FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON messages
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE ai_generation_requests ENABLE ROW LEVEL SECURITY;

ALTER TABLE ai_generation_requests FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON ai_generation_requests
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE ai_usage_records ENABLE ROW LEVEL SECURITY;

ALTER TABLE ai_usage_records FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON ai_usage_records
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE strategy_versions ENABLE ROW LEVEL SECURITY;

ALTER TABLE strategy_versions FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON strategy_versions
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE broker_connections ENABLE ROW LEVEL SECURITY;

ALTER TABLE broker_connections FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON broker_connections
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE trading_accounts ENABLE ROW LEVEL SECURITY;

ALTER TABLE trading_accounts FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON trading_accounts
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE strategy_deployments ENABLE ROW LEVEL SECURITY;

ALTER TABLE strategy_deployments FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON strategy_deployments
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE backtest_runs ENABLE ROW LEVEL SECURITY;

ALTER TABLE backtest_runs FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON backtest_runs
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE backtest_trades ENABLE ROW LEVEL SECURITY;

ALTER TABLE backtest_trades FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON backtest_trades
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE risk_profiles ENABLE ROW LEVEL SECURITY;

ALTER TABLE risk_profiles FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON risk_profiles
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE webhook_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE webhook_events FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON webhook_events
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE orders ENABLE ROW LEVEL SECURITY;

ALTER TABLE orders FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON orders
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE risk_reservations ENABLE ROW LEVEL SECURITY;

ALTER TABLE risk_reservations FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON risk_reservations
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE risk_decisions ENABLE ROW LEVEL SECURITY;

ALTER TABLE risk_decisions FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON risk_decisions
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE webhook_endpoints ENABLE ROW LEVEL SECURITY;

ALTER TABLE webhook_endpoints FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON webhook_endpoints
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE outbox_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE outbox_events FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON outbox_events
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE order_events ENABLE ROW LEVEL SECURITY;

ALTER TABLE order_events FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON order_events
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE fills ENABLE ROW LEVEL SECURITY;

ALTER TABLE fills FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON fills
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE positions ENABLE ROW LEVEL SECURITY;

ALTER TABLE positions FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON positions
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE trades ENABLE ROW LEVEL SECURITY;

ALTER TABLE trades FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON trades
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE ledger_entries ENABLE ROW LEVEL SECURITY;

ALTER TABLE ledger_entries FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON ledger_entries
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE balance_snapshots ENABLE ROW LEVEL SECURITY;

ALTER TABLE balance_snapshots FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON balance_snapshots
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE equity_snapshots ENABLE ROW LEVEL SECURITY;

ALTER TABLE equity_snapshots FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON equity_snapshots
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;

ALTER TABLE notifications FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON notifications
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);

ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;

ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON audit_logs
    USING (current_setting('app.system', true) = 'on' OR workspace_id = nullif(current_setting('app.workspace_id', true), '')::uuid);
