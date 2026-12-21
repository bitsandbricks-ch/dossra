"""Search API filters against a real Postgres: the choices for the filter dropdowns show only projects, sources
and years the person can see. Uses the database setup of test_files_api.py (needs DOSSRA_TEST_DATABASE_URL)."""

from __future__ import annotations

from datetime import UTC, datetime

import test_files_api as files_api

pytestmark = files_api.pytestmark
env = files_api.env  # the same database setup as the file page tests


def test_options_list_visible_projects_sources_and_years(env):
    r = env["as"]("mit").get("/api/search/options")
    assert r.status_code == 200
    data = r.json()
    assert [p["number"] for p in data["projects"]] == ["2401"]
    assert [x["name"] for x in data["sources"]] == ["Demo"]
    assert data["years"] == [datetime.now(UTC).year]


def test_options_hide_sources_without_visible_files(env):
    data = env["as"]("admin_ohne").get("/api/search/options").json()
    assert data["sources"] == []
    assert data["years"] == []


def test_search_rejects_a_bad_year(env):
    r = env["as"]("mit").get("/api/search", params={"q": "Holz", "jahr": "abc"})
    assert r.status_code == 200
    assert r.json()["error"]
