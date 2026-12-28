import type { Position } from "@pineflow/api-client";
import { ApiError } from "@pineflow/api-client";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DashboardView } from "@/features/dashboard/views";
import { PositionTable } from "@/features/trading/tables";
import { api } from "@/lib/api";
import { renderWithQuery } from "../render";

vi.mock("@/lib/api", () => ({ api: { get: vi.fn(), post: vi.fn() } }));
// Charts draw on a canvas, which jsdom does not have.
vi.mock("@/components/charts/charts", () => ({
  EquityChart: () => <div>equity chart</div>, DailyPnlChart: () => <div>daily chart</div>,
  CumulativePnlChart: () => null, DrawdownChart: () => null, StrategyComparisonChart: () => null,
}));

const position: Position = {
  id: "p1", strategy_id: "s1", strategy_name: "EMA", deployment_id: "d1", mode: "PAPER", symbol: "BINANCE:BTCUSDT", direction: "LONG", quantity: "0.01",
  entry_price: "90000", mark_price: "91000", marked_at: "2026-01-01T00:00:00Z", mark_source: "LAST_SIGNAL", stop_loss: "88200", take_profit: null, unrealized_pnl: "10", opened_at: "2026-01-01T00:00:00Z",
} as Position;

const responses: Record<string, unknown> = {};
beforeEach(() => {
  Object.assign(responses, {
    "/auth/me": { user: { timezone: "UTC" } },
    "/positions": [position],
    "/trades": { items: [], total: 0 },
    "/strategies": { items: [{ id: "s1", name: "EMA" }], total: 1 },
    "/analytics/equity": [], "/analytics/pnl": [],
    "/analytics/overview": {
      currency: "USDT", equity: "10010", available: "9100", realized_pnl: "-25.5", unrealized_pnl: "10", total_return_pct: "0.1", win_rate: null,
      total_trades: 0, winning_trades: 0, losing_trades: 0, active_strategies: 1, open_positions: 1, max_drawdown_pct: "0", profit_factor: null, average_trade: null,
    },
  });
  vi.mocked(api.get).mockImplementation(async (path) => {
    const value = responses[path];
    if (value instanceof Error) throw value;
    return value as never;
  });
});

describe("dashboard", () => {
  it("shows figures from the API and says when there is nothing to chart", async () => {
    renderWithQuery(<DashboardView />);
    expect(await screen.findByText("10,010.00 USDT")).toBeInTheDocument();
    expect(screen.getByText("\u221225.50")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText("Nothing to chart yet")).toHaveLength(2));
    expect(screen.queryByText("equity chart")).not.toBeInTheDocument();
  });

  it("sends the chosen strategy to the API", async () => {
    renderWithQuery(<DashboardView />);
    await screen.findByRole("option", { name: "EMA" });
    await userEvent.selectOptions(screen.getByLabelText("Strategy"), "s1");
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/analytics/overview", expect.objectContaining({ strategy_id: "s1", mode: "PAPER" })));
  });
});

describe("open positions", () => {
  it("closes only after confirmation", async () => {
    vi.mocked(api.post).mockResolvedValue(undefined);
    renderWithQuery(<PositionTable />);
    await userEvent.click(await screen.findByRole("button", { name: "Close" }));
    expect(api.post).not.toHaveBeenCalled();
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close position" }));
    expect(api.post).toHaveBeenCalledExactlyOnceWith("/positions/p1/close", { confirm: true });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("stays open when closing fails", async () => {
    vi.mocked(api.post).mockRejectedValue(new ApiError("QUOTE_STALE", "No fresh price", 409));
    renderWithQuery(<PositionTable />);
    await userEvent.click(await screen.findByRole("button", { name: "Close" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close position" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Close position" })).toBeEnabled());
  });

  it("shows the reason and reference when loading fails", async () => {
    responses["/positions"] = new ApiError("INTERNAL_ERROR", "Something went wrong", 500, null, "ref-123");
    renderWithQuery(<PositionTable />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong");
    expect(screen.getByRole("alert")).toHaveTextContent("ref-123");
  });
});
