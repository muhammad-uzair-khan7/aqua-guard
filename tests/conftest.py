import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def separate_database(tmp_path, monkeypatch):
    """No test touches the real incident database or the real alert settings."""
    monkeypatch.setenv("AQUAGUARD_DB", str(tmp_path / "test.db"))
    monkeypatch.setattr("services.notification_service.ENV_FILE", tmp_path / "none.env")
    for name in list(os.environ):
        if name.startswith(("SMTP_", "WHATSAPP_", "ALERT_")):
            monkeypatch.delenv(name)
