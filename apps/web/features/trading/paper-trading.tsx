"use client";

import type { Account, KillSwitchState } from "@pineflow/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { OctagonX } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { PageHeader, QueryView } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/form";
import { Badge, Card, CardHeader } from "@/components/ui/surface";
import { Deployments } from "@/features/strategies/deployments";
import { useMe } from "@/hooks/use-session";
import { api } from "@/lib/api";
import { money } from "@/lib/format";
import { PositionTable } from "./tables";

export function PaperTrading() {
  const [creating, setCreating] = useState(false);
  const accounts = useQuery({ queryKey: ["accounts"], queryFn: () => api.get<Account[]>("/accounts") });
  return (
    <>
      <PageHeader title="Paper Trading" description="Virtual accounts with simulated fills. No real funds are used."><GlobalSwitch /><Button variant="primary" onClick={() => setCreating(true)}>New paper account</Button></PageHeader>
      <div className="space-y-6">
        <QueryView query={accounts}>{(items) => <div className="grid gap-4 lg:grid-cols-2">{items.map((account) => <AccountCard key={account.id} account={account} />)}</div>}</QueryView>
        <Deployments />
        <Card><CardHeader title="Open positions" /><PositionTable /></Card>
      </div>
      <CreateDialog open={creating} onClose={() => setCreating(false)} />
    </>
  );
}

/** Stops new entries for every workspace. The API also checks that the user is a platform administrator. */
function GlobalSwitch() {
  const client = useQueryClient();
  const me = useMe();
  const admin = !!me.data?.user.is_platform_admin;
  const state = useQuery({ queryKey: ["risk", "kill-switch"], queryFn: () => api.get<KillSwitchState>("/risk/kill-switch"), enabled: admin });
  const on = !!state.data?.global_enabled;
  const change = useMutation({
    mutationFn: () => api.post<KillSwitchState>("/risk/kill-switch", { scope: "GLOBAL", enabled: !on, confirm: true }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["risk"] }),
  });
  if (!admin || !state.data) return null;
  return (
    <ConfirmDialog
      danger={!on} title={on ? "Allow entries on the whole platform?" : "Halt entries on the whole platform?"} confirmLabel={on ? "Allow entries" : "Halt entries"}
      description={on ? "Accounts that were frozen individually stay frozen." : "No account in any workspace can open a position. Exits and stops keep working."}
      onConfirm={() => change.mutateAsync()} trigger={(open) => <Button variant={on ? "secondary" : "danger"} onClick={open}><OctagonX aria-hidden />{on ? "Lift global halt" : "Global kill switch"}</Button>}
    />
  );
}

function AccountCard({ account }: { account: Account }) {
  const client = useQueryClient();
  const [editing, setEditing] = useState(false);
  const freeze = useMutation({
    mutationFn: () => api.post<KillSwitchState>("/risk/kill-switch", { scope: "ACCOUNT", account_id: account.id, enabled: !account.entries_frozen, confirm: true }),
    onSuccess: () => Promise.all(["accounts", "risk"].map((key) => client.invalidateQueries({ queryKey: [key] }))),
  });
  const costs = useMutation({
    mutationFn: (form: FormData) => api.put<Account>(`/accounts/${account.id}/costs`, Object.fromEntries(form)),
    onSuccess: () => { setEditing(false); toast.success("Costs updated for new fills"); return client.invalidateQueries({ queryKey: ["accounts"] }); },
  });
  return (
    <Card>
      <CardHeader title={account.name} description={`Started with ${money(account.initial_balance, account.currency)}`} action={<Badge tone={account.entries_frozen ? "negative" : "positive"}>{account.entries_frozen ? "Entries frozen" : "Accepting entries"}</Badge>} />
      <p className="text-xs text-muted">Cash balance</p>
      <p className="font-mono text-2xl">{money(account.cash_balance, account.currency)}</p>
      <p className="mt-3 text-xs text-muted">Commission {Number(account.commission_bps)} bps, spread {Number(account.spread_bps)} bps, slippage {Number(account.slippage_bps)} bps</p>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button size="sm" onClick={() => setEditing(true)}>Edit costs</Button>
        <ConfirmDialog
          danger={!account.entries_frozen} title={account.entries_frozen ? "Allow new entries again?" : "Freeze new entries?"} confirmLabel={account.entries_frozen ? "Allow entries" : "Freeze entries"}
          description={account.entries_frozen ? "Strategies on this account can open positions again." : "No strategy on this account can open a position. Exits and stops keep working, and open positions stay open."}
          onConfirm={() => freeze.mutateAsync()} trigger={(open) => <Button size="sm" variant={account.entries_frozen ? "secondary" : "danger"} onClick={open}><OctagonX aria-hidden />{account.entries_frozen ? "Allow entries" : "Kill switch"}</Button>}
        />
      </div>
      <Dialog open={editing} onOpenChange={setEditing} title="Simulated costs" description="1 bp is 0.01%. Changes apply to new fills only.">
        <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); costs.mutate(new FormData(event.currentTarget)); }}>
          {(["commission_bps", "spread_bps", "slippage_bps"] as const).map((name) => <Field key={name} label={{ commission_bps: "Commission (bps)", spread_bps: "Spread (bps)", slippage_bps: "Slippage (bps)" }[name]}>{(props) => <Input {...props} name={name} type="number" min="0" max="500" step="0.01" required defaultValue={Number(account[name])} />}</Field>)}
          <Button type="submit" variant="primary" className="w-full" busy={costs.isPending}>Save costs</Button>
        </form>
      </Dialog>
    </Card>
  );
}

function CreateDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const client = useQueryClient();
  const create = useMutation({
    mutationFn: (form: FormData) => api.post<Account>("/accounts", Object.fromEntries(form)),
    onSuccess: () => { onClose(); return client.invalidateQueries({ queryKey: ["accounts"] }); },
  });
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()} title="New paper account" description="Funded with virtual USDT.">
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); create.mutate(new FormData(event.currentTarget)); }}>
        <Field label="Name">{(props) => <Input {...props} name="name" required maxLength={80} />}</Field>
        <Field label="Starting balance (USDT)">{(props) => <Input {...props} name="initial_balance" type="number" min="1" max="10000000" step="0.01" defaultValue="10000" required />}</Field>
        <Button type="submit" variant="primary" className="w-full" busy={create.isPending}>Create account</Button>
      </form>
    </Dialog>
  );
}
