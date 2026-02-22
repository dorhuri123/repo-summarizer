import pytest


@pytest.fixture()
def mock_env(monkeypatch):
    """Set a dummy NEBIUS_API_KEY so the app can import without crashing."""
    monkeypatch.setenv("NEBIUS_API_KEY", "test-key")
