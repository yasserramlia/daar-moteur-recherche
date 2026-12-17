import random
import re

import pytest

from app.regex_engine import RegexParser
from app.regex_search import compile_regex, match_vocabulary, required_literal

PATTERNS = ["s(a|g|r)+on", "a.*b", "(ab)*c", "sa", "c", ".*", "a|b", "o+n", "(a|b)(c|d)",
            "s..g", "r?a+b?", "(gon|sar)+", "b*", "x", "..."]


@pytest.fixture(scope="module")
def vocab():
    rng = random.Random(3)
    words = {"".join(rng.choice("abcgnorsx") for _ in range(rng.randint(3, 9))) for _ in range(8000)}
    return sorted(w.encode() for w in words)


@pytest.mark.parametrize("pattern", PATTERNS)
@pytest.mark.parametrize("substring", [False, True])
@pytest.mark.parametrize("strategy", ["trie", "naive", "auto"])
def test_vocabulary_matches_python_re(vocab, pattern, substring, strategy):
    rx = compile_regex(pattern, anchored=not substring)
    got = set(match_vocabulary(rx, vocab, substring=substring, strategy=strategy))
    r = re.compile(pattern)
    want = {i for i, w in enumerate(vocab)
            if (r.search(w.decode()) if substring else r.fullmatch(w.decode()))}
    assert got == want


def test_anchored_dfa_semantics():
    rx = compile_regex("S(a|g|r)+on", anchored=True)
    assert rx.dfa.fullmatch(b"sargon") and rx.dfa.fullmatch(b"saon")
    assert not rx.dfa.fullmatch(b"son") and not rx.dfa.fullmatch(b"xsargon")


@pytest.mark.parametrize("pattern,lit", [("s(a|g|r)+on", b"on"), ("white whale", b"white whale"),
                                         ("(cat|dog)s", b"s"), ("a*", b""), ("x(ab|ab)y", b"ab")])
def test_required_literal(pattern, lit):
    assert required_literal(RegexParser(pattern.encode()).parse()) == lit


def test_required_literal_is_sound():
    rng = random.Random(5)
    for pattern in PATTERNS:
        req = required_literal(RegexParser(pattern.encode()).parse()).decode()
        r = re.compile(pattern)
        for _ in range(2000):
            w = "".join(rng.choice("abcdgnors") for _ in range(rng.randint(0, 8)))
            m = r.search(w)
            if m:
                assert req in m.group(0)


@pytest.mark.parametrize("pattern,prunes", [("s(a|g|r)+on", True), ("qu.*", True), (".*tion", False),
                                            (".*", False), ("(a|e)(b|c)+", True)])
def test_root_prunes(pattern, prunes):
    from app.regex_search import root_prunes
    assert root_prunes(compile_regex(pattern, anchored=True)) is prunes
