"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { Account, Broker, Notification, Page, Profile, RiskSettings } from "@pineflow/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { PAGE_SIZE, Pagination } from "@/components/shared/data-table";
import { EmptyState, PageHeader, QueryView } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/form";
import { Badge, Card, CardHeader } from "@/components/ui/surface";
import { useMe, useTimezone } from "@/hooks/use-session";
import { api } from "@/lib/api";
import { dateTime, label } from "@/lib/format";
import { cn } from "@/lib/utils";
import { fromForm, riskSchema, toForm, type RiskForm } from "./risk-schema";

export function SettingsView() {
  const me = useMe();
  const accounts = useQuery({ queryKey: ["accounts"], queryFn: () => api.get<Account[]>("/accounts") });
  const [chosen, setChosen] = useState("");
  const accountId = chosen || accounts.data?.[0]?.id;
  const risk = useQuery({ queryKey: ["risk", "settings", accountId], enabled: !!accountId, queryFn: () => api.get<RiskSettings>("/risk/settings", { account_id: accountId }) });
  return (
    <>
      <PageHeader title="Settings" />
      <div className="grid items-start gap-6 xl:grid-cols-[22rem_1fr]">
        {me.data && <ProfileCard profile={me.data.user} />}
        <Card>
          <CardHeader title="Risk limits" description="Checked before every entry. Exits are never blocked by these limits." action={<Select aria-label="Account" className="w-52" value={accountId ?? ""} onChange={(event) => setChosen(event.target.value)}>{accounts.data?.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</Select>} />
          <QueryView query={risk}>{(settings) => accountId && <RiskLimitsForm key={accountId} accountId={accountId} settings={settings} />}</QueryView>
        </Card>
      </div>
    </>
  );
}

function ProfileCard({ profile }: { profile: Profile }) {
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: (form: FormData) => api.patch<Profile>("/users/profile", Object.fromEntries(form)),
    onSuccess: () => { toast.success("Profile saved"); return client.invalidateQueries({ queryKey: ["me"] }); },
  });
  return (
    <Card>
      <CardHeader title="Profile" description={profile.email} />
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); save.mutate(new FormData(event.currentTarget)); }}>
        <Field label="Display name">{(props) => <Input {...props} name="display_name" required maxLength={80} defaultValue={profile.display_name} />}</Field>
        <Field label="Timezone" hint="Used for dates and for daily P&L">{(props) => <Select {...props} name="timezone" defaultValue={profile.timezone}>{[...new Set(["UTC", profile.timezone, ...Intl.supportedValuesOf("timeZone")])].map((zone) => <option key={zone}>{zone}</option>)}</Select>}</Field>
        <Button type="submit" variant="primary" busy={save.isPending}>Save profile</Button>
      </form>
    </Card>
  );
}

const FIELDS: [keyof RiskForm, string, string?][] = [
  ["max_position_notional", "Largest order value"],
  ["max_risk_per_trade_pct", "Risk per trade (%)", "Without a percentage stop, the full order value counts"],
  ["max_daily_trades", "Entries per day", "Resets at midnight UTC"],
  ["max_daily_loss", "Daily loss limit"],
  ["max_total_exposure", "Total exposure"],
  ["max_symbol_exposure", "Exposure per symbol"],
  ["max_open_positions", "Open positions"],
  ["max_drawdown_pct", "Drawdown limit (%)", "Measured from peak equity"],
  ["max_signal_age_seconds", "Oldest signal accepted (seconds)"],
  ["allowed_symbols", "Allowed symbols", "Separate with commas. Empty allows all."],
  ["session_start_utc", "Session start (UTC)", "HH:MM, or empty for all day"],
  ["session_end_utc", "Session end (UTC)", "HH:MM, or empty for all day"],
];

export function RiskLimitsForm({ accountId, settings }: { accountId: string; settings: RiskSettings }) {
  const client = useQueryClient();
  const form = useForm<RiskForm>({ resolver: zodResolver(riskSchema), defaultValues: toForm(settings) });
  const save = useMutation({
    mutationFn: (values: RiskForm) => api.put<RiskSettings>(`/risk/settings?account_id=${accountId}`, fromForm(values)),
    onSuccess: () => { toast.success("Risk limits saved"); return client.invalidateQueries({ queryKey: ["risk"] }); },
  });
  return (
    <form noValidate onSubmit={form.handleSubmit((values) => save.mutate(values))}>
      <div className="grid gap-4 sm:grid-cols-2">
        {FIELDS.map(([name, title, hint]) => <Field key={name} label={title} hint={hint} error={form.formState.errors[name]?.message}>{(props) => <Input {...props} {...form.register(name)} />}</Field>)}
      </div>
      <Button type="submit" variant="primary" className="mt-5" busy={save.isPending}>Save risk limits</Button>
    </form>
  );
}

export function Brokers() {
  const query = useQuery({ queryKey: ["brokers"], queryFn: () => api.get<Broker[]>("/brokers") });
  return (
    <>
      <PageHeader title="Broker Connections" description="Only the built-in simulator can execute orders in this release." />
      <Card><QueryView query={query}>{(items) => <ul className="divide-y">{items.map((item) => <li key={item.provider} className="flex flex-wrap items-center gap-4 py-4 first:pt-0 last:pb-0"><div className="flex-1"><p className="font-medium">{item.provider}</p><p className="text-muted">{item.note}</p></div><Badge tone={item.available ? "positive" : "neutral"}>{item.available ? "Available" : "Not available"}</Badge></li>)}</ul>}</QueryView></Card>
    </>
  );
}

export function Notifications() {
  const client = useQueryClient();
  const timezone = useTimezone();
  const [offset, setOffset] = useState(0);
  const query = useQuery({ queryKey: ["notifications", { offset }], queryFn: () => api.get<Page<Notification>>("/notifications", { limit: PAGE_SIZE, offset }) });
  const readAll = useMutation({ mutationFn: () => api.post("/notifications/read-all"), onSuccess: () => client.invalidateQueries({ queryKey: ["notifications"] }) });
  return (
    <>
      <PageHeader title="Notifications"><Button busy={readAll.isPending} onClick={() => readAll.mutate()}>Mark all as read</Button></PageHeader>
      <Card>
        <QueryView query={query}>
          {(page) => page.items.length === 0 ? <EmptyState icon={Bell} title="Nothing yet">Fills, rejections and failed signals are reported here.</EmptyState> : (
            <>
              <ul className="divide-y">
                {page.items.map((item) => (
                  <li key={item.id} className="flex gap-3 py-3 first:pt-0 last:pb-0">
                    <div className="flex-1"><p className={cn(!item.read_at && "font-semibold")}>{item.title}{!item.read_at && <span className="sr-only"> (unread)</span>}</p><p className="text-muted">{item.body}</p><p className="mt-1 text-xs text-muted">{dateTime(item.created_at, timezone)}</p></div>
                    {item.severity !== "INFO" && <Badge tone={item.severity === "ERROR" ? "negative" : "warning"} className="self-start">{label(item.severity)}</Badge>}
                  </li>
                ))}
              </ul>
              <Pagination total={page.total} offset={offset} onChange={setOffset} />
            </>
          )}
        </QueryView>
      </Card>
    </>
  );
}
