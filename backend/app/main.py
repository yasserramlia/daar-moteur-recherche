"""API REST du moteur de recherche de bibliothèque (FastAPI).

Documentation interactive : /api/docs. Tris disponibles (paramètre sort) : relevance,
occurrences, pagerank, closeness, betweenness.

```
GET  /api/search?q=whale&sort=relevance            recherche par mot-clef
GET  /api/regex?q=s(a|g|r)+on&scope=index          recherche avancée (scope=index|content, match=word|substring)
GET  /api/books/{id}                               fiche d'un livre et ses centralités
GET  /api/books/{id}/text?offset=0&limit=400       lecture paginée du texte
GET  /api/books/{id}/excerpts?q=whale&kind=word    passages contenant la requête (kind=word|regex)
GET  /api/books/{id}/neighbors                     livres similaires (graphe de Jaccard)
GET  /api/books/{id}/graph                         sous-graphe autour du livre
POST /api/books/{id}/click                         enregistre un clic (alimente la suggestion)
GET  /api/books/top?by=pagerank                    livres les plus centraux
GET  /api/books/popular                            livres les plus cliqués
GET  /api/stats                                    statistiques de l'index et du graphe
GET  /api/health                                   état du serveur
```
"""
from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager
from typing import Literal

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.config import DB_PATH, tokenize
from app.engine import Library, NotReady, RegexError
from app.regex_search import compile_regex
from app.store import Store

Sort = Literal["relevance", "occurrences", "pagerank", "closeness", "betweenness"]
Centrality = Literal["pagerank", "closeness", "betweenness", "degree"]

# rempli au démarrage. Tant que l'index n'est pas construit, les routes répondent 503
# et /api/health dit pourquoi.
STATE: dict = {}


def load_library() -> None:
    store = Store(DB_PATH)
    STATE["store"] = store
    try:
        STATE["lib"] = Library(store=store)
        STATE.pop("error", None)
    except NotReady as e:
        STATE["error"] = str(e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_library()
    yield


app = FastAPI(title="DAAR — moteur de recherche de bibliothèque", version="1.0", description=__doc__,
              docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


def lib() -> Library:
    if "lib" not in STATE:
        raise HTTPException(503, STATE.get("error", "index en cours de chargement"))
    return STATE["lib"]


def row_of(book_id: int) -> int:
    r = lib().row_of.get(book_id)
    if r is None:
        raise HTTPException(404, f"livre {book_id} absent de la bibliothèque")
    return r


def respond(kind: str, query: str, hits, sort: str, limit: int, offset: int, t0: float) -> dict:
    L = lib()
    try:
        order, sc = L.rank(hits, sort)
    except ValueError as e:
        raise HTTPException(422, str(e))
    page = order[offset:offset + limit]
    results = []
    for i in page:
        r = int(hits.rows[i])
        results.append({**L.card(r), "occurrences": int(hits.occ[i]),
                        "freq": round(float(sc["freq"][i]), 3),
                        "score": float(sc[sort][i]),
                        "closeness": float(L.cent["closeness"][r]),
                        "betweenness": float(L.cent["betweenness"][r])})
    # la suggestion part des 3 premiers résultats du tri choisi
    seeds = [int(hits.rows[i]) for i in order[:3]]
    t_search = (time.perf_counter() - t0) * 1000
    suggestions = L.suggest(seeds) if seeds else []
    took = (time.perf_counter() - t0) * 1000
    L.store.log_search(kind, query, len(hits.rows), took)
    return {"query": query, "kind": kind, "sort": sort, "total": int(len(hits.rows)),
            "offset": offset, "limit": limit, "results": results, "suggestions": suggestions,
            "info": hits.info, "took_ms": round(took, 2), "search_ms": round(t_search, 2)}


@app.get("/api/search", summary="Recherche par mot-clef (table d'indexage)")
def search(q: str = Query(..., min_length=1, max_length=200),
           sort: Sort = "relevance",
           limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0)):
    t0 = time.perf_counter()
    try:
        hits = lib().search(q)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return respond("search", q, hits, sort, limit, offset, t0)


@app.get("/api/regex", summary="Recherche avancée par expression régulière")
def regex(q: str = Query(..., min_length=1, max_length=200),
          scope: Literal["index", "content"] = "index",
          match: Literal["word", "substring"] = "word",
          sort: Sort = "relevance",
          limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0),
          budget: float = Query(20.0, ge=1, le=60, description="temps max (s) en plein texte")):
    t0 = time.perf_counter()
    try:
        hits = lib().regex(q, scope=scope, match=match, budget_s=budget)
    except RegexError as e:
        raise HTTPException(422, f"expression régulière invalide : {e}")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return respond(f"regex-{scope}", q, hits, sort, limit, offset, t0)


