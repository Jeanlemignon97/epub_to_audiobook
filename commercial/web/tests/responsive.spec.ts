import { test, expect, type Page } from "@playwright/test";

const title =
  "La longue traversée du grand archipel et les paysages que je ne pourrai jamais oublier";
const book = {
  id: "a",
  title,
  author: "Évangéline du Pays des grandes îles",
  status: "ready",
  cover: false,
  voice: "edge-fr-FR-HenriNeural",
  progress: 100,
  state: {
    chapter: 0,
    position: 0,
    favorite: true,
    bookmarks: [{ chapter: 0, position: 12 }],
  },
  chapters: [
    {
      title,
      characters: 35000,
      ready: true,
      duration: 3500,
      voice: "edge-fr-FR-HenriNeural",
    },
  ],
};
const account = {
  email: "lecteur" + "gypj".repeat(16) + "@example.test",
  admin: true,
  monthly_allowance: 400000,
  monthly_price_cents: 1499,
  topups: [
    { product: "200", characters: 200000, cents: 499 },
    { product: "400", characters: 400000, cents: 899 },
    { product: "800", characters: 800000, cents: 1699 },
  ],
  local: true,
  expires_at: 2000000000,
  azure_balance: 0,
  azure_available: 0,
  azure_price_cents: 799,
  azure_pack: 200000,
  monthly: 200000,
  packs: 90000,
  available: 290000,
  prefs: { speed: 1, font: 22, theme: "dark" },
};
const report = {
  month: "2026-12",
  active: 22,
  azure_sales: 5,
  azure_eur: 14.95,
  alert: true,
  users: [
    {
      id: "a6123c94f10f",
      bytes: 1050,
      characters: 1500000,
      voice_eur: 11,
      estimated: true,
    },
  ],
};
async function mock(page: Page, profile = account) {
  let populated = false;
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname.split("/").pop();
    let json: unknown;
    switch (path) {
      case "account":
        json = profile;
        break;
      case "books":
        json = populated
          ? [
              book,
              {
                ...book,
                id: "b",
                status: "failed",
                error:
                  "La conversion a été interrompue. Vérifiez votre connexion puis réessayez.",
              },
              { ...book, id: "c", status: "running", progress: 13, eta: 3599 },
              { ...book, id: "d", status: "queued", progress: 0, eta: null },
              { ...book, id: "e", status: "running", progress: 0, eta: null },
              { ...book, id: "f", status: "running", progress: 99, eta: 0 },
            ]
          : [];
        break;
      case "voices":
        json = profile.local
          ? [
              {
                id: "edge-fr-FR-HenriNeural",
                label: "Henri · Microsoft Edge",
                lang: "fr-FR",
                requires_azure: false,
              },
            ]
          : [
              {
                id: "fr-FR-Wavenet-G",
                label: "Google WaveNet G",
                lang: "fr-FR",
                requires_azure: false,
              },
              {
                id: "fr-FR-HenriNeural",
                label: "Azure Henri",
                lang: "fr-FR",
                requires_azure: true,
              },
            ];
        break;
      case "text":
        json = {
          text: "Après un long voyage, ils y arrivèrent enfin. ".repeat(60),
        };
        break;
      case "admin":
        json = {
          ...Object.fromEntries(
            "churn churn_rate mrr_eur recharges recharges_eur characters bytes voice_eur stripe_eur social_eur fixed_eur infra_eur incidents_eur costs_eur net_eur margin_eur budget_eur"
              .split(" ")
              .map((k) => [k, 1521.73]),
          ),
          ...report,
        };
        break;
      default:
        return route.fulfill({ status: 404 });
    }
    await route.fulfill({ json });
  });
  return () => {
    populated = true;
  };
}
const sizes = [
  [320, 640],
  [390, 844],
  [600, 900],
  [1024, 1366],
  [844, 390],
  [1366, 1024],
  [640, 320],
];

test("Un seul chapitre avance et se termine sans recharger la bibliothèque", async ({
  page,
}) => {
  await mock(page);
  let state = { status: "running", progress: 0, eta: null as number | null };
  await page.route("**/api/v1/books", (route) =>
    route.fulfill({
      json: [
        {
          ...book,
          ...state,
          chapters: [{ ...book.chapters[0], ready: state.status === "ready" }],
        },
      ],
    }),
  );
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/");
  const bar = page.getByRole("progressbar", { name: "Conversion de " + title });
  await expect(page.getByText(/Calcul du temps restant/)).toBeVisible();
  await expect(bar).not.toHaveAttribute("value");
  state = { status: "running", progress: 16, eta: 54 };
  await expect(page.getByText("Conversion · 16 %")).toBeVisible();
  await expect(page.getByText("Encore environ 54 s")).toBeVisible();
  await expect(bar).toHaveAttribute("value", "16");
  await page.reload();
  await expect(bar).toHaveAttribute("value", "16");
  state = { status: "running", progress: 99, eta: 0 };
  await expect(page.getByText("Finalisation du fichier audio")).toBeVisible();
  await expect(bar).toHaveAttribute("value", "99");
  state = { status: "ready", progress: 100, eta: null };
  await expect(page.getByText("Prêt à écouter")).toBeVisible();
  await expect(bar).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Lire et écouter" }),
  ).toBeEnabled();
});

