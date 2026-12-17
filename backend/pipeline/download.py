"""Télécharge des livres anglais de Project Gutenberg (au moins 10 000 mots) et écrit data/books.csv."""
from __future__ import annotations

import argparse
import csv
import html
import io
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin

from app.config import (BOOKS_CSV, BOOKS_DIR, CATALOG_DIR, MIN_WORDS_PER_BOOK,
                        count_words)

# Gutenberg interdit de crawler le site web : on passe par /robot/harvest ou par un miroir officiel
HARVEST_URL = "https://www.gutenberg.org/robot/harvest?filetypes[]=txt&langs[]={lang}"
CATALOG_URL = "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv"
USER_AGENT = "daar-projet2-search-engine/1.0 (student project, Sorbonne Universite)"

_START = re.compile(rb"\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG[^\n]*\n", re.I)
_END = re.compile(rb"\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG", re.I)
_ZIP_LINK = re.compile(r'href="([^"]*?/(\d+)/(\d+)(-0|-8)?\.zip)"', re.I)
_NEXT_LINK = re.compile(r'href="([^"]*harvest\?[^"]*offset=\d+[^"]*)"', re.I)
# suffixe des fichiers : -0 pour l'UTF-8, rien pour l'ASCII, -8 pour le latin-1
_PREFERENCE = {"-0": 0, "": 1, "-8": 2}
MIRRORS = [
    "https://gutenberg.pglaf.org",
    "http://aleph.gutenberg.org",
    "https://mirror.csclub.uwaterloo.ca/gutenberg",
    "http://mirrors.xmission.com/gutenberg",
]


def http_get(url: str, timeout: int = 60, retries: int = 5) -> bytes:
    delay = 5.0
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            # on ne réessaie que les erreurs passagères, en doublant l'attente à chaque fois
            if e.code not in (429, 500, 502, 503, 504) or attempt == retries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == retries - 1:
                raise
        time.sleep(delay)
        delay *= 2
    raise RuntimeError("inaccessible")


def parse_harvest_page(page: str, base_url: str) -> tuple[dict[int, str], str | None]:
    best: dict[int, tuple[int, str]] = {}
    for url, folder, stem, suffix in _ZIP_LINK.findall(page):
        if folder != stem:
            continue
        book_id = int(stem)
        rank = _PREFERENCE.get(suffix or "", 3)
        if book_id not in best or rank < best[book_id][0]:
            best[book_id] = (rank, urljoin(base_url, html.unescape(url)))
    nxt = _NEXT_LINK.search(page)
    next_url = urljoin(base_url, html.unescape(nxt.group(1))) if nxt else None
    return {k: v for k, (_, v) in best.items()}, next_url


def harvest(lang: str, delay: float):
    url = HARVEST_URL.format(lang=lang)
    seen_pages = set()
    while url and url not in seen_pages:
        seen_pages.add(url)
        page = http_get(url).decode("utf-8", "replace")
        links, url = parse_harvest_page(page, url)
        yield from sorted(links.items())
        time.sleep(delay)


# arborescence des miroirs : 1234 est dans 1/2/3/1234/, les livres 1 à 9 dans 0/
def mirror_urls(mirror: str, book_id: int) -> list[str]:
    d = str(book_id)
    base = f"0/{d}" if len(d) == 1 else "/".join(d[:-1]) + f"/{d}"
    m = mirror.rstrip("/")
    return [f"{m}/{base}/{d}-0.txt", f"{m}/{base}/{d}.txt", f"{m}/{base}/{d}-8.txt",
            f"{m}/cache/epub/{d}/pg{d}.txt"]


# premier miroir qui sert vraiment le livre 11 (Alice)
def probe_mirror(candidates: list[str]) -> str | None:
    for m in candidates:
        for url in mirror_urls(m, 11):
            try:
                if http_get(url, timeout=30, retries=2)[:100_000].count(b"Alice"):
                    return m
            except Exception:
                continue
    return None


