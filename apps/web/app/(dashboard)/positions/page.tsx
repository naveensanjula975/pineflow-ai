import type { Metadata } from "next";
import { PageHeader } from "@/components/shared/states";
import { Card } from "@/components/ui/surface";
import { PositionTable } from "@/features/trading/tables";

export const metadata: Metadata = { title: "Positions" };

export default function Page() {
  return (
    <>
      <PageHeader title="Positions" description="Open simulated positions, marked at the latest price known for each." />
      <Card>
        <PositionTable />
      </Card>
    </>
  );
}
