"""Installed licence keys: install one, find the one that applies, and the indexing gate. Ported from Vigildex's
modules/licensing/service.py, for one office per installation. Format and states: ``core/licence.py``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import audit, module_registry
from ..core.config import get_settings
from ..core.licence import LicenceError, LicencePayload, LicenceStatus, TrustedKey, VerifiedLicence, evaluate, load_trust, verify
from ..core.models import Licence, Source, User

_test_trust: list[TrustedKey] | None = None


@lru_cache
def _shipped_trust() -> tuple[TrustedKey, ...]:
    return tuple(load_trust())


def trust() -> list[TrustedKey]:
    """The public keys that may issue licences: ``data/licence_trust.json`` (or the keys a test set)."""
    return _test_trust if _test_trust is not None else list(_shipped_trust())


def set_trust_for_tests(keys: list[TrustedKey] | None) -> None:
    global _test_trust
    _test_trust = keys


def _allow_dev() -> bool:
    return get_settings().env == "development"


def effective(s: Session, now: datetime) -> tuple[VerifiedLicence | None, str | None]:
    """The licence that applies now: the most recently issued one whose window (not_before .. end of grace) contains
    ``now``; failing that, the most recently issued valid one (to report expiry). Returns (licence, problem)."""
    rows = list(s.scalars(select(Licence).order_by(Licence.issued_at.desc())))
    if not rows:
        return None, None
    good: list[VerifiedLicence] = []
    problem = None
    for r in rows:
        try:
            good.append(verify(r.text, trust(), allow_dev=_allow_dev()))
        except LicenceError as exc:
            problem = problem or str(exc)
    if not good:
        return None, problem
    for v in good:
        if v.payload.not_before <= now < v.payload.grace_ends_at:
            return v, None
    return good[0], None


def status(s: Session, now: datetime | None = None) -> LicenceStatus:
    now = now or datetime.now(UTC)
    lic, problem = effective(s, now)
    return evaluate(lic.payload if lic else None, now, env=get_settings().env, invalid_reason=problem,
                    dev_key=bool(lic and lic.dev_key))


def modules(s: Session, now: datetime | None = None) -> list[module_registry.ModuleStatus]:
    """Each module's state under the licence that applies now (ADR-0001). Without a key, a lab or development
    install runs every module; production runs none."""
    now = now or datetime.now(UTC)
    lic, everything_on = _claims(s, now)
    return module_registry.module_states(lic, now, everything_on=everything_on)


def _claims(s: Session, now: datetime) -> tuple[LicencePayload | None, bool]:
    """The licence that applies, and whether everything runs without one (lab or development, no key installed)."""
    lic, problem = effective(s, now)
    everything_on = lic is None and problem is None and get_settings().env in ("lab", "development")
    return (lic.payload if lic else None), everything_on


def licensed_cantons(s: Session, now: datetime | None = None) -> frozenset[str] | None:
    """Canton codes whose data may be queried; None = every canton. The office's own switches come on top
    (``geodata.is_enabled``). Stored data stays readable without it."""
    now = now or datetime.now(UTC)
    lic, everything_on = _claims(s, now)
    return module_registry.licensed_cantons(lic, now, everything_on=everything_on)


def module_allowed(s: Session, module_id: str) -> bool:
    """The gate for new work in a module (imports, edits, module jobs). Never ask it for reading or search: an
    ended module stays readable. Unknown ids are refused."""
    return any(m.manifest.id == module_id and m.writable for m in modules(s))


def indexing_allowed(s: Session) -> bool:
    """The gate for reading sources and indexing files. Search, files, projects and norms never ask this."""
    return status(s).indexing


def usage(s: Session) -> dict[str, int]:
    """What the soft limits count: active people and sources."""
    return {"users": s.scalar(select(func.count()).select_from(User).where(User.active)) or 0,
            "sources": s.scalar(select(func.count()).select_from(Source)) or 0}


def install(s: Session, text: str, *, actor_id: uuid.UUID | None, now: datetime | None = None) -> Licence:
    """Check and store a licence key. Installing the same key again changes nothing."""
    now = now or datetime.now(UTC)
    v = verify(text, trust(), allow_dev=_allow_dev())
    p = v.payload
    if now >= p.grace_ends_at:
        raise LicenceError(f"Dieser Lizenzschlüssel ist am {p.expires_at.strftime('%d.%m.%Y')} abgelaufen.")
    existing = s.scalar(select(Licence).where(Licence.licence_id == p.licence_id))
    if existing is not None:
        if existing.text.strip() != v.text.strip():
            raise LicenceError("Ein anderer Lizenzschlüssel mit derselben Nummer ist schon installiert.")
        return existing
    row = Licence(licence_id=p.licence_id, key_id=v.key_id, issued_at=p.issued_at, expires_at=p.expires_at,
                  text=v.text, installed_by=actor_id)
    s.add(row)
    s.flush()
    audit.record(s, actor_id, "licence.install", p.licence_id, licensee=p.licensee.name,
                 expires_at=p.expires_at.isoformat(), key_id=v.key_id, dev_key=v.dev_key)
    return row