async function check(page: Page, width: number, height: number, scale: number) {
  await page.setViewportSize({ width, height });
  await page.evaluate((scale) => {
    const style = document.documentElement.style;
    style.fontSize = scale * 100 + "%";
    style.setProperty("--safe-t", "19px");
    style.setProperty("--safe-l", "12px");
    style.setProperty("--safe-r", "12px");
    style.setProperty("--safe-b", "30px");
  }, scale);
  const defects = await page.evaluate(() => {
    const errors: string[] = [];
    if (document.documentElement.scrollWidth > innerWidth + 1)
      errors.push("document");
    for (const el of document.querySelectorAll<HTMLElement>(
      "button,h1,h2,h3,p,strong,dt,dd,label,a,input,select,progress,.testmode",
    )) {
      const r = el.getBoundingClientRect();
      if (!r.width) continue;
      if (r.left < 11 || r.right > innerWidth - 11)
        errors.push("safe " + el.tagName + " " + r.left + " " + r.right);
      if (
        !el.matches("select,input") &&
        ((el.scrollWidth > el.clientWidth + 2 && el.clientWidth > 0) ||
          (el.scrollHeight > el.clientHeight + 2 && el.clientHeight > 0) ||
          getComputedStyle(el).textOverflow === "ellipsis")
      )
        errors.push("clip " + el.outerHTML.slice(0, 95));
      if (
        el.matches("button,a,select,input:not([type=checkbox])") &&
        (r.height < 47.9 || r.width < 47.9)
      )
        errors.push("target " + el.outerHTML.slice(0, 100));
    }
    const split = document.querySelector(".split, .login");
    if (
      split &&
      getComputedStyle(split).gridTemplateColumns.split(" ").length > 1 !==
        innerWidth >= 840
    )
      errors.push("split");
    return errors;
  });
  expect(defects, page.url() + " " + width + " scale " + scale).toEqual([]);
  const last = page.locator("button:visible").last();
  if (await last.count()) {
    // WebKit can scroll back to the focused field after an orientation change.
    // Retry the scroll and both visibility checks together once the viewport settles.
    await expect(async () => {
      const fits = await last.evaluate((el) => {
        el.scrollIntoView({ block: "center", behavior: "instant" });
        const { top, bottom } = el.getBoundingClientRect();
        return top >= 0 && bottom <= innerHeight - 10;
      });
      expect(fits).toBe(true);
      await expect(last).toBeInViewport({ ratio: 1, timeout: 500 });
    }).toPass({ timeout: 12000 });
  }
}
for (const scale of [1, 1.3])
  test("reflow, dynamic data and keyboard " + scale, async ({ page }) => {
    test.setTimeout(180000);
    const populate = await mock(page);
    await page.goto("/");
    const verify = async () => {
      for (const [w, h] of sizes) await check(page, w, h, scale);
    };
    await expect(page.getByText("Ajouter un EPUB")).toBeVisible();
    await verify();
    populate();
    for (const [route, marker] of [
      ["home", "Reprendre la lecture"],
      ["import", "Ajouter un livre"],
      ["edit/a", "Avant de convertir"],
      ["reader/a", "Sommaire"],
      ["account", "Recharges facultatives"],
      ["admin", "Marge par abonné"],
    ]) {
      await page.goto("/?view=" + route + "#" + route);
      await expect(page.getByText(marker).first()).toBeVisible();
      if (route === "home") {
        const status = page.getByRole("status");
        await expect(
          status.filter({ hasText: "En attente" }).locator("progress"),
        ).not.toHaveAttribute("value");
        await expect(
          status
            .filter({ hasText: "Calcul du temps restant" })
            .locator("progress"),
        ).not.toHaveAttribute("value");
        await expect(
          status
            .filter({ hasText: /Encore environ 59\smin 59\ss/ })
            .locator("progress"),
        ).toHaveAttribute("value", "13");
        await expect(
          status
            .filter({ hasText: "Finalisation du fichier audio" })
            .locator("progress"),
        ).toHaveAttribute("value", "99");
      }
      await verify();
    }
    await page.route("https://**", (r) => r.abort());
    await page.goto("http://127.0.0.1:5183/");
    await expect(page.getByLabel("Adresse e-mail")).toBeVisible();
    await verify();
    for (const [w, h] of sizes) {
      await page.setViewportSize({ width: w, height: Math.max(260, h - 280) });
      const input = page.getByLabel("Adresse e-mail");
      await input.fill("abc");
      await input.evaluate((el) => el.scrollIntoView({ block: "center" }));
      await expect(input).toBeInViewport({ ratio: 1 });
      expect(
        await input.evaluate((el: HTMLInputElement) => el.checkValidity()),
      ).toBe(false);
      const action = page.getByText("Recevoir un code");
      await action.evaluate((el) => el.scrollIntoView({ block: "center" }));
      await expect(action).toBeInViewport({ ratio: 1 });
    }
  });
