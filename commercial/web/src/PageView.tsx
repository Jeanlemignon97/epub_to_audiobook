import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  AudioLines,
  Play,
  BookOpen,
} from "lucide-react";
import { message, request, type Book, type Prefs } from "./api";
import { paginate, type Leaf, type pagination } from "./pages";
import { Button } from "./ui/button";
import { Notice } from "./ui/parts";

type Props = {
  book: Book;
  pages: ReturnType<typeof pagination>;
  anchor: number;
  turn: (n: number | null) => void;
  follow: boolean;
  readingOnly: boolean;
  prefs: Prefs;
  listen?: () => void;
  hasAudio: boolean;
};

export function PageView({
  book,
  pages,
  anchor,
  turn,
  follow,
  readingOnly,
  prefs,
  listen,
  hasAudio,
}: Props) {
  const i = pages.locate(anchor),
    chapter = book.chapters[i],
    first = pages.entries[i].first;
  const url = "/books/" + book.id + "/chapters/" + i + "/text";
  const [result, set] = useState<{
    url: string;
    text?: string;
    error?: string;
  }>();
  const [attempt, retry] = useState(0);
  const frame = useRef<HTMLDivElement>(null),
    area = useRef<HTMLDivElement>(null);
  const [layout, draw] = useState<{
    url: string;
    columns: number;
    leaves: Leaf[];
  }>();
  useEffect(() => {
    const c = new AbortController();
    set(undefined);
    request<{ text: string }>(url, "GET", undefined, c.signal)
      .then(({ text }) => {
        if (!c.signal.aborted) set({ url, text });
      })
      .catch((e) => {
        if (!c.signal.aborted) set({ url, error: message(e) });
      });
    return () => c.abort();
  }, [url, attempt]);
  const current = result?.url === url ? result : undefined;
  // The API returns fresh chapter objects on every progress save.
  // Stable primitive dependencies avoid remeasuring a long chapter during playback.
  const markers = JSON.stringify(chapter.print_pages ?? []);
  useLayoutEffect(() => {
    const box = area.current,
      spread = frame.current,
      text = current?.text;
    if (!box || !spread || !text?.trim()) return;
    let key = "",
      active = true;
    const update = () => {
      if (!active || !box.clientWidth || !box.clientHeight) return;
      const columns =
        Number(getComputedStyle(spread).getPropertyValue("--columns")) || 1;
      const style = getComputedStyle(box);
      const size = [
        box.getBoundingClientRect().width,
        box.clientHeight,
        style.fontSize,
        columns,
      ].join("/");
      if (size === key) return;
      key = size;
      draw({
        url,
        columns,
        leaves: paginate(box, text, chapter.title, JSON.parse(markers)),
      });
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(box);
    const reset = () => {
      key = "";
      update();
    };
    document.fonts.addEventListener("loadingdone", reset);
    return () => {
      active = false;
      observer.disconnect();
      document.fonts.removeEventListener("loadingdone", reset);
    };
  }, [url, current?.text, chapter.title, markers, prefs.font, readingOnly]);
  const leaves = layout?.url === url ? layout.leaves : [];
  const columns = layout?.columns ?? 1;
  const selected = Math.max(
    0,
    leaves.findLastIndex((l) => l.start <= anchor - first),
  );
  const left = selected - (selected % columns);
  const before = left > 0 ? first + leaves[left - columns].start : first - 1;
  const after =
    left + columns < leaves.length
      ? first + leaves[left + columns].start
      : first + chapter.characters;
  const ready = !!leaves.length;
  function step(dir: number) {
    const target = dir > 0 ? after : before;
    if (!ready || target < 0 || target >= pages.total) return;
    turn(target);
  }
  const touch = useRef<{ x: number; y: number } | null>(null);
  const percent = Math.floor(
    (100 * (leaves[left]?.start ?? 0)) / Math.max(1, chapter.characters),
  );
  const marks = pages.entries.flatMap((e) => e.marks);
  const printed = leaves[selected]?.print;
  const liveLabel = printed
    ? "Page " + printed
    : "Chapitre " + (i + 1) + " · " + percent + " %";
  const activePrint = pages.entries[i].marks.findLast(
    (m) => m.anchor <= anchor,
  );
  const arrow = (direction: number) => (
    <Button
      variant="ghost"
      className={direction < 0 ? "leaf-prev" : "leaf-next"}
      aria-label={direction < 0 ? "Page précédente" : "Page suivante"}
      disabled={!ready || (direction < 0 ? before < 0 : after >= pages.total)}
      onClick={() => step(direction)}
    >
      {direction < 0 ? <ArrowLeft /> : <ArrowRight />}
    </Button>
  );
  return (
    <section
      className="reading"
      aria-label="Livre paginé"
      tabIndex={0}
      style={{ fontSize: prefs.font / 16 + "rem" }}
      onKeyDown={(e) => {
        if (
          e.altKey ||
          e.ctrlKey ||
          e.metaKey ||
          e.shiftKey ||
          (e.target as HTMLElement).matches("input,select,textarea")
        )
          return;
        if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
          e.preventDefault();
          step(e.key === "ArrowRight" ? 1 : -1);
        }
      }}
    >
      <div className="reading-stage">
        {arrow(-1)}
        <div
          ref={frame}
          className={"spread" + (leaves.length === 1 ? " single" : "")}
          onTouchStart={(e) => {
            const t = e.touches[0];
            touch.current =
              e.touches.length === 1 ? { x: t.clientX, y: t.clientY } : null;
          }}
          onTouchCancel={() => {
            touch.current = null;
          }}
          onTouchEnd={(e) => {
            const p = touch.current;
            touch.current = null;
            if (!p || e.touches.length || window.getSelection()?.toString())
              return;
            const t = e.changedTouches[0],
              dx = t.clientX - p.x;
            if (
              Math.abs(dx) > 55 &&
              Math.abs(dx) > 2 * Math.abs(t.clientY - p.y)
            )
              step(dx < 0 ? 1 : -1);
          }}
        >
          {[0, 1].map((side) => {
            const leaf = leaves[left + side];
            return (
              <article
                className="leaf"
                key={side}
                aria-hidden={side === 1 && !leaf ? true : undefined}
              >
                <div className="running-title">
                  {leaf?.parts[0]?.kind === "h3" ? (
                    <span aria-hidden="true">❦</span>
                  ) : leaf || side === 0 ? (
                    "Chapitre " + (i + 1)
                  ) : (
                    ""
                  )}
                </div>
                <div className="leaf-space" ref={side === 0 ? area : undefined}>
                  <div className="leaf-copy">
                    {leaf?.parts.map(({ kind: Tag, text }, j) => (
                      <Tag key={j}>{text}</Tag>
                    ))}
                  </div>
                </div>
                <div className="leaf-foot">
                  {leaf?.print ? (
                    <span>p. {leaf.print}</span>
                  ) : leaf ? (
                    <span aria-hidden="true">◆</span>
                  ) : null}
                </div>
              </article>
            );
          })}
          {!ready && (
            <div className="sheet-status">
              {current?.error ? (
                <>
                  <Notice error={current.error} />
                  <Button variant="quiet" onClick={() => retry((n) => n + 1)}>
                    Recharger le texte
                  </Button>
                </>
              ) : current && !current.text?.trim() ? (
                <p>Aucun texte dans cette section.</p>
              ) : (
                <p role="status">Ouverture du chapitre…</p>
              )}
            </div>
          )}
        </div>
        {arrow(1)}
        <div className="reading-progress" aria-live="polite">
          {ready ? liveLabel : ""}
        </div>
      </div>
      <div className="paper-tools">
        <span className="desktop-progress">{ready ? liveLabel : ""}</span>
        {marks.length > 0 && (
          <label className="print-nav">
            <BookOpen aria-hidden />
            Pages de l’édition
            <select
              aria-label="Pages de l’édition"
              value={activePrint?.anchor ?? ""}
              onChange={(e) => {
                if (e.target.value) turn(Number(e.target.value));
              }}
            >
              <option value="" disabled>
                Choisir
              </option>
              {marks.map((m) => (
                <option key={m.anchor} value={m.anchor}>
                  p. {m.label}
                </option>
              ))}
            </select>
          </label>
        )}
        {!readingOnly && hasAudio && (
          <Button
            variant="ghost"
            aria-pressed={follow}
            title="Suivi estimé selon la durée du chapitre"
            onClick={() => turn(follow ? anchor : null)}
          >
            <AudioLines />
            <span className={follow ? "control-label" : undefined}>
              {follow ? "Suivi audio activé" : "Suivre l’audio"}
            </span>
          </Button>
        )}
        {!readingOnly && !follow && listen && (
          <Button variant="quiet" onClick={listen}>
            <Play />
            Écouter ce passage
          </Button>
        )}
      </div>
    </section>
  );
}
