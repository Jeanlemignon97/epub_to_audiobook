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
