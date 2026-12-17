from __future__ import annotations

from collections import deque

import numpy as np


def pagerank(adj: list[list[int]], alpha: float = 0.85, tol: float = 1e-12,
             max_iter: int = 500) -> tuple[np.ndarray, int]:
    n = len(adj)
    if n == 0:
        return np.zeros(0), 0
    deg = np.array([len(a) for a in adj], dtype=np.float64)
    src = np.repeat(np.arange(n), deg.astype(np.int64))
    dst = np.fromiter((v for a in adj for v in a), dtype=np.int64, count=int(deg.sum()))
    # un livre sans voisin redistribue son score sur tous les livres
    dangling = deg == 0
    pr = np.full(n, 1.0 / n)
    for it in range(1, max_iter + 1):
        share = np.zeros(n)
        share[~dangling] = pr[~dangling] / deg[~dangling]
        nxt = np.bincount(dst, weights=share[src], minlength=n)
        nxt = (1 - alpha) / n + alpha * (nxt + pr[dangling].sum() / n)
        if np.abs(nxt - pr).sum() < tol:
            return nxt, it
        pr = nxt
    return pr, max_iter


# Brandes : un BFS par source (graphe non pondéré) donne closeness et betweenness en même temps
def brandes(adj: list[list[int]]) -> tuple[np.ndarray, np.ndarray]:
    n = len(adj)
    bc = np.zeros(n)
    cl = np.zeros(n)
    for s in range(n):
        dist = [-1] * n
        sigma = [0] * n
        preds = [[] for _ in range(n)]
        dist[s], sigma[s] = 0, 1
        order = []
        q = deque([s])
        while q:
            v = q.popleft()
            order.append(v)
            dv = dist[v] + 1
            for w in adj[v]:
                if dist[w] < 0:
                    dist[w] = dv
                    q.append(w)
                if dist[w] == dv:
                    sigma[w] += sigma[v]
                    preds[w].append(v)
        r = len(order)
        total = sum(dist[v] for v in order)
        # correction de Wasserman-Faust : on pondère par la part des sommets atteints, au cas où le
        # graphe ne serait pas connexe
        if total > 0 and n > 1:
            cl[s] = ((r - 1) / (n - 1)) * ((r - 1) / total)
        delta = [0.0] * n
        for w in reversed(order):
            coeff = (1.0 + delta[w]) / sigma[w]
            for v in preds[w]:
                delta[v] += sigma[v] * coeff
            if w != s:
                bc[w] += delta[w]
    # chaque paire est comptée dans les deux sens, avec cette normalisation on retombe sur networkx
    if n > 2:
        bc /= (n - 1) * (n - 2)
    return bc, cl


def components(adj: list[list[int]]) -> list[int]:
    n = len(adj)
    comp = [-1] * n
    c = 0
    for s in range(n):
        if comp[s] >= 0:
            continue
        comp[s] = c
        q = deque([s])
        while q:
            v = q.popleft()
            for w in adj[v]:
                if comp[w] < 0:
                    comp[w] = c
                    q.append(w)
        c += 1
    return comp
