import { PageView } from "./PageView";
import { useChapter, type TextResponse } from "./useChapter";
import { passage, secondsAt } from "./sync";
import { useSleepTimer } from "./useSleepTimer";
import { pagination } from "./pages";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  BookmarkPlus,
  BookOpen,
  Headphones,
  Plus,
  Minus,
  Sun,
  Moon,
  List,
  Play,
  Pause,
  SkipBack,
  SkipForward,
  RotateCcw,
  RotateCw,
  Trash2,
} from "lucide-react";
import { Back, Cover, Notice } from "./ui/parts";
import { Button } from "./ui/button";
import { base, clock, message, type Book, type State, type Prefs } from "./api";

type Props = {
  book: Book;
  sample?: (TextResponse & { audio: string })[];
  backLabel?: string;
  onFinished?: () => void;
  readOnly: boolean;
  opening: boolean;
  prefs: Prefs;
  settings: (p: Prefs) => void;
  save: (s: State) => Promise<void>;
  close: () => void;
};
export function Reader({
  book,
  sample,
  backLabel = "Bibliothèque",
  onFinished,
  readOnly,
  opening,
  prefs,
  settings,
  save,
  close,
}: Props) {
  const path = "/books/" + book.id;
  const chapters = book.chapters;
  const pages = useMemo(() => pagination(chapters), [chapters]);
  const [only, showOnly] = useState(readOnly);
  const [state, render] = useState<State>(() => {
    const s = book.state;
    if (opening)
      return { ...s, chapter: 0, position: 0, page: null, anchor: null };
    if (
      !readOnly &&
      !s.page &&
      s.anchor == null &&
      !chapters[s.chapter]?.ready &&
      !s.position &&
      s.chapter === 0
    ) {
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
    [error, fail] = useState("");
  const sleep = useSleepTimer(() => {
    playingNext.current = false;
    ref.current?.pause();
  });
  const index = state.chapter,
    track = chapters[index],
    duration = Math.max(track.duration, 0);
  const url = path + "/chapters/" + index;
  function update(s: Partial<State>, persist = false) {
    latest.current = { ...latest.current, ...s };
    render(latest.current);
    if (opening && location.hash.endsWith("/opening"))
      history.replaceState(null, "", "#reader/" + book.id);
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
  const pinned = pages.pinned(state);
  const visible = pinned == null ? index : pages.locate(pinned);
  const content = useChapter(
    path + "/chapters/" + visible + "/text",
    sample?.[visible],
  );
  const timeline = content.current?.timeline;
  const active =
    pinned == null && track.ready
      ? passage(timeline, state.position, track.characters, duration)
      : undefined;
  const anchor =
    pinned ??
    (active
      ? pages.entries[index].first + active.cursor
      : pages.at(index, state.position));
  function jump(
    chapter: number,
    position = 0,
    autoplay = playing,
    pinned: number | null = null,
  ) {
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
    update({ chapter, position, page: null, anchor: pinned }, true);
  }
  function seek(n: number) {
    jump(index, Math.max(0, Math.min(n, duration)), playing, pinned);
  }
  function start() {
    void ref.current
      ?.play()
      .catch(() => fail("La lecture n’a pas pu démarrer. Relancez la piste."));
  }
  useEffect(() => {
    const interval = setInterval(flush, 5000);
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
  // The browser's timeupdate event may be too infrequent at 2×.
  // Read the media clock without advancing it while paused or buffering.
  useEffect(() => {
    if (!playing || !timeline || pinned != null || only) return;
    const el = ref.current;
    if (!el) return;
    const check = () => {
      if (
        el.paused ||
        el.seeking ||
        el.readyState < 2 ||
        latest.current.chapter !== index
      )
        return;
      const pos = el.currentTime;
      const now = passage(timeline, pos, track.characters, duration);
      const old = passage(
        timeline,
        latest.current.position,
        track.characters,
        duration,
      );
      if (now?.from !== old?.from || now?.cursor !== old?.cursor)
        update({ position: pos });
    };
    const timer = window.setInterval(check, 60);
    return () => window.clearInterval(timer);
  }, [playing, timeline, index, only, pinned, duration, track.characters]);
  function bookmark() {
    const { chapter, position, bookmarks } = state;
    if (
      !bookmarks.some(
        (b) =>
          pages.pinned(b) === anchor &&
          b.chapter === chapter &&
          Math.floor(b.position) === Math.floor(position),
      )
    )
      update(
        { bookmarks: [...bookmarks, { chapter, position, anchor }] },
        true,
      );
  }
  const prev = chapters.findLastIndex((c, i) => i < index && c.ready);
  const next = chapters.findIndex((c, i) => i > index && c.ready);
  function toggle() {
    if (!only) {
      playingNext.current = false;
      ref.current?.pause();
      update({ page: null, anchor }, true);
    }
    showOnly(!only);
    if (!sample)
      history.replaceState(
        null,
        "",
        "#reader/" + book.id + (!only ? "/read" : ""),
      );
  }
  function playback() {
    if (playing) ref.current?.pause();
    else start();
  }
  function listen() {
    const { first } = pages.entries[visible];
    const seconds = secondsAt(
      timeline,
      anchor - first,
      chapters[visible].characters,
      chapters[visible].duration,
    );
    jump(visible, seconds, true);
    if (visible === index) start();
  }
  const chapterOptions = (
    <label className="reader-toc">
      <List aria-hidden />
      <span>Sommaire</span>
      <select
        aria-label="Sommaire"
        value={only ? visible : index}
        onChange={(e) => {
          const dest = Number(e.target.value);
          if (only)
            update({ anchor: pages.entries[dest].first, page: null }, true);
          else jump(dest);
        }}
      >
        {chapters.map((c, i) => (
          <option value={i} key={i}>
            {i + 1}. {c.title}
            {c.ready ? "" : " (texte)"}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <div className="reader">
      <div className="book-bar">
        <Back
          onClick={() => {
            flush();
            close();
          }}
        >
          <span className="control-label">{backLabel}</span>
        </Back>
        <div className="reader-title">
          <Cover book={book} />
          <div>
            <h1>{book.title}</h1>
            <p>{book.author}</p>
          </div>
        </div>
        <div className="reader-controls">
          <div className="font-tools">
            <Button
              aria-label="Réduire le texte"
              disabled={prefs.font <= 14}
              variant="ghost"
              onClick={() => settings({ ...prefs, font: prefs.font - 2 })}
            >
              <Minus />
            </Button>
            <span aria-live="polite">Aa {prefs.font}</span>
            <Button
              aria-label="Agrandir le texte"
              disabled={prefs.font >= 36}
              variant="ghost"
              onClick={() => settings({ ...prefs, font: prefs.font + 2 })}
            >
              <Plus />
            </Button>
          </div>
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
          <Button
            variant="quiet"
            onClick={toggle}
            title={only ? "Avec audio" : "Livre seul"}
          >
            {only ? (
              <>
                <Headphones />
                <span className="control-label">Avec audio</span>
              </>
            ) : (
              <>
                <BookOpen />
                <span className="control-label">Livre seul</span>
              </>
            )}
          </Button>
          <Button
            variant="ghost"
            onClick={bookmark}
            aria-label="Ajouter un signet"
            aria-pressed={state.bookmarks.some(
              (b) => pages.pinned(b) === anchor,
            )}
            title="Ajouter un signet"
          >
            <BookmarkPlus />
            {state.bookmarks.length || ""}
          </Button>
        </div>
      </div>
      <PageView
        content={content}
        highlight={only ? undefined : active}
        book={book}
        prefs={prefs}
        anchor={anchor}
        pages={pages}
        turn={(n) => update({ anchor: n, page: null }, true)}
        follow={pinned == null && track.ready}
        readingOnly={only}
        hasAudio={track.ready}
        listen={chapters[visible].ready ? listen : undefined}
      />
      {track.ready && (
        <audio
          ref={ref}
          preload={only ? "none" : "metadata"}
          src={sample ? sample[index].audio : base + url + "/audio"}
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
              e.currentTarget.readyState >= 1 &&
              Math.abs(e.currentTarget.currentTime - latest.current.position) >
                0.001
            )
              update({ position: e.currentTarget.currentTime });
          }}
          onEnded={() => {
            if (next >= 0) jump(next, 0, true, pinned);
            else {
              play(false);
              flush();
              onFinished?.();
            }
          }}
        />
      )}
      <section className="listening" hidden={only}>
        {track.ready ? (
          <div className="player-strip">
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
                className="rounded-full play-toggle"
                onClick={playback}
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

            <div className="timeline">
              <span>{clock(state.position)}</span>
              <input
                type="range"
                min={0}
                step={0.1}
                max={duration}
                aria-label="Position de lecture"
                value={Math.min(duration, state.position)}
                onChange={(e) => seek(Number(e.target.value))}
              />
              <span>{clock(duration)}</span>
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
                  {[0.75, 0.8, 0.9, 1, 1.2, 1.5, 2].map((n) => (
                    <option key={n} value={n}>
                      {n.toLocaleString("fr-FR")}×
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span className="sleep-label">
                  Minuterie
                  {sleep.minutes > 0 && (
                    <span
                      role="timer"
                      aria-label="Temps restant avant la pause"
                    >
                      {clock(sleep.remaining)}
                    </span>
                  )}
                </span>
                <select
                  aria-label="Minuterie"
                  value={sleep.minutes}
                  onChange={(e) => sleep.set(Number(e.target.value))}
                >
                  {[0, 5, 10, 15, 30, 45, 60].map((n) => (
                    <option key={n} value={n}>
                      {n ? n + " min" : "Désactivée"}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </div>
        ) : (
          <p>
            Ce chapitre est disponible en texte. Vous pouvez préparer l’audio
            depuis la bibliothèque.
          </p>
        )}
      </section>
      <Notice error={error} />
      <div className="chapter-detail">
        {chapterOptions}
        <p>{chapters[only ? visible : index].title}</p>
      </div>
      {state.bookmarks.length > 0 && (
        <section aria-label="Mes signets" className="reader-marks">
          <h2>Mes signets</h2>
          {state.bookmarks.map((b, i) => {
            const mark = pages.pinned(b) ?? pages.at(b.chapter, b.position);
            return (
              <div className="line" key={i}>
                <Button
                  variant="ghost"
                  className="flex-1"
                  onClick={() => {
                    if (only) update({ anchor: mark, page: null }, true);
                    else jump(b.chapter, b.position, playing, mark);
                    document
                      .querySelector(".reading")
                      ?.scrollIntoView({ block: "start" });
                  }}
                >
                  {pages.reference(mark)} · {chapters[pages.locate(mark)].title}{" "}
                  · {clock(b.position)}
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
            );
          })}
        </section>
      )}
    </div>
  );
}
