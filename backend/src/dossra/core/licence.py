"""Licence keys: the text format, signature check and what a licence means right now. Ported from Vigildex
(domain/licensing: codec.py, model.py, status.py), cut down for one office per installation. See docs/licensing.md.

Pure code, no database. Storing and installing licences: ``modules/licence.py``. API: ``api/licence.py``. Issuing
licences: ``tools/licensing/dossra_licence.py`` (not part of the image).

The rule the rest of the code relies on: a licence never locks away data. Without a valid licence, search, files,
projects and norms keep working; only indexing pauses (no new or changed files are read from the sources).
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .signing import PrivateKey, PublicKey

BEGIN = "-----BEGIN DOSSRA LICENCE-----"
END = "-----END DOSSRA LICENCE-----"
MAX_TEXT = 64 * 1024
PURPOSE = "licence"
FORMAT = "dossra-licence/2"  # what the issuing tool writes; "dossra-licence/1" keys are still read (Basis only)
FORMAT_V1 = "dossra-licence/1"
OFFICE_TZ = ZoneInfo("Europe/Zurich")  # module and content dates are calendar days in Swiss time
ID_PATTERN = r"^[a-z][a-z0-9_]{1,39}$"
TRUST_FILE = Path(__file__).resolve().parent.parent / "data" / "licence_trust.json"
DEFAULT_GRACE_DAYS = 30
WARN_DAYS = 30


class LicenceError(ValueError):
    """The text is not a valid licence. The message (German) is shown to the office admin."""


# --- the signed content -----------------------------------------------------------------------------------------

class Licensee(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    reference: str | None = Field(default=None, max_length=100, description="customer number")
    contact: str | None = Field(default=None, max_length=320)


class Limits(BaseModel):
    """Soft limits: going over them shows a warning to admins, it never blocks anything. None = unlimited."""

    model_config = ConfigDict(extra="forbid")
    users: int | None = Field(default=None, ge=1)
    sources: int | None = Field(default=None, ge=1)


class ModuleClaim(BaseModel):
    """One licensed module (ADR-0001). ``until`` is the last day it may be used (Swiss time); none = to the end of
    the licence. A trial (``trial``) has no grace period after ``until``."""

    model_config = ConfigDict(extra="forbid")
    until: date | None = None
    trial: bool = False


class ContentClaim(BaseModel):
    """One content pack (norm register, canton data, ...). ``scope`` narrows it, e.g. canton codes."""

    model_config = ConfigDict(extra="forbid")
    until: date | None = None
    scope: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("scope")
    @classmethod
    def _scope(cls, v: list[str]) -> list[str]:
        if any(not (1 <= len(x) <= 40) for x in v):
            raise ValueError("scope entries must be 1 to 40 characters")
        return v


class Download(BaseModel):
    """For fetching module packages later (ADR-0001 step 8). Never shown in the API."""

    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=16, max_length=200)


def local_day(dt: datetime) -> date:
    return dt.astimezone(OFFICE_TZ).date()


class LicencePayload(BaseModel):
    """Unknown fields are refused, so an old Dossra never silently ignores a new restriction.

    Version 1 keys (``dossra-licence/1``) have no ``modules``, ``content`` or ``download`` and mean Dossra Basis only.
    Version 2 adds them (ADR-0001). Older Dossra releases refuse version 2 keys, so a key never means less than it
    says."""

    model_config = ConfigDict(extra="forbid")
    format: Literal["dossra-licence/1", "dossra-licence/2"]
    licence_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$")
    issued_at: datetime
    not_before: datetime
    expires_at: datetime
    grace_days: int = Field(default=DEFAULT_GRACE_DAYS, ge=0, le=90)
    licensee: Licensee
    limits: Limits = Field(default_factory=Limits)
    evaluation: bool = False
    modules: dict[str, ModuleClaim] = Field(default_factory=dict)
    content: dict[str, ContentClaim] = Field(default_factory=dict)
    download: Download | None = None

    @field_validator("issued_at", "not_before", "expires_at")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("timestamps need a time zone")
        return v

    @model_validator(mode="after")
    def _window(self) -> LicencePayload:
        if not self.not_before < self.expires_at:
            raise ValueError("not_before must be before expires_at")
        if self.format == FORMAT_V1 and (self.modules or self.content or self.download):
            raise ValueError("modules, content and download need dossra-licence/2")
        last_day = local_day(self.expires_at)
        for name, claims in (("modules", self.modules), ("content", self.content)):
            for k, c in claims.items():
                if not re.match(ID_PATTERN, k):
                    raise ValueError(f"{name}: bad id {k!r}")
                if c.until is not None and c.until > last_day:
                    raise ValueError(f"{name}.{k}.until is after the licence ends")
        return self

    @property
    def grace_ends_at(self) -> datetime:
        return self.expires_at + timedelta(days=self.grace_days)


# --- text format and signature ----------------------------------------------------------------------------------
#
#   -----BEGIN DOSSRA LICENCE-----
#   <base64 of {"v": 1, "payload": "<base64 of the payload JSON>", "sig": {...}}, 64 characters per line>
#   -----END DOSSRA LICENCE-----
#
# The signature covers the payload bytes exactly as sent, so no JSON canonicalisation is needed.

@dataclass(frozen=True)
class TrustedKey:
    key: PublicKey
    dev: bool  # development keys are refused unless DOSSRA_ENV=development
    comment: str


@dataclass(frozen=True)
class VerifiedLicence:
    payload: LicencePayload
    key_id: str
    dev_key: bool
    text: str


def load_trust(path: Path | None = None) -> list[TrustedKey]:
    doc = json.loads((path or TRUST_FILE).read_text(encoding="utf-8"))
    return [TrustedKey(PublicKey.from_wire(k), bool(k.get("dev", False)), str(k.get("comment", "")))
            for k in doc.get("keys", [])]


def encode(payload: LicencePayload | dict[str, Any], signer: PrivateKey) -> str:
    data = payload if isinstance(payload, dict) else payload.model_dump(mode="json", exclude_none=True)
    LicencePayload.model_validate(data)  # never sign something Dossra would refuse
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    env = {"v": 1, "payload": base64.b64encode(raw).decode(), "sig": signer.sign(PURPOSE, raw)}
    body = base64.b64encode(json.dumps(env, separators=(",", ":")).encode()).decode()
    return "\n".join([BEGIN, *(body[i : i + 64] for i in range(0, len(body), 64)), END]) + "\n"


def _envelope(text: str) -> dict[str, Any]:
    if len(text) > MAX_TEXT:
        raise LicenceError("Der Lizenztext ist zu lang.")
    t = text.strip()
    if not (t.startswith(BEGIN) and t.endswith(END)):
        raise LicenceError("Das ist kein Dossra-Lizenzschlüssel (die BEGIN- und END-Zeilen fehlen).")
    try:
        env = json.loads(base64.b64decode("".join(t[len(BEGIN) : -len(END)].split()), validate=True))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise LicenceError("Der Lizenzschlüssel ist beschädigt. Bitte vollständig kopieren.") from None
    if not isinstance(env, dict) or env.get("v") != 1 or not isinstance(env.get("payload"), str):
        raise LicenceError("Dieses Lizenzformat kennt diese Dossra-Version nicht.")
    return env


def verify(text: str, trust: list[TrustedKey], *, allow_dev: bool) -> VerifiedLicence:
    """Check the signature against the trusted keys, then the content. Dates are judged by ``evaluate``."""
    env = _envelope(text)
    try:
        raw = base64.b64decode(env["payload"], validate=True)
    except (binascii.Error, ValueError):
        raise LicenceError("Der Lizenzschlüssel ist beschädigt. Bitte vollständig kopieren.") from None
    sig = env.get("sig")
    kid = sig.get("kid") if isinstance(sig, dict) else None
    key = next((k for k in trust if k.key.kid == kid), None)
    if key is None or (key.dev and not allow_dev):
        raise LicenceError("Der Lizenzschlüssel stammt nicht von einem vertrauenswürdigen Aussteller.")
    if not key.key.verify(PURPOSE, raw, sig):
        raise LicenceError("Die Signatur des Lizenzschlüssels ist ungültig.")
    try:
        payload = LicencePayload.model_validate_json(raw)
    except ValidationError:
        raise LicenceError("Diese Dossra-Version versteht den Inhalt des Lizenzschlüssels nicht.") from None
    return VerifiedLicence(payload=payload, key_id=key.key.kid, dev_key=key.dev, text=text.strip() + "\n")


# --- what the licence means now ---------------------------------------------------------------------------------

Env = Literal["production", "lab", "development"]

# state -> is indexing on?
STATES = {
    "lab": True,  # DOSSRA_ENV=lab without a licence: everything on, banner "Testinstallation"
    "development": True,  # DOSSRA_ENV=development without a licence (tests, a developer's machine)
    "missing": False,  # production without a licence
    "valid": True,
    "expiring": True,  # valid, ends within WARN_DAYS
    "grace": True,  # past expires_at but within grace_days: still on, urgent warning
    "expired": False,  # past the grace period
    "not_yet_valid": False,
    "invalid": False,  # a stored licence no longer verifies (trusted keys changed, edited row)
}

LAB_WARNING = "Testinstallation, nicht für den produktiven Einsatz."
PAUSED = "Die Indexierung ist pausiert: neue und geänderte Dateien werden nicht mehr gelesen. Die Suche läuft weiter."


def _d(dt: datetime) -> str:
    return dt.strftime("%d.%m.%Y")


@dataclass(frozen=True)
class LicenceStatus:
    state: str
    licence: LicencePayload | None = None
    warnings: list[str] = field(default_factory=list)
    days_left: int | None = None
    dev_key: bool = False
    lab: bool = False  # DOSSRA_ENV=lab: banner on every page, whatever the licence

    @property
    def indexing(self) -> bool:
        """Whether sources may be read and files indexed. Search never depends on this."""
        return STATES[self.state]

    def as_dict(self, *, full: bool, usage: dict[str, int] | None = None) -> dict[str, Any]:
        out: dict[str, Any] = {"state": self.state, "indexing": self.indexing, "days_left": self.days_left,
                               "lab": self.lab, "warnings": list(self.warnings)}
        if not full:
            return out
        lic = self.licence
        limits = lic.limits.model_dump() if lic else {"users": None, "sources": None}
        usage = usage or {}
        over = [k for k, v in limits.items() if v is not None and usage.get(k, 0) > v]
        out["warnings"] += [f"Mehr {'Personen' if k == 'users' else 'Quellen'} als lizenziert: {usage[k]} von {limits[k]}."
                            for k in over]
        out |= {
            "limits": limits,
            "usage": usage,
            "dev_key": self.dev_key,
            "licence": None if lic is None else {
                "licence_id": lic.licence_id,
                "licensee": lic.licensee.model_dump(),
                "issued_at": lic.issued_at.isoformat(),
                "not_before": lic.not_before.isoformat(),
                "expires_at": lic.expires_at.isoformat(),
                "grace_days": lic.grace_days,
                "grace_ends_at": lic.grace_ends_at.isoformat(),
                "evaluation": lic.evaluation,
                "format": lic.format,
            },
        }
        return out


def evaluate(licence: LicencePayload | None, now: datetime, *, env: Env, invalid_reason: str | None = None,
             dev_key: bool = False) -> LicenceStatus:
    """The state of an installation at ``now``. ``env`` (DOSSRA_ENV) only decides what "no licence" means."""
    lab = env == "lab"
    pre = [LAB_WARNING] if lab else []
    if invalid_reason:
        return LicenceStatus("invalid", warnings=[*pre, f"Lizenz ungültig: {invalid_reason}", PAUSED], lab=lab)
    if licence is None:
        if env == "production":
            return LicenceStatus("missing", warnings=["Kein Lizenzschlüssel installiert. " + PAUSED])
        return LicenceStatus(env, warnings=pre, lab=lab)

    days_left = (licence.expires_at - now).days
    if now < licence.not_before:
        state, warn = "not_yet_valid", [f"Die Lizenz gilt ab {_d(licence.not_before)}. " + PAUSED]
    elif now < licence.expires_at:
        state = "expiring" if licence.expires_at - now <= timedelta(days=WARN_DAYS) else "valid"
        warn = [f"Die Lizenz läuft am {_d(licence.expires_at)} ab (noch {max(days_left, 0)} Tage)."] \
            if state == "expiring" else []
    elif now < licence.grace_ends_at:
        state = "grace"
        warn = [f"Die Lizenz ist am {_d(licence.expires_at)} abgelaufen. Ab {_d(licence.grace_ends_at)} "
                "pausiert die Indexierung. Die Suche läuft weiter."]
    else:
        state, warn = "expired", [f"Die Lizenz ist am {_d(licence.expires_at)} abgelaufen. " + PAUSED]
    if licence.evaluation and STATES[state]:
        warn.append("Testlizenz: nicht für den produktiven Einsatz.")
    return LicenceStatus(state, licence, warnings=[*pre, *warn], days_left=days_left, dev_key=dev_key, lab=lab)
