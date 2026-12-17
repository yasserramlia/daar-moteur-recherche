"""Index inversé (CSR) et vocabulaire trié, construits à partir de data/books."""
from __future__ import annotations

import argparse
import csv
import json
import time
from collections import Counter
from multiprocessing import Pool

import numpy as np
import scipy.sparse as sp

from app.config import ARTIFACTS_DIR, BOOKS_CSV, BOOKS_DIR, tokenize
from app.regex_search import lcp_array


def index_one(book_id: int) -> tuple[int, Counter]:
    data = (BOOKS_DIR / f"{book_id}.txt").read_bytes()
    return book_id, Counter(tokenize(data))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--workers", type=int, default=None)
    args = ap.parse_args(argv)

    with open(BOOKS_CSV, newline="", encoding="utf-8") as f:
        book_ids = [int(r["id"]) for r in csv.DictReader(f)]
    print(f"Indexage de {len(book_ids)} livres ...")
    t0 = time.time()
    with Pool(args.workers) as pool:
        tables = dict(pool.imap_unordered(index_one, book_ids, chunksize=8))
    t_tok = time.time() - t0

    vocab = sorted(set().union(*(c.keys() for c in tables.values())))
    term_id = {w: i for i, w in enumerate(vocab)}
    rows, cols, vals = [], [], []
    for r, book_id in enumerate(book_ids):
        c = tables[book_id]
        rows.append(np.full(len(c), r, dtype=np.int32))
        cols.append(np.fromiter((term_id[w] for w in c), dtype=np.int32, count=len(c)))
        vals.append(np.fromiter(c.values(), dtype=np.int32, count=len(c)))
    rows, cols, vals = np.concatenate(rows), np.concatenate(cols), np.concatenate(vals)
    X = sp.csr_matrix((vals, (rows, cols)), shape=(len(book_ids), len(vocab)), dtype=np.int32)
    X.sort_indices()
    # XT est l'index inversé : les livres du mot t sont entre indptr[t] et indptr[t+1]
    XT = X.T.tocsr()
    XT.sort_indices()

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS_DIR / "vocab.txt").write_bytes(b"\n".join(vocab) + b"\n")
    # précalculé une fois pour le parcours en trie des RegEx
    np.save(ARTIFACTS_DIR / "vocab_lcp.npy", np.asarray(lcp_array(vocab), dtype=np.uint16))
    np.save(ARTIFACTS_DIR / "book_ids.npy", np.asarray(book_ids, dtype=np.int32))
    np.save(ARTIFACTS_DIR / "book_tokens.npy", np.asarray(X.sum(axis=1)).ravel().astype(np.int64))
    np.save(ARTIFACTS_DIR / "post_indptr.npy", XT.indptr.astype(np.int64))
    np.save(ARTIFACTS_DIR / "post_books.npy", XT.indices.astype(np.int32))
    np.save(ARTIFACTS_DIR / "post_counts.npy", XT.data.astype(np.int32))
    sp.save_npz(ARTIFACTS_DIR / "X_counts.npz", X)

    df = np.diff(XT.indptr)
    idf = np.log(len(book_ids) / np.maximum(df, 1))
    keywords = {}
    for r, book_id in enumerate(book_ids):
        lo, hi = X.indptr[r], X.indptr[r + 1]
        cols, cnt = X.indices[lo:hi], X.data[lo:hi]
        # mots-clefs de la fiche : les 15 meilleurs tf-idf, sans les mots qu'on ne trouve que dans ce livre
        score = cnt * idf[cols] * (df[cols] >= 2)
        top = cols[np.argsort(-score)[:15]]
        keywords[str(book_id)] = [vocab[t].decode() for t in top]
    (ARTIFACTS_DIR / "keywords.json").write_text(json.dumps(keywords))

    stats = {"n_books": len(book_ids), "n_terms": len(vocab), "n_postings": int(X.nnz),
             "n_tokens": int(X.sum()), "tokenize_seconds": round(t_tok, 2),
             "total_seconds": round(time.time() - t0, 2)}
    (ARTIFACTS_DIR / "index_stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
