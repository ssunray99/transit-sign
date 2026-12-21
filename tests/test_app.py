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


# ---- buses: set up and saved, not on the board yet ----

BUS_KEY = "secret-key-123"


def _setup_home(client):
    r = client.post("/api/config", json={"home": {"label": "Home", "lat": 40.7173, "lon": -73.9569},
                                         "stations": [{"stop_id": "L08"}]})
    assert r.status_code == 200


def test_bus_settings_are_saved_but_the_key_never_comes_back(client):
    _setup_home(client)
    stop = {"id": "302287", "name": "Bedford Av / N 7 St", "direction": "S", "routes": ["B62"]}
    r = client.post("/api/config", json={"home": {"label": "Home", "lat": 40.7173, "lon": -73.9569},
                                         "stations": [{"stop_id": "L08"}], "buses": {"key": BUS_KEY, "stops": [stop]}})
    assert r.status_code == 200 and BUS_KEY not in r.text
    assert r.json()["config"]["buses"] == {"has_key": True, "stops": [stop]}
    assert board.load_config()["buses"]["key"] == BUS_KEY

    info = client.get("/api/setup-info")
    assert BUS_KEY not in info.text and info.json()["config"]["buses"]["has_key"] is True

    # Saving again without a key keeps the saved one; leaving buses out keeps everything.
    client.post("/api/config", json={"home": {"label": "Home", "lat": 40.7173, "lon": -73.9569},
                                     "stations": [{"stop_id": "L08"}], "buses": {"stops": []}})
    assert board.load_config()["buses"] == {"key": BUS_KEY, "stops": []}
    client.post("/api/config", json={"home": {"label": "Home", "lat": 40.7173, "lon": -73.9569},
                                     "stations": [{"stop_id": "L08"}]})
    assert board.load_config()["buses"]["key"] == BUS_KEY
    # An empty key and no stops removes buses altogether.
    client.post("/api/config", json={"home": {"label": "Home", "lat": 40.7173, "lon": -73.9569},
                                     "stations": [{"stop_id": "L08"}], "buses": {"key": "", "stops": []}})
    assert "buses" not in board.load_config()

    # Without stops, no bus panel; the key never reaches the board.
    assert client.get("/api/arrivals").json()["buses"] == []


def test_bus_stop_codes_are_checked(client):
    _setup_home(client)
    r = client.post("/api/config", json={"home": {"label": "Home", "lat": 40.7173, "lon": -73.9569},
                                         "stations": [{"stop_id": "L08"}],
                                         "buses": {"key": "k", "stops": [{"id": "../etc"}]}})
    assert r.status_code == 422


def test_bus_backup_keeps_the_key(client):
    _setup_home(client)
    client.post("/api/config", json={"home": {"label": "Home", "lat": 40.7173, "lon": -73.9569},
                                     "stations": [{"stop_id": "L08"}],
                                     "buses": {"key": BUS_KEY, "stops": [{"id": "302287", "routes": ["B62"]}]}})
    backup = client.get("/api/config/export").json()
    assert backup["buses"]["key"] == BUS_KEY
    r = client.post("/api/config/import", json=backup)
    assert r.status_code == 200 and BUS_KEY not in r.text
    assert board.load_config()["buses"]["key"] == BUS_KEY


