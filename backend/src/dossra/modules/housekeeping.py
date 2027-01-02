"""Nightly clean-up: finished jobs older than 30 days, dead jobs older than 90 days, expired sessions,
and previews of files that no longer exist."""

from __future__ import annotations

from sqlalchemy import text

from ..core import jobs
from ..core.db import session_scope
from ..core.jobs import JobContext
from . import files


@jobs.handler("housekeeping.prune")
def prune(ctx: JobContext) -> dict:
    with session_scope() as s:
        done = s.execute(text("DELETE FROM job WHERE status IN ('succeeded', 'cancelled') "
                              "AND finished_at < now() - interval '30 days'")).rowcount
        dead = s.execute(text("DELETE FROM job WHERE status = 'dead' AND finished_at < now() - interval '90 days'")).rowcount
        sessions = s.execute(text("DELETE FROM user_session WHERE expires_at < now()")).rowcount
        previews = files.drop_orphan_previews(s)
    return {"jobs": done + dead, "sessions": sessions, "previews": previews}
