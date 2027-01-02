"""Search: parse the query, filter by the searcher's groups, group page hits into documents, add snippets."""

from __future__ import annotations

import html
import re
import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import tantivy

from ..modules import exclusions
from .index import SearchIndex, clean, fold
from .query import Builder, Node, QueryError, Term, parse, positive_terms
from .question import any_of

MAX_NORMS = 20  # register entries in one answer; "Alle" shows the best few, the tab Normen all of them
MAX_PAGE_HITS = 1000  # page hits considered per search; grouped into documents


@dataclass
class Hit:
    doc_id: str
    kind: str
    title: str
    name: str
    path: str
    ext: str
    page: int
    page_label: str
    snippet: str
    score: float
    mtime: datetime | None
    projects: list[str]
    pages: list[str] = field(default_factory=list)
    # False for a file found only by name or folder because its text was not read (not yet, error, too big, no text).
    has_text: bool = True
    # For the relevance meter on a result card: how many page entries of the file matched ("12 Stellen"), and how
    # many of the search words were found in it ("beide Begriffe", "1 von 2 Begriffen").
    places: int = 1
    words_found: int = 0
    words: int = 0
    # `score` is the relevance 0-1000 (see TIERS); `bm25` is the search engine's own score, used to break ties.
    bm25: float = 0.0
    # Identical files that also match, folded into this hit (ids, oldest first).
    copies: list[str] = field(default_factory=list)


@dataclass
class SearchResult:
    query: str
    total_documents: int
    total_pages: int
    hits: list[Hit]
    norms: list[Hit]
    took_ms: int
    error: str | None = None
    # Matching files per extension, over all matches (not just this page): counts for the "Art" filter menu.
    ext_counts: dict[str, int] = field(default_factory=dict)
    # Matching files per project number, over all matches: the project cards among the results.
    project_counts: dict[str, int] = field(default_factory=dict)
    # Files that match but were hidden by search exclusion rules (System › Ausschlüsse), and the rules that hid them.
    hidden: int = 0
    hidden_by: list[str] = field(default_factory=list)
    # For the filter menus: per field (ext, source, project) every value found and its number of files, each field
    # counted without its own filter so another value can be added. None instead of a number: too many hits to count.
    choices: dict[str, dict[str, int | None]] = field(default_factory=dict)


@dataclass
class PageHit:
    """One page with some of the words, from Searcher.pages()."""

    doc_id: str
    page: int
    words_found: int
    score: float
    projects: list[str]


def word_keys(terms: list[Term]) -> list[str]:
    """The search words as loose keys for "is this word in the text": folded, lowercase, without * and without the
    last letters (Holzelementbau also counts in "Holzelemente")."""
    keys = []
    for t in terms:
        w = fold(t.text).lower().replace("*", "").strip()
        if w:  # a phrase ("TEST 901") stays whole
            keys.append(w if " " in w else w[: max(4, len(w) - 3)])
    return list(dict.fromkeys(keys))


# Relevance 0-1000 (Mike): where a search word is found counts most, then how often. Per word: in the text
# 500 + up to 150 for more places, in the file name or title 200 + up to 50, in the folder path 80 + up to 20.
# A file's score is the average over the search words. So a word in the text always beats one only in the name,
# and one in the name always beats one only in the path; finding all words beats finding some.
TIERS = (("content", 500, 150), ("name", 200, 50), ("path", 80, 20))
OFTEN = 10  # this many places earn the full extra points


def _counts(doc: tantivy.Document, keys: list[str]) -> dict[str, list[int]]:
    """How often each search word occurs in this index entry's text, file name (and title) and folder path."""
    texts = {
        "content": _plain(str(_first(doc, "content", ""))),
        "name": _plain(f"{_first(doc, 'title', '')} {_first(doc, 'name', '')}"),
        "path": _plain(str(_first(doc, "path", ""))),
    }
    return {f: [t.count(k) for k in keys] for f, t in texts.items()}


def _plain(text_: str) -> str:
    """Folded, lowercase, with _ - . / as spaces, so "TEST 901" is found in TEST_901_Brandschutz.pdf."""
    return re.sub(r"[_\-./\\\s]+", " ", fold(text_).lower())


