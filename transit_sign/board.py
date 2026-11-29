"""Builds the sign's arrival board from your config file and the live feeds."""
from __future__ import annotations

import json
import logging
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from . import feed

log = logging.getLogger("transit_sign")
ROOT = Path(__file__).resolve().parent.parent
HORIZON_MIN = 60          # ignore trains further out than this
WALK_M_PER_MIN = 80.0     # about 3 mph
STREET_GRID_FACTOR = 1.25 # straight line -> walking distance on the street grid

# Official MTA bullet colours: route -> (background, text)
ROUTE_COLORS = {
    **{r: ("#EE352E", "#fff") for r in ("1", "2", "3")},
    **{r: ("#00933C", "#fff") for r in ("4", "5", "6", "6X")},
    **{r: ("#B933AD", "#fff") for r in ("7", "7X")},
    **{r: ("#0039A6", "#fff") for r in ("A", "C", "E")},
    **{r: ("#FF6319", "#fff") for r in ("B", "D", "F", "FX", "M")},
    **{r: ("#FCCC0A", "#000") for r in ("N", "Q", "R", "W")},
    "G": ("#6CBE45", "#000"), "L": ("#A7A9AC", "#000"),  # dark text reads better through the LED dots
    "J": ("#996633", "#fff"), "Z": ("#996633", "#fff"),
    **{r: ("#808183", "#fff") for r in ("GS", "FS", "H")},
    "SI": ("#0039A6", "#fff"), "SIR": ("#0039A6", "#fff"),
}

# Where a trip ends -> the name shown on the sign. Add your own in the config's
# "terminals"; an unknown terminal falls back to the direction name.
TERMINALS = {
    "101": "Van Cortlandt Pk", "142": "South Ferry", "201": "Wakefield", "247": "Flatbush Av",
    "257": "New Lots Av", "301": "Harlem-148 St", "250": "Utica Av", "401": "Woodlawn",
    "420": "Bowling Green", "501": "Dyre Av", "601": "Pelham Bay Pk", "640": "Brooklyn Br",
    "701": "Flushing", "726": "Hudson Yards", "901": "Grand Central", "902": "Times Sq",
    "L01": "8 Av", "L03": "Union Sq", "L17": "Myrtle-Wyckoff", "L29": "Canarsie",
    "G22": "Court Sq", "F27": "Church Av", "A42": "Hoyt-Schermerhorn", "G33": "Bedford-Nostrand",
    "G05": "Jamaica Ctr", "J12": "121 St", "M23": "Broad St", "M22": "Chambers St",
    "M18": "Delancey-Essex", "M11": "Myrtle-Wyckoff", "M01": "Middle Village",
    "G08": "Forest Hills", "G21": "Queens Plaza", "D43": "Coney Island", "R01": "Astoria",
    "Q05": "96 St", "R45": "Bay Ridge", "R27": "Whitehall St",
}


def config_path() -> Path:
    p = os.environ.get("SIGN_CONFIG")
    if p:
        return Path(p)
    own = ROOT / "config.json"
    return own if own.exists() else ROOT / "config.example.json"


def load_config() -> dict:
    path = config_path()
    cfg = json.loads(path.read_text())
    if path.name == "config.example.json":
        log.warning("Using config.example.json; copy it to config.json and add your stations.")
    return cfg


def walk_minutes(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    metres = 2 * 6_371_000 * math.asin(math.sqrt(a))
    return metres * STREET_GRID_FACTOR / WALK_M_PER_MIN


def _direction(st: dict, stop_id: str, later: list[str]) -> str:
    """N/S from the platform's stop ID, unless the station says to judge by where the
    train goes next (useful where the MTA's N/S doesn't match the way you think of it)."""
    for d, via in st.get("direction_by_next_stops", {}).items():
        if {s[:3] for s in later} & set(via):
            return d
    if st.get("direction_by_next_stops"):
        others = [d for d in st["directions"] if d not in st["direction_by_next_stops"]]
        if others:
            return others[0]
    return stop_id[-1]


def board(now: Optional[float] = None, per_direction: int = 3, cfg: Optional[dict] = None,
          fetch=None) -> dict:
    cfg = cfg or load_config()
    fetch = fetch or feed.fetch
    home = cfg["home"]
    terminals = {**TERMINALS, **cfg.get("terminals", {})}
    stations = cfg["stations"]

    feeds = sorted({feed.ROUTE_FEEDS[r] for st in stations for r in st["routes"] if r in feed.ROUTE_FEEDS})
    results, errors = {}, []
    if feeds:
        with ThreadPoolExecutor(len(feeds)) as ex:
            futs = {f: ex.submit(fetch, f) for f in feeds}
            for f, fut in futs.items():
                try:
                    results[f] = fut.result()
                except Exception as e:  # noqa: BLE001 — one dead feed shouldn't blank the sign
                    errors.append(f"{f}: {e.__class__.__name__}")
    now = now or time.time()

    out = []
    for st in stations:
        walk = st.get("walk_min") or max(1, round(walk_minutes(home["lat"], home["lon"], st["lat"], st["lon"])))
        rows: dict[str, list[dict]] = {d: [] for d in st["directions"]}
        seen: set[str] = set()
        for f in sorted({feed.ROUTE_FEEDS.get(r) for r in st["routes"]} - {None}):
            for trip in results.get(f, (0, []))[1]:
                if trip.route not in st["routes"] or trip.trip_id in seen:
                    continue
                for i, (sid, t) in enumerate(trip.stops):
                    if sid[:3] != st["stop_id"]:
                        continue
                    later = [s for s, _ in trip.stops[i + 1:]]
                    d = _direction(st, sid, later)
                    mins = (t - now) / 60
                    if d in rows and -0.25 <= mins <= HORIZON_MIN:
                        last = trip.stops[-1][0][:3]
                        rows[d].append({
                            "route": trip.route,
                            "to": terminals.get(last, st["directions"][d]) if later else st["directions"][d],
                            "at": t,
                            "min": max(0, int(mins)),
                            "catchable": mins >= walk,
                        })
                        seen.add(trip.trip_id)
                    break
        out.append({
            "name": st["name"], "walk_min": walk,
            "directions": [
                {"dir": d, "label": label, "trains": sorted(rows[d], key=lambda r: r["at"])[:per_direction]}
                for d, label in st["directions"].items()
            ],
        })
    stamps = [s for s, _ in results.values() if s]
    return {
        "home": home.get("label", "Departures"),
        "now": int(now),
        "feed_time": min(stamps) if stamps else None,
        "routes": {r: {"bg": bg, "fg": fg} for r, (bg, fg) in ROUTE_COLORS.items()},
        "stations": out,
        "errors": errors,
    }
