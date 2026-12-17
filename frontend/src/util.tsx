import { Fragment, useEffect, useState, type ReactNode } from "react";
import type { Match, Mode, Scope } from "./api";

export const fmt = (n: number) => n.toLocaleString("fr-FR");
export const fmtDec = (n: number, d = 1) => n.toLocaleString("fr-FR", { maximumFractionDigits: d, minimumFractionDigits: d });

const BINDINGS = ["#2f5341", "#6e2f2a", "#24364f", "#8a6a2b", "#4a3b52", "#3d5a5b", "#5c4632", "#7a4a3a", "#33473a", "#46516b"];
// couleur de reliure fixe pour un livre donné (hachage multiplicatif de Knuth)
export const bindingColor = (id: number) => BINDINGS[(id * 2654435761) % 2 ** 32 % BINDINGS.length];

export const shortTitle = (t: string) => t.split(/[:;]|\s—\s/)[0].trim();

export const firstAuthor = (a: string) =>
  a.split(";")[0].replace(/,\s*\d{3,4}\??-\d{0,4}\??/, "").replace(/\s*\[.*?\]/g, "").trim();

// surlignage des passages : en mode index on reprend les mots trouvés par le serveur, sinon la RegEx telle quelle
export function matcherFor(q: string, mode: Mode, terms?: string[]): RegExp | null {
  try {
    if (mode === "word") {
      const words = q.toLowerCase().match(/[a-z]{3,}/g);
      return words ? new RegExp(`\\b(${words.join("|")})\\b`, "gi") : null;
    }
    if (terms && terms.length) return new RegExp(`\\b(${terms.join("|")})\\b`, "gi");
    return new RegExp(q, "gi");
  } catch {
    return null;
  }
}

export function Highlight({ text, re }: { text: string; re: RegExp | null }) {
  if (!re) return <>{text}</>;
  const out: ReactNode[] = [];
  let last = 0;
  re.lastIndex = 0;
  for (const m of text.matchAll(re)) {
    if (!m[0]) break;
    const i = m.index ?? 0;
    if (i > last) out.push(<Fragment key={`t${i}`}>{text.slice(last, i)}</Fragment>);
    out.push(<mark key={`m${i}`}>{m[0]}</mark>);
    last = i + m[0].length;
  }
  if (last < text.length) out.push(<Fragment key="end">{text.slice(last)}</Fragment>);
  return <>{out}</>;
}

export interface PastSearch {
  q: string;
  mode: Mode;
  scope: Scope;
  match: Match;
}
const KEY = "daar.history";

export function readHistory(): PastSearch[] {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "[]");
  } catch {
    return [];
  }
}

export function pushHistory(s: PastSearch) {
  try {
    const h = readHistory().filter((x) => !(x.q === s.q && x.mode === s.mode && x.scope === s.scope));
    localStorage.setItem(KEY, JSON.stringify([s, ...h].slice(0, 8)));
  } catch {
    /* stockage indisponible : l'historique est simplement désactivé */
  }
}

export function searchHref(s: PastSearch, sort?: string) {
  const p = new URLSearchParams({ q: s.q, mode: s.mode });
  if (s.mode === "regex") {
    p.set("scope", s.scope);
    p.set("match", s.match);
  }
  if (sort) p.set("sort", sort);
  return `/search?${p}`;
}

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [state, setState] = useState<{ data?: T; error?: string; loading: boolean }>({ loading: true });
  useEffect(() => {
    let alive = true;
    setState((s) => ({ data: s.data, loading: true }));
    fn().then(
      (data) => alive && setState({ data, loading: false }),
      (e: Error) => alive && setState({ error: e.message, loading: false }),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return state;
}
