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
  authTrial,
  inviteOnly,
  r2Pilot,
  base,
  local,
  loginReturn,
  request,
  message,
  type Account,
  type Book,
  type State,
  type Prefs,
} from "./api";
import { Admissions } from "./Admissions";
import { Demo, Discovery } from "./Demo";
import { DiscoveryAccount } from "./api";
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
      const { chapter, position, bookmarks, page, anchor } = state;
      const book = await request<Book>("/books/" + id + "/reading", "PUT", {
        chapter,
        position,
        bookmarks,
        anchor,
        page,
      });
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
      <header
        className={page === "reader" && current ? "reader-head" : undefined}
      >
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
                [
                  "admin",
                  inviteOnly ? "Administration" : "Pilotage",
                  ChartNoAxesCombined,
                ],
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
                    {name === "admin" && inviteOnly ? (
                      <>
                        <span className="admin-long">{label}</span>
                        <span className="admin-short">Admin</span>
                      </>
                    ) : (
                      label
                    )}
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
          {inviteOnly
            ? "Bêta privée · Aucun paiement"
            : r2Pilot
              ? "Stockage privé R2 en Europe · Paiements simulés"
              : authTrial
                ? "Bibliothèque locale · Paiements simulés"
                : account.local
                  ? "Version personnelle · Paiements simulés"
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
            readOnly={route.endsWith("/read")}
            opening={route.endsWith("/opening")}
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
          inviteOnly ? (
            <Admissions />
          ) : (
            <Admin />
          )
        ) : (
          <Library {...props} />
        )}
      </main>
    </>
  );
}

// The media cookie is shared across tabs. Serialize Set-Cookie responses so a
// delayed deletion cannot clear a newer login. No bearer is needed to delete.
const mediaLock = "liseo-media";
const pendingLogout = "liseo-media-delete";
function cleanMedia() {
  void navigator.locks
    .request(mediaLock, async () => {
      if (!auth || !localStorage.getItem(pendingLogout)) return;
      const { data, error } = await auth.auth.getSession();
      if (error || data.session) return;
      const response = await fetch(base + "/session", {
        method: "DELETE",
        cache: "no-store",
        signal: AbortSignal.timeout(10000),
      });
      if (response.ok) localStorage.removeItem(pendingLogout);
    })
    .catch(() => {
      // Leave the marker for reconnect or reload.
    });
}

function App() {
  const [visitor, setVisitor] = useState<string>();
  const [email, setEmail] = useState<string>();
  const [linkFailed, setLinkFailed] = useState(false);
  const [uid, identify] = useState<string | null | undefined>(
    local ? "local" : auth ? undefined : null,
  );
  const [error, fail] = useState("");
  useEffect(() => {
    if (!auth) return;
    let version = 0;
    let renew: number | undefined;
    const handler = auth.auth.onAuthStateChange((event, session) => {
      const seq = ++version;
      setEmail(session?.user.email);
      clearInterval(renew);
      if (event === "INITIAL_SESSION" && loginReturn) {
        history.replaceState(null, "", location.pathname);
        setLinkFailed(!session);
      }
      if (!session) {
        setVisitor(undefined);
        identify(null);
        fail("");
        if (event === "SIGNED_OUT") localStorage.setItem(pendingLogout, "1");
        setTimeout(cleanMedia, 0);
        return;
      }
      const owner = session.user.id;
      setVisitor((v) => (v === owner ? v : undefined));
      setLinkFailed(false);
      identify((previous) => (previous === owner ? previous : undefined));
      function open() {
        void navigator.locks
          .request(mediaLock, async () => {
            if (seq !== version) return;
            await request("/session", "POST");
            if (seq === version) {
              localStorage.removeItem(pendingLogout);
              setVisitor(undefined);
              identify(owner);
              fail("");
            }
          })
          .catch((e) => {
            if (seq !== version) return;
            if (e instanceof DiscoveryAccount) {
              setVisitor(owner);
              identify(owner);
              fail("");
            } else fail(message(e));
          });
      }
      // Avoid re-entering the Supabase auth lock inside its callback.
      setTimeout(open, 0);
      renew = window.setInterval(open, 45 * 60 * 1000);
    });
    window.addEventListener("online", cleanMedia);
    return () => {
      ++version;
      window.removeEventListener("online", cleanMedia);
      handler.data.subscription.unsubscribe();
      clearInterval(renew);
    };
  }, []);
  async function logout() {
    if (!auth) return;
    location.hash = "";
    fail("");
    try {
      const { error } = await auth.auth.signOut({ scope: "local" });
      if (error) throw error;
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
  if (visitor && uid === visitor)
    return <Discovery key={uid} id={uid} email={email} logout={logout} />;
  return uid ? (
    <Workspace key={uid} logout={logout} />
  ) : (
    <Login linkFailed={linkFailed} />
  );
}
function Entry() {
  const [demo, show] = useState(location.hash === "#demo");
  useEffect(() => {
    const change = () => show(location.hash === "#demo");
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  return demo ? (
    <Demo
      leave={() => {
        location.hash = "";
      }}
    />
  ) : (
    <App />
  );
}
createRoot(document.getElementById("root")!).render(<Entry />);
if (import.meta.env.PROD && "serviceWorker" in navigator)
  navigator.serviceWorker.register("/sw.js");
