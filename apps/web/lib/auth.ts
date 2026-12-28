import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
const DEMO_KEY = "pineflow.demo-token";

export const demoEnabled = process.env.NEXT_PUBLIC_DEMO_MODE === "true";
export const supabase: SupabaseClient | null = url && key ? createClient(url, key) : null;

export const demoToken = {
  get: () => (typeof window === "undefined" ? null : window.sessionStorage.getItem(DEMO_KEY)),
  set: (token: string) => window.sessionStorage.setItem(DEMO_KEY, token),
  clear: () => window.sessionStorage.removeItem(DEMO_KEY),
};

/** Supabase refreshes its access token on its own; a demo token lasts for the browser tab. */
export async function getToken(): Promise<string | null> {
  const demo = demoEnabled ? demoToken.get() : null;
  if (demo) return demo;
  return (await supabase?.auth.getSession())?.data.session?.access_token ?? null;
}

export async function signOut(): Promise<void> {
  demoToken.clear();
  await supabase?.auth.signOut();
}

/** Only same-site paths, so a crafted link cannot redirect elsewhere after sign-in. */
export function safeNext(value: string | null): string {
  return value && /^\/(?![/\\])/.test(value) ? value : "/dashboard";
}
