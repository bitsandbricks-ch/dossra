"""Saved AI answers for the whole office (docs/ai-answers.md, "Saved answers in search"): found in search and on the
project, file and norm pages, and used as hints for new questions.

Who sees one: the person who asked, and everyone else if its chat is `shared`. Either way only while they may see the
chat's project and open all sources of the answer (``chats.opened``). Nobody is told who asked.

Whoever sees an answer may correct it. The correction needs a place in a file or Grundlage like any other answer and
counts at once, for everybody. The version before stays in the history and can be put back. Who did it is in the audit
log, for admins.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core import audit
from ..core.access import may_see
from ..core.auth import Principal
from ..core.models import AnswerVersion, Chat, ChatAnswer, Document, NormPage, Project
from ..search.index import SearchIndex
from ..search.query import Term
from ..search.question import CODE, search_words
from ..search.service import Searcher, _plain, word_keys
from . import ai_answers, ai_settings, chats, projects
from .ai_answers import Hint

MAX_READ = 60  # newest matches whose sources are checked per request
MAX_HINTS = 3


@dataclass
class Saved:
    row: ChatAnswer
    chat: Chat
    answer: dict[str, Any]  # with its sources read again

    @property
    def trusted(self) -> bool:
        """Not reported as doubtful, and its sources still say what was quoted."""
        return self.row.doubted_at is None and not any(x["changed"] for x in self.answer["sources"])


class CorrectionError(ValueError):
    """What is wrong with a correction, in German."""


def _same(question: str) -> str:
    return " ".join(question.lower().rstrip("?!. ").split())


def _readable(s: Session, p: Principal):
    """Answers this person may look for; whether they may open the sources is checked afterwards."""
    visible = projects.visible_query(p).with_only_columns(Project.id).order_by(None)
    return (select(ChatAnswer, Chat).join(Chat, Chat.id == ChatAnswer.chat_id)
            .where(ChatAnswer.search_text != "", ChatAnswer.origin_id.is_(None), or_(Chat.shared, Chat.user_id == p.id),
                   or_(Chat.project_id.is_(None), Chat.project_id.in_(visible)))
            .order_by(ChatAnswer.created_at.desc()))


def _open(s: Session, p: Principal, index: SearchIndex, query) -> list[Saved]:
    rows = s.execute(query).all()
    opened = chats.opened(s, p, index, [x for x, _ in rows])
    return [Saved(x, chat, a) for (x, chat), a in zip(rows, opened, strict=True) if a is not None]


def _once(found: list[Saved]) -> list[Saved]:
    """Each question once: with a correction, else with its newest answer. The newest question first."""
    once: dict[tuple[str, uuid.UUID | None], Saved] = {}
    # Stable sort: within each group the newest stays first.
    for x in sorted(found, key=lambda x: (not (x.trusted and x.answer["corrected"]), not x.trusted)):
        once.setdefault((_same(x.row.question), x.chat.project_id), x)
    return sorted(once.values(), key=lambda x: x.row.created_at, reverse=True)


def find(s: Session, p: Principal, index: SearchIndex, text: str = "", project_ids: list[uuid.UUID] | None = None,
         without: uuid.UUID | None = None) -> list[Saved]:
    """Saved answers with all the words of `text` (a question or words): first the one to exactly this question, then
    those with the most words in their question, then the newest. Without `text` all of `project_ids`. The same question
    counts once: with a correction, else with its newest answer."""
    keys = word_keys([Term(w, phrase=" " in w) for w in search_words(text)])
    if not keys and (text.strip() or not project_ids):
        return []
    q = _readable(s, p).where(*(ChatAnswer.search_text.contains(k, autoescape=True) for k in keys)).limit(MAX_READ)
    if project_ids:
        q = q.where(Chat.project_id.in_(project_ids))
    if without:
        q = q.where(Chat.id != without)
    return sorted(_once(_open(s, p, index, q)), key=lambda x: (
        _same(x.row.question) != _same(text), -sum(k in _plain(x.row.question) for k in keys)))


def citing(s: Session, p: Principal, index: SearchIndex, kind: str, target: uuid.UUID) -> list[Saved]:
    """Saved answers with this file or norm (`kind` "file" or "norm") among their sources. For a file also those that
    cite the same content under another path, or the norm whose text was read from it."""
    places = [{"kind": kind, "id": str(target)}]
    if kind == "file":
        doc = s.get(Document, target)
        if doc is None or not may_see(p.nas_groups, doc.groups):
            return []
        if doc.sha256:
            places.append({"kind": "file", "sha256": doc.sha256})
        places += [{"kind": "norm", "id": str(n), "ref": page} for n, page in s.execute(
            select(NormPage.norm_id, NormPage.page_no).where(NormPage.document_id == target))]

    def cites(x: ChatAnswer) -> bool:
        return any(place.items() <= source.items() for place in places for source in x.answer["sources"])

    # One value per place, compared in the database: a norm with hundreds of pages would be as many conditions.
    ids = list({x["id"] for x in places if "id" in x})
    hashes = [x["sha256"] for x in places if "sha256" in x]
    source = func.jsonb_array_elements(ChatAnswer.answer["sources"]).table_valued("value").lateral()
    match = or_(source.c.value.op("->>")("id").in_(ids), source.c.value.op("->>")("sha256").in_(hashes))
    rows = s.execute(_readable(s, p).where(select(1).select_from(source).where(match).exists()).limit(MAX_READ)).all()
    asked = {x.id: x.question for x, _ in rows if cites(x)}
    if not asked:
        return []
    # With the other answers to the same questions: one that search no longer shows is not shown here either.
    again = func.rtrim(func.lower(ChatAnswer.question), "?!. ").in_({x.lower().rstrip("?!. ") for x in asked.values()})
    q = _readable(s, p).where(or_(ChatAnswer.id.in_(asked), again)).limit(2 * MAX_READ)
    return [x for x in _once(_open(s, p, index, q)) if cites(x.row)]


def get(s: Session, p: Principal, index: SearchIndex, answer_id: uuid.UUID) -> Saved | None:
    return next(iter(_open(s, p, index, _readable(s, p).where(ChatAnswer.id == answer_id))), None)


def hints(s: Session, p: Principal, index: SearchIndex, question: str, without: uuid.UUID | None = None) -> list[Hint]:
    """Pages that answered the same thing before, for the AI to read first. A page that has changed is no hint,
    nor is an answer somebody has reported as doubtful."""
    return [Hint(x.row.created_at.isoformat(), frozenset((y["id"], y["ref"]) for y in x.answer["sources"] if not y["changed"]))
            for x in [y for y in find(s, p, index, question, without=without) if y.row.doubted_at is None][:MAX_HINTS]]


def go_on(s: Session, p: Principal, saved: Saved) -> Chat:
    """The chat to ask on in: the person's own, or a new one that starts with a copy of the answer."""
    if saved.chat.user_id == p.id:
        return saved.chat
    chat = Chat(user_id=p.id, project_id=saved.chat.project_id, title=saved.row.question[:200])
    s.add(chat)
    s.flush()
    s.add(ChatAnswer(chat_id=chat.id, position=0, question=saved.row.question, answer=saved.row.answer,
                     created_at=saved.row.created_at, origin_id=saved.row.id))
    s.flush()
    return chat


