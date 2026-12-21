import pytest
from fastapi.testclient import TestClient

from transit_sign import app as app_mod
from transit_sign import board, feed


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGN_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setattr(feed, "fetch", lambda f: (0, []))  # no network in tests
    return TestClient(app_mod.app)


def test_first_run_shows_setup_then_board(client, monkeypatch):
    assert client.get("/api/arrivals").json() == {"configured": False}
    assert client.get("/").status_code == 200 and client.get("/setup").status_code == 200
    info = client.get("/api/setup-info").json()
    assert info["config"] is None and info["urls"][0].endswith("/setup")
    qr = client.get("/api/setup-qr.svg")
    assert qr.status_code == 200 and "xmlns=\"http://www.w3.org/2000/svg\"" in qr.text

    monkeypatch.setattr(app_mod, "geocode", lambda q: [
        {"label": "200 BEDFORD AVENUE, Brooklyn, NY, USA", "short": "200 Bedford Av", "lat": 40.7173, "lon": -73.9569}])
    home = client.get("/api/geocode", params={"q": "200 bedford ave brooklyn"}).json()[0]
    near = client.get("/api/nearby", params={"lat": home["lat"], "lon": home["lon"]}).json()
    picks = [{"stop_id": near[0]["stop_id"]}, {"stop_id": "G29", "walk_min": 7}]
    r = client.post("/api/config", json={"home": {"label": home["short"], "lat": home["lat"], "lon": home["lon"]},
                                         "stations": picks})
    assert r.status_code == 200

    b = client.get("/api/arrivals").json()
    assert b["configured"] and b["home"] == "200 Bedford Av"
    assert [s["name"] for s in b["stations"]] == ["Bedford Av", "Metropolitan Av"]
    assert b["stations"][1]["walk_min"] == 7
    saved = client.get("/api/setup-info").json()["config"]
    assert saved["stations"][0]["name"] == "Bedford Av" and saved["stations"][0]["routes"] == ["L"]


def test_rejects_unknown_station_and_empty_list(client):
    home = {"label": "X", "lat": 40.7, "lon": -73.9}
    assert client.post("/api/config", json={"home": home, "stations": [{"stop_id": "ZZZ"}]}).status_code == 400
    assert client.post("/api/config", json={"home": home, "stations": []}).status_code == 422
    assert not board.config_path().exists()


@pytest.mark.parametrize("raw, short", [
    ("200 BEDFORD AVENUE", "200 Bedford Av"),
    ("350 5TH AVENUE", "350 5th Av"),
    ("100 EASTERN PARKWAY", "100 Eastern Pkwy"),
])
def test_short_label(raw, short):
    assert app_mod.short_label(raw) == short


def test_update_button_leaves_a_request_for_the_pi(client, monkeypatch, tmp_path):
    req = tmp_path / ".update-request"
    monkeypatch.setattr(app_mod, "UPDATE_REQUEST", req)
    v = client.get("/api/version").json()
    assert v["update_pending"] is False and "commit" in v
    assert client.post("/api/update").json() == {"ok": True}
    assert req.exists() and client.get("/api/version").json()["update_pending"] is True


def test_pages_are_never_served_stale(client):
    for path in ("/", "/setup"):
        assert client.get(path).headers["cache-control"] == "no-cache"


def test_save_headline_and_citibike_and_keep_other_settings(client):
    board.save_config({"home": {"label": "X", "lat": 40.7, "lon": -73.9},
                       "stations": [{"stop_id": "L08"}], "alerts": False})
    body = {"home": {"label": "X", "lat": 40.7, "lon": -73.9}, "stations": [{"stop_id": "L08"}]}
    client.post("/api/config", json={**body, "headline": "", "citibike": False})
    cfg = board.load_config()
    assert cfg["headline"] == "" and cfg["citibike"] is False and cfg["alerts"] is False
    client.post("/api/config", json=body)  # automatic headline, Citi Bike on
    cfg = board.load_config()
    assert "headline" not in cfg and "citibike" not in cfg and cfg["alerts"] is False


