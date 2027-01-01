"""Tags on files: the tree, who may change it, the tag filter and tag: in search, and files that move on the NAS.
Uses the database setup of test_files_api.py (needs DOSSRA_TEST_DATABASE_URL)."""

from __future__ import annotations

import uuid

import pytest
import test_files_api as files_api
import test_indexing as indexing_tests

pytestmark = files_api.pytestmark
env = files_api.env  # the same database setup as the file page tests
sync_env = indexing_tests.env  # a real folder that is synced


def _create(client, path: str) -> dict:
    r = client.post("/api/tags", json={"path": path})
    assert r.status_code == 201, r.text
    return r.json()


def _listing(client) -> dict[str, dict]:
    return {t["path"]: t for t in client.get("/api/tags").json()}


@pytest.fixture
def indexed(env):
    from dossra.core.db import session_scope
    from dossra.modules.indexing import push_documents

    with session_scope() as s:
        push_documents(s, [env["konzept"], env["bericht"], env["lohn"]])
    return env


def _found(client, **params) -> list[str]:
    r = client.get("/api/search", params=params)
    assert r.status_code == 200 and not r.json()["error"], r.text
    return sorted(h["name"] for h in r.json()["hits"])


# --- the tree ---------------------------------------------------------------------------------------------------------

def test_a_path_creates_the_missing_levels_only(env):
    mit = env["as"]("mit")
    assert _create(mit, "Projekt > Phase > Plan")["path"] == "Projekt › Phase › Plan"
    first = _listing(mit)
    assert [(t["path"], t["level"]) for t in first.values()] == [
        ("Projekt", 0), ("Projekt › Phase", 1), ("Projekt › Phase › Plan", 2)]
    _create(mit, "projekt › PHASE › Foto")  # upper and lower case are the same tag
    assert list(_listing(mit)) == ["Projekt", "Projekt › Phase", "Projekt › Phase › Foto", "Projekt › Phase › Plan"]
    assert _create(mit, "Projekt")["id"] == first["Projekt"]["id"]


@pytest.mark.parametrize("path", ["  ", "A > > B", "x" * 81, "1>2>3>4>5>6>7"])
def test_bad_paths_are_refused_and_create_nothing(env, path):
    mit = env["as"]("mit")
    assert mit.post("/api/tags", json={"path": path}).status_code == 422
    assert mit.get("/api/tags").json() == []


def test_a_subtag_goes_below_the_chosen_tag_even_when_it_was_renamed(env):
    mit = env["as"]("mit")
    top = _create(mit, "Projekt")
    mit.patch(f"/api/tags/{top['id']}", json={"name": "Auftrag"})
    r = mit.post("/api/tags", json={"path": "Plan", "parent_id": top["id"]})
    assert r.json()["path"] == "Auftrag › Plan"
    assert list(_listing(mit)) == ["Auftrag", "Auftrag › Plan"]
    assert mit.post("/api/tags", json={"path": "1>2>3>4>5>6", "parent_id": top["id"]}).status_code == 422
    assert mit.post("/api/tags", json={"path": "Plan", "parent_id": str(uuid.uuid4())}).status_code == 422
    assert len(_listing(mit)) == 2


def test_rename_and_move(env):
    mit = env["as"]("mit")
    plan, phase = _create(mit, "Projekt > Phase > Plan"), _create(mit, "Projekt > Phase")
    _create(mit, "Archiv")
    url = f"/api/tags/{phase['id']}"
    assert mit.patch(url, json={"name": "Bauphase"}).json()["path"] == "Projekt › Bauphase"  # stays where it is
    assert mit.patch(url, json={"parent_id": None}).json()["path"] == "Bauphase"  # subtags come along
    assert "Bauphase › Plan" in _listing(mit)
    for bad in ({"parent_id": plan["id"]}, {"parent_id": phase["id"]}, {"name": "archiv"}, {"name": "A > B"},
                {"parent_id": str(uuid.uuid4())}):
        assert mit.patch(url, json=bad).status_code == 422, bad
    assert mit.patch(url, json={"name": "BAUPHASE"}).status_code == 200  # only other letters: still the same tag


