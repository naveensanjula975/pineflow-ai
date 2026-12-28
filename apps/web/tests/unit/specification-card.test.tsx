import type { Specification } from "@pineflow/api-client";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { SpecificationCard } from "@/features/ai-chat/specification-card";

const specification: Specification = {
  name: "EMA crossover", description: "Test", market_type: "SPOT", symbols: ["BINANCE:BTCUSDT"], exchange: "BINANCE", timeframe: "15", direction: "LONG",
  indicators: [{ id: "fast", type: "EMA", timeframe: null, parameters: [{ name: "length", value: "9" }] }],
  entry_rules: [{ direction: "LONG", conditions: [{ description: "EMA 9 crosses above EMA 21" }] }], exit_rules: [],
  stop_loss: { type: "PERCENT", value: "2" }, take_profit: { type: "NONE", value: null }, position_sizing: { type: "PERCENT_EQUITY", value: "10" },
  max_positions: 1, pyramiding: 0, session: null, timezone: "UTC", commission_percent: "0.1", slippage_ticks: 2, execution_assumptions: [], unresolved_questions: [],
};

function setup(changes: Partial<Specification> = {}, current = true) {
  const handlers = { onConfirm: vi.fn(), onRequestChanges: vi.fn(), onRegenerate: vi.fn(), onSaveDraft: vi.fn() };
  render(<SpecificationCard specification={{ ...specification, ...changes }} current={current} busy={false} {...handlers} />);
  return handlers;
}
const confirm = () => screen.getByRole("button", { name: "Confirm & generate code" });

describe("SpecificationCard", () => {
  it("shows the rules and runs each action", async () => {
    const handlers = setup();
    expect(screen.getByText("EMA 9 crosses above EMA 21")).toBeInTheDocument();
    expect(screen.getByText("2%")).toBeInTheDocument();
    await userEvent.click(confirm());
    await userEvent.click(screen.getByRole("button", { name: "Request changes" }));
    await userEvent.click(screen.getByRole("button", { name: "Save draft" }));
    await userEvent.click(screen.getByRole("button", { name: "Regenerate" }));
    expect(handlers.onConfirm).toHaveBeenCalledWith(false);
    for (const handler of Object.values(handlers)) expect(handler).toHaveBeenCalledOnce();
  });

  it("needs the assumptions accepted while questions are open", async () => {
    const { onConfirm } = setup({ unresolved_questions: ["Which symbol?"] });
    expect(confirm()).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.click(confirm());
    expect(onConfirm).toHaveBeenCalledWith(true);
  });

  it("can't generate code without an entry rule", () => {
    setup({ entry_rules: [], unresolved_questions: ["What is the entry?"] });
    expect(confirm()).toBeDisabled();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("offers no actions on an older specification", () => {
    setup({}, false);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
