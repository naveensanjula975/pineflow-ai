"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { api } from "@/lib/api";
import { demoEnabled, demoToken, safeNext, supabase } from "@/lib/auth";

const email = z.email("Enter a valid email address");
const newPassword = z.string().min(10, "Use at least 10 characters");
const credentials = z.object({ email, password: z.string().min(1, "Enter your password") });
const registration = z.object({ email, password: newPassword });

function Alert({ message }: { message: string | null }) {
  return message ? <p role="alert" className="rounded-lg border border-negative/40 bg-negative/10 px-3 py-2 text-negative-text">{message}</p> : null;
}

const callback = (path: string) => `${window.location.origin}${path}`;

function DemoForm({ next }: { next: string }) {
  const router = useRouter();
  const [failure, setFailure] = useState<string | null>(null);
  const form = useForm({ resolver: zodResolver(z.object({ email })), defaultValues: { email: "demo@example.com" } });
  const submit = form.handleSubmit(async (values) => {
    setFailure(null);
    try {
      demoToken.set((await api.post<{ access_token: string }>("/auth/demo-login", values)).access_token);
      router.replace(next);
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "Sign-in failed");
    }
  });
  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <p className="text-xs text-muted">Local demo: any email works and no password is checked. A new email creates a new account with simulated funds.</p>
      <Alert message={failure} />
      <Field label="Demo email" error={form.formState.errors.email?.message}>{(props) => <Input type="email" {...props} {...form.register("email")} />}</Field>
      <Button type="submit" variant={supabase ? "secondary" : "primary"} className="w-full" busy={form.formState.isSubmitting}>Continue with demo account</Button>
    </form>
  );
}

export function SignInForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const [failure, setFailure] = useState<string | null>(null);
  const [checkEmail, setCheckEmail] = useState(false);
  const registering = mode === "register";
  const form = useForm({ resolver: zodResolver(registering ? registration : credentials), defaultValues: { email: "", password: "" } });
  const { errors, isSubmitting } = form.formState;

  const submit = form.handleSubmit(async (values) => {
    if (!supabase) return;
    setFailure(null);
    const { data, error } = registering
      ? await supabase.auth.signUp({ ...values, options: { emailRedirectTo: callback("/dashboard") } })
      : await supabase.auth.signInWithPassword(values);
    if (error) setFailure(error.message);
    else if (data.session) router.replace(next);
    else setCheckEmail(true);
  });

  if (checkEmail) return <div role="status"><h1 className="text-xl font-semibold">Check your email</h1><p className="mt-2 text-muted">Open the confirmation link we sent you to finish creating your account.</p></div>;
  return (
    <div className="space-y-5">
      <h1 className="text-xl font-semibold">{registering ? "Create your account" : "Sign in"}</h1>
      {supabase && (
        <>
          <Button className="w-full" onClick={() => supabase?.auth.signInWithOAuth({ provider: "google", options: { redirectTo: callback(next) } })}>Continue with Google</Button>
          <form onSubmit={submit} noValidate className="space-y-4">
            <Alert message={failure} />
            <Field label="Email" error={errors.email?.message}>{(props) => <Input type="email" autoComplete="email" {...props} {...form.register("email")} />}</Field>
            <Field label="Password" error={errors.password?.message}>{(props) => <Input type="password" autoComplete={registering ? "new-password" : "current-password"} {...props} {...form.register("password")} />}</Field>
            <Button type="submit" variant="primary" className="w-full" busy={isSubmitting}>{registering ? "Create account" : "Sign in"}</Button>
          </form>
        </>
      )}
      {demoEnabled && <DemoForm next={next} />}
      {!supabase && !demoEnabled && <Alert message="Sign-in is not configured. Set the Supabase variables described in the README." />}
      <p className="text-center text-xs text-muted">
        {registering ? <>Already registered? <Link className="text-accent underline" href="/login">Sign in</Link></> : <>New here? <Link className="text-accent underline" href="/register">Create an account</Link></>}
        {supabase && !registering && <> · <Link className="text-accent underline" href="/forgot-password">Forgot password</Link></>}
      </p>
    </div>
  );
}

export function PasswordForm({ step }: { step: "request" | "reset" }) {
  const router = useRouter();
  const [failure, setFailure] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const requesting = step === "request";
  const form = useForm<{ value: string }>({ resolver: zodResolver(z.object({ value: requesting ? email : newPassword })), defaultValues: { value: "" } });
  if (!supabase) return <Alert message="Password recovery needs Supabase, which is not configured here." />;
  const auth = supabase.auth;

  const submit = form.handleSubmit(async ({ value }) => {
    setFailure(null);
    const { error } = requesting
      ? await auth.resetPasswordForEmail(value, { redirectTo: callback("/reset-password") })
      : await auth.updateUser({ password: value });
    if (error) setFailure(error.message);
    else if (requesting) setSent(true);
    else router.replace("/dashboard");
  });

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <h1 className="text-xl font-semibold">{requesting ? "Reset your password" : "Choose a new password"}</h1>
      {sent ? <p role="status" className="text-muted">If that address has an account, a reset link is on its way.</p> : (
        <>
          <Alert message={failure} />
          <Field label={requesting ? "Email" : "New password"} error={form.formState.errors.value?.message}>
            {(props) => <Input type={requesting ? "email" : "password"} autoComplete={requesting ? "email" : "new-password"} {...props} {...form.register("value")} />}
          </Field>
          <Button type="submit" variant="primary" className="w-full" busy={form.formState.isSubmitting}>{requesting ? "Send reset link" : "Save password"}</Button>
        </>
      )}
      <Link className="block text-center text-xs text-accent underline" href="/login">Back to sign in</Link>
    </form>
  );
}
