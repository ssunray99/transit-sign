"""The board and setup page in a real browser (Chromium via Playwright), against the
real app with fake data sources, so results never depend on live MTA data.

Run with:  pytest -m browser
Needs Chromium for Playwright (`python -m playwright install chromium`), or set
PLAYWRIGHT_CHROMIUM to a Chromium binary.
"""
import json
import os
import socket
import threading
import time

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
import uvicorn  # noqa: E402

from tests.test_board import _feed, _trip  # noqa: E402
from transit_sign import app as app_mod  # noqa: E402
from transit_sign import board, extras, feed  # noqa: E402

pytestmark = pytest.mark.browser

# A home at Lorimer St station; the stations around it.
HOME = {"label": "Test Home", "lat": 40.714063, "lon": -73.950275}
STATIONS = [{"stop_id": s} for s in ("L08", "G29", "L10", "M16")]


# ---- fake data, relative to now ----------------------------------------------

def fake_feed(name):
    now = int(time.time())
    m = lambda mins: now + mins * 60  # noqa: E731
    feeds = {
        "gtfs-l": _feed(
            _trip("L1", "L", [("L08N", m(4)), ("L10N", m(6)), ("L01N", m(20))]),
            _trip("L2", "L", [("L08N", m(16)), ("L10N", m(18)), ("L01N", m(32))]),
            _trip("L3", "L", [("L10S", m(5)), ("L29S", m(40))]),
            _trip("L4", "L", [("L08S", m(14)), ("L10S", m(16)), ("L29S", m(50))]),
            _trip("L5", "L", [("L08N", m(27)), ("L10N", m(29)), ("L01N", m(43))]),
            _trip("L6", "L", [("L08S", m(25)), ("L10S", m(27)), ("L29S", m(61))]),
            _trip("L7", "L", [("L08S", m(36)), ("L10S", m(38)), ("L29S", m(70))]),
        ),
        "gtfs-g": _feed(_trip("G1", "G", [("G29N", m(9)), ("G22N", m(20))]),
                        _trip("G2", "G", [("G29S", m(11)), ("F27S", m(40))])),
        "gtfs-jz": _feed(_trip("J1", "J", [("M16S", m(13)), ("M18S", m(16)), ("M23S", m(25))]),
                         _trip("J2", "J", [("M16N", m(15)), ("G05N", m(50))])),
        "gtfs-bdfm": _feed(),
    }
    return feed.parse_feed(feeds[name])


def fake_alerts():
    return {"entity": [{"alert": {
        "active_period": [{"start": int(time.time()) - 600}],
        "informed_entity": [{"route_id": "L"}],
        "header_text": {"translation": [{"language": "en", "text": "[L] trains are delayed in both directions"}]},
        "description_text": {"translation": [{"language": "en",
                                              "text": "Allow extra travel time.\n\nWhat's happening?\nSignal problems"}]},
        "transit_realtime.mercury_alert": {"alert_type": "Delays"},
    }}]}


def fake_weather(lat, lon):
    return {"current": {"time": "2026-11-30T09:15", "temperature_2m": 44.2, "apparent_temperature": 37.0,
                        "weather_code": 0},
            "hourly": {"time": ["2026-11-30T09:00", "2026-11-30T10:00", "2026-11-30T11:00"],
                       "precipitation_probability": [0, 10, 80], "weather_code": [0, 3, 61]}}


def fake_citibike():
    info = {"data": {"stations": [
        {"station_id": "a", "name": "Union Av & Grand St", "lat": 40.7130, "lon": -73.9510},
        {"station_id": "b", "name": "Lorimer St & Metropolitan Av", "lat": 40.7145, "lon": -73.9495},
    ]}}
    status = {"data": {"stations": [
        {"station_id": "a", "num_bikes_available": 12, "num_ebikes_available": 5, "num_docks_available": 3,
         "is_installed": 1, "is_renting": 1, "is_returning": 1},
        {"station_id": "b", "num_bikes_available": 4, "num_ebikes_available": 1, "num_docks_available": 9,
         "is_installed": 1, "is_renting": 1, "is_returning": 1},
    ]}}
    return info, status


