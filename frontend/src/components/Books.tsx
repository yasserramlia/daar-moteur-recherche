import { useState } from "react";
import { Link } from "react-router-dom";
import type { BookCard } from "../api";
import { bindingColor, firstAuthor, fmt, shortTitle } from "../util";

export function Cover({ book, size = "m" }: { book: BookCard; size?: "s" | "m" | "l" }) {
  const [failed, setFailed] = useState(false);
  if (failed)
    return (
      <div className={`cover cover--${size} cover--plain`} style={{ background: bindingColor(book.id) }} aria-hidden>
        <span>{shortTitle(book.title)}</span>
      </div>
    );
  return (
    <img
      className={`cover cover--${size}`}
      src={book.cover}
      alt=""
      loading="lazy"
      onError={() => setFailed(true)}
    />
  );
}

export function Shelf({ books, note }: { books: (BookCard & { note?: string })[]; note?: (b: BookCard & { note?: string }) => string }) {
  const max = Math.max(...books.map((b) => b.n_words), 1);
  const min = Math.min(...books.map((b) => b.n_words), max);
  const span = Math.log(max) - Math.log(min) || 1;
  return (
    <ul className="shelf">
      {books.map((b) => {
        const h = 150 + (70 * (Math.log(b.n_words || min) - Math.log(min))) / span;
        return (
          <li key={b.id}>
            <Link
              to={`/book/${b.id}`}
              className="spine"
              style={{ height: `${h}px`, background: bindingColor(b.id) }}
              title={`${b.title} — ${firstAuthor(b.authors)}${note ? ` (${note(b)})` : ""}`}
            >
              <span className="spine__title">{shortTitle(b.title)}</span>
              <span className="spine__author">{firstAuthor(b.authors).split(",")[0]}</span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

export function Byline({ book }: { book: BookCard }) {
  return (
    <p className="byline">
      {firstAuthor(book.authors) || "Auteur inconnu"}
      <span className="byline__words">{fmt(book.n_words)} mots</span>
    </p>
  );
}
