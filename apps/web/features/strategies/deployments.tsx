"use client";

import type { Account, Deployment, DeploymentDetail, PreflightCheck, SignalAction, SignalReceipt, StrategyVersion, WebhookSetup } from "@pineflow/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, CircleX, Copy, Rocket } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { EmptyState, QueryView } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/form";
import { Card, CardHeader, ModeBadge, Status } from "@/components/ui/surface";
import { useTimezone } from "@/hooks/use-session";
import { api } from "@/lib/api";
import { dateTime, label, money } from "@/lib/format";
import { copyText } from "@/lib/utils";

const MODELS = {
  SIGNAL_PRICE: ["Signal price", "Fills start from the price in the TradingView alert. Works with any symbol. Stops only close when TradingView sends the exit alert."],
  MARKET_PRICE: ["Market price", "Fills start from the midpoint of the live Binance spot bid and ask. Stops and targets are also watched here. Stale prices reject entries and delay exits."],
} as const;

function CopyBlock({ title, text }: { title: string; text: string }) {
  return (
    <div>
      <div className="mb-1 flex items-center justify-between">
        <p className="font-medium">{title}</p>
        <Button size="sm" variant="ghost" onClick={async () => ((await copyText(text)) ? toast.success("Copied") : toast.error("Copying was blocked by the browser"))}><Copy aria-hidden />Copy</Button>
      </div>
      <pre className="max-h-44 overflow-auto rounded-lg border bg-surface p-3 font-mono text-xs whitespace-pre-wrap [overflow-wrap:anywhere]">{text}</pre>
    </div>
  );
}

function WebhookDialog({ setup, onClose }: { setup: WebhookSetup | null; onClose: () => void }) {
  return (
    <Dialog open={!!setup} onOpenChange={(open) => !open && onClose()} title="Connect TradingView" description="Copy the URL now. It contains a secret and won't be shown again." className="max-w-2xl">
      {setup && (
        <div className="space-y-5">
          <ol className="list-decimal space-y-1 pl-5 text-muted">
            <li>Turn on two-factor authentication in TradingView. Webhooks need it.</li>
            <li>Add this strategy version to your chart and create an alert on it.</li>
            <li>Choose order fills only, so each signal is sent once.</li>
            <li>Replace the whole Message box with the message below.</li>
            <li>Under Notifications, turn on Webhook URL and paste the URL.</li>
          </ol>
          <CopyBlock title="Webhook URL" text={setup.webhook_url} />
          <CopyBlock title="Alert message" text={setup.alert_message} />
          <p className="text-xs text-muted">An alert keeps the script it was created with. After you change the strategy, deploy the new version and create a new alert.</p>
        </div>
      )}
    </Dialog>
  );
}

function DeployDialog({ version, open, onClose, onCreated }: { version: StrategyVersion; open: boolean; onClose: () => void; onCreated: (setup: WebhookSetup) => void }) {
  const client = useQueryClient();
  const accounts = useQuery({ queryKey: ["accounts"], queryFn: () => api.get<Account[]>("/accounts"), enabled: open });
  const [accountId, setAccountId] = useState("");
  const [model, setModel] = useState<keyof typeof MODELS>("SIGNAL_PRICE");
  const [symbol, setSymbol] = useState(version.specification.symbols[0] ?? "");
  const [confirmed, setConfirmed] = useState(false);
  const account = accountId || accounts.data?.[0]?.id;
  const create = useMutation({
    mutationFn: () => api.post<{ deployment: Deployment; webhook: WebhookSetup }>("/deployments", { strategy_version_id: version.id, account_id: account, simulation_model: model, symbol, mode: "PAPER", confirm: true }),
    onSuccess: async ({ webhook }) => { await Promise.all(["deployments", "strategies"].map((key) => client.invalidateQueries({ queryKey: [key] }))); onClose(); onCreated(webhook); },
  });
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()} title={`Deploy version ${version.version_number} to paper trading`} description="Orders are simulated. No real money or broker is involved.">
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); create.mutate(); }}>
        <Field label="Paper account">{(props) => <Select {...props} value={account ?? ""} onChange={(event) => setAccountId(event.target.value)}>{accounts.data?.map((item) => <option key={item.id} value={item.id}>{item.name} ({money(item.cash_balance, item.currency)})</option>)}</Select>}</Field>
        <Field label="Symbol" hint="The exact TradingView symbol, including the exchange">{(props) => <Input {...props} required value={symbol} onChange={(event) => setSymbol(event.target.value.toUpperCase())} />}</Field>
        <Field label="Simulation model" hint={MODELS[model][1]}>{(props) => <Select {...props} value={model} onChange={(event) => setModel(event.target.value as keyof typeof MODELS)}>{Object.entries(MODELS).map(([key, [name]]) => <option key={key} value={key}>{name}</option>)}</Select>}</Field>
        <label className="flex items-start gap-2"><input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />I want this version to act on incoming signals with simulated funds</label>
        <Button type="submit" variant="primary" className="w-full" disabled={!confirmed || !account} busy={create.isPending}>Start paper trading</Button>
      </form>
    </Dialog>
  );
}

