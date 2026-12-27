import { Button } from "./ui/button";
import { inviteOnly } from "./api";
import { ApplyForBeta } from "./Admissions";
import type { TextResponse } from "./useChapter";
import { useEffect, useState } from "react";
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

export function Demo({
  visitor,
  leave,
}: {
  visitor?: string;
  leave: () => void;
}) {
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
        {visitor ? "Compte découverte" : "Démo sans compte"} · Google WaveNet G
        · Reprise sur cet appareil
      </div>
      {visitor ? (
        <ApplyForBeta />
      ) : (
        inviteOnly && (
          <div className="actions">
            <Button variant="quiet" onClick={leave}>
              Se connecter pour demander l’accès à la bêta
            </Button>
          </div>
        )
      )}
      <Reader
        book={book}
        sample={texts}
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
        backLabel={visitor ? "Me déconnecter" : "Accueil"}
      />
    </main>
  );
}
