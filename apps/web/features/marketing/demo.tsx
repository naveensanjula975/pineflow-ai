"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { Badge } from "@/components/ui/surface";
import { cn } from "@/lib/utils";

const STEPS = [
  {
    name: "Describe",
    body: (
      <p className="rounded-lg bg-primary/20 p-4">Buy when EMA 9 crosses above EMA 21 and RSI is above 50, on a 15-minute chart. Stop loss 2%, take profit 5%.</p>
    ),
  },
  {
    name: "Confirm",
    body: (
      <dl className="grid grid-cols-[7rem_1fr] gap-y-2">
        {[["Entry", "EMA 9 crosses above EMA 21, and RSI is above 50"], ["Stop loss", "2%"], ["Take profit", "5%"], ["Timeframe", "15 minutes"], ["Still open", "Which symbol should this trade?"]].map(([term, value]) => (
          <div key={term} className="contents"><dt className="text-muted">{term}</dt><dd className={cn(term === "Still open" && "text-warning")}>{value}</dd></div>
        ))}
      </dl>
    ),
  },
  {
    name: "Generate",
    body: (
      <pre className="overflow-x-auto font-mono text-xs leading-6">{`//@version=6
strategy("EMA + RSI strategy", overlay = true)
fast = ta.ema(close, input.int(9, "Fast EMA"))
slow = ta.ema(close, input.int(21, "Slow EMA"))
if ta.crossover(fast, slow) and ta.rsi(close, 14) > 50
    strategy.entry("Long", strategy.long)`}</pre>
    ),
  },
  {
    name: "Forward-test",
    body: (
      <table className="w-full font-mono text-xs">
        <caption className="mb-3 text-left font-sans text-muted">Invented numbers that show the layout</caption>
        <tbody>
          {[["10:15:01", "Signal received", "ENTER_LONG"], ["10:15:01", "Risk checks", "Approved"], ["10:15:01", "Simulated fill", "0.0105 at 95,028.50"], ["10:15:01", "Commission", "\u22121.00 USDT"]].map((row) => (
            <tr key={row[1]} className="border-b last:border-0">{row.map((cell) => <td key={cell} className="py-2 pr-3">{cell}</td>)}</tr>
          ))}
        </tbody>
      </table>
    ),
  },
];

export function ProductDemo() {
  const [active, setActive] = useState(0);
  const step = STEPS[active]!;
  return (
    <div className="rounded-2xl border bg-card">
      <div className="flex items-center gap-1 overflow-x-auto border-b p-2">
        {STEPS.map(({ name }, index) => (
          <button key={name} type="button" aria-pressed={index === active} onClick={() => setActive(index)} className={cn("rounded-lg px-3 py-1.5 text-sm text-muted hover:text-text", index === active && "bg-raised font-medium text-text")}>{name}</button>
        ))}
        <Badge tone="warning" className="ml-auto">Simulated</Badge>
      </div>
      <div className="min-h-60 p-5" aria-live="polite">
        <AnimatePresence mode="wait">
          <motion.div key={step.name} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }}>{step.body}</motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
}
