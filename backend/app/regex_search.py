from __future__ import annotations

import time
from bisect import bisect_left
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.regex_engine import (KMP, RegexError, RegexParser, build_dfa, build_nfa,
                              literal_bytes, minimize_dfa)
from app.regex_engine.syntax_tree import Alt, Char, Concat, Plus, RegexNode

# la déterminisation peut exploser sur un long motif, on borne la taille
MAX_PATTERN_LEN = 200


@dataclass
class CompiledRegex:
    pattern: bytes
    dfa: object
    live: list[bool]
    literal: bytes | None
    required: bytes
    n_states: int


# états depuis lesquels on peut encore atteindre un état acceptant (parcours à l'envers)
def _live_states(dfa) -> list[bool]:
    n = len(dfa.table)
    rev = [[] for _ in range(n)]
    for s, row in enumerate(dfa.table):
        for t in set(row):
            rev[t].append(s)
    live = list(dfa.is_accept)
    stack = [s for s in range(n) if live[s]]
    while stack:
        t = stack.pop()
        for s in rev[t]:
            if not live[s]:
                live[s] = True
                stack.append(s)
    return live


# plus long facteur littéral présent dans toute ligne reconnue, sert de préfiltre en plein texte
def required_literal(node: RegexNode) -> bytes:
    best = b""

    def must(n) -> list[bytes]:
        if isinstance(n, Char):
            return [bytes([n.byte])]
        if isinstance(n, Plus):
            return must(n.child)
        if isinstance(n, Concat):
            out, run = [], b""
            for c in n.items:
                lit = literal_bytes(c)
                if lit is not None:
                    run += lit
                    continue
                if run:
                    out.append(run)
                    run = b""
                out.extend(must(c))
            if run:
                out.append(run)
            return out
        # pour un |, seul un facteur commun à toutes les branches est obligatoire
        if isinstance(n, Alt):
            branches = [set(must(c)) for c in n.items]
            common = set.intersection(*branches) if branches else set()
            return sorted(common, key=len)[-1:] if common else []
        return []

    for lit in must(node):
        if len(lit) > len(best):
            best = lit
    return best


@lru_cache(maxsize=256)
def compile_regex(pattern: str, anchored: bool) -> CompiledRegex:
    if not pattern or len(pattern) > MAX_PATTERN_LEN:
        raise RegexError(f"le motif doit faire entre 1 et {MAX_PATTERN_LEN} caractères")
    # l'index est en minuscules et les textes passent par lower(), donc le motif aussi
    p = pattern.lower().encode("utf-8")
    ast = RegexParser(p).parse()
    dfa = minimize_dfa(build_dfa(build_nfa(ast), anchored=anchored))
    return CompiledRegex(pattern=p, dfa=dfa, live=_live_states(dfa), literal=literal_bytes(ast),
                         required=required_literal(ast), n_states=len(dfa.table))


def lcp_array(vocab: list[bytes]) -> list[int]:
    out = [0] * len(vocab)
    for i in range(1, len(vocab)):
        a, b = vocab[i - 1], vocab[i]
        m, k = min(len(a), len(b)), 0
        while k < m and a[k] == b[k]:
            k += 1
        out[i] = k
    return out


LETTERS = range(ord("a"), ord("z") + 1)


# si aucune lettre ne mène à un état mort dès le départ (.*tion par exemple), l'élagage ne
# coupe presque rien et tester chaque mot va plus vite
def root_prunes(rx: CompiledRegex) -> bool:
    row = rx.dfa.table[0]
    return any(not rx.live[row[c]] for c in LETTERS)


def match_vocabulary(rx: CompiledRegex, vocab: list[bytes], substring: bool = False,
                     lcp: list[int] | None = None, strategy: str = "auto") -> list[int]:
    if strategy == "auto":
        strategy = "trie" if (not substring and root_prunes(rx)) else "naive"
    if strategy == "naive":
        test = rx.dfa.search if substring else rx.dfa.fullmatch
        return [i for i, w in enumerate(vocab) if test(w)]
    if lcp is None:
        lcp = lcp_array(vocab)
    table, acc, live = rx.dfa.table, rx.dfa.is_accept, rx.live
    n = len(vocab)
    out: list[int] = []
    if not live[0]:
        return out

    # indice du premier mot qui ne commence plus par prefix
    def block_end(prefix: bytes, start: int) -> int:
        if prefix[-1] == 0xFF:
            return n
        return bisect_left(vocab, prefix[:-1] + bytes([prefix[-1] + 1]), start)

    # le vocabulaire trié se lit comme un trie : states[k] est l'état après les k premières
    # lettres, et lcp[i] dit à partir d'où le mot i diffère du précédent
    states = [0]
    i = 0
    if not substring:
        while i < n:
            w = vocab[i]
            k = lcp[i]
            del states[k + 1:]
            s = states[k]
            j = k
            for j in range(k, len(w)):
                s = table[s][w[j]]
                states.append(s)
                if not live[s]:
                    # état mort : aucun mot qui commence par w[:j+1] ne peut passer, on saute tout le bloc
                    i = block_end(w[:j + 1], i + 1)
                    break
            else:
                if acc[s]:
                    out.append(i)
                i += 1
        return out

    # mode sous-chaîne : dès qu'un préfixe contient une correspondance, tout le bloc est gardé
    hits = [acc[0]]
    if hits[0]:
        return list(range(n))
    while i < n:
        w = vocab[i]
        k = lcp[i]
        del states[k + 1:], hits[k + 1:]
        if hits[k]:
            nxt = block_end(w[:k], i + 1)
            out.extend(range(i, nxt))
            i = nxt
            continue
        s = states[k]
        for j in range(k, len(w)):
            s = table[s][w[j]]
            states.append(s)
            hits.append(acc[s])
            if acc[s] or not live[s]:
                nxt = block_end(w[:j + 1], i + 1)
                if acc[s]:
                    out.extend(range(i, nxt))
                i = nxt
                break
        else:
            i += 1
    return out


def scan_books(rx: CompiledRegex, paths: list[Path], budget_s: float = 20.0):
    counts: dict[int, int] = {}
    t0 = time.perf_counter()
    kmp = KMP(rx.literal) if rx.literal else None
    req = rx.required
    scanned = 0
    for r, path in enumerate(paths):
        # budget dépassé : on rend ce qu'on a et la réponse est marquée partielle
        if time.perf_counter() - t0 > budget_s:
            return counts, scanned, True
        scanned += 1
        data = path.read_bytes().lower()
        # préfiltre : le test `in` tourne en C, l'automate seulement sur les lignes qui restent
        if req and req not in data:
            continue
        c = 0
        for line in data.split(b"\n"):
            if req and req not in line:
                continue
            if kmp.search(line) if kmp else rx.dfa.search(line):
                c += 1
        if c:
            counts[r] = c
    return counts, scanned, False


__all__ = ["CompiledRegex", "RegexError", "compile_regex", "lcp_array", "match_vocabulary", "root_prunes", "scan_books",
           "required_literal"]
