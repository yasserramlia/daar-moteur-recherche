"""Corpus synthétique pour les tests et pour essayer le pipeline sans réseau."""
from __future__ import annotations

import argparse
import csv
import random
import re
from pathlib import Path

from app.config import BOOKS_CSV, BOOKS_DIR, DATA_DIR

FIELDS = ["id", "title", "authors", "subjects", "bookshelves", "language", "n_words"]
WORD = re.compile(r"[A-Za-z]+|[^A-Za-z]+")


def _random_vocab(rng: random.Random, n_topics: int, per_topic: int = 400):
    letters = "abcdefghijklmnopqrstuvwxyz"
    common = ["the", "and", "of", "to", "in", "that", "was", "his", "with", "for"]
    topics = []
    for _ in range(n_topics):
        topics.append(["".join(rng.choice(letters) for _ in range(rng.randint(3, 9)))
                       for _ in range(per_topic)])
    return common, topics


def generate(n: int, words: int, source: Path | None, seed: int = 42) -> int:
    rng = random.Random(seed)
    BOOKS_DIR.mkdir(parents=True, exist_ok=True)
    for p in BOOKS_DIR.glob("*.txt"):
        p.unlink()
    rows = []
    if source:
        texts = {p.stem: p.read_text(encoding="utf-8", errors="ignore") for p in sorted(source.glob("*.txt"))}
        chunks = {}
        for name, t in texts.items():
            toks = WORD.findall(t)
            size = 2 * words
            chunks[name] = [ "".join(toks[i:i + size]) for i in range(0, max(1, len(toks) - size), size)]
        names = [k for k in chunks if chunks[k]]
        for i in range(n):
            theme = names[i % len(names)]
            parts = []
            for _ in range(rng.randint(2, 4)):
                src = theme if rng.random() < 0.7 else rng.choice(names)
                parts.append(rng.choice(chunks[src]))
            body = "\n\n".join(parts) + "\n"
            book_id = 100000 + i
            (BOOKS_DIR / f"{book_id}.txt").write_text(body, encoding="utf-8")
            nw = len(re.findall(r"[A-Za-z]+", body))
            rows.append({"id": book_id, "title": f"{theme.replace('_', ' ').title()} — volume {i // len(names) + 1}",
                         "authors": "Synthetic corpus", "subjects": theme, "bookshelves": "",
                         "language": "en", "n_words": nw})
    else:
        common, topics = _random_vocab(rng, max(3, n // 25))
        for i in range(n):
            t = i % len(topics)
            out = []
            for _ in range(words):
                r = rng.random()
                if r < 0.4:
                    out.append(rng.choice(common))
                elif r < 0.9:
                    out.append(rng.choice(topics[t]))
                else:
                    out.append(rng.choice(rng.choice(topics)))
            lines = [" ".join(out[j:j + 12]) for j in range(0, len(out), 12)]
            book_id = 100000 + i
            (BOOKS_DIR / f"{book_id}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            rows.append({"id": book_id, "title": f"Topic {t} — book {i}", "authors": "Synthetic corpus",
                         "subjects": f"topic {t}", "bookshelves": "", "language": "en", "n_words": words})
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(BOOKS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--words", type=int, default=10_000)
    ap.add_argument("--source", type=Path, default=None)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args(argv)
    print(f"{generate(args.n, args.words, args.source, args.seed)} livres synthétiques dans {BOOKS_DIR}")


if __name__ == "__main__":
    main()
