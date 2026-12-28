# Changelog

## 0.1.0 (unreleased)

First version of the paper-trading product.

- Strategy chat: description to specification, explicit confirmation, Pine Script v6, compiler-error fixes.
- Static Pine checks. TradingView remains the only proof that a script compiles.
- Immutable strategy versions with editing, comparison and restore.
- Paper deployments with hashed webhook tokens, token rotation, setup checks and test signals.
- TradingView webhook intake with idempotency, an outbox and ordered processing per deployment.
- Paper engine: market and limit entries, stops, targets, commission, spread, slippage and a ledger.
- Risk limits checked before every entry, plus account and global kill switches.
- Import of TradingView backtest trade lists.
- Dashboard, analytics, positions, orders, trades, webhook logs and CSV export with live updates.
- Supabase sign-in, and a demo sign-in that production refuses.

Not included: testnet or live brokers, chart screenshots in chat, email or messenger notifications.
