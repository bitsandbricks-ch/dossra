"""KI-Antworten in search: ask a question or a follow-up question (modules/ai_answers.py). Answers are saved in the
person's chats (modules/chats.py)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..modules import ai_answers, ai_settings, answers, chats, site, tags
from ..modules import projects as proj
from ..search.index import get_index
from ..search.service import Searcher
from .deps import DB, principal
from .search import files_with_tags

router = APIRouter(prefix="/api/ai", tags=["ai"])


class Question(BaseModel):
    """The question and the search page's filters (same meaning as in GET /api/search). With `chat` it is asked in that
    chat: the talk so far goes along, and the chat's project (if it has one) replaces `projekt`. `statt` is an answer
    of that chat to ask again: the new one takes its place."""

    q: str = Field(min_length=2, max_length=500)
    projekt: list[uuid.UUID] = []
    typ: list[str] = []
    quelle: list[uuid.UUID] = []
    jahr: str | None = Field(None, max_length=9)
    ordner: str | None = Field(None, max_length=2000)
    unterordner: bool = True
    tag: list[uuid.UUID] = []
    normen: str | None = Field(None, pattern="^(aus|nur)$")
    chat: uuid.UUID | None = None
    statt: uuid.UUID | None = None


@router.post("/answer")
def ask(body: Question, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    if not ai_settings.available(s):
        raise HTTPException(409, "KI-Antworten sind ausgeschaltet.")
    chat, old, talk = None, None, chats.Talk()
    if body.chat is not None:
        if (chat := chats.get_own(s, p, body.chat)) is None:
            raise HTTPException(404, "Chat nicht gefunden.")
        if body.statt is not None:
            old = chats.own_answer(s, p, body.statt)
            if old is None or old.chat_id != chat.id:
                raise HTTPException(404, "Antwort nicht gefunden.")
    wanted = [chat.project_id] if chat and chat.project_id else body.projekt
    numbers = None
    if wanted:
        projects = [proj.get_visible(s, p, x) for x in wanted]
        if None in projects:
            raise HTTPException(404, "Projekt nicht gefunden.")
        numbers = [x.number.lower() for x in projects]
    if not ai_answers.count_question(p.id):
        raise HTTPException(429, f"Höchstens {ai_answers.MAX_PER_HOUR} Fragen pro Stunde. Versuch es später nochmals.")
    if chat is not None:
        talk = chats.talk_before(s, p, get_index(), chat, old.position if old else None)
    hints = answers.hints(s, p, get_index(), body.q, without=(chat.id if chat else None))
    searcher = Searcher(get_index(), lambda t: proj.resolve_numbers(s, p, t), lambda f, v: site.resolve_field(s, p, f, v),
                        lambda t: tags.resolve(s, t))
    tagged = files_with_tags(s, body.tag)
    in_folder = bool(body.ordner and body.ordner.strip("/"))
    try:
        result = ai_answers.answer(
            s, p, searcher, body.q, talk=talk.turns, cited=talk.cited, hints=hints, with_files=body.normen != "nur",
            with_norms=body.normen != "aus" and not in_folder and tagged is None,
            project_numbers=numbers, ext=body.typ or None, sources=[str(x) for x in body.quelle], year=body.jahr,
            folder=body.ordner, subfolders=body.unterordner, only_docs=tagged)
    except ai_answers.AiError as exc:
        raise HTTPException(502, str(exc)) from exc
    # The AI takes its time: the chat or the answer may have been deleted meanwhile.
    if body.chat is not None:
        chat = chats.get_own(s, p, body.chat)
        old = chats.own_answer(s, p, body.statt) if body.statt else None
        if chat is None or (body.statt and old is None):
            return {**result, "chat_id": None, "answer_id": None}
    saved = chats.save(s, p, body.q.strip(), result, chat=chat,
                       project_id=wanted[0] if len(wanted) == 1 else None, replace=old)
    return {**result, "chat_id": str(saved.chat_id) if saved else None, "answer_id": str(saved.id) if saved else None}
