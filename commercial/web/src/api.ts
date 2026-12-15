import { createClient } from "@supabase/supabase-js";
import type { components } from "./contract";
type Schema = components["schemas"];
export type Book = Schema["Book"];
export type Voice = Schema["Voice"];
export type State = Schema["State"];
export type Prefs = Schema["Preferences"];
export const base = "/api/v1";
const env = import.meta.env;
export const local =
  env.VITE_LOCAL === "true" || (env.DEV && !env.VITE_SUPABASE_URL);
export const captchaKey = env.VITE_TURNSTILE_SITE_KEY;
export const auth =
  !local && env.VITE_SUPABASE_URL && env.VITE_SUPABASE_ANON_KEY && captchaKey
    ? createClient(env.VITE_SUPABASE_URL, env.VITE_SUPABASE_ANON_KEY, {
        auth: { flowType: "pkce" },
      })
    : null;

export async function request<T = void>(
  path: string,
  method = "GET",
  data?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const headers = new Headers();
  if (!local) {
    const session = (await auth?.auth.getSession())?.data.session;
    if (!session) throw Error("Reconnectez-vous pour continuer.");
    headers.set("Authorization", "Bearer " + session.access_token);
  }
  if (data !== undefined && !(data instanceof FormData))
    headers.set("Content-Type", "application/json");
  const r = await fetch(base + path, {
    method,
    headers,
    body: data instanceof FormData ? data : JSON.stringify(data),
    signal,
    cache: "no-store",
    keepalive: path.endsWith("/state") || path.endsWith("/reading"),
  });
  if (!r.ok) {
    const msg = (await r.json().catch(() => ({}))).detail;
    throw Error(
      typeof msg === "string"
        ? msg
        : r.status === 422
          ? "Vérifiez les champs saisis."
          : "Le service est indisponible. Réessayez dans un instant.",
    );
  }
  if (r.status === 204) return undefined as T;
  if (r.headers.get("content-type")?.startsWith("audio/"))
    return (await r.blob()) as T;
  return await r.json();
}
export const message = (e: unknown) =>
  e instanceof Error && !(e instanceof TypeError)
    ? e.message
    : "Connexion interrompue. Vérifiez votre réseau.";
export const number = (n: number) => n.toLocaleString("fr-FR");
export const euros = (n: number) =>
  n.toLocaleString("fr-FR", { style: "currency", currency: "EUR" });
export const clock = (sec: number) =>
  [
    ...(sec >= 3600 ? [Math.floor(sec / 3600)] : []),
    Math.floor(sec / 60) % 60,
    Math.floor(sec) % 60,
  ]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
export const active = (expires: number) => expires > Date.now() / 1000;
export type Account = Omit<Schema["Status"], "prefs"> & { prefs: Prefs };
export const waveOffer = (a: Account) =>
  euros(a.wave_price_cents / 100) + " pour " + a.wave_days + " jours";
export type Report = Schema["Report"];