def fake_geocode(q):
    if "bedford" in q.lower():
        return [{"label": "200 BEDFORD AVENUE, Brooklyn, NY, USA", "short": "200 Bedford Av",
                 "lat": 40.7173, "lon": -73.9569}]
    return [{"label": "LORIMER STREET, Brooklyn, NY, USA", "short": "Lorimer St",
             "lat": HOME["lat"], "lon": HOME["lon"]}]


# ---- the app in the background, and the browser -------------------------------

@pytest.fixture(scope="module")
def base_url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app_mod.app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    t.join(timeout=5)


@pytest.fixture(autouse=True)
def fakes(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGN_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setattr(feed, "fetch", fake_feed)
    monkeypatch.setattr(extras, "fetch_alerts", fake_alerts)
    monkeypatch.setattr(extras, "fetch_weather", fake_weather)
    monkeypatch.setattr(extras, "fetch_citibike", fake_citibike)
    monkeypatch.setattr(app_mod, "geocode", fake_geocode)
    monkeypatch.setattr(app_mod, "UPDATE_REQUEST", tmp_path / ".update-request")
    monkeypatch.setattr(app_mod, "UPDATE_STATUS", tmp_path / ".update-status")
    for name in ("WIFI_STATE", "WIFI_NETWORKS", "WIFI_STATUS", "WIFI_REQUEST"):
        monkeypatch.setattr(app_mod, name, tmp_path / name.lower())


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        path = os.environ.get("PLAYWRIGHT_CHROMIUM")
        b = p.chromium.launch(**({"executable_path": path} if path else {}))
        yield b
        b.close()


@pytest.fixture
def open_page(browser, base_url):
    """open_page(path, phone=False) -> page; fails the test on any JavaScript error."""
    pages, errors = [], []

    def _open(path, phone=False, **ctx):
        size = {"width": 390, "height": 844} if phone else {"width": 1024, "height": 600}
        context = browser.new_context(viewport=ctx.pop("viewport", size), is_mobile=phone, accept_downloads=True, **ctx)
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base_url + path)
        pages.append(context)
        return page

    yield _open
    for c in pages:
        c.close()
    assert errors == [], f"JavaScript errors: {errors}"


def configure(**extra):
    board.save_config({"home": HOME, "stations": STATIONS, **extra})


def no_sideways_scroll(page):
    return page.evaluate("document.documentElement.scrollWidth <= innerWidth")


# ---- the board ---------------------------------------------------------------

def test_first_run_shows_a_scannable_setup_screen(open_page):
    page = open_page("/?lite")
    page.wait_for_selector(".station.setup img.qr")
    page.wait_for_function("document.querySelector('img.qr').naturalWidth > 0")  # the QR image loaded
    assert page.locator(".station.setup .url").count() >= 1
    assert page.locator("#hero").is_hidden()


def test_board_fits_a_pi_screen_and_shows_everything(open_page):
    configure(headline="L", headline_dir="N")
    page = open_page("/?lite")
    page.wait_for_selector("#next .line")
    # Everything on one 1024x600 screen, alerts line included (it once overflowed).
    assert page.evaluate("document.documentElement.scrollHeight <= innerHeight + 2")
    assert page.locator("footer").is_visible()
    # Headline: only the Manhattan-bound L, with when to leave, not blinking.
    lines = page.locator("#next .line")
    assert lines.count() == 1
    assert "8 AV" in lines.first.inner_text().upper() and "LEAVE" in lines.first.inner_text().upper()
    assert page.locator("#next .leave").evaluate("e => getComputedStyle(e).animationName") == "none"
    # Stations, Citi Bike, weather, alert badge and alert text.
    assert page.locator(".station").count() == 4
    assert page.locator("#bike .dock").count() == 2
    assert "44°" in page.locator("#wx").inner_text()
    assert page.locator(".badge").first.inner_text().upper().endswith("DELAYS")
    ticker = page.locator("#ticker").inner_text().upper()
    assert "DELAYED IN BOTH DIRECTIONS" in ticker and "WHY: SIGNAL PROBLEMS" in ticker


