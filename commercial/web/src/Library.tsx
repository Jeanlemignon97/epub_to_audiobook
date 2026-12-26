import { Pronunciation } from "./Pronunciation";
import { pagination } from "./pages";
import { useState, useEffect, useRef } from "react";
import {
  Heart,
  Plus,
  Trash2,
  Play,
  Headphones,
  Upload,
  ChevronRight,
  Volume2,
  BookOpen,
} from "lucide-react";
import { Button } from "./ui/button";
import { Back, Cover, Notice, Wave } from "./ui/parts";
import {
  active,
  inviteOnly,
  request,
  clock,
  number,
  message,
  azureOffer,
  command,
  type Book,
  type Account,
  type Voice,
} from "./api";

export type ShelfProps = {
  books: Book[];
  account: Account;
  go: (page: string, id?: string) => void;
  refresh: () => Promise<void>;
};
const working = (book: Book) => ["queued", "running"].includes(book.status);
const playable = (book: Book) => book.chapters.some((c) => c.ready);

function remaining(seconds: number) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor(seconds / 60) % 60;
  const rest = seconds % 60;
  return [
    hours && hours + "\u00a0h",
    minutes && minutes + "\u00a0min",
    !hours && rest && rest + "\u00a0s",
  ]
    .filter(Boolean)
    .join(" ");
}

