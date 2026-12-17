"""Distances de Jaccard, graphe des livres et centralités."""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import scipy.sparse as sp

from app.config import ARTIFACTS_DIR
from pipeline.centrality import brandes, components, pagerank
from pipeline.jaccard import geometric_graph, jaccard_matrix, threshold_for_degree, weight_matrix
from pipeline.stopwords import STOPWORDS


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--weighting", choices=["raw", "freq"], default="freq",
                    help="pondération utilisée pour le graphe (les deux matrices sont calculées)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--theta", type=float, default=None, help="seuil de distance fixe")
    g.add_argument("--avg-degree", type=float, default=20.0, help="degré moyen visé (seuil automatique)")
    ap.add_argument("--keep-stopwords", action="store_true")
    ap.add_argument("--only", choices=["raw", "freq"], default=None,
                    help="ne calculer qu'une pondération (plus rapide)")
    ap.add_argument("--knn", type=int, default=5, help="ajoute les k plus proches voisins (0 : graphe du cours)")
    ap.add_argument("--reuse", action="store_true", help="réutilise distances_*.npy s'ils existent")
    args = ap.parse_args(argv)

    X = sp.load_npz(ARTIFACTS_DIR / "X_counts.npz").tocsr()
    vocab = (ARTIFACTS_DIR / "vocab.txt").read_bytes().split(b"\n")[:-1]
    n = X.shape[0]
    # mots vides retirés pour le graphe seulement, la recherche les garde
    if not args.keep_stopwords:
        keep = np.array([w.decode() not in STOPWORDS for w in vocab])
        X = X[:, np.flatnonzero(keep)]
    meta = {"n_books": n, "stopwords_removed": not args.keep_stopwords,
            "graph_weighting": args.weighting, "timings": {}}

    D_by = {}
    # raw est calculée aussi pour la comparaison du rapport, le graphe utilise freq par défaut
    for weighting in ([args.only] if args.only else ["raw", "freq"]):
        cached = ARTIFACTS_DIR / f"distances_{weighting}.npy"
        if args.reuse and cached.exists():
            D_by[weighting] = np.load(cached)
            print(f"Distances de Jaccard ({weighting}) : reprises de {cached.name}")
            continue
        print(f"Distances de Jaccard ({weighting}) ...")
        t0 = time.time()
        D = jaccard_matrix(weight_matrix(X, weighting), verbose=True)
        meta["timings"][f"jaccard_{weighting}"] = round(time.time() - t0, 2)
        np.save(ARTIFACTS_DIR / f"distances_{weighting}.npy", D)
        D_by[weighting] = D
    D = D_by.get(args.weighting)
    if D is None:
        D = np.load(ARTIFACTS_DIR / f"distances_{args.weighting}.npy")

    theta = args.theta if args.theta is not None else threshold_for_degree(D, args.avg_degree)
    # graphe du cours (seuil seul), gardé dans les métadonnées pour comparer
    course = geometric_graph(D, theta)
    cdeg = np.array([len(a) for a in course])
    csizes = np.bincount(np.array(components(course)))
    meta["course_graph"] = {"n_edges": int(cdeg.sum() // 2), "isolated": int((cdeg == 0).sum()),
                            "n_components": int(len(csizes)), "largest_component": int(csizes.max())}
    print(f"Graphe du cours (theta seul) : {meta['course_graph']}")
    adj = geometric_graph(D, theta, knn=args.knn) if args.knn > 0 else course
    meta["knn"] = args.knn
    deg = np.array([len(a) for a in adj])
    comp = np.array(components(adj))
    sizes = np.bincount(comp)
    print(f"theta = {theta:.4f} : {deg.sum() // 2} arêtes, degré moyen {deg.mean():.1f}, "
          f"{len(sizes)} composantes (la plus grande : {sizes.max()} sommets), "
          f"{int((deg == 0).sum())} sommets isolés")

    t0 = time.time()
    pr, iters = pagerank(adj)
    meta["timings"]["pagerank"] = round(time.time() - t0, 3)
    meta["pagerank_iterations"] = iters
    t0 = time.time()
    bc, cl = brandes(adj)
    meta["timings"]["brandes_closeness_betweenness"] = round(time.time() - t0, 2)

    indptr = np.concatenate([[0], np.cumsum(deg)]).astype(np.int64)
    indices = np.fromiter((v for a in adj for v in a), dtype=np.int32, count=int(deg.sum()))
    np.save(ARTIFACTS_DIR / "graph_indptr.npy", indptr)
    np.save(ARTIFACTS_DIR / "graph_indices.npy", indices)
    np.savez(ARTIFACTS_DIR / "centrality.npz", pagerank=pr, closeness=cl, betweenness=bc,
             degree=deg, component=comp)

    iu = np.triu_indices(n, 1)
    meta.update({
        "theta": theta, "n_edges": int(deg.sum() // 2), "avg_degree": float(deg.mean()),
        "max_degree": int(deg.max()), "isolated": int((deg == 0).sum()),
        "n_components": int(len(sizes)), "largest_component": int(sizes.max()),
        "distance_quantiles": {w: np.quantile(Dw[iu], [0.01, 0.05, 0.25, 0.5]).round(4).tolist()
                               for w, Dw in D_by.items()},
    })
    (ARTIFACTS_DIR / "graph_meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
