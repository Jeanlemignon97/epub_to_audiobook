import { useState, type ReactNode } from "react";
import { BookOpen, ChevronLeft } from "lucide-react";
import { base, type Book } from "../api";
import { Button } from "./button";
export function Cover({ book }: { book: Book }) {
  const [broken, set] = useState(false);
  return book.cover && !broken ? (
    <img
      className="cover"
      alt=""
      src={base + "/books/" + book.id + "/cover"}
      onError={() => set(true)}
    />
  ) : (
    <span className="cover fallback">
      <BookOpen size={32} />
    </span>
  );
}
export function Back({
  onClick,
  children = "Bibliothèque",
}: {
  onClick: () => void;
  children?: ReactNode;
}) {
  return (
    <Button variant="ghost" className="self-start" onClick={onClick}>
      <ChevronLeft />
      {children}
    </Button>
  );
}
export function Wave({ fraction = 0.36 }: { fraction?: number }) {
  return (
    <div aria-hidden className="wave">
      {Array.from({ length: 56 }, (_, i) => (
        <i
          key={i}
          style={{
            height:
              4 + Math.abs(Math.cos(i * 13.9) * Math.sin(i / 6)) * 32 + "px",
            background: i < 56 * fraction ? "var(--accent)" : "var(--muted)",
          }}
        />
      ))}
    </div>
  );
}
export function Notice({ error }: { error: string }) {
  return error ? (
    <p className="notice" role="alert">
      {error}
    </p>
  ) : null;
}
