"""Issue Dossra licence keys. Seller-side tool (Mike): NOT part of the Docker image. Ported from Vigildex's
tools/licensing/vxlicence.py.

Run it from the backend environment, ideally on an offline machine:

    cd backend
    uv run python ../tools/licensing/dossra_licence.py keygen --out /secure/dossra-licence-2027.key [--dev]
    uv run python ../tools/licensing/dossra_licence.py issue --key /secure/dossra-licence-2027.key \\
        --licensee "Muster Architektur AG" --reference K-1001 --days 365 [--users 15] [--sources 2] \\
        [--evaluation] [--module architektur] [--trial ingenieur] [--content kantone:SZ,ZG] \\
        --out muster-2027.licence
    uv run python ../tools/licensing/dossra_licence.py inspect muster-2027.licence

The private key file is sealed with a passphrase (Argon2id + AES-256-GCM). The passphrase comes from the terminal or
DOSSRA_LICENCE_PASSPHRASE. ``keygen`` prints the public entry for backend/src/dossra/data/licence_trust.json. Every
issued key is appended to ``<key>.issued.jsonl`` next to the key file, so you can always answer "what did I issue
to whom".
"""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dossra.core import licence
from dossra.core.licence import LicencePayload
from dossra.core.signing import PrivateKey, WrongPassphrase, open_with_passphrase, seal_with_passphrase

KEY_AAD = b"dossra-licence-issuing-key/1"


def _passphrase(confirm: bool) -> str:
    env = os.environ.get("DOSSRA_LICENCE_PASSPHRASE")
    if env:
        return env
    p = getpass.getpass("key passphrase (16+ characters): ")
    if confirm and getpass.getpass("repeat: ") != p:
        sys.exit("passphrases differ")
    return p


def keygen(a: argparse.Namespace) -> None:
    out = Path(a.out)
    if out.exists():
        sys.exit(f"{out} exists; refusing to overwrite a signing key")
    key = PrivateKey.generate()
    pub = key.public()
    doc = {
        "format": "dossra-licence-key/1",
        "dev": a.dev,
        "created_at": datetime.now(UTC).isoformat(),
        "public": pub.wire(),
        "sealed_seeds": base64.b64encode(seal_with_passphrase(key.seeds(), _passphrase(True), KEY_AAD)).decode(),
    }
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(doc, f, indent=2)
    entry = {**pub.wire(), "dev": a.dev, "comment": a.comment or ("DEV ONLY" if a.dev else "production licence key")}
    print(f"key written to {out} (kid {pub.kid}). Add this entry to backend/src/dossra/data/licence_trust.json:")
    print(json.dumps(entry, indent=2))


def _load_key(path: Path) -> tuple[PrivateKey, dict]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    try:
        seeds = open_with_passphrase(base64.b64decode(doc["sealed_seeds"]), _passphrase(False), KEY_AAD)
    except WrongPassphrase:
        sys.exit("wrong passphrase or damaged key file")
    key = PrivateKey.from_seeds(seeds)
    if key.public().wire() != doc["public"]:
        sys.exit("key file is inconsistent")
    return key, doc


def _claim(spec: str) -> tuple[str, str | None, list[str]]:
    """"ID", "ID@2027-06-30", "ID:SZ,ZG" or "ID@2027-06-30:SZ,ZG" -> (id, until, scope)."""
    head, _, scope = spec.partition(":")
    mid, _, until = head.partition("@")
    return mid.strip(), (until.strip() or None), [x.strip() for x in scope.split(",") if x.strip()]


def _extras(a: argparse.Namespace, start: datetime) -> dict:
    """modules, content and download for a version 2 key (ADR-0001)."""
    modules: dict[str, dict] = {}
    for spec in a.module or []:
        mid, until, _ = _claim(spec)
        modules[mid] = {"until": until} if until else {}
    for spec in a.trial or []:
        mid, until, _ = _claim(spec)
        default = (start + timedelta(days=a.trial_days - 1)).date().isoformat()  # the start day counts
        modules[mid] = {"until": until or default, "trial": True}
    content: dict[str, dict] = {}
    for spec in a.content or []:
        cid, until, scope = _claim(spec)
        content[cid] = {k: v for k, v in (("until", until), ("scope", scope)) if v}
    out: dict = {"modules": modules, "content": content}
    if a.download_token:
        out["download"] = {"token": a.download_token}
    return out


