import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import type { Match, Mode, Scope } from "../api";
import { searchHref } from "../util";

interface Props {
  initial?: { q: string; mode: Mode; scope: Scope; match: Match };
  large?: boolean;
  autoFocus?: boolean;
}

export default function SearchBar({ initial, large, autoFocus }: Props) {
  const nav = useNavigate();
  const [q, setQ] = useState(initial?.q ?? "");
  const [mode, setMode] = useState<Mode>(initial?.mode ?? "word");
  const [scope, setScope] = useState<Scope>(initial?.scope ?? "index");
  const [match, setMatch] = useState<Match>(initial?.match ?? "word");

  useEffect(() => {
    if (!initial) return;
    setQ(initial.q);
    setMode(initial.mode);
    setScope(initial.scope);
    setMatch(initial.match);
  }, [initial?.q, initial?.mode, initial?.scope, initial?.match]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (q.trim()) nav(searchHref({ q: q.trim(), mode, scope, match }));
  };

  return (
    <form className={`search ${large ? "search--large" : ""}`} onSubmit={submit} role="search">
      <div className="search__modes" role="radiogroup" aria-label="Type de recherche">
        <button type="button" role="radio" aria-checked={mode === "word"} onClick={() => setMode("word")}>
          Mot-clé
        </button>
        <button type="button" role="radio" aria-checked={mode === "regex"} onClick={() => setMode("regex")}>
          Expression régulière
        </button>
      </div>
      <div className="search__field">
        <label htmlFor="q" className="sr-only">
          {mode === "word" ? "Mots à chercher" : "Expression régulière"}
        </label>
        <input
          id="q"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={mode === "word" ? "whale, revolution, garden…" : "s(a|g|r)+on, colou?r, wh(a|i)te.*"}
          autoFocus={autoFocus}
          autoComplete="off"
          spellCheck={false}
          className={mode === "regex" ? "is-regex" : ""}
        />
        <button type="submit" className="search__go">Chercher</button>
      </div>
      {mode === "regex" && (
        <div className="search__options">
          <fieldset>
            <legend className="sr-only">Où chercher</legend>
            <label>
              <input type="radio" checked={scope === "index"} onChange={() => setScope("index")} />
              dans l'index des mots
            </label>
            <label>
              <input type="radio" checked={scope === "content"} onChange={() => setScope("content")} />
              dans le texte intégral <span className="hint">(plus lent, permet plusieurs mots)</span>
            </label>
          </fieldset>
          {scope === "index" && (
            <fieldset>
              <legend className="sr-only">Correspondance</legend>
              <label>
                <input type="radio" checked={match === "word"} onChange={() => setMatch("word")} />
                le mot entier correspond
              </label>
              <label>
                <input type="radio" checked={match === "substring"} onChange={() => setMatch("substring")} />
                le mot contient une correspondance
              </label>
            </fieldset>
          )}
          <p className="hint">Syntaxe : lettres, <code>.</code> <code>|</code> <code>*</code> <code>+</code> <code>?</code> et parenthèses. La casse est ignorée.</p>
        </div>
      )}
    </form>
  );
}
