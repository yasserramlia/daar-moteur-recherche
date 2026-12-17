import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type Match, type Mode, type Result, type Scope, type SearchResponse, type Sort } from "../api";
import { Byline, Cover } from "../components/Books";
import SearchBar from "../components/SearchBar";
import { fmt, fmtDec, pushHistory } from "../util";

const SORTS: { value: Sort; label: string }[] = [
  { value: "relevance", label: "Pertinence" },
  { value: "occurrences", label: "Nombre d'occurrences" },
  { value: "pagerank", label: "PageRank" },
  { value: "closeness", label: "Closeness" },
  { value: "betweenness", label: "Betweenness" },
];
const PAGE = 20;

export default function Results() {
  const [sp, setSp] = useSearchParams();
  const q = sp.get("q") ?? "";
  const mode = (sp.get("mode") as Mode) || "word";
  const scope = (sp.get("scope") as Scope) || "index";
  const match = (sp.get("match") as Match) || "word";
  const sort = (sp.get("sort") as Sort) || "relevance";
  const initial = useMemo(() => ({ q, mode, scope, match }), [q, mode, scope, match]);

  const [data, setData] = useState<SearchResponse | null>(null);
  const [extra, setExtra] = useState<Result[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!q) return;
    // alive évite d'afficher une réponse arrivée après une nouvelle recherche
    let alive = true;
    setLoading(true);
    setError(null);
    setExtra([]);
    api.search({ q, mode, scope, match, sort, limit: PAGE }).then(
      (r) => {
        if (!alive) return;
        setData(r);
        setLoading(false);
        if (r.total > 0) pushHistory({ q, mode, scope, match });
      },
      (e: Error) => alive && (setError(e.message), setData(null), setLoading(false)),
    );
    return () => {
      alive = false;
    };
  }, [q, mode, scope, match, sort]);

  const loadMore = async () => {
    if (!data) return;
    const r = await api.search({ q, mode, scope, match, sort, limit: PAGE, offset: PAGE + extra.length });
    setExtra((x) => [...x, ...r.results]);
  };

  const results = data ? [...data.results, ...extra] : [];
  const bookLink = (id: number) => `/book/${id}?${new URLSearchParams({ q, mode, ...(mode === "regex" ? { scope } : {}) })}`;
  const unit = data?.info.scope === "content" ? "lignes" : "occurrences";

  return (
    <div className="results-page">
      <SearchBar initial={initial} />

      {error && <p className="notice notice--error">{error}</p>}
      {loading && !data && <p className="muted">Recherche en cours…</p>}

      {data && (
        <div className={`results ${loading ? "is-stale" : ""}`}>
          <div className="results__main">
            <header className="results__head">
              <p className="results__count">
                {data.total === 0 ? "Aucun livre" : data.total === 1 ? "1 livre" : `${fmt(data.total)} livres`}
                <span className="muted"> en {fmtDec(data.took_ms, data.took_ms < 10 ? 1 : 0)} ms</span>
              </p>
              {data.total > 1 && (
                <label className="sort">
                  Trier par
                  <select value={sort} onChange={(e) => setSp((p) => (p.set("sort", e.target.value), p))}>
                    {SORTS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                  </select>
                </label>
              )}
            </header>
            <QueryInfo data={data} />

            {data.total === 0 && (
              <div className="empty">
                <p>
                  {data.info.missing
                    ? <>Le mot <strong>{data.info.missing}</strong> n'apparaît dans aucun livre de la bibliothèque.</>
                    : "Aucun livre ne contient de mot correspondant."}
                </p>
                <p className="muted">
                  {mode === "word"
                    ? "Vérifiez l'orthographe, ou passez en expression régulière pour couvrir plusieurs variantes (colou?r, wom(a|e)n)."
                    : "Élargissez le motif (par exemple avec .* ), ou cherchez dans le texte intégral."}
                </p>
              </div>
            )}

            <ol className="hits">
              {results.map((b, i) => (
                <li key={b.id} className="hit">
                  <span className="hit__rank">{i + 1}</span>
                  <Link to={bookLink(b.id)} className="hit__cover"><Cover book={b} size="s" /></Link>
                  <div className="hit__body">
                    <h3><Link to={bookLink(b.id)}>{b.title}</Link></h3>
                    <Byline book={b} />
                    <p className="hit__facts">
                      <span><strong>{fmt(b.occurrences)}</strong> {b.occurrences > 1 ? unit : unit.replace(/s$/, "")}</span>
                      <span>{fmtDec(b.freq, 1)} pour 10 000 mots</span>
                      <span>PageRank n° {fmt(b.pagerank_rank)}</span>
                    </p>
                  </div>
                </li>
              ))}
            </ol>
            {results.length < data.total && (
              <button className="more" onClick={loadMore}>Afficher {Math.min(PAGE, data.total - results.length)} livres de plus</button>
            )}
          </div>

          {data.suggestions.length > 0 && (
            <aside className="suggest" aria-labelledby="suggest-title">
              <h2 id="suggest-title">Dans le même rayon</h2>
              <p className="muted small">
                Livres voisins des trois premiers résultats dans le graphe de Jaccard, les plus consultés d'abord.
              </p>
              <ul>
                {data.suggestions.map((s) => (
                  <li key={s.id}>
                    <Link to={`/book/${s.id}`} className="suggest__item">
                      <Cover book={s} size="s" />
                      <span>
                        <span className="suggest__title">{s.title}</span>
                        <span className="suggest__why">
                          proche de « {s.because_of.title} »{s.clicks > 0 ? `, ${s.clicks} consultation${s.clicks > 1 ? "s" : ""}` : ""}
                        </span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </aside>
          )}
        </div>
      )}
    </div>
  );
}

function QueryInfo({ data }: { data: SearchResponse }) {
  const i = data.info;
  if (i.scope === "index" && i.terms) {
    return (
      <p className="qinfo">
        {fmt(i.n_terms ?? 0)} mot{(i.n_terms ?? 0) > 1 ? "s" : ""} de l'index correspond{(i.n_terms ?? 0) > 1 ? "ent" : ""}
        {i.terms.length > 0 && <> : {i.terms.slice(0, 14).map((t) => <code key={t}>{t}</code>)}{(i.n_terms ?? 0) > 14 && "…"}</>}
        <span className="muted"> Automate minimal de {i.dfa_states} états, vocabulaire parcouru en {fmtDec(i.vocab_ms ?? 0, 1)} ms.</span>
      </p>
    );
  }
  if (i.scope === "content") {
    return (
      <p className="qinfo">
        Recherche ligne par ligne dans le texte de {fmt(i.books_scanned ?? 0)} livres
        {i.kmp ? " avec KMP" : ` avec un automate de ${i.dfa_states} états`}
        {i.prefilter ? <>, après un préfiltre sur <code>{i.prefilter}</code></> : ""}.
        {i.partial && <strong className="warn"> Temps limite atteint : résultats partiels.</strong>}
      </p>
    );
  }
  return null;
}
