import { createClient } from "@supabase/supabase-js";
import type { components } from "./contract";
type Schema = components["schemas"];
export type Book = Schema["Book"];
export type Voice = Schema["Voice"];
export type State = Schema["State"];
export type Prefs = Schema["Preferences"];
export const base = "/api/v1";
const env = import.meta.env;
// This opt-in uses hosted Auth with the loopback API and simulated payments.
// Only the explicitly selected invite build uses existing accounts and magic links.
export const inviteOnly = env.VITE_INVITE_ONLY === "true";
export const authTrial =
  env.DEV &&
  env.VITE_LOCAL_AUTH === "true" &&
  ["localhost", "127.0.0.1"].includes(location.hostname);
export const r2Pilot = authTrial && env.VITE_R2_PILOT === "true";
export const local =
  env.VITE_LOCAL === "true" ||
  (env.DEV && env.VITE_LOCAL_AUTH !== "true" && !env.VITE_SUPABASE_URL);
export const linkLogin = inviteOnly || authTrial;
export const captchaKey = linkLogin ? "" : env.VITE_TURNSTILE_SITE_KEY;
export const loginReturn =
  linkLogin &&
  (new URLSearchParams(location.search).has("code") ||
    new URLSearchParams(location.search).has("error") ||
    new URLSearchParams(location.hash.slice(1)).has("error"));
export const auth =
  !local &&
  env.VITE_SUPABASE_URL &&
  env.VITE_SUPABASE_ANON_KEY &&
  (captchaKey || linkLogin)
    ? createClient(env.VITE_SUPABASE_URL, env.VITE_SUPABASE_ANON_KEY, {
        auth: { flowType: "pkce" },
      })
    : null;

export class DiscoveryAccount extends Error {}

export async function request<T = void>(
  path: string,
  method = "GET",
  data?: unknown,
  signal?: AbortSignal,
  operation?: { key: string; slot: string },
): Promise<T> {
  const headers = new Headers();
  function complete() {
    if (operation && sessionStorage.getItem(operation.slot) === operation.key)
      sessionStorage.removeItem(operation.slot);
  }
  if (operation && path !== "/checkout")
    headers.set("Idempotency-Key", operation.key);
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
    // Only the session endpoint can classify a verified, non-invited account.
    if (
      inviteOnly &&
      path === "/session" &&
      r.status === 403 &&
      r.headers.get("X-Liseo-Access") === "discovery"
    )
      throw new DiscoveryAccount();
    if (
      (r.status < 500 && !r.headers.has("Retry-After")) ||
      r.headers.get("Idempotency-Status") === "failed"
    )
      complete();
    const msg = (await r.json().catch(() => ({}))).detail;
    throw Error(
      typeof msg === "string"
        ? msg
        : r.status === 422
          ? "Vérifiez les champs saisis."
          : "Le service est indisponible. Réessayez dans un instant.",
    );
  }
  const result =
    r.status === 204
      ? undefined
      : r.headers.get("content-type")?.startsWith("audio/")
        ? await r.blob()
        : await r.json();
  complete();
  return result as T;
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
export const azureOffer = (a: Account) =>
  number(a.azure_pack) + " caractères · " + euros(a.azure_price_cents / 100);
export type Report = Schema["Report"];

// Preserve an unresolved command over a dropped response or a page reload.
// Only a digest and a random UUID are kept in the tab, never the EPUB.
export async function command<T = void>(
  path: string,
  data: FormData | Record<string, unknown>,
): Promise<T> {
  const file = data instanceof FormData ? data.get("file") : null;
  const bytes =
    file instanceof Blob
      ? await file.arrayBuffer()
      : new TextEncoder().encode(JSON.stringify(data));
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  const slot = "liseo:operation:" + path + ":" + Array.from(digest).join("-");
  const key = sessionStorage.getItem(slot) || crypto.randomUUID();
  sessionStorage.setItem(slot, key);
  const payload = path === "/checkout" ? { ...data, request_id: key } : data;
  return request<T>(path, "POST", payload, undefined, { key, slot });
}
