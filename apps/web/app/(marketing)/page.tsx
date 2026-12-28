import { Blocks, GitCompare, ShieldCheck, Webhook, type LucideIcon } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { buttonStyles } from "@/components/ui/button";
import { Badge } from "@/components/ui/surface";
import { ProductDemo } from "@/features/marketing/demo";

const STEPS = [
  ["Describe it", "Write your rules in plain language. PineFlow AI turns them into a specification and asks about anything you left out."],
  ["Build it", "Confirm the specification to get commented Pine Script v6. Every change is saved as a new version."],
  ["Backtest it", "Compile and test the script in TradingView, then import the trade list to keep results with the exact version."],
  ["Automate it", "Send TradingView alerts to your private webhook and watch simulated orders, positions and P&L."],
];

const FEATURES: [LucideIcon, string, string][] = [
  [Blocks, "Specifications before code", "You approve typed entry, exit and sizing rules first. Assumptions are listed as questions, not hidden in a script."],
  [GitCompare, "Versions that never change", "Compare code line by line and restore older versions. Editing a strategy never alters a running deployment."],
  [ShieldCheck, "Risk checks on every entry", "Limits on size, exposure, daily loss and drawdown are fixed rules in code. The AI cannot change them or place orders."],
  [Webhook, "A trace for every signal", "See when each alert arrived, what was decided and why. Repeated alerts are counted, not traded twice."],
];

const FAQ = [
  ["Can it trade real money?", "No. This release only simulates trades. Live trading is switched off and has no broker connection."],
  ["Will the generated script always compile?", "Not necessarily. We run static checks, but only TradingView can compile Pine Script. If it reports errors, paste them into the chat to request a fix."],
  ["Do I need a paid TradingView plan?", "Webhook alerts depend on your TradingView plan and require two-factor authentication. Check TradingView's current plan details."],
  ["How realistic is paper trading?", "It applies commission, spread and slippage that you set. It does not model order book depth, so real fills will differ."],
];

function Section({ id, title, intro, children }: { id: string; title: string; intro: string; children: ReactNode }) {
  return (
    <section id={id} className="scroll-mt-16 border-t py-20">
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <h2 className="text-3xl font-semibold tracking-tight">{title}</h2>
        <p className="mt-3 max-w-2xl text-base text-muted">{intro}</p>
        <div className="mt-10">{children}</div>
      </div>
    </section>
  );
}

export default function LandingPage() {
  return (
    <main>
      <section className="mx-auto grid max-w-6xl items-center gap-12 px-4 py-20 sm:px-6 lg:grid-cols-2 lg:py-28">
        <div>
          <h1 className="text-4xl leading-tight font-semibold tracking-tight sm:text-5xl">Describe a strategy.<br />AI builds it.<br />Watch it trade.</h1>
          <p className="mt-6 max-w-lg text-lg text-muted">Turn your trading ideas into Pine Script v6 strategies, test them in TradingView, automate paper trading, and monitor performance from one powerful workspace.</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link href="/register" className={buttonStyles({ variant: "primary", size: "lg" })}>Build a strategy</Link>
            <Link href="#how" className={buttonStyles({ size: "lg" })}>See how it works</Link>
          </div>
          <p className="mt-4 text-xs text-muted">Paper trading with simulated funds. No broker account needed.</p>
        </div>
        <ProductDemo />
      </section>

      <Section id="how" title="From idea to forward test" intro="Four steps, with your approval between them.">
        <ol className="grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map(([title, text], index) => (
            <li key={title}><span className="font-mono text-accent">{index + 1}</span><h3 className="mt-2 text-base font-semibold">{title}</h3><p className="mt-2 text-muted">{text}</p></li>
          ))}
        </ol>
      </Section>

      <Section id="features" title="Built to show its work" intro="You can check what the strategy will do before it runs, and what it did afterwards.">
        <div className="grid gap-x-12 gap-y-10 md:grid-cols-2">
          {FEATURES.map(([Icon, title, text]) => (
            <div key={title} className="flex gap-4"><Icon className="mt-0.5 size-5 shrink-0 text-accent" aria-hidden /><div><h3 className="text-base font-semibold">{title}</h3><p className="mt-1 text-muted">{text}</p></div></div>
          ))}
        </div>
      </Section>

      <Section id="dashboard" title="One view of every strategy" intro="This preview uses invented numbers. Your dashboard only shows results recorded in your own account.">
        <div className="rounded-2xl border bg-card p-5">
          <Badge tone="warning">Simulated example data</Badge>
          <dl className="mt-5 grid grid-cols-2 gap-6 lg:grid-cols-4">
            {[["Total equity", "10,184.20 USDT"], ["Realized P&L", "+212.40"], ["Unrealized P&L", "\u221228.20"], ["Maximum drawdown", "3.10%"]].map(([name, value]) => (
              <div key={name}><dt className="text-xs text-muted">{name}</dt><dd className="mt-1 font-mono text-xl">{value}</dd></div>
            ))}
          </dl>
        </div>
      </Section>

      <Section id="integrations" title="Integrations" intro="What works today, and what does not yet.">
        <ul className="divide-y rounded-2xl border bg-card">
          {[["TradingView", "Pine Script v6 export, webhook alerts and trade-list import", true], ["Paper simulator", "Market and limit orders with configurable costs", true], ["Binance spot prices", "Public market data for market-price simulation", true], ["Binance Spot Testnet", "Order execution with test funds", false], ["Live brokers", "Not offered", false]].map(([name, text, ready]) => (
            <li key={String(name)} className="flex flex-wrap items-center gap-x-4 gap-y-1 p-4"><span className="w-48 font-medium">{name}</span><span className="flex-1 text-muted">{text}</span><Badge tone={ready ? "positive" : "neutral"}>{ready ? "Included" : "Not available"}</Badge></li>
          ))}
        </ul>
      </Section>

      <Section id="faq" title="Questions" intro="The short answers.">
        <div className="max-w-3xl divide-y border-y">
          {FAQ.map(([question, answer]) => (
            <details key={question} className="py-4"><summary className="cursor-pointer text-base font-medium">{question}</summary><p className="mt-2 text-muted">{answer}</p></details>
          ))}
        </div>
        <Link href="/register" className={`${buttonStyles({ variant: "primary", size: "lg" })} mt-10`}>Build a strategy</Link>
      </Section>
    </main>
  );
}
