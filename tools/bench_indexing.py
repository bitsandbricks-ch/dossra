"""Time a full index run of a folder, the way the server indexes it: sync, then read and OCR every file.

    cd backend
    DOSSRA_TEST_DATABASE_URL=postgresql+psycopg://dossra:dossra@localhost/dossra_test \
        uv run python ../tools/bench_indexing.py ../demo-data/out/Dossra-Demo

Uses the throwaway test database (ALL TABLES IN IT ARE DROPPED) and a temporary index folder. Prints the total time
and where it went. Text extraction and OCR are summed over all files, so with several index workers
(DOSSRA_INDEX_WORKERS) they add up to more than the total. Pass --again to also time a second run over the
unchanged folder.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
import uuid
from collections import defaultdict

TIMES: dict[str, float] = defaultdict(float)
COUNTS: dict[str, int] = defaultdict(int)


def timed(module, name: str, label: str) -> None:
    """Replace module.name with a copy that adds its run time to TIMES[label]."""
    fn = getattr(module, name)

    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            TIMES[label] += time.perf_counter() - start
            COUNTS[label] += 1

    setattr(module, name, wrapper)


def run(indexing, source_id: str) -> None:
    from dossra.core.jobs import JobContext

    def ctx(payload=None):
        return JobContext(job_id=uuid.uuid4(), kind="", payload=payload or {}, attempt=1, actor_id=None)

    TIMES.clear()
    COUNTS.clear()
    for label in ("sync (list files, compare)", "read text (with OCR)", "  of which OCR of PDFs",
                  "  of which OCR of images", "write to index (commit)"):
        TIMES[label] = 0.0  # print in this order
    start = time.perf_counter()
    synced = indexing.sync_source(ctx({"source_id": source_id}))
    TIMES["sync (list files, compare)"] = time.perf_counter() - start
    batches = 1
    while indexing.process_pending(ctx()).get("more"):
        batches += 1
    total = time.perf_counter() - start
    print(f"{synced['files']} files, {synced['new']} new, {synced['changed']} changed: {total:.1f} s "
          f"in {batches} batches, {os.environ.get('DOSSRA_INDEX_WORKERS', 'default')} index workers")
    for label, seconds in TIMES.items():
        n = f"  ({COUNTS[label]} calls)" if COUNTS.get(label) else ""
        print(f"  {label:32s} {seconds:7.1f} s{n}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", help="the folder to index, e.g. ../demo-data/out/Dossra-Demo")
    parser.add_argument("--again", action="store_true", help="also time a second run over the unchanged folder")
    args = parser.parse_args()
    url = os.environ.get("DOSSRA_TEST_DATABASE_URL")
    if not url:
        sys.exit("Set DOSSRA_TEST_DATABASE_URL to a throwaway database (all its tables are dropped).")
    os.environ["DOSSRA_DATABASE_URL"] = url
    os.environ["DOSSRA_DATA_DIR"] = tempfile.mkdtemp(prefix="dossra-bench-")
    os.environ.setdefault("DOSSRA_ENV", "development")  # no licence key needed

    from sqlalchemy import text

    import dossra.extract.image as image
    import dossra.extract.pdf as pdf
    from dossra.core.db import get_engine, session_scope
    from dossra.core.models import Source
    from dossra.core.schema import migrate
    from dossra.modules import indexing
    from dossra.search.index import SearchIndex

    with get_engine().begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    migrate()
    with session_scope() as s:
        src = Source(name="Benchmark", provider_id="local.folder", settings={"root_path": os.path.abspath(args.folder)},
                     default_groups=["*"])
        s.add(src)
        s.flush()
        source_id = str(src.id)

    timed(indexing, "extract", "read text (with OCR)")
    timed(pdf, "ocr_pdf", "  of which OCR of PDFs")
    timed(image, "ocr_image", "  of which OCR of images")
    timed(SearchIndex, "replace_many", "write to index (commit)")
    run(indexing, source_id)
    if args.again:
        run(indexing, source_id)


if __name__ == "__main__":
    main()
