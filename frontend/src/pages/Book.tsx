import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, type Mode } from "../api";
import { Byline, Cover } from "../components/Books";
import EgoGraph from "../components/EgoGraph";
import { Highlight, firstAuthor, fmt, fmtDec, matcherFor, useAsync } from "../util";

const LABELS = {
  pagerank: "PageRank",
  closeness: "Closeness",
  betweenness: "Betweenness",
  degree: "Degré",
} as const;

export default function Book() {
  const id = Number(useParams().id);
  const [sp] = useSearchParams();
  const q = sp.get("q") ?? "";
  const mode = (sp.get("mode") as Mode) || "word";
  const book = useAsync(() => api.book(id), [id]);
  const graph = useAsync(() => api.graph(id), [id]);
  const excerpts = useAsync(
    () => (q ? api.excerpts(id, q, mode === "regex" ? "regex" : "word") : Promise.resolve(null)),
    [id, q, mode],
  );
  const re = useMemo(() => matcherFor(q, mode), [q, mode]);

  useEffect(() => {
    // ouvrir une fiche compte comme un clic, c'est ce qui nourrit les suggestions
    api.click(id);
    window.scrollTo(0, 0);
  }, [id]);

  if (book.error) return <p className="notice notice--error">{book.error}</p>;
  const b = book.data;
  if (!b) return <p className="muted">Chargement…</p>;

  return (
    <article className="book">
      <header className="book__head">
        <Cover book={b} size="l" />
        <div>
          <h1>{b.title}</h1>
          <Byline book={b} />
          {b.subjects.length > 0 && (
            <ul className="tags">{b.subjects.slice(0, 6).map((s) => <li key={s}>{s}</li>)}</ul>
          )}
          <p className="book__links">
            <a href={b.gutenberg_url} target="_blank" rel="noreferrer">Fiche sur Project Gutenberg</a>
            <a href="#lecture">Lire le texte</a>
          </p>
        </div>
      </header>

      <section className="book__numbers" aria-label="Place du livre dans le graphe">
        {(Object.keys(LABELS) as (keyof typeof LABELS)[]).map((k) => (
          <div key={k}>
            <dt>{LABELS[k]}</dt>
            <dd>
              <span className="big">n° {fmt(b.centrality[k].rank)}</span>
              <span className="muted"> sur {fmt(b.n_books)}</span>
              <span className="raw">{k === "degree" ? `${b.centrality[k].value} voisins` : b.centrality[k].value.toExponential(3)}</span>
            </dd>
          </div>
        ))}
        <div>
          <dt>Consultations</dt>
          <dd><span className="big">{fmt(b.clicks)}</span></dd>
        </div>
      </section>

      {b.keywords.length > 0 && (
        <section>
          <h2>Mots caractéristiques</h2>
          <p className="keywords">
            {b.keywords.map((k) => <Link key={k} to={`/search?q=${k}&mode=word`}>{k}</Link>)}
          </p>
        </section>
      )}

      {q && excerpts.data && (
        <section>
          <h2>
            Passages contenant <span className={mode === "regex" ? "code" : "q"}>{q}</span>
          </h2>
          <p className="muted small">{fmt(excerpts.data.total)} lignes correspondent dans ce livre.</p>
          <ul className="excerpts">
            {excerpts.data.excerpts.map((e) => (
              <li key={e.line}>
                <span className="excerpts__line">ligne {fmt(e.line + 1)}</span>
                <p>
                  <span className="muted">{e.before} </span>
                  <Highlight text={e.text} re={re} />
                  <span className="muted"> {e.after}</span>
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}

      {graph.data && graph.data.nodes.length > 1 && (
        <section className="book__graph">
          <h2>Livres voisins</h2>
          <p className="muted small">
            {graph.data.degree} livres sont à une distance de Jaccard inférieure au seuil du graphe.
          </p>
          <div className="book__graph-grid">
            <EgoGraph graph={graph.data} />
            <ol className="neighbors">
              {graph.data.nodes.slice(1, 11).map((n) => (
                <li key={n.id}>
                  <Link to={`/book/${n.id}`}>{n.title}</Link>
                  <span className="muted"> {firstAuthor(n.authors)}, distance {fmtDec(n.distance, 3)}</span>
                </li>
              ))}
            </ol>
          </div>
        </section>
      )}

      <Reader id={b.id} re={re} />
    </article>
  );
}

function Reader({ id, re }: { id: number; re: RegExp | null }) {
  const [offset, setOffset] = useState(0);
  const PAGE = 300;
  const page = useAsync(() => api.text(id, offset, PAGE), [id, offset]);
  useEffect(() => setOffset(0), [id]);
  const total = page.data?.total_lines ?? 0;
  const nav = (
    <div className="reader__nav">
      <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Page précédente</button>
      <span className="muted">
        lignes {fmt(offset + 1)} à {fmt(Math.min(offset + PAGE, total))} sur {fmt(total)}
      </span>
      <button disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Page suivante</button>
    </div>
  );
  return (
    <section id="lecture" className="reader">
      <h2>Lecture</h2>
      {nav}
      <div className="reader__text">
        {page.data?.lines.map((l, i) => (
          <p key={offset + i}>{l ? <Highlight text={l} re={re} /> : " "}</p>
        ))}
      </div>
      {nav}
    </section>
  );
}
