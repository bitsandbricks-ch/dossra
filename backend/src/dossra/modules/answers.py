"""Saved AI answers for the whole office (docs/ai-answers.md, "Saved answers in search"): found in search and on the
project page, and used as hints for new questions.

Who sees one: the person who asked, and everyone else if its chat is `shared`. Either way only while they may see the
chat's project and open all sources of the answer (``chats.opened``). Nobody is told who asked.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..core.models import Chat, ChatAnswer, Project
from ..search.index import SearchIndex
from ..search.query import Term
from ..search.question import search_words
from ..search.service import _plain, word_keys
from . import chats, projects
from .ai_answers import Hint

MAX_READ = 60  # newest matches whose sources are checked per request
MAX_HINTS = 3


@dataclass
class Saved:
    row: ChatAnswer
    chat: Chat
    answer: dict[str, Any]  # with its sources read again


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


def find(s: Session, p: Principal, index: SearchIndex, text: str = "", project_ids: list[uuid.UUID] | None = None,
         without: uuid.UUID | None = None) -> list[Saved]:
    """Saved answers with all the words of `text` (a question or words), those with the most words in their question
    first, then the newest. Without `text` all of `project_ids`. The same question counts once, with its newest answer."""
    keys = word_keys([Term(w, phrase=" " in w) for w in search_words(text)])
    if not keys and (text.strip() or not project_ids):
        return []
    q = _readable(s, p).where(*(ChatAnswer.search_text.contains(k, autoescape=True) for k in keys)).limit(MAX_READ)
    if project_ids:
        q = q.where(Chat.project_id.in_(project_ids))
    if without:
        q = q.where(Chat.id != without)
    once: dict[tuple[str, uuid.UUID | None], Saved] = {}
    for x in _open(s, p, index, q):
        once.setdefault((_same(x.row.question), x.chat.project_id), x)
    return sorted(once.values(), key=lambda x: -sum(k in _plain(x.row.question) for k in keys))


def get(s: Session, p: Principal, index: SearchIndex, answer_id: uuid.UUID) -> Saved | None:
    return next(iter(_open(s, p, index, _readable(s, p).where(ChatAnswer.id == answer_id))), None)


def hints(s: Session, p: Principal, index: SearchIndex, question: str, without: uuid.UUID | None = None) -> list[Hint]:
    """Pages that answered the same thing before, for the AI to read first. A page that has changed is no hint."""
    return [Hint(x.row.created_at.isoformat(), frozenset((y["id"], y["ref"]) for y in x.answer["sources"] if not y["changed"]))
            for x in find(s, p, index, question, without=without)[:MAX_HINTS]]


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
