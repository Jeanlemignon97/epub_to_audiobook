import { useEffect, useRef, useState } from "react";
import { AudioLines } from "lucide-react";
import {
  base,
  command,
  message,
  number,
  request,
  type Account,
  type Book,
} from "./api";
import type { components } from "./contract";
import { Button } from "./ui/button";
import { Notice } from "./ui/parts";

type Quote = components["schemas"]["RepairQuote"];
const reasons = {
  none: "Aucune référence biblique reconnue dans ce chapitre.",
  current:
    "La lecture des versets était déjà activée lors de cette conversion.",
  unsafe:
    "Les pauses ne permettent pas une coupe fiable. La piste reste intacte.",
  unsupported:
    "La voix de ce chapitre est indisponible dans cette bibliothèque.",
};

function Comparison({ path, revision }: { path: string; revision: string }) {
  const active = useRef<HTMLAudioElement | null>(null);
  const [error, fail] = useState("");
  return (
    <div key={revision} className="split">
      {(["before", "after"] as const).map((side) => {
        const label =
          side === "before" ? "Avant correction" : "Après correction";
        return (
          <div key={side} className="flow">
            <strong>{label}</strong>
            <audio
              aria-label={label}
              controls
              preload="none"
              src={base + path + "/" + side}
              onPlay={(event) => {
                if (active.current !== event.currentTarget)
                  active.current?.pause();
                active.current = event.currentTarget;
                fail("");
              }}
              onError={() =>
                fail("Extrait indisponible. Vérifiez votre connexion.")
              }
            />
          </div>
        );
      })}
      {error && <Notice error={error} />}
    </div>
  );
}

export function Pronunciation({
  book,
  account,
  refresh,
}: {
  book: Book;
  account: Account;
  refresh: () => Promise<void>;
}) {
  const chapters = book.chapters
    .map((chapter, index) => ({ ...chapter, index }))
    .filter((c) => c.ready && /^(fr-|edge-fr-|local-fr$)/.test(c.voice ?? ""));
  const [open, show] = useState(false);
  const [chosen, select] = useState(book.state.chapter);
  const chapter = chapters.find((c) => c.index === chosen) ?? chapters[0];
  const pending = ["queued", "running"].includes(book.status);
  if (!chapter || (pending && !open)) return null;
  const path = "/books/" + book.id + "/chapters/" + chapter.index + "/repair";
  return (
    <>
      <Button variant="ghost" aria-expanded={open} onClick={() => show(!open)}>
        <AudioLines />{" "}
        {open ? "Fermer la comparaison" : "Corriger la prononciation"}
      </Button>
      {open && (
        <section
          className="panel flow basis-full max-w-3xl"
          aria-label="Prononciation des versets"
        >
          <h3>Prononciation des versets</h3>
          {chapters.length > 1 && (
            <label>
              Chapitre à vérifier
              <select
                value={chapter.index}
                disabled={pending}
                onChange={(event) => select(Number(event.target.value))}
              >
                {chapters.map((c) => (
                  <option key={c.index} value={c.index}>
                    {c.index + 1}. {c.title}
                  </option>
                ))}
              </select>
            </label>
          )}
          <strong>
            {chapter.index + 1}. {chapter.title}
          </strong>
          {pending ? (
            <p role="status">
              Correction en cours. Vous pouvez fermer cette fenêtre.
            </p>
          ) : (
            <RepairControls
              key={path}
              path={path}
              balance={
                chapter.voice?.endsWith("Neural") &&
                !chapter.voice.startsWith("edge-")
                  ? account.azure_available
                  : account.available
              }
              refresh={refresh}
            />
          )}
        </section>
      )}
    </>
  );
}

function RepairControls({
  path,
  balance,
  refresh,
}: {
  path: string;
  balance: number;
  refresh: () => Promise<void>;
}) {
  const [quote, setQuote] = useState<Quote>();
  const [error, fail] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, reload] = useState(0);
  const sending = useRef(false);
  useEffect(() => {
    const controller = new AbortController();
    setQuote(undefined);
    fail("");
    request<Quote>(path, "GET", undefined, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setQuote(result);
      })
      .catch((e) => {
        if (!controller.signal.aborted) fail(message(e));
      });
    return () => controller.abort();
  }, [path, version]);
  async function send(action: "correct" | "restore" | "apply") {
    if (!quote || sending.current) return;
    sending.current = true;
    setBusy(true);
    fail("");
    try {
      await command(path, { action, revision: quote.revision });
      await refresh();
      reload((old) => old + 1);
    } catch (e) {
      fail(message(e));
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }
  if (error)
    return (
      <>
        <Notice error={error} />
        <Button variant="quiet" onClick={() => reload((v) => v + 1)}>
          Relancer l’analyse
        </Button>
      </>
    );
  if (!quote)
    return <p role="status">Recherche des références et des pauses…</p>;
  const { count, skipped, state, characters } = quote;
  const countText = count === 1 ? "1 référence" : number(count) + " références";
  if (
    state === "none" ||
    state === "unsupported" ||
    state === "unsafe" ||
    state === "current"
  )
    return <p role="status">{reasons[state]}</p>;
  return (
    <>
      {skipped > 0 && (
        <p>
          {number(skipped)}{" "}
          {skipped === 1 ? "référence conservée" : "références conservées"}{" "}
          faute de pause fiable.
        </p>
      )}
      {state === "available" ? (
        <>
          <p>
            {countText} à corriger · {number(characters)} caractères à déduire
            du solde de {number(balance)}.
          </p>
          <p>
            Seuls les passages concernés seront relus avec la voix d’origine.
            Vous pourrez comparer les deux versions et revenir à l’original.
          </p>
          {characters > balance ? (
            <p role="alert">Solde insuffisant pour cette correction.</p>
          ) : (
            <div className="actions">
              <Button disabled={busy} onClick={() => send("correct")}>
                {busy ? "Envoi…" : "Corriger les versets"}
              </Button>
            </div>
          )}
        </>
      ) : (
        <>
          <p role="status">
            {countText} ·{" "}
            {state === "corrected"
              ? "Version corrigée active"
              : "Version originale active"}
          </p>
          <Comparison path={path} revision={quote.revision} />
          <div className="actions">
            <Button
              variant="quiet"
              disabled={busy}
              onClick={() => send(state === "corrected" ? "restore" : "apply")}
            >
              {state === "corrected"
                ? "Restaurer l’original"
                : "Réactiver la correction"}
            </Button>
            <span>Sans déduire de caractères</span>
          </div>
        </>
      )}
    </>
  );
}
