"use client";

import type { Me, Profile } from "@pineflow/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/surface";
import { api } from "@/lib/api";

export function DisclosureGate({ me, children }: { me: Me; children: ReactNode }) {
  const client = useQueryClient();
  const [checked, setChecked] = useState(false);
  const accept = useMutation({
    mutationFn: () => api.patch<Profile>("/users/profile", { accept_risk_disclosure: true }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["me"] }),
  });
  if (me.user.risk_disclosure_accepted_at) return <>{children}</>;
  return (
    <Card className="mx-auto mt-10 max-w-xl">
      <h1 className="text-xl font-semibold">Before you start</h1>
      <ul className="mt-4 list-disc space-y-2 pl-5 text-muted">
        <li>Trading can lose money. Nothing here is financial advice or a promise of profit.</li>
        <li>Paper results are simulated. Real fills, fees and liquidity will differ.</li>
        <li>Generated code can contain mistakes. Compile and test it in TradingView yourself.</li>
      </ul>
      <label className="mt-5 flex items-start gap-3">
        <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={checked} onChange={(event) => setChecked(event.target.checked)} />
        <span>I have read the <Link href="/risk-disclosure" target="_blank" className="text-accent underline">risk disclosure</Link> and the <Link href="/terms" target="_blank" className="text-accent underline">terms</Link>.</span>
      </label>
      <Button variant="primary" className="mt-5" disabled={!checked} busy={accept.isPending} onClick={() => accept.mutate()}>Accept and continue</Button>
    </Card>
  );
}
