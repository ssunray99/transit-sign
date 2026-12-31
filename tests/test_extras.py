from transit_sign import board, extras
from transit_sign.feed import parse_feed

NOW = 1_800_000_000
STATIONS = [board.expand_station({"stop_id": s}) for s in ("L08", "M16")]  # Bedford Av L, Marcy Av J/M/Z


def _alert(kind, routes, text, stops=(), start=NOW - 60, end=None):
    ents = [{"route_id": r} for r in routes] + [{"stop_id": s} for s in stops]
    period = {"start": start, **({"end": end} if end else {})}
    return {"alert": {"active_period": [period], "informed_entity": ents,
                      "header_text": {"translation": [{"text": text, "language": "en"}]},
                      "transit_realtime.mercury_alert": {"alert_type": kind}}}


def test_alerts_filtered_to_your_lines_and_stations_and_ranked():
    feed = {"entity": [
        _alert("Planned - Suspended", ["M"], "[M] is suspended - Take the [J]"),
        _alert("Delays", ["L"], "[L] trains are delayed"),
        _alert("Delays", ["A"], "[A] trains are delayed"),                           # not your line
        _alert("Planned - Stops Skipped", ["J"], "[J] skips Gates Av", stops=["J27S"]),  # not your station
        _alert("Planned - Stops Skipped", ["J"], "[J] skips Marcy Av", stops=["M16N"]),  # your station
        _alert("Delays", ["L"], "Old [L] delay", start=NOW - 7200, end=NOW - 3600),  # over
        _alert("Planned - Reroute", ["L"], "Later [L] work", start=NOW + 3600),      # not yet
    ]}
    got = extras.relevant_alerts(feed, STATIONS, NOW)
    assert [a["text"] for a in got] == [
        "[L] trains are delayed",            # unplanned first
        "[M] is suspended - Take the [J]",
        "[J] skips Marcy Av",
    ]
    assert got[0]["stations"] == [0] and got[1]["stations"] == [1]


def test_station_badge_names_the_line():
    feed = {"entity": [_alert("Planned - Suspended", ["M"], "[M] is suspended")]}
    cfg = {"home": {"label": "T", "lat": 40.714, "lon": -73.95},
           "stations": [{"stop_id": "L08"}, {"stop_id": "M16"}]}
    b = board.board(now=NOW, cfg=cfg, fetch=lambda f: parse_feed(b""),
                    fetch_alerts=lambda: feed, fetch_weather=lambda la, lo: _weather())
    assert b["stations"][0]["alert"] is None
    assert b["stations"][1]["alert"] == {"routes": ["M"], "label": "Suspended"}
    assert b["alerts"][0]["text"] == "[M] is suspended"
    assert b["weather"]["temp"] == 44


def test_alerts_and_weather_failing_does_not_break_the_board():
    cfg = {"home": {"label": "T", "lat": 40.714, "lon": -73.95}, "stations": [{"stop_id": "L08"}]}
    b = board.board(now=NOW, cfg=cfg, fetch=lambda f: parse_feed(b""))  # extras offline (conftest)
    assert b["alerts"] == [] and b["weather"] is None and b["errors"] == []


def _weather(code=0, temp=44.2, feels=37.0, hourly=None):
    hourly = hourly or {"time": ["2026-11-28T21:00", "2026-11-28T22:00"], "precipitation_probability": [0, 0],
                        "weather_code": [0, 0]}
    return {"current": {"time": "2026-11-28T21:30", "temperature_2m": temp, "apparent_temperature": feels,
                        "weather_code": code}, "hourly": hourly}


def test_weather_summary():
    assert extras.summarize_weather(_weather()) == {"temp": 44, "feels": 37, "text": "Clear", "outlook": None}
    rainy_later = _weather(code=3, feels=43, hourly={
        "time": ["2026-11-28T21:00", "2026-11-28T22:00", "2026-11-28T23:00", "2026-11-29T00:00"],
        "precipitation_probability": [90, 20, 70, 80], "weather_code": [61, 3, 61, 71]})
    s = extras.summarize_weather(rainy_later)
    assert s == {"temp": 44, "text": "Cloudy", "outlook": "Rain likely by 11 PM"}  # current hour skipped
    snowing = _weather(code=73, hourly={"time": ["2026-11-28T22:00"], "precipitation_probability": [90],
                                        "weather_code": [73]})
    assert extras.summarize_weather(snowing)["text"] == "Snow"
    assert extras.summarize_weather(snowing)["outlook"] is None


