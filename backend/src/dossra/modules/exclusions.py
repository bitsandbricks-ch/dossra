"""System › Ausschlüsse: office-wide rules that keep files out of search results.

A rule names what to hide and when:

- **kind** ``ordner`` (a folder with all its subfolders), ``name`` (a file name pattern with ``*`` and ``?``),
  ``typ`` (file endings, e.g. "bak tmp") or ``datei`` (one file, by its path in the source);
- **source**: one source id, or none for all sources;
- **words**: empty means "always" (never in search). With words, the files are hidden only when the search contains
  one of them, in any word form ("Offerten" counts as "Offerte").

Rules are applied when searching (search/service.py adds them as MustNot clauses), never when indexing: the files
stay in the index, a new or changed rule works at once, and switching a rule off brings the files back. Rules only
narrow results: what the NAS hides stays hidden (the group filter is applied in any case). Norms are never affected,
and the folder browser (Dateien) still lists the files.

Stored as one JSON value in ``app_setting`` under the key "search_exclusions": ``{"rules": [...]}``.

To add a kind: add it to KINDS, give it a branch in ``path_regex`` (or ``query``), add its German label to
web/src/pages/admin/ExclusionsPage.tsx, and test it in tests/test_exclusions.py.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

import tantivy
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.access import may_see
from ..core.models import AppSetting, Document
from ..search.index import SearchIndex, path_key

KEY = "search_exclusions"
KINDS = ("ordner", "name", "typ", "datei")
LABELS = {"ordner": "Ordner", "name": "Dateiname", "typ": "Dateityp", "datei": "Datei"}
MAX_WORDS = 20
EXAMPLES = 3


# --- storage ------------------------------------------------------------------------------------------------------

def rules(s: Session) -> list[dict[str, Any]]:
    row = s.get(AppSetting, KEY)
    return list((row.value or {}).get("rules", [])) if row else []


def _store(s: Session, items: list[dict[str, Any]], actor_id: Any) -> None:
    row = s.get(AppSetting, KEY)
    if row is None:
        row = AppSetting(key=KEY)
        s.add(row)
    row.value = {"rules": items}
    row.updated_by = uuid.UUID(str(actor_id)) if actor_id else None
    s.flush()


def clean_rule(data: dict[str, Any]) -> dict[str, Any]:
    """Check and normalise a rule from the web form. Raises ValueError with a German message."""
    kind = str(data.get("kind") or "")
    if kind not in KINDS:
        raise ValueError("Unbekannte Art: Ordner, Dateiname, Dateityp oder Datei.")
    pattern = str(data.get("pattern") or "").strip().replace("\\", "/")
    if kind in ("ordner", "datei"):
        pattern = pattern.strip("/")
    if kind == "typ":
        pattern = " ".join(e.lower().lstrip(".") for e in re.split(r"[\s,;]+", pattern) if e.strip(". "))
    if not pattern or (kind == "name" and not pattern.strip("*?")):
        raise ValueError("Bitte ein Muster angeben.")
    if len(pattern) > 500:
        raise ValueError("Das Muster ist zu lang.")
    words = []
    for w in data.get("words") or []:
        w = str(w).strip()
        if w and w.lower() not in (x.lower() for x in words):
            words.append(w[:60])
    if len(words) > MAX_WORDS:
        raise ValueError(f"Höchstens {MAX_WORDS} Suchwörter pro Regel.")
    source = data.get("source") or None
    if source is not None:
        source = str(uuid.UUID(str(source)))
    return {"kind": kind, "pattern": pattern, "source": source, "words": words,
            "enabled": bool(data.get("enabled", True))}


def add(s: Session, data: dict[str, Any], actor_id: Any = None) -> dict[str, Any]:
    rule = {"id": str(uuid.uuid4()), **clean_rule(data)}
    _store(s, rules(s) + [rule], actor_id)
    return rule


def update(s: Session, rule_id: str, data: dict[str, Any], actor_id: Any = None) -> dict[str, Any] | None:
    items = rules(s)
    for i, r in enumerate(items):
        if r["id"] == rule_id:
            items[i] = {"id": rule_id, **clean_rule({**r, **data})}
            _store(s, items, actor_id)
            return items[i]
    return None


def delete(s: Session, rule_id: str, actor_id: Any = None) -> bool:
    items = rules(s)
    left = [r for r in items if r["id"] != rule_id]
    if len(left) == len(items):
        return False
    _store(s, left, actor_id)
    return True


# --- matching -----------------------------------------------------------------------------------------------------

def _glob(pattern: str) -> str:
    """A file name pattern as a regex on one path segment: * is any letters, ? is one."""
    return "".join("[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c) for c in pattern)


def path_regex(rule: dict[str, Any]) -> str | None:
    """The rule as a regex over the whole folded path (search/index.py path_key). None for ``typ`` rules."""
    p = path_key(rule["pattern"]) if rule["kind"] != "typ" else ""
    if rule["kind"] == "ordner":
        return re.escape(p) + "/.*"
    if rule["kind"] == "datei":
        return re.escape(p)
    if rule["kind"] == "name":
        return "(?:.*/)?" + _glob(p)
    return None


def exts(rule: dict[str, Any]) -> list[str]:
    return rule["pattern"].split() if rule["kind"] == "typ" else []


def matches(rule: dict[str, Any], rel_path: str, ext: str, source_id: str) -> bool:
    """The same test as ``query`` in Python, for counts and examples on the System page."""
    if rule.get("source") and rule["source"] != str(source_id):
        return False
    if rule["kind"] == "typ":
        return (ext or "").lower() in exts(rule)
    rx = path_regex(rule)
    return bool(rx and re.fullmatch(rx, path_key(rel_path)))


def query(index: SearchIndex, rule: dict[str, Any]) -> tantivy.Query:
    """The files a rule covers, as a Tantivy query (used as MustNot in search)."""
    if rule["kind"] == "typ":
        what = tantivy.Query.term_set_query(index.schema, "ext", exts(rule))
    else:
        what = tantivy.Query.regex_query(index.schema, "relpath", path_regex(rule))
    if not rule.get("source"):
        return what
    return tantivy.Query.boolean_query([
        (tantivy.Occur.Must, what),
        (tantivy.Occur.Must, tantivy.Query.term_query(index.schema, "source", rule["source"]))])


def _stems(index: SearchIndex, text: str) -> set[str]:
    return {t for t in index.stem.analyze(text) if t}


def applying(index: SearchIndex, items: list[dict[str, Any]], words: list[str]) -> list[dict[str, Any]]:
    """The switched-on rules that apply to a search with these words: "always" rules, and word rules where one of
    the rule's words is among the search words (compared as German stems, so word forms count)."""
    searched: set[str] = set()
    for w in words:
        searched |= _stems(index, w)
    out = []
    for r in items:
        if not r.get("enabled", True):
            continue
        if not r.get("words"):
            out.append(r)
        elif any(_stems(index, w) & searched for w in r["words"]):
            out.append(r)
    return out


def label(rule: dict[str, Any]) -> str:
    """Short text for the result note, e.g. "99_Archiv/Wettbewerbe" or ".bak .tmp"."""
    if rule["kind"] == "typ":
        return " ".join("." + e for e in exts(rule))
    return rule["pattern"]


def with_counts(s: Session, items: list[dict[str, Any]], nas_groups: list[str]) -> list[dict[str, Any]]:
    """Each rule with how many files it covers (all files, whoever may see them) and a few example paths (only
    files the viewer may see: admins do not bypass NAS groups)."""
    out = [{**r, "files": 0, "examples": []} for r in items]
    if not out:
        return out
    rows = s.execute(select(Document.rel_path, Document.ext, Document.source_id, Document.groups)
                     .order_by(Document.rel_path))
    for rel_path, ext, source_id, groups in rows:
        for r in out:
            if matches(r, rel_path, ext, str(source_id)):
                r["files"] += 1
                if len(r["examples"]) < EXAMPLES and may_see(nas_groups, groups):
                    r["examples"].append(rel_path)
    return out