def _add(total: dict[str, list[int]], more: dict[str, list[int]]) -> None:
    """Another page of the same file: text places add up; name and path are the same on every page."""
    total["content"] = [a + b for a, b in zip(total["content"], more["content"], strict=True)]


def relevance(counts: dict[str, list[int]]) -> int:
    """0-1000 from the counts of _counts() (see TIERS)."""
    words = len(counts["content"])
    if not words:
        return 0
    total = 0.0
    for i in range(words):
        for f, base, extra in TIERS:
            n = counts[f][i]
            if n:
                total += base + extra * min(n, OFTEN) / OFTEN
    return round(total / words)


def _count(pairs: Iterable[tuple[str, str]]) -> dict[str, int]:
    """Files per value (file type, project ...) from (value, file) pairs; a pair that comes twice counts once. With
    the original's id as the file, identical files count once per value: as many as the filter on it would show."""
    return dict(Counter(value for value, _file in set(pairs)))


def _first(doc: tantivy.Document, f: str, default=None):
    v = doc.get_first(f)
    return default if v is None else v


def _loose(word: str) -> str:
    """Regex for a word in any spelling: ae matches ä, ss matches ß (the text keeps its own spelling)."""
    rx = re.escape(fold(word).lower())
    for plain, uml in (("ae", "ä"), ("oe", "ö"), ("ue", "ü"), ("ss", "ß")):
        rx = rx.replace(plain, f"(?:{plain}|{uml})")
    return rx


