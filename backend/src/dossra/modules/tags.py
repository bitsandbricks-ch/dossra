"""Tags: names people give to files by hand, as a tree (Projekt › Phase › Plan). The office shares one tree.

- Tags are kept in the database only, never written to the NAS or into a file.
- A tag stands for its whole branch: filtering by "Phase" also finds files tagged "Phase › Plan".
- Everyone may tag the files they can see, and create tags. The person who created a tag and admins may rename, move
  and delete it. A tag with subtags is not deleted, so nobody loses tags they did not look at.
- Tag names are visible to the whole office. File counts only count files the person can see.

Search asks the database for the files of a tag and passes their ids to the index (`Searcher.search(only_docs=...)`), so
tagging a file needs no indexing and counts at once.
"""

from __future__ import annotations

import re
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..core.models import Document, DocumentTag, Tag
from ..search.index import clean, fold
from . import start

MAX_NAME = 80
MAX_LEVELS = 6
SEPARATOR = " › "


class TagError(ValueError):
    """The change is not possible; the text is shown to the person (German)."""


class Tree:
    """Every tag, with its path and its branch. An office has a few hundred tags at most, so all are loaded at once."""

    def __init__(self, tags: Iterable[Tag]) -> None:
        self.by_id = {t.id: t for t in tags}
        self.children: dict[uuid.UUID | None, list[Tag]] = defaultdict(list)
        for t in sorted(self.by_id.values(), key=lambda t: fold(t.name).lower()):
            self.children[t.parent_id].append(t)

    def line(self, tag: Tag) -> list[Tag]:
        """The tags from the top down to this one."""
        line = [tag]
        while line[0].parent_id is not None:
            line.insert(0, self.by_id[line[0].parent_id])
        return line

    def path(self, tag: Tag) -> str:
        return SEPARATOR.join(t.name for t in self.line(tag))

    def branch(self, tag: Tag) -> list[Tag]:
        """This tag and everything below it, parents before children."""
        return [tag, *(x for child in self.children[tag.id] for x in self.branch(child))]

    def all(self) -> list[Tag]:
        """Every tag in the order of the tree."""
        return [x for top in self.children[None] for x in self.branch(top)]

    def child(self, parent_id: uuid.UUID | None, name: str) -> Tag | None:
        """The tag with this name below this parent; upper and lower case are the same."""
        return next((t for t in self.children[parent_id] if t.name.lower() == name.lower()), None)


def tree(s: Session) -> Tree:
    return Tree(s.scalars(select(Tag)))


def tree_to_change(s: Session) -> Tree:
    """The tree, for a change to it. Changes run one after the other until the transaction ends: two people moving tags at
    the same moment could otherwise put two tags below each other. Reading and tagging files don't wait."""
    s.execute(text("LOCK TABLE tag IN SHARE ROW EXCLUSIVE MODE"))
    return Tree(s.scalars(select(Tag).execution_options(populate_existing=True)))  # as it is now, not as loaded before


def may_change(p: Principal, tag: Tag) -> bool:
    return p.is_admin or tag.created_by == p.id


def clean_name(name: str) -> str:
    name = re.sub(r"\s+", " ", clean(name)).strip()
    if not name:
        raise TagError("Ein Tag braucht einen Namen.")
    if len(name) > MAX_NAME:
        raise TagError(f"Ein Tag darf höchstens {MAX_NAME} Zeichen lang sein.")
    if re.search("[>›]", name):
        raise TagError("Das Zeichen > trennt Tags und darf nicht im Namen stehen.")
    return name


def create(s: Session, p: Principal, path: str, parent_id: uuid.UUID | None = None) -> Tag:
    """"Projekt > Phase > Plan": the last tag of the path. Levels that don't exist yet are created. The path starts below
    `parent_id` (None: at the top)."""
    names = [clean_name(x) for x in re.split("[>›]", path)]
    have = tree_to_change(s)
    tag = None
    if parent_id is not None:
        tag = have.by_id.get(parent_id)
        if tag is None:
            raise TagError("Den übergeordneten Tag gibt es nicht mehr.")
    if len(names) + (len(have.line(tag)) if tag else 0) > MAX_LEVELS:
        raise TagError(f"Höchstens {MAX_LEVELS} Ebenen.")
    for name in names:
        parent_id = tag.id if tag else None
        tag = have.child(parent_id, name)
        if tag is None:
            tag = Tag(name=name, parent_id=parent_id, created_by=p.id)
            s.add(tag)
            s.flush()
    return tag