@pytest.mark.parametrize("w,h", [(1024, 600), (800, 480)])
def test_board_shows_three_trains_each_way_on_a_pi_screen(open_page, w, h):
    # 800x480 is the official 7" Raspberry Pi display.
    configure(headline="L", headline_dir="N")
    page = open_page("/?lite", viewport={"width": w, "height": h})
    page.wait_for_selector("#next .line")
    assert page.evaluate("document.documentElement.scrollHeight <= innerHeight + 2")
    lorimer = page.locator(".station", has_text="Lorimer St")
    assert lorimer.locator(".dir").count() == 2
    for d in range(2):
        assert lorimer.locator(".dir").nth(d).locator(".row").count() == 3
    # The station sign: name, its lines, walk time; the column of minutes is headed "Min".
    assert lorimer.locator("h2 .lines .bullet").count() >= 1
    assert lorimer.locator(".dir-label").first.inner_text().upper().endswith("MIN")


def test_board_lists_trains_you_can_catch(open_page):
    # Graham Av (L10) at a 9-minute walk: the 5-minute train is out of reach, the
    # 6-minute one is worth a run (over 60% of the walk), and then come trains you'll make.
    board.save_config({"home": HOME, "stations": [{"stop_id": "L10", "walk_min": 9}]})
    page = open_page("/?lite")
    page.wait_for_selector(".station .row")
    to_manhattan = page.locator(".dir").nth(0).locator(".row .eta").all_inner_texts()
    assert [int(x) for x in to_manhattan] in ([5, 17, 28], [6, 18, 29])
    assert "miss" in page.locator(".dir").nth(0).locator(".row").first.get_attribute("class")
    assert "miss" not in page.locator(".dir").nth(0).locator(".row").nth(1).get_attribute("class")


def test_board_on_a_phone_has_no_sideways_scroll(open_page):
    configure()
    page = open_page("/", phone=True)
    page.wait_for_selector(".station .row")
    assert no_sideways_scroll(page)


# ---- the setup page ----------------------------------------------------------

def test_first_setup_from_a_phone(open_page):
    page = open_page("/setup", phone=True)
    page.fill("#q", "Lorimer St, Brooklyn")
    page.click("#find")
    page.wait_for_selector("label.station")
    assert page.input_value("#label") == "Lorimer St"
    assert page.locator("label.station input[type=checkbox]:checked").count() >= 2
    assert no_sideways_scroll(page)   # the headline dropdown once widened the page
    values = page.locator("#headline option").evaluate_all("os => os.map(o => o.value)")
    assert values[0] == "auto" and "L:N" in values and values[-1] == "off"

    page.select_option("#headline", "auto")   # "Automatic" once failed to save
    page.click("#save")
    page.wait_for_selector("#done:not([hidden])")
    cfg = board.load_config()
    assert cfg["home"]["label"] == "Lorimer St" and "headline" not in cfg

    page.select_option("#headline", "L:N")
    page.uncheck("#citibike")
    page.click("#save")
    page.wait_for_function("document.getElementById('status').textContent === ''")
    cfg = board.load_config()
    assert cfg["headline"] == "L" and cfg["headline_dir"] == "N" and cfg["citibike"] is False


def test_moving_to_a_new_address_renames_the_sign(open_page):
    board.save_config({"home": {**HOME, "label": "Old Name"}, "stations": STATIONS})
    page = open_page("/setup", phone=True)
    page.wait_for_selector("label.station")
    assert page.input_value("#label") == "Old Name"
    page.fill("#q", "200 Bedford Ave")
    page.click("#find")
    page.wait_for_function("document.getElementById('label').value === '200 Bedford Av'")
    page.click("#save")
    page.wait_for_selector("#done:not([hidden])")
    assert board.load_config()["home"]["label"] == "200 Bedford Av"


def test_more_menu_status_and_settings_backup(open_page, tmp_path):
    configure(headline="L")
    page = open_page("/setup", phone=True)
    page.wait_for_selector("label.station")
    assert page.locator("#more").evaluate("d => d.open") is False   # tucked away until opened
    page.click("#more summary")
    page.wait_for_function("document.getElementById('status-list').children.length > 0")
    assert "Sign version" in page.locator("#status-list").inner_text()
    assert no_sideways_scroll(page)

    with page.expect_download() as dl:
        page.click("#export")
    backup = tmp_path / "backup.json"
    dl.value.save_as(backup)
    assert json.loads(backup.read_text()) == board.load_config()

    board.config_path().unlink()                 # a fresh SD card
    page.set_input_files("#import-file", str(backup))
    page.wait_for_function("document.getElementById('backup-status').textContent.includes('restored')")
    assert board.load_config() == json.loads(backup.read_text())


