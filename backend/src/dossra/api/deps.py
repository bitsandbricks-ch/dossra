"""FastAPI dependencies: the database session and the signed-in person."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Cookie, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core import auth
from ..core.db import session_scope


def db() -> Iterator[Session]:
    with session_scope() as s:
        yield s


# Commit before the response is sent, so the client never reads stale data (Vigildex rule).
DB = Depends(db, scope="function")


def principal(s: Session = DB, dossra_session: str | None = Cookie(default=None)) -> auth.Principal:
    p = auth.resolve(s, dossra_session)
    if p is None:
        raise HTTPException(401, "Bitte anmelden.")
    return p


def admin(p: auth.Principal = Depends(principal)) -> auth.Principal:
    if not p.is_admin:
        raise HTTPException(403, "Nur für Administratoren.")
    return p
