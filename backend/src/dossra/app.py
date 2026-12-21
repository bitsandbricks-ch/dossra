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
from .modules import housekeeping, indexing, norms  # noqa: F401  isort: skip

log = logging.getLogger("dossra")


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    st = get_settings()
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
    from .api import admin, auth, projects, saved_searches, search, standort
    from .api import norms as norms_api

    app = FastAPI(title="Dossra", version=__version__, lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
    for r in (auth.router, search.router, projects.router, norms_api.router, admin.router, standort.router,
              saved_searches.router):
        app.include_router(r)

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
