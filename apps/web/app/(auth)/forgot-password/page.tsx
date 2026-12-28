import type { Metadata } from "next";
import { Suspense } from "react";
import { PasswordForm } from "@/features/auth/auth-forms";

export const metadata: Metadata = { title: "Reset password" };

export default function Page() {
  return (
    <Suspense>
      <PasswordForm step="request" />
    </Suspense>
  );
}
