"""Pipeline complet : téléchargement, index puis graphe.

Exemple : python -m pipeline.build --target 1700"""
from __future__ import annotations

import argparse
import time

from pipeline import build_graph, build_index, download


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--target", type=int, default=1700)
    ap.add_argument("--skip-download", action="store_true")
    ap.add_argument("--avg-degree", type=float, default=20.0)
    ap.add_argument("--weighting", choices=["raw", "freq"], default="freq")
    args = ap.parse_args(argv)

    t0 = time.time()
    if not args.skip_download:
        download.main(["--target", str(args.target)])
    build_index.main([])
    build_graph.main(["--avg-degree", str(args.avg_degree), "--weighting", args.weighting])
    print(f"Pipeline terminé en {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