# --- correcting -----------------------------------------------------------------------------------------------------

def to_correct(s: Session, p: Principal, index: SearchIndex, answer_id: uuid.UUID) -> Saved | None:
    """The answer a correction goes to: for a copy in the person's own chat the original, as long as they may see it."""
    own = chats.own_answer(s, p, answer_id)
    if own is None or own.origin_id is None:
        return get(s, p, index, answer_id)
    if (original := get(s, p, index, own.origin_id)) is not None:
        return original
    opened, = chats.opened(s, p, index, [own])
    return Saved(own, s.get_one(Chat, own.chat_id), opened) if opened else None


def pages(s: Session, p: Principal, searcher: Searcher, text: str) -> list[dict[str, Any]]:
    """Pages to choose from as the source of a correction, by the same rules as those the AI gets."""
    words = search_words(text)
    found, _ = ai_answers.find_passages(s, p, searcher, words, ai_settings.get(s)["reads"]) if words else ([], 0)
    return [ai_answers.source(x, i, []) for i, x in enumerate(found, start=1)]


def _put(s: Session, row: ChatAnswer, answer: dict[str, Any], created: datetime, labels: list[str]) -> None:
    """Make this the answer that counts, also in the chats that started with a copy of it."""
    chats.keep_version(s, row)
    for x in [row, *s.scalars(select(ChatAnswer).where(ChatAnswer.origin_id == row.id))]:
        x.answer, x.created_at, x.doubted_at = answer, created, None
    if row.origin_id is None:
        row.search_text = chats.searchable(row.question, answer, labels)


