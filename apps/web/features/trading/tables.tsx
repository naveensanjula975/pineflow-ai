"use client";

import type { Order, Page, Position, Trade } from "@pineflow/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Download, History, ListOrdered } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { DataTable, PAGE_SIZE, Pagination, type Column } from "@/components/shared/data-table";
import { EmptyState, QueryView } from "@/components/shared/states";
import { Pnl } from "@/components/trading/pnl";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { ModeBadge, Status } from "@/components/ui/surface";
import { useTimezone } from "@/hooks/use-session";
import { api } from "@/lib/api";
import { dateTime, label, percent, price, quantity, toCsv } from "@/lib/format";
import { downloadText } from "@/lib/utils";

const TRADING_KEYS = ["positions", "orders", "trades", "accounts", "analytics", "strategies"];

export function PositionTable({ strategyId, mode = "PAPER" }: { strategyId?: string; mode?: string }) {
  const client = useQueryClient();
  const timezone = useTimezone();
  const query = useQuery({ queryKey: ["positions", { strategyId, mode }], queryFn: () => api.get<Position[]>("/positions", { strategy_id: strategyId, mode }) });
  const close = useMutation({
    mutationFn: (id: string) => api.post(`/positions/${id}/close`, { confirm: true }),
    onSuccess: () => { toast.success("Simulated position closed"); return Promise.all(TRADING_KEYS.map((key) => client.invalidateQueries({ queryKey: [key] }))); },
  });
  const columns: Column<Position>[] = [
    { header: "Symbol", cell: (row) => <span className="font-medium">{row.symbol}</span> },
    { header: "Strategy", cell: (row) => row.strategy_name },
    { header: "Mode", cell: (row) => <ModeBadge mode={row.mode} /> },
    { header: "Direction", cell: (row) => label(row.direction) },
    { header: "Quantity", numeric: true, cell: (row) => quantity(row.quantity) },
    { header: "Entry", numeric: true, cell: (row) => price(row.entry_price) },
    { header: "Current", numeric: true, cell: (row) => <span title={`${row.mark_source === "MARKET" ? "Market price" : "Price of the last signal"}, ${dateTime(row.marked_at, timezone)}`}>{price(row.mark_price)}<span className="block font-sans text-xs text-muted">{row.mark_source === "MARKET" ? "Market" : "Last signal"}</span></span> },
    { header: "Stop loss", numeric: true, cell: (row) => price(row.stop_loss) },
    { header: "Take profit", numeric: true, cell: (row) => price(row.take_profit) },
    { header: "Unrealized P&L", numeric: true, cell: (row) => <Pnl value={row.unrealized_pnl} /> },
    { header: "Opened", cell: (row) => dateTime(row.opened_at, timezone) },
    {
      header: "Actions",
      cell: (row) => (
        <ConfirmDialog
          danger title={`Close ${row.symbol}?`} confirmLabel="Close position" onConfirm={() => close.mutateAsync(row.id)}
          description={`The simulator closes ${quantity(row.quantity)} at the ${row.mark_source === "MARKET" ? "current market price" : "price of the last signal"}, minus costs. TradingView won't know, so its strategy may still show an open position.`}
          trigger={(open) => <Button size="sm" variant="danger" onClick={open}>Close</Button>}
        />
      ),
    },
  ];
  return <QueryView query={query}>{(rows) => <DataTable caption="Open positions" columns={columns} rows={rows} rowKey={(row) => row.id} empty={<EmptyState icon={Activity} title="No open positions">Positions appear here when a deployed strategy receives an entry signal.</EmptyState>} />}</QueryView>;
}

