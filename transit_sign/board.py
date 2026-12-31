"""Builds the sign's arrival board from your settings and the live feeds."""
from __future__ import annotations

import json
import math
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Optional

from . import extras, feed

ROOT = Path(__file__).resolve().parent.parent
STATIONS_FILE = Path(__file__).resolve().parent / "data" / "stations.json"
SAN_FRANCISCO = (37.775, -122.419)  # for the weather on the two-city clock
HORIZON_MIN = 60           # ignore trains further out than this
WALK_M_PER_MIN = 80.0      # about 3 mph
STREET_GRID_FACTOR = 1.25  # straight line -> walking distance on the street grid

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

# Shorter names for common terminals; every other stop uses the MTA's station name.
SHORT_NAMES = {
    "101": "Van Cortlandt Pk", "201": "Wakefield", "247": "Flatbush Av", "250": "Utica Av",
    "301": "Harlem-148 St", "401": "Woodlawn", "501": "Dyre Av", "601": "Pelham Bay Pk",
    "640": "Brooklyn Bridge", "701": "Flushing", "726": "Hudson Yards",
    "L29": "Canarsie", "F27": "Church Av", "A42": "Hoyt-Schermerhorn", "G33": "Bedford-Nostrand",
    "G05": "Jamaica Ctr", "M01": "Middle Village", "G08": "Forest Hills", "D43": "Coney Island",
    "R01": "Astoria", "R45": "Bay Ridge", "M11": "Myrtle-Wyckoff", "L17": "Myrtle-Wyckoff",
    "M18": "Delancey-Essex", "A02": "Inwood", "A65": "Lefferts Blvd", "H11": "Far Rockaway",
    "D01": "Norwood", "F01": "Jamaica-179 St",
}

# Direction names in the MTA's list that don't tell you much. For these the sign
# shows where the trains are actually going instead.
VAGUE_LABELS = {"", "outbound", "inbound", "northbound", "southbound"}
LAST_STOP = "last stop"

# Brooklyn stops on the Jamaica line, where J, M and Z trains are sorted by whether they
# still have a Manhattan stop ahead, not by the MTA's N/S codes.
JAMAICA_LINE_BROOKLYN = {"M11", "M12", "M13", "M14", "M16"}
JAMAICA_LINE_MANHATTAN = ["M18", "M19", "M20", "M21", "M22", "M23"]


@lru_cache(maxsize=1)
def station_db() -> dict[str, dict]:
    return {s["id"]: s for s in json.loads(STATIONS_FILE.read_text())}


def config_path() -> Path:
    return Path(os.environ.get("SIGN_CONFIG") or ROOT / "config.json")


class SettingsLocked(Exception):
    """Settings come from the host (SIGN_CONFIG_JSON), so they can't be changed from the sign."""


def settings_locked() -> bool:
    return bool(os.environ.get("SIGN_CONFIG_JSON"))


def load_config() -> Optional[dict]:
    # On a host such as Vercel the files are read-only, so settings come from a
    # private environment variable holding the same JSON as config.json.
    env = os.environ.get("SIGN_CONFIG_JSON")
    if env:
        return json.loads(env)
    path = config_path()
    if not path.exists():
        return None
    return json.loads(path.read_text())


def save_config(cfg: dict) -> None:
    if settings_locked():
        raise SettingsLocked()
    path = config_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n")
    tmp.replace(path)  # atomic, so the sign never reads a half-written file


