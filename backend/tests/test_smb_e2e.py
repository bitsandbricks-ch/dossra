"""End-to-end tests for the SMB connector against a real Samba server on 127.0.0.1.

The fixture starts its own ``smbd`` on a free port with a throwaway config, share and two NAS accounts. It needs
Samba installed and root (to create the accounts and let smbd switch to them), as in CI or a dev container:

    sudo apt-get install -y samba
    sudo -E env "PATH=$PATH" uv run pytest tests/test_smb_e2e.py

Without smbd or root the tests are skipped. See docs/testing-smb.md.
"""

from __future__ import annotations

import asyncio
import grp
import json
import os
import pwd
import shutil
import socket
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path

import pytest

from dossra.providers.builtin import smb
from dossra.providers.builtin.smb import Settings, SmbShareProvider
from dossra.providers.sdk import AuthenticationError, ConfigurationError, NotFound, ProviderContext

SMBD = shutil.which("smbd") or "/usr/sbin/smbd"
pytestmark = pytest.mark.skipif(not (os.path.exists(SMBD) and os.geteuid() == 0),
                                reason="needs Samba (smbd) and root, see docs/testing-smb.md")

USER = "dossratest_ro"  # the read-only NAS account Dossra uses
BOSS = "dossratest_leitung"  # a second account that may read the staff folder
BOSS_GROUP = "dossratest_gl"  # Unix group standing in for the NAS group "Geschäftsleitung"
PASSWORD = "Lese-Konto-2026"  # noqa: S105 (test account)
BOSS_PASSWORD = "Leitung-2026"  # noqa: S105
NFD_NAME = unicodedata.normalize("NFD", "Grundriss Küche.pdf")  # how a Mac writes umlauts

# The share as the office has it. Values are file contents.
FILES = {
    "LIESMICH.txt": "Projektablage Demo",
    "Projekte/2401_Kindergarten_Brunnen/01_Wettbewerb/Bericht.pdf": "Jurybericht",
    "Projekte/2401_Kindergarten_Brunnen/03_Bauprojekt/Geländer Höhe.pdf": "Geländerhöhe 1.0 m",
    f"Projekte/2401_Kindergarten_Brunnen/03_Bauprojekt/{NFD_NAME}": "Küche",
    "Projekte/2401_Kindergarten_Brunnen/03_Bauprojekt/Plan d'ensemble (Rev. B) #2.txt": "Sonderzeichen",
    "Projekte/2205_MFH_Seestrasse_Oberägeri/04_Bewilligung/Baugesuch Oberägeri.pdf": "Baugesuch",
    "Projekte/2205_MFH_Seestrasse_Oberägeri/99_Archiv_alt/alt.pdf": "ausgeschlossen per Einstellung",
    "Projekte/2205_MFH_Seestrasse_Oberägeri/Notiz.bak": "ausgeschlossen per Einstellung",
    "Projekte/_Diverses/Bauprogramm.xlsx": "Bauprogramm",
    "Projekte/_Diverses/leer.txt": "",
    # OS and NAS clutter that is never indexed
    "Projekte/_Diverses/.DS_Store": "x",
    "Projekte/_Diverses/._Bauprogramm.xlsx": "x",
    "Projekte/_Diverses/~$Bauprogramm.xlsx": "x",
    "Projekte/_Diverses/Thumbs.db": "x",
    "Projekte/@eaDir/thumb.jpg": "x",
    "#recycle/geloescht.pdf": "x",
    # Only the office management may read this folder on the NAS
    "_Office/Personal/Lohnliste.xlsx": "vertraulich",
    "_Office/Vorlagen/Briefvorlage.docx": "Vorlage",
}
VISIBLE = sorted(p for p in FILES if not any(s in p for s in (
    ".DS_Store", "._", "~$", "Thumbs.db", "@eaDir", "#recycle", "_Office/Personal", "99_Archiv", ".bak")))
EXCLUDE = ["*.bak", "Projekte/*/99_Archiv*"]


# --- Samba server ---------------------------------------------------------------------------------------------------

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _ensure_account(name: str, password: str, conf: Path, group: str = "") -> None:
    try:
        pwd.getpwnam(name)
    except KeyError:
        cmd = ["useradd", "--system", "--no-create-home", "--shell", "/usr/sbin/nologin", name]
        subprocess.run(cmd + (["-g", group] if group else []), check=True)
    subprocess.run(["smbpasswd", "-c", str(conf), "-s", "-a", name], input=f"{password}\n{password}\n",
                   text=True, check=True, capture_output=True)