for (const scale of [1, 1.3])
  test(
    "Lien Supabase, saisie, attente et erreurs " + scale,
    async ({ page }) => {
      let status = 429;
      let release!: () => void;
      const gate = new Promise<void>((resolve) => (release = resolve));
      const calls: unknown[] = [];
      await page.route(
        "https://demo.supabase.co/auth/v1/otp**",
        async (route) => {
          const request = route.request();
          const headers = {
            "access-control-allow-origin": "*",
            "access-control-allow-methods": "POST, OPTIONS",
            "access-control-allow-headers":
              request.headers()["access-control-request-headers"] || "*",
          };
          if (request.method() === "OPTIONS")
            return route.fulfill({ status: 204, headers });
          calls.push(request.postDataJSON());
          await gate;
          return route.fulfill({
            status,
            headers,
            json: status === 429 ? { message: "rate limited" } : {},
          });
        },
      );
      await page.goto("http://127.0.0.1:5184/?code=expired");
      await expect(
        page.getByText(/Cloudflare R2 en Union européenne/),
      ).toBeVisible();
      const input = page.getByLabel("Adresse e-mail");
      const action = page.getByRole("button", {
        name: "Recevoir un lien de connexion",
      });
      await expect(page.getByRole("alert")).toContainText("expiré");
      await expect(page).toHaveURL("http://127.0.0.1:5184/");
      await expect(page.getByText("Continuer avec Google")).toHaveCount(0);
      for (const [w, h] of sizes) {
        await check(page, w, h, scale);
        await input.fill("invalide");
        await check(page, w, Math.max(260, h - 280), scale);
        await action.click();
        await expect(input).toBeFocused();
        await expect(input).toBeInViewport();
        // Dismiss native validation before emulating the next orientation.
        await input.blur();
      }
      await input.fill(account.email);
      await action.click();
      await page
        .locator("form")
        .evaluate((form: HTMLFormElement) => form.requestSubmit());
      await expect(
        page.getByRole("button", { name: "Connexion en cours…" }),
      ).toBeDisabled();
      await check(page, 320, 320, scale);
      release();
      await expect(page.getByRole("alert")).toContainText("Trop de demandes");
      expect(calls).toHaveLength(1);
      expect(calls[0]).toMatchObject({
        create_user: true,
        email: account.email,
        code_challenge_method: "s256",
      });
      status = 200;
      await action.click();
      await expect(page.getByRole("status")).toContainText("dernier lien");
      await expect(input).not.toBeEditable();
      for (const [w, h] of sizes) await check(page, w, h, scale);
      await page.getByRole("button", { name: /Changer d’adresse/ }).click();
      await expect(input).toBeEditable();
      const populate = await mock(page, { ...account, admin: false });
      await page.route("**/api/v1/session", (route) =>
        route.fulfill({ status: 204 }),
      );
      await page.evaluate(() => {
        localStorage.setItem(
          "sb-demo-auth-token",
          JSON.stringify({
            user: { id: "reader" },
            access_token: "mock-token",
            refresh_token: "mock-refresh",
            token_type: "bearer",
            expires_at: Math.floor(Date.now() / 1000) + 3600,
          }),
        );
      });
      populate();
      await page.reload();
      await expect(
        page.getByText("Stockage privé R2 en Europe · Paiements simulés"),
      ).toBeVisible();
      for (const [w, h] of sizes) await check(page, w, h, scale);
    },
  );

for (const scale of [1, 1.3])
  test("Essentiel, pack Azure et expiration " + scale, async ({ page }) => {
    test.setTimeout(120000);
    const profile = { ...account, local: false };
    const populate = await mock(page, profile);
    populate();
    const purchases: string[] = [];
    await page.route("**/api/v1/checkout", async (r) => {
      purchases.push(r.request().postDataJSON().product);
      profile.azure_balance = profile.azure_available = 200000;
      await r.fulfill({ json: { url: "" } });
    });
    const verify = async () => {
      for (const [w, h] of sizes) await check(page, w, h, scale);
    };
    await page.goto("/#edit/a");
    const select = page.getByRole("combobox", { name: "Voix" });
    const preview = page.getByRole("button", { name: /Écouter un extrait/ });
    const launch = page.getByRole("button", { name: "Lancer la conversion" });
    await expect(select).toHaveValue("fr-FR-Wavenet-G");
    await expect(page.getByText(/Incluse dans Essentiel/)).toBeVisible();
    await expect(launch).toBeEnabled();
    await select.selectOption("fr-FR-HenriNeural");
    await expect(preview).toBeDisabled();
    await expect(launch).toHaveCount(0);
    await expect(page.getByText(/Pack Azure.*7,99/)).toBeVisible();
    await verify();
    await page.getByRole("button", { name: "Voir le pack Azure" }).click();
    const buy = page.getByRole("button", {
      name: /Ajouter le pack.*7,99/,
    });
    await expect(buy).toBeEnabled();
    expect(purchases).toEqual([]);
    await verify();
    await buy.click();
    await expect(page.getByText(/caractères Azure disponibles/)).toBeVisible();
    await expect(buy).toBeEnabled();
    expect(purchases).toEqual(["azure"]);
    await verify();
    await page.goto("/#edit/a");
    await select.selectOption("fr-FR-HenriNeural");
    await expect(preview).toBeEnabled();
    await expect(launch).toBeEnabled();
    await expect(page.getByText(/Solde Azure.*200.*000/)).toBeVisible();
    profile.azure_available = profile.azure_balance = 0;
    await page.reload();
    await select.selectOption("fr-FR-HenriNeural");
    await expect(preview).toBeDisabled();
    await select.selectOption("fr-FR-Wavenet-G");
    await expect(launch).toBeEnabled();
    profile.expires_at = 0;
    await page.goto("/?expired#account");
    await expect(buy).toBeDisabled();
    expect(purchases).toEqual(["azure"]);
  });
test("chargement et erreurs", async ({ page }) => {
  let resume!: () => void;
  const gate = new Promise<void>((ok) => (resume = ok));
  await page.route("**/api/v1/**", async (r) => {
    await gate;
    await r.fulfill({
      status: 503,
      json: {
        detail:
          "Échec de synchronisation de la bibliothèque privée. Réessayez dans quelques instants.",
      },
    });
  });
  await page.goto("/");
  await expect(page.getByRole("status")).toBeVisible();
  for (const [w, h] of sizes) await check(page, w, h, 1.3);
  resume();
  await expect(page.getByRole("alert")).toBeVisible();
  for (const [w, h] of sizes) await check(page, w, h, 1.3);
});