def test_restore_refuses_a_file_that_is_not_a_backup(open_page, tmp_path):
    configure()
    page = open_page("/setup", phone=True)
    page.wait_for_selector("label.station")
    page.click("#more summary")
    bad = tmp_path / "notes.json"
    bad.write_text("this is not json")
    page.set_input_files("#import-file", str(bad))
    page.wait_for_function("document.getElementById('backup-status').textContent.length > 0")
    assert "isn't a settings backup" in page.locator("#backup-status").inner_text()


# ---- Wi-Fi ----------------------------------------------------------------

def wifi_state(mode, **extra):
    app_mod.WIFI_STATE.write_text(json.dumps({"mode": mode, "network": "", "hotspot_ssid": "Transit-Sign-Setup",
                                              "hotspot_password": "abcd2345", "at": int(time.time()), **extra}))


def test_sign_shows_wifi_setup_when_the_hotspot_is_on(open_page):
    configure()
    wifi_state("hotspot")
    page = open_page("/?lite")
    page.wait_for_selector(".station.setup.wifi")
    assert page.locator(".station.setup.wifi img.qr").count() == 2
    page.wait_for_function("[...document.querySelectorAll('img.qr')].every(i => i.naturalWidth > 0)")
    text = page.locator(".station.setup.wifi").inner_text()
    assert "Transit-Sign-Setup" in text and "abcd2345" in text and "10.42.0.1:8000/wifi" in text
    assert page.locator("#hero").is_hidden()


def test_sign_says_no_internet_while_reconnecting(open_page):
    configure()
    wifi_state("connecting")
    page = open_page("/?lite")
    page.wait_for_function("document.getElementById('stations').innerText.toUpperCase().includes('NO INTERNET')")
    assert page.locator(".station .row").count() == 0


def test_wifi_page_saves_a_network_with_its_password(open_page):
    wifi_state("online", network="Wired connection 1")
    app_mod.WIFI_NETWORKS.write_text(json.dumps([{"ssid": "New Place", "signal": 70, "secure": True}]))
    page = open_page("/wifi", phone=True)
    page.wait_for_selector("#form:not([hidden])")
    assert "Wired connection 1" in page.locator("#now").inner_text()
    assert page.locator("#go").inner_text() == "Save network"
    page.click(".net")                                    # pick a scanned network
    assert page.input_value("#ssid") == "New Place"
    page.fill("#password", "correct-horse")
    assert page.get_attribute("#password", "type") == "password"
    page.click("#show")
    assert page.get_attribute("#password", "type") == "text"  # check what you typed
    page.click("#go")
    page.wait_for_function("document.getElementById('password').value === ''")
    assert json.loads(app_mod.WIFI_REQUEST.read_text()) == {"action": "save", "ssid": "New Place",
                                                            "password": "correct-horse"}
    assert no_sideways_scroll(page)


def test_wifi_page_from_the_hotspot_joins_now(open_page):
    wifi_state("hotspot")
    page = open_page("/wifi", phone=True)
    page.wait_for_selector("#form:not([hidden])")
    assert page.locator("#go").inner_text() == "Join this network"
    page.fill("#ssid", "HomeNet")
    page.fill("#password", "short")
    page.click("#go")
    assert "at least 8" in page.locator("#msg").inner_text()  # caught before sending
    page.fill("#password", "correct-horse")
    page.click("#go")
    page.wait_for_function("document.getElementById('password').value === ''")
    assert json.loads(app_mod.WIFI_REQUEST.read_text())["action"] == "connect"


def test_sign_says_so_when_it_cannot_reach_the_mta(open_page, monkeypatch):
    configure()

    def down(name):
        raise OSError("offline")
    monkeypatch.setattr(feed, "fetch", down)
    page = open_page("/?lite")
    page.wait_for_function("document.getElementById('stations').innerText.toUpperCase().includes('NO INTERNET')")
    assert "CAN'T REACH THE MTA" in page.locator("#stations").inner_text().upper()


