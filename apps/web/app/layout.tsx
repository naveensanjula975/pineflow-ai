import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import { headers } from "next/headers";
import type { ReactNode } from "react";
import { Providers } from "@/components/shared/providers";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const jetbrains = JetBrains_Mono({ subsets: ["latin"], variable: "--font-jetbrains" });

export const metadata: Metadata = {
  title: { default: "PineFlow AI", template: "%s · PineFlow AI" },
  description: "Describe a trading strategy, get Pine Script v6, and forward-test it with simulated paper trading.",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  await headers(); // Render per request: the CSP nonce set in proxy.ts must reach Next's scripts.
  return (
    <html lang="en" className={`${inter.variable} ${jetbrains.variable}`}>
      <body className="font-sans">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
