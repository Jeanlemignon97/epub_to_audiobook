import { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  LibraryBig,
  CircleUserRound,
  ChartNoAxesCombined,
  Moon,
  Sun,
} from "lucide-react";
import {
  auth,
  local,
  request,
  message,
  type Account,
  type Book,
  type State,
  type Prefs,
} from "./api";
import { Login } from "./Login";
import { Library, Import, Prepare } from "./Library";
import { Reader } from "./Reader";
import { Plan, Admin } from "./Account";
import { Button } from "./ui/button";
import { Notice } from "./ui/parts";
import "./theme.css";

function Workspace({ logout }: { logout: () => void }) {
  const [account, setAccount] = useState<Account>(),
    [books, shelf] = useState<Book[]>([]),
    [error, fail] = useState("");
  const [route, navigate] = useState(() => location.hash.slice(1)),
    [page, id] = route.split("/");
  const current = books.find((b) => b.id === id);
  const serial = useRef(Promise.resolve()),
    revision = useRef(0);
  function queued(action: () => Promise<void>) {
    const work = serial.current.then(action);
    serial.current = work.catch((e) => fail(message(e)));
    return work;
  }
  const refresh = useCallback(async () => {
    const key = ++revision.current;
    try {
      await serial.current;
      const [a, b] = await Promise.all([
        request<Account>("/account"),
        request<Book[]>("/books"),
      ]);
      if (key !== revision.current) return;
      setAccount(a);
      shelf(b);
      fail("");
    } catch (e) {
      fail(message(e));
    }
  }, []);
  useEffect(() => {
    const change = () => {
      navigate(location.hash.slice(1));
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", change);
    change();
    void refresh();
    return () => window.removeEventListener("hashchange", change);
  }, [refresh]);
  const pending = books.some((b) => ["queued", "running"].includes(b.status));
  useEffect(() => {
    function update() {
      if (!document.hidden && page !== "reader") void refresh();
    }
    const timer = setInterval(update, pending ? 2200 : 60000);
    document.addEventListener("visibilitychange", update);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", update);
    };
  }, [pending, refresh, page]);
  useEffect(() => {
    document.documentElement.dataset.theme = account?.prefs.theme ?? "dark";
  }, [account?.prefs.theme]);
  function settings(p: Prefs) {
    ++revision.current;
    setAccount((a) => a && { ...a, prefs: p });
    void queued(() => request("/preferences", "PUT", p));
  }
  function save(state: State) {
    ++revision.current;
    return queued(async () => {
      const book = await request<Book>("/books/" + id + "/state", "PUT", state);
      shelf((bs) => [book, ...bs.filter((b) => b.id !== book.id)]);
    });
  }
  function go(name: string, id?: string) {
    location.hash = name + (id ? "/" + id : "");
  }
  if (!account)
    return (
      <main className="shell flow narrow">
        {error ? (
          <>
            <Notice error={error} />
            <Button onClick={refresh}>Réessayer</Button>
            {!local && <Button onClick={logout}>Me déconnecter</Button>}
          </>
        ) : (
          <p role="status">Ouverture de votre bibliothèque…</p>
        )}
      </main>
    );
  const props = { account, books, go, refresh };
  return (
    <>
      <header>
        <div className="shell line">
          <a href="#home" className="brand">
            <img src="/mark.svg" width="46" height="46" alt="" />
            Liséo
          </a>
          <nav className="actions" aria-label="Menu principal">
            {(
              [
                ["home", "Livres", LibraryBig],
                ["account", "Compte", CircleUserRound],
                ["admin", "Pilotage", ChartNoAxesCombined],
              ] as const
            ).map(
              ([name, label, Icon]) =>
                (name !== "admin" || account.admin) && (
                  <Button
                    variant="ghost"
                    key={name}
                    onClick={() => go(name)}
                    aria-current={
                      page === name || (!page && name === "home")
                        ? "page"
                        : undefined
                    }
                  >
                    <Icon />
                    {label}
                  </Button>
                ),
            )}
          </nav>
          <Button
            variant="ghost"
            aria-label="Thème clair ou sombre"
            onClick={() =>
              settings({
                ...account.prefs,
                theme: account.prefs.theme === "dark" ? "light" : "dark",
              })
            }
          >
            {account.prefs.theme === "light" ? <Moon /> : <Sun />}
          </Button>
        </div>
      </header>
      <main className="shell flow">
        <div className="testmode">
          {account.local
            ? "Version locale · Voix de cet ordinateur et paiements simulés"
            : "Bêta privée · Paiements de test"}
        </div>
        {error && (
          <div className="actions">
            <Notice error={error} />
            <Button onClick={refresh}>Réessayer</Button>
          </div>
        )}
        {page === "reader" && current ? (
          <Reader
            key={id}
            book={current}
            prefs={account.prefs}
            settings={settings}
            save={save}
            close={() => go("home")}
          />
        ) : page === "edit" && current ? (
          <Prepare {...props} key={id} book={current} />
        ) : page === "import" || page === "sample" ? (
          <Import key={page} {...props} sample={page === "sample"} />
        ) : page === "account" ? (
          <Plan account={account} refresh={refresh} logout={logout} />
        ) : page === "admin" && account.admin ? (
          <Admin />
        ) : (
          <Library {...props} />
        )}
      </main>
    </>
  );
}

function App() {
  const [uid, identify] = useState<string | null | undefined>(
    local ? "local" : auth ? undefined : null,
  );
  const [error, fail] = useState("");
  useEffect(() => {
    if (!auth) return;
    let version = 0;
    const handler = auth.auth.onAuthStateChange((_event, session) => {
      const seq = ++version;
      if (!session) {
        identify(null);
        return;
      }
      // Avoid re-entering the Supabase auth lock inside its callback.
      setTimeout(() => {
        if (seq === version)
          request("/session", "POST")
            .then(() => {
              if (seq === version) {
                identify(session.user.id);
                fail("");
              }
            })
            .catch((e) => fail(message(e)));
      }, 0);
    });
    const renew = setInterval(
      () => {
        if (uid) request("/session", "POST").catch((e) => fail(message(e)));
      },
      45 * 60 * 1000,
    );
    return () => {
      ++version;
      handler.data.subscription.unsubscribe();
      clearInterval(renew);
    };
  }, [uid]);
  async function logout() {
    try {
      await request("/session", "DELETE");
      location.hash = "";
      await auth?.auth.signOut({ scope: "local" });
      fail("");
    } catch (e) {
      fail(message(e));
    }
  }
  if (error)
    return (
      <main className="shell flow">
        <Notice error={error} />
        <Button onClick={() => location.reload()}>Réessayer</Button>
        <Button onClick={logout}>Me déconnecter</Button>
      </main>
    );
  if (uid === undefined) return <main className="shell">Connexion…</main>;
  return uid ? <Workspace key={uid} logout={logout} /> : <Login />;
}
createRoot(document.getElementById("root")!).render(<App />);
if (import.meta.env.PROD && "serviceWorker" in navigator)
  navigator.serviceWorker.register("/sw.js");
