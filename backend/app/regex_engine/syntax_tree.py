from dataclasses import dataclass
from typing import List, Optional


class RegexError(Exception):
    pass


class RegexNode:
    __slots__ = ()


@dataclass(slots=True)
class Epsilon(RegexNode):
    pass


@dataclass(slots=True)
class Char(RegexNode):
    byte: int


@dataclass(slots=True)
class Dot(RegexNode):
    pass


@dataclass(slots=True)
class Concat(RegexNode):
    items: List[RegexNode]


@dataclass(slots=True)
class Alt(RegexNode):
    items: List[RegexNode]


@dataclass(slots=True)
class Star(RegexNode):
    child: RegexNode


@dataclass(slots=True)
class Plus(RegexNode):
    child: RegexNode


@dataclass(slots=True)
class Opt(RegexNode):
    child: RegexNode


_OPS = (ord('*'), ord('+'), ord('?'))
_UNSUPPORTED = (ord('['), ord('{'), ord('^'), ord('$'))
_GNU_ANCHORS = (ord('<'), ord('>'), ord('`'), ord("'"))


# parseur descendant du projet 1 : | est le moins prioritaire, puis la concaténation, puis * + ?
class RegexParser:

    def __init__(self, pattern: bytes, warnings: List[str] = None, utf8: bool = False):
        self.p = pattern
        self.i = 0
        self.depth = 0
        self.warnings = warnings if warnings is not None else []
        self.utf8 = utf8

    def peek(self) -> Optional[int]:
        return self.p[self.i] if self.i < len(self.p) else None

    def consume(self) -> int:
        byte = self.p[self.i]
        self.i += 1
        return byte

    def parse(self) -> RegexNode:
        node = self.parse_regex()
        assert self.i == len(self.p), "parsing did not reach the end of the pattern"
        return node

    def parse_regex(self) -> RegexNode:
        terms = [self.parse_term()]

        while self.peek() == ord('|'):
            self.consume()
            terms.append(self.parse_term())

        return terms[0] if len(terms) == 1 else Alt(terms)

    def parse_term(self) -> RegexNode:
        items = []
        while True:
            c = self.peek()
            if c is None or c == ord('|') or (c == ord(')') and self.depth > 0):
                break
            items.append(self.parse_factor())

        if not items:
            return Epsilon()
        return items[0] if len(items) == 1 else Concat(items)

    def parse_factor(self) -> RegexNode:
        c = self.peek()
        if c is not None and c in _OPS:
            self.warnings.append(f"'{chr(c)}' ignored at the start of an expression")
            self.consume()
            node = Epsilon()
        else:
            node = self.parse_atom()

        while True:
            c = self.peek()
            if c == ord('*'):
                self.consume()
                node = Star(node)
            elif c == ord('+'):
                self.consume()
                node = Plus(node)
            elif c == ord('?'):
                self.consume()
                node = Opt(node)
            else:
                break

        return node

    def parse_atom(self) -> RegexNode:
        c = self.consume()

        if c == ord('('):
            self.depth += 1
            node = self.parse_regex()
            if self.peek() != ord(')'):
                raise RegexError("missing closing parenthesis ')'.")
            self.consume()
            self.depth -= 1
            return node

        if c == ord('.'):
            return Dot()

        if c == ord('\\'):
            if self.i >= len(self.p):
                raise RegexError("backslash '\\' at the end of the pattern.")
            d = self.consume()
            if chr(d).isalnum() or d in _GNU_ANCHORS:
                raise RegexError(f"escape '\\{chr(d)}' is not supported.")
            return Char(d)

        if c in _UNSUPPORTED:
            raise RegexError(f"syntax '{chr(c)}' is not supported.")

        # un caractère UTF-8 sur plusieurs octets devient la concaténation de ses octets
        if self.utf8 and 0xC2 <= c <= 0xF4:
            n = 1 if c < 0xE0 else 2 if c < 0xF0 else 3
            tail = self.p[self.i:self.i + n]
            if len(tail) == n and all(0x80 <= b <= 0xBF for b in tail):
                self.i += n
                return Concat([Char(c)] + [Char(b) for b in tail])

        return Char(c)


def literal_bytes(node: RegexNode) -> Optional[bytes]:
    if isinstance(node, Char):
        return bytes([node.byte])
    if isinstance(node, Concat):
        parts = [literal_bytes(c) for c in node.items]
        if all(p is not None for p in parts):
            return b"".join(parts)
    return None


def sexpr(node: RegexNode) -> str:
    if isinstance(node, Epsilon): return "eps"
    if isinstance(node, Char):
        ch = chr(node.byte)
        return ch if ch.isprintable() and node.byte < 128 else f"\\x{node.byte:02x}"
    if isinstance(node, Dot): return "."
    if isinstance(node, Concat): return f"(cat {' '.join(sexpr(c) for c in node.items)})"
    if isinstance(node, Alt): return f"(alt {' '.join(sexpr(c) for c in node.items)})"

    name = {Star: "star", Plus: "plus", Opt: "opt"}[type(node)]
    return f"({name} {sexpr(node.child)})"
