import type { components } from "./contract";
type Timeline = components["schemas"]["Timeline"];
type Cue = components["schemas"]["Cue"];

// Last cue reached in either direction, including scrubs and chapter replays.
function reached(cues: Cue[], field: "ms" | "offset", value: number) {
  let start = 0,
    end = cues.length;
  while (start < end) {
    const mid = (start + end) >>> 1;
    if (cues[mid][field] <= value) start = mid + 1;
    else end = mid;
  }
  return start - 1;
}

// Only fill gaps long enough to contain missed words. Even a long written
// token can be spoken quickly, and a pause does not advance the page.
function missingWords(t: Timeline, a: Cue, b: Cue) {
  return (
    !t.words.length ||
    b.ms - a.ms > 1200 ||
    (b.offset - a.offset > 24 && b.ms - a.ms > 500)
  );
}

export type Passage = { from: number; to: number; cursor: number };
export function passage(
  t: Timeline | null | undefined,
  seconds: number,
  length: number,
  duration: number,
): Passage | undefined {
  if (!t?.sentences.length) return;
  const ms = Math.round(seconds * 1000);
  const index = Math.max(0, reached(t.sentences, "ms", ms));
  const sentence = t.sentences[index],
    next = t.sentences[index + 1] ?? { offset: length, ms: duration * 1000 };
  // If a line wraps onto another page, turn it when the voice reaches the
  // next word. Interpolate only where the recording has no word times.
  const wordIndex = reached(t.words, "ms", ms);
  const previous = t.words[wordIndex],
    after = t.words[wordIndex + 1];
  const a =
    previous && previous.offset >= sentence.offset ? previous : sentence;
  const b = after && after.offset < next.offset ? after : next;
  const fraction = missingWords(t, a, b)
    ? Math.max(0, Math.min(1, (ms - a.ms) / Math.max(1, b.ms - a.ms)))
    : 0;
  return {
    from: sentence.offset,
    to: next.offset,
    cursor: Math.min(
      next.offset - 1,
      a.offset + Math.floor(fraction * (b.offset - a.offset)),
    ),
  };
}

export function secondsAt(
  t: Timeline | null | undefined,
  offset: number,
  length: number,
  duration: number,
) {
  if (!t?.sentences.length) return (duration * offset) / Math.max(1, length);
  const i = Math.max(0, reached(t.sentences, "offset", offset));
  const s = t.sentences[i],
    end = t.sentences[i + 1] ?? { offset: length, ms: duration * 1000 };
  if (offset <= s.offset) return s.ms / 1000;
  const j = reached(t.words, "offset", offset);
  const a = t.words[j]?.offset >= s.offset ? t.words[j] : s;
  const b = t.words[j + 1]?.offset < end.offset ? t.words[j + 1] : end;
  if (offset === a.offset) return a.ms / 1000;
  if (!missingWords(t, a, b)) return b.ms / 1000;
  const f = (offset - a.offset) / Math.max(1, b.offset - a.offset);
  return Math.ceil(a.ms + f * (b.ms - a.ms)) / 1000;
}
