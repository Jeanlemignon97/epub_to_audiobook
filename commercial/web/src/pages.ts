import type { Book } from "./api";

type Chapters = Book["chapters"];
type Point = Pick<Book["state"], "chapter" | "position" | "page" | "anchor">;

// A text position is a code point in the concatenated chapter texts. Screens
// and printed labels are presentation only. Old saves used 720-character units.
export function pagination(chapters: Chapters) {
  let total = 0,
    legacy = 1;
  const entries = chapters.map(({ characters, print_pages }) => {
    const first = total,
      oldFirst = legacy,
      oldCount = Math.max(1, Math.ceil(characters / 720));
    total += characters;
    legacy += oldCount;
    return {
      first,
      oldFirst,
      oldCount,
      marks: (print_pages ?? []).map((p) => ({
        ...p,
        anchor: first + p.offset,
      })),
    };
  });
  const locate = (n: number) =>
    Math.max(
      0,
      entries.findLastIndex((e) => e.first <= n),
    );
  function at(chapter: number, position: number) {
    const c = chapters[chapter];
    const fraction = c.duration > 0 ? Math.max(0, position) / c.duration : 0;
    return (
      entries[chapter].first +
      Math.max(
        0,
        Math.min(c.characters - 1, Math.floor(c.characters * fraction)),
      )
    );
  }
  function pinned(s: Point) {
    if (s.anchor != null) return Math.max(0, Math.min(total - 1, s.anchor));
    if (!s.page) return null;
    const i = Math.max(
      0,
      entries.findLastIndex((e) => e.oldFirst <= s.page!),
    );
    const { oldFirst, oldCount, first } = entries[i];
    return (
      first +
      Math.floor(((s.page - oldFirst) * chapters[i].characters) / oldCount)
    );
  }
  function reference(n: number) {
    const i = locate(n);
    const label = entries[i].marks.findLast((m) => m.anchor <= n)?.label;
    return label
      ? "Page " + label
      : "Chapitre " +
          (i + 1) +
          " · " +
          Math.floor(
            ((n - entries[i].first) * 100) /
              Math.max(1, chapters[i].characters),
          ) +
          " %";
  }
  return { total, entries, at, pinned, locate, reference };
}

export type Part = { start: number; text: string; kind: "p" | "h2" | "h3" };
export type Leaf = { start: number; parts: Part[]; print?: string };
const simplify = (s: string) =>
  s.toLocaleLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");
export function chapterParts(text: string, title: string) {
  const first = text.split(/\n+/, 2);
  const two =
    first.length === 2 && simplify(first.join(" ")) === simplify(title);
  const one = simplify(first[0]) === simplify(title);
  const headingEnd = two
    ? Array.from(
        text.slice(
          0,
          text.indexOf(first[1], first[0].length) + first[1].length,
        ),
      ).length
    : one
      ? Array.from(first[0]).length
      : 0;
  const chars = Array.from(text);
  function slice(from: number, to: number) {
    const result: Part[] = [];
    // Keep offsets in code points, including skipped paragraph breaks.
    const blocks = chars.slice(from, to).join("").split("\n");
    let start = from;
    for (const value of blocks) {
      const size = Array.from(value).length;
      if (value.trim()) {
        const kind =
          start < headingEnd ? (two && start === 0 ? "h3" : "h2") : "p";
        result.push({ kind, text: value, start });
      }
      start += size + 1;
    }
    return result;
  }
  return { chars, slice };
}

// Measure the browser's real fonts and wrapping. The measuring node is removed
// before paint. Break only at word boundaries unless a single token fills a page.
export function paginate(
  element: HTMLElement,
  text: string,
  title: string,
  marks: { offset: number; label: string }[],
) {
  const { chars, slice } = chapterParts(text, title);
  const height = element.clientHeight;
  const probe = document.createElement("div");
  probe.className = "leaf-copy paper-measure";
  probe.setAttribute("aria-hidden", "true");
  element.appendChild(probe);
  const leaves: Leaf[] = [];
  const ends = chars.flatMap((c, i) =>
    /\s/u.test(c) && !/\s/u.test(chars[i + 1] ?? "") ? [i + 1] : [],
  );
  if (ends.at(-1) !== chars.length) ends.push(chars.length);
  const boundaries = marks
    .filter((m) => m.offset >= 0 && m.offset < chars.length)
    .sort((a, b) => a.offset - b.offset);
  let start = 0,
    word = 0,
    mark = 0,
    print: string | undefined;
  try {
    while (start < chars.length) {
      while (mark < boundaries.length && boundaries[mark].offset <= start)
        print = boundaries[mark++].label;
      const limit = boundaries[mark]?.offset ?? chars.length;
      while (ends[word] <= start) word++;
      function fits(end: number) {
        probe.replaceChildren(
          ...slice(start, end).map((part) => {
            const el = document.createElement(part.kind);
            el.textContent = part.text;
            return el;
          }),
        );
        return probe.getBoundingClientRect().height <= height - 1;
      }
      let low = word - 1,
        high = word;
      const edge = (i: number) => Math.min(limit, ends[i] ?? limit);
      let stride = 16;
      high = Math.min(ends.length - 1, word + stride);
      while (fits(edge(high))) {
        low = high;
        if (edge(high) === limit) break;
        stride *= 2;
        high = Math.min(ends.length - 1, word + stride);
      }
      while (low + 1 < high) {
        const mid = Math.floor((low + high) / 2);
        if (fits(edge(mid))) low = mid;
        else high = mid;
      }
      let end = low >= word ? edge(low) : start;
      if (end <= start) {
        let max = edge(word);
        end = start + 1;
        while (end < max) {
          const mid = Math.ceil((end + max) / 2);
          if (fits(mid)) end = mid;
          else max = mid - 1;
        }
      }
      const parts = slice(start, end);
      if (parts.length) leaves.push({ start, parts, print });
      start = end;
    }
  } finally {
    probe.remove();
  }
  return leaves;
}
