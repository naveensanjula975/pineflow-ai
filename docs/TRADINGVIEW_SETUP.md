# Connect TradingView

You need a TradingView plan that includes webhook alerts, with two-factor authentication turned on.

## 1. Make the API reachable

TradingView sends only to ports 80 and 443. For local work, open an HTTPS tunnel to port 8000, set
`WEBHOOK_PUBLIC_BASE_URL` in `.env` to its address and restart the API. The tunnel makes your local API
public, including demo sign-in, so close it when you finish.

## 2. Add the script

1. Copy the version's code from its strategy page.
2. In TradingView, open the Pine Editor, paste the code and choose **Add to chart**.
3. If it reports errors, paste them into the chat under **Fix compiler errors**.
4. If it compiles, choose **Mark as compiled in TradingView** on the strategy page.

PineFlow cannot compile Pine Script. Its checks catch common mistakes only.

## 3. Deploy

Choose **Deploy version**, then copy the webhook URL and the alert message. The URL is shown once.

## 4. Create the alert

1. Create an alert with the strategy as its condition.
2. Choose **order fills only**. Including `alert()` calls as well would send extra messages.
3. Replace the entire **Message** with the one you copied. It contains `{{strategy.order.alert_message}}`,
   which TradingView replaces with the script's signal.
4. Under **Notifications**, turn on **Webhook URL** and paste the URL.

Never put your token, password or API keys in the script or the message.

## Things to know

- An alert keeps a copy of the script and settings from when it was created. After any change, deploy the
  new version and create a new alert.
- TradingView stops an alert that fires more than 15 times in 3 minutes.
- It waits 3 seconds for an answer and retries most server errors.
- The generated scripts act on confirmed bars. On the bar where a position opens, its stop is not active yet.
- TradingView's position and PineFlow's can differ, for example after a rejected entry or a manual close.

## Signals are not arriving

| Symptom | Check |
|---|---|
| Nothing in Webhook Logs | The URL is complete, public and uses HTTPS. Look at the alert's log in TradingView |
| `INVALID_JSON` | The Message box still has its default text, or the alert includes `alert()` calls |
| `404` in the alert log | The URL was replaced or the deployment was stopped |
| Signal expired | Raise "Oldest signal accepted" in Settings, or check for delays |
| Symbol mismatch | The chart's symbol must equal the deployment's, including the exchange |
| Rejected by a risk limit | The reason is in the event. Limits are in Settings |

TradingView behaviour was checked against its documentation on 2026-12-28.