def harvest_available(lang: str) -> bool:
    try:
        http_get(HARVEST_URL.format(lang=lang), timeout=30, retries=2)
        return True
    except Exception as e:
        print(f"Interface « harvest » indisponible ({e}) : passage par un miroir.", file=sys.stderr)
        return False


def fetch_mirror(book_id: int, mirror: str) -> tuple[bytes | None, str]:
    for url in mirror_urls(mirror, book_id):
        try:
            raw = http_get(url, timeout=60, retries=3)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            return None, f"échec du téléchargement ({e})"
        except Exception as e:
            return None, f"échec du téléchargement ({e})"
        if url.endswith("-8.txt"):
            return raw.decode("latin-1").encode("utf-8"), ""
        try:
            raw.decode("utf-8")
            return raw, ""
        except UnicodeDecodeError:
            return raw.decode("latin-1").encode("utf-8"), ""
    return None, "absent du miroir"


def unzip_text(data: bytes, latin1: bool) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".txt")]
        if not names:
            raise ValueError("pas de fichier .txt dans l'archive")
        raw = z.read(max(names, key=lambda n: z.getinfo(n).file_size))
    if latin1:
        return raw.decode("latin-1").encode("utf-8")
    try:
        raw.decode("utf-8")
        return raw
    except UnicodeDecodeError:
        return raw.decode("latin-1").encode("utf-8")


def parse_header(data: bytes) -> dict:
    head = data[:20_000].decode("utf-8", "replace").replace("\r\n", "\n")
    m = _START.search(head.encode())
    if m:
        head = head[:m.start()]
    meta = {}
    lines = head.split("\n")
    for i, line in enumerate(lines):
        for key in ("Title", "Author", "Language"):
            if line.startswith(f"{key}:") and key not in meta:
                value = line[len(key) + 1:].strip()
                j = i + 1
                while j < len(lines) and lines[j].startswith((" ", "\t")) and lines[j].strip():
                    value += " " + lines[j].strip()
                    j += 1
                meta[key] = value
    return meta


def strip_gutenberg(data: bytes) -> bytes:
    data = data.replace(b"\r\n", b"\n")
    m = _START.search(data)
    if m:
        data = data[m.end():]
    m = _END.search(data)
    if m:
        data = data[:m.start()]
    return data.strip() + b"\n"


def load_catalog(mirror: str | None = None) -> dict[int, dict]:
    CATALOG_DIR.mkdir(parents=True, exist_ok=True)
    path = CATALOG_DIR / "pg_catalog.csv"
    if not path.exists():
        urls = [CATALOG_URL] + ([f"{mirror.rstrip('/')}/cache/epub/feeds/pg_catalog.csv"] if mirror else [])
        for url in urls:
            try:
                path.write_bytes(http_get(url, timeout=300, retries=2))
                break
            except Exception as e:
                print(f"Catalogue indisponible sur {url} ({e})", file=sys.stderr)
        else:
            return {}
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                out[int(r["Text#"])] = r
            except (KeyError, ValueError):
                continue
    return out


_DATES = re.compile(r",\s*[^,]*\d[^,]*$")
_ROLE = re.compile(r"\s*\[([^\]]*)\]\s*$")


# "Melville, Herman, 1819-1891" donne "Herman Melville". Les traducteurs, illustrateurs, etc.
# ([Translator]) ne servent que s'il n'y a pas d'auteur.
def catalog_author(field: str) -> str:
    names, others = [], []
    for part in (x.strip() for x in field.split(";")):
        if not part:
            continue
        role = _ROLE.search(part)
        part = _ROLE.sub("", part)
        part = _DATES.sub("", part).strip()
        bits = [x.strip() for x in part.split(",")]
        if len(bits) >= 2 and bits[1]:
            suffix = [b for b in bits[2:] if b in ("Jr.", "Sr.")]
            part = " ".join([bits[1], bits[0]] + suffix)
        (others if role else names).append(part)
    return "; ".join(names or others)