def correct(s: Session, p: Principal, index: SearchIndex, saved: Saved, text: str, kind: str, source_id: str, ref: int,
            quote: str) -> None:
    """Replace the answer by `text`, proven by `quote` on that page. Raises CorrectionError."""
    place = {"n": 1, "kind": kind, "id": source_id, "ref": ref, "sha256": None, "quotes": [quote]}
    sources, = ai_answers.reopen(s, p, index, [(saved.answer["words"], [place])])
    if sources is None:
        raise CorrectionError("Diese Quelle kann nicht verwendet werden.")
    source = sources[0]
    if source["changed"]:
        raise CorrectionError("Diese Stelle steht nicht wörtlich auf der Seite.")
    # The same rule as for the AI (ai_answers._Checker.proven): every number needs a proof.
    proof = [source["text"][a:b] for a, b in source["marks"]]
    facts = [str(source[k]) for k in ("title", "subject", "edition", "date", "project", "page") if source[k]]
    allowed = set().union(*(ai_answers.numbers(x) for x in [*proof, *facts, *CODE.findall(source["text"])]))
    if missing := ai_answers.numbers(text) - allowed:
        raise CorrectionError(f"Nicht in der Stelle: {', '.join(sorted(missing))}. Nimm die Stelle dazu, an der das steht.")
    sha256 = s.scalar(select(Document.sha256).where(Document.id == uuid.UUID(source["id"]))) if kind == "file" else None
    answer = {**saved.row.answer, "corrected": True, "found": True, "summary": [{"text": text, "cells": [], "sources": [1]}],
              "sections": [], "not_found": [], "dropped": 0, "unread": [], "earlier": [], "more": False,
              "sources": [ai_answers.stored_source(source, sha256)]}
    _put(s, saved.row, answer, datetime.now(UTC), [source["label"]])
    audit.record(s, p.id, "answer.correct", target=str(saved.row.id))
    s.flush()


def doubt(s: Session, p: Principal, saved: Saved, on: bool) -> None:
    saved.row.doubted_at = datetime.now(UTC) if on else None
    audit.record(s, p.id, "answer.doubt" if on else "answer.trust", target=str(saved.row.id))
    s.flush()


def history(s: Session, p: Principal, index: SearchIndex, saved: Saved) -> list[tuple[AnswerVersion, dict[str, Any]]]:
    """The earlier versions whose sources this person may open, the newest first."""
    rows = list(s.scalars(select(AnswerVersion).where(AnswerVersion.answer_id == saved.row.id)
                          .order_by(AnswerVersion.created_at.desc())))
    opened = chats.opened(s, p, index, [ChatAnswer(question=saved.row.question, answer=x.answer) for x in rows])
    return [(x, a) for x, a in zip(rows, opened, strict=True) if a is not None]


def restore(s: Session, p: Principal, index: SearchIndex, saved: Saved, version_id: uuid.UUID) -> bool:
    """Put an earlier version back; the one that counted goes into the history. False when there is no such version."""
    for version, answer in history(s, p, index, saved):
        if version.id == version_id:
            _put(s, saved.row, version.answer, version.created_at, [x["label"] for x in answer["sources"]])
            s.delete(version)
            audit.record(s, p.id, "answer.restore", target=str(saved.row.id))
            s.flush()
            return True
    return False