def test_moving_a_branch_keeps_the_level_limit(env):
    mit = env["as"]("mit")
    _create(mit, "A > B > C > D")
    deep = _create(mit, "1 > 2 > 3")
    a = _listing(mit)["A"]
    assert mit.patch(f"/api/tags/{a['id']}", json={"parent_id": deep["id"]}).status_code == 422


def _wait_for_lock() -> None:
    """Until a second connection waits for the tag table."""
    import time

    from sqlalchemy import text

    from dossra.core.db import session_scope

    for _ in range(100):
        with session_scope() as s:
            if s.scalar(text("SELECT count(*) FROM pg_locks WHERE relation = 'tag'::regclass AND NOT granted")):
                return
        time.sleep(0.05)
    raise AssertionError("nobody waits for the lock")


def test_two_moves_at_once_do_not_make_a_circle(env):
    from concurrent.futures import ThreadPoolExecutor

    from dossra.core.db import session_scope
    from dossra.core.models import Tag
    from dossra.modules import tags

    mit = env["as"]("mit")
    a, b = uuid.UUID(_create(mit, "A")["id"]), uuid.UUID(_create(mit, "B")["id"])

    def b_below_a() -> None:
        with session_scope() as s:
            tags.change(s, s.get(Tag, b), "B", a)

    with ThreadPoolExecutor(1) as pool:
        with session_scope() as s:
            tags.change(s, s.get(Tag, a), "A", b)
            second = pool.submit(b_below_a)
            _wait_for_lock()
        with pytest.raises(tags.TagError, match="nicht unter sich selbst"):
            second.result(timeout=10)
    assert list(_listing(mit)) == ["B", "B › A"]


def test_the_same_path_created_twice_at_once_is_one_tag(env):
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace

    from dossra.core.db import session_scope
    from dossra.modules import tags

    nobody = SimpleNamespace(id=None)

    def create() -> uuid.UUID:
        with session_scope() as s:
            return tags.create(s, nobody, "Projekt > Plan").id

    with ThreadPoolExecutor(1) as pool:
        with session_scope() as s:
            first = tags.create(s, nobody, "Projekt > Plan").id
            second = pool.submit(create)
            _wait_for_lock()
        assert second.result(timeout=10) == first


def test_only_the_creator_and_admins_change_a_tag(env):
    admin_tag = _create(env["as"]("admin_ohne"), "Büro")
    mit = env["as"]("mit")
    assert _listing(mit)["Büro"]["can_edit"] is False
    assert mit.patch(f"/api/tags/{admin_tag['id']}", json={"name": "X"}).status_code == 403
    assert mit.delete(f"/api/tags/{admin_tag['id']}").status_code == 403
    own = _create(mit, "Meiner")
    assert env["as"]("admin_ohne").delete(f"/api/tags/{own['id']}").status_code == 204
    assert "tag.delete" in env["audit"]()


def test_a_tag_with_subtags_is_not_deleted(env):
    mit = env["as"]("mit")
    plan, phase = _create(mit, "Phase > Plan"), _create(mit, "Phase")
    mit.put(f"/api/tags/{plan['id']}/files/{env['konzept']}")
    assert mit.delete(f"/api/tags/{phase['id']}").status_code == 409
    assert mit.delete(f"/api/tags/{plan['id']}").status_code == 204
    assert mit.get(f"/api/files/{env['konzept']}").json()["tags"] == []
    assert mit.delete(f"/api/tags/{phase['id']}").status_code == 204


# --- tags on a file ---------------------------------------------------------------------------------------------------

