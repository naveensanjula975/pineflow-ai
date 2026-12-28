"use client";

import type { DailyPnl, DrawdownPoint, EquityPoint, Exposure, Overview, Page, Strategy, StrategyPerformance } from "@pineflow/api-client";
import { useQuery } from "@tanstack/react-query";
import { ChartLine } from "lucide-react";
import type { ReactNode } from "react";
import { CumulativePnlChart, DailyPnlChart, DrawdownChart, EquityChart, StrategyComparisonChart } from "@/components/charts/charts";
import { DataTable } from "@/components/shared/data-table";
import { EmptyState, PageHeader, QueryView } from "@/components/shared/states";
import { Pnl } from "@/components/trading/pnl";
import { Input, Select } from "@/components/ui/form";
import { Card, CardHeader, Skeleton } from "@/components/ui/surface";
import { PositionTable, TradeTable } from "@/features/trading/tables";
import { api } from "@/lib/api";
import { money, percent } from "@/lib/format";
import { rangeBounds, useUi, type Range } from "@/stores/ui";

function useFilters() {
  const { mode, strategyId, range, from, to } = useUi();
  const { since, until } = rangeBounds(range, from, to);
  return { mode, strategy_id: strategyId || undefined, since, until };
}

function useAnalytics<T>(name: string) {
  const filters = useFilters();
  return useQuery({ queryKey: ["analytics", name, filters], queryFn: () => api.get<T>(`/analytics/${name}`, filters) });
}

