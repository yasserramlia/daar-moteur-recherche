export type Sort = "relevance" | "occurrences" | "pagerank" | "closeness" | "betweenness";
export type Mode = "word" | "regex";
export type Scope = "index" | "content";
export type Match = "word" | "substring";

export interface BookCard {
  id: number;
  title: string;
  authors: string;
  cover: string;
  n_words: number;
  pagerank: number;
  pagerank_rank: number;
  degree: number;
}

export interface Result extends BookCard {
  occurrences: number;
  freq: number;
  score: number;
  closeness: number;
  betweenness: number;
}

export interface Suggestion extends BookCard {
  distance: number;
  clicks: number;
  because_of: { id: number; title: string };
}

export interface SearchResponse {
  query: string;
  kind: string;
  sort: Sort;
  total: number;
  offset: number;
  limit: number;
  results: Result[];
  suggestions: Suggestion[];
  took_ms: number;
  info: {
    words?: { word: string; df: number }[] | string[];
    missing?: string;
    scope?: Scope;
    n_terms?: number;
    terms?: string[];
    dfa_states?: number;
    vocab_ms?: number;
    books_scanned?: number;
    partial?: boolean;
    prefilter?: string;
    kmp?: boolean;
  };
}

export interface Centrality {
  value: number;
  rank: number;
}

export interface BookDetail extends BookCard {
  subjects: string[];
  gutenberg_url: string;
  n_tokens: number;
  keywords: string[];
  clicks: number;
  centrality: Record<"pagerank" | "closeness" | "betweenness" | "degree", Centrality>;
  n_books: number;
}

export interface Neighbor extends BookCard {
  distance: number;
}

export interface EgoGraph {
  center: number;
  nodes: Neighbor[];
  edges: { source: number; target: number; distance: number }[];
  degree: number;
}

export interface Excerpt {
  line: number;
  before: string;
  text: string;
  after: string;
}

export interface Stats {
  n_books: number;
  n_terms: number;
  n_postings: number;
  n_tokens: number;
  n_edges: number;
  theta: number;
  avg_degree: number;
  weighting: string;
  n_components: number;
  largest_component: number;
  isolated: number;
  knn: number;
  course_graph?: { n_edges: number; isolated: number; n_components: number; largest_component: number };
  timings: Record<string, number>;
  popular_queries: [string, number][];
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function get<T>(path: string, params: Record<string, string | number | undefined> = {}): Promise<T> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") qs.set(k, String(v));
  const url = qs.toString() ? `${path}?${qs}` : path;
  const res = await fetch(url);
  if (!res.ok) {
    let detail = `Erreur ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* réponse non JSON */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

export interface SearchParams {
  q: string;
  mode: Mode;
  scope: Scope;
  match: Match;
  sort: Sort;
  offset?: number;
  limit?: number;
}

export const api = {
  search: (p: SearchParams) =>
    p.mode === "word"
      ? get<SearchResponse>("/api/search", { q: p.q, sort: p.sort, offset: p.offset, limit: p.limit })
      : get<SearchResponse>("/api/regex", {
          q: p.q, scope: p.scope, match: p.match, sort: p.sort, offset: p.offset, limit: p.limit,
        }),
  book: (id: number) => get<BookDetail>(`/api/books/${id}`),
  neighbors: (id: number) => get<Neighbor[]>(`/api/books/${id}/neighbors`, { limit: 12 }),
  graph: (id: number) => get<EgoGraph>(`/api/books/${id}/graph`, { limit: 18 }),
  excerpts: (id: number, q: string, kind: "word" | "regex") =>
    get<{ total: number; excerpts: Excerpt[] }>(`/api/books/${id}/excerpts`, { q, kind, limit: 12 }),
  text: (id: number, offset: number, limit = 300) =>
    get<{ total_lines: number; offset: number; lines: string[] }>(`/api/books/${id}/text`, { offset, limit }),
  top: (by: string, limit = 14) => get<(BookCard & { value: number })[]>("/api/books/top", { by, limit }),
  popular: (limit = 14) => get<(BookCard & { clicks: number })[]>("/api/books/popular", { limit }),
  stats: () => get<Stats>("/api/stats"),
  click: (id: number) => fetch(`/api/books/${id}/click`, { method: "POST" }).catch(() => undefined),
};
