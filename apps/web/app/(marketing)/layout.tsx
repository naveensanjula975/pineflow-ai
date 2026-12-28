import Link from "next/link";
import type { ReactNode } from "react";
import { Logo } from "@/components/shared/logo";
import { buttonStyles } from "@/components/ui/button";

export default function MarketingLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <header className="sticky top-0 z-30 border-b bg-background">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-8 px-4 sm:px-6">
          <Link href="/"><Logo /></Link>
          <nav aria-label="Sections" className="hidden gap-6 text-muted md:flex">
            {[["/#how", "How it works"], ["/#features", "Features"], ["/#integrations", "Integrations"], ["/#faq", "FAQ"]].map(([href, name]) => (
              <Link key={href} href={href!} className="hover:text-text">{name}</Link>
            ))}
          </nav>
          <div className="ml-auto flex gap-2">
            <Link href="/login" className={buttonStyles({ variant: "ghost" })}>Sign in</Link>
            <Link href="/register" className={buttonStyles({ variant: "primary" })}>Start building</Link>
          </div>
        </div>
      </header>
      {children}
      <footer className="border-t">
        <div className="mx-auto max-w-6xl space-y-6 px-4 py-10 text-xs text-muted sm:px-6">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <Logo />
            <nav aria-label="Legal" className="flex flex-wrap gap-5">
              <Link href="/privacy" className="hover:text-text">Privacy</Link>
              <Link href="/terms" className="hover:text-text">Terms</Link>
              <Link href="/risk-disclosure" className="hover:text-text">Risk disclosure</Link>
            </nav>
          </div>
          <p>Trading can lose money. PineFlow AI provides software, not financial advice, and does not promise profit. It is not affiliated with TradingView or Binance.</p>
        </div>
      </footer>
    </>
  );
}
