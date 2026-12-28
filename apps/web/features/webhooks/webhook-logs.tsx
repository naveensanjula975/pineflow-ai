"use client";

import type { Page, WebhookEvent, WebhookEventDetail } from "@pineflow/api-client";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Download, Webhook } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { DataTable, PAGE_SIZE, Pagination } from "@/components/shared/data-table";
import { EmptyState, PageHeader, QueryView } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input, Select } from "@/components/ui/form";
import { Badge, Card, Status } from "@/components/ui/surface";
import { useTimezone } from "@/hooks/use-session";
import { api } from "@/lib/api";
import { dateTime, label, price, toCsv } from "@/lib/format";
import { downloadText } from "@/lib/utils";
import { rangeBounds } from "@/stores/ui";

const STATUSES = ["QUEUED", "EXECUTED", "REJECTED", "DUPLICATE", "FAILED"];

const duration = (event: WebhookEvent) => {
  if (!event.completed_at) return "–";
  const ms = Date.parse(event.completed_at) - Date.parse(event.created_at);
  return ms < 1000 ? `${Math.max(0, ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
};

async function exportEvents(filters: Record<string, string | undefined>) {
  const rows: WebhookEvent[] = [];
  for (;;) {
    const page = await api.get<Page<WebhookEvent>>("/webhook-events", { ...filters, limit: 200, offset: rows.length });
    rows.push(...page.items);
    if (page.items.length === 0 || rows.length >= page.total) break;
  }
  downloadText("pineflow-webhook-events.csv", toCsv(["Received (UTC)", "Event ID", "Source", "Strategy", "Version", "Deployment", "Symbol", "Action", "Status", "Duplicates", "Reason"], rows.map((e) => [e.created_at, e.event_id, e.source, e.strategy_name, e.version_number, e.deployment_id, e.symbol, e.action, e.status, e.duplicate_count, e.error_detail])), "text/csv");
}

export function WebhookLogs() {
  const timezone = useTimezone();
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [offset, setOffset] = useState(0);
  const [openId, setOpenId] = useState<string | null>(null);
  const filters = { status, search: useDeferredValue(search), ...rangeBounds("custom", from, to) };
  const query = useQuery({ queryKey: ["webhook-events", filters, offset], queryFn: () => api.get<Page<WebhookEvent>>("/webhook-events", { ...filters, limit: PAGE_SIZE, offset }) });
  const save = useMutation({ mutationFn: () => exportEvents(filters) });
  const reset = <T,>(setter: (value: T) => void) => (value: T) => { setter(value); setOffset(0); };
  return (
    <>
      <PageHeader title="Webhook Logs" description="Every signal received, what was decided and why. To send a test signal, open a strategy's deployment.">
        <Button busy={save.isPending} onClick={() => save.mutate()}><Download aria-hidden />Export CSV</Button>
      </PageHeader>
      <Card>
        <div className="mb-4 flex flex-wrap gap-2">
          <Input type="search" aria-label="Search" placeholder="Event ID, symbol or strategy" className="w-64" value={search} onChange={(event) => reset(setSearch)(event.target.value)} />
          <Select aria-label="Status" className="w-40" value={status} onChange={(event) => reset(setStatus)(event.target.value)}><option value="">All statuses</option>{STATUSES.map((value) => <option key={value} value={value}>{value === "DUPLICATE" ? "With duplicates" : label(value)}</option>)}</Select>
          <Input type="date" aria-label="From" className="w-38" value={from} onChange={(event) => reset(setFrom)(event.target.value)} />
          <Input type="date" aria-label="To" className="w-38" value={to} onChange={(event) => reset(setTo)(event.target.value)} />
        </div>
        <QueryView query={query}>
          {(page) => (
            <>
              <DataTable
                caption="Webhook events" rows={page.items} rowKey={(row) => row.id} onRowClick={(row) => setOpenId(row.id)}
                empty={<EmptyState icon={Webhook} title="No events found">{status || search || from || to ? "Try different filters." : "Deploy a strategy, then send a test signal or connect a TradingView alert."}</EmptyState>}
                columns={[
                  { header: "Received", cell: (row) => <button type="button" className="text-accent underline" onClick={(event) => { event.stopPropagation(); setOpenId(row.id); }}>{dateTime(row.created_at, timezone)}</button> },
                  { header: "Status", cell: (row) => <span className="flex gap-1"><Status value={row.status} />{row.duplicate_count > 0 && <Badge tone="warning">{row.duplicate_count} duplicate{row.duplicate_count > 1 ? "s" : ""}</Badge>}</span> },
                  { header: "Action", cell: (row) => (row.action ? label(row.action) : "–") },
                  { header: "Symbol", cell: (row) => row.symbol ?? "–" },
                  { header: "Price", numeric: true, cell: (row) => price(row.signal_price) },
                  { header: "Strategy", cell: (row) => `${row.strategy_name}, v${row.version_number}` },
                  { header: "Source", cell: (row) => (row.source === "TEST" ? "Test" : "TradingView") },
                  { header: "Duration", numeric: true, cell: duration },
                  { header: "Reason", cell: (row) => <span className="block max-w-72 truncate" title={row.error_detail ?? undefined}>{row.error_detail ?? "–"}</span> },
                ]}
              />
              <Pagination total={page.total} offset={offset} onChange={setOffset} />
            </>
          )}
        </QueryView>
      </Card>
      <EventDialog id={openId} onClose={() => setOpenId(null)} />
    </>
  );
}

function EventDialog({ id, onClose }: { id: string | null; onClose: () => void }) {
  const timezone = useTimezone();
  const query = useQuery({ queryKey: ["webhook-events", id], enabled: !!id, queryFn: () => api.get<WebhookEventDetail>(`/webhook-events/${id}`) });
  return (
    <Dialog open={!!id} onOpenChange={(open) => !open && onClose()} title="Signal details" className="max-w-2xl">
      <QueryView query={query}>
        {(event) => (
          <div className="space-y-5">
            <p className="font-mono text-xs break-all text-muted">{event.event_id}</p>
            {event.error_code && <p className="rounded-lg border border-warning/40 p-3"><span className="font-medium">{label(event.error_code)}.</span> {event.error_detail}</p>}
            <ol className="space-y-3 border-l pl-4">{event.timeline.map((step, index) => <li key={index}><Status value={step.status} /> <span className="ml-2 text-xs text-muted">{dateTime(step.at, timezone)}</span>{step.note && <p className="mt-1 text-xs text-muted">{step.note}</p>}</li>)}</ol>
            {event.order_ids.length > 0 && <p className="text-xs text-muted">Orders: <span className="font-mono">{event.order_ids.join(", ")}</span></p>}
            <div><p className="mb-1 font-medium">Recognised fields</p><pre className="overflow-x-auto rounded-lg border bg-surface p-3 font-mono text-xs">{JSON.stringify(event.payload, null, 2)}</pre></div>
          </div>
        )}
      </QueryView>
    </Dialog>
  );
}
