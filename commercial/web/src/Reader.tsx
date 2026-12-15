import { useEffect, useRef, useState } from "react";
import {
  BookmarkPlus,
  Play,
  Pause,
  SkipBack,
  SkipForward,
  RotateCcw,
  RotateCw,
  Minus,
  Plus,
  Trash2,
  Moon,
  Sun,
} from "lucide-react";
import { Back, Cover, Notice, Wave } from "./ui/parts";
import { Button } from "./ui/button";
import {
  base,
  clock,
  message,
  request,
  type Book,
  type State,
  type Prefs,
} from "./api";

type Props = {
  book: Book;
  prefs: Prefs;
  settings: (p: Prefs) => void;
  save: (s: State) => Promise<void>;
  close: () => void;
};
export function Reader({ book, prefs, settings, save, close }: Props) {
  const path = "/books/" + book.id;
  const chapters = book.chapters;
  const [state, render] = useState<State>(() => {
    const s = book.state;
    if (!chapters[s.chapter]?.ready && !s.position && s.chapter === 0) {
      return {
        ...s,
        chapter: Math.max(
          0,
          chapters.findIndex((c) => c.ready),
        ),
      };
    }
    return s;
  });
  const ref = useRef<HTMLAudioElement>(null),
    latest = useRef(state),
    playingNext = useRef(false),
    dirty = useRef(false);
  const [playing, play] = useState(false),
    [error, fail] = useState(""),
    [text, write] = useState(""),
    [sleep, timer] = useState(0);
  const index = state.chapter,
    track = chapters[index],
    duration = Math.max(track.duration, 0);
  const url = path + "/chapters/" + index;
  function update(s: Partial<State>, persist = false) {
    latest.current = { ...latest.current, ...s };
    render(latest.current);
    dirty.current = true;
    if (persist) flush();
  }
  function flush() {
    if (!dirty.current) return;
    dirty.current = false;
    void save(latest.current).catch((e) => {
      dirty.current = true;
      fail(message(e));
    });
  }
  function jump(chapter: number, position = 0, autoplay = playing) {
    const el = ref.current;
    const target = chapters[chapter];
    if (!target) return;
    if (chapter === index) {
      if (el) el.currentTime = position;
    } else {
      playingNext.current = autoplay && target.ready;
      play(false);
      fail("");
    }
    update({ chapter, position }, true);
  }
  function seek(n: number) {
    jump(index, Math.max(0, Math.min(n, duration)));
  }
  function start() {
    void ref.current
      ?.play()
      .catch(() => fail("La lecture n’a pas pu démarrer. Relancez la piste."));
  }
  useEffect(() => {
    write("");
    const c = new AbortController();
    request<{ text: string }>(url + "/text", "GET", undefined, c.signal)
      .then(({ text }) => {
        if (!c.signal.aborted) write(text);
      })
      .catch((e) => {
        if (!c.signal.aborted) fail(message(e));
      });
    return () => c.abort();
  }, [url]);
  useEffect(() => {
    const interval = setInterval(flush, 15000);
    const hidden = () => {
      if (document.hidden) flush();
    };
    document.addEventListener("visibilitychange", hidden);
    window.addEventListener("pagehide", flush);
    return () => {
      clearInterval(interval);
      document.removeEventListener("visibilitychange", hidden);
      window.removeEventListener("pagehide", flush);
      flush();
    };
  }, []);
  useEffect(() => {
    if (ref.current) ref.current.playbackRate = prefs.speed;
  }, [prefs.speed, index]);
  useEffect(() => {
    if (!sleep) return;
    const end = Date.now() + sleep * 60000;
    const check = () => {
      if (Date.now() >= end) {
        ref.current?.pause();
        timer(0);
      }
    };
    const timeout = setTimeout(check, sleep * 60000);
    document.addEventListener("visibilitychange", check);
    return () => {
      clearTimeout(timeout);
      document.removeEventListener("visibilitychange", check);
    };
  }, [sleep]);
  function bookmark() {
    const { chapter, position, bookmarks } = state;
    if (
      !bookmarks.some(
        (b) =>
          b.chapter === chapter &&
          Math.floor(b.position) === Math.floor(position),
      )
    )
      update({ bookmarks: [...bookmarks, { chapter, position }] }, true);
  }
  const prev = chapters.findLastIndex((c, i) => i < index && c.ready);
  const next = chapters.findIndex((c, i) => i > index && c.ready);
  const paragraphs = text.split(/\n+/).filter(Boolean);
  if (paragraphs[0] === track.title) paragraphs.shift();
  return (
    <div className="flow">
      <Back
        onClick={() => {
          flush();
          close();
        }}
      />
      <div className="split reader">
        <section className="flow panel">
          <div className="identity">
            <Cover book={book} />
            <div>
              <h1>{book.title}</h1>
              <p>{book.author}</p>
              {track.voice?.startsWith("edge-") && (
                <p className="accent">
                  Voix ·{" "}
                  {track.voice
                    .split("-")
                    .at(-1)
                    ?.replace(/Neural$/, "")}{" "}
                  (Microsoft Edge)
                </p>
              )}
            </div>
          </div>
          <label>
            Sommaire
            <select
              value={index}
              onChange={(e) => jump(Number(e.target.value))}
            >
              {chapters.map((c, i) => (
                <option value={i} key={i}>
                  {i + 1}. {c.title}
                  {c.ready ? "" : " (texte)"}
                </option>
              ))}
            </select>
          </label>
          <h2>{track.title}</h2>
          {track.ready ? (
            <>
              <audio
                ref={ref}
                preload="metadata"
                src={base + url + "/audio"}
                onError={() =>
                  fail(
                    "Piste indisponible. Vérifiez votre connexion et rouvrez ce livre.",
                  )
                }
                onLoadedMetadata={(e) => {
                  const el = e.currentTarget;
                  el.playbackRate = prefs.speed;
                  el.currentTime = Math.min(
                    latest.current.position,
                    el.duration || duration,
                  );
                  if (playingNext.current) {
                    playingNext.current = false;
                    start();
                  }
                }}
                onPlay={() => {
                  play(true);
                  fail("");
                }}
                onPause={() => {
                  play(false);
                  flush();
                }}
                onTimeUpdate={(e) => {
                  if (
                    latest.current.chapter === index &&
                    e.currentTarget.readyState >= 1
                  )
                    update({ position: e.currentTarget.currentTime });
                }}
                onEnded={() => {
                  if (next >= 0) jump(next, 0, true);
                  else {
                    play(false);
                    flush();
                  }
                }}
              />
              <div>
                <Wave fraction={state.position / (duration || 1)} />
                <input
                  type="range"
                  min={0}
                  step={0.1}
                  max={duration}
                  aria-label="Position de lecture"
                  value={Math.min(duration, state.position)}
                  onChange={(e) => seek(Number(e.target.value))}
                />
                <div className="line">
                  <span>{clock(state.position)}</span>
                  <span>{clock(duration)}</span>
                </div>
              </div>
              <div className="transport actions">
                <Button
                  aria-label="Chapitre précédent"
                  disabled={prev < 0}
                  variant="ghost"
                  onClick={() => jump(prev)}
                >
                  <SkipBack />
                </Button>
                <Button
                  aria-label="Reculer de 15 secondes"
                  variant="ghost"
                  onClick={() => seek(state.position - 15)}
                >
                  <RotateCcw />
                  15
                </Button>
                <Button
                  aria-label={playing ? "Pause" : "Lecture"}
                  className="rounded-full"
                  onClick={() => (playing ? ref.current?.pause() : start())}
                >
                  {playing ? <Pause /> : <Play />}
                </Button>
                <Button
                  aria-label="Avancer de 15 secondes"
                  variant="ghost"
                  onClick={() => seek(state.position + 15)}
                >
                  15
                  <RotateCw />
                </Button>
                <Button
                  aria-label="Chapitre suivant"
                  disabled={next < 0}
                  variant="ghost"
                  onClick={() => jump(next)}
                >
                  <SkipForward />
                </Button>
              </div>
              <div className="controls">
                <label>
                  Vitesse
                  <select
                    value={prefs.speed}
                    onChange={(e) =>
                      settings({ ...prefs, speed: Number(e.target.value) })
                    }
                  >
                    {[0.75, 0.9, 1, 1.2, 1.5, 2].map((n) => (
                      <option key={n} value={n}>
                        {n.toLocaleString("fr-FR")}×
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Minuterie
                  <select
                    value={sleep}
                    onChange={(e) => timer(Number(e.target.value))}
                  >
                    {[0, 5, 10, 15, 30, 45, 60].map((n) => (
                      <option key={n} value={n}>
                        {n ? n + " min" : "Désactivée"}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            </>
          ) : (
            <p>
              Ce passage est disponible en texte. Vous pouvez le convertir
              depuis la bibliothèque.
            </p>
          )}
          <Notice error={error} />
          <Button variant="quiet" onClick={bookmark}>
            <BookmarkPlus />
            Ajouter un signet
          </Button>
          {state.bookmarks.map((b, i) => (
            <div className="line" key={i}>
              <Button
                variant="ghost"
                className="flex-1"
                onClick={() => jump(b.chapter, b.position)}
              >
                {chapters[b.chapter].title} · {clock(b.position)}
              </Button>
              <Button
                aria-label={"Supprimer le signet " + (i + 1)}
                variant="ghost"
                onClick={() =>
                  update(
                    { bookmarks: state.bookmarks.filter((_, k) => k !== i) },
                    true,
                  )
                }
              >
                <Trash2 />
              </Button>
            </div>
          ))}
        </section>
        <section className="flow reading">
          <div className="actions">
            <Button
              aria-label="Réduire le texte"
              disabled={prefs.font <= 14}
              variant="quiet"
              onClick={() => settings({ ...prefs, font: prefs.font - 2 })}
            >
              <Minus />
            </Button>
            <span>Texte {prefs.font}</span>
            <Button
              aria-label="Agrandir le texte"
              disabled={prefs.font >= 36}
              variant="quiet"
              onClick={() => settings({ ...prefs, font: prefs.font + 2 })}
            >
              <Plus />
            </Button>
            <Button
              variant="ghost"
              aria-label="Changer le thème"
              onClick={() =>
                settings({
                  ...prefs,
                  theme: prefs.theme === "dark" ? "light" : "dark",
                })
              }
            >
              {prefs.theme === "dark" ? <Sun /> : <Moon />}
            </Button>
          </div>
          <article style={{ fontSize: prefs.font / 16 + "rem" }}>
            <h2>{track.title}</h2>
            {!text && !error && <p>Chargement du texte…</p>}
            {paragraphs.map((t, i) => (
              <p key={i}>{t}</p>
            ))}
          </article>
        </section>
      </div>
    </div>
  );
}
