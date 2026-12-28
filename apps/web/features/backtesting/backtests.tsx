"use client";

import type { Backtest, BacktestDetail, Page, Strategy, StrategyVersion } from "@pineflow/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, FlaskConical } from "lucide-react";
import { useState } from "react";
import { EquityChart } from "@/components/charts/charts";
import { DataTable } from "@/components/shared/data-table";
import { EmptyState, PageHeader, QueryView } from "@/components/shared/states";
import { Pnl } from "@/components/trading/pnl";
import { Button, buttonStyles } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/form";
import { Badge, Card, CardHeader } from "@/components/ui/surface";
import { useTimezone } from "@/hooks/use-session";
import { api } from "@/lib/api";
import { dateTime, money, percent } from "@/lib/format";

export function Backtests() {
  const timezone = useTimezone();
  const [openId, setOpenId] = useState<string | null>(null);
  const query = useQuery({ queryKey: ["backtests"], queryFn: () => api.get<Page<Backtest>>("/backtests", { limit: 200 }) });
  return (
    <>
      <PageHeader title="Backtesting" description="Backtests run in TradingView. Import the trade list to keep results next to the version that produced them.">
        <a href="https://www.tradingview.com/chart/" target="_blank" rel="noreferrer" className={buttonStyles()}>Open TradingView<ExternalLink aria-hidden /></a>
      </PageHeader>
      <div className="grid gap-6 xl:grid-cols-[22rem_1fr]">
        <ImportCard onImported={setOpenId} />
        <div className="space-y-6">
          {openId && <BacktestResult id={openId} />}
          <Card>
            <CardHeader title="Imported backtests" />
            <QueryView query={query}>
              {(page) => (
                <DataTable
                  caption="Imported backtests" rows={page.items} rowKey={(row) => row.id} onRowClick={(row) => setOpenId(row.id)}
                  empty={<EmptyState icon={FlaskConical} title="No backtests yet">Export &quot;List of trades&quot; from TradingView&apos;s strategy report and import it here.</EmptyState>}
                  columns={[
                    { header: "Strategy", cell: (row) => <button type="button" className="text-accent underline" onClick={(event) => { event.stopPropagation(); setOpenId(row.id); }}>{row.strategy_name}, v{row.version_number}</button> },
                    { header: "Net profit", numeric: true, cell: (row) => <Pnl value={row.metrics.net_pnl} currency={row.currency ?? undefined} /> },
                    { header: "Trades", numeric: true, cell: (row) => row.metrics.total_trades },
                    { header: "Win rate", numeric: true, cell: (row) => percent(row.metrics.win_rate) },
                    { header: "Imported", cell: (row) => dateTime(row.created_at, timezone) },
                  ]}
                />
              )}
            </QueryView>
          </Card>
        </div>
      </div>
    </>
  );
}

function ImportCard({ onImported }: { onImported: (id: string) => void }) {
  const client = useQueryClient();
  const [strategyId, setStrategyId] = useState("");
  const strategies = useQuery({ queryKey: ["strategies", "import"], queryFn: () => api.get<Page<Strategy>>("/strategies", { limit: 200 }) });
  const versions = useQuery({ queryKey: ["strategies", strategyId, "versions"], enabled: !!strategyId, queryFn: () => api.get<StrategyVersion[]>(`/strategies/${strategyId}/versions`) });
  const upload = useMutation({
    mutationFn: (form: FormData) => api.post<BacktestDetail>("/backtests/import", form),
    onSuccess: (result) => { onImported(result.id); return client.invalidateQueries({ queryKey: ["backtests"] }); },
  });
  return (
    <Card className="self-start">
      <CardHeader title="Import results" />
      <ol className="mb-5 list-decimal space-y-1 pl-4 text-xs text-muted">
        <li>Copy a version&apos;s code into TradingView&apos;s Pine Editor and add it to a chart.</li>
        <li>Open the strategy report and check the period and settings.</li>
        <li>Export the list of trades as CSV.</li>
      </ol>
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); upload.mutate(new FormData(event.currentTarget)); }}>
        <Field label="Strategy">{(props) => <Select {...props} required value={strategyId} onChange={(event) => setStrategyId(event.target.value)}><option value="">Choose a strategy</option>{strategies.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</Select>}</Field>
        <Field label="Exact version tested">{(props) => <Select {...props} name="strategy_version_id" required disabled={!versions.data}>{versions.data?.map((item) => <option key={item.id} value={item.id}>Version {item.version_number}</option>)}</Select>}</Field>
        <Field label="Initial capital" hint="As set in the TradingView strategy properties">{(props) => <Input {...props} name="initial_capital" type="number" min="1" step="0.01" defaultValue="10000" required />}</Field>
        <Field label="CSV file" hint="List of trades, up to 5 MB">{(props) => <Input {...props} name="file" type="file" accept=".csv,text/csv" required className="h-auto py-1.5" />}</Field>
        <Button type="submit" variant="primary" className="w-full" busy={upload.isPending}>Import backtest</Button>
      </form>
    </Card>
  );
}

function BacktestResult({ id }: { id: string }) {
  const query = useQuery({ queryKey: ["backtests", id], queryFn: () => api.get<BacktestDetail>(`/backtests/${id}`) });
  return (
    <Card>
      <QueryView query={query}>
        {(run) => {
          const { metrics: m } = run;
          return (
            <>
              <CardHeader title={`${run.strategy_name}, version ${run.version_number}`} description={run.filename} action={<Badge tone="warning">Historical backtest</Badge>} />
              <dl className="mb-6 grid grid-cols-2 gap-4 sm:grid-cols-5">
                {([["Initial capital", money(run.initial_capital)], ["Net profit", <Pnl key="n" value={m.net_pnl} />], ["Return", percent(m.net_profit_pct, true)], ["Trades", m.total_trades], ["Winning", m.winning_trades], ["Losing", m.losing_trades], ["Win rate", percent(m.win_rate)], ["Profit factor", money(m.profit_factor)], ["Average trade", money(m.average_trade)], ["Max drawdown", percent(m.max_drawdown_pct)]] as const).map(([name, value]) => <div key={name}><dt className="text-xs text-muted">{name}</dt><dd className="mt-0.5 font-mono">{value}</dd></div>)}
              </dl>
              {run.equity_curve.length > 1 && <EquityChart points={run.equity_curve.map((point) => ({ time: `${point.exit_time}Z`, equity: point.equity }))} />}
              <p className="mt-3 text-xs text-muted">Recalculated from closed trades, so drawdown can be smaller than TradingView&apos;s intrabar figure. Times are shown as exported.{m.open_trades_skipped > 0 && ` ${m.open_trades_skipped} open trade was left out.`}</p>
            </>
          );
        }}
      </QueryView>
    </Card>
  );
}
