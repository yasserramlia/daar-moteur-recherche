from __future__ import annotations

import time

import numpy as np
import scipy.sparse as sp


# formule du cours, gardée pour vérifier jaccard_matrix dans les tests
def jaccard_pair(t1: dict, t2: dict) -> float:
    num = den = 0.0
    for w in set(t1) | set(t2):
        k1, k2 = t1.get(w, 0), t2.get(w, 0)
        num += max(k1, k2) - min(k1, k2)
        den += max(k1, k2)
    return num / den if den else 0.0


# freq divise chaque ligne par la longueur du livre. Avec raw, la distance dépend surtout de
# l'écart de longueur (corrélation -0,71, contre -0,22 avec freq).
def weight_matrix(X: sp.csr_matrix, weighting: str) -> sp.csr_matrix:
    X = X.astype(np.float64).tocsr()
    if weighting == "raw":
        return X
    if weighting == "freq":
        s = np.asarray(X.sum(axis=1)).ravel()
        s[s == 0] = 1.0
        return sp.diags(1.0 / s) @ X
    raise ValueError(f"pondération inconnue : {weighting}")


def jaccard_matrix(W: sp.csr_matrix, verbose: bool = False) -> np.ndarray:
    W = W.tocsr()
    n = W.shape[0]
    S = np.asarray(W.sum(axis=1)).ravel()
    df = np.diff(W.tocsc().indptr)
    # un mot présent dans un seul livre ne compte que dans la somme des max, déjà donnée par S
    shared = np.flatnonzero(df >= 2)
    Wc = W[:, shared].tocsc()
    Wr = Wc.tocsr()
    D = np.zeros((n, n), dtype=np.float32)
    t0 = time.time()
    for i in range(n - 1):
        row = Wr[i]
        cols, vals = row.indices, row.data
        if len(cols) == 0:
            M = np.zeros(n - i - 1)
        else:
            sub = Wc[:, cols][i + 1:].toarray()
            # M = somme des min avec chaque livre j > i, et somme des max = S_i + S_j - M
            M = np.minimum(sub, vals).sum(axis=1)
        den = S[i] + S[i + 1:] - M
        with np.errstate(invalid="ignore", divide="ignore"):
            d = np.where(den > 0, 1.0 - M / den, 0.0)
        D[i, i + 1:] = d
        D[i + 1:, i] = d
        if verbose and (i % 200 == 0):
            print(f"  ligne {i}/{n}  ({time.time() - t0:.0f} s)")
    return D


# seuil qui donne le degré moyen visé : la m-ième plus petite distance, avec m = degré * n / 2 arêtes
def threshold_for_degree(D: np.ndarray, avg_degree: float) -> float:
    n = D.shape[0]
    iu = np.triu_indices(n, 1)
    d = D[iu]
    m = int(min(len(d), max(1, round(avg_degree * n / 2))))
    kth = np.partition(d, m - 1)[m - 1]
    return float(np.nextafter(kth, np.float32(np.inf)))


def geometric_graph(D: np.ndarray, theta: float, knn: int = 0) -> list[list[int]]:
    n = D.shape[0]
    mask = D < theta
    # avec le seuil seul (graphe du cours) 30 % des livres restaient isolés, d'où les k plus proches voisins
    if knn > 0 and n > 1:
        k = min(knn, n - 1)
        Dk = np.array(D, dtype=np.float64, copy=True)
        np.fill_diagonal(Dk, np.inf)
        nearest = np.argpartition(Dk, k - 1, axis=1)[:, :k]
        rows = np.repeat(np.arange(n), k)
        mask[rows, nearest.ravel()] = True
        mask |= mask.T
    np.fill_diagonal(mask, False)
    return [np.flatnonzero(mask[i]).tolist() for i in range(n)]
