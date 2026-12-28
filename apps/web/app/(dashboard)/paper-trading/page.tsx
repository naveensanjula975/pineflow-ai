import type { Metadata } from "next";
import { PaperTrading } from "@/features/trading/paper-trading";

export const metadata: Metadata = { title: "Paper Trading" };

export default function Page() {
  return <PaperTrading />;
}
