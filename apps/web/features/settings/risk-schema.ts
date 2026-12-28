import type { RiskSettings } from "@pineflow/api-client";
import { z } from "zod";

const amount = z.string().trim().regex(/^\d+(\.\d+)?$/, "Enter a positive number").refine((value) => Number(value) > 0, "Must be above zero");
const percentage = amount.refine((value) => Number(value) <= 100, "Can't be above 100");
const whole = (low: number, high: number) =>
  z.string().trim().regex(/^\d+$/, "Enter a whole number").refine((value) => Number(value) >= low && Number(value) <= high, `Use ${low} to ${high}`);
const clock = z.string().trim().regex(/^(([01]\d|2[0-3]):[0-5]\d)?$/, "Use HH:MM");

/** Inputs stay strings so decimal amounts reach the API exactly as typed. */
export const riskSchema = z
  .object({
    max_position_notional: amount,
    max_risk_per_trade_pct: percentage,
    max_daily_trades: whole(1, 1000),
    max_daily_loss: amount,
    max_total_exposure: amount,
    max_open_positions: whole(1, 100),
    max_symbol_exposure: amount,
    max_drawdown_pct: percentage,
    max_signal_age_seconds: whole(5, 3600),
    allowed_symbols: z.string(),
    session_start_utc: clock,
    session_end_utc: clock,
  })
  .refine((value) => !value.session_start_utc === !value.session_end_utc, { path: ["session_end_utc"], message: "Set both session times or neither" });

export type RiskForm = z.infer<typeof riskSchema>;

const plain = (value: string) => (value.includes(".") ? value.replace(/\.?0+$/, "") : value);

export function toForm(settings: RiskSettings): RiskForm {
  return {
    max_position_notional: plain(settings.max_position_notional),
    max_risk_per_trade_pct: plain(settings.max_risk_per_trade_pct),
    max_daily_trades: String(settings.max_daily_trades),
    max_daily_loss: plain(settings.max_daily_loss),
    max_total_exposure: plain(settings.max_total_exposure),
    max_open_positions: String(settings.max_open_positions),
    max_symbol_exposure: plain(settings.max_symbol_exposure),
    max_drawdown_pct: plain(settings.max_drawdown_pct),
    max_signal_age_seconds: String(settings.max_signal_age_seconds),
    allowed_symbols: settings.allowed_symbols.join(", "),
    session_start_utc: settings.session_start_utc ?? "",
    session_end_utc: settings.session_end_utc ?? "",
  };
}

export function fromForm(form: RiskForm): RiskSettings {
  return {
    ...form,
    max_daily_trades: Number(form.max_daily_trades),
    max_open_positions: Number(form.max_open_positions),
    max_signal_age_seconds: Number(form.max_signal_age_seconds),
    allowed_symbols: form.allowed_symbols.split(",").map((symbol) => symbol.trim().toUpperCase()).filter(Boolean),
    session_start_utc: form.session_start_utc || null,
    session_end_utc: form.session_end_utc || null,
  };
}