def test_tag_and_untag_a_file(env):
    mit = env["as"]("mit")
    plan = _create(mit, "Phase > Plan")
    url = f"/api/tags/{plan['id']}/files/{env['konzept']}"
    want = [{"id": plan["id"], "name": "Plan", "path": "Phase › Plan"}]
    assert mit.put(url).json() == want
    assert mit.put(url).json() == want  # twice is fine
    assert mit.get(f"/api/files/{env['konzept']}").json()["tags"] == want
    assert mit.delete(url).json() == []


def test_hidden_files_cannot_be_tagged_and_are_not_counted(env):
    from dossra.core.db import session_scope
    from dossra.core.models import DocumentTag

    mit = env["as"]("mit")
    plan = _create(mit, "Phase > Plan")
    assert mit.put(f"/api/tags/{plan['id']}/files/{env['lohn']}").status_code == 404
    assert mit.delete(f"/api/tags/{plan['id']}/files/{env['lohn']}").status_code == 404
    with session_scope() as s:  # someone who may see it tagged it
        s.add(DocumentTag(document_id=env["lohn"], tag_id=uuid.UUID(plan["id"])))
    mit.put(f"/api/tags/{plan['id']}/files/{env['konzept']}")
    mit.put(f"/api/tags/{_create(mit, 'Phase')['id']}/files/{env['konzept']}")
    # The parent counts its branch, each file once.
    assert {p: t["files"] for p, t in _listing(mit).items()} == {"Phase": 1, "Phase › Plan": 1}
    assert _listing(env["as"]("admin_ohne"))["Phase"]["files"] == 0


# --- search -----------------------------------------------------------------------------------------------------------

def test_the_filter_finds_the_branch_and_never_hidden_files(indexed):
    from dossra.core.db import session_scope
    from dossra.core.models import DocumentTag

    mit = indexed["as"]("mit")
    plan, phase, empty = _create(mit, "Phase > Plan"), _create(mit, "Phase"), _create(mit, "Leer")
    mit.put(f"/api/tags/{plan['id']}/files/{indexed['konzept']}")
    mit.put(f"/api/tags/{phase['id']}/files/{indexed['bericht']}")
    with session_scope() as s:
        s.add(DocumentTag(document_id=indexed["lohn"], tag_id=uuid.UUID(plan["id"])))
    assert _found(mit, q="*", tag=phase["id"]) == ["bericht.docx", "konzept.pdf"]
    assert _found(mit, q="*", tag=plan["id"]) == ["konzept.pdf"]
    assert _found(mit, q="Holzelementbau", tag=[plan["id"], empty["id"]]) == ["konzept.pdf"]  # any of them
    assert _found(mit, q="*", tag=empty["id"]) == []
    assert _found(mit, q="*", tag=phase["id"], typ="docx") == ["bericht.docx"]
    data = mit.get("/api/search", params={"q": "Holzelementbau", "tag": plan["id"]}).json()
    assert data["choices"]["ext"] == {"pdf": 1}  # the other menus count within the tag
    assert mit.get("/api/search", params={"q": "*", "tag": str(uuid.uuid4())}).status_code == 404


def test_tag_field_in_the_query(indexed):
    mit = indexed["as"]("mit")
    plan = _create(mit, "Ausführung > Plan A")
    mit.put(f"/api/tags/{plan['id']}/files/{indexed['konzept']}")
    assert _found(mit, q="tag:ausfuehrung") == ["konzept.pdf"]  # the branch, in any spelling
    assert _found(mit, q='tag:"Plan A" Holzelementbau') == ["konzept.pdf"]
    assert _found(mit, q="Holzelementbau -tag:Ausführung") == ["bericht.docx"]
    assert _found(mit, q="tag:Plan") == []  # the whole name, not a part of it


# --- files that move on the NAS ---------------------------------------------------------------------------------------

def _tags_by_path() -> dict[str, list[str]]:
    from sqlalchemy import select

    from dossra.core.db import session_scope
    from dossra.core.models import Document, DocumentTag, Tag

    out: dict[str, list[str]] = {}
    with session_scope() as s:
        for path, name in s.execute(select(Document.rel_path, Tag.name).join(
                DocumentTag, DocumentTag.document_id == Document.id).join(Tag, Tag.id == DocumentTag.tag_id)):
            out.setdefault(path, []).append(name)
    return out


