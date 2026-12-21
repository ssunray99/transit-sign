import pytest

from transit_sign import extras


@pytest.fixture(autouse=True)
def no_network_extras(monkeypatch):
    """Tests never reach the real alerts or weather services; a test that wants them
    passes its own fetch_alerts / fetch_weather / fetch_citibike."""
    def offline(*_a, **_k):
        raise ConnectionError("offline in tests")
    monkeypatch.setattr(extras, "fetch_alerts", offline)
    monkeypatch.setattr(extras, "fetch_weather", offline)
    monkeypatch.setattr(extras, "fetch_citibike", offline)
    monkeypatch.setattr(extras, "fetch_buses", offline)
