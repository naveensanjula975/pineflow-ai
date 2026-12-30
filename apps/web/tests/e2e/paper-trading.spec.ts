import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const PROMPT =
  "EMA 9 and EMA 21 crossover with RSI above 50, long only above CPR, BINANCE:BTCUSDT, 15 minute chart, 10% of equity, stop loss 2%, take profit 5%";

interface Webhook { url: string; deploymentId: string; versionId: string }

/** Demo sign-in, specification, confirmation, code, and a running paper deployment. */
async function deployStrategy(page: Page): Promise<Webhook> {
  await page.goto("/login");
  const email = page.getByLabel("Demo email");
  await expect(email).toHaveValue("demo@example.com"); // Set once the page is interactive; typing earlier mixes both values.
  await email.fill(`e2e-${crypto.randomUUID()}@example.com`);
  await page.getByRole("button", { name: "Continue with demo account" }).click();
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Accept and continue" }).click();

  await page.getByRole("link", { name: "New Strategy" }).click();
  await page.getByRole("textbox", { name: "Message" }).fill(PROMPT);
  await page.getByRole("button", { name: "Send" }).click();
  await page.getByRole("button", { name: "Confirm & generate code" }).click();
  await expect(page.getByText(/Saved as version 1/)).toBeVisible();

  await page.getByRole("link", { name: "Open strategy to deploy" }).click();
  await page.getByRole("button", { name: "Deploy version 1" }).click();
  await page.getByRole("dialog").getByRole("checkbox").check();
  await page.getByRole("button", { name: "Start paper trading" }).click();

  const setup = page.getByRole("dialog", { name: "Connect TradingView" });
  await expect(setup.locator("pre").nth(1)).toContainText(/[0-9a-f]{8}-[0-9a-f]{4}-/); // allTextContents does not wait.
  const [url, message] = await setup.locator("pre").allTextContents();
  const [deploymentId, versionId] = message!.match(/[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}/g)!;
  await setup.getByRole("button", { name: "Close" }).click();
  return { url: url!, deploymentId: deploymentId!, versionId: versionId! };
}

/** The same request TradingView would send. */
async function alert(request: APIRequestContext, hook: Webhook, action: string, price: string, eventId: string): Promise<string> {
  const response = await request.post(hook.url, {
    data: {
      schema_version: 1, deployment_id: hook.deploymentId, strategy_version_id: hook.versionId, event_id: eventId,
      symbol: "BINANCE:BTCUSDT", action, signal_price: price, signal_time: new Date().toISOString(),
    },
  });
  expect(response.status()).toBe(202);
  return (await response.json()).status;
}

const rows = (page: Page, table: string) => page.getByRole("table", { name: table }).locator("tbody tr");

test("a described strategy trades on paper from entry to exit", async ({ page, request }) => {
  const hook = await deployStrategy(page);

  expect(await alert(request, hook, "ENTER_LONG", "90000", "entry")).toBe("QUEUED");
  await page.getByRole("link", { name: "Positions" }).click();
  await expect(rows(page, "Open positions")).toHaveCount(1);
  await expect(rows(page, "Open positions")).toContainText("BINANCE:BTCUSDT");

  expect(await alert(request, hook, "EXIT_LONG", "94500", "exit")).toBe("QUEUED");
  await expect(page.getByText("No open positions")).toBeVisible();
  await page.getByRole("link", { name: "Trade History" }).click();
  await expect(rows(page, "Closed trades")).toHaveCount(1);
  await expect(rows(page, "Closed trades")).toContainText("+");

  await page.getByRole("link", { name: "Dashboard" }).click();
  const realized = page.locator("dl > div").filter({ hasText: "Realized P&L" }).first();
  await expect(realized).toContainText(/\+\d+\.\d\d/);

  await page.getByRole("link", { name: "Webhook Logs" }).click();
  await expect(rows(page, "Webhook events")).toHaveCount(2);
  await expect(rows(page, "Webhook events").filter({ hasText: "Executed" })).toHaveCount(2);
});

test("a repeated alert does not create a second order", async ({ page, request }) => {
  const hook = await deployStrategy(page);
  const statuses = await Promise.all([1, 2, 3].map(() => alert(request, hook, "ENTER_LONG", "90000", "same-event")));
  expect(statuses.sort()).toEqual(["DUPLICATE", "DUPLICATE", "QUEUED"]);

  await page.getByRole("link", { name: "Webhook Logs" }).click();
  await expect(rows(page, "Webhook events")).toHaveCount(1);
  await expect(rows(page, "Webhook events")).toContainText("Executed");
  await expect(rows(page, "Webhook events")).toContainText("2 duplicates");
  await page.getByRole("link", { name: "Orders" }).click();
  await expect(rows(page, "Orders")).toHaveCount(1);
});
