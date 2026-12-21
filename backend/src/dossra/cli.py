"""``dossra`` command line: migrate, bootstrap, serve, worker, scheduler, seed, seed-norms, add-source, licence."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import logging
import sys
import uuid
from importlib import resources
from pathlib import Path

from sqlalchemy import select


def _handlers() -> None:
    from .geodata import service  # noqa: F401
    from .modules import grundlagen, housekeeping, indexing, norms, parcel_data  # noqa: F401  (registers job handlers)


def cmd_migrate(_: argparse.Namespace) -> None:
    from .core.schema import migrate
    _handlers()
    migrate()
    print("Datenbank bereit.")


def cmd_bootstrap(_: argparse.Namespace) -> None:
    """migrate + first admin (DOSSRA_ADMIN_EMAIL/PASSWORD) + the bundled norm register and watches. Idempotent."""
    from .core import auth
    from .core.config import get_settings
    from .core.db import session_scope
    from .core.models import User, Watch
    from .core.schema import migrate
    from .modules.norms import upsert_norm
    _handlers()
    from .core import jobs
    migrate()
    st = get_settings()
    data = json.loads(resources.files("dossra.data").joinpath("norm_register.json").read_text("utf-8"))
    with session_scope() as s:
        if st.admin_email and st.admin_password and not s.scalar(select(User).where(User.role == "admin")):
            s.add(User(email=st.admin_email.lower(), name="Administrator", role="admin", nas_groups=[],
                       password_hash=auth.hash_password(st.admin_password)))
            print(f"Admin {st.admin_email} angelegt.")
        for row in data.get("norms", []):
            upsert_norm(s, row)
        for w in data.get("watches", []):
            if not s.scalar(select(Watch).where(Watch.url == w["url"])):
                s.add(Watch(name=w["name"], url=w["url"]))
        jobs.enqueue(s, kind="norms.reindex", dedupe_key=jobs.ALL)
    print(f"Normenregister: {len(data.get('norms', []))} Einträge.")


def cmd_serve(a: argparse.Namespace) -> None:
    import uvicorn
    uvicorn.run("dossra.app:app", host=a.host, port=a.port, proxy_headers=True, log_level="info")


def cmd_worker(a: argparse.Namespace) -> None:
    from .core import queue
    from .core.jobs import Worker
    _handlers()
    queue.start_listener()

    async def run() -> None:
        await asyncio.gather(*(Worker().run_forever() for _ in range(a.n)))
    asyncio.run(run())


def cmd_scheduler(_: argparse.Namespace) -> None:
    from .core.scheduler import Scheduler
    _handlers()
    asyncio.run(Scheduler().run_forever())


def _source_by_name(s, name: str | None):
    from .core.models import Source
    if not name:
        rows = list(s.scalars(select(Source)))
        return rows[0] if len(rows) == 1 else None
    return s.scalar(select(Source).where(Source.name == name))


def cmd_seed(a: argparse.Namespace) -> None:
    from .core.db import session_scope
    from .modules.seed import load
    _handlers()
    data = json.loads(Path(a.file).read_text("utf-8"))
    with session_scope() as s:
        src = _source_by_name(s, a.source)
        if src is None and (any(p.get("folders") for p in data.get("projects", [])) or data.get("access_rules")):
            print("Hinweis: keine Quelle gewählt (--source); Ordner und Regeln werden übersprungen.", file=sys.stderr)
        print(json.dumps(load(s, data, src)))


def cmd_seed_norms(a: argparse.Namespace) -> None:
    from .core.db import session_scope
    from .modules.norms import import_csv
    _handlers()
    with session_scope() as s:
        print(f"{import_csv(s, Path(a.file).read_text('utf-8-sig'))} Normen importiert.")


def cmd_add_source(a: argparse.Namespace) -> None:
    """For scripts and tests; offices add sources in the admin screen."""
    from .core import jobs
    from .core.crypto import seal
    from .core.db import session_scope
    from .core.models import Source
    from .providers.runtime import registry
    _handlers()
    cls = registry().get(a.provider)
    settings = cls.Settings.model_validate(json.loads(a.settings)).model_dump(mode="json")
    secrets = {}
    for f in cls.manifest.secrets:
        secrets[f.key] = getpass.getpass(f"{f.label}: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
    with session_scope() as s:
        src = Source(id=uuid.uuid4(), name=a.name, provider_id=a.provider, settings=settings,
                     default_groups=a.groups.split(",") if a.groups else [], ocr_enabled=not a.no_ocr)
        src.secrets_enc = seal(secrets, f"source:{src.id}") if secrets else None
        s.add(src)
        s.flush()
        jobs.enqueue(s, kind="sources.sync", payload={"source_id": str(src.id)}, dedupe_key=str(src.id))
        print(src.id)


def cmd_licence(a: argparse.Namespace) -> None:
    """Show the licence state, or install a key from a file (same as System › Module und Lizenz in the web UI)."""
    from .core.db import session_scope
    from .core.licence import LicenceError
    from .modules import licence
    with session_scope() as s:
        if a.install:
            try:
                licence.install(s, Path(a.install).read_text(encoding="utf-8"), actor_id=None)
            except LicenceError as exc:
                sys.exit(f"Nicht installiert: {exc}")
            print("Lizenzschlüssel installiert.")
        out = licence.status(s).as_dict(full=True, usage=licence.usage(s))
        out["modules"] = {m.manifest.id: m.label for m in licence.modules(s)}
        print(json.dumps(out, indent=2, ensure_ascii=False))


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    ap = argparse.ArgumentParser(prog="dossra")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate").set_defaults(fn=cmd_migrate)
    sub.add_parser("bootstrap").set_defaults(fn=cmd_bootstrap)
    p = sub.add_parser("serve")
    p.add_argument("--host", default="0.0.0.0")  # noqa: S104 - inside the container
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(fn=cmd_serve)
    p = sub.add_parser("worker")
    p.add_argument("-n", type=int, default=2)
    p.set_defaults(fn=cmd_worker)
    sub.add_parser("scheduler").set_defaults(fn=cmd_scheduler)
    p = sub.add_parser("seed")
    p.add_argument("file")
    p.add_argument("--source", help="Name der Quelle für Projektordner und Ordnerregeln")
    p.set_defaults(fn=cmd_seed)
    p = sub.add_parser("seed-norms")
    p.add_argument("file")
    p.set_defaults(fn=cmd_seed_norms)
    p = sub.add_parser("licence", help="show the licence state or install a key")
    p.add_argument("--install", metavar="FILE", help="licence key file to install")
    p.set_defaults(fn=cmd_licence)
    p = sub.add_parser("add-source")
    p.add_argument("name")
    p.add_argument("--provider", default="smb.share")
    p.add_argument("--settings", required=True, help='JSON, z. B. {"server": "nas", "share": "Projekte", ...}')
    p.add_argument("--groups", default="", help="Standardgruppen, kommagetrennt")
    p.add_argument("--no-ocr", action="store_true")
    p.set_defaults(fn=cmd_add_source)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
