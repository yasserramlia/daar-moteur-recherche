from __future__ import annotations

import csv
import json
import time
from bisect import bisect_left
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.config import (ARTIFACTS_DIR, BOOKS_CSV, BOOKS_DIR, MIN_WORD_LEN, cover_url,
                        gutenberg_url, tokenize)
from app.regex_search import RegexError, compile_regex, lcp_array, match_vocabulary, scan_books
from app.store import Store

SORTS = ("relevance", "occurrences", "pagerank", "closeness", "betweenness")
CENTRALITIES = ("pagerank", "closeness", "betweenness", "degree")


class NotReady(RuntimeError):
    pass


@dataclass
class Hits:
    rows: np.ndarray
    occ: np.ndarray
    info: dict


class Library:
    def __init__(self, artifacts: Path = ARTIFACTS_DIR, store: Store | None = None):
        if not (artifacts / "graph_meta.json").exists():
            raise NotReady(f"artefacts absents dans {artifacts} : lancez `python -m pipeline.build`")
        t0 = time.time()
        a = artifacts
        # les gros tableaux sont ouverts en mmap : rien n'est copié et les deux workers
        # uvicorn partagent les mêmes pages en mémoire
        load = lambda name: np.load(a / name, mmap_mode="r")
        self.book_ids = np.load(a / "book_ids.npy")
        self.row_of = {int(b): r for r, b in enumerate(self.book_ids)}
        self.n = len(self.book_ids)
        self.tokens = np.load(a / "book_tokens.npy")
        self.vocab: list[bytes] = (a / "vocab.txt").read_bytes().split(b"\n")[:-1]
        lcp_path = a / "vocab_lcp.npy"
        self.lcp: list[int] = (np.load(lcp_path).tolist() if lcp_path.exists() else lcp_array(self.vocab))
        self.indptr = load("post_indptr.npy")
        self.p_books = load("post_books.npy")
        self.p_counts = load("post_counts.npy")
        self._p_term = None
        self.g_indptr = np.load(a / "graph_indptr.npy")
        self.g_indices = np.load(a / "graph_indices.npy")
        self.meta = json.loads((a / "graph_meta.json").read_text())
        self.index_stats = json.loads((a / "index_stats.json").read_text())
        self.D = load(f"distances_{self.meta['graph_weighting']}.npy")
        c = np.load(a / "centrality.npz")
        self.cent = {k: np.asarray(c[k], dtype=np.float64) for k in CENTRALITIES}
        self.cent_rank = {k: np.empty(self.n, dtype=np.int64) for k in CENTRALITIES}
        for k, v in self.cent.items():
            self.cent_rank[k][np.argsort(-v, kind="stable")] = np.arange(1, self.n + 1)
        # PageRank ramené entre 0 et 1 pour le bonus de pertinence
        self.pr_norm = self.cent["pagerank"] / max(self.cent["pagerank"].max(), 1e-300)
        kw_path = a / "keywords.json"
        self.keywords = json.loads(kw_path.read_text()) if kw_path.exists() else {}
        self.books = self._load_books()
        self.paths = [BOOKS_DIR / f"{b}.txt" for b in self.book_ids]
        self.store = store
        self.load_seconds = time.time() - t0

    def _load_books(self) -> list[dict]:
        meta = {}
        with open(BOOKS_CSV, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                meta[int(r["id"])] = r
        out = []
        for b in self.book_ids:
            r = meta.get(int(b), {})
            out.append({"id": int(b), "title": r.get("title") or f"Book {b}",
                        "authors": r.get("authors", ""), "subjects": r.get("subjects", ""),
                        "n_words": int(r.get("n_words") or 0)})
        return out

    def term_id(self, word: bytes) -> int | None:
        i = bisect_left(self.vocab, word)
        return i if i < len(self.vocab) and self.vocab[i] == word else None

    def postings(self, t: int) -> tuple[np.ndarray, np.ndarray]:
        lo, hi = self.indptr[t], self.indptr[t + 1]
        return np.asarray(self.p_books[lo:hi]), np.asarray(self.p_counts[lo:hi])

    # terme de chaque posting, calculé à la première RegEx qui ramène beaucoup de mots
    @property
    def p_term(self) -> np.ndarray:
        if self._p_term is None:
            self._p_term = np.repeat(np.arange(len(self.vocab), dtype=np.int32),
                                     np.diff(np.asarray(self.indptr)))
        return self._p_term

    def occurrences_for_terms(self, terms: list[int]) -> np.ndarray:
        occ = np.zeros(self.n, dtype=np.int64)
        # au-delà de 2000 mots, un seul passage masqué sur tous les postings coûte moins cher que la boucle
        if len(terms) < 2000:
            for t in terms:
                b, c = self.postings(t)
                np.add.at(occ, b, c)
        else:
            mask = np.zeros(len(self.vocab), dtype=bool)
            mask[terms] = True
            sel = mask[self.p_term]
            occ += np.bincount(np.asarray(self.p_books)[sel], weights=np.asarray(self.p_counts)[sel],
                               minlength=self.n).astype(np.int64)
        return occ

    def search(self, query: str) -> Hits:
        words = list(dict.fromkeys(tokenize(query.encode("utf-8", "ignore"))))
        if not words:
            raise ValueError(f"saisissez au moins un mot de {MIN_WORD_LEN} lettres ou plus (A-Z)")
        rows, occ, found = None, None, []
        for w in words:
            t = self.term_id(w)
            if t is None:
                return Hits(np.zeros(0, np.int64), np.zeros(0, np.int64),
                            {"words": [x.decode() for x in words], "missing": w.decode()})
            b, c = self.postings(t)
            found.append({"word": w.decode(), "df": int(len(b))})
            if rows is None:
                rows, occ = b.astype(np.int64), c.astype(np.int64)
            else:
                # plusieurs mots : on ne garde que les livres qui les contiennent tous
                common, i1, i2 = np.intersect1d(rows, b, assume_unique=True, return_indices=True)
                rows, occ = common, occ[i1] + c[i2]
        return Hits(rows, occ, {"words": found})

    def regex(self, pattern: str, scope: str = "index", match: str = "word",
              budget_s: float = 20.0) -> Hits:
        if scope == "index":
            substring = match == "substring"
            rx = compile_regex(pattern, anchored=not substring)
            t0 = time.perf_counter()
            terms = match_vocabulary(rx, self.vocab, substring=substring, lcp=self.lcp)
            t_vocab = (time.perf_counter() - t0) * 1000
            occ = self.occurrences_for_terms(terms)
            rows = np.flatnonzero(occ)
            df = np.diff(np.asarray(self.indptr))[terms] if terms else np.zeros(0)
            top = [self.vocab[terms[i]].decode() for i in np.argsort(-df)[:40]]
            return Hits(rows, occ[rows], {"scope": "index", "match": match, "n_terms": len(terms),
                                          "terms": top, "dfa_states": rx.n_states,
                                          "vocab_ms": round(t_vocab, 2)})
        if scope == "content":
            rx = compile_regex(pattern, anchored=False)
            counts, scanned, partial = scan_books(rx, self.paths, budget_s)
            rows = np.array(sorted(counts), dtype=np.int64)
            occ = np.array([counts[r] for r in rows], dtype=np.int64)
            return Hits(rows, occ, {"scope": "content", "books_scanned": scanned, "partial": partial,
                                    "prefilter": rx.required.decode("utf-8", "ignore"),
                                    "dfa_states": rx.n_states, "kmp": rx.literal is not None})
        raise ValueError("scope doit valoir 'index' ou 'content'")

    def scores(self, hits: Hits) -> dict[str, np.ndarray]:
        r = hits.rows
        # fréquence pour 10 000 mots pour ne pas favoriser les livres longs.
        # Le bonus PageRank peut au plus doubler le score.
        freq = hits.occ / np.maximum(self.tokens[r], 1) * 10_000
        return {
            "occurrences": hits.occ.astype(np.float64),
            "relevance": freq * (1.0 + self.pr_norm[r]),
            "pagerank": self.cent["pagerank"][r],
            "closeness": self.cent["closeness"][r],
            "betweenness": self.cent["betweenness"][r],
            "freq": freq,
        }

    def rank(self, hits: Hits, sort: str) -> tuple[np.ndarray, dict[str, np.ndarray]]:
        if sort not in SORTS:
            raise ValueError(f"tri inconnu : {sort} (valeurs : {', '.join(SORTS)})")
        sc = self.scores(hits)
        # lexsort trie d'abord sur la dernière clé : le tri demandé, puis pertinence et PageRank en cas d'égalité
        order = np.lexsort((-self.cent["pagerank"][hits.rows], -sc["relevance"], -sc[sort]))
        return order, sc

    def neighbors(self, row: int) -> np.ndarray:
        return np.asarray(self.g_indices[self.g_indptr[row]:self.g_indptr[row + 1]])

    def suggest(self, seeds: list[int], exclude: set[int] | None = None, limit: int = 8) -> list[dict]:
        exclude = set(exclude or ()) | set(seeds)
        cand: dict[int, tuple[float, int]] = {}
        for s in seeds:
            nb = self.neighbors(s)
            # livre isolé dans le graphe : on prend quand même ses 5 plus proches
            if len(nb) == 0:
                d = np.asarray(self.D[s])
                nb = np.argsort(d)[1:6]
            for v in nb:
                v = int(v)
                if v in exclude:
                    continue
                d = float(self.D[s, v])
                if v not in cand or d < cand[v][0]:
                    cand[v] = (d, s)
        if not cand:
            return []
        clicks = self.store.clicks_for([self.books[v]["id"] for v in cand]) if self.store else {}
        # les livres déjà consultés passent devant, à égalité c'est la distance qui décide
        ordered = sorted(cand, key=lambda v: (-clicks.get(self.books[v]["id"], 0), cand[v][0]))
        out = []
        for v in ordered[:limit]:
            d, s = cand[v]
            out.append({**self.card(v), "distance": round(d, 4), "clicks": clicks.get(self.books[v]["id"], 0),
                        "because_of": {"id": self.books[s]["id"], "title": self.books[s]["title"]}})
        return out

    def card(self, row: int) -> dict:
        b = self.books[row]
        return {"id": b["id"], "title": b["title"], "authors": b["authors"], "cover": cover_url(b["id"]),
                "n_words": b["n_words"],
                "pagerank": float(self.cent["pagerank"][row]),
                "pagerank_rank": int(self.cent_rank["pagerank"][row]),
                "degree": int(self.cent["degree"][row])}

    def detail(self, row: int) -> dict:
        b = self.books[row]
        clicks = self.store.clicks_for([b["id"]]).get(b["id"], 0) if self.store else 0
        return {**self.card(row), "subjects": [s.strip() for s in b["subjects"].split(";") if s.strip()],
                "gutenberg_url": gutenberg_url(b["id"]), "n_tokens": int(self.tokens[row]),
                "keywords": self.keywords.get(str(b["id"]), []), "clicks": clicks,
                "centrality": {k: {"value": float(self.cent[k][row]), "rank": int(self.cent_rank[k][row])}
                               for k in CENTRALITIES},
                "n_books": self.n}

    def ego_graph(self, row: int, limit: int = 24) -> dict:
        nb = self.neighbors(row)
        nb = nb[np.argsort(np.asarray(self.D[row])[nb])][:limit] if len(nb) else nb
        nodes = [row] + [int(v) for v in nb]
        pos = set(nodes)
        edges = []
        for u in nodes:
            for v in self.neighbors(u):
                v = int(v)
                if v in pos and u < v:
                    edges.append({"source": self.books[u]["id"], "target": self.books[v]["id"],
                                  "distance": round(float(self.D[u, v]), 4)})
        return {"center": self.books[row]["id"],
                "nodes": [{**self.card(v), "distance": round(float(self.D[row, v]), 4)} for v in nodes],
                "edges": edges, "degree": int(len(self.neighbors(row)))}

    def stats(self) -> dict:
        return {**self.index_stats, "n_edges": self.meta["n_edges"], "theta": self.meta["theta"],
                "avg_degree": self.meta["avg_degree"], "weighting": self.meta["graph_weighting"],
                "n_components": self.meta["n_components"], "largest_component": self.meta["largest_component"],
                "isolated": self.meta["isolated"], "timings": self.meta["timings"],
                "knn": self.meta.get("knn", 0), "course_graph": self.meta.get("course_graph"),
                "load_seconds": round(self.load_seconds, 3)}


__all__ = ["Library", "Hits", "NotReady", "RegexError", "SORTS"]
