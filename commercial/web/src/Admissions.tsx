import { useEffect, useRef, useState } from "react";
import { RefreshCw, UsersRound, Inbox } from "lucide-react";
import { command, euros, message, number, request } from "./api";
import type { components } from "./contract";
import { Button } from "./ui/button";
import { Notice } from "./ui/parts";

type Schema = components["schemas"];
type Member = Schema["Member"];
type Dashboard = Schema["Dashboard"];
type Decision = Schema["Decision"];
type Filter = "pending" | "all" | "active" | "inactive";
const labels = {
  owner: "Propriétaire",
  pending: "En attente",
  discovery: "Découverte",
  active: "Bêta active",
  suspended: "Suspendu",
  expired: "Expiré",
};
const day = (ts: number) => new Date(ts * 1000).toLocaleDateString("fr-FR");
const title = {
  approve: "Autoriser",
  suspend: "Suspendre",
  resume: "Réactiver",
  balance: "Modifier le solde",
  extend: "Prolonger",
};

export function Admissions() {
  const [data, set] = useState<Dashboard>(),
    [error, fail] = useState(""),
    [notice, say] = useState(""),
    [query, search] = useState(""),
    [filter, select] = useState<Filter>("all"),
    [limit, more] = useState(20);
  const [busy, wait] = useState(false),
    [editing, edit] = useState("");
  const lock = useRef(false);
  async function reload(automatic = false) {
    if (lock.current || (automatic && document.hidden)) return;
    lock.current = true;
    if (!automatic) wait(true);
    try {
      const next = await request<Dashboard>("/admin/beta");
      set(next);
      fail("");
    } catch (e) {
      fail(message(e));
    } finally {
      wait(false);
      lock.current = false;
    }
  }
  useEffect(() => {
    void reload();
  }, []);
  useEffect(() => {
    if (editing) return;
    const refresh = () => void reload(true);
    const t = setInterval(refresh, 30000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      clearInterval(t);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [editing]);
  async function act(reader: Member, payload: Decision) {
    if (lock.current) throw Error("Actualisation en cours. Réessayez.");
    lock.current = true;
    wait(true);
    say("");
    fail("");
    try {
      await command("/admin/beta/" + reader.id, payload);
      say(
        reader.email +
          " · " +
          {
            approve: "Accès accordé",
            suspend: "Accès suspendu",
            resume: "Accès réactivé",
            extend: "Accès prolongé",
            balance: "Solde modifié",
          }[payload.action],
      );
      edit("");
    } finally {
      lock.current = false;
      wait(false);
    }
    await reload();
  }
  if (!data)
    return error ? (
      <>
        <Notice error={error} />
        <Button onClick={() => void reload()}>Réessayer</Button>
      </>
    ) : (
      <p role="status">Chargement des comptes…</p>
    );
  const free = data.limit - data.active;
  const pending = data.readers.filter((r) => r.status === "pending").length;
  const filters: [Filter, string][] = [
    ["pending", "Demandes (" + pending + ")"],
    ["all", "Tous"],
    ["active", "Actifs"],
    ["inactive", "Suspendus et expirés"],
  ];
  const rows = data.readers
    .filter(
      (r) =>
        (filter === "all" ||
          r.status === filter ||
          (filter === "inactive" &&
            ["expired", "suspended"].includes(r.status))) &&
        r.email.toLowerCase().includes(query.trim().toLowerCase()),
    )
    .sort(
      (a, b) =>
        Number(b.status === "pending") - Number(a.status === "pending") ||
        (a.requested ?? 0) - (b.requested ?? 0),
    );
  const metrics = [
    ["Inscrits", number(data.readers.length)],
    ["Bêta active", data.active + " / " + data.limit],
    ["Places libres", free],
    ["Livres convertis", number(data.books)],
    ["Caractères", number(data.characters)],
    ["Voix estimées", euros(data.estimated_eur)],
  ];
  return (
    <>
      <div className="line">
        <h1>Administration</h1>
        <Button
          variant="quiet"
          disabled={busy}
          onClick={() => {
            edit("");
            void reload();
          }}
        >
          <RefreshCw /> Actualiser
        </Button>
      </div>
      <div className="admission-container">
        <dl className="admission-metrics">
          {metrics.map(([k, v]) => (
            <div key={k} className="panel">
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      </div>
      <p>
        Le propriétaire ne prend aucune place. Les livres comptent dès leur
        premier chapitre audio. Le coût vocal cumulé est une estimation hors
        gratuité.
      </p>
      <div className="line">
        <div className="actions">
          {filters.map(([k, name]) => (
            <Button
              key={k}
              variant={filter === k ? "primary" : "quiet"}
              aria-pressed={filter === k}
              onClick={() => {
                select(k);
                edit("");
                more(20);
              }}
            >
              {k === "pending" ? (
                <Inbox />
              ) : k === "all" ? (
                <UsersRound />
              ) : null}
              {name}
            </Button>
          ))}
        </div>
        <label className="admission-search">
          Rechercher par e-mail
          <input
            type="search"
            autoComplete="off"
            value={query}
            onChange={(e) => {
              search(e.target.value);
              edit("");
              more(20);
            }}
          />
        </label>
      </div>
      {!free && (
        <p role="status">
          Les dix places sont occupées. Suspendez un accès pour libérer une
          place.
        </p>
      )}
      {notice && (
        <p className="accent" role="status">
          {notice}
        </p>
      )}
      <Notice error={error} />
      {!rows.length && (
        <p role="status">
          {query
            ? "Aucune adresse correspondante."
            : filter === "pending"
              ? "Aucune demande en attente."
              : "Aucun compte dans cette catégorie."}
        </p>
      )}
      {rows.slice(0, limit).map((r) => (
        <MemberRow
          key={r.id + ":" + r.revision}
          reader={r}
          free={free}
          busy={busy}
          editing={editing === r.id}
          edit={edit}
          act={act}
        />
      ))}
      {rows.length > limit && (
        <Button variant="quiet" onClick={() => more(limit + 20)}>
          Afficher la suite ({rows.length - limit})
        </Button>
      )}
    </>
  );
}

function MemberRow({
  reader: r,
  free,
  busy,
  editing,
  edit,
  act,
}: {
  reader: Member;
  free: number;
  busy: boolean;
  editing: boolean;
  edit: (id: string) => void;
  act: (r: Member, d: Decision) => Promise<void>;
}) {
  const [action, choose] = useState<Decision["action"]>("approve"),
    [value, enter] = useState(""),
    [error, fail] = useState("");
  const active = r.status === "active",
    fresh = ["pending", "discovery"].includes(r.status);
  const actions: Decision["action"][] =
    r.status === "owner"
      ? []
      : fresh
        ? ["approve"]
        : active
          ? ["balance", "extend", "suspend"]
          : r.status === "suspended" && r.valid_until > Date.now() / 1000
            ? ["resume"]
            : ["extend"];
  const button = (op: Decision["action"]) =>
    op === "extend" && !active ? "Prolonger et réactiver" : title[op];
  const amount = action === "balance";
  async function submit() {
    fail("");
    const payload: Decision = { action, revision: r.revision };
    if (amount || action === "extend") {
      const n = Number(value);
      if (
        !value.trim() ||
        !Number.isInteger(n) ||
        n < (amount ? 0 : 1) ||
        n > (amount ? 400000 : 90)
      ) {
        fail(
          amount
            ? "Indiquez un solde entier entre 0 et 400 000."
            : "Choisissez entre 1 et 90 jours entiers.",
        );
        return;
      }
      if (amount) {
        payload.previous = r.remaining;
        payload.remaining = n;
      } else payload.days = n;
    }
    try {
      await act(r, payload);
    } catch (e) {
      fail(message(e));
    }
  }
  return (
    <section className="panel flow" aria-label={r.email}>
      <div className="line">
        <div className="admission-id">
          <h3>{r.email}</h3>
          <span className="accent">{labels[r.status]}</span>
          <p>
            {r.status === "pending" && r.requested
              ? "Demande du " + day(r.requested)
              : "Inscription le " + day(r.joined)}
          </p>
        </div>
        {fresh ? (
          <p>30 jours · 400 000 caractères</p>
        ) : (
          r.status !== "owner" && (
            <p>
              {number(r.remaining)} caractères restants
              <br />
              Échéance le {day(r.valid_until)}
            </p>
          )
        )}
        {!editing && (
          <div className="actions">
            {actions.map((op) => (
              <Button
                key={op}
                variant={
                  op === "suspend" ? "ghost" : active ? "quiet" : "primary"
                }
                disabled={busy || (!free && !active)}
                onClick={() => {
                  choose(op);
                  enter(op === "extend" ? "30" : String(r.remaining));
                  fail("");
                  edit(r.id);
                }}
              >
                {button(op)}
              </Button>
            ))}
          </div>
        )}
      </div>
      {editing && (
        <form
          noValidate
          className="flow admission-form"
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <strong>
            {button(action)} · {r.email}
          </strong>
          {action === "approve" ? (
            <p>
              Accorder une place pour 30 jours avec 400 000 caractères. Les
              synthèses seront à la charge de Liséo.
            </p>
          ) : action === "suspend" ? (
            <p>
              La place sera libérée et la bibliothèque suspendue. La
              réactivation conserve le solde et l’échéance initiale.
            </p>
          ) : action === "resume" ? (
            <p>
              Le compte retrouvera sa bibliothèque et son solde sans nouveau
              crédit.
            </p>
          ) : (
            <>
              <label>
                {amount
                  ? "Nouveau solde de caractères"
                  : "Nombre de jours supplémentaires"}
                <input
                  type="number"
                  inputMode="numeric"
                  min={amount ? 0 : 1}
                  max={amount ? 400000 : 90}
                  required
                  value={value}
                  onChange={(e) => enter(e.target.value)}
                />
              </label>
              <p>
                {amount
                  ? "Le nouveau solde remplace le solde restant. Maximum 400 000 caractères."
                  : "Entre 1 et 90 jours, sans nouveau crédit. Un accès expiré reprend aujourd’hui."}
              </p>
            </>
          )}
          <Notice error={error} />
          <div className="actions">
            <Button
              disabled={busy}
              variant={action === "suspend" ? "danger" : "primary"}
            >
              {busy ? "Enregistrement…" : "Confirmer"}
            </Button>
            <Button
              disabled={busy}
              variant="quiet"
              type="button"
              onClick={() => edit("")}
            >
              Annuler
            </Button>
          </div>
        </form>
      )}
    </section>
  );
}

export function ApplyForBeta() {
  const [state, set] = useState<Member["status"]>(),
    [busy, wait] = useState(false),
    [error, fail] = useState("");
  const lock = useRef(false);
  async function load(submit = false) {
    if (lock.current) return;
    lock.current = true;
    wait(true);
    try {
      const result = await request<Schema["Registration"]>(
        "/beta/request",
        submit ? "POST" : "GET",
      );
      set(result.status);
      fail("");
    } catch (e) {
      fail(message(e));
    } finally {
      lock.current = false;
      wait(false);
    }
  }
  useEffect(() => {
    void load();
  }, []);
  useEffect(() => {
    if (state !== "pending") return;
    const refresh = () => {
      if (!document.hidden) void load();
    };
    const t = setInterval(refresh, 30000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      clearInterval(t);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [state]);
  const ready = state === "active" || state === "owner";
  return (
    <section className="panel flow">
      <h2>{ready ? "Conversion gratuite activée" : "Découverte gratuite"}</h2>
      <p>Vous pouvez lire et écouter le livre de démonstration.</p>
      {state === "discovery" && (
        <p>
          Pour convertir vos propres livres, demandez une invitation. Une fois
          acceptée, elle vous donne 400 000 caractères pour 30 jours,
          gratuitement.
        </p>
      )}
      <div className="actions">
        {ready ? (
          <Button
            onClick={() => {
              location.hash = "home";
              location.reload();
            }}
          >
            Ouvrir ma bibliothèque
          </Button>
        ) : state === "discovery" ? (
          <Button disabled={busy} onClick={() => void load(true)}>
            Demander à convertir mes livres
          </Button>
        ) : (
          <>
            <span role="status">
              {state === "pending"
                ? "Demande envoyée. Votre invitation à convertir vos livres est en attente de validation."
                : state === "expired"
                  ? "Votre période de conversion gratuite est terminée."
                  : state === "suspended"
                    ? "Votre accès à la conversion est suspendu."
                    : error
                      ? ""
                      : "Vérification de votre accès…"}
            </span>
            <Button disabled={busy} variant="quiet" onClick={() => void load()}>
              Vérifier mon accès
            </Button>
          </>
        )}
      </div>
      <Notice error={error} />
    </section>
  );
}
