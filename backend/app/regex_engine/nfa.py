from .syntax_tree import Epsilon as Empty, Char, Dot, Concat, Alt, Star, Plus, Opt, RegexNode as Node

DOT = -1


def sym_matches(sym, byte):
    if sym == DOT:
        return True
    if isinstance(sym, tuple):
        return sym[0] <= byte <= sym[1]
    return sym == byte


# en UTF-8, . doit avaler une séquence d'octets valide en entier
_C = (0x80, 0xBF)
UTF8_DOT_FORMS = (
    ((0x00, 0x7F),),
    ((0xC2, 0xDF), _C),
    ((0xE0, 0xE0), (0xA0, 0xBF), _C),
    ((0xE1, 0xEC), _C, _C),
    ((0xED, 0xED), (0x80, 0x9F), _C),
    ((0xEE, 0xEF), _C, _C),
    ((0xF0, 0xF0), (0x90, 0xBF), _C, _C),
    ((0xF1, 0xF3), _C, _C, _C),
    ((0xF4, 0xF4), (0x80, 0x8F), _C, _C),
)


class NFA:
    __slots__ = ("eps", "trans", "start", "accept", "_clo")

    def __init__(self):
        self.eps = []
        self.trans = []
        self.start = None
        self.accept = None
        self._clo = {}

    def new_state(self):
        self.eps.append([])
        self.trans.append([])
        return len(self.eps) - 1

    @property
    def n_states(self):
        return len(self.eps)

    # fermetures en cache, la déterminisation les redemande sans arrêt
    def closure_of(self, s):
        r = self._clo.get(s)
        if r is None:
            seen = {s}
            stack = [s]
            while stack:
                u = stack.pop()
                for v in self.eps[u]:
                    if v not in seen:
                        seen.add(v)
                        stack.append(v)
            r = self._clo[s] = frozenset(seen)
        return r

    def closure(self, states):
        out = set()
        for s in states:
            out.update(self.closure_of(s))
        return out

    def step(self, states, byte):
        out = set()
        for s in states:
            for sym, t in self.trans[s]:
                if sym_matches(sym, byte):
                    out.update(self.closure_of(t))
        return out

    def accepts(self, data):
        cur = set(self.closure_of(self.start))
        for b in data:
            cur = self.step(cur, b)
            if not cur:
                return False
        return self.accept in cur

    def search(self, data):
        init = self.closure_of(self.start)
        cur = set(init)
        if self.accept in cur:
            return True
        for b in data:
            cur = self.step(cur, b)
            cur.update(init)
            if self.accept in cur:
                return True
        return False


def build_nfa(node, utf8=False):
    nfa = NFA()
    nfa.start, nfa.accept = _build(nfa, node, utf8)
    return nfa


def _build_utf8_dot(nfa):
    s, a = nfa.new_state(), nfa.new_state()
    for form in UTF8_DOT_FORMS:
        cur = s
        for i, rng in enumerate(form):
            nxt = a if i == len(form) - 1 else nfa.new_state()
            nfa.trans[cur].append((rng, nxt))
            cur = nxt
    return s, a


# construction d'Aho-Ullman : chaque nœud donne un fragment (entrée, sortie) relié aux autres par epsilon
def _build(nfa, node, utf8=False):
    if isinstance(node, Empty):
        s, a = nfa.new_state(), nfa.new_state()
        nfa.eps[s].append(a)
        return s, a

    if isinstance(node, Char):
        s, a = nfa.new_state(), nfa.new_state()
        nfa.trans[s].append((node.byte, a))
        return s, a

    if isinstance(node, Dot):
        if utf8:
            return _build_utf8_dot(nfa)
        s, a = nfa.new_state(), nfa.new_state()
        nfa.trans[s].append((DOT, a))
        return s, a

    if isinstance(node, Concat):
        frags = [_build(nfa, c, utf8) for c in node.items]
        for (_, a1), (s2, _) in zip(frags, frags[1:]):
            nfa.eps[a1].append(s2)
        return frags[0][0], frags[-1][1]

    if isinstance(node, Alt):
        s, a = nfa.new_state(), nfa.new_state()
        for c in node.items:
            cs, ca = _build(nfa, c, utf8)
            nfa.eps[s].append(cs)
            nfa.eps[ca].append(a)
        return s, a

    if isinstance(node, (Star, Plus, Opt)):
        cs, ca = _build(nfa, node.child, utf8)
        s, a = nfa.new_state(), nfa.new_state()
        nfa.eps[s].append(cs)
        nfa.eps[ca].append(a)

        if not isinstance(node, Plus):
            nfa.eps[s].append(a)
        if not isinstance(node, Opt):
            nfa.eps[ca].append(cs)
        return s, a

    raise TypeError(f"Unknown node: {node}")
