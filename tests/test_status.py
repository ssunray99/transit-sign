import time

import pytest
from fastapi.testclient import TestClient

from transit_sign import app as app_mod
from transit_sign import board, extras, feed, status

HOME = {"label": "X", "lat": 40.7140, "lon": -73.9570}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGN_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setattr(feed, "fetch", lambda f: (0, []))
    monkeypatch.setattr(feed, "_cache", {})
    monkeypatch.setattr(extras, "_cache", {})
    monkeypatch.setattr(app_mod, "LAST_BOARD", None)
    return TestClient(app_mod.app)


def test_status_reports_fresh_stale_and_turned_off_sources(tmp_path, monkeypatch):
    now = 1_000_000.0
    monkeypatch.setattr(feed, "_cache", {"gtfs-l": (now - 20, 0, [])})
    monkeypatch.setattr(extras, "_cache", {"alerts": (now - 3600, {}), "weather:40.714,-73.957": (now - 60, {})})
    monkeypatch.setattr(board, "load_config", lambda: {"home": HOME, "stations": [{"stop_id": "L08"}], "citibike": False})
    st = status.collect({"at": int(now), "errors": ["gtfs-g: TimeoutError"]}, root=tmp_path, now=now)
    by = {s["name"]: s for s in st["sources"]}
    assert by["Train times"]["state"] == "ok" and by["Train times"]["age_s"] == 20
    assert by["Service alerts"]["state"] == "stale"
    assert by["Weather"]["state"] == "ok"
    assert by["Citi Bike"]["state"] == "off"
    assert "Service alerts haven't updated for 60 minutes." in st["problems"]
    assert any("gtfs-g" in p for p in st["problems"])


def test_status_flags_failed_updates_and_reads_device(tmp_path, monkeypatch):
    (tmp_path / ".update-status").write_text("result=rolled_back\nat=x\nmessage=Version abc didn't work.\n")
    (tmp_path / ".os-update-status").write_text("result=failed\nat=x\nmessage=Some system updates failed.\n")
    monkeypatch.setattr(board, "load_config", lambda: None)
    st = status.collect(None, root=tmp_path, now=time.time())
    assert "Version abc didn't work." in st["problems"]
    assert "Some system updates failed." in st["problems"]
    assert st["device"]["disk_free_gb"] is not None   # works anywhere; temperature/model only on a Pi
    assert st["configured"] is False


def test_status_endpoint_after_a_board(client):
    board.save_config({"home": HOME, "stations": [{"stop_id": "L08"}]})
    client.get("/api/arrivals")
    st = client.get("/api/status").json()
    assert st["last_board"]["errors"] == [] and "version" in st and isinstance(st["problems"], list)


def test_backup_download_and_restore(client):
    assert client.get("/api/config/export").status_code == 404   # nothing saved yet
    cfg = {"home": HOME, "stations": [{"stop_id": "L08", "walk_min": 7}, {"stop_id": "G29"}],
           "headline": "L", "headline_dir": "N", "citibike": False, "alerts": False}
    board.save_config(cfg)
    r = client.get("/api/config/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    saved = r.json()

    board.config_path().unlink()                                   # a fresh SD card
    assert client.post("/api/config/import", json={**saved, "junk": 1}).status_code == 200
    assert board.load_config() == cfg                              # unknown fields dropped


def test_restore_rejects_bad_files(client):
    assert client.post("/api/config/import", json={"home": HOME, "stations": [{"stop_id": "ZZZ"}]}).status_code == 400
    assert client.post("/api/config/import", json={"stations": [{"stop_id": "L08"}]}).status_code == 422
    assert client.post("/api/config/import", json={"home": HOME, "stations": []}).status_code == 422
    assert not board.config_path().exists()
