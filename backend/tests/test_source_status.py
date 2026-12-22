"""Plain-German state of a source (Idee 24): raw connector errors become short texts with a hint."""

from datetime import UTC, datetime

import pytest

from dossra.core.models import Source
from dossra.modules.source_status import address, describe


@pytest.mark.parametrize(("raw", "text"), [
    ("Fehler: secret 'password' is not set", "Passwort fehlt"),
    ("Fehler: Anmeldung am NAS fehlgeschlagen (Benutzer oder Passwort)", "Anmeldung abgelehnt"),
    ("Fehler: Freigabe nicht lesbar: STATUS_BAD_NETWORK_NAME", "Freigabe nicht gefunden"),
    ("Fehler: NAS nicht erreichbar: ConnectionRefusedError", "NAS nicht erreichbar"),
    ("Fehler: etwas ganz anderes", "Fehler: etwas ganz anderes"),
])
def test_errors_in_plain_german(raw, text):
    d = describe(Source(enabled=True, last_status=raw, last_sync_at=None))
    assert d["state"] == "error" and d["text"] == text


def test_paused_never_and_ok():
    assert describe(Source(enabled=False, last_status="Fehler: x"))["state"] == "paused"
    assert describe(Source(enabled=True, last_status=None, last_sync_at=None))["state"] == "never"
    ok = Source(enabled=True, last_status="10 Dateien, 1 neu", last_sync_at=datetime.now(UTC))
    assert describe(ok) == {"state": "ok", "text": "OK", "hint": None}


def test_address():
    assert address(Source(settings={"server": "nas", "share": "Projekte", "base_path": "2024/"})) == "smb://nas/Projekte/2024"
    assert address(Source(settings={"root_path": "/daten"})) == "/daten"
