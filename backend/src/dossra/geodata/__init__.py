"""Public data from federal and canton sources, as modules that can be switched on and off (Idee 17).

- ``catalog.py``: the modules (Schweiz, Kanton Schwyz), their parts, sources and access terms.
- ``fetchers.py``: readers for parts that are fetched regularly (simap.ch).
- ``service.py``: on/off, the fetch jobs, and the search over fetched entries.

<<<<<<< HEAD
Other code asks ``is_enabled(session, "ch.gwr")`` before it queries a source of a part, or takes a
``checker(session)`` when it asks about several.
"""

from .service import checker, is_enabled

__all__ = ["checker", "is_enabled"]
=======
Other code asks ``is_enabled(session, "ch.gwr")`` before it queries a source of a part.
"""

from .service import is_enabled

__all__ = ["is_enabled"]
>>>>>>> origin/main
