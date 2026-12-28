import type { Metadata } from "next";
import { PageHeader } from "@/components/shared/states";
import { Card } from "@/components/ui/surface";
import { TradeTable } from "@/features/trading/tables";

export const metadata: Metadata = { title: "Trade History" };

export default function Page() {
  return (
    <>
      <PageHeader title="Trade History" description="Closed simulated trades, net of fees." />
      <Card>
        <TradeTable />
      </Card>
    </>
  );
}
