"""The search index: Tantivy (MIT), embedded in the server process, stored in DOSSRA_DATA_DIR/index.

One index document per page (PDF page, slide, sheet), so a hit can name its page. Norm register entries are indexed
too (kind "norm"): from register fields and office notes, plus one entry per page of the full text when "Volltext im
Index" is on for the entry (modules/grundlagen.py). Every document carries the groups that may see it;
every search filters on the searcher's groups (core/access.py), so a file the NAS hides is never returned.

One writer per process (Tantivy locks the index): the server runs the workers in-process, so that is the server.
"""

from __future__ import annotations

import logging
import threading
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import tantivy

from ..core.access import EVERYONE

log = logging.getLogger("dossra.index")

SCHEMA_VERSION = 4  # 2: NFC text, exact fields folded (ä -> ae, ß -> ss, é -> e); 3: relpath for search exclusions;
# 4: folder, folders ("Nur in" a folder, Idee 7)

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue"})


def clean(text: str) -> str:
    """NFC form, so that umlauts from macOS file names (NFD: o + combining mark) are one letter, and no soft hyphens."""
    return unicodedata.normalize("NFC", text or "").replace("\u00ad", "")


def fold(text: str) -> str:
    """Spelling-neutral form for the exact fields: Ausführung and Ausfuehrung, Strasse and Straße are the same word.
    The exact analyzer then lowercases and folds the rest (ß -> ss, é -> e). Used for indexing and for queries."""
    return clean(text).translate(_UMLAUTS)


def path_key(path: str) -> str:
    """A file's whole path as one lowercase, folded term ("99_Archiv/Wettbewerbe/Abgabe.pdf" ->
    "99_archiv/wettbewerbe/abgabe.pdf"), for the ``relpath`` field that search exclusion rules match with a regex
    (modules/exclusions.py). Backslashes become slashes."""
    return fold(path).replace("\\", "/").lower().strip("/")


def folder_and_parents(path: str) -> list[str]:
    """"A/B/C" -> ["A", "A/B", "A/B/C"]; the source root "" -> []."""
    parts = [x for x in path.split("/") if x]
    return ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]


def _analyzers() -> tuple[tantivy.TextAnalyzer, tantivy.TextAnalyzer]:
    """stem: German word forms (Häuser -> haus; the Snowball stemmer also maps ae/oe/ue to ä/ö/ü).
    exact: whole words only, lowercased and folded; feed it fold(text)."""
    stem = (tantivy.TextAnalyzerBuilder(tantivy.Tokenizer.simple()).filter(tantivy.Filter.remove_long(60))
            .filter(tantivy.Filter.lowercase()).filter(tantivy.Filter.stemmer("german")).build())
    exact = (tantivy.TextAnalyzerBuilder(tantivy.Tokenizer.simple()).filter(tantivy.Filter.remove_long(60))
             .filter(tantivy.Filter.lowercase()).filter(tantivy.Filter.ascii_fold()).build())
    return stem, exact


def _schema() -> tantivy.Schema:
    sb = tantivy.SchemaBuilder()
    sb.add_text_field("key", stored=True, tokenizer_name="raw")
    sb.add_text_field("kind", stored=True, tokenizer_name="raw")
    sb.add_text_field("doc_id", stored=True, tokenizer_name="raw")
    sb.add_text_field("source", stored=True, tokenizer_name="raw")
    sb.add_integer_field("page", stored=True, indexed=True)
    sb.add_text_field("page_label", stored=True, tokenizer_name="raw")
    for f in ("title", "name", "path"):
        sb.add_text_field(f, stored=True, tokenizer_name="de")
        sb.add_text_field(f + "_exact", stored=False, tokenizer_name="exact")
    sb.add_text_field("content", stored=True, tokenizer_name="de")
    sb.add_text_field("content_exact", stored=False, tokenizer_name="exact")
    sb.add_text_field("exact", stored=False, tokenizer_name="exact")  # title + name + path + content, for phrases
    sb.add_text_field("ext", stored=True, tokenizer_name="raw")
    sb.add_text_field("relpath", stored=False, tokenizer_name="raw")  # path_key(rel_path), files only
    # A file's folder as one term, and that folder with every folder above it: "Nur in" a folder, with or without
    # its subfolders (folder browser, Idee 7).
    sb.add_text_field("folder", stored=False, tokenizer_name="raw")
    sb.add_text_field("folders", stored=False, tokenizer_name="raw")
    sb.add_text_field("project", stored=True, tokenizer_name="raw")
    sb.add_text_field("groups", stored=True, tokenizer_name="raw")
    sb.add_date_field("mtime", stored=True, indexed=True, fast=True)
    return sb.build()