def test_headline_one_direction(client):
    body = {"home": {"label": "X", "lat": 40.7, "lon": -73.9}, "stations": [{"stop_id": "L08"}]}
    client.post("/api/config", json={**body, "headline": "L", "headline_dir": "N"})
    cfg = board.load_config()
    assert cfg["headline"] == "L" and cfg["headline_dir"] == "N"
    b = client.get("/api/arrivals").json()
    assert b["headline"] == "L" and b["headline_dir"] == "N"
    client.post("/api/config", json={**body, "headline": "L"})  # back to both directions
    assert "headline_dir" not in board.load_config()
    assert client.post("/api/config", json={**body, "headline": "L", "headline_dir": "X"}).status_code == 422


def test_version_reports_last_update_result(client, monkeypatch, tmp_path):
    st = tmp_path / ".update-status"
    monkeypatch.setattr(app_mod, "UPDATE_STATUS", st)
    assert client.get("/api/version").json()["last_update"] is None
    st.write_text("result=rolled_back\nat=2026-11-29T04:05:00-05:00\nversion=abc1234\n"
                  "message=Version def5678 didn't work, so the sign went back to abc1234.\n")
    last = client.get("/api/version").json()["last_update"]
    assert last["result"] == "rolled_back" and last["message"].startswith("Version def5678")


def test_settings_from_the_host_are_read_only(client, monkeypatch):
    cfg = {"home": {"label": "Hosted", "lat": 40.7, "lon": -73.9}, "stations": [{"stop_id": "L08"}]}
    monkeypatch.setenv("SIGN_CONFIG_JSON", __import__("json").dumps(cfg))
    assert client.get("/api/arrivals").json()["home"] == "Hosted"
    assert client.get("/api/setup-info").json()["locked"] is True
    r = client.post("/api/config", json=cfg)
    assert r.status_code == 409 and "managed by its host" in r.json()["detail"]
    assert client.post("/api/config/import", json=cfg).status_code == 409
    assert not board.config_path().exists()


def test_update_button_on_a_read_only_host(client, monkeypatch, tmp_path):
    monkeypatch.setattr(app_mod, "UPDATE_REQUEST", tmp_path / "missing-dir" / ".update-request")
    r = client.post("/api/update")
    assert r.status_code == 409 and "updated by its host" in r.json()["detail"]


def test_single_file_entrypoint_loads_like_a_host_does():
    """Vercel loads the entry file on its own (not as part of a package); the app's
    relative imports must still work. pyproject.toml points it at index.py."""
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    assert 'entrypoint = "index:app"' in (root / "pyproject.toml").read_text()
    spec = importlib.util.spec_from_file_location("host_entry", root / "index.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.app is app_mod.app


def test_pyproject_pins_match_requirements():
    """Hosts like Vercel install from pyproject.toml, the Pi from requirements.txt: same versions."""
    import re
    import tomllib
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    deps = tomllib.loads((root / "pyproject.toml").read_text())["project"]["dependencies"]
    pinned = dict(d.split("==") for d in deps)
    locked = dict(m.groups() for m in re.finditer(r"^([a-z0-9-]+)==(\S+)", (root / "requirements.txt").read_text(), re.M))
    assert pinned and all(locked.get(name) == ver for name, ver in pinned.items()), (pinned, locked)


def test_clear_lettering_setting(client):
    body = {"home": {"label": "X", "lat": 40.7, "lon": -73.9}, "stations": [{"stop_id": "L08"}]}
    assert client.get("/api/arrivals").json() == {"configured": False}
    client.post("/api/config", json={**body, "style": "clear"})
    assert board.load_config()["style"] == "clear"
    assert client.get("/api/arrivals").json()["style"] == "clear"
    client.post("/api/config", json=body)                      # back to LED dots
    assert "style" not in board.load_config()
    assert client.get("/api/arrivals").json()["style"] == "led"


def test_fonts_are_served_by_the_sign(client):
    for f in ("doto-latin-900-normal.woff2", "barlow-condensed-latin-600-normal.woff2"):
        r = client.get(f"/fonts/{f}")
        assert r.status_code == 200 and len(r.content) > 1000