# /top et /popular avant /{book_id}, sinon FastAPI prend "top" pour un identifiant
@app.get("/api/books/top", summary="Livres les plus centraux")
def top(by: Centrality = "pagerank", limit: int = Query(12, ge=1, le=100)):
    L = lib()
    rows = np.argsort(-L.cent[by], kind="stable")[:limit]
    return [{**L.card(int(r)), "value": float(L.cent[by][r])} for r in rows]


@app.get("/api/books/popular", summary="Livres les plus cliqués")
def popular(limit: int = Query(12, ge=1, le=100)):
    L = lib()
    out = []
    for book_id, n in L.store.top_clicked(limit):
        r = L.row_of.get(book_id)
        if r is not None:
            out.append({**L.card(r), "clicks": n})
    return out


@app.get("/api/books/{book_id}", summary="Fiche d'un livre")
def book(book_id: int):
    return lib().detail(row_of(book_id))


@app.post("/api/books/{book_id}/click", summary="Enregistre l'ouverture d'un livre")
def click(book_id: int):
    row_of(book_id)
    return {"id": book_id, "clicks": lib().store.add_click(book_id)}


@app.get("/api/books/{book_id}/neighbors", summary="Livres similaires (voisins de Jaccard)")
def neighbors(book_id: int, limit: int = Query(12, ge=1, le=100)):
    L = lib()
    r = row_of(book_id)
    nb = L.neighbors(r)
    nb = nb[np.argsort(np.asarray(L.D[r])[nb])][:limit]
    return [{**L.card(int(v)), "distance": round(float(L.D[r, v]), 4)} for v in nb]


@app.get("/api/books/{book_id}/graph", summary="Sous-graphe de Jaccard autour du livre")
def graph(book_id: int, limit: int = Query(24, ge=1, le=60)):
    return lib().ego_graph(row_of(book_id), limit)


def _lines(book_id: int) -> list[str]:
    path = lib().paths[row_of(book_id)]
    return path.read_text(encoding="utf-8", errors="replace").split("\n")


@app.get("/api/books/{book_id}/text", summary="Texte du livre, par pages de lignes")
def text(book_id: int, offset: int = Query(0, ge=0), limit: int = Query(400, ge=1, le=2000)):
    lines = _lines(book_id)
    return {"id": book_id, "total_lines": len(lines), "offset": offset,
            "lines": lines[offset:offset + limit]}


@app.get("/api/books/{book_id}/excerpts", summary="Passages contenant le mot-clef ou la RegEx")
def excerpts(book_id: int, q: str = Query(..., min_length=1, max_length=200),
             kind: Literal["word", "regex"] = "word", limit: int = Query(20, ge=1, le=100)):
    lines = _lines(book_id)
    if kind == "word":
        words = set(tokenize(q.encode("utf-8", "ignore")))
        hit = lambda s: bool(words & set(tokenize(s.encode("utf-8", "ignore"))))
    else:
        try:
            rx = compile_regex(q, anchored=False)
        except RegexError as e:
            raise HTTPException(422, f"expression régulière invalide : {e}")
        hit = lambda s: rx.dfa.search(s.lower().encode("utf-8", "ignore"))
    out, total = [], 0
    for i, line in enumerate(lines):
        if line.strip() and hit(line):
            total += 1
            if len(out) < limit:
                out.append({"line": i, "before": lines[i - 1] if i else "", "text": line,
                            "after": lines[i + 1] if i + 1 < len(lines) else ""})
    return {"id": book_id, "total": total, "excerpts": out}


@app.get("/api/stats", summary="Statistiques de l'index et du graphe")
def stats():
    L = lib()
    return {**L.stats(), "popular_queries": L.store.popular_queries(10)}


@app.get("/api/health")
def health():
    return {"status": "ok" if "lib" in STATE else "no-index", "detail": STATE.get("error")}
