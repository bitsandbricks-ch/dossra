"""Shared test setup. Tests run as a development install (DOSSRA_ENV=development): no licence key is needed to
index, and development licence keys are accepted. tests/test_licence.py switches to production where it needs to."""

import os

os.environ.setdefault("DOSSRA_ENV", "development")
