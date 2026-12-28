import Link from "next/link";
import type { ReactNode } from "react";
import { Logo } from "@/components/shared/logo";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-8 px-4 py-12">
      <Link href="/"><Logo /></Link>
      <div className="w-full max-w-sm rounded-xl border bg-card p-6">{children}</div>
      <p className="max-w-sm text-center text-xs text-muted">Trading involves risk. PineFlow AI does not provide financial advice.</p>
    </main>
  );
}