def change(s: Session, tag: Tag, name: str, parent_id: uuid.UUID | None) -> None:
    """Rename a tag or move it, with its subtags, below another one (None: to the top)."""
    have = tree_to_change(s)
    if tag.id not in have.by_id:
        raise TagError("Diesen Tag gibt es nicht mehr.")
    name = clean_name(name)
    branch = have.branch(tag)
    above = 0
    if parent_id is not None:
        parent = have.by_id.get(parent_id)
        if parent is None:
            raise TagError("Den übergeordneten Tag gibt es nicht mehr.")
        if parent in branch:
            raise TagError("Ein Tag kann nicht unter sich selbst oder einem seiner Untertags stehen.")
        above = len(have.line(parent))
    depth = max(len(have.line(t)) for t in branch) - len(have.line(tag)) + 1
    if above + depth > MAX_LEVELS:
        raise TagError(f"Höchstens {MAX_LEVELS} Ebenen.")
    same = have.child(parent_id, name)
    if same is not None and same is not tag:
        raise TagError(f"«{same.name}» gibt es hier schon.")
    tag.name, tag.parent_id = name, parent_id


def remove(s: Session, tag: Tag) -> None:
    if tree_to_change(s).children[tag.id]:
        raise TagError("Dieser Tag hat Untertags. Lösche oder verschiebe zuerst diese.")
    s.delete(tag)


# --- files of a tag ---------------------------------------------------------------------------------------------------

def of_document(s: Session, doc_id: uuid.UUID) -> list[dict]:
    """The tags on one file, in the order of the tree."""
    on = set(s.scalars(select(DocumentTag.tag_id).where(DocumentTag.document_id == doc_id)))
    if not on:
        return []
    have = tree(s)
    return [{"id": str(t.id), "name": t.name, "path": have.path(t)} for t in have.all() if t.id in on]


def document_ids(s: Session, tags: Iterable[Tag]) -> list[str]:
    """Ids of the files with any of these tags or their subtags, for the search. Not filtered by what a person may see:
    the search does that."""
    have = tree(s)
    ids = {x.id for t in tags for x in have.branch(t)}
    return [str(i) for i in s.scalars(select(DocumentTag.document_id).where(DocumentTag.tag_id.in_(ids)).distinct())]


def resolve(s: Session, name: str) -> list[str]:
    """``tag:Plan`` in a search: ids of the files with a tag of this name, anywhere in the tree, or one below it."""
    want = fold(name.strip()).lower()
    return document_ids(s, [t for t in tree(s).by_id.values() if fold(t.name).lower() == want])


def listing(s: Session, p: Principal) -> list[dict]:
    """Every tag in the order of the tree. `files`: files with this tag or one below it that the person can see."""
    have = tree(s)
    files: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    rows = s.execute(select(DocumentTag.tag_id, DocumentTag.document_id)
                     .join(Document, Document.id == DocumentTag.document_id).where(start.visible(s, p)))
    for tag_id, doc_id in rows:
        if tag_id not in have.by_id:  # created since the tree was read
            continue
        for t in have.line(have.by_id[tag_id]):
            files[t.id].add(doc_id)
    return [{"id": str(t.id), "name": t.name, "parent_id": str(t.parent_id) if t.parent_id else None,
             "path": have.path(t), "level": len(have.line(t)) - 1, "files": len(files[t.id]),
             "can_edit": may_change(p, t)} for t in have.all()]


# --- files that move on the NAS ---------------------------------------------------------------------------------------

def keep_for_moved(s: Session, gone: list[Document], added: list[Document]) -> int:
    """A file that is renamed or moved on the NAS looks like a deleted and a new one to the sync. Give its tags to the
    new one: same size and modified time, and the only such file (by name first, for a moved folder). Returns how many
    files kept their tags. Call it before the old rows are deleted."""
    tagged = set(s.scalars(select(DocumentTag.document_id).where(DocumentTag.document_id.in_([d.id for d in gone]))
                           .distinct())) if gone and added else set()
    if not tagged:
        return 0
    s.flush()  # the new files need their ids
    moved: dict[uuid.UUID, uuid.UUID] = {}
    for key in (lambda d: (d.size, d.mtime, d.name), lambda d: (d.size, d.mtime)):
        # Counted over all files, not only those still without a match: what is left over can be a wrong pair.
        old_count, new_count = Counter(map(key, gone)), Counter(map(key, added))
        target = {key(d): d.id for d in added}
        for d in gone:
            if d.id not in moved and old_count[key(d)] == 1 and new_count[key(d)] == 1:
                moved[d.id] = target[key(d)]
    keep = tagged & moved.keys()
    for old_id, tag_id, by in s.execute(select(DocumentTag.document_id, DocumentTag.tag_id, DocumentTag.created_by)
                                        .where(DocumentTag.document_id.in_(keep))).all():
        s.add(DocumentTag(document_id=moved[old_id], tag_id=tag_id, created_by=by))
    return len(keep)
