import random

import networkx as nx
import numpy as np
import pytest
import scipy.sparse as sp

from pipeline.centrality import brandes, pagerank
from pipeline.jaccard import geometric_graph, jaccard_matrix, jaccard_pair, threshold_for_degree, weight_matrix


def random_tables(n=25, vocab=60, seed=0):
    rng = random.Random(seed)
    return [{w: rng.randint(1, 30) for w in rng.sample(range(vocab), rng.randint(5, 40))} for _ in range(n)]


def to_matrix(tables, vocab=60):
    rows, cols, vals = [], [], []
    for i, t in enumerate(tables):
        for w, k in t.items():
            rows.append(i); cols.append(w); vals.append(k)
    return sp.csr_matrix((vals, (rows, cols)), shape=(len(tables), vocab))


def test_jaccard_pair_basic():
    assert jaccard_pair({"a": 2}, {"a": 2}) == 0
    assert jaccard_pair({"a": 1}, {"b": 1}) == 1
    assert jaccard_pair({"a": 1, "b": 1}, {"b": 1, "c": 1}) == pytest.approx(1 - 1 / 3)
    assert jaccard_pair({"w": 3}, {"w": 1}) == pytest.approx(2 / 3)


@pytest.mark.parametrize("weighting", ["raw", "freq"])
def test_jaccard_matrix_matches_formula(weighting):
    tables = random_tables()
    W = weight_matrix(to_matrix(tables), weighting)
    D = jaccard_matrix(W)
    dense = W.toarray()
    for i in range(len(tables)):
        for j in range(len(tables)):
            ti = {w: v for w, v in enumerate(dense[i]) if v}
            tj = {w: v for w, v in enumerate(dense[j]) if v}
            assert D[i, j] == pytest.approx(jaccard_pair(ti, tj), abs=1e-6)
    assert np.allclose(D, D.T)


def test_raw_weighting_length_bias():
    t = {0: 5, 1: 3, 2: 2}
    X = to_matrix([t, {w: 3 * k for w, k in t.items()}])
    assert jaccard_matrix(weight_matrix(X, "raw"))[0, 1] == pytest.approx(2 / 3)
    assert jaccard_matrix(weight_matrix(X, "freq"))[0, 1] == pytest.approx(0, abs=1e-6)


def test_threshold_gives_target_degree():
    D = jaccard_matrix(weight_matrix(to_matrix(random_tables(40)), "freq"))
    theta = threshold_for_degree(D, 6)
    deg = np.array([len(a) for a in geometric_graph(D, theta)])
    assert deg.mean() == pytest.approx(6, abs=0.2)


def graphs():
    yield nx.karate_club_graph()
    yield nx.path_graph(7)
    g = nx.gnp_random_graph(40, 0.08, seed=2)
    g.add_nodes_from([40, 41])
    yield g


@pytest.mark.parametrize("g", list(graphs()))
def test_centralities_match_networkx(g):
    g = nx.convert_node_labels_to_integers(g)
    adj = [sorted(g.neighbors(v)) for v in range(g.number_of_nodes())]
    pr, _ = pagerank(adj)
    bc, cl = brandes(adj)
    ref_pr = nx.pagerank(g, alpha=0.85, tol=1e-14, max_iter=1000, weight=None)
    ref_bc = nx.betweenness_centrality(g, normalized=True)
    ref_cl = nx.closeness_centrality(g, wf_improved=True)
    n = g.number_of_nodes()
    assert np.allclose(pr, [ref_pr[v] for v in range(n)], atol=1e-8)
    assert np.allclose(bc, [ref_bc[v] for v in range(n)], atol=1e-10)
    assert np.allclose(cl, [ref_cl[v] for v in range(n)], atol=1e-10)
    assert pr.sum() == pytest.approx(1)


def test_closeness_course_formula_on_connected_graph():
    g = nx.path_graph(5)
    _, cl = brandes([sorted(g.neighbors(v)) for v in range(5)])
    assert cl[2] == pytest.approx(4 / 6)


def test_knn_union_removes_isolated_books_and_keeps_course_edges():
    D = jaccard_matrix(weight_matrix(to_matrix(random_tables(40, seed=3)), "freq"))
    theta = threshold_for_degree(D, 2)
    course = geometric_graph(D, theta)
    knn = geometric_graph(D, theta, knn=3)
    assert any(len(a) == 0 for a in course)
    assert min(len(a) for a in knn) >= 3
    for i, a in enumerate(course):
        assert set(a) <= set(knn[i])
    for i, a in enumerate(knn):
        assert all(i in knn[j] for j in a)
