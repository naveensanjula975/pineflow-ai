import type { Metadata } from "next";
import { StrategyDetail } from "@/features/strategies/strategy-detail";

export const metadata: Metadata = { title: "Strategy" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <StrategyDetail id={(await params).id} />;
}
