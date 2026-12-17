import { passage, secondsAt } from "../src/sync";
import { test, expect } from "@playwright/test";
import { chapterParts, pagination } from "../src/pages";
test("Positions Unicode, anciens signets et références de l’édition", () => {
  const text = "Curieux voyage ! Une île… 🌊 Le phare.\n\n".repeat(570) + "fin";
  const n = Array.from(text).length;
  const pages = pagination(
    [text, "Fin"].map((s, i) => ({
      title: "Chapitre " + i,
      characters: Array.from(s).length,
      ready: true,
      duration: 1081,
      print_pages: i ? [{ offset: 1, label: "xii" }] : [],
    })),
  );
  const { at, pinned, locate, reference, total } = pages;
  expect(total).toBe(n + 3);
  expect(at(0, 0)).toBe(0);
  expect(at(0, 1081)).toBe(n - 1);
  expect(at(1, 0)).toBe(n);
  expect(locate(n - 1)).toBe(0);
  expect(locate(n)).toBe(1);
  expect(reference(n)).toBe("Chapitre 2 · 0 %");
  expect(reference(n + 1)).toBe("Page xii");
  const point = { chapter: 0, position: 0 };
  expect(pinned(point)).toBe(null);
  expect(pinned({ ...point, page: Math.ceil(n / 720) + 1 })).toBe(n);
  expect(pinned({ ...point, page: 2, anchor: 0 })).toBe(0);
  const body = "Chapitre 1\n\nLe port\n\n" + text;
  const { chars, slice } = chapterParts(body, "Chapitre 1 · Le port");
  const parts = slice(0, chars.length);
  expect(parts.slice(0, 3).map((p) => p.kind)).toEqual(["h3", "h2", "p"]);
  expect(parts.map((p) => p.text).join("\n\n")).toBe(body);
});

test("Le curseur respecte les repères audio, même en revenant en arrière", () => {
  const data = {
    method: "words" as const,
    sentences: [
      { offset: 0, ms: 0 },
      { offset: 120, ms: 1800 },
    ],
    words: [
      { offset: 80, ms: 900 },
      { offset: 90, ms: 1550 },
      { offset: 124, ms: 1860 },
    ],
  };
  expect(passage(data, 0.91, 180, 4)).toMatchObject({
    from: 0,
    to: 120,
    cursor: 80,
  });
  expect(passage(data, 1.8, 180, 4)).toEqual({
    from: 120,
    to: 180,
    cursor: 120,
  });
  expect(passage(data, 1.6, 180, 4)?.cursor).toBe(90);
  expect(secondsAt(data, 120, 180, 4)).toBe(1.8);
  expect(secondsAt(data, 90, 180, 4)).toBe(1.55);
  expect(secondsAt(data, 86, 180, 4)).toBe(1.55);
  expect(passage(data, 0.45, 180, 4)?.cursor).toBe(40);
  expect(passage({ ...data, words: [] }, 0.9, 180, 4)?.cursor).toBe(60);
  expect(passage(null, 0, 180, 4)).toBeUndefined();
});
