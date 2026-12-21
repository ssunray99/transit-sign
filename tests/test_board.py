import json
import time

import pytest
from pathlib import Path

from transit_sign import board as transit
from transit_sign.feed import parse_feed


def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _ld(num: int, payload: bytes) -> bytes:
    return _varint(num << 3 | 2) + _varint(len(payload)) + payload


def _vi(num: int, value: int) -> bytes:
    return _varint(num << 3) + _varint(value)


def _trip(trip_id: str, route: str, stops: list[tuple[str, int]]) -> bytes:
    desc = _ld(1, trip_id.encode()) + _ld(5, route.encode())
    stus = b"".join(_ld(2, _ld(2, _vi(2, t)) + _ld(4, sid.encode())) for sid, t in stops)
    return _ld(2, _ld(1, trip_id.encode()) + _ld(3, _ld(1, desc) + stus))


def _feed(*trips: bytes) -> bytes:
    return _ld(1, _ld(1, b"2.0") + _vi(3, 1_000)) + b"".join(trips)


NOW = 1_000_000

# A home at Lorimer St station (about 10 min from Bedford Av), with a Marcy Av platform that's judged by where trains go next.
CFG = {
    "home": {"label": "Test", "lat": 40.714063, "lon": -73.950275},
    "stations": [
        {"name": "Bedford Av", "stop_id": "L08", "routes": ["L"], "lat": 40.7172, "lon": -73.9567,
         "directions": {"N": "Manhattan", "S": "Canarsie"}},
        {"name": "Metropolitan Av", "stop_id": "G29", "routes": ["G"], "lat": 40.7126, "lon": -73.9514,
         "directions": {"N": "Queens", "S": "Church Av"}},
        {"name": "Marcy Av", "stop_id": "M16", "routes": ["J", "M", "Z"], "lat": 40.7083, "lon": -73.9578,
         "directions": {"S": "Manhattan", "N": "Queens"},
         "direction_by_next_stops": {"S": ["M18", "M19", "M20", "M21", "M22", "M23"]}},
    ],
}


def test_parse_feed_reads_trips_and_header():
    stamp, trips = parse_feed(_feed(_trip("A", "L", [("L08N", NOW + 60), ("L01N", NOW + 900)])))
    assert stamp == 1_000
    assert trips[0].route == "L" and trips[0].stops == [("L08N", NOW + 60), ("L01N", NOW + 900)]


def test_board_groups_by_direction_and_flags_catchable():
    feeds = {
        "gtfs-l": _feed(
            _trip("L1", "L", [("L08N", NOW + 120), ("L01N", NOW + 900)]),   # 2 min: can't walk there in time
            _trip("L2", "L", [("L08N", NOW + 900), ("L01N", NOW + 1800)]),  # 15 min: catchable
            _trip("L3", "L", [("L08S", NOW + 300), ("L29S", NOW + 2000)]),
        ),
        "gtfs-g": _feed(),
        "gtfs-bdfm": _feed(),
        # Marcy Av: a J with Manhattan stops ahead is Manhattan-bound; one heading to Jamaica isn't.
        "gtfs-jz": _feed(
            _trip("J1", "J", [("M16S", NOW + 600), ("M18S", NOW + 900), ("M23S", NOW + 1500)]),
            _trip("J2", "J", [("M16N", NOW + 700), ("G05N", NOW + 2500)]),
        ),
    }
    b = transit.board(now=NOW, cfg=CFG, fetch=lambda f: parse_feed(feeds[f]))
    bedford = next(s for s in b["stations"] if s["name"] == "Bedford Av")
    north = next(d for d in bedford["directions"] if d["dir"] == "N")["trains"]
    assert [(t["to"], t["min"], t["catchable"]) for t in north] == [("8 Av", 2, False), ("8 Av", 15, True)]
    marcy = {d["label"]: d["trains"] for d in next(s for s in b["stations"] if s["name"] == "Marcy Av")["directions"]}
    assert [t["to"] for t in marcy["Manhattan"]] == ["Broad St"]
    assert [t["to"] for t in marcy["Queens"]] == ["Jamaica Ctr"]
    assert b["errors"] == []