def test_board_shows_a_small_version_tag(open_page):
    configure()
    page = open_page("/?lite")
    page.wait_for_selector("#next .line")
    v = app_mod.running_version()
    if not v["commit"]:
        pytest.skip("not a git checkout")
    page.wait_for_function("document.getElementById('ver').textContent.startsWith('v')")
    assert page.locator("#ver").inner_text().startswith("v" + v["commit"])


def test_version_tag_uses_the_local_date(open_page):
    """The tag's date is when the version was made, in the viewer's own time zone (a late
    evening in New York is already the next day in UTC)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    configure()
    v = app_mod.running_version()
    if not v["commit"]:
        pytest.skip("not a git checkout")
    page = open_page("/?lite", timezone_id="America/New_York", locale="en-US")
    page.wait_for_function("document.getElementById('ver').textContent.startsWith('v')")
    local = datetime.fromtimestamp(v["time"], ZoneInfo("America/New_York"))
    assert page.locator("#ver").inner_text() == f"v{v['commit']} · {local.strftime('%b')} {local.day}"


def test_sign_explains_a_network_without_internet_with_a_qr_code(open_page, monkeypatch):
    configure()
    monkeypatch.setattr(app_mod, "_lan_ip", lambda: "192.168.1.23")
    wifi_state("online", network="Building WiFi", internet="portal",
               detail="'Building WiFi' wants a sign-in web page before it allows internet.")
    page = open_page("/?lite")
    page.wait_for_selector(".station.setup .lan img.qr")
    page.wait_for_function("document.querySelector('.lan img.qr').naturalWidth > 0")
    text = page.locator("#stations").inner_text()
    assert "sign-in web page" in text and "192.168.1.23:8000/wifi" in text
    first = page.locator(".lan img.qr").element_handle()
    page.wait_for_timeout(6000)                                   # a redraw doesn't replace the QR image
    assert page.evaluate("(e) => e.isConnected", first)   # still the same element: no flicker


def test_wifi_page_switches_networks_when_there_is_no_internet(open_page):
    wifi_state("online", network="Building WiFi", internet="none", detail="On 'Building WiFi', but no internet.")
    page = open_page("/wifi", phone=True)
    page.wait_for_selector("#form:not([hidden])")
    assert page.locator("#go").inner_text() == "Join this network"
    page.fill("#ssid", "HomeNet")
    page.fill("#password", "correct-horse")
    page.click("#go")
    page.wait_for_function("document.getElementById('password').value === ''")
    assert json.loads(app_mod.WIFI_REQUEST.read_text())["action"] == "connect"


def test_board_shows_its_setup_address_on_a_pi(open_page, monkeypatch):
    configure()
    monkeypatch.setattr(app_mod, "_lan_ip", lambda: "192.168.1.23")
    page = open_page("/?lite")
    page.wait_for_selector("#next .line")
    assert "Setup:" not in page.locator("#ver").inner_text()       # not a Pi: no address
    wifi_state("online", network="HomeNet", internet="ok")
    page.reload()
    page.wait_for_function("document.getElementById('ver').textContent.includes('Setup:')")
    assert page.locator("#ver").inner_text().startswith("Setup: 192.168.1.23:8000/setup")


def test_lettering_comes_from_the_sign_itself(open_page, base_url):
    """The fonts ship with the sign, so it looks the same when it's offline."""
    configure()
    page = open_page("/?lite")
    outside = []
    page.on("request", lambda r: outside.append(r.url) if not r.url.startswith(base_url) else None)
    page.reload()
    page.wait_for_selector("#next .line")
    page.wait_for_function("document.fonts.check('900 16px Doto')")
    assert page.evaluate("document.fonts.check('900 16px Doto')")
    assert not [u for u in outside if "font" in u], outside


