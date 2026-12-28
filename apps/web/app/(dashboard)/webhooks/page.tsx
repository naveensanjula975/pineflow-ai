import type { Metadata } from "next";
import { WebhookLogs } from "@/features/webhooks/webhook-logs";

export const metadata: Metadata = { title: "Webhook Logs" };

export default function Page() {
  return <WebhookLogs />;
}