@dataclass
class IndexDoc:
    key: str
    kind: str  # file | norm
    doc_id: str
    title: str
    name: str
    path: str
    content: str
    groups: list[str]
    mtime: datetime
    page: int = 0
    page_label: str = ""
    ext: str = ""
    source: str = ""
    projects: list[str] | None = None
    rel_path: str = ""  # files: the path in the source with the file name, for search exclusion rules


class SearchIndex:
    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.directory = directory
        self.stem, self.exact = _analyzers()
        self.schema = _schema()
        version_file = directory / "schema_version"
        # True when the index was emptied for a new schema: run the "index.rebuild" job to fill it again.
        # An index without a version file was written before versions were tracked: treat it as outdated too.
        if version_file.exists():
            self.needs_rebuild = version_file.read_text().strip() != str(SCHEMA_VERSION)
        else:
            self.needs_rebuild = (directory / "meta.json").exists()
        if self.needs_rebuild:
            for p in directory.iterdir():  # schema changed: rebuild from the database (modules/indexing.py)
                if p.is_file():
                    p.unlink()
        self.index = tantivy.Index(self.schema, path=str(directory), reuse=True)
        version_file.write_text(str(SCHEMA_VERSION))
        self.index.register_tokenizer("de", self.stem)
        self.index.register_tokenizer("exact", self.exact)
        self._writer: tantivy.IndexWriter | None = None
        self._lock = threading.RLock()

    @property
    def writer(self) -> tantivy.IndexWriter:
        if self._writer is None:
            self._writer = self.index.writer(heap_size=64_000_000, num_threads=1)
        return self._writer

    def _doc(self, d: IndexDoc) -> tantivy.Document:
        doc = tantivy.Document()
        doc.add_text("key", d.key)
        doc.add_text("kind", d.kind)
        doc.add_text("doc_id", d.doc_id)
        doc.add_text("source", d.source)
        doc.add_integer("page", d.page)
        doc.add_text("page_label", d.page_label)
        title, name, path, content = clean(d.title), clean(d.name), clean(d.path), clean(d.content)
        for f, v in (("title", title), ("name", name), ("path", path)):
            doc.add_text(f, v)
            doc.add_text(f + "_exact", fold(v))
        doc.add_text("content", content)
        doc.add_text("content_exact", fold(content))
        doc.add_text("exact", fold("\n".join((title, name, path, content))))
        doc.add_text("ext", d.ext)
        if d.rel_path:
            doc.add_text("relpath", path_key(d.rel_path))
        if d.kind == "file":
            doc.add_text("folder", path)
            for f in folder_and_parents(path):
                doc.add_text("folders", f)
        for p in d.projects or []:
            doc.add_text("project", p)
        for g in d.groups or []:
            doc.add_text("groups", g)
        doc.add_date("mtime", d.mtime)
        return doc

    def replace_document(self, doc_id: str, pages: list[IndexDoc]) -> None:
        """Replace every index entry of one document (all its pages) and commit."""
        with self._lock:
            self.writer.delete_documents_by_term("doc_id", doc_id)
            for p in pages:
                self.writer.add_document(self._doc(p))
            self.writer.commit()
        self.index.reload()

    def replace_many(self, items: dict[str, list[IndexDoc]]) -> None:
        with self._lock:
            for doc_id, pages in items.items():
                self.writer.delete_documents_by_term("doc_id", doc_id)
                for p in pages:
                    self.writer.add_document(self._doc(p))
            self.writer.commit()
        self.index.reload()

    def delete_document(self, doc_id: str) -> None:
        with self._lock:
            self.writer.delete_documents_by_term("doc_id", doc_id)
            self.writer.commit()
        self.index.reload()

    def delete_kind(self, kind: str) -> None:
        with self._lock:
            self.writer.delete_documents_by_term("kind", kind)
            self.writer.commit()
        self.index.reload()

    def clear(self) -> None:
        with self._lock:
            self.writer.delete_all_documents()
            self.writer.commit()
        self.index.reload()

    def searcher(self) -> tantivy.Searcher:
        self.index.reload()
        return self.index.searcher()

    def visibility_filter(self, groups: list[str]) -> tantivy.Query:
        return tantivy.Query.term_set_query(self.schema, "groups", sorted(set(groups) | {EVERYONE}))

    def num_docs(self) -> int:
        return self.searcher().num_docs


_INDEX: SearchIndex | None = None
_INDEX_LOCK = threading.Lock()


def get_index() -> SearchIndex:
    global _INDEX
    with _INDEX_LOCK:
        if _INDEX is None:
            from ..core.config import get_settings

            _INDEX = SearchIndex(get_settings().index_dir)
        return _INDEX


def reset_index() -> None:
    global _INDEX
    with _INDEX_LOCK:
        _INDEX = None