def test_buses_are_set_up_on_the_setup_page_and_shown_on_the_board(open_page, monkeypatch):
    configure()
    keys = []

    def fake_bus_stops(lat, lon, key, walk):
        keys.append(key)
        return [{"id": "302287", "name": "Lorimer St / Metropolitan Av", "direction": "E", "walk_min": 2, "routes": ["Q54", "Q59"]},
                {"id": "302300", "name": "Union Av / Grand St", "direction": "N", "walk_min": 5, "routes": ["B24"]}]
    monkeypatch.setattr(extras, "bus_stops_near", fake_bus_stops)
    monkeypatch.setattr(extras, "bus_arrivals", lambda ids, key: {
        i: [{"route": "Q59", "to": "Ridgewood", "at": 0, "min": 3, "away": "approaching"}] for i in ids})
    monkeypatch.setattr(extras, "fetch_buses", lambda ids, key: {
        i: [{"route": "Q59", "to": "Ridgewood", "at": int(time.time()) + 600, "min": 10, "away": ""}] for i in ids})

    page = open_page("/setup", phone=True)
    page.wait_for_selector("#stations label.station")
    assert no_sideways_scroll(page)
    assert page.is_hidden("#bus-find") and page.is_visible("#bus-key-save")
    page.click("#bus-key-save")
    page.wait_for_selector("#bus-error:not([hidden])")
    assert "Paste your key" in page.text_content("#bus-error")

    # A key the MTA turns down is not saved.
    def refuse(*_a):
        raise ValueError("Bus Time didn't accept that key, or didn't answer.")
    monkeypatch.setattr(extras, "bus_stops_near", refuse)
    page.fill("#bus-key", "wrong-key-000")
    page.click("#bus-key-save")
    page.wait_for_function("document.getElementById('bus-error').textContent.includes(\"wasn't saved\")")
    assert "buses" not in board.load_config() and page.is_hidden("#bus-key-hint")

    # One tap: checked, saved, confirmed, and the nearby stops listed.
    monkeypatch.setattr(extras, "bus_stops_near", fake_bus_stops)
    page.fill("#bus-key", "my-bus-key")
    page.click("#bus-key-save")
    page.wait_for_selector("#bus-key-hint:not([hidden])")
    assert "Key works and is saved" in page.text_content("#bus-key-hint")
    assert board.load_config()["buses"]["key"] == "my-bus-key"
    page.wait_for_selector("#bus-stops label.station")
    assert keys == ["my-bus-key"] and "Q59" in page.text_content("#bus-stops")
    assert page.is_visible("#bus-pick") and page.is_visible("#bus-find")
    assert no_sideways_scroll(page)
    page.check("#bus-stops input[value='302287']")
    page.click("#save")
    page.wait_for_selector("#done:not([hidden])")

    cfg = board.load_config()
    assert cfg["buses"]["key"] == "my-bus-key" and [s["id"] for s in cfg["buses"]["stops"]] == ["302287"]
    assert len(cfg["stations"]) == len(STATIONS)        # bus stops never end up as subway stations
    assert page.input_value("#bus-key") == ""            # the key isn't kept on the page
    page.click("#bus-check")
    page.wait_for_function("document.getElementById('bus-preview').textContent.includes('Q59 3 min')")

    # Next visit: the saved stop is ticked, the key is only "saved", and the board has no buses yet.
    page2 = open_page("/setup", phone=True)
    page2.wait_for_selector("#bus-stops input[value='302287']:checked")
    assert page2.is_visible("#bus-key-hint") and "my-bus-key" not in page2.content()
    board_page = open_page("/")
    board_page.wait_for_selector(".station.buses .row")
    panel = board_page.locator(".station.buses")
    assert "LORIMER ST / METROPOLITAN AV" in panel.inner_text().upper() and panel.locator(".bus-pill").first.inner_text() == "Q59"


def test_classic_look_keeps_three_trains(open_page):
    configure(headline="L", headline_dir="N", look="classic")
    page = open_page("/?lite")
    page.wait_for_selector("body.classic .station .row")
    assert page.evaluate("document.documentElement.scrollHeight <= innerHeight + 2")
    lorimer = page.locator(".station", has_text="Lorimer St")
    assert lorimer.locator(".dir").first.locator(".row").count() == 3
    assert lorimer.locator(".row .eta").first.inner_text().upper().endswith("MIN")
    assert lorimer.locator("h2 .lines").is_hidden()