def test_alert_details_period_and_reason():
    a = _alert("Planned - Suspended", ["M"], "[M] is suspended - Take the [J] and free shuttle buses instead")
    a["alert"]["description_text"] = {"translation": [{"language": "en", "text": (
        "[shuttle bus icon] Free M90 shuttle buses make stops between Middle Village and Myrtle Av\n\n"
        "Transfer at Myrtle-Wyckoff Avs [accessibility icon] .\n"
        "Note: The app is wrong about this.\n\n"
        "What's happening?\nStructural maintenance\n\n"
        "[accessibility icon] This service change affects one or more ADA accessible stations.")}]}
    a["alert"]["transit_realtime.mercury_alert"]["human_readable_active_period"] = {
        "translation": [{"language": "en", "text": "Nov 28 - 29, Sat 3:45 AM to Sun 10:00 PM"}]}
    got = extras.relevant_alerts({"entity": [a]}, STATIONS, NOW)[0]
    assert got["details"] == ("Free M90 shuttle buses make stops between Middle Village and Myrtle Av. "
                              "Transfer at Myrtle-Wyckoff Avs.")
    assert got["reason"] == "Structural maintenance"
    assert got["period"] == "Nov 28 - 29, Sat 3:45 AM to Sun 10:00 PM"
    assert got["badge"] == "Suspended"


def test_long_details_are_cut_at_a_sentence():
    long = "First sentence is here. " + "word " * 100
    assert extras._shorten(long.strip(), 40) == "First sentence is here."
    # A sentence end too early in the text: cut at a word instead.
    assert extras._shorten(long.strip(), 60).endswith("word…")


def test_board_lists_your_lines_for_good_service():
    cfg = {"home": {"label": "T", "lat": 40.714, "lon": -73.95},
           "stations": [{"stop_id": "L08"}, {"stop_id": "M16"}]}
    b = board.board(now=NOW, cfg=cfg, fetch=lambda f: parse_feed(b""), fetch_alerts=lambda: {"entity": []})
    assert b["alerts"] == [] and b["lines"] == ["J", "L", "M", "Z"]


def test_headline_line_auto_choice_and_off():
    sts = [board.expand_station({"stop_id": s}) for s in ("L08", "G29", "L10", "M16")]
    assert board.headline_route({}, sts) == "L"          # serves the most of your stations
    assert board.headline_route({"headline": "G"}, sts) == "G"
    assert board.headline_route({"headline": ""}, sts) is None
    assert board.headline_route({"headline": "Q"}, sts) is None  # not one of your lines


def test_citibike_nearest_working_docks():
    info = {"data": {"stations": [
        {"station_id": "a", "name": "Near", "lat": 40.7141, "lon": -73.9571},
        {"station_id": "b", "name": "Broken", "lat": 40.7140, "lon": -73.9570},
        {"station_id": "c", "name": "Next", "lat": 40.7150, "lon": -73.9580},
        {"station_id": "d", "name": "Far away", "lat": 40.80, "lon": -73.90},
    ]}}
    status = {"data": {"stations": [
        {"station_id": "a", "num_bikes_available": 12, "num_ebikes_available": 5, "num_docks_available": 3,
         "is_installed": 1, "is_renting": 1, "is_returning": 1},
        {"station_id": "b", "num_bikes_available": 9, "num_ebikes_available": 0, "num_docks_available": 9,
         "is_installed": 1, "is_renting": 0, "is_returning": 1},
        {"station_id": "c", "num_bikes_available": 0, "num_ebikes_available": 0, "num_docks_available": 20,
         "is_installed": 1, "is_renting": 1, "is_returning": 0},
        {"station_id": "d", "num_bikes_available": 5, "num_ebikes_available": 5, "num_docks_available": 5,
         "is_installed": 1, "is_renting": 1, "is_returning": 1},
    ]}}
    near = extras.citibike_near(info, status, walk=lambda la, lo: board.walk_minutes(40.7140, -73.9570, la, lo))
    assert [d["name"] for d in near] == ["Near", "Next"]  # broken and far-away docks left out
    assert near[0] | {"walk_min": 0} == {"name": "Near", "walk_min": 0, "bikes": 7, "ebikes": 5, "docks": 3}
    assert near[1]["docks"] == 0  # not accepting returns


def test_board_has_headline_and_citibike_and_survives_citibike_failure():
    cfg = {"home": {"label": "T", "lat": 40.7140, "lon": -73.9570}, "stations": [{"stop_id": "L08"}]}
    b = board.board(now=NOW, cfg=cfg, fetch=lambda f: parse_feed(b""))  # Citi Bike offline (conftest)
    assert b["headline"] == "L" and b["citibike"] == [] and b["errors"] == []
    assert b["stations"][0]["routes"] == ["L"]


