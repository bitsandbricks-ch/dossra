"""SMB connector tests that need no NAS: settings, paths and network errors. The tests against a real Samba server
are in test_smb_e2e.py."""

import asyncio
import socket

import pytest

from dossra.providers.builtin.smb import Settings, SmbShareProvider
from dossra.providers.sdk import AuthenticationError, ConfigurationError, NotFound, ProviderContext, TransientError


def make(password: str | None = "geheim", **settings) -> SmbShareProvider:  # noqa: S107 (test password)
    st = Settings.model_validate({"server": "127.0.0.1", "share": "Projekte", "username": "dossra", **settings})
    secrets = {"password": password} if password else {}
    return SmbShareProvider(ProviderContext(instance_id="test", settings=st, secrets=secrets))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_unc_paths():
    assert make()._unc() == r"\\127.0.0.1\Projekte"
    assert make()._unc("2402_Kindergarten/plan.pdf") == r"\\127.0.0.1\Projekte\2402_Kindergarten\plan.pdf"
    assert make(base_path="/Archiv/2020/")._unc("a.pdf") == r"\\127.0.0.1\Projekte\Archiv\2020\a.pdf"


def test_open_url_is_quoted():
    p = make(open_url="smb://nas/Projekte/")
    assert p._open_url("2402 Kindergarten/Geländer.pdf") == "smb://nas/Projekte/2402%20Kindergarten/Gel%C3%A4nder.pdf"
    assert make()._open_url("a.pdf") is None


def test_settings_reject_unknown_fields():
    with pytest.raises(ValueError):
        Settings.model_validate({"server": "nas", "share": "P", "username": "u", "pasword": "x"})


def test_unreachable_server_is_transient():
    p = make(port=free_port())
    with pytest.raises(TransientError) as exc:
        asyncio.run(p.list_files())
    assert "geheim" not in str(exc.value)
    health = asyncio.run(p.test_connection())
    assert not health.ok and "nicht erreichbar" in health.detail


def test_unknown_host_is_transient():
    with pytest.raises(TransientError):
        asyncio.run(make(server="nas.invalid").list_files())


def test_missing_password_is_a_configuration_error():
    with pytest.raises(ConfigurationError):
        asyncio.run(make(password=None).list_files())


@pytest.mark.parametrize("ref", ["", "../etc/passwd", "Projekte/../../x", "a\\..\\b"])
def test_read_file_rejects_escaping_refs(ref):
    with pytest.raises(NotFound):
        asyncio.run(make().read_file(ref, 1000))


def test_error_classes_are_distinct():
    # The sync job tells these apart: wrong password stops, network trouble retries.
    assert not issubclass(AuthenticationError, TransientError)