def _fallback_snippet(text_: str, terms: list[Term], n: int = 220) -> str:
    """When the highlighter has nothing (phrase, wildcard, compound or spelling hits), show the text around the first
    matching word and mark the matches."""
    words = [w for t in terms for w in re.split(r"[\s*?~]+", t.text) if len(w) >= 2]
    patterns = [re.compile(r"\w*" + _loose(w) + r"\w*", re.IGNORECASE) for w in words]  # whole words: compounds too
    pos = -1
    for rx in patterns:
        if m := rx.search(text_):
            pos = m.start()
            break
    start = max(0, pos - n // 3) if pos >= 0 else 0
    if start:  # start at a word boundary
        space = text_.find(" ", start, start + 30)
        start = space + 1 if space >= 0 else start
    frag = text_[start:start + n]
    out = html.escape(frag)
    if patterns:
        both = re.compile("|".join(f"(?:{rx.pattern})" for rx in patterns), re.IGNORECASE)
        out = both.sub(lambda m: f"<b>{m.group(0)}</b>", out)
    return ("… " if start else "") + out + (" …" if start + n < len(text_) else "")


class Searcher:
    def __init__(self, index: SearchIndex, project_resolver: Callable[[str], list[str]] | None = None,
                 site_resolver: Callable[[str, str], list[str]] | None = None,
                 tag_resolver: Callable[[str], list[str]] | None = None,
                 copies_of: Callable[[list[str]], dict[str, str]] | None = None) -> None:
        """`copies_of` tells which of some files are copies of another one of them (modules/duplicates.py): search()
        then shows and counts identical files once. Without it every file is its own hit."""
        self.index = index
        self.copies_of = copies_of or (lambda ids: {})
        self.builder = Builder(index.index, index.stem, index.exact, project_resolver, site_resolver, tag_resolver)

    def _highlight_query(self, node: Node | None) -> tantivy.Query | None:
        subs = []
        for t in positive_terms(node):
            if t.field and t.field not in ("inhalt", "text", "content"):
                continue  # projekt:, typ:, titel: ... are not in the text
            toks = [x for x in self.index.stem.analyze(t.text.replace("*", "").replace("?", "")) if x]
            for tok in toks:
                subs.append((tantivy.Occur.Should, tantivy.Query.term_query(self.index.schema, "content", tok)))
        return tantivy.Query.boolean_query(subs) if subs else None

    def _filters(self, text_query: tantivy.Query, groups: list[str], project_numbers: list[str] | None,
                 hidden_projects: list[str] | None, sources: list[str] | None, year: str | None, folder: str | None,
                 subfolders: bool, only_docs: list[str] | None = None) -> list[tuple[tantivy.Occur, tantivy.Query]]:
        """What every file hit must fulfil: the words, the person's NAS groups and projects, and the page's filters
        (without the file type, see _ext_filter). Raises QueryError for a bad year."""
        filters: list[tuple[tantivy.Occur, tantivy.Query]] = [
            (tantivy.Occur.Must, text_query),
            (tantivy.Occur.Must, self.index.visibility_filter(groups)),
        ]
        if project_numbers is not None:
            filters.append((tantivy.Occur.Must, tantivy.Query.term_set_query(
                self.index.schema, "project", project_numbers or ["__none__"])))
        if hidden_projects:
            filters.append((tantivy.Occur.MustNot, tantivy.Query.term_set_query(
                self.index.schema, "project", hidden_projects)))
        if sources:
            filters.append((tantivy.Occur.Must, tantivy.Query.term_set_query(
                self.index.schema, "source", [x.lower() for x in sources])))
        if folder and folder.strip("/"):  # the source root needs no filter
            filters.append((tantivy.Occur.Must, tantivy.Query.term_query(
                self.index.schema, "folders" if subfolders else "folder", clean(folder).strip("/"))))
        if only_docs is not None:
            filters.append((tantivy.Occur.Must, tantivy.Query.term_set_query(
                self.index.schema, "doc_id", only_docs or ["__none__"])))
        if year:
            filters.append((tantivy.Occur.Must, self.builder.year_range(year)))
        return filters

    def _ext_filter(self, ext: list[str] | None) -> tuple[tantivy.Occur, tantivy.Query] | None:
        if not ext:
            return None
        return tantivy.Occur.Must, tantivy.Query.term_set_query(self.index.schema, "ext", [e.lower() for e in ext])

    def pages(self, words: list[str], *, kind: str, groups: list[str], project_numbers: list[str] | None = None,
              hidden_projects: list[str] | None = None, ext: list[str] | None = None, sources: list[str] | None = None,
              year: str | None = None, folder: str | None = None, subfolders: bool = True,
              only_docs: list[str] | None = None, exclude: list[dict] | None = None, limit: int = 60) -> list[PageHit]:
        """Single pages that contain any of the words in their text, best first: pages with more of the words, then
        the search engine's score. For AI answers (modules/ai_answers.py). Same filters as search(); for ``kind``
        "norm" only the groups apply, as there."""
        if not words:
            return []
        text_query = self.builder.build(any_of(words))
        is_kind = (tantivy.Occur.Must, tantivy.Query.term_query(self.index.schema, "kind", kind))
        if kind == "norm":
            parts = [(tantivy.Occur.Must, text_query), (tantivy.Occur.Must, self.index.visibility_filter(groups))]
        else:
            try:
                parts = self._filters(text_query, groups, project_numbers, hidden_projects, sources, year, folder, subfolders,
                                      only_docs)
            except QueryError:
                return []
            if (ext_filter := self._ext_filter(ext)) is not None:
                parts.append(ext_filter)
            parts += [(tantivy.Occur.MustNot, exclusions.query(self.index, r))
                      for r in exclusions.applying(self.index, exclude or [], words)]
        searcher = self.index.searcher()
        keys = word_keys([Term(w, phrase=" " in w) for w in words])
        out = []
        for score, addr in searcher.search(tantivy.Query.boolean_query([*parts, is_kind]), limit * 5).hits:
            d = searcher.doc(addr)
            counts = _counts(d, keys)
            if int(_first(d, "page", 0) or 0) <= 0 or not any(counts["content"]):
                continue  # found by name or folder only: nothing on the page to answer from
            found = sum(1 for i in range(len(keys)) if any(counts[f][i] for f in counts))
            out.append(PageHit(_first(d, "doc_id", ""), int(_first(d, "page", 0)), found, float(score),
                               d.to_dict().get("project", [])))
        out.sort(key=lambda h: (-h.words_found, -h.score))
        return out[:limit]

    def search(self, q: str, *, groups: list[str], project_numbers: list[str] | None = None,
               hidden_projects: list[str] | None = None, ext: list[str] | None = None,
               sources: list[str] | None = None, year: str | None = None, offset: int = 0,
               limit: int = 20, with_norms: bool = True, newest_first: bool = False,
               exclude: list[dict] | None = None, folder: str | None = None, subfolders: bool = True,
               only_docs: list[str] | None = None, with_choices: bool = False) -> SearchResult:
        """`sources` (source ids) and `year` ("2023" or "2020-2023", file date) narrow the file hits like `ext`;
        they do not apply to norms. `exclude` are the search exclusion rules (modules/exclusions.py): those that
        apply to this search's words are left out of the file hits, and counted in `hidden`. `folder` (a path below
        the source root, used with one source) keeps only files in that folder, and in its subfolders unless
        `subfolders` is False; with a folder there are no norms. `only_docs` (file ids, for the tag filter)
        keeps only these files, also without norms. `with_choices` also
        fills SearchResult.choices for the filter menus."""
        t0 = time.monotonic()
        node = parse(q)
        if node is None:
            return SearchResult(q, 0, 0, [], [], 0)
        try:
            text_query = self.builder.build(node)
        except (QueryError, ValueError) as exc:
            return SearchResult(q, 0, 0, [], [], 0, error=str(exc))
        try:
            filters = self._filters(text_query, groups, project_numbers, hidden_projects, sources, year, folder, subfolders,
                                    only_docs)
        except QueryError as exc:
            return SearchResult(q, 0, 0, [], [], 0, error=str(exc))
        if (folder and folder.strip("/")) or only_docs is not None:
            with_norms = False
        ext_filter = self._ext_filter(ext)
        searcher = self.index.searcher()
        hl = self._highlight_query(node)
        snip = tantivy.SnippetGenerator.create(searcher, hl, self.index.schema, "content") if hl else None
        if snip:
            snip.set_max_num_chars(240)
        terms = positive_terms(node)

        is_file = (tantivy.Occur.Must, tantivy.Query.term_query(self.index.schema, "kind", "file"))
        rules = exclusions.applying(self.index, exclude or [], [t.text for t in terms])
        hidden, hidden_by, left_out = 0, [], []
        if rules:
            # Count what the rules hide (files that match everything else), then leave it out.
            base = filters + [is_file] + ([ext_filter] if ext_filter else [])
            seen: set[str] = set()
            for r in rules:
                ids = self._doc_ids(searcher, tantivy.Query.boolean_query(
                    base + [(tantivy.Occur.Must, exclusions.query(self.index, r))]))
                if ids:
                    hidden_by.append(exclusions.label(r))
                    seen |= ids
            hidden = len(seen)
            left_out = [(tantivy.Occur.MustNot, exclusions.query(self.index, r)) for r in rules]
            filters += left_out
        file_q = tantivy.Query.boolean_query(filters + [is_file] + ([ext_filter] if ext_filter else []))
        star_only = not q.strip().strip("*").strip()
        if star_only or newest_first:  # "*" alone has nothing to rank by: newest first
            res = searcher.search(file_q, MAX_PAGE_HITS, count=True, order_by_field="mtime", order=tantivy.Order.Desc)
        else:
            res = searcher.search(file_q, MAX_PAGE_HITS, count=True)
        grouped: dict[str, Hit] = {}
        found: dict[str, dict[str, list[int]]] = {}
        order: list[str] = []
        keys = [] if star_only else word_keys(terms)
        for score, addr in res.hits:
            d = searcher.doc(addr)
            did = _first(d, "doc_id", "")
            label = _first(d, "page_label", "")
            if did in grouped:
                grouped[did].places += 1
                if label and len(grouped[did].pages) < 8:
                    grouped[did].pages.append(label)
                _add(found[did], _counts(d, keys))
                continue
            order.append(did)
            grouped[did] = self._hit(d, score, snip, terms, label)
            found[did] = _counts(d, keys)
        for did in order:
            h = grouped[did]
            c = found[did]
            h.words = len(keys)
            h.words_found = sum(1 for i in range(len(keys)) if any(c[f][i] for f in c))
            h.bm25, h.score = h.score, relevance(c)
        copies = self.copies_of(order)
        ext_counts = _count((grouped[i].ext, copies.get(i, i)) for i in order)
        project_counts = _count((n, copies.get(i, i)) for i in order for n in grouped[i].projects)
        for copy, original in copies.items():
            h = grouped[original]
            h.copies.append(copy)
            if not (star_only or newest_first):  # a copy with a better name or folder must not lose its place
                h.score, h.bm25 = max((h.score, h.bm25), (grouped[copy].score, grouped[copy].bm25))
        order = [i for i in order if i not in copies]
        if ext_filter:
            # The tabs show what each kind would bring, so count without the type filter.
            ext_counts, project_counts = self._counts_of_all(searcher, tantivy.Query.boolean_query(filters + [is_file]))
        choices = {}
        if with_choices:
            base = self._filters(text_query, groups, None, hidden_projects, None, year, folder, subfolders,
                                 only_docs)
            choices = self._choices(searcher, base + [is_file] + left_out,
                                    {"ext": [e.lower() for e in ext or []], "source": [x.lower() for x in sources or []],
                                     "project": project_numbers or []})
        # Best relevance first (text, then name, then path; more places count); the search engine's own score breaks ties.
        if not newest_first:
            order.sort(key=lambda i: (-grouped[i].score, -grouped[i].bm25))
        page_ids = order[offset:offset + limit]

        norms: list[Hit] = []
        # "*" alone lists files (e.g. everything in one source); every norm would match too, which is just noise.
        if with_norms and offset == 0 and not star_only:
            norm_q = tantivy.Query.boolean_query([
                (tantivy.Occur.Must, text_query),
                (tantivy.Occur.Must, self.index.visibility_filter(groups)),
                (tantivy.Occur.Must, tantivy.Query.term_query(self.index.schema, "kind", "norm"))])
            # An entry with its full text in the index has one entry per page: show the entry once, at its best
            # matching page if any page matches (so the answer can cite "VKF-BSR 16-15, S. 7"), ranked by the best
            # relevance of all its entries.
            best: dict[str, Hit] = {}
            page_hit: dict[str, Hit] = {}
            for score, addr in searcher.search(norm_q, 40).hits:
                d = searcher.doc(addr)
                n = self._hit(d, score, snip, terms, _first(d, "page_label", ""))
                n.bm25, n.score = n.score, relevance(_counts(d, word_keys(terms)))
                key = (n.score, n.bm25)
                if n.doc_id not in best or key > (best[n.doc_id].score, best[n.doc_id].bm25):
                    best[n.doc_id] = n
                if n.page > 0 and (n.doc_id not in page_hit or key > (page_hit[n.doc_id].score, page_hit[n.doc_id].bm25)):
                    page_hit[n.doc_id] = n
            for did, top in best.items():
                n = page_hit.get(did, top)
                n.score, n.bm25 = top.score, top.bm25
                norms.append(n)
            norms.sort(key=lambda n: (-n.score, -n.bm25))
            norms = norms[:MAX_NORMS]
        return SearchResult(q, len(order), res.count or 0, [grouped[i] for i in page_ids], norms,
                            int((time.monotonic() - t0) * 1000), ext_counts=ext_counts,
                            project_counts=project_counts, hidden=hidden, hidden_by=hidden_by, choices=choices)

    def _choices(self, searcher, base: list, chosen: dict[str, list[str]]) -> dict[str, dict[str, int | None]]:
        """SearchResult.choices. `base` is the search without the filters in `chosen` (index field -> its values)."""
        res = searcher.search(tantivy.Query.boolean_query(base), MAX_PAGE_HITS, count=True)
        out: dict[str, dict[str, int | None]] = {}
        if (res.count or 0) <= MAX_PAGE_HITS:
            files = {}
            for _score, addr in res.hits:
                d = searcher.doc(addr).to_dict()
                files.setdefault(d["doc_id"][0], {f: d.get(f, []) for f in chosen})
            copies = self.copies_of(list(files))
            for f in chosen:
                others = {o: set(v) for o, v in chosen.items() if o != f and v}
                out[f] = _count((v, copies.get(i, i)) for i, x in files.items()
                                if all(w.intersection(x[o]) for o, w in others.items()) for v in x[f])
            return out
        # More pages than a search reads: ask the index which values occur. It counts pages, not files: no number.
        for f in chosen:
            rest = base + [self._any_of(o, v) for o, v in chosen.items() if o != f and v]
            terms = searcher.terms_with_prefix(f, "", filter_query=tantivy.Query.boolean_query(rest))
            out[f] = {value: None for value, pages in terms if pages}
        return out

    def in_index(self, *, groups: list[str], hidden_projects: list[str] | None = None,
                 exclude: list[dict] | None = None) -> dict[str, set[str]]:
        """What this person's files in the index have, whatever is searched: every file ending ("ext") and project
        number ("project")."""
        rules = exclusions.applying(self.index, exclude or [], [])
        query = tantivy.Query.boolean_query([
            *self._filters(tantivy.Query.all_query(), groups, None, hidden_projects, None, None, None, True),
            (tantivy.Occur.Must, tantivy.Query.term_query(self.index.schema, "kind", "file")),
            *((tantivy.Occur.MustNot, exclusions.query(self.index, r)) for r in rules)])
        searcher = self.index.searcher()
        return {f: {value for value, pages in searcher.terms_with_prefix(f, "", filter_query=query) if value and pages}
                for f in ("ext", "project")}

    def _any_of(self, field_name: str, values: list[str]) -> tuple[tantivy.Occur, tantivy.Query]:
        return tantivy.Occur.Must, tantivy.Query.term_set_query(self.index.schema, field_name, values)

    def _doc_ids(self, searcher, query) -> set[str]:
        return {_first(searcher.doc(addr), "doc_id", "") for _s, addr in searcher.search(query, MAX_PAGE_HITS).hits}

    def _counts_of_all(self, searcher, query) -> tuple[dict[str, int], dict[str, int]]:
        """Matching files per extension and per project (each file once, identical files together)."""
        seen = {}
        for _score, addr in searcher.search(query, MAX_PAGE_HITS).hits:
            d = searcher.doc(addr)
            seen.setdefault(_first(d, "doc_id", ""), d)
        copies = self.copies_of(list(seen))
        return (_count((_first(d, "ext", ""), copies.get(i, i)) for i, d in seen.items()),
                _count((n, copies.get(i, i)) for i, d in seen.items() for n in d.to_dict().get("project", [])))

    def count_files(self, q: str, *, groups: list[str], hidden_projects: list[str] | None = None) -> int:
        """How many files (not pages) this person can see match `q`. Cheaper than search(): no snippets, no ranking.
        Used by Grundlagen for "Zitiert in" on every row."""
        node = parse(q)
        if node is None:
            return 0
        try:
            text_query = self.builder.build(node)
        except (QueryError, ValueError):
            return 0
        parts = [(tantivy.Occur.Must, text_query), (tantivy.Occur.Must, self.index.visibility_filter(groups)),
                 (tantivy.Occur.Must, tantivy.Query.term_query(self.index.schema, "kind", "file"))]
        if hidden_projects:
            parts.append((tantivy.Occur.MustNot, tantivy.Query.term_set_query(
                self.index.schema, "project", hidden_projects)))
        searcher = self.index.searcher()
        res = searcher.search(tantivy.Query.boolean_query(parts), MAX_PAGE_HITS)
        return len({_first(searcher.doc(addr), "doc_id", "") for _score, addr in res.hits})

    def _hit(self, d: tantivy.Document, score: float, snip, terms: list[Term], label: str) -> Hit:
        content = _first(d, "content", "")
        snippet = ""
        if snip is not None:
            s = snip.snippet_from_doc(d)
            snippet = s.to_html() if s.highlighted() else ""  # no marked word: use the fallback below
        if not snippet and content:
            snippet = _fallback_snippet(content, terms)
        mt = _first(d, "mtime")
        if isinstance(mt, datetime) and mt.tzinfo is None:
            mt = mt.replace(tzinfo=UTC)
        return Hit(doc_id=_first(d, "doc_id", ""), kind=_first(d, "kind", "file"), title=_first(d, "title", ""),
                   name=_first(d, "name", ""), path=_first(d, "path", ""), ext=_first(d, "ext", ""),
                   page=int(_first(d, "page", 0) or 0), page_label=label, snippet=snippet, score=float(score),
                   mtime=mt, projects=d.to_dict().get("project", []), pages=[label] if label else [],
                   has_text=bool(content) or int(_first(d, "page", 0) or 0) > 0)
