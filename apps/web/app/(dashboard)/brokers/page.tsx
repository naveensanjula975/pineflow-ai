import type { Metadata } from "next";
import { Brokers } from "@/features/settings/settings";

export const metadata: Metadata = { title: "Broker Connections" };

export default function Page() {
  return <Brokers />;
}
