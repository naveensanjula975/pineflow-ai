import type { Metadata } from "next";
import { StrategyList } from "@/features/strategies/strategy-list";

export const metadata: Metadata = { title: "Strategies" };

export default function Page() {
  return <StrategyList />;
}
