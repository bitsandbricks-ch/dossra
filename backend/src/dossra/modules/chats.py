"""Chats: the talks with the AI, saved per person and project (docs/ai-answers.md, "Chats").

Every answer that found something is saved, also one asked on the search page. A chat belongs to the person who asked;
nobody else sees it, admins neither.

An answer is made of file text, so it follows the files: it is shown only while the person may open all its sources,
checked every time a chat is opened (``ai_answers.reopen``). The answer comes back when the rights do. For the same
reason a follow-up question only brings along the answers the person may still see.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..core.models import AnswerVersion, Chat, ChatAnswer, Document
from ..search.index import SearchIndex
from ..search.service import _plain
from . import ai_answers
from .ai_answers import Turn

MAX_TURNS = 5  # earlier questions that go along with a new one
KEPT = ("earlier", "words", "found", "summary", "sections", "not_found", "suggestions", "dropped", "unread", "provider", "place",
        "more")
TYPING = timedelta(minutes=10)


def get_own(s: Session, p: Principal, chat_id: uuid.UUID) -> Chat | None:
    return s.scalar(select(Chat).where(Chat.id == chat_id, Chat.user_id == p.id))


def own_answer(s: Session, p: Principal, answer_id: uuid.UUID) -> ChatAnswer | None:
    return s.scalar(select(ChatAnswer).join(Chat, Chat.id == ChatAnswer.chat_id)
                    .where(ChatAnswer.id == answer_id, Chat.user_id == p.id))


def answers_of(s: Session, chat_id: uuid.UUID) -> list[ChatAnswer]:
    return list(s.scalars(select(ChatAnswer).where(ChatAnswer.chat_id == chat_id).order_by(ChatAnswer.position)))


def opened(s: Session, p: Principal, index: SearchIndex, rows: list[ChatAnswer]) -> list[dict[str, Any] | None]:
    """The answers with their sources read again; None where this person may not open every source any more."""
    sources = ai_answers.reopen(s, p, index, [(x.answer["words"], x.answer["sources"]) for x in rows])
    return [None if found is None else {"earlier": [], "corrected": False, **x.answer, "question": x.question, "sources": found,
                                       "sent": [], "sent_talk": 0}
            for x, found in zip(rows, sources, strict=True)]


# --- asking ---------------------------------------------------------------------------------------------------------

@dataclass
class Talk:
    turns: list[Turn] = field(default_factory=list)
    cited: set[tuple[str, int]] = field(default_factory=set)  # (document or norm, page)


def plain(answer: dict[str, Any]) -> str:
    """The answer as plain text, for the next question."""
    if not answer["found"]:
        return "Nicht gefunden."
    lines = [x["text"] for x in answer["summary"]]
    for sec in answer["sections"]:
        lines.append(": ".join(x for x in (sec["title"], " | ".join(sec["columns"])) if x))
        lines += [f"- {x['text']}" for x in sec["items"]]
    return "\n".join(lines).replace("**", "")[:2000]


def talk_before(s: Session, p: Principal, index: SearchIndex, chat: Chat, position: int | None = None) -> Talk:
    """The last questions and answers of a chat, or those before `position` when that answer is asked again."""
    rows = [x for x in answers_of(s, chat.id) if position is None or x.position < position][-MAX_TURNS:]
    seen = [(x, a) for x, a in zip(rows, opened(s, p, index, rows), strict=True) if a is not None]
    return Talk([Turn(x.question, plain(a)) for x, a in seen],
                {(src["id"], src["ref"]) for _, a in seen for src in a["sources"]})


def _stored(s: Session, result: dict[str, Any]) -> dict[str, Any]:
    ids = [uuid.UUID(x["id"]) for x in result["sources"] if x["kind"] == "file"]
    hashes = {str(i): h for i, h in s.execute(select(Document.id, Document.sha256).where(Document.id.in_(ids)))}
    return {**{k: result[k] for k in KEPT},
            "sources": [ai_answers.stored_source(x, hashes.get(x["id"]) or None) for x in result["sources"]]}


def searchable(question: str, stored: dict[str, Any], labels: list[str]) -> str:
    """The text a saved answer is found by (ChatAnswer.search_text)."""
    return _plain("\n".join([question, plain(stored), *labels])) if stored["found"] else ""


def keep_version(s: Session, row: ChatAnswer) -> None:
    """Put the answer into its history before another one takes its place."""
    s.add(AnswerVersion(answer_id=row.id, answer=row.answer, created_at=row.created_at))


def _still_typing(s: Session, p: Principal, question: str, project_id: uuid.UUID | None) -> ChatAnswer | None:
    """The search page asks while someone types, and again when the page is opened again. The person's last chat is taken
    over when it holds only this question or its beginning, so the list does not fill up with halves."""
    chat = s.scalar(select(Chat).where(Chat.user_id == p.id).order_by(Chat.updated_at.desc()).limit(1))
    if chat is None or chat.project_id != project_id:
        return None
    rows = answers_of(s, chat.id)
    if len(rows) != 1 or rows[0].answer.get("corrected"):  # a correction is replaced only on request
        return None
    old, new = rows[0].question.lower().rstrip("? "), question.lower().rstrip("? ")
    typing = new.startswith(old) and chat.updated_at > datetime.now(UTC) - TYPING
    return rows[0] if old == new or typing else None


def save(s: Session, p: Principal, question: str, result: dict[str, Any], *, chat: Chat | None = None,
         project_id: uuid.UUID | None = None, replace: ChatAnswer | None = None) -> ChatAnswer | None:
    """Save an answer at the end of `chat`, in place of `replace`, or in a new chat. An answer that found nothing is
    kept only inside a chat."""
    now, stored = datetime.now(UTC), _stored(s, result)
    if chat is None:
        if not result["found"]:
            return None
        if (replace := _still_typing(s, p, question, project_id)) is not None:
            chat = s.get_one(Chat, replace.chat_id)
            chat.title = question[:200]
        else:
            chat = Chat(user_id=p.id, project_id=project_id, title=question[:200])
            s.add(chat)
            s.flush()
    if replace is None:
        last = s.scalar(select(func.max(ChatAnswer.position)).where(ChatAnswer.chat_id == chat.id))
        replace = ChatAnswer(chat_id=chat.id, position=0 if last is None else last + 1)
        s.add(replace)
    elif replace.answer.get("corrected"):
        keep_version(s, replace)
    replace.question, replace.answer, replace.created_at, replace.doubted_at = question, stored, now, None
    replace.origin_id = None  # asked again, a copy is an answer of its own
    replace.search_text = searchable(question, stored, [x["label"] for x in result["sources"]])
    chat.updated_at = now
    s.flush()
    return replace