def catalog_title(field: str) -> str:
    title = ""
    for line in (x.strip() for x in field.replace("\r", "").split("\n")):
        if line:
            title += (" " if line[0].islower() or title.endswith((":", ";", ",")) else ": ") + line if title else line
    return title


FIELDS = ["id", "title", "authors", "subjects", "bookshelves", "language", "n_words"]


def write_books_csv(meta_by_id: dict[int, dict], catalog: dict[int, dict],
                    n_words: dict[int, int] | None = None) -> int:
    n_words = n_words or {}
    rows = []
    for path in sorted(BOOKS_DIR.glob("*.txt"), key=lambda p: int(p.stem)):
        book_id = int(path.stem)
        m = meta_by_id.get(book_id, {})
        c = catalog.get(book_id, {})
        # le catalogue d'abord : beaucoup de vieux textes n'ont pas de ligne Title: dans l'en-tête
        title = catalog_title(c.get("Title", "")) or m.get("title") or f"Book {book_id}"
        authors = catalog_author(c.get("Authors", "")) or m.get("authors", "")
        n = n_words.get(book_id) or count_words(path.read_bytes())
        rows.append({"id": book_id, "title": title, "authors": authors,
                     "subjects": c.get("Subjects", "").strip(), "bookshelves": c.get("Bookshelves", "").strip(),
                     "language": m.get("language", "en"), "n_words": n})
    with open(BOOKS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def repair_metadata(mirror: str | None) -> None:
    meta = load_meta_cache(CATALOG_DIR / "header_meta.csv")
    catalog = load_catalog(mirror)
    if not catalog:
        sys.exit("Catalogue introuvable : impossible de compléter les métadonnées.")
    counts = {}
    if BOOKS_CSV.exists():
        with open(BOOKS_CSV, newline="", encoding="utf-8") as f:
            counts = {int(r["id"]): int(r["n_words"]) for r in csv.DictReader(f) if r.get("n_words")}
    n = write_books_csv(meta, catalog, counts)
    with open(BOOKS_CSV, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    missing = sum(r["title"].startswith("Book ") for r in rows)
    print(f"{n} livres dans {BOOKS_CSV}, {missing} sans titre ; exemples :")
    for r in rows[:: max(1, len(rows) // 6)][:6]:
        print(f"  {r['id']:>6}  {r['title'][:50]:50}  {r['authors'][:30]}")


def load_meta_cache(path) -> dict[int, dict]:
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {int(r["id"]): r for r in csv.DictReader(f)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--target", type=int, default=1700, help="nombre de livres à retenir (>= 1664)")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--delay", type=float, default=2.0, help="pause (s) entre deux requêtes")
    ap.add_argument("--workers", type=int, default=2, help="téléchargements simultanés")
    ap.add_argument("--source", choices=["auto", "harvest", "mirror"], default="auto",
                    help="auto : interface harvest si accessible, sinon miroir")
    ap.add_argument("--mirror", default=None, help="miroir à utiliser (sinon le premier qui répond)")
    ap.add_argument("--max-id", type=int, default=80_000, help="dernier numéro parcouru (mode miroir)")
    ap.add_argument("--metadata-only", action="store_true",
                    help="réécrit seulement books.csv (titres et auteurs du catalogue)")
    args = ap.parse_args(argv)
    if args.metadata_only:
        cached = (CATALOG_DIR / "pg_catalog.csv").exists()
        repair_metadata(None if cached else (args.mirror or probe_mirror(MIRRORS)))
        return

    BOOKS_DIR.mkdir(parents=True, exist_ok=True)
    CATALOG_DIR.mkdir(parents=True, exist_ok=True)
    rejected_path = CATALOG_DIR / "rejected.txt"
    meta_path = CATALOG_DIR / "header_meta.csv"
    rejected = {int(x) for x in rejected_path.read_text().split()} if rejected_path.exists() else set()
    meta_by_id = load_meta_cache(meta_path)
    # on reprend là où le dernier lancement s'est arrêté
    kept = {int(p.stem) for p in BOOKS_DIR.glob("*.txt")}
    print(f"{len(kept)} livres déjà retenus, {len(rejected)} rejetés ; objectif {args.target}")

    def work(item):
        book_id, url = item
        try:
            if url is None:
                text, why = fetch_mirror(book_id, mirror)
                if text is None:
                    return book_id, why, None, 0
            else:
                text = unzip_text(http_get(url), latin1=url.endswith("-8.zip"))
        except Exception as e:
            return book_id, f"échec du téléchargement ({e})", None, 0
        finally:
            time.sleep(args.delay)
        meta = parse_header(text)
        lang = meta.get("Language", "English")
        if "english" not in lang.lower():
            return book_id, f"langue {lang}", None, 0
        body = strip_gutenberg(text)
        n = count_words(body)
        if n < MIN_WORDS_PER_BOOK:
            return book_id, f"trop court ({n} mots)", None, n
        (BOOKS_DIR / f"{book_id}.txt").write_bytes(body)
        return book_id, None, {"id": book_id, "title": meta.get("Title", ""),
                               "authors": meta.get("Author", ""), "language": "en"}, n

    t0 = time.time()
    meta_file = open(meta_path, "a", newline="", encoding="utf-8")
    meta_writer = csv.DictWriter(meta_file, fieldnames=["id", "title", "authors", "language"])
    if meta_path.stat().st_size == 0:
        meta_writer.writeheader()
    rej_file = open(rejected_path, "a")
    mirror = None
    use_harvest = args.source == "harvest" or (args.source == "auto" and harvest_available(args.lang))
    if not use_harvest:
        mirror = args.mirror or probe_mirror(MIRRORS)
        if mirror is None:
            sys.exit("Aucun miroir Gutenberg accessible depuis cette machine (voir MIRRORS).")
        print(f"Miroir utilisé : {mirror}")
    try:
        catalog = {}
        if use_harvest:
            source = harvest(args.lang, args.delay)
        else:
            catalog = load_catalog(mirror)
            if catalog:
                ids = sorted(i for i, r in catalog.items() if r.get("Type") == "Text"
                             and [x.strip() for x in r.get("Language", "").split(";")] == [args.lang])
                print(f"Catalogue : {len(ids)} textes en « {args.lang} »")
            else:
                ids = range(1, args.max_id + 1)
            source = ((i, None) for i in ids)
        todo = ((i, u) for i, u in source if i not in kept and i not in rejected)
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            while len(kept) < args.target:
                batch = [x for _, x in zip(range(args.workers * 4), todo)]
                if not batch:
                    break
                for book_id, reason, meta, n in pool.map(work, batch):
                    if reason is None:
                        kept.add(book_id)
                        meta_by_id[book_id] = meta
                        meta_writer.writerow(meta)
                        meta_file.flush()
                        print(f"[{len(kept):5d}/{args.target}] {book_id:6d} {n:8d} mots  {meta['title'][:60]}")
                    else:
                        # les échecs réseau ne vont pas dans rejected.txt, le livre sera retenté au prochain lancement
                        if not reason.startswith("échec"):
                            rej_file.write(f"{book_id}\n")
                            rej_file.flush()
                        print(f"          {book_id:6d} rejeté : {reason}", file=sys.stderr)
    finally:
        meta_file.close()
        rej_file.close()

    n = write_books_csv(meta_by_id, catalog or load_catalog(mirror))
    print(f"{n} livres dans {BOOKS_CSV} ({time.time() - t0:.0f} s)")
    if n < args.target:
        print("ATTENTION : objectif non atteint, relancez la commande (elle reprend où elle s'est arrêtée).")
        sys.exit(1)


if __name__ == "__main__":
    main()
