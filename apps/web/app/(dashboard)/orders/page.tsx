import type { Metadata } from "next";
import { PageHeader } from "@/components/shared/states";
import { Card } from "@/components/ui/surface";
import { OrderTable } from "@/features/trading/tables";

export const metadata: Metadata = { title: "Orders" };

export default function Page() {
  return (
    <>
      <PageHeader title="Orders" description="Every simulated order and its current state." />
      <Card>
        <OrderTable />
      </Card>
    </>
  );
}
