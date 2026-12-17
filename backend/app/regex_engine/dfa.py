from typing import List, Dict, FrozenSet
from .nfa import NFA, DOT


class DFA:
    __slots__ = ("table", "is_accept")

    def __init__(self):
        self.table: List[List[int]] = []
        self.is_accept: List[bool] = []

    def search(self, data: bytes) -> bool:
        current = 0

        if self.is_accept[current]:
            return True

        for b in data:
            current = self.table[current][b]
            if self.is_accept[current]:
                return True

        return False

    def fullmatch(self, data: bytes) -> bool:
        current = 0
        table = self.table
        for b in data:
            current = table[current][b]
        return self.is_accept[current]


# construction par sous-ensembles
def build_dfa(nfa: NFA, anchored: bool = False) -> DFA:
    dfa = DFA()

    init_closure = nfa.closure_of(nfa.start)

    state_map: Dict[FrozenSet[int], int] = {}
    queue: List[FrozenSet[int]] = []

    def get_or_create_state(subset: FrozenSet[int]) -> int:
        if subset not in state_map:
            state_id = len(dfa.table)
            state_map[subset] = state_id

            dfa.table.append([0] * 256)
            dfa.is_accept.append(nfa.accept in subset)

            queue.append(subset)
            return state_id
        return state_map[subset]

    get_or_create_state(init_closure)

    while queue:
        curr_subset = queue.pop(0)
        curr_id = state_map[curr_subset]

        # sans ancrage on réinjecte l'état initial à chaque octet, l'AFD trouve alors le motif n'importe
        # où dans la ligne (comme egrep). Ancré, il doit reconnaître le mot entier : c'est le mode de l'index.
        restart = () if anchored else init_closure
        moves = [set(restart) for _ in range(256)]
        for s in curr_subset:
            for sym, t in nfa.trans[s]:
                clo = nfa.closure_of(t)
                if sym == DOT:
                    targets = range(256)
                elif isinstance(sym, tuple):
                    targets = range(sym[0], sym[1] + 1)
                else:
                    targets = (sym,)
                for byte in targets:
                    moves[byte].update(clo)

        row = dfa.table[curr_id]
        for byte in range(256):
            row[byte] = get_or_create_state(frozenset(moves[byte]))

    return dfa
