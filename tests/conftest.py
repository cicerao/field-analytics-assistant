import pytest


@pytest.fixture(autouse=True)
def usage_log_in_tmp(tmp_path, monkeypatch):
    """Keep test runs out of the real usage log."""
    monkeypatch.setenv("FIELD_ANALYTICS_LOG_FILE", str(tmp_path / "usage.jsonl"))
    monkeypatch.setenv("FIELD_ANALYTICS_LOG", "on")