function Status({ book }: { book: Book }) {
  if (working(book)) {
    const waiting = book.status === "queued";
    const measuring = book.eta == null && !book.progress;
    const percent = book.progress
      ? book.progress + "\u00a0%"
      : "moins de 1\u00a0%";
    let label = "Conversion · " + percent;
    if (waiting) label = "En attente";
    else if (measuring) label = "Conversion en cours";
    else if (book.eta === 0) label = "Finalisation du fichier audio";
    return (
      <div role="status" aria-atomic="true" className="conversion-status">
        <p>
          <strong>{label}</strong>
          {!waiting && book.eta == null && (
            <span>Calcul du temps restant…</span>
          )}
          {!waiting && book.eta != null && book.eta > 0 && (
            <span>Encore environ {remaining(book.eta)}</span>
          )}
        </p>
        <progress
          aria-label={"Conversion de " + book.title}
          aria-valuetext={label}
          max="100"
          value={waiting || measuring ? undefined : book.progress}
        />
      </div>
    );
  }
  if (book.status === "failed")
    return (
      <Notice error={book.error || "Conversion interrompue. Réessayez."} />
    );
  const count = book.chapters.filter((c) => c.ready).length;
  return (
    <p>
      {!count
        ? "À préparer"
        : count === book.chapters.length
          ? "Prêt à écouter"
          : count + " sur " + book.chapters.length + " chapitres prêts"}
    </p>
  );
}
export function Library({ books, account, go, refresh }: ShelfProps) {
  const [filter, fav] = useState(false),
    [confirm, ask] = useState(""),
    [error, fail] = useState(""),
    [busy, set] = useState(false);
  const current = books.find(playable),
    ok = active(account.expires_at);
  async function change(b: Book, remove = false) {
    set(true);
    fail("");
    try {
      if (remove) await request("/books/" + b.id, "DELETE");
      else
        await request("/books/" + b.id + "/favorite", "PUT", {
          favorite: !b.state.favorite,
        });
      ask("");
      await refresh();
    } catch (e) {
      fail(message(e));
    } finally {
      set(false);
    }
  }
  return (
    <div className="flow spacious">
      <div className="line">
        <h1>Ma bibliothèque</h1>
        {ok && books.length > 0 && (
          <Button onClick={() => go("import")}>
            <Plus />
            Ajouter un livre
          </Button>
        )}
      </div>
      {!ok ? (
        <div className="panel flow">
          <h2>
            {account.expires_at
              ? "Bibliothèque suspendue"
              : "Votre premier livre audio"}
          </h2>
          <p>
            {inviteOnly
              ? "Votre essai est terminé. Votre bibliothèque reste conservée pendant 120 jours."
              : account.expires_at
                ? "Vos livres sont conservés pendant 120 jours après la fin de votre abonnement."
                : "Avec Essentiel, convertissez " +
                  number(account.monthly_allowance) +
                  " caractères par mois et réécoutez vos livres à volonté."}
          </p>
          <Button onClick={() => go("account")}>
            {inviteOnly ? "Mon compte" : "Voir mon abonnement"}
          </Button>
        </div>
      ) : !books.length ? (
        <section className="welcome panel">
          <div className="flow">
            <h2>Que voulez-vous écouter aujourd’hui ?</h2>
            <p>
              Choisissez un livre, écoutez un extrait puis convertissez les
              chapitres qui vous intéressent.
            </p>
            <div className="actions">
              <Button onClick={() => go("import")}>
                <Plus />
                Ajouter un EPUB
              </Button>
              <Button variant="quiet" onClick={() => go("sample")}>
                <Headphones />
                Essayer avec « La traversée »
              </Button>
            </div>
          </div>
          <img src="/voyage.svg" alt="" />
        </section>
      ) : (
        current && (
          <section className="panel feature">
            <Cover book={current} />
            <div className="flow grow">
              <p className="accent">Reprendre la lecture</p>
              <h2>{current.title}</h2>
              <p>
                {current.chapters[current.state.chapter]?.title} ·{" "}
                {clock(current.state.position)}
                {current.state.anchor != null &&
                  " · " +
                    pagination(current.chapters).reference(
                      current.state.anchor,
                    )}
              </p>
              <Wave
                fraction={
                  current.state.position /
                  (current.chapters[current.state.chapter]?.duration || 1)
                }
              />
            </div>
            <Button onClick={() => go("reader", current.id)}>
              <Play />
              Reprendre
            </Button>
          </section>
        )
      )}
      <Notice error={error} />
      {!!books.length && (
        <section>
          <div className="line">
            <h2>Mes livres ({books.length})</h2>
            <Button
              variant="ghost"
              aria-pressed={filter}
              onClick={() => fav(!filter)}
            >
              <Heart fill={filter ? "currentColor" : "none"} />
              Favoris
            </Button>
          </div>
          {filter && !books.some((b) => b.state.favorite) && (
            <p>Aucun favori pour le moment.</p>
          )}
          {books
            .filter((b) => !filter || b.state.favorite)
            .map((b) => (
              <article className="row" key={b.id}>
                <div className="identity">
                  {ok && <Cover book={b} />}
                  <div>
                    <h3>{b.title}</h3>
                    <p>{b.author}</p>
                    <Status book={b} />
                  </div>
                </div>
                <div className="actions">
                  {ok && (
                    <>
                      <Button
                        variant="ghost"
                        onClick={() => go("reader", b.id + "/read")}
                      >
                        <BookOpen />
                        Lire le livre
                      </Button>
                      {playable(b) && (
                        <Button
                          onClick={() => go("reader", b.id)}
                          variant="quiet"
                        >
                          <Headphones />
                          Lire et écouter
                        </Button>
                      )}
                      {!working(b) && (
                        <Button
                          variant={playable(b) ? "ghost" : "primary"}
                          onClick={() => go("edit", b.id)}
                        >
                          {playable(b) ? "Voix et chapitres" : "Préparer"}
                          <ChevronRight />
                        </Button>
                      )}
                      {playable(b) && (
                        <Pronunciation
                          book={b}
                          account={account}
                          refresh={refresh}
                        />
                      )}
                      <Button
                        disabled={busy}
                        variant="ghost"
                        aria-pressed={b.state.favorite}
                        aria-label={"Favori · " + b.title}
                        onClick={() => change(b)}
                      >
                        <Heart
                          fill={b.state.favorite ? "currentColor" : "none"}
                        />
                      </Button>
                    </>
                  )}
                  <Button
                    variant="ghost"
                    aria-label={"Supprimer · " + b.title}
                    onClick={() => ask(b.id)}
                  >
                    <Trash2 />
                  </Button>
                </div>
                {confirm === b.id && (
                  <div className="actions basis-full">
                    <strong>
                      Supprimer définitivement « {b.title} », le texte et
                      l’audio ?
                    </strong>
                    <Button variant="quiet" onClick={() => ask("")}>
                      Annuler
                    </Button>
                    <Button
                      disabled={busy}
                      variant="danger"
                      onClick={() => change(b, true)}
                    >
                      Confirmer la suppression
                    </Button>
                  </div>
                )}
              </article>
            ))}
        </section>
      )}
    </div>
  );
}