test("Une réponse perdue conserve la clé après rechargement", async ({
  page,
}) => {
  const profile = { ...account, local: false, azure_price_cents: 0 };
  const populate = await mock(page, profile);
  populate();
  const keys: string[] = [];
  await page.route("**/api/v1/books/a/preview", async (r) => {
    keys.push(r.request().headers()["idempotency-key"]);
    if (keys.length === 1) return r.abort();
    await r.fulfill({
      status: 503,
      headers: { "Idempotency-Status": "failed" },
      json: { detail: "Erreur de test" },
    });
  });
  await page.goto("/#edit/a");
  const button = page.getByRole("button", { name: /Écouter un extrait/ });
  await button.click();
  await expect(page.getByRole("alert")).toBeVisible();
  await page.reload();
  await button.click();
  await expect(page.getByText("Erreur de test")).toBeVisible();
  await button.click();
  await expect.poll(() => keys.length).toBe(3);
  expect(keys[0]).toMatch(/^[a-f0-9-]{36}$/);
  expect(keys[0]).toEqual(keys[1]);
  expect(keys[2]).not.toEqual(keys[0]);
  await page.goto("/#account");
  await expect(page.getByText("Recharges facultatives")).toBeVisible();
  await expect(page.getByText("Pack Azure")).toHaveCount(0);
});

test("Essai Google local limité par défaut au chapitre choisi", async ({
  page,
}) => {
  const populate = await mock(page);
  populate();
  await page.route("**/api/v1/books", (route) =>
    route.fulfill({
      json: [
        {
          ...book,
          voice: null,
          chapters: Array.from({ length: 121 }, (_, i) => ({
            ...book.chapters[0],
            title: title + i,
            ready: false,
            voice: null,
          })),
        },
      ],
    }),
  );
  await page.route("**/api/v1/voices", (route) =>
    route.fulfill({
      json: [
        {
          id: "fr-FR-Wavenet-G",
          label: "Google WaveNet G",
          lang: "fr-FR",
          requires_azure: false,
        },
      ],
    }),
  );
  await page.goto("/#edit/a");
  const notice = page.getByText(/peut facturer la synthèse/);
  await expect(notice).toBeVisible();
  const from = page.getByRole("combobox", { name: "Du chapitre" });
  const end = page.getByLabel("Jusqu’au chapitre inclus");
  await expect(end).toHaveValue("0");
  await from.selectOption("6");
  await expect(end).toHaveValue("6");
  await expect(page.getByText("1 chapitre sélectionné sur 121")).toBeVisible();
  for (const scale of [1, 1.3])
    for (const [w, h] of sizes) await check(page, w, h, scale);
  await end.selectOption("7");
  await expect(
    page.getByText("2 chapitres sélectionnés sur 121"),
  ).toBeVisible();
  await page.route("**/preview", (route) =>
    route.fulfill({
      status: 503,
      json: {
        detail: "Accès Google refusé. Vérifiez le projet et la facturation.",
      },
    }),
  );
  await page.getByRole("button", { name: /Écouter un extrait/ }).click();
  await expect(page.getByText(/Accès Google refusé/)).toBeVisible();
  await check(page, 320, 640, 1.3);
});

test("Pages adaptables, texte complet et ancre indépendante du format", async ({
  page,
}) => {
  const chapters = book.chapters;
  const text =
    title +
    "\n\n" +
    Array.from(
      { length: 90 },
      (_, i) => "Île n°" + i + " 🌊, voyageurs joyeux sur le quai.",
    ).join("\n\n") +
    "\n\n" +
    "gyp".repeat(155);
  const c = { ...chapters[0], characters: Array.from(text).length };
  const item = { ...book, chapters: [c] };
  (await mock(page, { ...account, prefs: { ...account.prefs, font: 18 } }))();
  await page.route("**/books", (r) => r.fulfill({ json: [item] }));
  await page.route("**/text", (r) => r.fulfill({ json: { text } }));
  await page.route("**/preferences", (r) => r.fulfill({ status: 204 }));
  let anchor = 0;
  await page.route("**/reading", (r) => {
    const point = r.request().postDataJSON();
    anchor = point.anchor;
    return r.fulfill({ json: { ...item, state: { ...item.state, ...point } } });
  });
  await page.goto("/#reader/a/read");
  const copies = page.locator(".leaf:visible .leaf-copy");
  await expect(copies.first()).toContainText(title);
  await expect(page.getByLabel("Pages de l’édition")).toHaveCount(0);
  await page.getByLabel("Page suivante").click();
  await expect.poll(() => anchor).toBeGreaterThan(0);
  const passage = Array.from(text).slice(anchor).join("").split(/\s/)[0];
  await page.getByLabel("Agrandir le texte").click();
  for (const scale of [1, 1.3])
    for (const [w, h] of sizes) {
      await check(page, w, h, scale);
      await expect(copies).toHaveCount(
        w >= 840 && w - 24 >= 40 * 20 * scale ? 2 : 1,
      );
      await expect
        .poll(async () => (await copies.allTextContents()).join(" "))
        .toContain(passage);
      await expect
        .poll(() =>
          page
            .locator(".leaf-space:visible")
            .evaluateAll((els) =>
              els.every(
                (e) =>
                  e.scrollHeight <= e.clientHeight + 1 &&
                  e.scrollWidth <= e.clientWidth + 1,
              ),
            ),
        )
        .toBe(true);
    }
  await page.setViewportSize({ width: 600, height: 900 });
  await page.evaluate(() => (document.documentElement.style.fontSize = "100%"));
  await expect(copies).toHaveCount(1);
  const prev = page.getByLabel("Page précédente"),
    next = page.getByLabel("Page suivante");
  while (await prev.isEnabled()) await prev.click();
  const pieces: string[] = [];
  for (let n = 0; n < 100; n++) {
    pieces.push(await copies.first().innerText());
    if (await next.isDisabled()) break;
    await next.click();
  }
  expect(pieces.join("").replace(/\s+/gu, "")).toEqual(
    text.replace(/\s+/gu, ""),
  );
});
test("Références réelles, chargement, erreur, nouvelle tentative et texte vide", async ({
  page,
}) => {
  (await mock(page))();
  const text = "Autrefois, le voyage commençait au port. ".repeat(100);
  const end = "Enfin, au loin, le phare.";
  const item = {
    ...book,
    chapters: [
      {
        ...book.chapters[0],
        characters: text.length + end.length,
        print_pages: [
          { offset: 0, label: "xiv" },
          { offset: text.length, label: "72" },
        ],
      },
    ],
  };
  await page.route("**/books", (r) => r.fulfill({ json: [item] }));
  await page.route("**/reading", (r) => r.fulfill({ json: item }));
  let release!: () => void;
  const delayed = new Promise<void>((ok) => (release = ok));
  let attempts = 0;
  await page.route("**/text", async (r) => {
    await delayed;
    if (++attempts === 1)
      return r.fulfill({
        status: 400,
        json: { detail: "Erreur provisoire du chapitre." },
      });
    await r.fulfill({ json: { text: attempts === 2 ? text + end : "" } });
  });
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/#reader/a/read");
  await expect(page.getByText("Ouverture du chapitre…")).toBeVisible();
  release();
  await expect(page.getByText("Erreur provisoire du chapitre.")).toBeVisible();
  await check(page, 320, 640, 1.3);
  await page.getByText("Recharger le texte").click();
  await expect(page.locator(".leaf-foot:visible")).toHaveText("p. xiv");
  await page.getByLabel("Pages de l’édition").selectOption(String(text.length));
  await expect(page.locator(".leaf-copy:visible")).toHaveText(end);
  await expect(page.locator(".leaf-foot:visible")).toHaveText("p. 72");
  await page.reload();
  await expect(page.getByText("Aucun texte dans cette section.")).toBeVisible();
  await expect(page.getByLabel("Page suivante")).toBeDisabled();
});