function Filters() {
  const { mode, strategyId, range, from, to, set } = useUi();
  const strategies = useQuery({ queryKey: ["strategies", "filter"], queryFn: () => api.get<Page<Strategy>>("/strategies", { limit: 200, include_archived: true }) });
  return (
    <>
      <Select aria-label="Strategy" className="w-44" value={strategyId} onChange={(event) => set({ strategyId: event.target.value })}>
        <option value="">All strategies</option>
        {strategies.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </Select>
      <Select aria-label="Mode" className="w-40" value={mode} onChange={(event) => set({ mode: event.target.value as typeof mode })}>
        <option value="PAPER">Paper</option><option value="TESTNET">Testnet (none yet)</option><option value="LIVE">Live (none yet)</option>
      </Select>
      <Select aria-label="Date range" className="w-36" value={range} onChange={(event) => set({ range: event.target.value as Range })}>
        <option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option><option value="all">All time</option><option value="custom">Custom</option>
      </Select>
      {range === "custom" && <><Input type="date" aria-label="From" className="w-38" max={to || undefined} value={from} onChange={(event) => set({ from: event.target.value })} /><Input type="date" aria-label="To" className="w-38" min={from || undefined} value={to} onChange={(event) => set({ to: event.target.value })} /></>}
    </>
  );
}

function Kpis() {
  const query = useAnalytics<Overview>("overview");
  return (
    <QueryView query={query} skeleton={<div className="grid grid-cols-2 gap-px lg:grid-cols-5">{Array.from({ length: 10 }, (_, index) => <Skeleton key={index} className="h-20" />)}</div>}>
      {(data) => {
        const tiles: [string, ReactNode][] = [
          ["Total equity", money(data.equity, data.currency)],
          ["Available balance", money(data.available, data.currency)],
          ["Realized P&L", <Pnl key="r" value={data.realized_pnl} />],
          ["Unrealized P&L", <Pnl key="u" value={data.unrealized_pnl} />],
          ["Total return", percent(data.total_return_pct, true)],
          ["Win rate", percent(data.win_rate)],
          ["Closed trades", data.total_trades],
          ["Active strategies", data.active_strategies],
          ["Open positions", data.open_positions],
          ["Maximum drawdown", percent(data.max_drawdown_pct)],
        ];
        return (
          <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-line sm:grid-cols-3 lg:grid-cols-5">
            {tiles.map(([name, value]) => <div key={name} className="bg-card p-4"><dt className="text-xs text-muted">{name}</dt><dd className="mt-1 font-mono text-lg tabular-nums">{value}</dd></div>)}
          </dl>
        );
      }}
    </QueryView>
  );
}

function ChartCard<T>({ title, description, name, empty, children }: { title: string; description?: string; name: string; empty: (data: T[]) => boolean; children: (data: T[]) => ReactNode }) {
  const query = useAnalytics<T[]>(name);
  return (
    <Card>
      <CardHeader title={title} description={description} />
      <QueryView query={query}>{(data) => empty(data) ? <EmptyState icon={ChartLine} title="Nothing to chart yet">Results appear after your first simulated trades in this period.</EmptyState> : children(data)}</QueryView>
    </Card>
  );
}

const EquityCard = () => <ChartCard<EquityPoint> title="Equity" description="Account level. Not filtered by strategy." name="equity" empty={(data) => data.length < 2}>{(data) => <EquityChart points={data} />}</ChartCard>;
const DailyCard = () => <ChartCard<DailyPnl> title="Daily P&L" description="Net of fees, by closing day" name="pnl" empty={(data) => data.length === 0}>{(data) => <DailyPnlChart days={data} />}</ChartCard>;

export function DashboardView() {
  const { mode, strategy_id, since, until } = useFilters();
  return (
    <>
      <PageHeader title="Dashboard" description="Simulated results from your paper accounts."><Filters /></PageHeader>
      <div className="space-y-6">
        <Kpis />
        <div className="grid gap-6 xl:grid-cols-2"><EquityCard /><DailyCard /></div>
        <Card><CardHeader title="Open positions" /><PositionTable strategyId={strategy_id} mode={mode} /></Card>
        <Card><CardHeader title="Closed trades" /><TradeTable key={JSON.stringify([mode, strategy_id, since, until])} strategyId={strategy_id} mode={mode} since={since} until={until} /></Card>
      </div>
    </>
  );
}

/** Monthly totals come from the same daily rows as the charts. */
function MonthlyTable({ days }: { days: DailyPnl[] }) {
  const cents = new Map<string, number>();
  for (const day of days) cents.set(day.day.slice(0, 7), (cents.get(day.day.slice(0, 7)) ?? 0) + Math.round(Number(day.net_pnl) * 100));
  return <DataTable caption="Monthly profit and loss" rowKey={([month]) => month} rows={[...cents].reverse()} empty={null} columns={[{ header: "Month", cell: ([month]) => month }, { header: "Net P&L", numeric: true, cell: ([, value]) => <Pnl value={String(value / 100)} /> }]} />;
}

export function AnalyticsView() {
  const overview = useAnalytics<Overview>("overview");
  return (
    <>
      <PageHeader title="Analytics" description="Performance of simulated trades, after commission, spread and slippage."><Filters /></PageHeader>
      <div className="grid gap-6 xl:grid-cols-2">
        <EquityCard />
        <ChartCard<DrawdownPoint> title="Drawdown" description="Fall from the highest equity in this period" name="drawdown" empty={(data) => data.length < 2}>{(data) => <DrawdownChart points={data} />}</ChartCard>
        <DailyCard />
        <ChartCard<DailyPnl> title="Cumulative P&L" name="pnl" empty={(data) => data.length === 0}>{(data) => <CumulativePnlChart days={data} />}</ChartCard>
        <ChartCard<StrategyPerformance> title="Strategy comparison" name="strategies" empty={(data) => data.length === 0}>
          {(data) => (
            <>
              <StrategyComparisonChart rows={data} />
              <DataTable caption="Strategy comparison" rows={data} rowKey={(row) => row.strategy_id} empty={null} columns={[{ header: "Strategy", cell: (row) => row.name }, { header: "Net P&L", numeric: true, cell: (row) => <Pnl value={row.net_pnl} /> }, { header: "Trades", numeric: true, cell: (row) => row.total_trades }, { header: "Win rate", numeric: true, cell: (row) => percent(row.win_rate) }, { header: "Profit factor", numeric: true, cell: (row) => money(row.profit_factor) }]} />
            </>
          )}
        </ChartCard>
        <ChartCard<DailyPnl> title="Monthly returns" name="pnl" empty={(data) => data.length === 0}>{(data) => <MonthlyTable days={data} />}</ChartCard>
        <Card>
          <CardHeader title="Wins and losses" />
          <QueryView query={overview}>
            {(data) => data.total_trades === 0 ? <EmptyState icon={ChartLine} title="No closed trades">Wins and losses are counted when positions close.</EmptyState> : (
              <dl className="grid grid-cols-2 gap-4">
                {([["Winning trades", data.winning_trades], ["Losing trades", data.losing_trades], ["Win rate", percent(data.win_rate)], ["Profit factor", money(data.profit_factor)], ["Average trade", data.average_trade ? <Pnl key="a" value={data.average_trade} /> : "–"]] as const).map(([name, value]) => <div key={name}><dt className="text-xs text-muted">{name}</dt><dd className="mt-1 font-mono text-lg">{value}</dd></div>)}
              </dl>
            )}
          </QueryView>
        </Card>
        <ChartCard<Exposure> title="Open exposure" description="Entry value of open positions" name="exposure" empty={(data) => data.length === 0}>{(data) => <DataTable caption="Exposure by symbol" rows={data} rowKey={(row) => row.symbol} empty={null} columns={[{ header: "Symbol", cell: (row) => row.symbol }, { header: "Value", numeric: true, cell: (row) => money(row.notional) }]} />}</ChartCard>
      </div>
    </>
  );
}
