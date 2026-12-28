"use client";

import type { Page, Strategy } from "@pineflow/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Layers } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { Sparkline } from "@/components/charts/charts";
import { EmptyState, PageHeader, QueryView } from "@/components/shared/states";
import { Pnl } from "@/components/trading/pnl";
import { Button, buttonStyles } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Card, ModeBadge, Status } from "@/components/ui/surface";
import { useTimezone } from "@/hooks/use-session";
import { api } from "@/lib/api";
import { dateTime, money, percent } from "@/lib/format";

export function StrategyList() {
  const [archived, setArchived] = useState(false);
  const query = useQuery({
    queryKey: ["strategies", { archived }],
    queryFn: () => api.get<Page<Strategy>>("/strategies", { include_archived: archived, limit: 200 }),
  });
  return (
    <>
      <PageHeader title="Strategies" description="Each strategy trades on its own, with its own versions and deployments.">
        <label className="flex items-center gap-2 text-muted"><input type="checkbox" className="size-4 accent-primary" checked={archived} onChange={(event) => setArchived(event.target.checked)} />Show archived</label>
      </PageHeader>
      <QueryView query={query}>
        {(page) => page.items.length === 0 ? (
          <Card><EmptyState icon={Layers} title="No strategies yet" action={<Link href="/chat" className={buttonStyles({ variant: "primary" })}>New strategy</Link>}>Describe one in the chat to create your first specification.</EmptyState></Card>
        ) : (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{page.items.map((strategy) => <StrategyCard key={strategy.id} strategy={strategy} />)}</div>
        )}
      </QueryView>
    </>
  );
}

function StrategyCard({ strategy }: { strategy: Strategy }) {
  const client = useQueryClient();
  const timezone = useTimezone();
  const act = useMutation({
    mutationFn: (action: "duplicate" | "archive" | "restore") => api.post(`/strategies/${strategy.id}/${action}`),
    onSuccess: (_result, action) => { toast.success({ duplicate: "Copy created", archive: "Strategy archived", restore: "Strategy restored" }[action]); return client.invalidateQueries({ queryKey: ["strategies"] }); },
  });
  const facts: [string, React.ReactNode][] = [
    ["Realized P&L", <Pnl key="r" value={strategy.realized_pnl} />],
    ["Unrealized P&L", <Pnl key="u" value={strategy.unrealized_pnl} />],
    ["Win rate", percent(strategy.win_rate)],
    ["Trades", strategy.trade_count],
    ["Max drawdown", money(strategy.max_drawdown)],
    ["Last signal", dateTime(strategy.last_signal_time, timezone)],
  ];
  return (
    <Card className="flex flex-col">
      <div className="flex items-start justify-between gap-3">
        <h2 className="font-semibold"><Link href={`/strategies/${strategy.id}`} className="hover:text-accent">{strategy.name}</Link></h2>
        <Status value={strategy.status} />
      </div>
      <p className="mt-1 text-xs text-muted">{[strategy.symbol, strategy.timeframe, strategy.latest_version ? `Version ${strategy.latest_version}` : "No code yet"].filter(Boolean).join(" · ")}</p>
      {strategy.modes.length > 0 && <div className="mt-2 flex gap-1">{strategy.modes.map((mode) => <ModeBadge key={mode} mode={mode} />)}</div>}
      <p className="mt-3 line-clamp-2 text-muted">{strategy.description}</p>
      <div className="my-4"><Sparkline values={strategy.sparkline} /></div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
        {facts.map(([name, value]) => <div key={name}><dt className="text-muted">{name}</dt><dd className="mt-0.5">{value}</dd></div>)}
      </dl>
      <p className="mt-3 text-xs text-muted">Created {dateTime(strategy.created_at, timezone)}</p>
      <div className="mt-auto flex flex-wrap gap-2 pt-4">
        <Link href={`/strategies/${strategy.id}`} className={buttonStyles({ size: "sm" })}>Open</Link>
        <Button size="sm" variant="ghost" busy={act.isPending} onClick={() => act.mutate("duplicate")}>Duplicate</Button>
        {strategy.status === "ARCHIVED" ? (
          <Button size="sm" variant="ghost" onClick={() => act.mutate("restore")}>Restore</Button>
        ) : (
          <ConfirmDialog
            title={`Archive ${strategy.name}?`} description="Its history is kept and you can restore it. Deployments must be stopped first." confirmLabel="Archive"
            onConfirm={() => act.mutateAsync("archive")} trigger={(open) => <Button size="sm" variant="ghost" onClick={open}>Archive</Button>}
          />
        )}
      </div>
    </Card>
  );
}