// Real media element, no remote or billed audio. A silent PCM recording lets
// the browser exercise playback, seeking and actual pause events.
function silence(seconds: number) {
  const rate = 8000,
    bytes = seconds * rate * 2,
    b = Buffer.alloc(44 + bytes);
  b.write("RIFF");
  b.writeUInt32LE(36 + bytes, 4);
  b.write("WAVEfmt ", 8);
  b.writeUInt32LE(16, 16);
  b.writeUInt16LE(1, 20);
  b.writeUInt16LE(1, 22);
  b.writeUInt32LE(rate, 24);
  b.writeUInt32LE(rate * 2, 28);
  b.writeUInt16LE(2, 32);
  b.writeUInt16LE(16, 34);
  b.write("data", 36);
  b.writeUInt32LE(bytes, 40);
  return b;
}

async function timedReader(page: Page) {
  (
    await mock(page, {
      ...account,
      prefs: { speed: 1, theme: "dark", font: 18 },
    })
  )();
  const lines = [
    "La mer 🌊. ",
    "La lumière du phare guide les marins. ",
    "Les vagues et le vent ".repeat(135) + "retombent. ",
    "Enfin le port !",
  ];
  const text = lines.join("");
  const length = Array.from(text).length;
  const offset = (i: number) => Array.from(lines.slice(0, i).join("")).length;
  const timeline = {
    method: "words",
    sentences: lines.map((_, i) => ({
      offset: offset(i),
      ms: [0, 2000, 3800, 29000][i],
    })),
    words: [
      { offset: offset(2) + 7, ms: 4100 },
      { offset: offset(2) + 2680, ms: 24500 },
    ],
  };
  const item = {
    ...book,
    chapters: [{ ...book.chapters[0], characters: length, duration: 32 }],
  };
  await page.route("**/books", (r) => r.fulfill({ json: [item] }));
  await page.route("**/text", (r) => r.fulfill({ json: { text, timeline } }));
  await page.route("**/reading", (r) =>
    r.fulfill({
      json: {
        ...item,
        state: { ...item.state, ...r.request().postDataJSON() },
      },
    }),
  );
  await page.route("**/preferences", (r) =>
    r.fulfill({ json: r.request().postDataJSON() }),
  );
  const audio = silence(32);
  await page.route("**/audio", (r) => {
    const range = r
      .request()
      .headers()
      .range?.match(/bytes=(\d+)-(\d*)/);
    if (!range) return r.fulfill({ body: audio, contentType: "audio/wav" });
    const a = Number(range[1]),
      b = range[2]
        ? Math.min(Number(range[2]), audio.length - 1)
        : audio.length - 1;
    return r.fulfill({
      status: 206,
      contentType: "audio/wav",
      headers: {
        "Content-Range": "bytes " + a + "-" + b + "/" + audio.length,
        "Accept-Ranges": "bytes",
      },
      body: audio.subarray(a, b + 1),
    });
  });
  await page.goto("/#reader/a");
  const mark = page.locator("mark.spoken:visible");
  await expect(mark.first()).toHaveText("La mer 🌊.");
  const audioTag = page.locator("audio");
  await expect
    .poll(() => audioTag.evaluate((a: HTMLAudioElement) => a.readyState))
    .toBeGreaterThan(0);
  return { mark, audioTag };
}

