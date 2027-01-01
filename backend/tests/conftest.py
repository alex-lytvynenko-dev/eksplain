"""No test may read or write the real history database in the home directory."""

from __future__ import annotations

import pytest

from eksplain.config import settings
from eksplain.runner import ScanStatus, store


@pytest.fixture(autouse=True)
def _memory_history(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "db_path", ":memory:")
    monkeypatch.setattr(store, "_history", None)
    # A test that stops the app in mid-scan must not leave the next one "running".
    monkeypatch.setattr(store, "status", ScanStatus())
