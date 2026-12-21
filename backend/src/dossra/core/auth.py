"""Local accounts with Argon2id passwords and server-side sessions (cookie holds a random token; the DB holds its
SHA-384 hash), as in Vigildex. Synology DSM LDAP sign-in is on the backlog."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import ROLE_ADMIN, User, UserSession

COOKIE = "dossra_session"
_ph = PasswordHasher()
_DUMMY = _ph.hash("timing-equaliser")


def hash_password(pw: str) -> str:
    if len(pw) < 10:
        raise ValueError("Das Passwort braucht mindestens 10 Zeichen.")
    return _ph.hash(pw)


def _token_hash(token: str) -> str:
    return hashlib.sha384(token.encode()).hexdigest()


@dataclass(frozen=True)
class Principal:
    id: uuid.UUID
    email: str
    name: str
    role: str
    nas_groups: tuple[str, ...]

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN


def principal_of(u: User) -> Principal:
    return Principal(u.id, u.email, u.name, u.role, tuple(u.nas_groups or ()))


def authenticate(s: Session, email: str, password: str) -> User | None:
    u = s.scalar(select(User).where(User.email == email.strip().lower()))
    try:
        if u is None or not u.active or not u.password_hash:
            _ph.verify(_DUMMY, password + "x")  # same work for unknown users
            return None
        _ph.verify(u.password_hash, password)
    except (VerificationError, InvalidHashError):
        return None
    if _ph.check_needs_rehash(u.password_hash):
        u.password_hash = _ph.hash(password)
    u.last_login_at = datetime.now(UTC)
    return u


def create_session(s: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    s.add(UserSession(token_hash=_token_hash(token), user_id=user.id,
                      expires_at=datetime.now(UTC) + timedelta(hours=get_settings().session_hours)))
    return token


def end_session(s: Session, token: str) -> None:
    s.execute(delete(UserSession).where(UserSession.token_hash == _token_hash(token)))


def resolve(s: Session, token: str | None) -> Principal | None:
    if not token:
        return None
    row = s.execute(select(User).join(UserSession, UserSession.user_id == User.id)
                    .where(UserSession.token_hash == _token_hash(token), UserSession.expires_at > datetime.now(UTC),
                           User.active)).scalar()
    return principal_of(row) if row else None
