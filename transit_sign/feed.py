"""Reads the MTA's public GTFS-realtime subway feeds (no API key needed).

The feeds are protocol buffers. Only a handful of fields are needed, so this is a
small wire-format reader rather than a dependency on protobuf and gtfs-realtime.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Iterator

import httpx

FEED_URL = "https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2F{}"
FEED_TTL_S = 15  # the MTA refreshes its feeds about every 30 s
STALE_AFTER_S = 180  # past this, old times are worse than none: report the feed as down
USER_AGENT = "transit-sign/1.0"

# Which feed carries which route.
ROUTE_FEEDS = {
    **{r: "gtfs" for r in ("1", "2", "3", "4", "5", "6", "6X", "7", "7X", "GS")},
    **{r: "gtfs-ace" for r in ("A", "C", "E", "H", "FS")},
    **{r: "gtfs-bdfm" for r in ("B", "D", "F", "FX", "M")},
    "G": "gtfs-g", "J": "gtfs-jz", "Z": "gtfs-jz", "L": "gtfs-l",
    **{r: "gtfs-nqrw" for r in ("N", "Q", "R", "W")},
    "SI": "gtfs-si", "SIR": "gtfs-si",
}


def _varint(b: bytes, i: int) -> tuple[int, int]:
    r = s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << s
        s += 7
        if c < 0x80:
            return r, i


def _fields(b: bytes) -> Iterator[tuple[int, object]]:
    i = 0
    while i < len(b):
        key, i = _varint(b, i)
        num, wire = key >> 3, key & 7
        if wire == 0:
            v, i = _varint(b, i)
        elif wire == 2:
            n, i = _varint(b, i)
            v, i = b[i:i + n], i + n
        elif wire == 1:
            v, i = b[i:i + 8], i + 8
        elif wire == 5:
            v, i = b[i:i + 4], i + 4
        else:
            raise ValueError(f"unsupported wire type {wire}")
        yield num, v


@dataclass
class Trip:
    trip_id: str
    route: str
    stops: list[tuple[str, int]]  # (stop_id, unix time) in travel order


def parse_feed(data: bytes) -> tuple[int, list[Trip]]:
    """FeedMessage -> (header timestamp, trip updates)."""
    stamp, trips = 0, []
    for num, v in _fields(data):
        if num == 1:  # header
            for n2, v2 in _fields(v):
                if n2 == 3:
                    stamp = v2
        elif num == 2:  # entity
            for n2, v2 in _fields(v):
                if n2 != 3:  # trip_update
                    continue
                trip_id = route = ""
                stops: list[tuple[str, int]] = []
                for n3, v3 in _fields(v2):
                    if n3 == 1:  # TripDescriptor
                        for n4, v4 in _fields(v3):
                            if n4 == 1:
                                trip_id = v4.decode()
                            elif n4 == 5:
                                route = v4.decode()
                    elif n3 == 2:  # StopTimeUpdate
                        sid, arr, dep = "", 0, 0
                        for n4, v4 in _fields(v3):
                            if n4 == 4:
                                sid = v4.decode()
                            elif n4 in (2, 3):  # arrival / departure StopTimeEvent
                                t = next((x for n5, x in _fields(v4) if n5 == 2), 0)
                                if n4 == 2:
                                    arr = t
                                else:
                                    dep = t
                        if sid and (arr or dep):
                            stops.append((sid, arr or dep))
                if route and stops:
                    trips.append(Trip(trip_id, route, stops))
    return stamp, trips


_cache: dict[str, tuple[float, int, list[Trip]]] = {}
_lock = threading.Lock()


def fetch(feed: str) -> tuple[int, list[Trip]]:
    """One feed, cached for FEED_TTL_S. Rides out a short blip with the last good copy,
    but not for longer than STALE_AFTER_S, so an offline sign doesn't show old times."""
    with _lock:
        hit = _cache.get(feed)
    if hit and time.time() - hit[0] < FEED_TTL_S:
        return hit[1], hit[2]
    try:
        r = httpx.get(FEED_URL.format(feed), timeout=10, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        stamp, trips = parse_feed(r.content)
    except Exception:
        if hit and time.time() - hit[0] < STALE_AFTER_S:
            return hit[1], hit[2]
        raise
    with _lock:
        _cache[feed] = (time.time(), stamp, trips)
    return stamp, trips