def test_bus_stop_search_and_preview(client, monkeypatch):
    from transit_sign import extras
    # No key yet: ask for one.
    r = client.post("/api/buses/nearby", json={"lat": 40.7173, "lon": -73.9569})
    assert r.status_code == 400 and "key" in r.json()["detail"]
    assert client.get("/api/buses").json() == {"configured": False}

    seen = {}
    def fake_near(lat, lon, key, walk):
        seen["key"] = key
        return [{"id": "302287", "name": "Bedford Av / N 7 St", "direction": "S", "walk_min": round(walk(lat, lon)) + 2,
                 "routes": ["B62"]}]
    monkeypatch.setattr(extras, "bus_stops_near", fake_near)
    r = client.post("/api/buses/nearby", json={"lat": 40.7173, "lon": -73.9569, "key": "typed"})
    assert r.status_code == 200 and r.json()[0]["walk_min"] == 2 and seen["key"] == "typed"

    def failing(*_a):
        raise ValueError("Bus Time didn't accept that key, or didn't answer.")
    monkeypatch.setattr(extras, "bus_stops_near", failing)
    r = client.post("/api/buses/nearby", json={"lat": 40.7173, "lon": -73.9569, "key": "typed"})
    assert r.status_code == 502 and "didn't accept" in r.json()["detail"]

    _setup_home(client)
    client.post("/api/config", json={"home": {"label": "Home", "lat": 40.7173, "lon": -73.9569},
                                     "stations": [{"stop_id": "L08"}],
                                     "buses": {"key": BUS_KEY, "stops": [{"id": "302287", "name": "Bedford Av"},
                                                                         {"id": "305000", "name": "Elsewhere"}]}})
    monkeypatch.setattr(extras, "bus_arrivals", lambda ids, key: {
        "302287": [{"route": "B62", "to": "Downtown Brooklyn", "at": 0, "min": 4, "away": "2 stops away"}],
        "305000": {"error": "No such stop"}})
    got = client.get("/api/buses").json()
    assert got["configured"] and got["stops"][0]["arrivals"][0]["route"] == "B62"
    assert got["stops"][1] == {"id": "305000", "name": "Elsewhere", "direction": "", "routes": [],
                               "arrivals": [], "error": "No such stop"}
    assert BUS_KEY not in client.get("/api/buses").text


def test_save_bus_key_checks_it_first(client, monkeypatch):
    from transit_sign import extras
    r = client.post("/api/buses/key", json={"key": BUS_KEY})
    assert r.status_code == 400 and "address" in r.json()["detail"]      # nothing set up yet
    _setup_home(client)

    def refuse(*_a):
        raise ValueError("Bus Time didn't accept that key, or didn't answer.")
    monkeypatch.setattr(extras, "bus_stops_near", refuse)
    r = client.post("/api/buses/key", json={"key": BUS_KEY})
    assert r.status_code == 400 and "wasn't saved" in r.json()["detail"] and BUS_KEY not in r.text
    assert "buses" not in board.load_config()

    stop = {"id": "302287", "name": "Bedford Av", "direction": "S", "walk_min": 3, "routes": ["B62"]}
    monkeypatch.setattr(extras, "bus_stops_near", lambda *a: [stop])
    r = client.post("/api/buses/key", json={"key": f" {BUS_KEY} "})
    assert r.status_code == 200 and r.json()["stops"] == [stop] and BUS_KEY not in r.text
    assert board.load_config()["buses"] == {"stops": [], "key": BUS_KEY}


def test_board_includes_buses_without_the_key(client, monkeypatch):
    from transit_sign import extras
    _setup_home(client)
    client.post("/api/config", json={"home": {"label": "Home", "lat": 40.7173, "lon": -73.9569},
                                     "stations": [{"stop_id": "L08"}],
                                     "buses": {"key": BUS_KEY, "stops": [{"id": "302287", "name": "Bedford Av", "walk_min": 4},
                                                                         {"id": "305000", "name": "Elsewhere"}]}})
    seen = {}

    def fake(ids, key):
        seen["args"] = (ids, key)
        return {"302287": [{"route": "B62", "to": "Queens Plaza", "at": 0, "min": 5, "away": ""}],
                "305000": {"error": "No such stop"}}
    monkeypatch.setattr(extras, "fetch_buses", fake)
    r = client.get("/api/arrivals")
    assert BUS_KEY not in r.text and seen["args"] == (["302287", "305000"], BUS_KEY)
    b = r.json()["buses"]
    assert b[0]["walk_min"] == 4 and b[0]["arrivals"][0]["route"] == "B62" and b[0]["error"] is None
    assert b[1]["arrivals"] == [] and b[1]["error"] == "Bus times unavailable"
