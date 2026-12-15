import { test, expect } from "@playwright/test";

const key = "sb-demo-auth-token";
const session = {
  user: { id: "reader" },
  access_token: "mock-access",
  refresh_token: "mock-refresh",
  token_type: "bearer",
  expires_at: Math.floor(Date.now() / 1000) + 3600,
};

test("La déconnexion locale survit à la panne et le cookie est supprimé au retour du réseau", async ({
  page,
}) => {
  await page.addInitScript(
    ({ key, session }) => {
      if (!sessionStorage.getItem("seeded")) {
        localStorage.setItem(key, JSON.stringify(session));
        sessionStorage.setItem("seeded", "1");
      }
    },
    { key, session },
  );
  await page.route("https://challenges.cloudflare.com/**", (r) => r.abort());
  await page.route("https://demo.supabase.co/**", (r) =>
    r.fulfill({
      status: 204,
      headers: {
        "access-control-allow-origin": "*",
        "access-control-allow-methods": "POST, OPTIONS",
        "access-control-allow-headers":
          r.request().headers()["access-control-request-headers"] || "*",
      },
    }),
  );
  let available = false;
  let deletes = 0;
  let posts = 0;
  await page.route("**/api/v1/**", (r) => {
    if (r.request().url().endsWith("/session")) {
      if (r.request().method() === "DELETE") {
        deletes++;
        if (!available) return r.abort();
      } else posts++;
      return r.fulfill({ status: 204 });
    }
    return r.fulfill({
      json: r.request().url().endsWith("/books")
        ? []
        : {
            email: "reader@example.test",
            local: false,
            monthly_allowance: 400000,
            monthly_price_cents: 1499,
            topups: [],
            expires_at: 0,
            available: 0,
            prefs: { theme: "dark" },
          },
    });
  });
  await page.goto("http://127.0.0.1:5183/#account");
  const logout = page.getByRole("button", { name: "Me déconnecter" });
  const login = page.getByRole("heading", {
    name: "Accéder à ma bibliothèque",
  });
  await logout.click();
  await expect(login).toBeVisible();
  await expect.poll(() => deletes).toBe(1);
  const signedInPosts = posts;
  await page.reload();
  await expect(login).toBeVisible();
  await expect.poll(() => deletes).toBe(2);
  expect(
    await page.evaluate((key) => localStorage.getItem(key), key),
  ).toBeNull();
  expect(posts).toBe(signedInPosts);
  available = true;
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await expect.poll(() => deletes).toBe(3);
  await expect
    .poll(() => page.evaluate(() => localStorage.getItem("liseo-media-delete")))
    .toBeNull();

  // A new login replaces the old cookie even if cleanup was still pending.
  await page.evaluate(
    ({ key, session }) => {
      localStorage.setItem("liseo-media-delete", "1");
      localStorage.setItem(key, JSON.stringify(session));
    },
    { key, session },
  );
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Ma bibliothèque" }),
  ).toBeVisible();
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await page.evaluate(() => navigator.locks.request("liseo-media", () => {}));
  expect(posts).toBeGreaterThan(signedInPosts);
  expect(deletes).toBe(3);
});