def walk_minutes(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    metres = 2 * 6_371_000 * math.asin(math.sqrt(a))
    return metres * STREET_GRID_FACTOR / WALK_M_PER_MIN


def nearby(lat: float, lon: float, limit: int = 12, max_walk: float = 25) -> list[dict]:
    """Stations near a point, closest first, for the setup page."""
    out = []
    for s in station_db().values():
        w = walk_minutes(lat, lon, s["lat"], s["lon"])
        if w <= max_walk:
            out.append({"stop_id": s["id"], "name": s["name"], "routes": s["routes"],
                        "walk_min": max(1, round(w)), "borough": s["borough"],
                        "n": s["n"], "s": s["s"]})
    return sorted(out, key=lambda s: s["walk_min"])[:limit]


def expand_station(st: dict) -> dict:
    """Fill in a station from the MTA list, so a config entry can be just {"stop_id": "L08"}.
    Anything written in the config wins over the list."""
    base = station_db().get(st["stop_id"], {})
    directions = {}
    for d, key in (("N", "n"), ("S", "s")):
        label = base.get(key, d)
        if label.lower() != LAST_STOP:
            directions[d] = label
    out = {
        "name": base.get("name", st["stop_id"]),
        "routes": base.get("routes", []),
        "lat": base.get("lat"), "lon": base.get("lon"),
        "directions": directions or {"N": "N", "S": "S"},
    }
    if st["stop_id"] in JAMAICA_LINE_BROOKLYN:
        out["direction_by_next_stops"] = {"S": JAMAICA_LINE_MANHATTAN}
    out.update(st)
    return out


def headline_route(cfg: dict, stations: list[dict]) -> Optional[str]:
    """The line for the big "Next train" headline. The config's "headline" wins ("L", or
    "" / false for none); otherwise the line serving the most of your stations."""
    lines = [r for st in stations for r in st["routes"]]
    if "headline" in cfg:
        choice = cfg["headline"]
        return choice if choice in lines else None
    if not lines:
        return None
    counts = Counter(lines)
    return max(dict.fromkeys(lines), key=lambda r: counts[r])  # ties: first one you listed


def _direction(st: dict, stop_id: str, later: list[str]) -> str:
    rules = st.get("direction_by_next_stops") or {}
    for d, via in rules.items():
        if {s[:3] for s in later} & set(via):
            return d
    if rules:
        others = [d for d in st["directions"] if d not in rules]
        if others:
            return others[0]
    return stop_id[-1]


def board(now: Optional[float] = None, per_direction: int = 8, cfg: Optional[dict] = None,
          fetch=None, fetch_alerts=None, fetch_weather=None, fetch_citibike=None, fetch_buses=None) -> dict:
    cfg = cfg or load_config()
    if not cfg:
        return {"configured": False}
    fetch = fetch or feed.fetch
    fetch_alerts = fetch_alerts or extras.fetch_alerts
    fetch_weather = fetch_weather or extras.fetch_weather
    fetch_citibike = fetch_citibike or extras.fetch_citibike
    fetch_buses = fetch_buses or extras.fetch_buses
    bus_cfg = cfg.get("buses") or {}
    bus_stops = bus_cfg.get("stops") or [] if bus_cfg.get("key") else []
    screen = cfg.get("screen") if cfg.get("screen") in ("clock", "alternate") else "transit"
    home = cfg["home"]
    names = {sid: s["name"] for sid, s in station_db().items()}
    terminals = {**names, **SHORT_NAMES, **cfg.get("terminals", {})}
    stations = [expand_station(st) for st in cfg["stations"]]

    feeds = sorted({feed.ROUTE_FEEDS[r] for st in stations for r in st["routes"] if r in feed.ROUTE_FEEDS})
    results, errors = {}, []
    alerts_feed = weather_raw = sf_raw = bikes_raw = buses_raw = None
    with ThreadPoolExecutor(len(feeds) + 5) as ex:
        futs = {f: ex.submit(fetch, f) for f in feeds}
        # Alerts and weather are extras: they load alongside the trains and are simply
        # left off the board if they fail.
        fa = ex.submit(fetch_alerts) if cfg.get("alerts", True) else None
        fw = ex.submit(fetch_weather, home["lat"], home["lon"]) if cfg.get("weather", True) else None
        # San Francisco's weather, only when the two-city clock is in use
        fsf = ex.submit(fetch_weather, *SAN_FRANCISCO) if fw and screen != "transit" else None
        fb = ex.submit(fetch_citibike) if cfg.get("citibike", True) else None
        fbus = ex.submit(fetch_buses, [s["id"] for s in bus_stops], bus_cfg["key"]) if bus_stops else None
        for f, fut in futs.items():
            try:
                results[f] = fut.result()
            except Exception as e:  # noqa: BLE001 — one dead feed shouldn't blank the sign
                errors.append(f"{f}: {e.__class__.__name__}")
        try:
            alerts_feed = fa.result() if fa else None
        except Exception:  # noqa: BLE001
            alerts_feed = None
        try:
            weather_raw = fw.result() if fw else None
        except Exception:  # noqa: BLE001
            weather_raw = None
        try:
            sf_raw = fsf.result() if fsf else None
        except Exception:  # noqa: BLE001
            sf_raw = None
        try:
            bikes_raw = fb.result() if fb else None
        except Exception:  # noqa: BLE001
            bikes_raw = None
        try:
            buses_raw = fbus.result() if fbus else None
        except Exception:  # noqa: BLE001
            buses_raw = {}
    now = now or time.time()
    try:
        citibike = extras.citibike_near(
            *bikes_raw, walk=lambda la, lo: walk_minutes(home["lat"], home["lon"], la, lo)) if bikes_raw else []
    except (KeyError, TypeError, ValueError):
        citibike = []
    alerts = extras.relevant_alerts(alerts_feed, stations, now) if alerts_feed else []
    try:
        weather = extras.summarize_weather(weather_raw) if weather_raw else None
    except (KeyError, TypeError, ValueError):
        weather = None
    try:
        sf_weather = extras.summarize_weather(sf_raw) if sf_raw else None
    except (KeyError, TypeError, ValueError):
        sf_weather = None

    out = []
    for st in stations:
        if st.get("lat") is not None:
            est = max(1, round(walk_minutes(home["lat"], home["lon"], st["lat"], st["lon"])))
        else:
            est = 5
        walk = st.get("walk_min") or est
        rows: dict[str, list[dict]] = {d: [] for d in st["directions"]}
        seen: set[str] = set()
        for f in sorted({feed.ROUTE_FEEDS.get(r) for r in st["routes"]} - {None}):
            for trip in results.get(f, (0, []))[1]:
                if (st["routes"] and trip.route not in st["routes"]) or trip.trip_id in seen:
                    continue
                for i, (sid, t) in enumerate(trip.stops):
                    if sid[:3] != st["stop_id"]:
                        continue
                    later = [s for s, _ in trip.stops[i + 1:]]
                    d = _direction(st, sid, later)
                    mins = (t - now) / 60
                    if d in rows and later and -0.25 <= mins <= HORIZON_MIN:
                        rows[d].append({
                            "route": trip.route,
                            "to": terminals.get(trip.stops[-1][0][:3], st["directions"][d]),
                            "at": t,
                            "min": max(0, int(mins)),
                            "catchable": mins >= walk,
                        })
                        seen.add(trip.trip_id)
                    break
        dirs = []
        for d, label in st["directions"].items():
            trains = sorted(rows[d], key=lambda r: r["at"])
            if label.lower() in VAGUE_LABELS and trains:
                label = Counter(t["to"] for t in trains).most_common(1)[0][0]
            dirs.append({"dir": d, "label": label, "trains": trains[:per_direction]})
        # The most serious alert here, naming its lines: "[M] Suspended" while the J still runs.
        here = next((a for a in alerts if len(out) in a["stations"]), None)
        badge = {"routes": [r for r in here["routes"] if r in st["routes"]], "label": here["badge"]} if here else None
        out.append({"name": st["name"], "walk_min": walk, "routes": st["routes"], "directions": dirs,
                    "alert": badge})
    # Buses at the stops picked on the setup page (never the Bus Time key itself).
    buses = []
    for s in bus_stops:
        got = (buses_raw or {}).get(s["id"])
        buses.append({"id": s["id"], "name": s.get("name") or f"Stop {s['id']}", "direction": s.get("direction", ""),
                      "routes": s.get("routes", []), "walk_min": s.get("walk_min"),
                      "arrivals": got if isinstance(got, list) else [],
                      "error": None if isinstance(got, list) else "Bus times unavailable"})
    stamps = [s for s, _ in results.values() if s]
    return {
        "configured": True,
        "home": home.get("label", "Departures"),
        "now": int(now),
        "feed_time": min(stamps) if stamps else None,
        "routes": {r: {"bg": bg, "fg": fg} for r, (bg, fg) in ROUTE_COLORS.items()},
        "stations": out,
        "alerts": [{k: a[k] for k in ("type", "planned", "routes", "text", "details", "reason", "period", "badge")}
                   for a in alerts],
        "lines": sorted({r for st in stations for r in st["routes"]}, key=lambda r: (not r.isdigit(), r)),
        "weather": weather,
        "citibike": citibike,
        "buses": buses,
        "headline": headline_route(cfg, stations),
        "style": cfg.get("style") if cfg.get("style") in ("clear", "led") else "led",
        "screen": screen,
        "city_weather": {"ny": weather, "sf": sf_weather},
        "look": "classic" if cfg.get("look") == "classic" else "platform",
        # Only one direction in the headline, e.g. "N" for Manhattan-bound; None = both.
        "headline_dir": cfg.get("headline_dir") if cfg.get("headline_dir") in ("N", "S") else None,
        "errors": errors,
        # every train feed failed: almost always no internet (or the MTA is down)
        "offline": bool(feeds) and len(errors) == len(feeds),
    }
