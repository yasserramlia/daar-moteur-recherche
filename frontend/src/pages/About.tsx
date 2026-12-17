import { Link } from "react-router-dom";
import { api } from "../api";
import { fmt, fmtDec, searchHref, useAsync } from "../util";

export default function About() {
  const s = useAsync(() => api.stats(), []);
  if (s.error) return <p className="notice notice--error">{s.error}</p>;
  const d = s.data;
  if (!d) return <p className="muted">Chargement…</p>;
  const rows: [string, string][] = [
    ["Livres", fmt(d.n_books)],
    ["Mots indexés (3 lettres ou plus)", fmt(d.n_tokens)],
    ["Mots distincts dans l'index", fmt(d.n_terms)],
    ["Couples (mot, livre) de l'index inversé", fmt(d.n_postings)],
    ["Arêtes du graphe de Jaccard", fmt(d.n_edges)],
    ["Seuil de distance θ", fmtDec(d.theta, 4)],
    ...(d.knn > 0 ? [["Plus proches voisins ajoutés à chaque livre", String(d.knn)] as [string, string]] : []),
    ["Degré moyen", fmtDec(d.avg_degree, 1)],
    ["Pondération des tables", d.weighting === "freq" ? "fréquences relatives" : "occurrences brutes"],
    ["Composantes connexes", `${fmt(d.n_components)} (la plus grande : ${fmt(d.largest_component)} livres)`],
    ["Livres isolés", fmt(d.isolated)],
    ...(d.course_graph && d.knn > 0
      ? [["Graphe du cours seul (θ, sans voisins ajoutés)",
          `${fmt(d.course_graph.n_edges)} arêtes, ${fmt(d.course_graph.isolated)} livres isolés, ${fmt(d.course_graph.n_components)} composantes`] as [string, string]]
      : []),
  ];
  return (
    <article className="about">
      <h1>Comment fonctionne la bibliothèque</h1>
      <p>
        Chaque livre de Project Gutenberg est découpé en mots selon <code>[^A-Za-z]</code>, sans les mots de une ou deux
        lettres. La table d'indexage associe à chaque mot son nombre d'occurrences. Deux livres sont reliés dans le graphe
        lorsque la distance de Jaccard entre leurs tables est inférieure au seuil θ ; chaque livre est aussi relié à ses
        plus proches voisins, pour qu'aucun ne reste isolé. PageRank, closeness et betweenness sont calculés sur ce
        graphe et servent au classement des résultats.
      </p>
      <table className="facts">
        <tbody>
          {rows.map(([k, v]) => (
            <tr key={k}><th scope="row">{k}</th><td>{v}</td></tr>
          ))}
        </tbody>
      </table>
      <h2>Temps de construction</h2>
      <table className="facts">
        <tbody>
          {Object.entries(d.timings).map(([k, v]) => (
            <tr key={k}><th scope="row">{k.replace(/_/g, " ")}</th><td>{fmtDec(v, 2)} s</td></tr>
          ))}
        </tbody>
      </table>
      {d.popular_queries.length > 0 && (
        <>
          <h2>Recherches fréquentes</h2>
          <p className="keywords">
            {d.popular_queries.map(([q, n]) => (
              <Link key={q} to={searchHref({ q, mode: /[|*+?().]/.test(q) ? "regex" : "word", scope: "index", match: "word" })}>
                {q} <span className="muted">({n})</span>
              </Link>
            ))}
          </p>
        </>
      )}
      <p className="muted small">
        L'API est documentée sur <a href="/api/docs">/api/docs</a>.
      </p>
    </article>
  );
}
