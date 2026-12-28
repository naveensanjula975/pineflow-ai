import type { Metadata } from "next";
import { Suspense } from "react";
import { PasswordForm } from "@/features/auth/auth-forms";

export const metadata: Metadata = { title: "New password" };

export default function Page() {
  return (
    <Suspense>
      <PasswordForm step="reset" />
    </Suspense>
  );
}
