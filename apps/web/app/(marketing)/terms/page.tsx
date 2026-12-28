import type { Metadata } from "next";
import { LegalPage } from "@/features/marketing/legal";

export const metadata: Metadata = { title: "Terms of service" };

const SECTIONS: [string, string][] = [
  [
    "The service",
    "PineFlow AI helps you write, test and monitor rule-based strategies. This release offers simulated trading only."
  ],
  [
    "Your responsibility",
    "You decide which strategies to use. Review generated code and test it before relying on it, and follow the terms of TradingView and of any data provider you use."
  ],
  [
    "No advice and no guarantee",
    "Nothing in the service is financial advice. Strategies can lose money, software can contain mistakes, and the service can be interrupted."
  ],
  [
    "Fair use",
    "Do not attempt to access other accounts, disrupt the service or use it to break the law. Usage limits apply."
  ]
];

export default function Page() {
  return <LegalPage title="Terms of service" sections={SECTIONS} />;
}
