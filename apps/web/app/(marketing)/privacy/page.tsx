import type { Metadata } from "next";
import { LegalPage } from "@/features/marketing/legal";

export const metadata: Metadata = { title: "Privacy policy" };

const SECTIONS: [string, string][] = [
  [
    "What is stored",
    "Your email address and display name, your strategies and conversations, webhook signals, simulated orders and results, and a log of security-relevant actions."
  ],
  [
    "Who processes it",
    "Supabase handles sign-in when it is configured. When Claude is enabled, your strategy conversations and scripts are sent to Anthropic to generate answers. Webhook tokens and account credentials are never sent to an AI provider."
  ],
  [
    "Prices",
    "Market-price simulation requests public prices by symbol. Those requests do not identify you."
  ],
  [
    "Your choices",
    "Ask the operator of this service to export or delete your data. Some trading and audit records may need to be kept."
  ]
];

export default function Page() {
  return <LegalPage title="Privacy policy" sections={SECTIONS} />;
}
