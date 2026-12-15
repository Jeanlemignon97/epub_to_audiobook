import { useEffect, useState } from "react";
import {
  active,
  euros,
  message,
  number,
  request,
  waveOffer,
  type Account,
  type Report,
} from "./api";
import { Button } from "./ui/button";
import { Notice } from "./ui/parts";
const packs = [
  ["200", 4.99],
  ["400", 8.99],
  ["800", 16.99],
] as const;
const date = (t: number) =>
  new Date(t * 1000).toLocaleDateString("fr-FR", { dateStyle: "long" });
export function Plan({
  account: a,
  refresh,
  logout,
}: {
  account: Account;
  refresh: () => Promise<void>;
  logout: () => void;
}) {
  const [busy, set] = useState(false),
    [error, fail] = useState(""),
    [note, show] = useState("");
  const ok = active(a.expires_at);
  const wave = active(a.wave_expires_at);
  async function pay(product: string) {
    if (busy) return;
    const key = "checkout-" + product;
    set(true);
    fail("");
    show("");
    try {
      const id = sessionStorage.getItem(key) || crypto.randomUUID();
      sessionStorage.setItem(key, id);
      const result = await request<{ url: string }>(
        product === "portal" ? "/portal" : "/checkout",
        "POST",
        product === "portal" ? undefined : { product, request_id: id },
      );
      sessionStorage.removeItem(key);
      if (result.url) {
        location.assign(result.url);
        return;
      }
      await refresh();
      show("Simulation enregistrée. Aucun débit bancaire.");
    } catch (e) {
      fail(message(e));
    } finally {
      set(false);
    }
  }
  return (
    <div className="flow spacious">
      <h1>Mon compte</h1>
      <div className="split">
        <div className="flow">
          <section className="panel flow">
            <h2>Essentiel</h2>
            <strong>14,99 € par mois</strong>
            <p>
              400 000 caractères par mois, soit environ 7 h 24 d’audio. Le solde
              mensuel ne se reporte pas.
            </p>
            <p>
              {a.local ? "Dans la version hébergée, " : ""}
              Azure Henri et Denise sont inclus en français, Guy et Jenny en
              anglais.
            </p>
            {ok ? (
              <>
                <strong className="accent">
                  {number(a.available)} caractères disponibles
                </strong>
                <p>
                  {number(a.monthly)} du forfait et {number(a.packs)} de
                  recharges.
                </p>
                <p>
                  {a.cancel_pending
                    ? "Accès maintenu jusqu’au "
                    : "Renouvellement prévu le "}
                  {date(a.expires_at)}
                </p>
              </>
            ) : (
              <p>
                {a.expires_at
                  ? "Abonnement expiré le " + date(a.expires_at) + "."
                  : "Aucun abonnement actif."}
              </p>
            )}
            <Button
              disabled={busy}
              onClick={() => pay(ok ? "portal" : "essential")}
            >
              {ok
                ? a.local
                  ? a.cancel_pending
                    ? "Annuler la résiliation"
                    : "Résilier en fin de période"
                  : "Abonnement, factures et résiliation"
                : "Activer Essentiel en mode test"}
            </Button>
            {!ok && !a.local && a.expires_at > 0 && (
              <Button
                variant="quiet"
                disabled={busy}
                onClick={() => pay("portal")}
              >
                Factures et moyen de paiement
              </Button>
            )}
            {note && <p role="status">{note}</p>}
            <Notice error={error} />
          </section>
          <section className="flow">
            <h2>Option Google WaveNet</h2>
            <p>
              {a.local &&
                "Simulation uniquement. Les voix Google sont disponibles dans la version hébergée. "}
              Choisissez WaveNet G en français ou C et D en anglais. L’option
              utilise votre solde de caractères.
            </p>
            {wave ? (
              <strong className="accent">
                {ok
                  ? "Option active jusqu’au "
                  : "Option suspendue, valable jusqu’au "}
                {new Date(a.wave_expires_at * 1000).toLocaleString("fr-FR", {
                  dateStyle: "long",
                  timeStyle: "short",
                })}
              </strong>
            ) : (
              <Button
                variant="quiet"
                disabled={!ok || busy}
                onClick={() => pay("wave")}
              >
                {a.local ? "Simuler l’option" : "Activer WaveNet"} ·{" "}
                {waveOffer(a)}
              </Button>
            )}
            <p>
              Paiement unique, sans renouvellement automatique. Abonnement actif
              requis. Après la fin de l’option, vos audios restent disponibles
              avec Essentiel.
            </p>
          </section>
          <p>{a.email}</p>
          {!a.local && (
            <Button variant="quiet" onClick={logout}>
              Me déconnecter
            </Button>
          )}
        </div>
        <section className="flow">
          <h2>Recharges facultatives</h2>
          <p>
            Après le forfait, vos recharges sont utilisées de la plus ancienne à
            la plus récente. Elles restent valables douze mois, même si vous
            interrompez votre abonnement.
          </p>
          {packs.map(([id, price]) => (
            <Button
              variant="quiet"
              disabled={!ok || busy}
              key={id}
              onClick={() => pay(id)}
            >
              {number(Number(id) * 1000)} caractères · {euros(price)}
            </Button>
          ))}
          <p>
            Un abonnement actif est nécessaire pour acheter ou utiliser les
            recharges. Aucun dépassement automatique.
          </p>
          <h2>Mes données</h2>
          <p>
            Votre bibliothèque est privée. Vous pouvez supprimer chaque livre à
            tout moment. Après expiration, les livres, le texte, l’audio et la
            progression sont suspendus pendant 120 jours puis supprimés. Nous
            vous prévenons aux jours 90 et 113. Réactivez avant la suppression
            pour tout retrouver.
          </p>
          {a.expires_at > 0 && !ok && (
            <p>Échéance de conservation · {date(a.expires_at + 120 * 86400)}</p>
          )}
        </section>
      </div>
    </div>
  );
}