def test_setup_page_switches_the_look(open_page):
    configure()
    page = open_page("/setup", phone=True)
    page.wait_for_selector("#stations label.station")
    page.check("#classic")
    page.click("#save")
    page.wait_for_selector("#done:not([hidden])")
    assert board.load_config()["look"] == "classic"
    page.uncheck("#classic")
    page.click("#save")
    page.wait_for_function("document.getElementById('status').textContent === ''")
    assert "look" not in board.load_config()


def fake_buses(ids, key):
    now = int(time.time())
    return {"302287": [{"route": "B24", "to": "Greenpoint Manhattan Av", "at": now + 60 * m, "min": m, "away": ""}
                       for m in (1, 4, 9, 17)],
            "302300": [{"route": "Q59", "to": "Rego Park", "at": now + 60 * m, "min": m, "away": ""} for m in (6, 20)]}


@pytest.mark.parametrize("look", ["", "&classic"])
def test_board_shows_buses_you_can_catch(open_page, monkeypatch, look):
    monkeypatch.setattr(extras, "fetch_buses", fake_buses)
    board.save_config({"home": HOME, "stations": STATIONS[:3], "buses": {"key": "k", "stops": [
        {"id": "302287", "name": "Metropolitan Av / Lorimer St", "direction": "E", "routes": ["B24"], "walk_min": 5},
        {"id": "302300", "name": "Grand St / Union Av", "direction": "W", "routes": ["Q59"]}]}})
    page = open_page("/?lite" + look)
    page.wait_for_selector(".station.buses .row")
    assert page.evaluate("document.documentElement.scrollHeight <= innerHeight + 2")
    stops = page.locator(".station.buses .dir")
    assert "eastbound" in stops.nth(0).locator(".dir-label").inner_text().lower()
    # 5-minute walk: the 1-minute bus is out of reach, the 4-minute one is worth a run.
    assert [int(x[:-3] if x.upper().endswith("MIN") else x) for x in stops.nth(0).locator(".eta").all_inner_texts()] in ([4, 9, 17], [3, 8, 16])
    assert "miss" in stops.nth(0).locator(".row").first.get_attribute("class")
    # No walk time saved for this stop: everything coming is listed.
    assert stops.nth(1).locator(".row").count() == 2
    assert stops.nth(1).locator(".bus-pill").first.inner_text() == "Q59"
    assert page.locator(".station:not(.buses)").first.locator(".dir").first.locator(".row").count() >= 1


