import { PremiumPreview } from "./Account";
import { Button } from "./ui/button";
import { inviteOnly } from "./api";
import { BookOpen, CircleUserRound } from "lucide-react";
import { ApplyForBeta } from "./Admissions";
import type { TextResponse } from "./useChapter";
import { useEffect, useRef, useState } from "react";
import { Reader } from "./Reader";
import type { Book, Prefs, State } from "./api";
import original from "./demo/book.json";
import first from "./demo/0.json";
import second from "./demo/1.json";
import third from "./demo/2.json";

// The same EPUB as /traversee.epub, rendered once. No user book or signed
// URL belongs here. Trial playback must work without the private API.
const texts = [first, second, third] as TextResponse[];
const sample = original as Book;

export function Discovery({
  id,
  email,
  logout,
}: {
  id: string;
  email?: string;
  logout: () => void;
}) {
  const [account, showAccount] = useState(location.hash === "#account");
  useEffect(() => {
    const navigate = () => {
      showAccount(location.hash === "#account");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, []);
  return (
    <>
      <header>
        <div className="shell line">
          <a className="brand" href="#home">
            <img src="/mark.svg" width={46} height={46} alt="" />
            Liséo
          </a>
          <nav className="actions" aria-label="Menu principal">
            <Button
              variant="ghost"
              aria-current={!account ? "page" : undefined}
              onClick={() => (location.hash = "home")}
            >
              <BookOpen />
              Écouter la démo
            </Button>
            <Button
              variant="ghost"
              aria-current={account ? "page" : undefined}
              onClick={() => (location.hash = "account")}
            >
              <CircleUserRound />
              Mon compte
            </Button>
          </nav>
        </div>
      </header>
      {account ? (
        <main className="shell flow">
          <div className="discovery-account flow spacious">
            <div>
              <h1>Mon compte</h1>
              {email && <p>{email}</p>}
            </div>
            <ApplyForBeta />
            <PremiumPreview />
            <Button variant="quiet" className="self-start" onClick={logout}>
              Me déconnecter
            </Button>
          </div>
        </main>
      ) : (
        <Demo visitor={id} leave={() => (location.hash = "account")} />
      )}
    </>
  );
}

export function Demo({
  visitor,
  leave,
}: {
  visitor?: string;
  leave: () => void;
}) {
  const [finished, setFinished] = useState(false);
  const completionTitle = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (finished) completionTitle.current?.focus();
  }, [finished]);
  const key = "liseo:traversee:1:" + (visitor ?? "guest");
  const [book] = useState<Book>(() => {
    try {
      const state = JSON.parse(localStorage.getItem(key) ?? "null") as State;
      if (
        state &&
        Number.isInteger(state.chapter) &&
        sample.chapters[state.chapter] &&
        Number.isFinite(state.position) &&
        Array.isArray(state.bookmarks)
      )
        return { ...sample, state };
    } catch {
      /* Private browsing can disable storage. */
    }
    return sample;
  });
  const [prefs, setPrefs] = useState<Prefs>({
    theme: "dark",
    speed: 1,
    font: 18,
  });
  useEffect(() => {
    const root = document.documentElement;
    const previous = root.dataset.theme;
    root.dataset.theme = prefs.theme;
    return () => {
      if (previous) root.dataset.theme = previous;
      else delete root.dataset.theme;
    };
  }, [prefs.theme]);
  return (
    <main className="shell flow">
      <div className="testmode">
        {visitor ? "Découverte gratuite" : "Démo gratuite sans compte"} · Google
        WaveNet G · Reprise sur cet appareil
      </div>
      {finished && inviteOnly ? (
        <section className="panel flow discovery-account">
          <h2 tabIndex={-1} ref={completionTitle}>
            Vous avez terminé la démo
          </h2>
          <p>
            Envie d’écouter vos propres livres ? La conversion est gratuite sur
            invitation pendant la bêta.
          </p>
          <Button className="self-start" onClick={leave}>
            {visitor
              ? "Voir mon accès à la conversion"
              : "Me connecter pour convertir mes livres"}
          </Button>
        </section>
      ) : (
        !visitor &&
        inviteOnly && (
          <div className="actions">
            <Button variant="quiet" onClick={leave}>
              Me connecter pour convertir mes livres
            </Button>
          </div>
        )
      )}
      <Reader
        book={book}
        sample={texts}
        onFinished={() => setFinished(true)}
        readOnly={false}
        opening={false}
        prefs={prefs}
        settings={setPrefs}
        save={async (state) => {
          try {
            localStorage.setItem(key, JSON.stringify(state));
          } catch {
            throw Error(
              "Ce navigateur ne permet pas de mémoriser la progression.",
            );
          }
        }}
        close={leave}
        backLabel={visitor ? "Voir mon compte" : "Accueil"}
      />
    </main>
  );
}
