import os
import sys
import tempfile
from pathlib import Path

# à fixer avant le premier import de app.config, qui lit DATA_DIR au chargement
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="daar-test-")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest


@pytest.fixture(scope="session")
def corpus():
    from pipeline import build_graph, build_index, synthetic
    # 60 livres synthétiques : toute la suite tourne en 2 s, sans réseau
    synthetic.generate(n=60, words=2000, source=None, seed=7)
    build_index.main(["--workers", "2"])
    build_graph.main(["--avg-degree", "6"])
    return Path(os.environ["DATA_DIR"])


@pytest.fixture(scope="session")
def client(corpus):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c