def _write_tree(root: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")


@pytest.fixture(scope="module")
def nas():
    """Starts smbd with share "Projekte" (read only for both accounts). Yields (port, share root path)."""
    base = Path(tempfile.mkdtemp(prefix="dossra-smb-"))
    base.chmod(0o755)
    share = base / "share"
    _write_tree(share, FILES)
    for d in (base / "state", base / "private"):
        d.mkdir()
    port = _free_port()
    conf = base / "smb.conf"
    conf.write_text(f"""[global]
    server role = standalone server
    smb ports = {port}
    interfaces = 127.0.0.1
    bind interfaces only = yes
    disable netbios = yes
    server min protocol = SMB2
    map to guest = never
    passdb backend = tdbsam:{base}/private/passdb.tdb
    private dir = {base}/private
    lock directory = {base}/state
    state directory = {base}/state
    cache directory = {base}/state
    pid directory = {base}/state
    ncalrpc dir = {base}/state/ncalrpc
    log file = {base}/smbd.log
    load printers = no
    printing = bsd
    printcap name = /dev/null
    disable spoolss = yes

[Projekte]
    path = {share}
    read only = yes
    valid users = {USER} {BOSS}
""", encoding="utf-8")
    subprocess.run(["groupadd", "-f", "--system", BOSS_GROUP], check=True)
    _ensure_account(USER, PASSWORD, conf)
    _ensure_account(BOSS, BOSS_PASSWORD, conf, group=BOSS_GROUP)

    # Unix permissions stand in for the NAS folder permissions: everyone reads, the staff folder only management.
    subprocess.run(["chmod", "-R", "a+rX", str(share)], check=True)
    personal = share / "_Office" / "Personal"
    os.chown(personal, 0, grp.getgrnam(BOSS_GROUP).gr_gid)
    personal.chmod(0o750)

    # Own session: on shutdown smbd signals its whole process group, which would otherwise include pytest.
    proc = subprocess.Popen([SMBD, "--foreground", "--no-process-group", "--configfile", str(conf)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    deadline = time.monotonic() + 20
    while True:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            break
        except OSError:
            if proc.poll() is not None or time.monotonic() > deadline:
                log = (base / "smbd.log").read_text(errors="replace") if (base / "smbd.log").exists() else ""
                proc.kill()
                pytest.fail(f"smbd did not start:\n{log[-2000:]}")
            time.sleep(0.2)
    yield port, share
    proc.terminate()
    proc.wait(timeout=10)
    shutil.rmtree(base, ignore_errors=True)


def provider(nas, user=USER, password=PASSWORD, **settings) -> SmbShareProvider:
    port, _ = nas
    st = Settings.model_validate({"server": "127.0.0.1", "share": "Projekte", "username": user, "port": port,
                                  "exclude": EXCLUDE, **settings})
    return SmbShareProvider(ProviderContext(instance_id="e2e", settings=st, secrets={"password": password}))


def list_all(p: SmbShareProvider) -> list:
    """Pages through list_files like the sync job does."""
    items, cursor = [], None
    while True:
        page = asyncio.run(p.list_files(cursor=cursor))
        items += page.items
        cursor = page.next_cursor
        if not cursor:
            return items


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


# --- tests ----------------------------------------------------------------------------------------------------------

def test_connection_ok(nas):
    health = asyncio.run(provider(nas).test_connection())
    assert health.ok, health.detail


def test_lists_exactly_the_visible_files(nas):
    files = list_all(provider(nas))
    assert sorted(f.ref for f in files) == VISIBLE
    assert len({f.ref for f in files}) == len(files)


def test_file_metadata(nas):
    _, share = nas
    files = {f.ref: f for f in list_all(provider(nas, open_url="smb://nas/Projekte"))}
    f = files["LIESMICH.txt"]
    assert f.size == len("Projektablage Demo")
    assert abs(f.modified_at.timestamp() - (share / "LIESMICH.txt").stat().st_mtime) < 1
    assert f.groups is None  # folder rules in Dossra decide who sees it
    assert f.open_url == "smb://nas/Projekte/LIESMICH.txt"
    assert files["Projekte/_Diverses/leer.txt"].size == 0


def test_excludes(nas):
    refs = {f.ref for f in list_all(provider(nas))}
    assert not any(r.endswith((".bak", ".DS_Store", "Thumbs.db")) for r in refs)
    assert not any("99_Archiv" in r or "@eaDir" in r or "#recycle" in r or "/._" in r or "~$" in r for r in refs)
    # Without the custom excludes the archive folder and the .bak file are listed again.
    refs = {f.ref for f in list_all(provider(nas, exclude=[]))}
    assert "Projekte/2205_MFH_Seestrasse_Oberägeri/Notiz.bak" in refs
    assert "Projekte/2205_MFH_Seestrasse_Oberägeri/99_Archiv_alt/alt.pdf" in refs


def test_umlauts_and_special_characters(nas):
    p = provider(nas)
    files = {f.ref: f for f in list_all(p)}
    nfd_ref = f"Projekte/2401_Kindergarten_Brunnen/03_Bauprojekt/{NFD_NAME}"
    assert nfd_ref in files  # ref stays as the NAS spells it, so the file can be read again
    assert files[nfd_ref].path == nfc(nfd_ref)  # path is composed, so "Küche" matches in search
    assert files[nfd_ref].name == "Grundriss Küche.pdf"
    assert asyncio.run(p.read_file(nfd_ref, 1000)) == "Küche".encode()
    for ref in ("Projekte/2401_Kindergarten_Brunnen/03_Bauprojekt/Geländer Höhe.pdf",
                "Projekte/2401_Kindergarten_Brunnen/03_Bauprojekt/Plan d'ensemble (Rev. B) #2.txt",
                "Projekte/2205_MFH_Seestrasse_Oberägeri/04_Bewilligung/Baugesuch Oberägeri.pdf"):
        assert files[ref].path == ref
        assert asyncio.run(p.read_file(ref, 1000)) == FILES[ref].encode()


def test_read_ends(nas):
    """Start and end of a file without reading the middle (video metadata)."""
    p = provider(nas)
    ref = "Projekte/_Diverses/Bauprogramm.xlsx"  # content b"Bauprogramm"
    assert asyncio.run(p.read_ends(ref, 11, 6)) == (b"Bauprogramm", b"")
    assert asyncio.run(p.read_ends(ref, 11, 4)) == (b"Baup", b"ramm")
    with pytest.raises(NotFound):
        asyncio.run(p.read_ends("_Office/Personal/Lohnliste.xlsx", 11, 4))


def test_unreadable_folder_is_skipped(nas):
    refs = {f.ref for f in list_all(provider(nas))}
    assert "_Office/Vorlagen/Briefvorlage.docx" in refs
    assert not any(r.startswith("_Office/Personal") for r in refs)
    with pytest.raises(NotFound):
        asyncio.run(provider(nas).read_file("_Office/Personal/Lohnliste.xlsx", 1000))


def test_each_source_keeps_its_own_account(nas):
    """Two sources on the same NAS: the read-only source must never borrow the management account's session."""
    boss = provider(nas, user=BOSS, password=BOSS_PASSWORD)
    assert "_Office/Personal/Lohnliste.xlsx" in {f.ref for f in list_all(boss)}
    assert asyncio.run(boss.read_file("_Office/Personal/Lohnliste.xlsx", 1000)) == b"vertraulich"
    assert not any(f.ref.startswith("_Office/Personal") for f in list_all(provider(nas)))


def test_base_path(nas):
    files = list_all(provider(nas, base_path="Projekte/_Diverses"))
    assert sorted(f.ref for f in files) == ["Bauprogramm.xlsx", "leer.txt"]
    assert asyncio.run(provider(nas, base_path="Projekte/_Diverses").read_file("Bauprogramm.xlsx", 100)) == b"Bauprogramm"


def test_missing_base_path_fails_instead_of_listing_nothing(nas):
    # An empty listing would make the sync delete every document of the source.
    with pytest.raises(ConfigurationError):
        list_all(provider(nas, base_path="gibt-es-nicht"))
    assert not asyncio.run(provider(nas, base_path="gibt-es-nicht").test_connection()).ok


def test_wrong_password(nas):
    assert list_all(provider(nas))  # a good session to the same NAS and user is open first
    p = provider(nas, password="falsch")  # noqa: S106
    with pytest.raises(AuthenticationError) as exc:
        list_all(p)
    assert "falsch" not in str(exc.value)
    with pytest.raises(AuthenticationError):
        asyncio.run(p.read_file("LIESMICH.txt", 100))
    health = asyncio.run(p.test_connection())
    assert not health.ok and "Anmeldung" in health.detail


def test_unknown_user(nas):
    with pytest.raises(AuthenticationError):
        list_all(provider(nas, user="niemand"))


def test_read_file_limits(nas):
    p = provider(nas)
    assert asyncio.run(p.read_file("LIESMICH.txt", 18)) == b"Projektablage Demo"
    with pytest.raises(Exception, match="zu gross"):
        asyncio.run(p.read_file("LIESMICH.txt", 5))
    with pytest.raises(NotFound):
        asyncio.run(p.read_file("gibt-es-nicht.pdf", 100))


def test_deleted_and_added_files(nas):
    _, share = nas
    p = provider(nas)
    gone, new = share / "Projekte/_Diverses/leer.txt", share / "Projekte/_Diverses/neu.txt"
    try:
        gone.unlink()
        new.write_text("neu")
        new.chmod(0o644)
        refs = {f.ref for f in list_all(p)}
        assert "Projekte/_Diverses/leer.txt" not in refs
        assert "Projekte/_Diverses/neu.txt" in refs
        with pytest.raises(NotFound):
            asyncio.run(p.read_file("Projekte/_Diverses/leer.txt", 100))
    finally:
        new.unlink(missing_ok=True)
        gone.write_text("")
        gone.chmod(0o644)


def test_list_refs_matches_list_files(nas):
    async def collect(p):
        return [r async for batch in p.list_refs() for r in batch]

    assert sorted(asyncio.run(collect(provider(nas)))) == VISIBLE


def test_since_filters_by_modification_time(nas):
    from datetime import UTC, datetime, timedelta
    assert asyncio.run(provider(nas).list_files(since=datetime.now(UTC) + timedelta(days=1))).items == []


def test_never_changes_the_share(nas):
    _, share = nas

    def snapshot():
        return sorted((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in share.rglob("*"))

    before = snapshot()
    p = provider(nas)
    for f in list_all(p):
        asyncio.run(p.read_file(f.ref, 10_000))
    assert snapshot() == before


def test_large_share_paging(nas, monkeypatch):
    """2,500 files in nested folders, read in pages of 1,000: every file once, in a stable order."""
    _, share = nas
    big = share / "Gross"
    _write_tree(big, {f"Ordner {i // 100:02d}/Unterordner {i % 7}/Plan {i:04d}.pdf": "" for i in range(2500)})
    subprocess.run(["chmod", "-R", "a+rX", str(big)], check=True)
    monkeypatch.setattr(smb, "PAGE_SIZE", 1000)
    try:
        p = provider(nas, base_path="Gross")
        pages, cursor = [], None
        while True:
            page = asyncio.run(p.list_files(cursor=cursor))
            pages.append(page.items)
            cursor = page.next_cursor
            if not cursor:
                break
        assert [len(x) for x in pages] == [1000, 1000, 500]
        refs = [f.ref for page in pages for f in page]
        assert len(set(refs)) == 2500
        assert refs == [f.ref for f in list_all(p)]  # same order on every walk
    finally:
        shutil.rmtree(big)


def test_symlink_loop_ends(nas):
    _, share = nas
    loop = share / "Projekte" / "_Diverses" / "Schlaufe"
    loop.symlink_to("..")
    try:
        refs = [f.ref for f in list_all(provider(nas, base_path="Projekte/_Diverses"))]
        assert "Bauprogramm.xlsx" in refs
        assert max(r.count("/") for r in refs) <= smb.MAX_DEPTH
    finally:
        loop.unlink()


# --- optional: the demo share from demo-data/ -----------------------------------------------------------------------------------

DEMO_SHARES = ("Dossra-Demo",)  # folder name of the demo share


def _demo_dir() -> Path | None:
    """The unpacked demo data: DOSSRA_DEMO_DIR, or demo-data/out from generate.py. Holds the share folder and
    manifest.json (or _dossra/manifest.json as in the zip)."""
    candidates = [os.environ.get("DOSSRA_DEMO_DIR"), Path(__file__).resolve().parents[2] / "demo-data" / "out"]
    for c in candidates:
        if c and any((Path(c) / name).is_dir() for name in DEMO_SHARES):
            return Path(c)
    return None


@pytest.mark.skipif(_demo_dir() is None, reason="no demo data (run demo-data/generate.py or set DOSSRA_DEMO_DIR)")
def test_demo_share(nas):
    demo = _demo_dir()
    source = next(demo / name for name in DEMO_SHARES if (demo / name).is_dir())
    manifest_path = next(p for p in (demo / "manifest.json", demo / "_dossra" / "manifest.json") if p.exists())
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    _, share = nas
    target = share / "Demo"
    shutil.copytree(source, target)
    subprocess.run(["chmod", "-R", "a+rX", str(target)], check=True)
    try:
        p = provider(nas, base_path="Demo", exclude=[])
        files = {nfc(f.path): f for f in list_all(p)}
        expected = {nfc(m["path"]) for m in manifest["files"] if not (m.get("edge_case") or "").endswith("_ignore")}
        assert set(files) == expected
        for m in manifest["files"][:40]:
            if nfc(m["path"]) in files:
                f = files[nfc(m["path"])]
                assert asyncio.run(p.read_file(f.ref, 50 * 1024 * 1024)) == (target / f.ref).read_bytes()
    finally:
        shutil.rmtree(target)
