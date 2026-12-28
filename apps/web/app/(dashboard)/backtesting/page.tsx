import type { Metadata } from "next";
import { Backtests } from "@/features/backtesting/backtests";

export const metadata: Metadata = { title: "Backtesting" };

export default function Page() {
  return <Backtests />;
}