def issue(a: argparse.Namespace) -> None:
    key, doc = _load_key(Path(a.key))
    now = datetime.now(UTC).replace(microsecond=0)
    start = datetime.fromisoformat(a.start).astimezone(UTC) if a.start else now
    limits = {k: v for k in ("users", "sources") if (v := getattr(a, k)) is not None}
    payload = LicencePayload.model_validate({
        "format": licence.FORMAT,
        "licence_id": a.licence_id or f"DXL-{now:%Y%m%d}-{uuid.uuid4().hex[:8].upper()}",
        "issued_at": now.isoformat(),
        "not_before": start.isoformat(),
        "expires_at": (start + timedelta(days=a.days)).isoformat(),
        "grace_days": a.grace_days,
        "licensee": {"name": a.licensee, "reference": a.reference, "contact": a.contact},
        "limits": limits,
        "evaluation": a.evaluation,
        **_extras(a, start),
    })
    Path(a.out).write_text(licence.encode(payload, key), encoding="utf-8")
    log = Path(a.key).with_suffix(".issued.jsonl")
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({**payload.model_dump(mode="json"), "key_id": key.public().kid,
                            "dev_key": doc.get("dev", False)}) + "\n")
    print(f"licence {payload.licence_id} written to {a.out}; logged in {log}")


def inspect(a: argparse.Namespace) -> None:
    text = Path(a.file).read_text(encoding="utf-8")
    trust = licence.load_trust(Path(a.trust) if a.trust else None)
    try:
        v = licence.verify(text, trust, allow_dev=True)
    except licence.LicenceError as exc:
        sys.exit(f"NOT VALID: {exc}")
    print(json.dumps({"key_id": v.key_id, "dev_key": v.dev_key, **v.payload.model_dump(mode="json")}, indent=2))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="dossra_licence", description="Issue and inspect Dossra licence keys.")
    sub = p.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen", help="create a passphrase-sealed issuing key")
    k.add_argument("--out", required=True)
    k.add_argument("--dev", action="store_true", help="development key: accepted only with DOSSRA_ENV=development")
    k.add_argument("--comment")
    k.set_defaults(fn=keygen)
    i = sub.add_parser("issue", help="sign a licence key for an office")
    i.add_argument("--key", required=True)
    i.add_argument("--licensee", required=True, help="the office's name")
    i.add_argument("--reference", help="customer number")
    i.add_argument("--contact")
    i.add_argument("--days", type=int, default=365)
    i.add_argument("--start", help="ISO date the licence starts (default now)")
    i.add_argument("--grace-days", type=int, default=licence.DEFAULT_GRACE_DAYS)
    i.add_argument("--users", type=int, help="soft limit on active people (default unlimited)")
    i.add_argument("--sources", type=int, help="soft limit on sources (default unlimited)")
    i.add_argument("--evaluation", action="store_true", help="mark as a trial licence")
    i.add_argument("--module", action="append", metavar="ID[@DATE]",
                   help="licensed module, e.g. architektur or architektur@2027-06-30 (default: to the licence end)")
    i.add_argument("--trial", action="append", metavar="ID[@DATE]",
                   help="trial module, e.g. ingenieur (default: --trial-days from the start, no grace period)")
    i.add_argument("--trial-days", type=int, default=30)
    i.add_argument("--content", action="append", metavar="ID[@DATE][:SCOPE,...]",
                   help="content pack, e.g. normen or kantone:SZ,ZG,LU,ZH")
    i.add_argument("--download-token", help="token for fetching module packages later")
    i.add_argument("--licence-id")
    i.add_argument("--out", required=True)
    i.set_defaults(fn=issue)
    n = sub.add_parser("inspect", help="verify and print a licence key")
    n.add_argument("file")
    n.add_argument("--trust", help="trusted keys JSON (default: the one in the backend)")
    n.set_defaults(fn=inspect)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