test("Suivi de la voix, feuilletage manuel et retour au passage en cours", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const { mark, audioTag } = await timedReader(page);
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const seek = async (s: number) =>
    audioTag.evaluate((a: HTMLAudioElement, x) => {
      a.currentTime = x;
    }, s);
  await seek(2.2);
  await expect(mark).toHaveText("La lumière du phare guide les marins.");
  await seek(4.2);
  await expect(mark.first()).toContainText("Les vagues");
  const status = page.locator(".reading-progress");
  await expect(status).toContainText("0 %");
  await seek(24.6);
  await expect(status).not.toContainText("· 0 %");
  await expect(mark.first()).toContainText("vagues");
  await seek(30);
  await expect(mark).toHaveText("Enfin le port !");
  await button("Page précédente").click();
  await expect(mark).toHaveCount(0);
  await seek(2.5);
  await expect(mark).toHaveCount(0);
  await button("Suivre l’audio").click();
  await expect(mark).toHaveText("La lumière du phare guide les marins.");
  await button("Livre seul").click();
  await expect(mark).toHaveCount(0);
  await button("Avec audio").click();
  await button("Suivre l’audio").click();
  await button("Agrandir le texte").click();
  await page.getByLabel("Minuterie", { exact: true }).selectOption("60");
  for (const scale of [1, 1.3])
    for (const [w, h] of sizes) {
      await check(page, w, h, scale);
      await expect(mark.first()).toContainText("La lumière");
      await expect(page.getByRole("timer")).toBeVisible();
      await expect
        .poll(() =>
          page
            .locator(".leaf-space:visible")
            .evaluateAll((els) =>
              els.every((e) => e.scrollHeight <= e.clientHeight + 1),
            ),
        )
        .toBe(true);
    }
});

test("Minuterie en temps réel, changement, annulation et arrêt à zéro", async ({
  page,
}) => {
  await page.clock.install();
  const { audioTag } = await timedReader(page);
  const menu = page.getByLabel("Minuterie", { exact: true }),
    timer = page.getByRole("timer");
  await menu.selectOption("5");
  await expect(timer).toHaveText("05:00");
  await page.getByLabel("Vitesse").selectOption("2");
  await page.clock.fastForward(3500);
  await expect(timer).toHaveText(/04:5[67]/);
  await menu.selectOption("15");
  await expect(timer).toHaveText("15:00");
  await menu.selectOption("0");
  await page.clock.fastForward(910000);
  await expect(timer).toHaveCount(0);
  await menu.selectOption("5");
  await page.getByRole("button", { name: "Lecture", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Pause", exact: true }),
  ).toBeVisible();
  await page.clock.fastForward(301000);
  await expect(menu).toHaveValue("0");
  await expect(timer).toHaveCount(0);
  await expect
    .poll(() => audioTag.evaluate((a: HTMLAudioElement) => a.paused))
    .toBe(true);
});

test("Bêta privée sur invitation, sans inscription ni paiement", async ({
  page,
}) => {
  const origin = "http://127.0.0.1:5185";
  let sent = false;
  await page.route("https://demo.supabase.co/**", (r) => {
    const req = r.request();
    if (req.method() === "POST") {
      const url = new URL(req.url());
      expect(url.pathname).toBe("/auth/v1/otp");
      expect(url.searchParams.get("redirect_to")).toBe(origin + "/");
      expect(req.postDataJSON().create_user).toBe(false);
      expect(req.postDataJSON().code_challenge).toBeTruthy();
      sent = true;
    }
    return r.fulfill({
      json: {},
      headers: {
        "access-control-allow-origin": "*",
        "access-control-allow-methods": "POST, OPTIONS",
        "access-control-allow-headers":
          req.headers()["access-control-request-headers"] || "*",
      },
    });
  });
  await page.goto(origin);
  const input = page.getByLabel("Adresse e-mail");
  await expect(input).toBeVisible();
  await input.focus();
  for (const scale of [1, 1.3]) {
    for (const [w, h] of [...sizes, [320, 350]]) await check(page, w, h, scale);
  }
  await input.fill("invite@example.test");
  const sendLink = page.getByText("Recevoir un lien de connexion");
  await sendLink.evaluate((el) =>
    el.scrollIntoView({ block: "center", behavior: "instant" }),
  );
  await expect(sendLink).toBeInViewport({ ratio: 0.99 });
  await sendLink.click({ timeout: 6000 });
  await expect(page.getByText(/Consultez vos e-mails/)).toBeVisible();
  expect(sent).toBe(true);
  await check(page, 320, 640, 1.3);
  await page.evaluate(() =>
    localStorage.setItem(
      "sb-demo-auth-token",
      JSON.stringify({
        user: { id: "reader" },
        access_token: "mock-access",
        refresh_token: "mock-refresh",
        token_type: "bearer",
        expires_at: Math.floor(Date.now() / 1000) + 3600,
      }),
    ),
  );
  await page.route("**/api/v1/**", (r) => {
    const endpoint = new URL(r.request().url()).pathname.split("/").pop();
    if (endpoint === "session") return r.fulfill({ status: 204 });
    return r.fulfill({
      json:
        endpoint === "account"
          ? {
              ...account,
              admin: false,
              local: false,
              topups: [],
              monthly_price_cents: 0,
            }
          : [],
    });
  });
  await page.goto(origin + "/#account");
  await page.reload();
  await expect(page.getByText("Mon compte", { exact: true })).toBeVisible();
  await expect(
    page.getByText(/Aucun paiement ni renouvellement/),
  ).toBeVisible();
  await expect(
    page.getByText(/Recharges|Résilier|Stripe|Simuler|Factures/),
  ).toHaveCount(0);
  for (const scale of [1, 1.3]) {
    for (const [w, h] of sizes) await check(page, w, h, scale);
  }
});

test("Démo publique, lecture réelle sans API privée ni conversion", async ({
  page,
}) => {
  const paths: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/v1/")) paths.push(r.url());
  });
  await page.goto("http://127.0.0.1:5185/");
  await expect(page.getByText("Continuer avec Google")).toBeVisible();
  await page.getByText("Écouter la démo sans compte").click();
  await expect(
    page.getByRole("heading", { name: "Amplifiez votre ministère" }),
  ).toBeVisible();
  for (const scale of [1, 1.3])
    for (const [w, h] of sizes) await check(page, w, h, scale);
  const audio = page.locator("audio");
  await expect(audio).toHaveAttribute("src", "/demo/amplifiez-chapitre-1-narration.mp3");
  await page.getByRole("button", { name: "Lecture", exact: true }).click();
  await expect
    .poll(() => audio.evaluate((el: HTMLAudioElement) => el.currentTime))
    .toBeGreaterThan(0.25);
  await page.getByRole("button", { name: "Pause", exact: true }).click();
  await page.reload();
  await expect
    .poll(() => audio.evaluate((el: HTMLAudioElement) => el.currentTime))
    .toBeGreaterThan(0.2);
  await expect(page.getByRole("button", { name: "Chapitre suivant" })).toBeDisabled();
  // Browsers account for MP3 encoder padding differently.
  const length = await audio.evaluate((el: HTMLAudioElement) => el.duration);
  expect(Math.abs(length - 11.70)).toBeLessThan(0.1);
  await audio.evaluate(async (el: HTMLAudioElement) => {
    await el.play();
    el.currentTime = el.duration - 0.3;
  });
  await expect(
    page.getByRole("heading", { name: "Vous avez terminé la démo" }),
  ).toBeVisible();
  await check(page, 320, 640, 1.3);
  await page
    .getByRole("button", { name: "Me connecter pour convertir mes livres" })
    .click();
  await expect(
    page.getByRole("button", { name: "Continuer avec Google" }),
  ).toBeVisible();
  expect(paths).toEqual([]);
});

