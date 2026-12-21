from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from .models import AuditEvent


def record(s: Session, actor_id: uuid.UUID | None, action: str, target: str | None = None, **detail: Any) -> None:
    """Append-only audit trail, written in the same transaction as the change."""
    s.add(AuditEvent(actor_id=actor_id, action=action, target=target, detail={k: str(v) for k, v in detail.items()}))
