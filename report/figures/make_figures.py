"""Figures et tableaux du rapport, à partir des CSV des benchmarks (report/figures/data par défaut)."""
from __future__ import annotations

import csv
import shutil
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
TABLES = HERE.parent / "tables"
ACCENT, GREY, ORANGE, GREEN = "#1F5FAD", "#9A9993", "#B36B00", "#0F7A4F"
plt.rcParams.update({"font.size": 7.5, "axes.titlesize": 8, "axes.labelsize": 7.5,
                     "legend.fontsize": 6.8, "xtick.labelsize": 6.8, "ytick.labelsize": 6.8,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "pdf.fonttype": 42, "figure.dpi": 150})
HALF = (3.35, 2.25)


def rows(src: Path, name: str) -> list[dict]:
    with open(src / f"{name}.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save(fig, name):
    fig.tight_layout(pad=0.3)
    fig.savefig(HERE / f"{name}.pdf")
    plt.close(fig)


def tex(s: str) -> str:
    for a, b in [("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("$", r"\$"), ("#", r"\#"),
                 ("_", r"\_"), ("{", r"\{"), ("}", r"\}"), ("~", r"\textasciitilde{}"), ("^", r"\^{}")]:
        s = s.replace(a, b)
    return s


def short(title: str, n: int = 38) -> str:
    t = title.split(";")[0].split(":")[0].split(" — ")[0].strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def fig_queries(src):
    r = rows(src, "queries")
    labels = [x["requete"] for x in r]
    m = np.array([float(x["moyenne_ms"]) for x in r])
    sd = np.array([float(x["ecart_type_ms"]) for x in r])
    colors = [ACCENT if "RegEx" not in l else (ORANGE if "plein" in l else GREEN) for l in labels]
    fig, ax = plt.subplots(figsize=HALF)
    y = np.arange(len(r))[::-1]
    err = np.minimum(sd, m * 0.95)
    ax.barh(y, m, xerr=err, color=colors, height=0.62,
            error_kw={"elinewidth": 0.7, "capsize": 1.5})
    for yi, mi, ei in zip(y, m, err):
        ax.text((mi + ei) * 1.3, yi, f"{mi:.2f} ms" if mi < 10 else f"{mi:.0f} ms", va="center", fontsize=6.3)
    ax.set_yticks(y, labels)
    ax.set_xscale("log")
    ax.set_xlim(m.min() / 3, (m + err).max() * 14)
    ax.set_xlabel("temps de réponse du moteur (ms, log)")
    save(fig, "fig_queries")


def fig_load(src):
    r = rows(src, "load")
    c = np.array([float(x["clients"]) for x in r])
    thr = np.array([float(x["req_par_s"]) for x in r])
    lat = np.array([float(x["latence_moy_ms"]) for x in r])
    sd = np.array([float(x["latence_sd_ms"]) for x in r])
    p95 = np.array([float(x["p95_ms"]) for x in r])
    fig, ax = plt.subplots(figsize=HALF)
    ax.plot(c, thr, "o-", color=ACCENT, ms=3, label="débit (req/s)")
    ax.set_xscale("log", base=2)
    ax.set_xticks(c, [str(int(x)) for x in c])
    ax.set_xlabel("clients simultanés")
    ax.set_ylabel("requêtes par seconde", color=ACCENT)
    ax.set_ylim(0, thr.max() * 1.25)
    ax2 = ax.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.errorbar(c, lat, yerr=sd, fmt="s--", color=ORANGE, ms=2.5, capsize=1.5, lw=0.9, label="latence moyenne")
    ax2.plot(c, p95, ":", color=GREY, lw=1, label="latence p95")
    ax2.set_ylabel("latence (ms)", color=ORANGE)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, frameon=False, loc="upper left")
    save(fig, "fig_load")


def fig_trie(src):
    r = rows(src, "trie")
    labels = [x["motif"] for x in r]
    naive = np.array([float(x["naif_ms"]) for x in r])
    trie = np.array([float(x["trie_ms"]) for x in r])
    has_auto = "auto_ms" in r[0]
    x = np.arange(len(r))
    w = 0.27 if has_auto else 0.38
    fig, ax = plt.subplots(figsize=HALF)
    ax.bar(x - w, naive, w, color=GREY, label="test de chaque mot")
    ax.bar(x, trie, w, color=GREEN, label="AFD × trie, élagage")
    if has_auto:
        auto = np.array([float(x["auto_ms"]) for x in r])
        ax.bar(x + w, auto, w, color=ACCENT, label="choix automatique")
    ax.set_xticks(x, labels, rotation=28, ha="right", fontsize=6.3)
    ax.set_yscale("log")
    ax.set_ylabel("temps (ms, log)")
    ax.legend(frameon=False, ncol=1, loc="upper left")
    ax.set_ylim(top=max(naive.max(), trie.max()) * 40)
    save(fig, "fig_trie")


def fig_prefilter(src):
    r = rows(src, "prefilter")
    labels = [x["motif"] for x in r]
    sans = np.array([float(x["sans_ms"]) for x in r]) / 1000
    avec = np.array([float(x["avec_ms"]) for x in r]) / 1000
    sd = np.array([float(x["avec_sd"]) for x in r]) / 1000
    x = np.arange(len(r))
    fig, ax = plt.subplots(figsize=HALF)
    ax.bar(x - 0.2, sans, 0.4, color=GREY, label="automate sur chaque ligne")
    ax.bar(x + 0.2, avec, 0.4, yerr=sd, color=ORANGE, capsize=1.5, label="préfiltre littéral + automate")
    for xi, a, s in zip(x, avec, sans):
        ax.text(xi + 0.2, a * 1.25, f"×{s / a:.0f}", ha="center", fontsize=6.3)
    ax.set_xticks(x, labels, rotation=15, ha="right", fontsize=6.3)
    ax.set_yscale("log")
    ax.set_ylabel("temps sur toute la bibliothèque (s, log)")
    ax.legend(frameon=False, loc="upper right")
    ax.set_ylim(top=sans.max() * 12)
    save(fig, "fig_prefilter")


def fig_scaling(src):
    r = rows(src, "scaling")
    n = np.array([float(x["n_livres"]) for x in r])
    j = np.array([float(x["jaccard_ms"]) for x in r]) / 1000
    b = np.array([float(x["brandes_ms"]) for x in r]) / 1000
    p = np.array([float(x["pagerank_ms"]) for x in r]) / 1000
    fig, ax = plt.subplots(figsize=HALF)
    ax.plot(n, j, "o-", color=ACCENT, ms=3, label="distances de Jaccard (n²/2 paires)")
    ax.plot(n, j[-1] * (n / n[-1]) ** 2, ":", color=GREY, lw=1, label="ajustement en n²")
    ax.plot(n, b, "s-", color=GREEN, ms=3, label="Brandes : closeness + betweenness")
    ax.plot(n, p, "^-", color=ORANGE, ms=3, label="PageRank")
    ax.set_xlabel("nombre de livres n")
    ax.set_ylabel("temps de calcul (s)")
    ax.legend(frameon=False)
    save(fig, "fig_scaling")


def byline(author, n):
    author = (author or "").strip()
    return rf" {{\color{{muted}}\scriptsize({tex(short(author, n))})}}" if author else ""


def tab_central(src):
    r = rows(src, "corpus_top_central")
    by = {k: [x for x in r if x["indice"] == k][:5] for k in ("pagerank", "closeness", "betweenness")}
    lines = [r"\begin{tabularx}{\linewidth}{@{}r>{\raggedright}X>{\raggedright}X>{\raggedright\arraybackslash}X@{}}",
             r"\toprule & \textbf{PageRank} & \textbf{Closeness} & \textbf{Betweenness}\\\midrule"]
    for i in range(5):
        cells = [tex(short(by[k][i]["titre"], 34)) + byline(by[k][i]["auteur"], 18)
                 if i < len(by[k]) else "" for k in ("pagerank", "closeness", "betweenness")]
        lines.append(f"{i + 1} & " + " & ".join(cells) + r"\\")
    lines += [r"\bottomrule", r"\end{tabularx}"]
    (TABLES / "tab_central.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def tab_spearman(src):
    r = rows(src, "corpus_centrality_spearman")
    keys = ["pagerank", "closeness", "betweenness", "degree"]
    names = {"pagerank": "PageRank", "closeness": "Closeness", "betweenness": "Betweenness", "degree": "Degré"}
    short_names = {"pagerank": "PR", "closeness": "Clo.", "betweenness": "Betw.", "degree": "Deg."}
    lines = [r"\setlength{\tabcolsep}{4pt}\begin{tabular}{@{}lcccc@{}}",
             r"\toprule & " + " & ".join(short_names[k] for k in keys) + r"\\\midrule"]
    for x in r:
        vals = [f"{float(x[k]):.2f}".replace(".", "{,}") for k in keys]
        lines.append(names[x["indice"]] + " & " + " & ".join(vals) + r"\\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TABLES / "tab_spearman.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def tab_neighbors(src, per_book=3, max_books=4):
    r = rows(src, "corpus_neighbors")
    books = []
    for x in r:
        if x["id"] not in books:
            books.append(x["id"])
    lines = [r"\begin{tabularx}{\linewidth}{@{}>{\raggedright}p{0.30\linewidth}>{\raggedright}X r@{}}",
             r"\toprule \textbf{Livre} & \textbf{Plus proches voisins dans le graphe} & $d$\\\midrule"]
    for b in books[:max_books]:
        nb = [x for x in r if x["id"] == b][:per_book]
        for i, x in enumerate(nb):
            left = tex(short(x["livre"], 40)) if i == 0 else ""
            dist = f"{float(x['distance']):.3f}".replace(".", "{,}")
            lines.append(f"{left} & {tex(short(x['voisin'], 46))}{byline(x['auteur'], 22)} & {dist}\\\\")
        lines.append(r"\addlinespace[2pt]")
    lines += [r"\bottomrule", r"\end{tabularx}"]
    (TABLES / "tab_neighbors.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def tab_ranking(src, query=None):
    r = rows(src, "corpus_ranking_examples")
    queries = [x["requete"] for x in r]
    q = query if query in queries else (queries[0] if queries else None)
    if q is None:
        (TABLES / "tab_ranking.tex").write_text("", encoding="utf-8")
        return
    sel = [x for x in r if x["requete"] == q]
    names = {"relevance": "Pertinence", "occurrences": "Occurrences", "pagerank": "PageRank"}
    lines = [r"\begin{tabularx}{\linewidth}{@{}r>{\raggedright}X>{\raggedright}X>{\raggedright\arraybackslash}X@{}}",
             r"\toprule & " + " & ".join(r"\textbf{" + names[s] + "}" for s in names) + r"\\\midrule"]
    for i in range(1, 4):
        cells = []
        for s in names:
            x = next((y for y in sel if y["tri"] == s and int(y["rang"]) == i), None)
            cells.append("" if x is None else tex(short(x["titre"], 30))
                         + rf" {{\color{{muted}}\scriptsize({x['occurrences']} occ., n°\,{x['rang_pagerank']})}}")
        lines.append(f"{i} & " + " & ".join(cells) + r"\\")
    lines += [r"\bottomrule", r"\end{tabularx}"]
    (TABLES / "tab_ranking.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (TABLES / "ranking_query.tex").write_text(r"\newcommand{\rankingquery}{\re{" + tex(q) + "}}" + "\n",
                                             encoding="utf-8")


def tab_relevance(src):
    if not (src / "relevance.csv").exists():
        (TABLES / "tab_relevance.tex").write_text("", encoding="utf-8")
        return
    data = rows(src, "relevance")
    names = [("pertinence", "Pertinence (fréquence + PageRank)"), ("occurrences", "Occurrences"),
             ("pagerank", "PageRank seul"), ("closeness", "Closeness seule"), ("betweenness", "Betweenness seule")]
    n = len(data)
    lines = [r"\begin{tabular}{@{}lcccc@{}}",
             r"\toprule Tri & P@1 & P@3 & MRR@10 & Absent du top 10\\\midrule"]
    for key, label in names:
        ranks = [int(r[key]) if r[key] else None for r in data]
        p1 = sum(1 for x in ranks if x == 1) / n
        p3 = sum(1 for x in ranks if x and x <= 3) / n
        mrr = sum(1 / x for x in ranks if x) / n
        miss = sum(1 for x in ranks if x is None)
        dec = lambda v: f"{v:.2f}".replace(".", "{,}")
        lines.append(rf"{label} & {dec(p1)} & {dec(p3)} & {dec(mrr)} & {miss}/{n}\\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TABLES / "tab_relevance.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def numbers(src):
    r = {x["mesure"]: x["valeur"] for x in rows(src, "corpus_summary")}
    fmt = lambda v: f"{int(float(v)):,}".replace(",", "\\,")
    dec = lambda v, d: f"{float(v):.{d}f}".replace(".", "{,}")
    out = [rf"\newcommand{{\nbmotsmin}}{{{fmt(r['mots_min'])}}}",
           rf"\newcommand{{\nbmotsmed}}{{{fmt(r['mots_mediane'])}}}",
           rf"\newcommand{{\nbmotsmax}}{{{fmt(r['mots_max'])}}}",
           rf"\newcommand{{\seuil}}{{{dec(r['theta'], 3)}}}",
           rf"\newcommand{{\dmed}}{{{dec(r['distance_freq_mediane'], 2)}}}",
           rf"\newcommand{{\nbisoles}}{{{fmt(r['isoles_seuil_seul'])}}}",
           rf"\newcommand{{\pctisoles}}{{{round(100 * float(r['isoles_seuil_seul']) / float(r['livres']))}}}",
           rf"\newcommand{{\degmax}}{{{fmt(r['degre_max'])}}}"]
    w = {x["ponderation"]: x["correlation_distance_rapport_longueurs"] for x in rows(src, "weighting")}
    out += [rf"\newcommand{{\corrraw}}{{{dec(w['raw'], 2)}}}",
            rf"\newcommand{{\corrfreq}}{{{dec(w['freq'], 2)}}}"]
    (TABLES / "numbers.tex").write_text("\n".join(out) + "\n", encoding="utf-8")


def main():
    src = Path(sys.argv[1] if len(sys.argv) > 1 else HERE / "data").resolve()
    TABLES.mkdir(exist_ok=True)
    for f in (fig_queries, fig_load, fig_trie, fig_prefilter, fig_scaling):
        f(src)
    for t in (tab_central, tab_spearman, tab_neighbors):
        t(src)
    tab_ranking(src, "whale")
    tab_relevance(src)
    numbers(src)
    for png in ("weighting.png", "corpus_distances.png", "corpus_degrees.png"):
        if (src / png).exists() and (src / png).resolve() != (HERE / png).resolve():
            shutil.copy(src / png, HERE / png)
    print(f"Figures dans {HERE}, tableaux dans {TABLES}")


if __name__ == "__main__":
    main()