# ---- buses (MTA Bus Time) ----

def _visit(line, dest, expected=None, aimed=None, away=""):
    call = {"ArrivalProximityText": away}
    if expected:
        call["ExpectedArrivalTime"] = expected
    if aimed:
        call["AimedArrivalTime"] = aimed
    return {"MonitoredVehicleJourney": {"PublishedLineName": [line], "DestinationName": [dest], "MonitoredCall": call}}


def test_bus_arrivals_parse_live_then_timetable_times():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 21, 17, 0, tzinfo=timezone.utc).timestamp()
    body = {"Siri": {"ServiceDelivery": {"StopMonitoringDelivery": [{"MonitoredStopVisit": [
        _visit("B62", "QUEENS PLAZA", expected="2026-12-21T12:09:30-05:00", away="3 stops away"),
        _visit("Q59", "RIDGEWOOD", expected="2026-12-21T12:00:40-05:00", away="approaching"),
        _visit("B62", "DOWNTOWN", aimed="2026-12-21T12:20:00-05:00"),            # timetable only
        _visit("B62", "LONG GONE", expected="2026-12-21T11:50:00-05:00"),        # already left
        _visit("B62", "TOMORROW", expected="2026-12-22T12:00:00-05:00"),         # too far ahead
    ]}]}}}
    got = extras.parse_bus_visits(body, now)
    assert [(b["route"], b["to"], b["min"], b["away"]) for b in got] == [
        ("Q59", "RIDGEWOOD", 0, "approaching"), ("B62", "QUEENS PLAZA", 9, "3 stops away"), ("B62", "DOWNTOWN", 20, "")]


def test_bus_errors_never_show_the_key(monkeypatch):
    import httpx
    key = "very-secret-key"

    def boom(url, params=None, **_k):
        raise httpx.ConnectError(f"failed {url}?key={params['key']}")
    monkeypatch.setattr(extras.httpx, "get", boom)
    try:
        extras.bus_stops_near(40.7, -73.9, key, lambda la, lo: 3)
        raise AssertionError("should fail")
    except ValueError as e:
        assert key not in str(e)
    got = extras.bus_arrivals(["999001"], key, now=0)
    assert "error" in got["999001"] and key not in got["999001"]["error"]


def test_bus_stops_near_lists_close_stops_with_routes(monkeypatch):
    class R:
        def raise_for_status(self): pass
        def json(self):
            return {"code": 200, "data": {"stops": [
                {"code": "302287", "id": "MTA_302287", "name": "BEDFORD AV/N 7 ST", "direction": "S", "lat": 1, "lon": 1,
                 "routes": [{"shortName": "B62"}, {"shortName": "B32"}]},
                {"code": "300000", "id": "MTA_300000", "name": "FAR AWAY", "direction": "N", "lat": 2, "lon": 2,
                 "routes": [{"shortName": "B24"}]}]}}
    monkeypatch.setattr(extras.httpx, "get", lambda *a, **k: R())
    got = extras.bus_stops_near(0, 0, "k", lambda la, lo: 4 if la == 1 else 20)
    assert got == [{"id": "302287", "name": "Bedford Av / N 7 St", "direction": "S", "walk_min": 4, "routes": ["B32", "B62"]}]

    class Bad(R):
        def json(self):
            return {"code": 401, "data": None}
    monkeypatch.setattr(extras.httpx, "get", lambda *a, **k: Bad())
    try:
        extras.bus_stops_near(0, 0, "k", lambda la, lo: 4)
        raise AssertionError("should fail")
    except ValueError as e:
        assert "key" in str(e)


def test_san_francisco_weather_only_loads_for_the_clock():
    asked = []

    def fetch_weather(lat, lon):
        asked.append(round(lon))
        return _weather()
    cfg = {"home": {"label": "x", "lat": 40.7, "lon": -73.9}, "stations": [{"stop_id": "L08"}]}
    b = board.board(cfg=cfg, fetch=lambda _f: (0, []), fetch_weather=fetch_weather)
    assert b["screen"] == "transit" and asked == [-74] and b["city_weather"]["sf"] is None
    asked.clear()
    b = board.board(cfg={**cfg, "screen": "clock"}, fetch=lambda _f: (0, []), fetch_weather=fetch_weather)
    assert b["screen"] == "clock" and sorted(asked) == [-122, -74]
    assert b["city_weather"]["sf"]["temp"] == b["city_weather"]["ny"]["temp"] == 44
