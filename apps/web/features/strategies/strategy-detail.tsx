"use client";

import type { Conversation, Strategy, StrategyVersion } from "@pineflow/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, MessageSquare } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { PageHeader, QueryView } from "@/components/shared/states";
import { Pnl } from "@/components/trading/pnl";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/form";
import { Card, CardHeader, Status } from "@/components/ui/surface";
import { TradeTable } from "@/features/trading/tables";
import { useTimezone } from "@/hooks/use-session";
import { api } from "@/lib/api";
import { dateTime, percent } from "@/lib/format";
import { copyText, downloadText } from "@/lib/utils";
import { CodeDiff, Findings, PineEditor } from "./code-view";
import { Deployments } from "./deployments";

export function StrategyDetail({ id }: { id: string }) {
  const router = useRouter();
  const strategy = useQuery({ queryKey: ["strategies", id], queryFn: () => api.get<Strategy>(`/strategies/${id}`) });
  const versions = useQuery({ queryKey: ["strategies", id, "versions"], queryFn: () => api.get<StrategyVersion[]>(`/strategies/${id}/versions`) });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selected = versions.data?.find((version) => version.id === selectedId) ?? versions.data?.[0];
  const refine = useMutation({
    mutationFn: () => api.post<Conversation>("/conversations", { title: strategy.data?.name.slice(0, 120), strategy_id: id }),
    onSuccess: (conversation) => router.push(`/chat?c=${conversation.id}`),
  });
  return (
    <QueryView query={strategy}>
      {(data) => (
        <>
          <PageHeader title={data.name} description={data.description}>
            <Status value={data.status} />
            <Button busy={refine.isPending} onClick={() => refine.mutate()}><MessageSquare aria-hidden />Change in chat</Button>
          </PageHeader>
          <dl className="mb-6 flex flex-wrap gap-x-10 gap-y-3">
            {([["Realized P&L", <Pnl key="r" value={data.realized_pnl} />], ["Unrealized P&L", <Pnl key="u" value={data.unrealized_pnl} />], ["Win rate", percent(data.win_rate)], ["Closed trades", data.trade_count]] as const).map(([name, value]) => <div key={name}><dt className="text-xs text-muted">{name}</dt><dd className="mt-0.5 font-mono text-lg">{value}</dd></div>)}
          </dl>
          <div className="space-y-6">
            <Deployments strategyId={id} version={selected} />
            {selected && versions.data && <Versions key={selected.id} versions={versions.data} selected={selected} onSelect={setSelectedId} />}
            <Card><CardHeader title="Trade history" description="Simulated trades from this strategy's deployments" /><TradeTable strategyId={id} /></Card>
          </div>
        </>
      )}
    </QueryView>
  );
}

function Versions({ versions, selected, onSelect }: { versions: StrategyVersion[]; selected: StrategyVersion; onSelect: (id: string) => void }) {
  const client = useQueryClient();
  const timezone = useTimezone();
  const [code, setCode] = useState(selected.pine_script);
  const [summary, setSummary] = useState("");
  const [compareId, setCompareId] = useState("");
  const other = versions.find((version) => version.id === compareId);
  const edited = code !== selected.pine_script;
  const latest = versions[0]?.id === selected.id;
  const refresh = () => client.invalidateQueries({ queryKey: ["strategies"] });
  const save = useMutation({
    mutationFn: (body: { pine_script?: string; change_summary: string }) => api.post<StrategyVersion>(`/strategies/${selected.strategy_id}/versions`, { parent_version_id: selected.id, ...body }),
    onSuccess: async (version) => { await refresh(); onSelect(version.id); toast.success(`Version ${version.version_number} saved. Running deployments are unchanged.`); },
  });
  const confirm = useMutation({
    mutationFn: () => api.post(`/strategies/${selected.strategy_id}/versions/${selected.id}/confirm-compiled`),
    onSuccess: refresh,
  });
  return (
    <Card>
      <CardHeader
        title="Code and versions" description={`${selected.change_summary} · ${dateTime(selected.created_at, timezone)}${selected.ai_provider ? ` · ${selected.ai_provider === "mock" ? "Mock AI" : selected.ai_model}` : ""}`}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <Status value={selected.validation_status} />
            <Select aria-label="Version" className="w-32" value={selected.id} onChange={(event) => onSelect(event.target.value)}>{versions.map((version) => <option key={version.id} value={version.id}>Version {version.version_number}</option>)}</Select>
            <Button size="icon" variant="ghost" aria-label="Copy code" onClick={async () => ((await copyText(selected.pine_script)) ? toast.success("Code copied") : toast.error("Copying was blocked by the browser"))}><Copy /></Button>
            <Button size="icon" variant="ghost" aria-label="Download .pine file" onClick={() => downloadText(`strategy-v${selected.version_number}.pine`, selected.pine_script)}><Download /></Button>
          </div>
        }
      />
      <div className="overflow-hidden rounded-lg border"><PineEditor value={code} onChange={setCode} height="28rem" /></div>
      <div className="mt-4 grid gap-6 lg:grid-cols-2">
        <div className="space-y-4">
          <Findings findings={selected.validation_report} />
          {selected.validation_status === "TRADINGVIEW_VERIFICATION_REQUIRED" && (
            <ConfirmDialog title="Did this version compile?" description="Confirm only if you pasted this exact version into TradingView's Pine Editor and it was added to a chart without errors." confirmLabel="Yes, it compiled" onConfirm={() => confirm.mutateAsync()} trigger={(open) => <Button onClick={open}>Mark as compiled in TradingView</Button>} />
          )}
          {!latest && <Button busy={save.isPending} onClick={() => save.mutate({ change_summary: `Restored from version ${selected.version_number}` })}>Restore as a new version</Button>}
        </div>
        {edited && (
          <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); save.mutate({ pine_script: code, change_summary: summary }); }}>
            <Field label="What did you change?" hint="Saved as a new version. The specification is carried over unchanged.">{(props) => <Input {...props} required maxLength={2000} value={summary} onChange={(event) => setSummary(event.target.value)} />}</Field>
            <div className="flex gap-2"><Button type="submit" variant="primary" busy={save.isPending}>Save as new version</Button><Button variant="ghost" onClick={() => setCode(selected.pine_script)}>Discard edits</Button></div>
          </form>
        )}
      </div>
      {versions.length > 1 && (
        <div className="mt-6 space-y-3 border-t pt-5">
          <Field label={`Compare version ${selected.version_number} with`}>{(props) => <Select {...props} className="max-w-56" value={compareId} onChange={(event) => setCompareId(event.target.value)}><option value="">Choose a version</option>{versions.filter((version) => version.id !== selected.id).map((version) => <option key={version.id} value={version.id}>Version {version.version_number}</option>)}</Select>}</Field>
          {other && <CodeDiff before={other.pine_script} after={selected.pine_script} />}
        </div>
      )}
    </Card>
  );
}
