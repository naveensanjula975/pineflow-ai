# Paper trading

Orders are filled by a simulator. No broker is contacted and no real money is involved.

## Simulation models

| | Signal price | Market price |
|---|---|---|
| Price source | The price in the alert | Midpoint of the live Binance spot bid and ask |
| Symbols | Any | Binance spot only |
| Stops and targets | When TradingView sends the exit | Also watched every few seconds |
| Old prices | Not applicable | Entries are rejected, exits wait for a fresh price |
| Open P&L | At the last signal's price | At the latest quote |

## Fill price

A buy pays more and a sell receives less than the reference price, by half the spread plus slippage:

```
buy  = reference × (1 + (spread / 2 + slippage) / 10,000)
sell = reference × (1 − (spread / 2 + slippage) / 10,000)
fee  = price × quantity × commission / 10,000
```

Defaults are 10 bps commission, 2 bps spread and 2 bps slippage, on 10,000 virtual USDT.

**Example.** A long entry at 100 fills at 100.03, and an exit at 110 fills at 109.967. With 9.997 units the
gross profit is 99.34, the fees are 2.10 and the net profit is 97.24.

## Accounting

- Cash changes only when a fee is charged or a profit or loss is realized.
- Open positions reserve their full entry value. There is no leverage.
- Equity is cash plus unrealized P&L.
- Every cash change is a ledger entry, and the balance equals the sum of the entries.
- Positions belong to one deployment. Two strategies on the same symbol do not affect each other.

## Risk limits

Checked before each entry, while the account is locked: kill switches, session hours, allowed symbols, signal
age, trades per day, daily loss, drawdown, order value, risk per trade, exposure in total and per symbol, open
positions and available balance.

Exits skip these limits, so a limit can never trap a position. Days start at midnight UTC.

**Risk per trade:** without a percentage stop, the whole order value counts as the amount at risk. With the
default limit of 2%, a 10% position without a percentage stop is therefore rejected. An ATR stop counts as
having none, because its distance is known only to TradingView.

## How it differs from real trading

- Orders always fill in full. Order book depth, queues and outages are not modelled.
- There are no funding costs, borrowing costs or liquidations.
- In signal-price mode a limit entry is checked only when the deployment's next entry signal arrives.
- Short positions are allowed only on perpetual symbols, which end in `.P` and use signal prices.

Paper results usually look better than real ones.
