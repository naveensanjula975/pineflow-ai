import type { Metadata } from "next";
import { LegalPage } from "@/features/marketing/legal";

export const metadata: Metadata = { title: "Trading risk disclosure" };

const SECTIONS: [string, string][] = [
  [
    "You can lose money",
    "Trading financial instruments is risky and is not suitable for everyone. Never trade money that you cannot afford to lose."
  ],
  [
    "Past and simulated results",
    "Backtests and paper trades are hypothetical. They benefit from hindsight, do not include every cost or market condition, and do not predict future results."
  ],
  [
    "How simulated fills work",
    "Signal-price simulation starts from the price in the TradingView alert, which may not have been available to you. Market-price simulation uses the midpoint of the best bid and ask, adds your spread setting, and ignores order size and book depth."
  ],
  [
    "Automation risk",
    "Alerts can be late, duplicated or lost. Servers, networks and data feeds fail. A stop loss does not guarantee an exit price."
  ],
  [
    "AI-generated code",
    "Generated scripts can misread your intent or contain errors. Static checks do not prove that a script compiles or does what you expect."
  ]
];

export default function Page() {
  return <LegalPage title="Trading risk disclosure" sections={SECTIONS} />;
}
