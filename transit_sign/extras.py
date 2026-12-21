"""Service alerts (MTA) and weather (Open-Meteo) for the sign. Both are optional:
if either source is down the board carries on without it."""
from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Optional

import httpx

ALERTS_URL = "https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/camsys%2Fsubway-alerts.json"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"  # free, no key
ALERTS_TTL_S = 120
WEATHER_TTL_S = 600
USER_AGENT = "transit-sign/1.0"

# Alert types that are about particular stations: only shown when one of yours is named.
STATION_SPECIFIC = {"Planned - Stops Skipped", "Station Notice", "Boarding Change", "Planned - Extra Transfer"}
# Most serious first; anything unlisted goes after these.
SEVERITY = ["Suspended", "Part Suspended", "Delays", "Expect Delays", "Reduced Service",
            "Planned - Suspended", "Planned - Part Suspended", "Planned - Reroute",
            "Planned - Express to Local", "Planned - Stops Skipped"]
BADGES = {"Suspended": "Suspended", "Planned - Suspended": "Suspended",
          "Part Suspended": "Part suspended", "Planned - Part Suspended": "Part suspended",
          "Delays": "Delays", "Expect Delays": "Delays"}

_cache: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()


def _get_json(key: str, url: str, ttl: float, params: Optional[dict] = None):
    with _lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        r = httpx.get(url, params=params, timeout=10, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        data = r.json()
    except Exception:
        if hit:
            return hit[1]
        raise
    with _lock:
        _cache[key] = (time.time(), data)
    return data


# ---- alerts -----------------------------------------------------------------

def fetch_alerts() -> dict:
    return _get_json("alerts", ALERTS_URL, ALERTS_TTL_S)


def _en(field: dict) -> str:
    for t in (field or {}).get("translation", []):
        if t.get("language", "en") == "en":
            return t.get("text", "")
    return ""


def _text(alert: dict) -> str:
    return re.sub(r"\s+", " ", _en(alert.get("header_text"))).strip()


DETAILS_MAX = 280
_ICON = re.compile(r"\[[a-z][a-z ]*icon\]\s*")       # "[shuttle bus icon]" etc.
_SKIP_LINE = re.compile(r"^(note:|this service change affects|for more|see a map)", re.I)


def _shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = cut.rfind(". ")
    if end > limit * 0.5:
        return cut[:end + 1]
    return cut[:cut.rfind(" ")].rstrip(",;:") + "…"


def _details(alert: dict) -> tuple[str, str]:
    """The useful part of the MTA's long description, and the reason ("Why").
    -> ("Free M90 shuttle buses make stops between …", "Structural maintenance")"""
    lines, reason, in_reason = [], "", False
    for raw in _en(alert.get("description_text")).splitlines():
        line = _ICON.sub("", raw).strip()
        if not line:
            continue
        if line.lower().startswith("what's happening"):
            in_reason = True
            continue
        if in_reason:
            if not reason:
                reason = line.rstrip(".")
            continue
        if _SKIP_LINE.match(line):
            continue
        lines.append(line if line[-1] in ".:!?" else line + ".")
    details = re.sub(r"\s+([.,;:])", r"\1", re.sub(r"\s+", " ", " ".join(lines))).strip()
    return _shorten(details, DETAILS_MAX), reason


def _active(alert: dict, now: float) -> bool:
    periods = alert.get("active_period") or [{}]
    return any(p.get("start", 0) <= now <= (p.get("end") or float("inf")) for p in periods)


def relevant_alerts(feed: dict, stations: list[dict], now: float, limit: int = 6) -> list[dict]:
    """Alerts in effect now for your lines. Station-level notices only when they name
    one of your stations. Each result lists which of your stations it affects."""
    out, seen = [], set()
    for ent in feed.get("entity", []):
        a = ent.get("alert") or {}
        if not _active(a, now):
            continue
        kind = (a.get("transit_realtime.mercury_alert") or {}).get("alert_type", "")
        ents = a.get("informed_entity", [])
        routes = {e["route_id"] for e in ents if e.get("route_id")}
        stops = {e["stop_id"][:3] for e in ents if e.get("stop_id")}
        hits = []
        for i, st in enumerate(stations):
            if not routes & set(st["routes"]):
                continue
            if kind in STATION_SPECIFIC and stops and st["stop_id"] not in stops:
                continue
            hits.append(i)
        text = _text(a)
        if not hits or not text or text in seen:
            continue
        seen.add(text)
        mine = sorted(routes & {r for i in hits for r in stations[i]["routes"]})
        ext = a.get("transit_realtime.mercury_alert") or {}
        details, reason = _details(a)
        out.append({"type": kind, "planned": kind.startswith("Planned"), "routes": mine,
                    "text": text, "details": details, "reason": reason,
                    "period": re.sub(r"\s+", " ", _en(ext.get("human_readable_active_period"))).strip(),
                    "stations": hits, "badge": BADGES.get(kind, "Service change")})
    rank = {k: i for i, k in enumerate(SEVERITY)}
    out.sort(key=lambda x: (x["planned"], rank.get(x["type"], len(SEVERITY))))
    return out[:limit]


# ---- weather ----------------------------------------------------------------

def fetch_weather(lat: float, lon: float) -> dict:
    params = {
        "latitude": round(lat, 3), "longitude": round(lon, 3),
        "current": "temperature_2m,apparent_temperature,weather_code,is_day",
        "hourly": "precipitation_probability,weather_code",
        "temperature_unit": "fahrenheit", "timezone": "America/New_York", "forecast_hours": 12,
    }
    return _get_json(f"weather:{params['latitude']},{params['longitude']}", WEATHER_URL, WEATHER_TTL_S, params)


def _condition(code: int) -> str:
    if code == 0:
        return "Clear"
    if code in (1, 2):
        return "Partly cloudy"
    if code == 3:
        return "Cloudy"
    if code in (45, 48):
        return "Fog"
    if 51 <= code <= 57:
        return "Drizzle"
    if 61 <= code <= 67:
        return "Rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "Snow"
    if 80 <= code <= 82:
        return "Showers"
    if code >= 95:
        return "Storms"
    return ""


def _is_snow(code: int) -> bool:
    return 71 <= code <= 77 or code in (85, 86)


def summarize_weather(w: dict) -> dict:
    """-> {"temp": 43, "feels": 36, "text": "Clear", "outlook": "Rain likely by 5 PM"}"""
    cur = w["current"]
    code = int(cur.get("weather_code", -1))
    out = {"temp": round(cur["temperature_2m"]), "text": _condition(code), "outlook": None}
    feels = round(cur.get("apparent_temperature", cur["temperature_2m"]))
    if abs(feels - out["temp"]) >= 5:
        out["feels"] = feels
    wet_now = code >= 51
    hours = w.get("hourly", {})
    now_hour = cur["time"][:13]
    for t, p, c in zip(hours.get("time", []), hours.get("precipitation_probability", []),
                       hours.get("weather_code", [])):
        if t[:13] <= now_hour or p is None or p < 50:
            continue
        if wet_now:
            break  # already raining/snowing: the condition says it
        what = "Snow" if _is_snow(int(c or 0)) else "Rain"
        hour = datetime.fromisoformat(t).strftime("%I %p").lstrip("0")
        out["outlook"] = f"{what} likely by {hour}"
        break
    return out


# ---- Citi Bike ---------------------------------------------------------------

CITIBIKE_INFO_URL = "https://gbfs.lyft.com/gbfs/1.1/bkn/en/station_information.json"
CITIBIKE_STATUS_URL = "https://gbfs.lyft.com/gbfs/1.1/bkn/en/station_status.json"
CITIBIKE_INFO_TTL_S = 24 * 3600
# The status file is ~1 MB and isn't compressed: every 3 minutes keeps data use modest.
CITIBIKE_STATUS_TTL_S = 180


def fetch_citibike() -> tuple[dict, dict]:
    info = _get_json("citibike-info", CITIBIKE_INFO_URL, CITIBIKE_INFO_TTL_S)
    status = _get_json("citibike-status", CITIBIKE_STATUS_URL, CITIBIKE_STATUS_TTL_S)
    return info, status


def citibike_near(info: dict, status: dict, walk, limit: int = 2, max_walk: float = 10) -> list[dict]:
    """The nearest working docks with live counts. `walk(lat, lon)` gives minutes on foot.
    -> [{"name": "Roebling St & N 4 St", "walk_min": 2, "bikes": 9, "ebikes": 13, "docks": 2}]"""
    live = {s["station_id"]: s for s in status.get("data", {}).get("stations", [])}
    out = []
    for s in info.get("data", {}).get("stations", []):
        st = live.get(s["station_id"])
        if not st or not st.get("is_installed") or not st.get("is_renting"):
            continue
        w = walk(s["lat"], s["lon"])
        if w > max_walk:
            continue
        ebikes = int(st.get("num_ebikes_available") or 0)
        out.append({
            "_w": w,
            "name": s.get("name", ""),
            "walk_min": max(1, round(w)),
            # Citi Bike counts e-bikes inside num_bikes_available
            "bikes": max(0, int(st.get("num_bikes_available") or 0) - ebikes),
            "ebikes": ebikes,
            "docks": int(st.get("num_docks_available") or 0) if st.get("is_returning") else 0,
        })
    out.sort(key=lambda d: d["_w"])
    return [{k: v for k, v in d.items() if k != "_w"} for d in out[:limit]]


# ---- buses (MTA Bus Time; needs a free key) ----------------------------------
# Not shown on the board yet: the setup page finds stops and saves them, and
# bus_arrivals() is ready for when the board shows buses.

BUSTIME = "https://bustime.mta.info"
BUSTIME_KEY_PAGE = "https://register.developer.obanyc.com/"
BUS_TTL_S = 30


def _tidy_stop_name(name: str) -> str:
    """'MARCY AV/METROPOLITAN AV' -> 'Marcy Av / Metropolitan Av'"""
    words = []
    for w in name.replace("/", " / ").split():
        words.append(w.lower() if any(c.isdigit() for c in w) else w.capitalize())
    return " ".join(words)


def bus_stops_near(lat: float, lon: float, key: str, walk) -> list[dict]:
    """Bus stops within a 12-minute walk, closest first, with their routes.
    `walk(lat, lon)` gives minutes on foot."""
    try:
        r = httpx.get(f"{BUSTIME}/api/where/stops-for-location.json", timeout=15, headers={"User-Agent": USER_AGENT},
                      params={"lat": lat, "lon": lon, "latSpan": 0.012, "lonSpan": 0.016, "key": key})
        r.raise_for_status()
    except httpx.HTTPError as e:   # the key is in the request address: never echo it
        raise ValueError(f"Bus Time didn't answer ({e.__class__.__name__}).") from None
    body = r.json()
    if not isinstance(body, dict) or body.get("code") != 200 or not body.get("data"):
        raise ValueError("Bus Time didn't accept that key, or didn't answer.")
    out = []
    for s in body["data"].get("stops", []):
        w = walk(s["lat"], s["lon"])
        if w > 12:
            continue
        out.append({"id": str(s.get("code") or s["id"].split("_")[-1]), "name": _tidy_stop_name(s.get("name", "")),
                    "direction": s.get("direction", ""), "walk_min": max(1, round(w)),
                    "routes": sorted({rt.get("shortName", "") for rt in s.get("routes", []) if rt.get("shortName")})})
    out.sort(key=lambda s: s["walk_min"])
    return out[:20]


def _first(v):
    return v[0] if isinstance(v, list) and v else (v if isinstance(v, str) else "")


def _parse_time(s: Optional[str]) -> Optional[float]:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def parse_bus_visits(body: dict, now: float) -> list[dict]:
    """One stop's SIRI StopMonitoring reply -> [{"route", "to", "at", "min", "away"}], soonest first."""
    delivery = body["Siri"]["ServiceDelivery"]["StopMonitoringDelivery"][0]
    if delivery.get("ErrorCondition"):
        raise ValueError((delivery["ErrorCondition"].get("Description") or "Bus Time error"))
    out = []
    for visit in delivery.get("MonitoredStopVisit", []):
        j = visit.get("MonitoredVehicleJourney", {})
        call = j.get("MonitoredCall", {})
        # Expected (live) time first; the timetable time only when there's no live one.
        at = _parse_time(call.get("ExpectedArrivalTime")) or _parse_time(call.get("ExpectedDepartureTime")) \
            or _parse_time(call.get("AimedArrivalTime"))
        if at is None or at < now - 30 or at > now + 90 * 60:
            continue
        out.append({"route": _first(j.get("PublishedLineName")) or _first(j.get("LineRef")).split("_")[-1],
                    "to": _first(j.get("DestinationName")), "at": int(at), "min": max(0, int((at - now) // 60)),
                    "away": call.get("ArrivalProximityText") or ""})
    return sorted(out, key=lambda b: b["at"])


def bus_arrivals(stop_ids: list[str], key: str, now: Optional[float] = None) -> dict:
    """{stop_id: [arrivals]} for the saved stops (cached 30 s each, asked for all at once);
    a failed stop maps to {"error": ...}."""
    now = now or time.time()
    out = {}

    def one(sid):
        try:
            body = _get_json(f"bus:{sid}", f"{BUSTIME}/api/siri/stop-monitoring.json", BUS_TTL_S,
                             {"MonitoringRef": sid, "version": 2, "MaximumStopVisits": 6, "key": key})
            out[sid] = parse_bus_visits(body, now)
        except Exception as e:  # noqa: BLE001
            msg = (str(e) or e.__class__.__name__).replace(key, "…") if key else str(e)
            out[sid] = {"error": msg[:200]}   # the key is part of the request address: never echo it

    with ThreadPoolExecutor(max(1, min(6, len(stop_ids)))) as ex:
        list(ex.map(one, stop_ids))
    return out


def fetch_buses(stop_ids: list[str], key: str) -> dict:
    """What the board uses (tests swap it for a fake)."""
    return bus_arrivals(stop_ids, key)
