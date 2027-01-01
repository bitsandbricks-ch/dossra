"""The Dossra server: API, web UI and, by default, the embedded job workers and scheduler, all in one container."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .core import queue
from .core.config import get_settings
from .core.jobs import Worker
from .core.scheduler import Scheduler

# Job handlers register themselves on import.
from .modules import grundlagen, housekeeping, indexing, norms  # noqa: F401  isort: skip
from .geodata import service as _geodata  # noqa: F401  isort: skip
from .modules import site  # noqa: F401  isort: skip  (Grundstück tab, own line to keep merges simple)

log = logging.getLogger("dossra")


def _rebuild_if_needed() -> None:
    """After an upgrade that changed the index schema, the index starts empty: rebuild it from the database (#23)."""
    from .core import jobs
    from .core.db import session_scope
    from .search.index import SCHEMA_VERSION, get_index

    if getattr(get_index(), "needs_rebuild", False):
        log.info("index schema changed, rebuilding from the database")
        with session_scope() as s:
            jobs.enqueue(s, kind="index.rebuild", idempotency_key=f"rebuild:schema:{SCHEMA_VERSION}",
                         dedupe_key=jobs.ALL)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    st = get_settings()
    _rebuild_if_needed()
    tasks: list[asyncio.Task] = []
    workers = [Worker() for _ in range(st.embedded_workers)]
    sched = Scheduler() if st.embedded_scheduler else None
    if workers or sched:
        queue.start_listener()
    tasks += [asyncio.create_task(w.run_forever(), name=f"worker-{i}") for i, w in enumerate(workers)]
    if sched:
        tasks.append(asyncio.create_task(sched.run_forever(), name="scheduler"))
    try:
        yield
    finally:
        for w in workers:
            w.stop()
        if sched:
            sched.stop()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def create_app() -> FastAPI:
    from .api import (
        admin,
        admin_ai,
        admin_content,
        admin_duplicates,
        admin_exclusions,
        admin_jobs,
        admin_overview,
        ai,
        answers,
        auth,
        chats,
        daten,
        features,
        files,
        folders,
        grundstuecke,
        home,
        licence,
        module_settings,
        projects,
        saved_searches,
        search,
        standort,
    )
    from .api import grundlagen as grundlagen_api
    from .api import norms as norms_api
    from .api import site as site_api
    from .api import start as start_api
    from .api import tags as tags_api

    app = FastAPI(title="Dossra", version=__version__, lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
    for r in (auth.router, search.router, projects.router, norms_api.router, grundlagen_api.router, admin.router,
              admin_jobs.router, admin_duplicates.router, admin_content.router, admin_exclusions.router,
              admin_overview.router, features.router,
              standort.router,
              saved_searches.router, files.router, licence.router, home.router,
              folders.router, daten.router):
        app.include_router(r)
    app.include_router(ai.router)  # KI-Antworten (Idee 23)
    app.include_router(admin_ai.router)
    app.include_router(chats.router)
    app.include_router(answers.router)
    app.include_router(module_settings.router)
    app.include_router(site_api.router)  # Grundstück tab (own line to keep merges simple)
    app.include_router(grundstuecke.router)  # Grundstücke search (Idee 16)
    app.include_router(start_api.router)  # Start page (Idee 3)
    app.include_router(tags_api.router)  # Tags on files

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "version": __version__}

    web = Path(get_settings().web_dir) if get_settings().web_dir else None
    if web and (web / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            f = (web / path).resolve()
            if path and f.is_file() and web.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(web / "index.html")

    return app


app = create_app()