test("Découverte Google sans accès à la bibliothèque privée", async ({
  page,
}) => {
  await page.goto("http://127.0.0.1:5185/");
  await page.evaluate(() =>
    localStorage.setItem(
      "sb-demo-auth-token",
      JSON.stringify({
        user: {
          id: "guest",
          email: "lectrice.decouverte.avec.une.adresse.longue@example.test",
        },
        access_token: "mock",
        refresh_token: "dummy",
        token_type: "bearer",
        expires_at: Math.floor(Date.now() / 1000) + 3600,
      }),
    ),
  );
  const paths: string[] = [];
  let holdStatus = true;
  let release!: () => void;
  const waiting = new Promise<void>((resolve) => {
    release = resolve;
  });
  let status = "discovery";
  await page.route("**/api/v1/**", async (r) => {
    const url = new URL(r.request().url()).pathname;
    paths.push(url);
    if (url.endsWith("/beta/request")) {
      if (holdStatus) {
        await waiting;
        return r.fulfill({
          status: 503,
          json: {
            detail:
              "Service momentanément indisponible. Réessayez pour vérifier vos droits.",
          },
        });
      }
      if (r.request().method() === "POST") status = "pending";
      return r.fulfill({ json: { status } });
    }
    return r.fulfill({
      status: 403,
      headers: { "X-Liseo-Access": "discovery" },
      json: { detail: "Accès découverte" },
    });
  });
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Amplifiez votre ministère" }),
  ).toBeVisible();
  expect(paths).toEqual(["/api/v1/session"]);
  const accountTab = page.getByRole("button", {
    name: "Mon compte",
    exact: true,
  });
  await accountTab.click();
  await expect(page).toHaveURL(/#account$/);
  await expect(page.getByText("Vérification de votre accès…")).toBeVisible();
  await check(page, 320, 640, 1.3);
  holdStatus = false;
  release();
  await expect(page.getByRole("alert")).toContainText(
    "Service momentanément indisponible",
  );
  await check(page, 320, 640, 1.3);
  await page.getByText("Vérifier mon accès").click();
  await expect(
    page.getByRole("heading", { name: "Découverte gratuite" }),
  ).toBeVisible();
  await expect(
    page.getByText("lectrice.decouverte.avec.une.adresse.longue@example.test"),
  ).toBeVisible();
  await expect(page.getByText("Me déconnecter")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: /Premium.*à venir/ }),
  ).toBeVisible();
  const ask = page.getByRole("button", {
    name: "Demander à convertir mes livres",
  });
  await expect(ask).toBeEnabled();
  expect(paths).toEqual([
    "/api/v1/session",
    "/api/v1/beta/request",
    "/api/v1/beta/request",
  ]);
  for (const scale of [1, 1.3])
    for (const [w, h] of sizes) await check(page, w, h, scale);
  await ask.click();
  await expect(page.getByText(/Demande envoyée/)).toBeVisible();
  await expect(ask).toHaveCount(0);
  await page.reload();
  await expect(page.getByText(/Demande envoyée/)).toBeVisible();
  await page.getByRole("button", { name: "Écouter la démo" }).click();
  await expect(
    page.getByRole("heading", { name: "Amplifiez votre ministère" }),
  ).toBeVisible();
  await page.goBack();
  await expect(page.getByText(/Demande envoyée/)).toBeVisible();
  for (const [state, label] of [
    ["expired", "Votre période de conversion gratuite est terminée."],
    ["suspended", "Votre accès à la conversion est suspendu."],
    ["active", "Conversion gratuite activée"],
  ]) {
    status = state;
    await page.getByText("Vérifier mon accès").click();
    await expect(page.getByText(label, { exact: true })).toBeVisible();
    await check(page, 320, 640, 1.3);
  }
  await expect(
    page.getByRole("button", { name: "Ouvrir ma bibliothèque" }),
  ).toBeVisible();
  expect(
    paths.every((path) =>
      ["/api/v1/session", "/api/v1/beta/request"].includes(path),
    ),
  ).toBe(true);
});

