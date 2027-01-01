"""The search syntax, translated into Tantivy queries. The full guide for the office is docs/search.md.

Supported (German and English operators, operators in capitals):

    Treppe Geländer            all words (AND is the default)
    Treppe ODER Rampe          either (also OR, |)
    Geländer NICHT Glas        without (also NOT, -Glas)
    Treppe UND Geländer        explicit (also AND, +Geländer)
    "Geländerhöhe 1.00 m"      exact phrase, no word-form matching
    Brüst*  Gel?nder           wildcards
    Brustung~  Brustung~2      fuzzy, for typos (~ alone: 1 letter for short words, 2 for long ones)
    (Holz ODER Beton) Decke    grouping
    projekt:2104  typ:pdf  titel:Protokoll  ordner:Ausführung  datei:Plan  inhalt:Dämmung  jahr:2023  jahr:2020-2023
    titel:(Protokoll ODER Notiz)  -typ:jpg

How a plain word matches, best first:
1. the word in a German form (Häuser finds Haus, Geländers finds Geländer), in title, file name, folder and text;
2. the same word spelled another way (Ausführung = Ausfuehrung, Strasse = Straße);
3. compounds: Geländer finds Geländerhöhe, Dämmung finds Wärmedämmung (ranked lower).
Small words like "der", "und", "für" are ignored unless they are in a phrase.

Why a small parser here and not Tantivy's own: it knows UND/ODER/NICHT, maps the German field names, sends phrases and
wildcards to the exact-word field, and never fails on unbalanced quotes or brackets (a search box must not error).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

import tantivy

from .index import fold

OPS_AND = {"AND", "UND", "&&"}
OPS_OR = {"OR", "ODER", "||", "|"}
OPS_NOT = {"NOT", "NICHT", "!"}

# German (and English) field names -> index field.
FIELDS = {
    "projekt": "project", "project": "project",
    "typ": "ext", "type": "ext", "format": "ext",
    "titel": "title", "title": "title",
    "ordner": "path", "pfad": "path", "folder": "path", "path": "path",
    "datei": "name", "name": "name", "file": "name",
    "inhalt": "content", "text": "content", "content": "content",
    "jahr": "year", "year": "year",
    "quelle": "source",
}
# Grundstück values of a project (modules/site.py): zone:W3 finds the files of projects on a W3 parcel.
SITE_FIELDS = {"zone", "es", "empfindlichkeitsstufe", "egrid", "parzelle", "baugrundklasse"}
TAG_FIELDS = {"tag", "tags"}  # tags on files, kept in the database (modules/tags.py)
# Fields searched by a plain word, with their weight: a word in the title or file name counts more than in the text.
STEMMED_DEFAULT = (("title", 3.0), ("name", 3.0), ("path", 1.5), ("content", 1.0))
SPELLING_WEIGHT = 0.8  # same word, other spelling (exact folded field)
COMPOUND_WEIGHT = 0.3  # word inside a longer word
COMPOUND_MIN_LEN = 4  # shorter stems ("bau", "tur") would match far too much

# Small words that would make an AND search fail on files that only have a name. Kept inside phrases.
STOPWORDS = {
    "der", "die", "das", "den", "dem", "des", "ein", "eine", "einer", "eines", "einem", "einen", "und", "oder",
    "im", "in", "am", "an", "auf", "aus", "bei", "mit", "von", "vom", "zu", "zum", "zur", "für", "fuer", "über",
    "ueber", "nach", "ist", "sind", "wie", "als", "the", "of", "and", "or", "for", "le", "la", "les", "et", "il",
}


class QueryError(ValueError):
    pass


@dataclass
class Term:
    text: str
    field: str | None = None
    phrase: bool = False
    fuzzy: int = 0  # edit distance; 0 = off, -1 = automatic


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

_TOKEN = re.compile(r'\s*(?:(?P<lp>\()|(?P<rp>\))|(?P<sign>[-+]?)(?P<field>[A-Za-zÄÖÜäöü]+):(?=\S)'
                    r'|(?P<q>"[^"]*"?)|(?P<w>[^\s()"]+))')


def tokenize(q: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    pos = 0
    q = q.strip().replace("„", '"').replace("“", '"').replace("”", '"').replace("«", '"').replace("»", '"')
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
            if m.group("sign") == "-":
                out.append(("not", "-"))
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


def _set_field(node: Node | None, name: str) -> None:
    """titel:(A ODER B) -> both words in the title."""
    if isinstance(node, Term):
        node.field = node.field or name
    elif isinstance(node, Not):
        _set_field(node.child, name)
    elif isinstance(node, (And, Or)):
        for c in node.children:
            _set_field(c, name)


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
            if nxt is None:
                return None
            if nxt[0] == "(":
                inner = self.unary()
                _set_field(inner, t[1])
                return inner
            if nxt[0] not in ("word", "phrase"):
                return None
            atom = self.atom()
            _set_field(atom, t[1])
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
            val, fuzzy = m.group(1), int(m.group(2) or -1)
        term = Term(val, fuzzy=fuzzy)
        return Not(term) if neg else term


def _is_stopword(node: Node) -> bool:
    return (isinstance(node, Term) and not node.phrase and not node.field and not node.fuzzy
            and node.text.lower() in STOPWORDS)


def _drop_stopwords(node: Node | None) -> Node | None:
    """Remove small words from AND lists, unless nothing else is left ("die" alone still searches "die")."""
    if isinstance(node, And):
        kept = [_drop_stopwords(c) for c in node.children if not _is_stopword(c)]
        kept = [c for c in kept if c is not None]
        if not kept:
            return node
        return kept[0] if len(kept) == 1 else And(kept)
    if isinstance(node, Or):
        return Or([c for c in (_drop_stopwords(c) for c in node.children) if c is not None])
    if isinstance(node, Not):
        return node
    return node


def parse(q: str) -> Node | None:
    return _drop_stopwords(_Parser(tokenize(q)).parse())


def positive_terms(node: Node | None) -> list[Term]:
    """Terms that are not negated, for highlighting."""
    if node is None:
        return []
    if isinstance(node, Term):
        return [node]
    if isinstance(node, Not):
        return []
    return [t for c in node.children for t in positive_terms(c)]


def compound_base(stem: str) -> str:
    """The part of a stem to look for inside longer words. The stemmer keeps "-ung" on short words (Dämmung ->
    dammung) but drops it in long ones (Wärmedämmung -> warmedamm), so drop it here too."""
    if stem.endswith("ung") and len(stem) - 3 >= COMPOUND_MIN_LEN:
        return stem[:-3]
    return stem


def auto_distance(word: str) -> int:
    """Typos allowed by a bare ~: one for short words, two from 8 letters on."""
    return 2 if len(word) >= 8 else 1


# --- to Tantivy ---------------------------------------------------------------------------------------------------

class Builder:
    def __init__(self, index: tantivy.Index, stem: tantivy.TextAnalyzer, exact: tantivy.TextAnalyzer,
                 project_resolver=None, site_resolver=None, tag_resolver=None) -> None:
        self.index = index
        self.schema = index.schema
        self.stem = stem
        self.exact = exact
        self.project_resolver = project_resolver or (lambda v: [v.lower()])
        # (field, value) -> project numbers whose Grundstück value matches. Without one, site fields match nothing.
        self.site_resolver = site_resolver or (lambda f, v: [])
        # Tag name -> ids of the files with it (modules/tags.py). Without one, tag: matches nothing.
        self.tag_resolver = tag_resolver or (lambda v: [])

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

    def stem_tokens(self, text: str) -> list[str]:
        return [t for t in self.stem.analyze(text) if t]

    def exact_tokens(self, text: str) -> list[str]:
        return [t for t in self.exact.analyze(fold(text)) if t]

    def _match(self, fld: str, toks: list[str]) -> tantivy.Query:
        if not toks:
            return tantivy.Query.empty_query()
        if len(toks) == 1:
            return tantivy.Query.term_query(self.schema, fld, toks[0])
        return tantivy.Query.phrase_query(self.schema, fld, toks)

    def _wildcard(self, fld: str, text: str) -> tantivy.Query:
        # Fold like the index ("Brüst*" -> "bruest*"), keeping * and ? as they are.
        folded = "".join(c if c in "*?" else "".join(self.exact_tokens(c)) or "" for c in fold(text).lower())
        # ? is one letter; ä is stored as "ae", so it may also stand for two.
        rx = "".join(".*" if c == "*" else "(?:ae|oe|ue|ss|.)" if c == "?" else re.escape(c) for c in folded)
        if not folded.strip("*"):
            return tantivy.Query.all_query()  # "*" alone: everything (still filtered by permissions and filters)
        return tantivy.Query.regex_query(self.schema, fld, rx)

    def _fuzzy(self, fld: str, text: str, distance: int) -> tantivy.Query:
        toks = self.exact_tokens(text)
        if len(toks) != 1:
            return self._match(fld, toks)
        d = auto_distance(toks[0]) if distance < 0 else distance
        return tantivy.Query.fuzzy_term_query(self.schema, fld, toks[0], d, True, False)

    def term(self, t: Term) -> tantivy.Query:
        wildcard = not t.phrase and ("*" in t.text or "?" in t.text)
        if t.field and t.field.lower() in SITE_FIELDS:
            values = self.site_resolver(t.field.lower(), t.text)
            return tantivy.Query.term_set_query(self.schema, "project", values or ["__none__"])
        if t.field and t.field.lower() in TAG_FIELDS:
            return tantivy.Query.term_set_query(self.schema, "doc_id", self.tag_resolver(t.text) or ["__none__"])
        if t.field:
            fld = FIELDS.get(t.field)
            if fld is None:  # unknown "VKF:Fluchtweg" -> both words as text
                if t.phrase:
                    return self.term(Term(f"{t.field} {t.text}", phrase=True))
                return self.build(And([Term(t.field), Term(t.text, fuzzy=t.fuzzy)]))
            if fld == "project":
                values = self.project_resolver(t.text)
                return tantivy.Query.term_set_query(self.schema, "project", values or ["__none__"])
            if fld in ("ext", "source"):
                return tantivy.Query.term_query(self.schema, fld, t.text.lower().lstrip("."))
            if fld == "year":
                return self.year_range(t.text)
            if wildcard:
                return self._wildcard(fld + "_exact", t.text)
            if t.fuzzy:
                return self._fuzzy(fld + "_exact", t.text, t.fuzzy)
            if t.phrase:
                return self._match(fld + "_exact", self.exact_tokens(t.text))
            return self.words(t.text, ((fld, 1.0),), fld + "_exact")
        if wildcard:
            return self._wildcard("exact", t.text)
        if t.fuzzy:
            return self._fuzzy("exact", t.text, t.fuzzy)
        if t.phrase:
            return self._match("exact", self.exact_tokens(t.text))
        return self.words(t.text, STEMMED_DEFAULT, "exact")

    def words(self, text: str, fields: tuple[tuple[str, float], ...], exact_field: str) -> tantivy.Query:
        """A plain word (or a word like "1.00" that the tokenizer splits): German forms, other spellings, compounds.
        The best of these counts (disjunction max), so a word in the title still beats a word only in the text."""
        stems = self.stem_tokens(text)
        subs = [tantivy.Query.boost_query(self._match(f, stems), b) for f, b in fields]
        subs.append(tantivy.Query.boost_query(self._match(exact_field, self.exact_tokens(text)), SPELLING_WEIGHT))
        base = compound_base(stems[0]) if len(stems) == 1 else ""
        if len(base) >= COMPOUND_MIN_LEN and base.isalpha():
            # Geländer -> stem "geland" also inside "gelanderhoh" (Geländerhöhe) and "glasgeland" (Glasgeländer).
            rx = ".*" + re.escape(base) + ".*"
            for f, b in fields:
                subs.append(tantivy.Query.boost_query(tantivy.Query.regex_query(self.schema, f, rx), b * COMPOUND_WEIGHT))
        return tantivy.Query.disjunction_max_query(subs, 0.1)

    def year_range(self, text: str) -> tantivy.Query:
        m = re.fullmatch(r"(\d{4})(?:\s*-\s*(\d{4}))?", text.strip())
        if not m:
            raise QueryError("jahr: erwartet z. B. 2023 oder 2020-2023")
        lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
        return tantivy.Query.range_query(self.schema, "mtime", tantivy.FieldType.Date,
                                         datetime(lo, 1, 1, tzinfo=UTC), datetime(hi + 1, 1, 1, tzinfo=UTC), True, False)
