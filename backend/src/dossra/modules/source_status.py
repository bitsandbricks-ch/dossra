"""A source's state in plain German for the Datenquellen pages (Idee 24).

``Source.last_status`` holds what the last sync or test wrote, often a connector's raw error ("secret 'password' is
not set", "STATUS_BAD_NETWORK_NAME"). The office should read what is wrong and what to do, so this turns it into a
state (ok, error, paused, never) and a short text. Unknown errors are shown as they are, after "Fehler:".
"""

from __future__ import annotations

import re

from ..core.models import Source

# (pattern in the raw status, short text, what to do). First match wins. Patterns are lower case.
KNOWN: tuple[tuple[str, str, str], ...] = (
    (r"secret 'password' is not set|passwort fehlt", "Passwort fehlt",
     "Trag das Passwort des NAS-Kontos unter Verbindung ein und speichere."),
    (r"secret '[^']+' is not set|zugangsdaten fehlen", "Zugangsdaten fehlen",
     "Ergänze die Zugangsdaten unter Verbindung und speichere."),
    (r"anmeldung am nas fehlgeschlagen|logon_failure|logonfailure|access_denied|authentication",
     "Anmeldung abgelehnt", "Prüfe Benutzername und Passwort des NAS-Kontos."),
    (r"bad_network_name|freigabe nicht lesbar|share.*not found", "Freigabe nicht gefunden",
     "Prüfe den Namen der Freigabe. Er muss genau so heissen wie im Finder."),
    (r"nicht erreichbar|timed? ?out|connection refused|name or service not known|no route|unreachable",
     "NAS nicht erreichbar", "Prüfe, ob das NAS läuft und der Servername stimmt."),
    (r"no such file or directory|ordner .*nicht", "Ordner nicht gefunden", "Prüfe den Ordner unter Verbindung."),
)


def describe(x: Source) -> dict:
    """``{"state": ok|error|paused|never, "text": ..., "hint": ... or None}``."""
    raw = (x.last_status or "").strip()
    if not x.enabled:
        return {"state": "paused", "text": "Pausiert", "hint": None}
    low = raw.lower()
    if raw and (low.startswith("fehler") or low.startswith("error")):
        for pattern, text, hint in KNOWN:
            if re.search(pattern, low):
                return {"state": "error", "text": text, "hint": hint}
        detail = re.sub(r"^(fehler|error)\s*:\s*", "", raw, flags=re.I)
        return {"state": "error", "text": f"Fehler: {detail}"[:160], "hint": None}
    if x.last_sync_at is None and not low.startswith("ok"):
        return {"state": "never", "text": "Noch nie gelesen", "hint": None}
    return {"state": "ok", "text": "OK", "hint": None}


def address(x: Source) -> str:
    """Where the source points, as people write it: smb://server/share/folder, or the folder path."""
    st = x.settings or {}
    if st.get("server") and st.get("share"):
        tail = "/".join(p for p in (st["share"], str(st.get("base_path") or "").strip("/")) if p)
        return f"smb://{st['server']}/{tail}"
    for key in ("root_path", "url", "path"):
        if st.get(key):
            return str(st[key])
    return ""
