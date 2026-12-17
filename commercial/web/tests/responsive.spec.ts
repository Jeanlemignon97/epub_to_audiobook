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
    // WebKit can finish an orientation change or insert a validation notice
    // between scrolling and measuring. Require the whole target to fit.
    await expect
      .poll(async () =>
        last.evaluate((el) => {
          el.scrollIntoView({ block: "center", behavior: "instant" });
          const { top, bottom } = el.getBoundingClientRect();
          return top >= 0 && bottom <= innerHeight - 10;
        }),
      )
      .toBe(true);
    await expect(last).toBeInViewport({ ratio: 1 });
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
