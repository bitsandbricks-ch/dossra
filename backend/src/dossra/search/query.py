"""The search syntax, translated into Tantivy queries.

Supported (German and English operators):

    Treppe Geländer            all words (AND is the default)
    Treppe OR Rampe            either (also ODER, |)
    Geländer NOT Glas          without (also NICHT, -Glas)
    Treppe AND Geländer        explicit (also UND, +Geländer)
    "Geländerhöhe 1.00 m"      exact phrase, no word-form matching
    Brüst*  Gel?nder           wildcards
    Brustung~  Brustung~2      fuzzy, for typos
    (Holz OR Beton) Decke      grouping
    projekt:2104  typ:pdf  titel:Protokoll  ordner:Ausführung  datei:Plan  jahr:2023  jahr:2020-2023

Plain words match German word forms (Geländer finds Geländers, Häuser finds Haus) in title, file name, folder and
text. Quoted phrases, wildcards and fuzzy terms match the exact words.

Why a small parser here and not Tantivy's own: it knows UND/ODER/NICHT, maps the German field names, sends phrases and
wildcards to the exact-word field, and never fails on unbalanced quotes or brackets (a search box must not error).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

import tantivy

OPS_AND = {"AND", "UND", "&&"}
OPS_OR = {"OR", "ODER", "||", "|"}
OPS_NOT = {"NOT", "NICHT", "!"}

# German (and English) field names -> index field and how to match.
FIELDS = {
    "projekt": "project", "project": "project",
    "typ": "ext", "type": "ext", "format": "ext",
    "titel": "title", "title": "title",
    "ordner": "path", "pfad": "path", "folder": "path", "path": "path",
    "datei": "name", "name": "name", "file": "name",
    "jahr": "year", "year": "year",
    "quelle": "source",
}
STEMMED_DEFAULT = (("title", 3.0), ("name", 3.0), ("path", 1.5), ("content", 1.0))


class QueryError(ValueError):
    pass


@dataclass
class Term:
    text: str
    field: str | None = None
    phrase: bool = False
    fuzzy: int = 0  # edit distance; 0 = off


@dataclass
class Not:
    child: Node


@dataclass
class And:
    children: list[Node] = field(default_factory=list)


@dataclass
class Or:
    children: list[Node] = field(default_factory=list)


Node = Term | Not | And | Or

_TOKEN = re.compile(r'\s*(?:(?P<lp>\()|(?P<rp>\))|(?P<field>[A-Za-zÄÖÜäöü]+):(?=\S)|(?P<q>"[^"]*"?)|(?P<w>[^\s()"]+))')


def tokenize(q: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    pos = 0
    q = q.strip()
    while pos < len(q):
        m = _TOKEN.match(q, pos)
        if not m or m.end() == pos:
            pos += 1
            continue
        pos = m.end()
        if m.group("lp"):
            out.append(("(", "("))
        elif m.group("rp"):
            out.append((")", ")"))
        elif m.group("field"):
            out.append(("field", m.group("field").lower()))
        elif m.group("q") is not None:
            out.append(("phrase", m.group("q").strip('"')))
        else:
            w = m.group("w")
            if w in OPS_AND:
                out.append(("and", w))
            elif w in OPS_OR:
                out.append(("or", w))
            elif w in OPS_NOT:
                out.append(("not", w))
            else:
                out.append(("word", w))
    return out


class _Parser:
    def __init__(self, toks: list[tuple[str, str]]) -> None:
        self.toks = toks
        self.i = 0

    def peek(self) -> tuple[str, str] | None:
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self) -> tuple[str, str]:
        t = self.toks[self.i]
        self.i += 1
        return t

    def parse(self) -> Node | None:
        node = self.or_expr()
        while self.peek() is not None:  # stray ")" or operator: skip and keep the rest
            self.take()
            more = self.or_expr()
            if more is not None:
                node = And([n for n in (node, more) if n is not None])
        return node

    def or_expr(self) -> Node | None:
        parts = [self.and_expr()]
        while (t := self.peek()) is not None and t[0] == "or":
            self.take()
            parts.append(self.and_expr())
        parts = [p for p in parts if p is not None]
        if not parts:
            return None
        return parts[0] if len(parts) == 1 else Or(parts)

    def and_expr(self) -> Node | None:
        parts: list[Node] = []
        while (t := self.peek()) is not None and t[0] not in ("or", ")"):
            if t[0] == "and":
                self.take()
                continue
            u = self.unary()
            if u is not None:
                parts.append(u)
        if not parts:
            return None
        return parts[0] if len(parts) == 1 else And(parts)

    def unary(self) -> Node | None:
        t = self.peek()
        if t is None:
            return None
        if t[0] == "not":
            self.take()
            child = self.unary()
            return Not(child) if child is not None else None
        if t[0] == "(":
            self.take()
            inner = self.or_expr()
            if (p := self.peek()) is not None and p[0] == ")":
                self.take()
            return inner
        if t[0] == "field":
            self.take()
            nxt = self.peek()
            if nxt is None or nxt[0] not in ("word", "phrase"):
                return None
            atom = self.atom()
            if isinstance(atom, Term):
                atom.field = t[1]
            return atom
        return self.atom()

    def atom(self) -> Node | None:
        kind, val = self.take()
        if kind == "phrase":
            return Term(val, phrase=True) if val.strip() else None
        if kind != "word":
            return None
        neg = False
        while val[:1] in ("-", "+"):
            neg = neg or val[0] == "-"
            val = val[1:]
        if not val:
            return None
        fuzzy = 0
        m = re.fullmatch(r"(.+?)~([12]?)", val)
        if m:
            val, fuzzy = m.group(1), int(m.group(2) or 1)
        term = Term(val, fuzzy=fuzzy)
        return Not(term) if neg else term


def parse(q: str) -> Node | None:
    return _Parser(tokenize(q)).parse()


def positive_terms(node: Node | None) -> list[Term]:
    """Terms that are not negated, for highlighting."""
    if node is None:
        return []
    if isinstance(node, Term):
        return [node]
    if isinstance(node, Not):
        return []
    return [t for c in node.children for t in positive_terms(c)]


# --- to Tantivy ---------------------------------------------------------------------------------------------------

class Builder:
    def __init__(self, index: tantivy.Index, stem: tantivy.TextAnalyzer, exact: tantivy.TextAnalyzer,
                 project_resolver=None) -> None:
        self.index = index
        self.schema = index.schema
        self.stem = stem
        self.exact = exact
        self.project_resolver = project_resolver or (lambda v: [v.lower()])

    def build(self, node: Node) -> tantivy.Query:
        if isinstance(node, Term):
            return self.term(node)
        if isinstance(node, Not):
            return tantivy.Query.boolean_query([(tantivy.Occur.Must, tantivy.Query.all_query()),
                                                (tantivy.Occur.MustNot, self.build(node.child))])
        if isinstance(node, Or):
            return tantivy.Query.boolean_query([(tantivy.Occur.Should, self.build(c)) for c in node.children])
        clauses: list[tuple[tantivy.Occur, tantivy.Query]] = []
        for c in node.children:
            if isinstance(c, Not):
                clauses.append((tantivy.Occur.MustNot, self.build(c.child)))
            else:
                clauses.append((tantivy.Occur.Must, self.build(c)))
        if all(o == tantivy.Occur.MustNot for o, _ in clauses):
            clauses.append((tantivy.Occur.Must, tantivy.Query.all_query()))
        return tantivy.Query.boolean_query(clauses)

    def _tokens(self, analyzer: tantivy.TextAnalyzer, text: str) -> list[str]:
        return [t for t in analyzer.analyze(text) if t]

    def _match(self, fld: str, analyzer: tantivy.TextAnalyzer, text: str) -> tantivy.Query:
        toks = self._tokens(analyzer, text)
        if not toks:
            return tantivy.Query.empty_query()
        if len(toks) == 1:
            return tantivy.Query.term_query(self.schema, fld, toks[0])
        return tantivy.Query.phrase_query(self.schema, fld, toks)

    def _wildcard(self, fld: str, text: str) -> tantivy.Query:
        low = text.lower()
        parts = [re.escape(p) for p in re.split(r"([*?])", low)]
        rx = "".join(".*" if p == r"\*" else "." if p == r"\?" else p for p in parts)
        rx = rx.replace("\\*", ".*").replace("\\?", ".")
        if not re.sub(r"[.*]", "", rx):
            raise QueryError("Platzhalter allein sind zu breit")
        return tantivy.Query.regex_query(self.schema, fld, rx)

    def term(self, t: Term) -> tantivy.Query:
        wildcard = not t.phrase and ("*" in t.text or "?" in t.text)
        if t.field:
            fld = FIELDS.get(t.field)
            if fld is None:  # unknown "xyz:" -> search the words as text
                return self.term(Term(f"{t.field} {t.text}", phrase=t.phrase))
            if fld == "project":
                values = self.project_resolver(t.text)
                return tantivy.Query.term_set_query(self.schema, "project", values or ["__none__"])
            if fld in ("ext", "source"):
                return tantivy.Query.term_query(self.schema, fld, t.text.lower().lstrip("."))
            if fld == "year":
                return self._year(t.text)
            if wildcard:
                return self._wildcard(fld + "_exact", t.text)
            if t.phrase:
                return self._match(fld + "_exact", self.exact, t.text)
            return self._match(fld, self.stem, t.text)
        if wildcard:
            return self._wildcard("exact", t.text)
        if t.fuzzy:
            toks = self._tokens(self.exact, t.text)
            if len(toks) != 1:
                return self._match("exact", self.exact, t.text)
            return tantivy.Query.fuzzy_term_query(self.schema, "exact", toks[0], t.fuzzy, True, False)
        if t.phrase:
            return self._match("exact", self.exact, t.text)
        subs = [tantivy.Query.boost_query(self._match(f, self.stem, t.text), b) for f, b in STEMMED_DEFAULT]
        # German compounds: "Geländer" should also find "Geländerhöhe". A prefix match on the exact words, weighted
        # low so whole-word hits rank first.
        toks = self._tokens(self.exact, t.text)
        if len(toks) == 1 and len(toks[0]) >= 4:
            subs.append(tantivy.Query.boost_query(
                tantivy.Query.regex_query(self.schema, "exact", re.escape(toks[0]) + ".+"), 0.4))
        return tantivy.Query.disjunction_max_query(subs, 0.1)

    def _year(self, text: str) -> tantivy.Query:
        m = re.fullmatch(r"(\d{4})(?:\s*-\s*(\d{4}))?", text.strip())
        if not m:
            raise QueryError("jahr: erwartet z. B. 2023 oder 2020-2023")
        lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
        return tantivy.Query.range_query(self.schema, "mtime", tantivy.FieldType.Date,
                                         datetime(lo, 1, 1, tzinfo=UTC), datetime(hi + 1, 1, 1, tzinfo=UTC), True, False)