def test_board_fills_the_screen_when_there_is_room(open_page, monkeypatch):
    # Three stations and buses (as on the sign at home) leave room: the lettering grows
    # until the panels nearly reach the alerts line, and everything still fits.
    monkeypatch.setattr(extras, "fetch_buses", fake_buses)
    board.save_config({"home": HOME, "stations": STATIONS[:3], "headline": "L", "headline_dir": "N", "buses": {"key": "k", "stops": [
        {"id": "302287", "name": "Metropolitan Av / Lorimer St", "direction": "E", "routes": ["B24"], "walk_min": 5}]}})
    w, h = 1024, 600
    page = open_page("/?lite", viewport={"width": w, "height": h})
    page.wait_for_selector(".station.buses .row")
    page.wait_for_timeout(200)
    assert page.evaluate("document.documentElement.scrollHeight <= innerHeight + 2")
    fit = float(page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--fit')"))
    gap = page.evaluate("spare()")
    assert fit > 1 and (gap < h * 0.06 or fit == 1.35)


# ---- clock mode ----------------------------------------------------------------

def test_clock_mode_shows_both_cities_and_no_trains(open_page):
    configure(screen="clock")
    page = open_page("/?lite")
    page.wait_for_selector("body.clock-on .city.sf .time")
    assert page.locator(".city h2").all_inner_texts() == ["San Francisco", "New York City"]
    assert "Sun" not in page.locator(".city.sf .foot").inner_text()
    assert "44° Clear" in page.locator(".city.sf .foot").inner_text()
    assert page.locator("#stations").is_hidden()
    ny, sf = (page.evaluate(f"""new Intl.DateTimeFormat("en-US", {{timeZone: "{z}", hour: "numeric"}}).format()""")
              for z in ("America/New_York", "America/Los_Angeles"))
    assert page.locator(".city.ny .time").inner_text().startswith(ny.split()[0] + ":")
    assert page.locator(".city.sf .time").inner_text().startswith(sf.split()[0] + ":")


def test_clock_fits_at_its_widest(open_page):
    """10:00 PM, the widest time, stays inside its half on the sizes a sign might be."""
    configure(screen="clock")
    page = open_page("/?lite")
    page.wait_for_selector("body.clock-on .city")
    for w, h in ((1024, 600), (800, 480), (1920, 1080), (390, 844)):
        page.set_viewport_size({"width": w, "height": h})
        assert page.evaluate("""async () => { await document.fonts.ready;
          Cities(document.getElementById("cities"), Date.parse("2026-12-31T22:00-05:00"), {ny: {temp: -10, text: "Partly cloudy"}});
          return [...document.querySelectorAll(".city")].every(c => { const box = c.getBoundingClientRect();
            return [...c.querySelectorAll(".time, .top, .foot")].every(e => { const b = e.getBoundingClientRect();
              return b.right <= box.right && b.bottom <= box.bottom && e.scrollWidth <= e.clientWidth + 1; }) &&
                c.querySelector("small").getBoundingClientRect().right <= box.right - 2; }); }"""), (w, h)


def test_alternate_mode_switches_every_15_seconds(open_page):
    configure(screen="alternate")
    page = open_page("/?lite")
    page.wait_for_selector("#stations .row", state="attached")
    shown = page.evaluate("""() => { const real = Date.now, base = Math.floor((real() + 60000) / 30000) * 30000, seen = [];
      for (const s of [1, 14, 16, 29, 31]) { Date.now = () => base + s * 1000 - skew * 1000; tickScreen();
        seen.push(document.body.classList.contains("clock-on")); }
      Date.now = real; return seen; }""")
    assert shown == [False, False, True, True, False]


def test_every_kind_of_weather_draws(open_page):
    configure(screen="clock")
    page = open_page("/?lite")
    page.wait_for_selector("body.clock-on .city")
    looks = page.evaluate("""["Clear", "Partly cloudy", "Cloudy", "Fog", "Drizzle", "Rain", "Showers", "Snow", "Storms"].map(text => {
      Cities(document.getElementById("cities"), Date.parse("2026-12-31T12:50-05:00"), {ny: {temp: 40, text}, sf: {temp: 50, text}});
      return document.querySelector(".city.ny svg").innerHTML; })""")
    assert len(set(looks)) == 9 and not any("NaN" in x or "undefined" in x for x in looks)


def test_setup_page_switches_the_screen(open_page):
    configure()
    page = open_page("/setup", phone=True)
    page.wait_for_selector("#stations label.station")
    assert page.is_checked("input[name=screen][value=transit]")
    page.check("input[name=screen][value=alternate]")
    page.click("#save")
    page.wait_for_selector("#done:not([hidden])")
    assert board.load_config()["screen"] == "alternate"
    page.reload()
    page.wait_for_function("document.querySelector('input[name=screen][value=alternate]').checked")
    assert no_sideways_scroll(page)


def test_sky_changes_gradually(open_page):
    """Through a San Francisco evening no colour jumps from one minute to the next, clear or cloudy."""
    configure(screen="clock")
    page = open_page("/?lite")
    page.wait_for_selector("body.clock-on .city")
    for text in ("Clear", "Cloudy"):
        worst = page.evaluate("""text => { let last, worst = 0;
          for (let m = 0; m < 180; m++) {
            Cities(document.getElementById("cities"), Date.parse("2026-12-31T16:00-08:00") + m * 60000, {sf: {temp: 50, text}});
            const sky = [...document.querySelectorAll(".city.sf svg > :nth-child(-n+5)")].flatMap(e =>
              [1, 3, 5].map(i => parseInt(e.getAttribute("fill").slice(i, i + 2), 16)));
            if (last) sky.forEach((v, i) => worst = Math.max(worst, Math.abs(v - last[i])));
            last = sky; }
          return worst; }""", text)
        assert 0 < worst <= 8, text