export function Import({
  go,
  refresh,
  sample,
}: { sample: boolean } & ShelfProps) {
  const [file, setFile] = useState<File>(),
    [busy, set] = useState(false),
    [error, fail] = useState("");
  async function upload() {
    set(true);
    fail("");
    try {
      const data = new FormData();
      if (sample) {
        const res = await fetch("/traversee.epub");
        if (!res.ok) throw Error("Exemple indisponible.");
        data.append("file", await res.blob(), "traversee.epub");
      } else if (file) data.append("file", file);
      else return;
      const book = await command<Book>("/books", data);
      await refresh();
      go("edit", book.id);
    } catch (e) {
      fail(message(e));
    } finally {
      set(false);
    }
  }
  return (
    <div className="flow narrow">
      <Back onClick={() => go("home")} />
      <h1>{sample ? "La traversée" : "Ajouter un livre"}</h1>
      <div className="panel flow">
        {sample ? (
          <>
            <img className="illustration" src="/voyage.svg" alt="" />
            <p>Un court récit en trois parties pour essayer le lecteur.</p>
          </>
        ) : (
          <>
            <label className="drop">
              <Upload />
              Choisissez un fichier EPUB sans DRM
              <input
                type="file"
                accept=".epub,application/epub+zip"
                onChange={(e) => setFile(e.target.files?.[0])}
              />
            </label>
            <p>{file?.name}</p>
            <label className="check">
              <input type="checkbox" required form="upload" />
              Je dispose des droits nécessaires pour convertir ce livre pour mon
              usage personnel.
            </label>
          </>
        )}
        <p>Cette étape prépare le sommaire sans utiliser de caractères.</p>
        <Notice error={error} />
        <form
          id="upload"
          onSubmit={(e) => {
            e.preventDefault();
            upload();
          }}
        >
          <Button disabled={busy || (!file && !sample)}>
            {busy ? "Analyse en cours…" : "Préparer l’écoute"}
          </Button>
        </form>
      </div>
    </div>
  );
}

