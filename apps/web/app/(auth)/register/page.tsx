import type { Metadata } from "next";
import { Suspense } from "react";
import { SignInForm } from "@/features/auth/auth-forms";

export const metadata: Metadata = { title: "Create account" };

export default function Page() {
  return (
    <Suspense>
      <SignInForm mode="register" />
    </Suspense>
  );
}