function TestSignalDialog({ deployment, onClose }: { deployment: DeploymentDetail | null; onClose: () => void }) {
  const [action, setAction] = useState<SignalAction>("ENTER_LONG");
  const [price, setPrice] = useState("");
  const [eventId, setEventId] = useState("");
  const send = useMutation({
    mutationFn: () => api.post<SignalReceipt>(`/deployments/${deployment?.id}/test-signal`, { action, price, event_id: eventId || null }),
    onSuccess: (receipt) => {
      if (receipt.status === "DUPLICATE") toast.warning("Duplicate signal ignored");
      else if (receipt.error_code) toast.error(`Rejected: ${label(receipt.error_code)}`);
      else toast.success("Test signal queued");
    },
  });
  return (
    <Dialog open={!!deployment} onOpenChange={(open) => !open && onClose()} title="Send a test signal" description="Uses the same checks and simulator as a real alert, and is marked as a test in the logs.">
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); send.mutate(); }}>
        <Field label="Action">{(props) => <Select {...props} value={action} onChange={(event) => setAction(event.target.value as SignalAction)}>{(["ENTER_LONG", "EXIT_LONG", "ENTER_SHORT", "EXIT_SHORT"] as const).map((key) => <option key={key} value={key}>{label(key)}</option>)}</Select>}</Field>
        <Field label="Signal price">{(props) => <Input {...props} required inputMode="decimal" pattern="[0-9]+(\.[0-9]+)?" value={price} onChange={(event) => setPrice(event.target.value)} />}</Field>
        <Field label="Event ID (optional)" hint="Send the same ID twice to check that duplicates are ignored">{(props) => <Input {...props} maxLength={120} pattern="[A-Za-z0-9._:\-]+" value={eventId} onChange={(event) => setEventId(event.target.value)} />}</Field>
        <Button type="submit" variant="primary" className="w-full" busy={send.isPending}>Send test signal</Button>
      </form>
    </Dialog>
  );
}

function PreflightDialog({ deployment, onClose }: { deployment: DeploymentDetail | null; onClose: () => void }) {
  const query = useQuery({
    queryKey: ["deployments", deployment?.id, "preflight"], enabled: !!deployment, staleTime: 0,
    queryFn: () => api.post<PreflightCheck[]>(`/deployments/${deployment?.id}/preflight`),
  });
  return (
    <Dialog open={!!deployment} onOpenChange={(open) => !open && onClose()} title="Setup check">
      <QueryView query={query}>
        {(checks) => (
          <ul className="space-y-3">
            {checks.map((check) => (
              <li key={check.name} className="flex gap-3">
                {check.passed ? <CircleCheck className="size-5 shrink-0 text-positive" aria-label="Passed" /> : <CircleX className="size-5 shrink-0 text-warning" aria-label="Needs attention" />}
                <div><p className="font-medium">{check.name}</p><p className="text-xs text-muted">{check.detail}</p></div>
              </li>
            ))}
          </ul>
        )}
      </QueryView>
    </Dialog>
  );
}

