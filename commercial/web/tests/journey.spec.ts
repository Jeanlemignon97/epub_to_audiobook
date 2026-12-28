import { test, expect } from "@playwright/test";
test("EPUB réel, voix système, écoute, reprise et forfait local", async ({
  page,
  browser,
  baseURL,
}) => {
  await page.goto("/");
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.getByText("Essayer avec « La traversée »").click();
  await button("Préparer l’écoute").click();
  await expect(page.getByText("Le départ", { exact: true })).toBeVisible();
  await button("Écouter un extrait du premier chapitre choisi").click();
  await expect
    .poll(() =>
      page.locator("audio").evaluate((a: HTMLAudioElement) => a.duration),
    )
    .toBeGreaterThan(0);
  await button("Lancer la conversion").click();
  await expect(
    page.getByRole("heading", { name: "Ma bibliothèque" }),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByText("Prêt à écouter", { exact: true })).toBeVisible({
    timeout: 45000,
  });
  // A new user action in a separate tab has its own Idempotency-Key.
  const duplicate = await browser.newPage({ baseURL });
  await duplicate.goto("/#import");
  await duplicate
    .locator('input[type="file"]')
    .setInputFiles("public/traversee.epub");
  await duplicate.getByRole("checkbox").check();
  await duplicate.getByRole("button", { name: "Préparer l’écoute" }).click();
  await expect(
    duplicate.getByRole("button", { name: "Déjà converti avec cette voix" }),
  ).toBeDisabled();
  await duplicate.close();
  await page.reload();
  await expect(page.getByLabel("Supprimer · La traversée")).toHaveCount(1);
  await button("Reprendre").click();
  await expect(page.getByText(/Le quai était/)).toBeVisible();
  const player = page.locator("audio");
  for (const rate of [0.75, 0.8, 0.9, 1, 1.2, 1.5, 2]) {
    await page.getByLabel("Vitesse").selectOption(String(rate));
    await expect
      .poll(() => player.evaluate((a: HTMLAudioElement) => a.playbackRate))
      .toBe(rate);
  }
  await button("Lecture").click();
  await expect
    .poll(() => player.evaluate((a: HTMLAudioElement) => a.currentTime))
    .toBeGreaterThan(0.1);
  await button("Chapitre suivant").click();
  await expect
    .poll(() =>
      player.evaluate((a: HTMLAudioElement) => !a.paused && a.currentTime > 0),
    )
    .toBe(true);
  await button("Pause").click();
  await expect(page.getByText(/La mer avait pris/)).toBeVisible();
  await expect
    .poll(() => player.evaluate((a: HTMLAudioElement) => a.duration))
    .toBeGreaterThan(1);
  await page.getByRole("slider").press("Home");
  await page.getByRole("slider").press("ArrowRight");
  await button("Ajouter un signet").click();
  await expect(button("Supprimer le signet 1")).toBeVisible();
  await button("Bibliothèque").click();
  await expect(page.getByText(/Au large ·/)).toBeVisible();
  const second = await browser.newPage({ baseURL });
  await second.goto("/");
  await second.getByRole("button", { name: "Reprendre" }).click();
  await expect(second.getByText(/La mer avait pris/)).toBeVisible();
  await expect(second.getByLabel("Vitesse")).toHaveValue("2");
  await expect(second.getByLabel("Supprimer le signet 1")).toBeVisible();
  await expect
    .poll(() =>
      second.locator("audio").evaluate((a: HTMLAudioElement) => a.currentTime),
    )
    .toBeGreaterThan(0);
  await second.close();
  await button("Compte").click();
  await page
    .getByRole("button", { name: /WaveNet.*200.*caractères.*4,99/ })
    .click();
  await expect(page.getByText(/Simulation enregistrée/)).toBeVisible();
  await button("Résilier en fin de période").click();
  await button("Annuler la résiliation").click();
  await button("Pilotage").click();
  await expect(page.getByText("Marge par abonné")).toBeVisible();
  await button("Livres").click();
  await page.getByLabel("Supprimer · La traversée").click();
  await button("Confirmer la suppression").click();
  await expect(button("Ajouter un EPUB")).toBeVisible();
});

test("Feuilleter indépendamment du son, reprendre et revenir au suivi", async ({
  page,
  browser,
  baseURL,
}) => {
  await page.goto("/");
  // Use the local demo or create it if this scenario runs in isolation.
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await expect(
    page.getByRole("heading", { name: "Ma bibliothèque" }),
  ).toBeVisible();
  if (await button("Essayer avec « La traversée »").isVisible()) {
    await button("Essayer avec « La traversée »").click();
    await button("Préparer l’écoute").click();
    await button("Lancer la conversion").click();
  }
  await expect(page.getByText("Prêt à écouter", { exact: true })).toBeVisible({
    timeout: 45000,
  });
  await button("Lire et écouter").click();
  const toc = page.getByLabel("Sommaire");
  await expect(page.getByText(/Le quai était/)).toBeVisible();
  await button("Lecture").click();
  await button("Page suivante").click();
  await expect(toc).toHaveValue("0");
  await expect(page.getByText(/La mer avait pris/)).toBeVisible();
  await expect
    .poll(() =>
      page.locator("audio").evaluate((a: HTMLAudioElement) => a.currentTime),
    )
    .toBeGreaterThan(0.1);
  await button("Pause").click();
  await button("Ajouter un signet").click();
  await button("Livre seul").click();
  await expect(button("Lecture")).toBeHidden();
  await expect(toc).toHaveValue("1");
  await Promise.all([
    page.waitForResponse(
      (r) =>
        r.url().endsWith("/reading") &&
        r.request().postDataJSON().anchor >
          r.request().postDataJSON().bookmarks[0]?.anchor,
    ),
    page.getByLabel("Livre paginé").press("ArrowRight"),
  ]);
  await page.reload();
  await expect(toc).toHaveValue("2");
  await expect(button("Page précédente")).toBeEnabled();
  await expect(button("Page suivante")).toBeDisabled();
  await page.getByRole("button", { name: /^Chapitre 2 .*Au large/ }).click();
  await expect(toc).toHaveValue("1");
  await button("Agrandir le texte").click();
  await expect(page.getByText(/La mer avait pris/)).toBeVisible();
  await button("Bibliothèque").click();
  await expect(page.getByText(/· Chapitre 2/)).toBeVisible();
  const second = await browser.newPage({ baseURL });
  await second.goto("/");
  await second
    .getByRole("button", { name: "Lire le livre", exact: true })
    .click();
  await expect(second.getByLabel("Sommaire")).toHaveValue("1");
  await second.getByRole("button", { name: "Avec audio" }).click();
  await second.getByRole("button", { name: "Suivre l’audio" }).click();
  await expect(second.getByText(/Le quai était/)).toBeVisible();
  await second.close();
  await page.getByLabel("Supprimer · La traversée").click();
  await button("Confirmer la suppression").click();
  await expect(button("Ajouter un EPUB")).toBeVisible();
});
