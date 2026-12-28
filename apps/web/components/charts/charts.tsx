"use client";

import type { DailyPnl, DrawdownPoint, EquityPoint, StrategyPerformance } from "@pineflow/api-client";
import { AreaSeries, ColorType, createChart, type UTCTimestamp } from "lightweight-charts";
import { useEffect, useRef, type ReactNode } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { money, percent, signedMoney } from "@/lib/format";

const token = (name: string) => `var(--color-${name})`;
const axis = { stroke: token("muted"), fontSize: 11, tickLine: false, axisLine: false } as const;
const compact = (value: number) => new Intl.NumberFormat("en-US", { notation: "compact" }).format(value);
const shortDay = (day: string) => new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(day));

interface TipProps { active?: boolean; label?: string | number; payload?: readonly { value?: unknown }[] }

function tip(format: (value: string) => string, title: (label: string) => string = String) {
  return function Tip({ active, label, payload }: TipProps) {
    if (!active || !payload?.[0]) return null;
    return (
      <div className="rounded-lg border bg-raised px-3 py-2 text-xs shadow-lg">
        <p className="text-muted">{title(String(label))}</p>
        <p className="mt-0.5 font-mono font-medium">{format(String(payload[0].value))}</p>
      </div>
    );
  };
}

function Frame({ label, height = 240, children }: { label: string; height?: number; children: ReactNode }) {
  return <div role="img" aria-label={label} style={{ height }}>{children}</div>;
}

/** Account equity over time. The canvas needs literal colors, so they are read from the theme. */
export function EquityChart({ points, height = 280 }: { points: EquityPoint[]; height?: number }) {
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!container.current) return;
    const theme = getComputedStyle(document.documentElement);
    const color = (name: string) => theme.getPropertyValue(`--color-${name}`).trim();
    const chart = createChart(container.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: color("muted"), fontSize: 11 },
      grid: { vertLines: { visible: false }, horzLines: { color: color("line") } },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false, timeVisible: true },
    });
    const series = chart.addSeries(AreaSeries, {
      lineColor: color("accent"), topColor: `${color("accent")}33`, bottomColor: `${color("accent")}00`, lineWidth: 2,
    });
    // The library needs strictly increasing seconds; keep the last point in each second.
    const bySecond = new Map(points.map((point) => [Math.floor(Date.parse(point.time) / 1000), Number(point.equity)]));
    series.setData([...bySecond].sort(([a], [b]) => a - b).map(([time, value]) => ({ time: time as UTCTimestamp, value })));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [points]);
  const first = points[0];
  const last = points.at(-1);
  return <div ref={container} role="img" style={{ height }} aria-label={first && last ? `Equity from ${money(first.equity)} to ${money(last.equity)}` : "Equity"} />;
}

export function DailyPnlChart({ days }: { days: DailyPnl[] }) {
  const data = days.map((day) => ({ day: day.day, value: Number(day.net_pnl) }));
  return (
    <Frame label={`Net profit and loss for ${days.length} days`}>
      <ResponsiveContainer>
        <BarChart data={data} margin={{ left: -12 }}>
          <CartesianGrid vertical={false} stroke={token("line")} />
          <XAxis dataKey="day" tickFormatter={shortDay} minTickGap={24} {...axis} />
          <YAxis tickFormatter={compact} {...axis} />
          <Tooltip cursor={{ fill: token("raised") }} content={tip(signedMoney, shortDay)} />
          <ReferenceLine y={0} stroke={token("line-strong")} />
          <Bar dataKey="value" maxBarSize={24} radius={[4, 4, 0, 0]}>
            {data.map((entry) => <Cell key={entry.day} fill={token(entry.value < 0 ? "negative" : "positive")} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </Frame>
  );
}

export function CumulativePnlChart({ days }: { days: DailyPnl[] }) {
  return (
    <Frame label={`Cumulative profit and loss, now ${signedMoney(days.at(-1)?.cumulative ?? "0")}`}>
      <ResponsiveContainer>
        <AreaChart data={days.map((day) => ({ day: day.day, value: Number(day.cumulative) }))} margin={{ left: -12 }}>
          <CartesianGrid vertical={false} stroke={token("line")} />
          <XAxis dataKey="day" tickFormatter={shortDay} minTickGap={24} {...axis} />
          <YAxis tickFormatter={compact} {...axis} />
          <Tooltip content={tip(signedMoney, shortDay)} />
          <ReferenceLine y={0} stroke={token("line-strong")} />
          <Area dataKey="value" stroke={token("accent")} strokeWidth={2} fill={token("accent")} fillOpacity={0.12} />
        </AreaChart>
      </ResponsiveContainer>
    </Frame>
  );
}

export function DrawdownChart({ points }: { points: DrawdownPoint[] }) {
  const data = points.map((point) => ({ time: point.time, value: -Number(point.drawdown_pct) }));
  const day = (time: string) => shortDay(time);
  return (
    <Frame label="Drawdown from peak equity, in percent">
      <ResponsiveContainer>
        <AreaChart data={data} margin={{ left: -12 }}>
          <CartesianGrid vertical={false} stroke={token("line")} />
          <XAxis dataKey="time" tickFormatter={day} minTickGap={32} {...axis} />
          <YAxis tickFormatter={(value: number) => `${value.toFixed(1)}%`} domain={["auto", 0]} {...axis} />
          <Tooltip content={tip((value) => percent(value), day)} />
          <Area dataKey="value" stroke={token("negative")} strokeWidth={2} fill={token("negative")} fillOpacity={0.12} />
        </AreaChart>
      </ResponsiveContainer>
    </Frame>
  );
}

export function StrategyComparisonChart({ rows }: { rows: StrategyPerformance[] }) {
  const data = rows.map((row) => ({ name: row.name, value: Number(row.net_pnl) }));
  return (
    <Frame label="Net profit and loss by strategy" height={Math.max(120, data.length * 44 + 40)}>
      <ResponsiveContainer>
        <BarChart data={data} layout="vertical">
          <CartesianGrid horizontal={false} stroke={token("line")} />
          <XAxis type="number" tickFormatter={compact} {...axis} />
          <YAxis type="category" dataKey="name" width={150} {...axis} />
          <Tooltip cursor={{ fill: token("raised") }} content={tip(signedMoney)} />
          <ReferenceLine x={0} stroke={token("line-strong")} />
          <Bar dataKey="value" maxBarSize={20} radius={[0, 4, 4, 0]}>
            {data.map((entry) => <Cell key={entry.name} fill={token(entry.value < 0 ? "negative" : "positive")} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </Frame>
  );
}

export function Sparkline({ values }: { values: string[] }) {
  if (values.length < 2) return <p className="flex h-10 items-center text-xs text-muted">Not enough trades to chart</p>;
  const numbers = [0, ...values.map(Number)];
  const low = Math.min(...numbers);
  const span = Math.max(...numbers) - low || 1;
  const path = numbers.map((value, index) => `${(index / (numbers.length - 1)) * 100},${36 - ((value - low) / span) * 32}`).join(" ");
  return (
    <svg viewBox="0 0 100 40" preserveAspectRatio="none" className="h-10 w-full" role="img" aria-label={`Cumulative P&L over ${values.length} trades`}>
      <polyline points={path} fill="none" stroke={token("accent")} strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  );
}
