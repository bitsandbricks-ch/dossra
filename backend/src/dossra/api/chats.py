"""Chats with the AI: list, open, rename, delete. Asking is POST /api/ai/answer. Rules: modules/chats.py."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..core.models import Chat, ChatAnswer, Project
from ..modules import ai_settings, chats
from ..modules import projects as proj
from ..search.index import get_index
from .deps import DB, principal

router = APIRouter(prefix="/api/chats", tags=["chats"])


class ChatIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)  # the first question
    projekt: uuid.UUID | None = None
    shared: bool = True


class ChatPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    projekt: uuid.UUID | None = None
    shared: bool | None = None


def _out(s: Session, p: Principal, rows: list[Chat]) -> list[dict]:
    ids = [x.id for x in rows]
    counts = {chat_id: n for chat_id, n in s.execute(select(ChatAnswer.chat_id, func.count())
                                                     .where(ChatAnswer.chat_id.in_(ids)).group_by(ChatAnswer.chat_id))}
    # A project the person may not see any more is not named.
    projects = {x.id: x for x in s.scalars(proj.visible_query(p).where(Project.id.in_({x.project_id for x in rows})))}
    return [{"id": str(x.id), "title": x.title, "questions": counts.get(x.id, 0), "updated": x.updated_at.isoformat(),
             "shared": x.shared,
             "project": {"id": str(pr.id), "number": pr.number, "name": pr.name}
             if x.project_id and (pr := projects.get(x.project_id)) else None} for x in rows]


def _get(s: Session, p: Principal, chat_id: uuid.UUID) -> Chat:
    chat = chats.get_own(s, p, chat_id)
    if chat is None:
        raise HTTPException(404, "Chat nicht gefunden.")
    return chat


def _check_project(s: Session, p: Principal, project_id: uuid.UUID | None) -> None:
    if project_id is not None and proj.get_visible(s, p, project_id) is None:
        raise HTTPException(404, "Projekt nicht gefunden.")


@router.get("")
def list_chats(projekt: uuid.UUID | None = None, s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    """The person's own chats, the last used first."""
    q = select(Chat).where(Chat.user_id == p.id).order_by(Chat.updated_at.desc())
    return _out(s, p, list(s.scalars(q.where(Chat.project_id == projekt) if projekt else q)))


@router.post("", status_code=201)
def create_chat(body: ChatIn, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    _check_project(s, p, body.projekt)
    chat = Chat(user_id=p.id, project_id=body.projekt, title=body.title.strip() or "Chat", shared=body.shared)
    s.add(chat)
    s.flush()
    s.refresh(chat)
    return _out(s, p, [chat])[0]


@router.get("/{chat_id}")
def get_chat(chat_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """The chat with its answers. `answer` is null when the person may not open all its sources any more."""
    chat = _get(s, p, chat_id)
    rows = chats.answers_of(s, chat.id)
    opened = chats.opened(s, p, get_index(), rows)
    return {**_out(s, p, [chat])[0], "ai": ai_settings.available(s),
            "answers": [{"id": str(x.id), "question": x.question, "created": x.created_at.isoformat(), "answer": a}
                        for x, a in zip(rows, opened, strict=True)]}


@router.patch("/{chat_id}")
def patch_chat(chat_id: uuid.UUID, body: ChatPatch, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    chat = _get(s, p, chat_id)
    if body.title is not None and body.title.strip():
        chat.title = body.title.strip()
    if "projekt" in body.model_fields_set:
        _check_project(s, p, body.projekt)
        chat.project_id = body.projekt
    if body.shared is not None:
        chat.shared = body.shared
    s.flush()
    return _out(s, p, [chat])[0]


@router.delete("/{chat_id}", status_code=204)
def delete_chat(chat_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> None:
    s.delete(_get(s, p, chat_id))


@router.delete("/answers/{answer_id}", status_code=204)
def delete_answer(answer_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> None:
    answer = chats.own_answer(s, p, answer_id)
    if answer is None:
        raise HTTPException(404, "Antwort nicht gefunden.")
    s.delete(answer)
