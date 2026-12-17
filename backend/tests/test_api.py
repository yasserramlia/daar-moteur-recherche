def first_word(client):
    from app.main import STATE
    lib = STATE["lib"]
    import numpy as np
    df = np.diff(np.asarray(lib.indptr))
    t = int(np.flatnonzero((df > 3) & (df < lib.n))[0])
    return lib.vocab[t].decode(), int(df[t])


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_search_returns_every_book_containing_the_word(client):
    word, df = first_word(client)
    r = client.get(f"/api/search?q={word}&limit=200").json()
    assert r["total"] == df == len(r["results"])
    assert all(x["occurrences"] > 0 for x in r["results"])
    scores = [x["score"] for x in r["results"]]
    assert scores == sorted(scores, reverse=True)


def test_sorts_and_pagination(client):
    word, _ = first_word(client)
    for sort in ["relevance", "occurrences", "pagerank", "closeness", "betweenness"]:
        r = client.get(f"/api/search?q={word}&sort={sort}&limit=2&offset=1").json()
        assert r["sort"] == sort and len(r["results"]) <= 2
    assert client.get(f"/api/search?q={word}&sort=nope").status_code == 422


def test_search_errors(client):
    assert client.get("/api/search?q=ab").status_code == 422
    assert client.get("/api/search?q=qqqqqqqzzz").json()["total"] == 0


def test_regex_index_and_content_agree_on_single_words(client):
    word, df = first_word(client)
    idx = client.get(f"/api/regex?q={word}&limit=200").json()
    cnt = client.get(f"/api/regex?q={word}&scope=content&limit=200").json()
    assert idx["total"] == df
    assert {x["id"] for x in idx["results"]} <= {x["id"] for x in cnt["results"]}
    assert cnt["info"]["kmp"] is True


def test_regex_invalid(client):
    assert client.get("/api/regex?q=(ab").status_code == 422
    assert client.get("/api/regex?q=[ab]").status_code == 422


def test_suggestions_are_graph_neighbours_ranked_by_clicks(client):
    from app.main import STATE
    lib = STATE["lib"]
    word, _ = first_word(client)
    r = client.get(f"/api/search?q={word}&limit=1").json()
    sugg = r["suggestions"]
    assert sugg, "le graphe doit fournir des voisins"
    seeds = {x["id"] for x in client.get(f"/api/search?q={word}&limit=3").json()["results"]}
    assert not seeds & {s["id"] for s in sugg}
    target = sugg[-1]["id"]
    for _ in range(3):
        client.post(f"/api/books/{target}/click")
    again = client.get(f"/api/search?q={word}&limit=1").json()["suggestions"]
    assert again[0]["id"] == target and again[0]["clicks"] >= 3
    assert lib.row_of[target] is not None


def test_book_endpoints(client):
    word, _ = first_word(client)
    bid = client.get(f"/api/search?q={word}&limit=1").json()["results"][0]["id"]
    d = client.get(f"/api/books/{bid}").json()
    assert d["id"] == bid and set(d["centrality"]) == {"pagerank", "closeness", "betweenness", "degree"}
    assert client.get(f"/api/books/{bid}/text?limit=5").json()["lines"]
    ex = client.get(f"/api/books/{bid}/excerpts?q={word}").json()
    assert ex["total"] > 0 and word in ex["excerpts"][0]["text"].lower()
    g = client.get(f"/api/books/{bid}/graph").json()
    assert g["nodes"][0]["id"] == bid
    assert client.get(f"/api/books/{bid}/neighbors").status_code == 200
    assert client.get("/api/books/123456789").status_code == 404
    assert len(client.get("/api/books/top?by=closeness&limit=5").json()) == 5
    assert client.get("/api/stats").json()["n_books"] == 60
