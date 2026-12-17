import { Link } from "react-router-dom";
import { api } from "../api";
import { Shelf } from "../components/Books";
import SearchBar from "../components/SearchBar";
import { fmt, readHistory, searchHref, useAsync } from "../util";

const EXAMPLES = [
  { label: "whale", s: { q: "whale", mode: "word", scope: "index", match: "word" } },
  { label: "liberty equality", s: { q: "liberty equality", mode: "word", scope: "index", match: "word" } },
  { label: "s(a|g|r)+on", s: { q: "s(a|g|r)+on", mode: "regex", scope: "index", match: "word" } },
  { label: "colou?r", s: { q: "colou?r", mode: "regex", scope: "index", match: "word" } },
  { label: "« white whale » dans le texte", s: { q: "white whale", mode: "regex", scope: "content", match: "word" } },
] as const;

export default function Home() {
  const stats = useAsync(() => api.stats(), []);
  const central = useAsync(() => api.top("pagerank", 16), []);
  const popular = useAsync(() => api.popular(16), []);
  const history = readHistory();

  return (
    <div className="home">
      <section className="hero">
        <h1>
          {stats.data ? `${fmt(stats.data.n_books)} livres` : "Des milliers de livres"} du domaine public,
          <br />
          interrogeables mot par mot.
        </h1>
        <p className="hero__sub">
          Cherchez un mot, ou décrivez-le par une expression régulière. Les livres sont classés par pertinence et
          par leur place dans le graphe de similarité.
        </p>
        <SearchBar large autoFocus />
        <p className="examples">
          Essayez{" "}
          {EXAMPLES.map((e, i) => (
            <span key={e.label}>
              <Link to={searchHref(e.s)}>{e.label}</Link>
              {i < EXAMPLES.length - 1 ? ", " : "."}
            </span>
          ))}
        </p>
        {history.length > 0 && (
          <p className="examples">
            Vos dernières recherches :{" "}
            {history.slice(0, 5).map((h, i) => (
              <span key={`${h.q}${h.mode}${h.scope}`}>
                <Link to={searchHref(h)} className={h.mode === "regex" ? "code" : ""}>{h.q}</Link>
                {i < Math.min(history.length, 5) - 1 ? ", " : ""}
              </span>
            ))}
          </p>
        )}
      </section>

      {popular.data && popular.data.length > 0 && (
        <section className="shelf-section">
          <h2>Les plus consultés</h2>
          <p className="shelf-section__note">D'après les livres ouverts par les lecteurs de cette bibliothèque.</p>
          <Shelf books={popular.data} note={(b) => `${(b as { clicks?: number }).clicks ?? 0} consultations`} />
        </section>
      )}

      {central.data && (
        <section className="shelf-section">
          <h2>Au cœur de la bibliothèque</h2>
          <p className="shelf-section__note">
            Les livres au plus fort PageRank dans le graphe de Jaccard : ceux qui ressemblent à beaucoup d'autres livres,
            eux-mêmes très connectés.
          </p>
          <Shelf books={central.data} note={(b) => `PageRank n° ${b.pagerank_rank}`} />
        </section>
      )}

      {stats.error && (
        <p className="notice">
          L'index n'est pas disponible : {stats.error}
        </p>
      )}
    </div>
  );
}
