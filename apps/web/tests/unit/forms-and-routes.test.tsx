import type { RiskSettings } from "@pineflow/api-client";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "@/components/layout/app-shell";
import { SignInForm } from "@/features/auth/auth-forms";
import { RiskLimitsForm } from "@/features/settings/settings";
import { api } from "@/lib/api";
import { getToken, safeNext } from "@/lib/auth";
import { renderWithQuery } from "../render";

const replace = vi.hoisted(() => vi.fn());
const router = vi.hoisted(() => ({ replace: null as unknown, push: () => {} }));
router.replace = replace;
vi.mock("next/navigation", () => ({ useRouter: () => router, usePathname: () => "/orders", useSearchParams: () => new URLSearchParams("next=/orders") }));
vi.mock("@/hooks/use-live-updates", () => ({ useLiveUpdates: () => "live" }));
vi.mock("@/lib/api", () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }));
vi.mock("@/lib/auth", async (original) => ({ ...(await original<object>()), demoEnabled: true, supabase: null, getToken: vi.fn() }));

// Braces matter: Vitest runs a function returned from beforeEach as cleanup, and a mock is a function.
beforeEach(() => {
  vi.mocked(api.get).mockReturnValue(new Promise(() => {}));
});

describe("protected routes", () => {
  it("sends signed-out visitors to sign-in and shows nothing", async () => {
    vi.mocked(getToken).mockResolvedValue(null);
    renderWithQuery(<AppShell>secret page</AppShell>);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login?next=%2Forders"));
    expect(screen.queryByText("secret page")).not.toBeInTheDocument();
  });

  it("asks a new user to accept the risk disclosure first", async () => {
    vi.mocked(getToken).mockResolvedValue("token");
    vi.mocked(api.get).mockImplementation((path) =>
      path === "/auth/me" ? Promise.resolve({ user: { email: "a@example.com", timezone: "UTC", risk_disclosure_accepted_at: null }, workspace_id: "w" } as never) : new Promise(() => {}),
    );
    renderWithQuery(<AppShell>secret page</AppShell>);
    expect(await screen.findByRole("button", { name: "Accept and continue" })).toBeDisabled();
    expect(screen.queryByText("secret page")).not.toBeInTheDocument();
  });

  it("only returns to paths on this site", () => {
    expect(safeNext("/orders?x=1")).toBe("/orders?x=1");
    for (const bad of ["//evil.example", "/\\evil.example", "https://evil.example", null]) expect(safeNext(bad)).toBe("/dashboard");
  });
});

describe("demo sign-in", () => {
  it("rejects an invalid email before calling the API", async () => {
    renderWithQuery(<SignInForm mode="login" />);
    const email = screen.getByLabelText("Demo email");
    await userEvent.clear(email);
    await userEvent.type(email, "nope");
    await userEvent.click(screen.getByRole("button", { name: "Continue with demo account" }));
    expect(await screen.findByText("Enter a valid email address")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
  });

  it("returns to the requested page", async () => {
    vi.mocked(api.post).mockResolvedValue({ access_token: "t" });
    renderWithQuery(<SignInForm mode="login" />);
    await userEvent.click(screen.getByRole("button", { name: "Continue with demo account" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/orders"));
  });
});

describe("risk limits", () => {
  const settings: RiskSettings = {
    max_position_notional: "2500.00000000", max_risk_per_trade_pct: "2.0000", max_daily_trades: 20, max_daily_loss: "500", max_total_exposure: "10000",
    max_open_positions: 5, max_symbol_exposure: "5000", max_drawdown_pct: "20", max_signal_age_seconds: 60, allowed_symbols: [], session_start_utc: null, session_end_utc: null,
  };

  it("sends decimal amounts exactly as typed", async () => {
    vi.mocked(api.put).mockResolvedValue(settings);
    renderWithQuery(<RiskLimitsForm accountId="a1" settings={settings} />);
    const field = screen.getByLabelText("Largest order value");
    expect(field).toHaveValue("2500");
    await userEvent.clear(field);
    await userEvent.type(field, "1234.10");
    await userEvent.type(screen.getByLabelText("Allowed symbols"), "binance:btcusdt, ");
    await userEvent.click(screen.getByRole("button", { name: "Save risk limits" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith("/risk/settings?account_id=a1", expect.objectContaining({ max_position_notional: "1234.10", max_daily_trades: 20, allowed_symbols: ["BINANCE:BTCUSDT"], session_start_utc: null })));
  });

  it("blocks invalid limits", async () => {
    renderWithQuery(<RiskLimitsForm accountId="a1" settings={settings} />);
    await userEvent.clear(screen.getByLabelText("Risk per trade (%)"));
    await userEvent.type(screen.getByLabelText("Risk per trade (%)"), "101");
    await userEvent.type(screen.getByLabelText("Session start (UTC)"), "09:00");
    await userEvent.click(screen.getByRole("button", { name: "Save risk limits" }));
    expect(await screen.findByText("Can't be above 100")).toBeInTheDocument();
    expect(api.put).not.toHaveBeenCalled();
  });
});
