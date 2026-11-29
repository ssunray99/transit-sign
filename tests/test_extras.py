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
