"""Make the generator modules in ``samples/source`` importable for the tests.

The test modules skip (rather than fail) when the generator tooling is not installed, so a repository-wide
``pytest`` run in another environment is not broken by them. A skipped run checks nothing, so wherever the run
is meant to prove something (CI, a release check) set ``VERDICTUM_SAMPLES_STRICT=1``: a missing package then
stops the run with an error instead of letting it pass.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

SOURCE_DIR = Path(__file__).resolve().parents[1]
if str(SOURCE_DIR) not in sys.path:
    sys.path.insert(0, str(SOURCE_DIR))

# The packages the test modules import with pytest.importorskip (requirements.txt names them).
TOOLING = ("docx", "pypdf", "pypdfium2", "numpy", "PIL")


def pytest_configure(config: pytest.Config) -> None:
    if os.environ.get("VERDICTUM_SAMPLES_STRICT") != "1":
        return
    missing = [name for name in TOOLING if importlib.util.find_spec(name) is None]
    if missing:
        raise pytest.UsageError(
            "VERDICTUM_SAMPLES_STRICT=1 but the sample tooling is missing: "
            + ", ".join(missing)
            + " (pip install -r samples/source/requirements.txt)"
        )
