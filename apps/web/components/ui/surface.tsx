import type { ComponentProps, ReactNode } from "react";
import { label, statusTone, type Tone } from "@/lib/format";
import { cn } from "@/lib/utils";

export const Card = ({ className, ...props }: ComponentProps<"section">) => (
  <section className={cn("rounded-xl border bg-card p-5", className)} {...props} />
);

export function CardHeader({ title, description, action }: { title: string; description?: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 className="font-semibold">{title}</h2>
        {description && <p className="mt-0.5 text-xs text-muted">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export const Skeleton = ({ className }: { className?: string }) => (
  <div aria-hidden className={cn("animate-pulse rounded-lg bg-raised", className)} />
);

const tones: Record<Tone, string> = {
  neutral: "border-line-strong/40 text-muted",
  info: "border-accent/40 text-accent",
  positive: "border-positive/40 text-positive",
  negative: "border-negative/40 text-negative-text",
  warning: "border-warning/40 text-warning",
};

export const Badge = ({ tone = "neutral", children, className }: { tone?: Tone; children: ReactNode; className?: string }) => (
  <span className={cn("inline-flex items-center rounded-md border px-1.5 py-0.5 text-xs font-medium whitespace-nowrap", tones[tone], className)}>
    {children}
  </span>
);

export const Status = ({ value }: { value: string }) => <Badge tone={statusTone(value)}>{label(value)}</Badge>;

export const ModeBadge = ({ mode }: { mode: string }) => (
  <Badge tone={mode === "LIVE" ? "negative" : "info"}>{mode === "PAPER" ? "Paper (simulated)" : label(mode)}</Badge>
);