def test_one_dead_feed_does_not_blank_the_board():
    def fetch(f):
        if f == "gtfs-g":
            raise TimeoutError
        return parse_feed(_feed())
    b = transit.board(now=NOW, cfg=CFG, fetch=fetch)
    assert b["errors"] == ["gtfs-g: TimeoutError"] and len(b["stations"]) == 3


def test_example_config_is_valid():
    cfg = json.loads((Path(__file__).resolve().parent.parent / "config.example.json").read_text())
    b = transit.board(now=NOW, cfg=cfg, fetch=lambda f: parse_feed(_feed()))
    assert len(b["stations"]) == 3 and b["errors"] == []


def test_stop_id_alone_is_enough():
    """Names, lines and directions come from the MTA station list. Vague MTA direction
    names ("Outbound") are replaced by where the trains are actually going."""
    cfg = {"home": {"label": "Test", "lat": 40.714063, "lon": -73.950275},
           "stations": [{"stop_id": "L08"}, {"stop_id": "M16"}]}
    feeds = {
        "gtfs-l": _feed(_trip("L3", "L", [("L08S", NOW + 600), ("L29S", NOW + 2000)])),
        "gtfs-bdfm": _feed(),
        "gtfs-jz": _feed(
            # An M heading to Middle Village from Manhattan and a J heading into Manhattan.
            _trip("M1", "M", [("M16N", NOW + 600), ("M11N", NOW + 900), ("M01N", NOW + 1500)]),
            _trip("J1", "J", [("M16S", NOW + 700), ("M18S", NOW + 900), ("M23S", NOW + 1500)]),
        ),
    }
    b = transit.board(now=NOW, cfg=cfg, fetch=lambda f: parse_feed(feeds[f]))
    bedford, marcy = b["stations"]
    assert bedford["name"] == "Bedford Av"
    assert [d["label"] for d in bedford["directions"]] == ["Manhattan", "Canarsie"]
    by_label = {d["label"]: [t["route"] for t in d["trains"]] for d in marcy["directions"]}
    assert by_label["Manhattan"] == ["J"]
    assert by_label["Middle Village"] == ["M"]


def test_last_stop_direction_is_hidden_and_terminating_trains_skipped():
    db = transit.station_db()
    terminal = next(s for s in db.values() if s["s"].lower() == "last stop")
    full = transit.expand_station({"stop_id": terminal["id"]})
    assert list(full["directions"]) == ["N"]


def test_no_config_means_setup_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGN_CONFIG", str(tmp_path / "config.json"))
    assert transit.board() == {"configured": False}


def test_nearby_finds_closest_first():
    near = transit.nearby(40.714063, -73.950275)  # Lorimer St station
    assert near[0]["stop_id"] == "L10"
    assert {"G29", "L08"} <= {s["stop_id"] for s in near[:4]}


def test_old_times_are_not_shown_for_long_when_offline(monkeypatch):
    from transit_sign import feed

    def down(*a, **k):
        raise OSError("offline")
    monkeypatch.setattr(feed.httpx, "get", down)
    monkeypatch.setattr(feed, "_cache", {"gtfs-l": (time.time() - 60, 1, ["trip"])})
    assert feed.fetch("gtfs-l") == (1, ["trip"])            # a short blip: keep the last times
    monkeypatch.setattr(feed, "_cache", {"gtfs-l": (time.time() - 600, 1, ["trip"])})
    with pytest.raises(OSError):
        feed.fetch("gtfs-l")                                 # ten minutes old: report the feed as down


def test_board_is_offline_when_every_feed_fails():
    cfg = {"home": {"label": "T", "lat": 40.714, "lon": -73.95}, "stations": [{"stop_id": "L08"}, {"stop_id": "G29"}]}

    def down(f):
        raise OSError("offline")
    b = transit.board(now=NOW, cfg=cfg, fetch=down)
    assert b["offline"] is True and len(b["errors"]) == 2
    assert transit.board(now=NOW, cfg=cfg, fetch=lambda f: parse_feed(_feed()))["offline"] is False