export function Deployments({ strategyId, version }: { strategyId?: string; version?: StrategyVersion }) {
  const client = useQueryClient();
  const timezone = useTimezone();
  const [deploying, setDeploying] = useState(false);
  const [webhook, setWebhook] = useState<WebhookSetup | null>(null);
  const [testing, setTesting] = useState<DeploymentDetail | null>(null);
  const [checking, setChecking] = useState<DeploymentDetail | null>(null);
  const query = useQuery({ queryKey: ["deployments", { strategyId }], queryFn: () => api.get<DeploymentDetail[]>("/deployments", { strategy_id: strategyId }) });
  const change = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "pause" | "resume" | "stop" }) => api.post(`/deployments/${id}/${action}`),
    onSuccess: () => Promise.all(["deployments", "strategies", "orders"].map((key) => client.invalidateQueries({ queryKey: [key] }))),
  });
  const rotate = useMutation({ mutationFn: (id: string) => api.post<WebhookSetup>(`/deployments/${id}/rotate-token`), onSuccess: setWebhook });
  const blocked = version?.validation_status === "STATIC_CHECK_FAILED";

  return (
    <Card>
      <CardHeader title="Paper deployments" description="A deployment always runs the version it was created with." action={version && <Button variant="primary" disabled={blocked} title={blocked ? "Fix the static check errors first" : undefined} onClick={() => setDeploying(true)}><Rocket aria-hidden />Deploy version {version.version_number}</Button>} />
      <QueryView query={query}>
        {(items) => items.length === 0 ? <EmptyState icon={Rocket} title="Not deployed yet">Deploy a strategy version to get a webhook URL and start simulated trading.</EmptyState> : (
          <ul className="divide-y">
            {items.map((item) => (
              <li key={item.id} className="flex flex-wrap items-center gap-x-4 gap-y-3 py-4 first:pt-0 last:pb-0">
                <div className="min-w-56 flex-1">
                  <p className="flex flex-wrap items-center gap-2 font-medium">{strategyId ? `Version ${item.version_number}` : `${item.strategy_name}, version ${item.version_number}`}<Status value={item.status} /><ModeBadge mode={item.mode} /></p>
                  <p className="mt-1 text-xs text-muted">{item.symbol} · {MODELS[item.simulation_model][0]} · Last signal {dateTime(item.last_signal_time, timezone)}</p>
                </div>
                {item.status !== "STOPPED" && (
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" onClick={() => setTesting(item)}>Test signal</Button>
                    <Button size="sm" variant="ghost" onClick={() => setChecking(item)}>Setup check</Button>
                    <ConfirmDialog title="Issue a new webhook URL?" description="The current URL stops working immediately. Update your TradingView alert afterwards." confirmLabel="Replace URL" onConfirm={() => rotate.mutateAsync(item.id)} trigger={(open) => <Button size="sm" variant="ghost" onClick={open}>New URL</Button>} />
                    <Button size="sm" variant="ghost" busy={change.isPending && change.variables?.id === item.id} onClick={() => change.mutate({ id: item.id, action: item.status === "ACTIVE" ? "pause" : "resume" })}>{item.status === "ACTIVE" ? "Pause entries" : "Resume"}</Button>
                    <ConfirmDialog danger title="Stop this deployment?" description="Its webhook is revoked and open limit orders are cancelled. This can't be undone. Close any open position first." confirmLabel="Stop deployment" onConfirm={() => change.mutateAsync({ id: item.id, action: "stop" })} trigger={(open) => <Button size="sm" variant="danger" onClick={open}>Stop</Button>} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </QueryView>
      {version && <DeployDialog key={version.id} version={version} open={deploying} onClose={() => setDeploying(false)} onCreated={setWebhook} />}
      <WebhookDialog setup={webhook} onClose={() => setWebhook(null)} />
      <TestSignalDialog deployment={testing} onClose={() => setTesting(null)} />
      <PreflightDialog deployment={checking} onClose={() => setChecking(null)} />
    </Card>
  );
}
