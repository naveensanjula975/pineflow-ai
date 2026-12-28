"use client";

import type { Specification } from "@pineflow/api-client";
import { useId, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/surface";
import { label } from "@/lib/format";

interface Props {
  specification: Specification;
  current: boolean;
  busy: boolean;
  onConfirm: (acknowledged: boolean) => void;
  onRequestChanges: () => void;
  onRegenerate: () => void;
  onSaveDraft?: () => void;
}

const protective = (rule: Specification["stop_loss"]) =>
  rule.type === "NONE" ? "Not set" : rule.type === "PERCENT" ? `${rule.value}%` : `${rule.value} × ATR`;

function rules(items: Specification["entry_rules"], none: string): ReactNode {
  if (items.length === 0) return none;
  return items.map((rule, index) => (
    <div key={index}><span className="font-medium">{label(rule.direction)}:</span> {rule.conditions.map((condition) => condition.description).join(" and ")}</div>
  ));
}

export function SpecificationCard({ specification: spec, current, busy, onConfirm, onRequestChanges, onRegenerate, onSaveDraft }: Props) {
  const [accepted, setAccepted] = useState(false);
  const id = useId();
  const questions = spec.unresolved_questions;
  const missingEntry = spec.entry_rules.length === 0;
  const rows: [string, ReactNode][] = [
    ["Market", `${label(spec.market_type)}, ${spec.symbols.join(", ")}`],
    ["Exchange", spec.exchange],
    ["Timeframe", spec.timeframe],
    ["Direction", spec.direction === "BOTH" ? "Long and short" : `${label(spec.direction)} only`],
    ["Indicators", spec.indicators.map((i) => `${i.type}${i.parameters.length ? ` (${i.parameters.map((p) => p.value).join(", ")})` : ""}${i.timeframe ? ` on ${i.timeframe}` : ""}`).join(", ") || "None"],
    ["Entry", rules(spec.entry_rules, "Not defined")],
    ["Exit", rules(spec.exit_rules, "Stop loss or take profit only")],
    ["Stop loss", protective(spec.stop_loss)],
    ["Take profit", protective(spec.take_profit)],
    ["Position size", spec.position_sizing.type === "PERCENT_EQUITY" ? `${spec.position_sizing.value}% of equity` : `${spec.position_sizing.value} units`],
    ["Maximum positions", String(spec.max_positions)],
    ["Pyramiding", spec.pyramiding ? `Up to ${spec.pyramiding} additions` : "Off"],
    ["Session", spec.session ? `${spec.session} ${spec.timezone}` : `Any time (${spec.timezone})`],
    ["Costs", `${spec.commission_percent}% commission, ${spec.slippage_ticks} ticks slippage`],
    ["Webhook", "Order-fill alerts, one message per entry and exit"],
  ];

  return (
    <article aria-labelledby={`${id}-title`} className="rounded-xl border bg-card">
      <header className="flex items-start justify-between gap-3 border-b p-4">
        <div><h3 id={`${id}-title`} className="font-semibold">{spec.name}</h3><p className="mt-1 line-clamp-2 text-xs text-muted">{spec.description}</p></div>
        <Badge tone={questions.length ? "warning" : "positive"}>{questions.length ? `${questions.length} open` : "Complete"}</Badge>
      </header>
      <dl className="grid grid-cols-[8.5rem_1fr] gap-x-3 gap-y-2 p-4 text-sm">
        {rows.map(([term, value]) => <div key={term} className="contents"><dt className="text-muted">{term}</dt><dd>{value}</dd></div>)}
      </dl>
      {spec.execution_assumptions.length > 0 && (
        <details className="border-t px-4 py-3 text-xs text-muted">
          <summary className="cursor-pointer">Execution assumptions</summary>
          <ul className="mt-2 list-disc space-y-1 pl-4">{spec.execution_assumptions.map((text) => <li key={text}>{text}</li>)}</ul>
        </details>
      )}
      {questions.length > 0 && (
        <div className="border-t p-4">
          <p className="font-medium text-warning">Open questions</p>
          <ul className="mt-2 list-disc space-y-1 pl-4">{questions.map((text) => <li key={text}>{text}</li>)}</ul>
          {current && !missingEntry && (
            <label className="mt-3 flex items-start gap-2 text-muted">
              <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={accepted} onChange={(event) => setAccepted(event.target.checked)} />
              Use the assumptions above instead of answering
            </label>
          )}
        </div>
      )}
      {current && (
        <footer className="flex flex-wrap gap-2 border-t p-4">
          <Button variant="primary" busy={busy} disabled={missingEntry || (questions.length > 0 && !accepted)} onClick={() => onConfirm(accepted)}>Confirm &amp; generate code</Button>
          <Button onClick={onRequestChanges}>Request changes</Button>
          {onSaveDraft && <Button disabled={busy} onClick={onSaveDraft}>Save draft</Button>}
          <Button variant="ghost" disabled={busy} onClick={onRegenerate}>Regenerate</Button>
        </footer>
      )}
    </article>
  );
}
