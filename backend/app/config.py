from __future__ import annotations

import os
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("DATA_DIR", REPO_ROOT / "data")).resolve()
CATALOG_DIR = DATA_DIR / "catalog"
BOOKS_DIR = DATA_DIR / "books"
BOOKS_CSV = DATA_DIR / "books.csv"
ARTIFACTS_DIR = DATA_DIR / "artifacts"
DB_PATH = DATA_DIR / "app.db"

# tokenisation du cours : suites de lettres ASCII, en minuscules, d'au moins 3 lettres
WORD_RE = re.compile(rb"[A-Za-z]+")
MIN_WORD_LEN = 3

# contraintes du sujet
MIN_BOOKS = 1664
MIN_WORDS_PER_BOOK = 10_000


def tokenize(data: bytes) -> list[bytes]:
    return [w for w in WORD_RE.findall(data.lower()) if len(w) >= MIN_WORD_LEN]


def count_words(data: bytes) -> int:
    return sum(1 for _ in WORD_RE.finditer(data))


def cover_url(book_id: int) -> str:
    return f"https://www.gutenberg.org/cache/epub/{book_id}/pg{book_id}.cover.medium.jpg"


def gutenberg_url(book_id: int) -> str:
    return f"https://www.gutenberg.org/ebooks/{book_id}"
