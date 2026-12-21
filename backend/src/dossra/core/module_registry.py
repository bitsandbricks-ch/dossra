"""Dossra Basis and the modules, and what the licence says about each one right now (ADR-0001, board "Idee 20").

The six modules are declared here as plain data (manifests) for now. Later each module becomes its own package with
the manifest inside it (ADR-0001 steps 3, 4 and 6); this file then only keeps Basis and the registry.

Pure code, no database: ``modules/licence.py`` finds the licence that applies and calls ``module_states``.

The rule: a licence never locks data away. An ended module stays readable and search keeps working; only new work
in that module stops (``ModuleStatus.writable``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from .licence import LicencePayload, local_day


@dataclass(frozen=True)
class AddOn:
    """A content pack a module can carry. ``id`` is the key in the licence's ``content``."""

    id: str
    label: str
    note: str  # right-hand text on the card: "inbegriffen", "pro Kanton", "Zusatz", ...
    scoped: bool = False  # the licence's scope (e.g. canton codes) is shown after the label


@dataclass(frozen=True)
class ModuleManifest:
    """What a module is. ``id`` is the key in the licence's ``modules``."""

    id: str
    name: str
    tagline: str
    includes: tuple[str, ...]
    add_ons: tuple[AddOn, ...] = ()


BASIS = ModuleManifest(
    id="basis",
    name="Dossra Basis",
    tagline="Immer dabei",
    includes=("Dateisuche", "OCR", "Dateiansicht", "Projekte", "Versionen", "Notizen", "Doppelte", "Übersicht",
              "Datenquellen (SMB, NFS, Cloud)", "Rechte", "Grundpaket Schweiz"),
)

# Projekte belongs to Basis (Mike, ADR-0001): modules add their own fields and pages to it, so none lists it here.
MODULES: tuple[ModuleManifest, ...] = (
    ModuleManifest("architektur", "Modul Architektur", "Für Architekturbüros",
                   ("Pläne und 3D", "Grundstücke", "Grundlagen Bau CH"),
                   (AddOn("kantone", "Kantone", "inbegriffen", scoped=True),
                    AddOn("kantone_weitere", "Weitere Kantone", "pro Kanton", scoped=True),
                    AddOn("normen", "Normenregister-Abo", "monatlich aktualisiert"),
                    AddOn("grundstuecke_plus", "Grundstücke Plus (Gefahren, Denkmal, Amtsblatt)", "Zusatz"))),
    ModuleManifest("ingenieur", "Modul Ingenieur", "Statik, HLKSE, Bauphysik",
                   ("Pläne und 3D", "Eurocodes-Register", "Baugrund"),
                   (AddOn("normen_ingenieur", "Normenregister-Abo", "monatlich"),)),
    ModuleManifest("tech", "Modul Tech", "IT- und Technikfirmen",
                   ("Verträge und Lizenzen", "Code-Suche", "ISO/DSG-Pakete"),
                   (AddOn("ech", "eCH-Register", "Zusatz"),)),
    ModuleManifest("treuhand", "Modul Treuhand", "Mandanten, Steuern, Fristen",
                   ("Mandanten", "QR-Rechnungen", "Steuern", "Aufbewahrung")),
    ModuleManifest("immobilien", "Modul Immobilien", "Liegenschaften verwalten",
                   ("Liegenschaften", "Mietverträge", "Grundstücke")),
    ModuleManifest("privat", "Modul Privat", "Für das Familien-NAS",
                   ("Steuerordner", "Rechnungen", "Fristen", "Fotos")),
)

BY_ID = {m.id: m for m in MODULES}

# state -> may new work start in the module? Reading and search never depend on this.
STATES = {
    "active": True,  # licensed (or a lab/development install without a key)
    "trial": True,  # trial key, until the last trial day
    "grace": True,  # licensed module past its end, within the licence's grace days
    "expired": False,  # ended: data stays, pages read-only, search keeps working
    "not_licensed": False,  # never in the licence: card only
}


def _days(n: int) -> str:
    return "1 Tag" if n == 1 else f"{n} Tage"


@dataclass(frozen=True)
class AddOnStatus:
    add_on: AddOn
    licensed: bool
    until: date | None = None
    scope: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        label = self.add_on.label
        if self.add_on.scoped and self.scope:
            label = f"{label} {', '.join(self.scope)}"
        return {"id": self.add_on.id, "label": label, "note": self.add_on.note, "licensed": self.licensed,
                "until": self.until.isoformat() if self.until else None, "scope": list(self.scope)}


@dataclass(frozen=True)
class ModuleStatus:
    manifest: ModuleManifest
    state: str
    until: date | None = None  # last day of use
    days_left: int | None = None  # trial and grace: days left including today
    add_ons: list[AddOnStatus] = field(default_factory=list)

    @property
    def writable(self) -> bool:
        """Whether new work (imports, edits, module jobs) may start. Data stays readable either way."""
        return STATES[self.state]

    @property
    def label(self) -> str:
        if self.state == "trial":
            return f"Test, noch {_days(self.days_left or 0)}"
        if self.state == "grace":
            return f"Abgelaufen, noch {_days(self.days_left or 0)} nutzbar"
        return {"active": "Aktiv", "expired": "Abgelaufen, nur lesen", "not_licensed": "Nicht lizenziert"}[self.state]

    def as_dict(self) -> dict[str, Any]:
        m = self.manifest
        return {"id": m.id, "name": m.name, "tagline": m.tagline, "includes": list(m.includes), "state": self.state,
                "label": self.label, "writable": self.writable, "readable": True,
                "until": self.until.isoformat() if self.until else None, "days_left": self.days_left,
                "add_ons": [a.as_dict() for a in self.add_ons]}


def _content(m: ModuleManifest, lic: LicencePayload | None, today: date) -> list[AddOnStatus]:
    out = []
    for a in m.add_ons:
        c = lic.content.get(a.id) if lic else None
        if c is None:
            out.append(AddOnStatus(a, licensed=False))
            continue
        until = c.until or local_day(lic.expires_at)
        out.append(AddOnStatus(a, licensed=today <= until + timedelta(days=lic.grace_days), until=until,
                               scope=list(c.scope)))
    return out


def module_state(m: ModuleManifest, lic: LicencePayload | None, now: datetime, *, everything_on: bool = False
                 ) -> ModuleStatus:
    """The state of one module at ``now``. ``everything_on``: a lab or development install without a key."""
    today = local_day(now)
    add_ons = _content(m, lic, today)
    claim = lic.modules.get(m.id) if lic else None
    if claim is None or (lic is not None and now < lic.not_before):
        if everything_on and lic is None:
            return ModuleStatus(m, "active", add_ons=add_ons)
        return ModuleStatus(m, "not_licensed", add_ons=add_ons)
    until = claim.until or local_day(lic.expires_at)
    left = (until - today).days + 1  # including today
    if left > 0:
        if claim.trial:
            return ModuleStatus(m, "trial", until, left, add_ons)
        return ModuleStatus(m, "active", until, None, add_ons)
    grace_left = left + lic.grace_days
    if not claim.trial and grace_left > 0:
        return ModuleStatus(m, "grace", until, grace_left, add_ons)
    return ModuleStatus(m, "expired", until, None, add_ons)


def module_states(lic: LicencePayload | None, now: datetime, *, everything_on: bool = False) -> list[ModuleStatus]:
    """All six modules, in the order of the System page."""
    return [module_state(m, lic, now, everything_on=everything_on) for m in MODULES]