export function Admin() {
  const [r, set] = useState<Report>(),
    [error, fail] = useState("");
  useEffect(() => {
    request<Report>("/admin")
      .then(set)
      .catch((e) => fail(message(e)));
  }, []);
  if (!r)
    return error ? (
      <Notice error={error} />
    ) : (
      <p role="status">Calcul des indicateurs…</p>
    );
  const metrics = [
    ["Abonnés actifs", number(r.active)],
    ["Revenus mensuels récurrents", euros(r.mrr_eur)],
    [
      "Résiliations",
      number(r.churn) + " (" + number(r.churn_rate * 100) + " %)",
    ],
    ["Recharges (" + r.recharges + ")", euros(r.recharges_eur)],
    ["Options WaveNet (" + r.wave_sales + ")", euros(r.wave_eur)],
    ["Caractères générés", number(r.characters)],
    ["Stockage", number(r.bytes / 1e6) + " Mo"],
    ["Voix", euros(r.voice_eur)],
    ["Cotisations estimées", euros(r.social_eur)],
    ["Paiements", euros(r.stripe_eur)],
    ["Hébergement", euros(r.infra_eur)],
    ["Incidents", euros(r.incidents_eur)],
    ["Frais fixes dont ChatGPT", euros(r.fixed_eur)],
    ["Dépenses estimées", euros(r.costs_eur)],
    ["Reste avant impôt", euros(r.net_eur)],
  ];
  return (
    <div className="flow">
      <h1>Pilotage · {r.month}</h1>
      <div className="split">
        <section className="panel flow">
          <h2>Marge par abonné</h2>
          <strong className="amount">
            {r.active ? euros(r.margin_eur) : "Aucun abonné"}
          </strong>
          {r.alert && (
            <p className="notice">
              La marge estimée est inférieure à l’objectif de 6 €.
            </p>
          )}
          <p>
            {r.budget_eur < 0
              ? "Écart à combler"
              : "Budget supplémentaire disponible"}{" "}
            · {euros(Math.abs(r.budget_eur))}
          </p>
          <p>
            Simulation avant impôt, sans TVA. Les frais fixes incluent 23 € pour
            ChatGPT. Les coûts vocaux estimés doivent être rapprochés des
            factures.
          </p>
        </section>
        <dl>
          {metrics.map(([label, value]) => (
            <div key={label} className="line">
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </div>
      <h2>Utilisation par compte</h2>
      {!r.users.length && <p>Aucune consommation.</p>}
      {r.users.map((u) => (
        <div className="row" key={u.id}>
          <strong>{u.id}</strong>
          <span>{number(u.characters)} caractères</span>
          <span>{number(u.bytes / 1e6)} Mo</span>
          <span>
            {euros(u.voice_eur)} {u.estimated ? "estimés" : "mesurés"}
          </span>
        </div>
      ))}
    </div>
  );
}