def _tag_all(names: list[str]) -> None:
    from sqlalchemy import select

    from dossra.core.db import session_scope
    from dossra.core.models import Document, DocumentTag, Tag

    with session_scope() as s:
        for name in names:
            d = s.scalars(select(Document).where(Document.name == name)).one()
            t = Tag(name=f"Tag {name}")
            s.add(t)
            s.flush()
            s.add(DocumentTag(document_id=d.id, tag_id=t.id))


def test_renamed_and_moved_files_keep_their_tags(sync_env):
    import os

    folder = sync_env["share"] / "Projekte"
    for i in range(5):  # the same size, so the time tells them apart
        os.utime(folder / f"notiz{i}.txt", (1_700_000_000 + 100 * i,) * 2)
    os.utime(folder / "notiz3.txt", (1_700_000_200,) * 2)  # notiz2 and notiz3 look the same but for their name
    sync_env["run"]()
    _tag_all(["notiz1.txt", "notiz2.txt", "notiz3.txt", "notiz4.txt"])
    (folder / "notiz1.txt").rename(folder / "umbenannt.txt")
    (folder / "Alt").mkdir()
    for n in ("notiz2.txt", "notiz3.txt"):
        (folder / n).rename(folder / "Alt" / n)
    (folder / "notiz4.txt").unlink()
    sync_env["run"]()
    assert _tags_by_path() == {"Projekte/umbenannt.txt": ["Tag notiz1.txt"], "Projekte/Alt/notiz2.txt": ["Tag notiz2.txt"],
                               "Projekte/Alt/notiz3.txt": ["Tag notiz3.txt"]}


def test_files_that_look_the_same_do_not_get_each_others_tags(sync_env):
    import os

    folder = sync_env["share"] / "Projekte"
    for i in (1, 2):
        os.utime(folder / f"notiz{i}.txt", (1_700_000_000,) * 2)
    sync_env["run"]()
    _tag_all(["notiz1.txt", "notiz2.txt"])
    (folder / "notiz1.txt").rename(folder / "a.txt")
    (folder / "notiz2.txt").rename(folder / "b.txt")
    sync_env["run"]()
    assert _tags_by_path() == {}  # no way to tell which is which: no tag is better than a wrong one


def test_times_within_one_second_tell_files_apart(sync_env):
    import os

    folder = sync_env["share"] / "Projekte"
    second = 1_700_000_000 * 10**9
    os.utime(folder / "notiz1.txt", ns=(second + 100_000_000,) * 2)
    os.utime(folder / "notiz2.txt", ns=(second + 500_000_000,) * 2)
    sync_env["run"]()
    _tag_all(["notiz1.txt", "notiz2.txt"])
    (folder / "notiz1.txt").rename(folder / "a.txt")
    (folder / "notiz2.txt").rename(folder / "b.txt")
    sync_env["run"]()
    assert _tags_by_path() == {"Projekte/a.txt": ["Tag notiz1.txt"], "Projekte/b.txt": ["Tag notiz2.txt"]}


def test_a_left_over_pair_is_not_a_match(sync_env):
    import os

    folder = sync_env["share"] / "Projekte"
    for i in (1, 2):
        os.utime(folder / f"notiz{i}.txt", (1_700_000_000,) * 2)
    sync_env["run"]()
    _tag_all(["notiz1.txt", "notiz2.txt"])
    (folder / "Alt").mkdir()
    (folder / "notiz1.txt").rename(folder / "Alt" / "notiz1.txt")
    (folder / "notiz2.txt").rename(folder / "Alt" / "anders.txt")
    sync_env["run"]()
    # notiz1 is matched by its name; that anders.txt was notiz2 would only be a guess.
    assert _tags_by_path() == {"Projekte/Alt/notiz1.txt": ["Tag notiz1.txt"]}
