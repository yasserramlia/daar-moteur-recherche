from typing import List, Dict, Tuple
from .dfa import DFA


# algorithme de Moore : on raffine la partition acceptants / non acceptants jusqu'à ce qu'elle ne bouge plus
def minimize_dfa(dfa: DFA) -> DFA:
    n_states = len(dfa.table)
    if n_states == 0:
        return dfa

    reachable = set()
    queue = [0]
    reachable.add(0)
    while queue:
        s = queue.pop(0)
        for b in range(256):
            target = dfa.table[s][b]
            if target not in reachable:
                reachable.add(target)
                queue.append(target)

    accepting = frozenset(s for s in reachable if dfa.is_accept[s])
    rejecting = frozenset(s for s in reachable if not dfa.is_accept[s])

    partitions = set()
    if accepting: partitions.add(accepting)
    if rejecting: partitions.add(rejecting)

    while True:
        new_partitions = set()
        part_of = {}
        for p in partitions:
            for st in p:
                part_of[st] = id(p)
        for group in partitions:
            sub_groups: Dict[Tuple[int, ...], set] = {}

            for s in group:
                signature_list = []
                for b in range(256):
                    target = dfa.table[s][b]
                    signature_list.append(part_of[target])

                signature = tuple(signature_list)
                if signature not in sub_groups:
                    sub_groups[signature] = set()
                sub_groups[signature].add(s)

            for sub_group in sub_groups.values():
                new_partitions.add(frozenset(sub_group))

        if len(new_partitions) == len(partitions):
            break
        partitions = new_partitions

    min_dfa = DFA()

    old_to_new = {}
    ordered_partitions = list(partitions)

    # l'état initial doit rester le numéro 0
    for i, p in enumerate(ordered_partitions):
        if 0 in p:
            ordered_partitions.insert(0, ordered_partitions.pop(i))
            break

    for new_id, group in enumerate(ordered_partitions):
        min_dfa.table.append([0] * 256)
        rep = next(iter(group))
        min_dfa.is_accept.append(dfa.is_accept[rep])
        for old_state in group:
            old_to_new[old_state] = new_id

    for new_id, group in enumerate(ordered_partitions):
        rep = next(iter(group))
        for b in range(256):
            old_target = dfa.table[rep][b]
            min_dfa.table[new_id][b] = old_to_new[old_target]

    return min_dfa
