"""CSV import links replaced editions and raises project alerts. Needs DOSSRA_TEST_DATABASE_URL (skipped otherwise)."""

import os

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

URL = os.environ.get("DOSSRA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="DOSSRA_TEST_DATABASE_URL not set")

CSV = """code,edition,title,publisher,status
TEST 990,2019,Testnorm,Demo,ersetzt
TEST 990,2026,Testnorm,Demo,gültig
"""


def test_import_links_replacement_and_alerts_projects():
    from dossra.core import jobs  # noqa: F401
    from dossra.core.models import Alert, Base, Norm, Project, ProjectNorm
    from dossra.modules import indexing  # noqa: F401  (registers norms.reindex)
    from dossra.modules.norms import import_csv

    engine = create_engine(URL)
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        s.execute(Alert.__table__.delete().where(Alert.title.like("9990 %")))
        for n in s.scalars(select(Norm).where(Norm.code == "TEST 990")):
            s.delete(n)
        for p in s.scalars(select(Project).where(Project.number == "9990")):
            s.delete(p)
        s.flush()
        import_csv(s, CSV.replace("ersetzt", "gültig"))  # first: both valid
        old = s.scalar(select(Norm).where(Norm.code == "TEST 990", Norm.edition == "2019"))
        p = Project(number="9990", name="Testprojekt")
        s.add(p)
        s.flush()
        s.add(ProjectNorm(project_id=p.id, norm_id=old.id))
        s.flush()
        import_csv(s, CSV)  # the publisher replaced 2019
        new = s.scalar(select(Norm).where(Norm.code == "TEST 990", Norm.edition == "2026"))
        assert old.replaced_by_id == new.id
        alerts = list(s.scalars(select(Alert).where(Alert.project_id == p.id)))
        assert len(alerts) == 1 and "ersetzt durch TEST 990:2026" in alerts[0].title
        s.rollback()
