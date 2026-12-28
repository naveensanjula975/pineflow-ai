"use client";

import type { AiProviderInfo, KillSwitchState, Notification, Page } from "@pineflow/api-client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity, Bell, Bot, ChartCandlestick, ChartLine, FlaskConical, History, Layers, LayoutDashboard, ListOrdered, LogOut, Menu,
  PanelLeftClose, PanelLeftOpen, Plus, Plug, Settings, Webhook, X, type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { DisclosureGate } from "@/components/shared/disclosure-gate";
import { Logo } from "@/components/shared/logo";
import { ErrorState } from "@/components/shared/states";
import { Button, buttonStyles } from "@/components/ui/button";
import { Badge, Skeleton } from "@/components/ui/surface";
import { useLiveUpdates } from "@/hooks/use-live-updates";
import { useMe } from "@/hooks/use-session";
import { api } from "@/lib/api";
import { getToken, signOut } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { useUi } from "@/stores/ui";

const NAVIGATION: [string, string, LucideIcon][] = [
  ["/dashboard", "Dashboard", LayoutDashboard],
  ["/chat", "AI Strategy Chat", Bot],
  ["/strategies", "Strategies", Layers],
  ["/backtesting", "Backtesting", FlaskConical],
  ["/paper-trading", "Paper Trading", ChartCandlestick],
  ["/positions", "Positions", Activity],
  ["/orders", "Orders", ListOrdered],
  ["/trades", "Trade History", History],
  ["/analytics", "Analytics", ChartLine],
  ["/webhooks", "Webhook Logs", Webhook],
  ["/brokers", "Broker Connections", Plug],
  ["/notifications", "Notifications", Bell],
  ["/settings", "Settings", Settings],
];

/** Redirects signed-out visitors. This is a convenience only: the API authorizes every request. */
function useRequireSession(): boolean {
  const router = useRouter();
  const pathname = usePathname();
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const toLogin = () => router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    void getToken().then((token) => (token ? setReady(true) : toLogin()));
    window.addEventListener("pineflow:signed-out", toLogin);
    return () => window.removeEventListener("pineflow:signed-out", toLogin);
  }, [router, pathname]);
  return ready;
}

export function AppShell({ children }: { children: ReactNode }) {
  const ready = useRequireSession();
  if (!ready) return <div className="p-8" role="status" aria-label="Loading"><Skeleton className="h-64" /></div>;
  return <SignedIn>{children}</SignedIn>;
}

function SignedIn({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const client = useQueryClient();
  const { sidebarCollapsed: collapsed, set } = useUi();
  const [mobileOpen, setMobileOpen] = useState(false);
  const me = useMe();
  const live = useLiveUpdates(me.data?.workspace_id);
  const enabled = me.isSuccess;
  const provider = useQuery({ queryKey: ["ai-provider"], queryFn: () => api.get<AiProviderInfo>("/ai/provider"), staleTime: Infinity, enabled });
  const halted = useQuery({ queryKey: ["risk", "kill-switch"], queryFn: () => api.get<KillSwitchState>("/risk/kill-switch"), enabled });
  const unread = useQuery({
    queryKey: ["notifications", "unread"],
    queryFn: () => api.get<Page<Notification> & { unread: number }>("/notifications", { limit: 1 }),
    enabled,
  });

  async function leave() {
    await signOut();
    client.clear();
    router.replace("/login");
  }

  const navigation = (compact: boolean) => (
    <>
      <div className="flex h-14 items-center px-4"><Logo compact={compact} /></div>
      <div className="px-3 pb-3">
        <Link href="/chat" onClick={() => setMobileOpen(false)} aria-label="New Strategy" className={cn(buttonStyles({ variant: "primary", size: compact ? "icon" : "md" }), !compact && "w-full")}>
          <Plus aria-hidden />{!compact && "New Strategy"}
        </Link>
      </div>
      <nav aria-label="Main" className="flex-1 space-y-0.5 overflow-y-auto px-3 pb-3">
        {NAVIGATION.map(([href, name, Icon]) => {
          const active = pathname === href || pathname.startsWith(`${href}/`);
          return (
            <Link
              key={href} href={href} onClick={() => setMobileOpen(false)} aria-current={active ? "page" : undefined} title={compact ? name : undefined}
              className={cn("flex h-9 items-center gap-3 rounded-lg px-2.5 text-sm text-muted hover:bg-raised hover:text-text", active && "bg-raised font-medium text-text")}
            >
              <Icon className={cn("size-4 shrink-0", active && "text-accent")} aria-hidden />
              <span className={compact ? "sr-only" : "truncate"}>{name}</span>
              {href === "/notifications" && !!unread.data?.unread && !compact && <Badge tone="info" className="ml-auto">{unread.data.unread}</Badge>}
            </Link>
          );
        })}
      </nav>
    </>
  );

  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-lg focus:bg-primary focus:px-4 focus:py-2">Skip to content</a>
      <aside className={cn("sticky top-0 hidden h-screen shrink-0 flex-col border-r bg-sidebar lg:flex", collapsed ? "w-15" : "w-60")}>
        {navigation(collapsed)}
        <Button variant="ghost" size="icon" className="m-3" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={() => set({ sidebarCollapsed: !collapsed })}>
          {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
        </Button>
      </aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden" onKeyDown={(event) => event.key === "Escape" && setMobileOpen(false)}>
          <button aria-label="Close menu" className="absolute inset-0 bg-background/80" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 flex w-64 flex-col border-r bg-sidebar">
            <Button variant="ghost" size="icon" className="absolute top-2.5 right-2" aria-label="Close menu" autoFocus onClick={() => setMobileOpen(false)}><X /></Button>
            {navigation(false)}
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b bg-background px-4">
          <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu" onClick={() => setMobileOpen(true)}><Menu /></Button>
          <Badge tone="info">Paper trading: simulated funds</Badge>
          {provider.data?.is_mock && <Badge tone="warning">Mock AI</Badge>}
          {(halted.data?.global_enabled || !!halted.data?.frozen_account_ids.length) && <Badge tone="negative">Entries halted</Badge>}
          <div className="ml-auto flex items-center gap-3 text-xs text-muted">
            <span role="status" className="hidden items-center gap-1.5 sm:flex">
              <span aria-hidden className={cn("size-2 rounded-full", live === "live" ? "bg-positive" : "bg-warning")} />
              {live === "live" ? "Live updates on" : live === "connecting" ? "Connecting" : "Reconnecting"}
            </span>
            <span className="hidden max-w-48 truncate md:block">{me.data?.user.email}</span>
            <Button variant="ghost" size="icon" aria-label="Sign out" onClick={leave}><LogOut /></Button>
          </div>
        </div>
        <main id="main" className="flex-1 p-4 sm:p-6">
          {me.isError ? <ErrorState error={me.error} retry={() => void me.refetch()} /> : me.data ? <DisclosureGate me={me.data}>{children}</DisclosureGate> : <Skeleton className="h-64" />}
        </main>
      </div>
    </div>
  );
}