export function Prepare({
  book,
  account,
  go,
  refresh,
}: { book: Book } & ShelfProps) {
  const [voices, list] = useState<Voice[]>([]),
    [voice, select] = useState(book.voice || ""),
    [start, from] = useState(0),
    [end, to] = useState(book.chapters.length - 1);
  const [busy, set] = useState(""),
    [error, fail] = useState(""),
    [url, source] = useState("");
  const audio = useRef<HTMLAudioElement>(null);
  useEffect(() => {
    request<Voice[]>("/voices")
      .then((v) => {
        list(v);
        if ((account.local || inviteOnly) && v[0]?.id === "fr-FR-Wavenet-G")
          to(0);
        select((id) => v.find((i) => i.id === id)?.id || v[0]?.id || "");
      })
      .catch((e) => fail(message(e)));
  }, []);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );
  const selected = book.chapters.slice(start, end + 1);
  const googleTrial = account.local && voice === "fr-FR-Wavenet-G";
  const selectedVoice = voices.find((v) => v.id === voice);
  const azure = selectedVoice?.requires_azure;
  const balance = azure ? account.azure_available : account.available;
  const azureLocked = azure && !balance;
  const count = selected.reduce(
    (sum, c) => sum + (c.voice === voice ? 0 : c.characters),
    0,
  );
  const left = balance - count;
  async function send(preview: boolean) {
    if (busy || !selectedVoice || azureLocked) return;
    audio.current?.pause();
    set(preview ? "preview" : "convert");
    fail("");
    try {
      const path = "/books/" + book.id;
      if (preview)
        source(
          URL.createObjectURL(
            await command<Blob>(path + "/preview", {
              voice,
              chapter: start,
            }),
          ),
        );
      else {
        await command(path + "/convert", { voice, start, end });
        await refresh();
        go("home");
      }
    } catch (e) {
      fail(message(e));
    } finally {
      set("");
    }
  }
  const opts = book.chapters.map((c, i) => (
    <option value={i} key={i}>
      {i + 1}. {c.title}
    </option>
  ));
  return (
    <div className="flow">
      <Back onClick={() => go("home")} />
      <h1>Préparer l’écoute</h1>
      <div className="split">
        <div className="flow">
          <div className="identity">
            <Cover book={book} />
            <div>
              <h2>{book.title}</h2>
              <p>{book.author}</p>
            </div>
          </div>
          <label>
            Voix
            <select
              value={voice}
              disabled={!!busy}
              onChange={(e) => {
                select(e.target.value);
                source("");
              }}
            >
              {voices.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.id.startsWith("edge-")
                    ? v.label.split(" · ")[0] +
                      " · Edge " +
                      v.lang.slice(0, 2).toUpperCase()
                    : v.id.startsWith("local-")
                      ? v.label
                      : v.label.replace(/^(Google|Azure) /, "") +
                        " · " +
                        v.lang.slice(0, 2).toUpperCase()}
                </option>
              ))}
            </select>
          </label>
          {selectedVoice && !account.local && (
            <p>
              <strong>{selectedVoice.label}</strong>
              {" · "}
              {azure
                ? azureLocked
                  ? "Pack Azure · " + azureOffer(account)
                  : "Pack Azure"
                : inviteOnly
                  ? "Incluse dans l’essai"
                  : "Incluse dans Essentiel"}
            </p>
          )}
          {googleTrial && (
            <p>
              <strong>Essai Google WaveNet G</strong> · Google Cloud reçoit le
              texte de l’extrait ou des chapitres choisis et peut facturer la
              synthèse, même pour un extrait. Le solde affiché est simulé.
            </p>
          )}
          {voice.startsWith("edge-") && (
            <p>
              Pour générer l’audio, le texte de l’extrait ou des chapitres
              choisis est envoyé à Microsoft. Les voix système fonctionnent hors
              ligne.
            </p>
          )}
          <label>
            Du chapitre
            <select
              disabled={!!busy}
              value={start}
              onChange={(e) => {
                const n = Number(e.target.value);
                from(n);
                to(googleTrial && start === end ? n : Math.max(n, end));
                source("");
              }}
            >
              {opts}
            </select>
          </label>
          <p>{book.chapters[start].title}</p>
          <label>
            Jusqu’au chapitre inclus
            <select
              disabled={!!busy}
              value={end}
              onChange={(e) => to(Number(e.target.value))}
            >
              {opts.slice(start)}
            </select>
          </label>
          <p>{book.chapters[end].title}</p>
          <Button
            variant="quiet"
            onClick={() => send(true)}
            disabled={!selectedVoice || !!busy || azureLocked}
          >
            <Volume2 />
            {busy === "preview"
              ? "Préparation…"
              : "Écouter un extrait du premier chapitre choisi"}
          </Button>
          <p>
            Jusqu’à 10 nouveaux extraits par heure et 30 sur 30 jours
            {googleTrial ? "." : ", sans déduction de caractères."}
          </p>
          {url && (
            <audio
              ref={audio}
              controls
              autoPlay
              controlsList="nodownload"
              src={url}
            />
          )}
        </div>
        <aside className="flow panel">
          <h2>Avant de convertir</h2>
          <p>
            {selected.length === 1
              ? "1 chapitre sélectionné"
              : selected.length + " chapitres sélectionnés"}{" "}
            sur {book.chapters.length}
          </p>
          <strong>{number(count)} caractères à convertir</strong>
          <p>Durée audio estimée · {clock(Math.round(count / 15))}</p>
          <p>
            Solde {azure ? "Azure" : "actuel"} · {number(balance)}
          </p>
          {selected.some((c) => c.ready && c.voice !== voice) && (
            <p>
              La nouvelle voix remplacera les pistes sélectionnées et utilisera
              votre solde.
            </p>
          )}
          <Notice error={error} />
          {azure && (azureLocked || left < 0) ? (
            <>
              <p>
                {left < 0
                  ? "Il manque " +
                    number(-left) +
                    " caractères Azure pour cette sélection."
                  : "Vous avez épuisé vos caractères Azure."}
                Choisissez une voix WaveNet incluse ou ajoutez un pack Azure.
                Vos pistes existantes restent disponibles.
              </p>
              <Button onClick={() => go("account")}>Voir le pack Azure</Button>
            </>
          ) : left < 0 ? (
            <>
              <p>
                Il vous manque {number(-left)} caractères. Réduisez la sélection
                {inviteOnly ? "." : " ou choisissez une recharge."}
              </p>
              {!inviteOnly && (
                <Button onClick={() => go("account")}>
                  Voir les recharges
                </Button>
              )}
            </>
          ) : (
            <>
              <p className="accent">
                Après conversion · {number(left)} caractères
              </p>
              <Button
                disabled={!!busy || !selectedVoice || !count || working(book)}
                onClick={() => send(false)}
              >
                {count
                  ? "Lancer la conversion"
                  : "Déjà converti avec cette voix"}
              </Button>
            </>
          )}
          <p>
            Aucun achat automatique. Une fois la conversion lancée, vous pouvez
            fermer cette page.
          </p>
        </aside>
      </div>
    </div>
  );
}