export function OrderTable() {
  const client = useQueryClient();
  const timezone = useTimezone();
  const [offset, setOffset] = useState(0);
  const query = useQuery({ queryKey: ["orders", { offset }], queryFn: () => api.get<Page<Order>>("/orders", { limit: PAGE_SIZE, offset }) });
  const cancel = useMutation({ mutationFn: (id: string) => api.post(`/orders/${id}/cancel`), onSuccess: () => client.invalidateQueries({ queryKey: ["orders"] }) });
  const columns: Column<Order>[] = [
    { header: "Created", cell: (row) => dateTime(row.created_at, timezone) },
    { header: "Symbol", cell: (row) => <span className="font-medium">{row.symbol}</span> },
    { header: "Strategy", cell: (row) => row.strategy_name },
    { header: "Mode", cell: (row) => <ModeBadge mode={row.mode} /> },
    { header: "Side", cell: (row) => `${label(row.side)} (${label(row.intent).toLowerCase()})` },
    { header: "Type", cell: (row) => label(row.order_type) },
    { header: "Quantity", numeric: true, cell: (row) => quantity(row.quantity) },
    { header: "Limit", numeric: true, cell: (row) => price(row.limit_price) },
    { header: "Fill price", numeric: true, cell: (row) => price(row.average_fill_price) },
    { header: "Status", cell: (row) => <Status value={row.status} /> },
    { header: "Actions", cell: (row) => row.status === "OPEN" ? <ConfirmDialog title="Cancel this order?" description={`${row.symbol} limit order at ${price(row.limit_price)}`} confirmLabel="Cancel order" onConfirm={() => cancel.mutateAsync(row.id)} trigger={(open) => <Button size="sm" onClick={open}>Cancel</Button>} /> : null },
  ];
  return <QueryView query={query}>{(page) => <><DataTable caption="Orders" columns={columns} rows={page.items} rowKey={(row) => row.id} empty={<EmptyState icon={ListOrdered} title="No orders yet">Simulated orders appear here after a signal passes the risk checks.</EmptyState>} /><Pagination total={page.total} offset={offset} onChange={setOffset} /></>}</QueryView>;
}

interface TradeFilters { strategyId?: string; mode?: string; since?: string; until?: string }

async function exportTrades(filters: Record<string, string | undefined>) {
  const rows: Trade[] = [];
  for (;;) {
    const page = await api.get<Page<Trade>>("/trades", { ...filters, limit: 200, offset: rows.length });
    rows.push(...page.items);
    if (page.items.length === 0 || rows.length >= page.total) break;
  }
  const headers = ["Mode", "Strategy", "Symbol", "Direction", "Entry time (UTC)", "Exit time (UTC)", "Entry price", "Exit price", "Quantity", "Fees", "Net P&L", "Return %", "Exit reason"];
  downloadText("pineflow-trades.csv", toCsv(headers, rows.map((t) => [t.mode, t.strategy_name, t.symbol, t.direction, t.opened_at, t.closed_at, t.entry_price, t.exit_price, t.quantity, t.fees, t.net_pnl, t.return_pct, t.exit_reason])), "text/csv");
}

export function TradeTable({ strategyId, mode, since, until }: TradeFilters) {
  const timezone = useTimezone();
  const [offset, setOffset] = useState(0);
  const filters = { strategy_id: strategyId, mode, since, until };
  const query = useQuery({ queryKey: ["trades", filters, offset], queryFn: () => api.get<Page<Trade>>("/trades", { ...filters, limit: PAGE_SIZE, offset }) });
  const save = useMutation({ mutationFn: () => exportTrades(filters) });
  const columns: Column<Trade>[] = [
    { header: "Entry time", cell: (row) => dateTime(row.opened_at, timezone) },
    { header: "Exit time", cell: (row) => dateTime(row.closed_at, timezone) },
    { header: "Symbol", cell: (row) => <span className="font-medium">{row.symbol}</span> },
    ...(strategyId ? [] : [{ header: "Strategy", cell: (row: Trade) => row.strategy_name }]),
    { header: "Direction", cell: (row) => label(row.direction) },
    { header: "Entry price", numeric: true, cell: (row) => price(row.entry_price) },
    { header: "Exit price", numeric: true, cell: (row) => price(row.exit_price) },
    { header: "Quantity", numeric: true, cell: (row) => quantity(row.quantity) },
    { header: "Fees", numeric: true, cell: (row) => price(row.fees) },
    { header: "Net P&L", numeric: true, cell: (row) => <Pnl value={row.net_pnl} /> },
    { header: "Return", numeric: true, cell: (row) => percent(row.return_pct, true) },
    { header: "Exit reason", cell: (row) => label(row.exit_reason) },
  ];
  return (
    <QueryView query={query}>
      {(page) => (
        <>
          {page.total > 0 && <div className="mb-3 flex justify-end"><Button size="sm" busy={save.isPending} onClick={() => save.mutate()}><Download aria-hidden />Export CSV</Button></div>}
          <DataTable caption="Closed trades" columns={columns} rows={page.items} rowKey={(row) => row.id} empty={<EmptyState icon={History} title="No closed trades">Trades appear here when a simulated position closes.</EmptyState>} />
          <Pagination total={page.total} offset={offset} onChange={setOffset} />
        </>
      )}
    </QueryView>
  );
}
