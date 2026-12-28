import type { Metadata } from "next";
import { Suspense } from "react";
import { ChatWorkspace } from "@/features/ai-chat/workspace";

export const metadata: Metadata = { title: "AI Strategy Chat" };

export default function Page() {
  return (
    <Suspense>
      <ChatWorkspace />
    </Suspense>
  );
}
