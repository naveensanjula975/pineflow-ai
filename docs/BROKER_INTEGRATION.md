# Broker integration

**The only execution venue today is the built-in simulator.** No exchange adapter exists, no credentials are
collected, and startup fails if `ENABLE_TESTNET_TRADING` or `ENABLE_LIVE_TRADING` is on.

Binance is used only for public spot prices, without an account or a key.

## Planned: Binance Spot Testnet

An adapter should offer these operations:

| Operation | Requirement |
|---|---|
| Symbol rules | Tick size, step size and minimum value, cached |
| Place order | Uses our `client_order_id`, so a retry cannot place a second order |
| Get and cancel order | Looks up by `client_order_id` |
| Balances and open orders | For reconciliation |
| Error mapping | Rejected, retryable or **unknown** |

The unknown outcome is the hard part. After a timeout the order may or may not exist, so it must be looked up
before anything is retried, and the event becomes `RECONCILIATION_REQUIRED` until then.

Needed before the switch may be enabled:

- [ ] Credentials encrypted with `CREDENTIAL_ENCRYPTION_KEY`, never returned by the API or logged
- [ ] Keys with withdrawal permission refused
- [ ] No network call while an account row is locked
- [ ] A reconciliation job that halts entries on a mismatch
- [ ] Contract tests with recorded responses, and a separate opt-in run against the testnet

## Live trading

Out of scope. It would need everything above proven on testnet, an external security review, legal advice for
each market, step-up authentication and per-order confirmation or strict caps.
