import pytest


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Skip real sleeps, and record how long each would have been."""
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    return waits