test("Administration, demandes, recherche, validation, accès et solde", async ({
  page,
}) => {
  const origin = "http://127.0.0.1:5185";
  await page.goto(origin);
  await page.evaluate(() =>
    localStorage.setItem(
      "sb-demo-auth-token",
      JSON.stringify({
        user: { id: "owner" },
        access_token: "mock",
        refresh_token: "dummy",
        token_type: "bearer",
        expires_at: Math.floor(Date.now() / 1000) + 3600,
      }),
    ),
  );
  const person = {
    id: "test",
    email: "longue" + "pgy".repeat(18) + "@exemple.fr",
    joined: 1800000000,
    requested: 1800000100,
    revision: 1,
    remaining: 400000,
    status: "pending",
    valid_until: 1900000000,
  };
  const actions: string[] = [];
  let broken = true;
  await page.route("**/api/v1/**", (r) => {
    const url = new URL(r.request().url()).pathname;
    if (url.endsWith("/session")) return r.fulfill({ status: 204 });
    if (url.endsWith("/account"))
      return r.fulfill({ json: { ...account, local: false } });
    if (url.endsWith("/admin/beta/test")) {
      expect(r.request().headers()["idempotency-key"]).toBeTruthy();
      const payload = r.request().postDataJSON();
      actions.push(payload.action);
      person.status = payload.action === "suspend" ? "suspended" : "active";
      person.revision++;
      if (payload.action === "balance") person.remaining = payload.remaining;
      return r.fulfill({ status: 204 });
    }
    if (url.endsWith("/admin/beta")) {
      if (broken)
        return r.fulfill({
          status: 503,
          json: { detail: "Données momentanément indisponibles." },
        });
      return r.fulfill({
        json: {
          limit: 10,
          active: person.status === "active" ? 1 : 0,
          characters: 1199999,
          books: 320,
          estimated_eur: 5.09,
          readers: [
            person,
            ...Array.from({ length: 299 }, (_, i) => ({
              ...person,
              id: "u" + i,
              status: "discovery",
              email: "visiteur" + i + "@exemple.fr",
            })),
          ],
        },
      });
    }
    return r.fulfill({ json: [] });
  });
  await page.goto(origin + "/#admin");
  await page.reload();
  await expect(
    page.getByText("Données momentanément indisponibles."),
  ).toBeVisible();
  await check(page, 320, 640, 1.3);
  broken = false;
  await page.getByText("Réessayer").click();
  await expect(page.getByText("300", { exact: true })).toBeVisible();
  await page.getByText(/Afficher la suite/).click();
  await expect(page.getByText("visiteur36@exemple.fr")).toBeVisible();
  const search = page.getByLabel("Rechercher par e-mail");
  await search.fill("inconnu");
  await expect(page.getByText(/Aucune adresse/)).toBeVisible();
  await check(page, 320, 330, 1.3);
  await search.fill("longue");
  await search.blur(); // End keyboard entry before checking both orientations.
  for (const scale of [1, 1.3])
    for (const [w, h] of sizes) await check(page, w, h, scale);
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await click("Autoriser");
  await click("Confirmer");
  await click("Modifier le solde");
  const field = page.getByLabel("Nouveau solde");
  await field.fill("450000");
  await click("Confirmer");
  await expect(page.getByRole("alert")).toBeVisible();
  for (const scale of [1, 1.3])
    for (const [w, h] of sizes) {
      await field.focus();
      await check(page, w, h, scale);
      await check(page, w, Math.max(300, h - 250), scale);
    }
  await field.fill("1234");
  await click("Confirmer");
  await click("Prolonger");
  await click("Confirmer");
  await click("Suspendre");
  await click("Confirmer");
  await click("Réactiver");
  await click("Confirmer");
  await expect(page.getByText("Suspendre", { exact: true })).toBeVisible();
  expect(actions).toEqual([
    "approve",
    "balance",
    "extend",
    "suspend",
    "resume",
  ]);
});

test("Versets, devis, comparaison, retour et relance sur toutes les tailles", async ({
  page,
}) => {
  (await mock(page))();
  let state = "available";
  const actions: string[] = [];
  await page.route("**/chapters/0/repair", (r) => {
    if (state === "error")
      return r.fulfill({
        status: 503,
        json: { detail: "Analyse momentanément indisponible." },
      });
    if (r.request().method() === "POST") {
      const action = r.request().postDataJSON().action;
      actions.push(action);
      state = action === "restore" ? "original" : "corrected";
      return r.fulfill({ json: book });
    }
    return r.fulfill({
      json: {
        state,
        revision: "b".repeat(64),
        count: 10,
        skipped: 1,
        characters: 98,
      },
    });
  });
  await page.goto("/");
  const open = page.getByText("Corriger la prononciation").first();
  await open.click();
  const correct = page.getByText("Corriger les versets");
  await expect(correct).toBeVisible();
  for (const scale of [1, 1.3])
    for (const [w, h] of sizes) await check(page, w, h, scale);
  await correct.click();
  await expect(page.getByLabel("Après correction")).toHaveCount(1);
  await expect(page.getByLabel("Avant correction")).toHaveCount(1);
  for (const scale of [1, 1.3])
    for (const [w, h] of sizes) {
      await check(page, w, h, scale);
      const rect = await page.getByLabel("Après correction").boundingBox();
      expect(rect!.x + rect!.width).toBeLessThanOrEqual(w - 11);
    }
  await page.getByText("Restaurer l’original").click();
  await page.getByText("Réactiver la correction").click();
  await expect(page.getByText("Restaurer l’original")).toBeVisible();
  expect(actions).toEqual(["correct", "restore", "apply"]);
  await page.getByText("Fermer la comparaison").click();
  state = "error";
  await open.click();
  await expect(page.getByText("Relancer l’analyse")).toBeVisible();
  await check(page, 320, 640, 1.3);
  state = "unsafe";
  await page.getByText("Relancer l’analyse").click();
  await expect(page.getByText(/La piste reste intacte/)).toBeVisible();
  await check(page, 320, 640, 1.3);
});
