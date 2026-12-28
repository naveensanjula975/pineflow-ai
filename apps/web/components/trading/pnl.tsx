import { signedMoney } from "@/lib/format";
import { cn } from "@/lib/utils";

/** The sign and the hidden word carry the meaning; color only supports it. */
export function Pnl({ value, currency, className }: { value: string; currency?: string; className?: string }) {
  const amount = Number(value);
  return (
    <span className={cn("font-mono tabular-nums", amount > 0 && "text-positive", amount < 0 && "text-negative-text", className)}>
      {signedMoney(value, currency)}
      <span className="sr-only">{amount > 0 ? " profit" : amount < 0 ? " loss" : " break-even"}</span>
    </span>
  );
}
