"""Mesures du rapport.

Exemple : python -m bench.benchmark queries trie --repeat 20"""
from __future__ import annotations

import argparse
import csv
import random
import statistics as st
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import scipy.sparse as sp

from app.config import ARTIFACTS_DIR
from app.engine import Library
from app.regex_search import compile_regex, match_vocabulary, scan_books
from pipeline.centrality import brandes, pagerank
from pipeline.jaccard import geometric_graph, jaccard_matrix, threshold_for_degree, weight_matrix

OUT = Path(__file__).parent / "results"
GREEN, BRASS, RED, GREY = "#2f5341", "#b08d3c", "#8c3b34", "#8a948e"
plt.rcParams.update({"figure.dpi": 150, "axes.spines.top": False, "axes.spines.right": False,
                     "font.size": 9})


def timeit(fn, repeat: int) -> list[float]:
    out = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        out.append((time.perf_counter() - t0) * 1000)
    return out


def write_csv(name: str, header: list[str], rows: list[list]):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / f"{name}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def bars(name: str, labels, means, stds, ylabel: str, title: str, log=False, colors=None):
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    ax.bar(range(len(labels)), means, yerr=stds, capsize=3, color=colors or GREEN)
    ax.set_xticks(range(len(labels)), labels, rotation=20, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    if log:
        ax.set_yscale("log")
    fig.tight_layout()
    fig.savefig(OUT / f"{name}.png")
    plt.close(fig)


def words_by_df(lib: Library, rng: random.Random, lo: float, hi: float, k: int) -> list[str]:
    df = np.diff(np.asarray(lib.indptr))
    cand = np.flatnonzero((df >= lo * lib.n) & (df <= hi * lib.n))
    return [lib.vocab[t].decode() for t in rng.sample(list(cand), min(k, len(cand)))]


def exp_queries(lib: Library, repeat: int):
    rng = random.Random(0)
    freq = words_by_df(lib, rng, 0.5, 1.0, repeat)
    rare = words_by_df(lib, rng, 0.0, 0.01, repeat)
    cases = [
        ("mot fréquent", lambda i: lib.search(freq[i % len(freq)])),
        ("mot rare", lambda i: lib.search(rare[i % len(rare)])),
        ("deux mots", lambda i: lib.search(f"{freq[i % len(freq)]} {rare[i % len(rare)]}")),
        ("RegEx index\nmot entier", lambda i: lib.regex(f"{rare[i % len(rare)][:3]}.*", "index")),
        ("RegEx index\nsous-chaîne", lambda i: lib.regex(f"{rare[i % len(rare)][:4]}", "index", "substring")),
        ("RegEx index\nlarge (.*e)", lambda i: lib.regex(".*e", "index")),
        ("RegEx\nplein texte", lambda i: lib.regex(rare[i % len(rare)], "content", budget_s=120)),
    ]
    rows, means, stds = [], [], []
    for label, fn in cases:
        n = repeat if "plein" not in label else max(3, repeat // 10)
        compile_regex.cache_clear()
        ts = []
        for i in range(n):
            t0 = time.perf_counter()
            h = fn(i)
            lib.rank(h, "relevance")
            ts.append((time.perf_counter() - t0) * 1000)
        rows.append([label.replace("\n", " "), n, st.mean(ts), st.pstdev(ts), min(ts), max(ts)])
        means.append(st.mean(ts))
        stds.append(st.pstdev(ts))
        print(f"  {label.replace(chr(10), ' '):28s} {st.mean(ts):9.2f} ms ± {st.pstdev(ts):.2f}")
    write_csv("queries", ["requete", "n", "moyenne_ms", "ecart_type_ms", "min_ms", "max_ms"], rows)
    bars("queries", [c[0] for c in cases], means, stds, "temps (ms, échelle log)",
         f"Latence par type de requête ({lib.n} livres)", log=True,
         colors=[GREEN] * 3 + [BRASS] * 3 + [RED])


def exp_trie(lib: Library, repeat: int):
    patterns = ["s(a|g|r)+on", "colou?r", "wh(a|i)te.*", "(a|e)(b|c)+", ".*tion", "qu.*", "x.*z", ".*"]
    rows, labels, a_m, a_s, b_m, b_s = [], [], [], [], [], []
    for p in patterns:
        rx = compile_regex(p, anchored=True)
        t_trie = timeit(lambda: match_vocabulary(rx, lib.vocab, lcp=lib.lcp, strategy="trie"), max(3, repeat // 3))
        t_naive = timeit(lambda: match_vocabulary(rx, lib.vocab, strategy="naive"), 3)
        t_auto = timeit(lambda: match_vocabulary(rx, lib.vocab, lcp=lib.lcp), max(3, repeat // 3))
        n_match = len(match_vocabulary(rx, lib.vocab, lcp=lib.lcp))
        rows.append([p, n_match, st.mean(t_trie), st.pstdev(t_trie), st.mean(t_naive), st.pstdev(t_naive),
                     st.mean(t_auto)])
        labels.append(p)
        a_m.append(st.mean(t_trie)); a_s.append(st.pstdev(t_trie))
        b_m.append(st.mean(t_naive)); b_s.append(st.pstdev(t_naive))
        print(f"  {p:14s} {n_match:7d} mots  trie {st.mean(t_trie):8.2f} ms   naïf {st.mean(t_naive):8.2f} ms"
              f"   auto {st.mean(t_auto):8.2f} ms")
    write_csv("trie", ["motif", "mots_reconnus", "trie_ms", "trie_sd", "naif_ms", "naif_sd", "auto_ms"], rows)
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    x = np.arange(len(labels))
    ax.bar(x - 0.2, b_m, 0.4, yerr=b_s, capsize=2, color=GREY, label="test de chaque mot")
    ax.bar(x + 0.2, a_m, 0.4, yerr=a_s, capsize=2, color=GREEN, label="AFD x trie, élagage")
    ax.set_xticks(x, labels, rotation=20, ha="right")
    ax.set_yscale("log")
    ax.set_ylabel("temps (ms, échelle log)")
    ax.set_title(f"RegEx sur le vocabulaire ({len(lib.vocab):,} mots)".replace(",", " "))
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "trie.png")
    plt.close(fig)


def exp_prefilter(lib: Library, repeat: int):
    rng = random.Random(1)
    rare = words_by_df(lib, rng, 0.0, 0.02, 5)
    patterns = [rare[0], f"{rare[1][:3]}(a|e|i|o|u)+", "white whale", f"{rare[2]}s?"]
    paths = lib.paths
    rows, labels, with_m, with_s, wo_m, wo_s = [], [], [], [], [], []
    for p in patterns:
        rx = compile_regex(p, anchored=False)
        no_pf = type(rx)(**{**rx.__dict__, "required": b"", "literal": None})
        t_with = timeit(lambda: scan_books(rx, paths, 600), max(2, repeat // 15))
        t_wo = timeit(lambda: scan_books(no_pf, paths, 600), 1)
        rows.append([p, rx.required.decode(), st.mean(t_with), st.pstdev(t_with), st.mean(t_wo)])
        labels.append(p)
        with_m.append(st.mean(t_with)); with_s.append(st.pstdev(t_with))
        wo_m.append(st.mean(t_wo)); wo_s.append(0)
        print(f"  {p:20s} préfiltre '{rx.required.decode()}' {st.mean(t_with):9.0f} ms   sans {st.mean(t_wo):9.0f} ms")
    write_csv("prefilter", ["motif", "prefiltre", "avec_ms", "avec_sd", "sans_ms"], rows)
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    x = np.arange(len(labels))
    ax.bar(x - 0.2, wo_m, 0.4, color=GREY, label="automate sur chaque ligne")
    ax.bar(x + 0.2, with_m, 0.4, yerr=with_s, capsize=2, color=RED, label="préfiltre littéral puis automate")
    ax.set_xticks(x, labels, rotation=15, ha="right")
    ax.set_ylabel("temps (ms)")
    ax.set_yscale("log")
    ax.set_title(f"RegEx plein texte sur {lib.n} livres")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "prefilter.png")
    plt.close(fig)


def exp_scaling(repeat: int):
    X = sp.load_npz(ARTIFACTS_DIR / "X_counts.npz").tocsr()
    N = X.shape[0]
    sizes = sorted({int(s) for s in np.linspace(max(50, N // 8), N, 6)})
    rows = []
    for n in sizes:
        idx = np.random.default_rng(n).choice(N, n, replace=False)
        W = weight_matrix(X[idx], "freq")
        tj = timeit(lambda: jaccard_matrix(W), 1 if n > 600 else 2)
        D = jaccard_matrix(W)
        adj = geometric_graph(D, threshold_for_degree(D, 20))
        tp = timeit(lambda: pagerank(adj), 5)
        tb = timeit(lambda: brandes(adj), 1)
        m = sum(len(a) for a in adj) // 2
        rows.append([n, m, st.mean(tj), st.mean(tp), st.mean(tb)])
        print(f"  n={n:5d} m={m:6d}  jaccard {st.mean(tj)/1000:7.2f} s  pagerank {st.mean(tp):7.1f} ms  brandes {st.mean(tb)/1000:7.2f} s")
    write_csv("scaling", ["n_livres", "n_aretes", "jaccard_ms", "pagerank_ms", "brandes_ms"], rows)
    r = np.array(rows, dtype=float)
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    ax.plot(r[:, 0], r[:, 2] / 1000, "o-", color=GREEN, label="distances de Jaccard (n²/2 paires)")
    ax.plot(r[:, 0], r[:, 4] / 1000, "s-", color=BRASS, label="Brandes : closeness + betweenness O(nm)")
    ax.plot(r[:, 0], r[:, 3] / 1000, "^-", color=RED, label="PageRank (itération de la puissance)")
    c = r[-1, 2] / r[-1, 0] ** 2
    ax.plot(r[:, 0], c * r[:, 0] ** 2 / 1000, ":", color=GREY, label="ajustement en n²")
    ax.set_xlabel("nombre de livres n")
    ax.set_ylabel("temps (s)")
    ax.set_title("Construction du graphe et des centralités (degré moyen 20)")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "scaling.png")
    plt.close(fig)


def exp_weighting():
    X = sp.load_npz(ARTIFACTS_DIR / "X_counts.npz").tocsr()
    L = np.asarray(X.sum(axis=1)).ravel()
    Dr = np.load(ARTIFACTS_DIR / "distances_raw.npy")
    Df = np.load(ARTIFACTS_DIR / "distances_freq.npy")
    iu = np.triu_indices(len(L), 1)
    ratio = np.minimum(L[iu[0]], L[iu[1]]) / np.maximum(L[iu[0]], L[iu[1]])
    sel = np.random.default_rng(0).choice(len(ratio), min(20000, len(ratio)), replace=False)
    cr = np.corrcoef(ratio, Dr[iu])[0, 1]
    cf = np.corrcoef(ratio, Df[iu])[0, 1]
    write_csv("weighting", ["ponderation", "correlation_distance_rapport_longueurs"], [["raw", cr], ["freq", cf]])
    print(f"  corrélation(distance, L_min/L_max) : raw {cr:.3f}   freq {cf:.3f}")
    fig, axs = plt.subplots(1, 2, figsize=(6.4, 3), sharey=True)
    for ax, D, name, col, c in [(axs[0], Dr, "occurrences brutes (cours)", RED, cr),
                                (axs[1], Df, "fréquences relatives", GREEN, cf)]:
        ax.scatter(ratio[sel], D[iu][sel], s=2, alpha=0.25, color=col, linewidths=0)
        ax.plot([0, 1], [1, 0], ":", color=GREY)
        ax.set_title(f"{name}\ncorrélation {c:.2f}")
        ax.set_xlabel("L_min / L_max")
    axs[0].set_ylabel("distance de Jaccard")
    fig.tight_layout()
    fig.savefig(OUT / "weighting.png")
    plt.close(fig)


def exp_load(url: str, lib: Library, duration: float = 8.0):
    import http.client
    from urllib.parse import quote, urlparse
    host = urlparse(url)
    rng = random.Random(2)
    words = words_by_df(lib, rng, 0.01, 0.5, 200)
    rows = []
    for clients in [1, 2, 4, 8, 16, 32]:
        lat: list[float] = []
        stop = time.time() + duration

        def worker(k):
            Conn = http.client.HTTPSConnection if host.scheme == "https" else http.client.HTTPConnection
            c = Conn(host.hostname, host.port, timeout=30)
            i = k
            while time.time() < stop:
                t0 = time.perf_counter()
                c.request("GET", f"/api/search?q={quote(words[i % len(words)])}&limit=20")
                r = c.getresponse()
                r.read()
                if r.status != 200:
                    raise RuntimeError(f"HTTP {r.status}")
                lat.append((time.perf_counter() - t0) * 1000)
                i += clients
            c.close()

        with ThreadPoolExecutor(clients) as ex:
            list(ex.map(worker, range(clients)))
        p50, p95 = np.percentile(lat, [50, 95])
        rows.append([clients, len(lat) / duration, st.mean(lat), st.pstdev(lat), p50, p95])
        print(f"  {clients:3d} clients  {len(lat)/duration:7.1f} req/s  latence moy {st.mean(lat):6.1f} ms  p95 {p95:6.1f} ms")
    write_csv("load", ["clients", "req_par_s", "latence_moy_ms", "latence_sd_ms", "p50_ms", "p95_ms"], rows)
    r = np.array(rows, dtype=float)
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    ax.plot(r[:, 0], r[:, 1], "o-", color=GREEN, label="débit (req/s)")
    ax.set_xscale("log", base=2)
    ax.set_xlabel("clients simultanés")
    ax.set_ylabel("requêtes par seconde", color=GREEN)
    ax2 = ax.twinx()
    ax2.errorbar(r[:, 0], r[:, 2], yerr=r[:, 3], fmt="s--", color=BRASS, capsize=2, label="latence moyenne")
    ax2.plot(r[:, 0], r[:, 5], ":", color=RED, label="latence p95")
    ax2.set_ylabel("latence (ms)", color=BRASS)
    ax.set_title(f"Montée en charge de /api/search ({url})")
    fig.legend(frameon=False, loc="upper left", bbox_to_anchor=(0.12, 0.88))
    fig.tight_layout()
    fig.savefig(OUT / "load.png")
    plt.close(fig)


GOLD = [("whale", "Moby-Dick"), ("ahab", "Moby-Dick"), ("sherlock", "Sherlock Holmes"),
        ("frankenstein", "Frankenstein"), ("dracula", "Dracula"), ("scrooge", "A Christmas Carol"),
        ("darcy", "Pride and Prejudice"), ("quixote", "Don Quixote"), ("hamlet", "Hamlet"),
        ("alice", "Alice's Adventures in Wonderland"), ("tarzan", "Tarzan"),
        ("nautilus", "Twenty Thousand Leagues under the Sea"), ("gulliver", "Gulliver's Travels"),
        ("crusoe", "Robinson Crusoe"), ("jekyll", "Dr. Jekyll and Mr. Hyde"),
        ("huckleberry", "Adventures of Huckleberry Finn"), ("heathcliff", "Wuthering Heights"),
        ("rochester", "Jane Eyre"), ("ivanhoe", "Ivanhoe")]
RANKINGS = ["relevance", "occurrences", "pagerank", "closeness", "betweenness"]


def exp_relevance(url: str):
    import json
    from urllib.parse import quote
    from urllib.request import urlopen
    norm = lambda t: t.lower().replace("\u2019", "'")
    rows = []
    for q, expected in GOLD:
        ranks, total = [], 0
        for sort in RANKINGS:
            with urlopen(f"{url.rstrip('/')}/api/search?q={quote(q)}&sort={sort}&limit=10", timeout=30) as r:
                data = json.load(r)
            total = data["total"]
            hit = [i + 1 for i, b in enumerate(data["results"]) if norm(expected) in norm(b["title"])]
            ranks.append(hit[0] if hit else "")
        rows.append([q, expected, total, *ranks])
        print(f"  {q:12s} {expected[:30]:30s} rangs {ranks}")
    write_csv("relevance", ["requete", "livre_attendu", "resultats", "pertinence", "occurrences",
                            "pagerank", "closeness", "betweenness"], rows)


CLASSICS = [11, 84, 1342, 2701, 1661, 98, 1260, 345, 74, 76, 120, 1184, 2600, 1400, 768, 158, 174]


def exp_corpus(lib: Library):
    from pipeline.jaccard import geometric_graph
    books = lib.books
    title = lambda r: books[r]["title"].split("\n")[0][:70]
    author = lambda r: books[r]["authors"].split(";")[0][:40]

    rows = []
    for k in ("pagerank", "closeness", "betweenness", "degree"):
        for rank, r in enumerate(np.argsort(-lib.cent[k], kind="stable")[:10], 1):
            rows.append([k, rank, books[r]["id"], title(r), author(r), float(lib.cent[k][r])])
    write_csv("corpus_top_central", ["indice", "rang", "id", "titre", "auteur", "valeur"], rows)
    for k in ("pagerank", "betweenness"):
        print(f"  top 5 {k} : " + " | ".join(r[3][:30] for r in rows if r[0] == k and r[1] <= 5))

    from scipy.stats import spearmanr
    keys = ["pagerank", "closeness", "betweenness", "degree"]
    corr = [[a] + [round(float(spearmanr(lib.cent[a], lib.cent[b]).statistic), 3) for b in keys] for a in keys]
    write_csv("corpus_centrality_spearman", ["indice"] + keys, corr)

    rows = []
    for book_id in CLASSICS:
        r = lib.row_of.get(book_id)
        if r is None:
            continue
        nb = lib.neighbors(r)
        nb = nb[np.argsort(np.asarray(lib.D[r])[nb])][:5]
        for v in nb:
            rows.append([book_id, title(r), books[int(v)]["id"], title(int(v)), author(int(v)),
                         round(float(lib.D[r, v]), 4)])
    write_csv("corpus_neighbors", ["id", "livre", "voisin_id", "voisin", "auteur", "distance"], rows)
    print(f"  voisins calculés pour {len({x[0] for x in rows})} classiques présents")

    rows = []
    for q in ("whale", "sherlock", "revolution", "garden"):
        try:
            hits = lib.search(q)
        except ValueError:
            continue
        for sort in ("relevance", "occurrences", "pagerank"):
            order, sc = lib.rank(hits, sort)
            for rank, i in enumerate(order[:5], 1):
                r = int(hits.rows[i])
                rows.append([q, sort, rank, title(r), int(hits.occ[i]), round(float(sc["freq"][i]), 2),
                             int(lib.cent_rank["pagerank"][r])])
    write_csv("corpus_ranking_examples", ["requete", "tri", "rang", "titre", "occurrences",
                                          "pour_10000_mots", "rang_pagerank"], rows)

    n = lib.n
    iu = np.triu_indices(n, 1)
    Df = np.asarray(lib.D)[iu]
    Dr = np.load(ARTIFACTS_DIR / "distances_raw.npy")[iu]
    theta = lib.meta["theta"]
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    ax.hist(Dr, bins=120, color=RED, alpha=0.55, label="occurrences brutes (cours)")
    ax.hist(Df, bins=120, color=GREEN, alpha=0.65, label="fréquences relatives")
    ax.axvline(theta, color=BRASS, lw=1.5, ls="--", label=f"seuil θ = {theta:.3f}")
    ax.set_xlabel("distance de Jaccard")
    ax.set_ylabel("nombre de paires")
    ax.set_title(f"Distribution des {len(Df):,} distances entre livres".replace(",", " "))
    ax.legend(frameon=False)
    fig.tight_layout(); fig.savefig(OUT / "corpus_distances.png"); plt.close(fig)

    course = geometric_graph(np.asarray(lib.D), theta)
    deg_course = np.array([len(a) for a in course])
    deg_final = lib.cent["degree"]
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    bins = np.arange(0, max(deg_course.max(), deg_final.max()) + 6, 5)
    ax.hist(deg_course, bins=bins, color=GREY, alpha=0.7, label=f"seuil seul : {int((deg_course == 0).sum())} isolés")
    ax.hist(deg_final, bins=bins, color=GREEN, alpha=0.6, label=f"seuil + {lib.meta.get('knn', 0)}-NN : "
                                                                   f"{int((deg_final == 0).sum())} isolé")
    ax.set_yscale("log"); ax.set_xlabel("degré"); ax.set_ylabel("nombre de livres (log)")
    ax.set_title("Distribution des degrés du graphe de Jaccard")
    ax.legend(frameon=False)
    fig.tight_layout(); fig.savefig(OUT / "corpus_degrees.png"); plt.close(fig)

    words = np.array([b["n_words"] for b in books])
    fig, ax = plt.subplots(figsize=(6.4, 2.8))
    ax.hist(words, bins=np.logspace(4, np.log10(words.max() * 1.05), 40), color=GREEN)
    ax.set_xscale("log"); ax.set_xlabel("nombre de mots (log)"); ax.set_ylabel("nombre de livres")
    ax.set_title(f"Longueur des {n} livres (médiane {int(np.median(words)):,} mots)".replace(",", " "))
    fig.tight_layout(); fig.savefig(OUT / "corpus_lengths.png"); plt.close(fig)
    write_csv("corpus_summary", ["mesure", "valeur"], [
        ["livres", n], ["mots_min", int(words.min())], ["mots_mediane", int(np.median(words))],
        ["mots_max", int(words.max())], ["theta", theta], ["isoles_seuil_seul", int((deg_course == 0).sum())],
        ["degre_max", int(deg_final.max())], ["distance_freq_mediane", float(np.median(Df))],
        ["distance_raw_mediane", float(np.median(Dr))]])
    print(f"  longueurs : min {words.min()}, médiane {int(np.median(words))}, max {words.max()} mots")
    longest = np.argsort(words)[::-1][:5]
    write_csv("corpus_longest", ["id", "titre", "auteur", "mots"],
              [[books[r]["id"], title(r), author(r), int(words[r])] for r in longest])
    print("  plus longs : " + " | ".join(f"{title(r)[:30]} ({words[r]})" for r in longest[:3]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("which", nargs="*", default=["all"],
                    choices=["all", "queries", "trie", "prefilter", "scaling", "weighting", "load", "corpus",
                             "relevance"])
    ap.add_argument("--repeat", type=int, default=30)
    ap.add_argument("--url", default=None, help="serveur à tester pour 'load' et 'relevance' (ex. http://localhost:8000)")
    args = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    which = set(args.which)
    if "all" in which:
        which = {"queries", "trie", "prefilter", "scaling", "weighting", "corpus"} | ({"load", "relevance"} if args.url else set())
    if "relevance" in which and not args.url:
        ap.error("relevance demande --url")
    lib = Library() if which - {"relevance"} else None
    if lib is not None:
        print(f"{lib.n} livres, {len(lib.vocab)} mots distincts")
    for name, fn in [("queries", lambda: exp_queries(lib, args.repeat)), ("trie", lambda: exp_trie(lib, args.repeat)),
                     ("prefilter", lambda: exp_prefilter(lib, args.repeat)), ("scaling", lambda: exp_scaling(args.repeat)),
                     ("weighting", exp_weighting), ("load", lambda: exp_load(args.url, lib)),
                     ("corpus", lambda: exp_corpus(lib)), ("relevance", lambda: exp_relevance(args.url))]:
        if name in which:
            print(f"[{name}]")
            fn()
    print(f"Résultats dans {OUT}")


if __name__ == "__main__":
    main()
