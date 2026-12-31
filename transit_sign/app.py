"""`uvicorn transit_sign.app:app`, then open http://localhost:8000"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import time
from pathlib import Path
from typing import Literal, Optional

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import board, extras, status

STATIC = Path(__file__).resolve().parent / "static"
GEOSEARCH = "https://geosearch.planninglabs.nyc/v2/search"  # NYC's free address search, no key
app = FastAPI(title="Transit sign")
# Fonts ship with the sign so it looks the same without internet.
app.mount("/fonts", StaticFiles(directory=Path(__file__).resolve().parent / "static" / "fonts"), name="fonts")
# Pages are always re-checked, so a phone never shows an old copy after an update.
NO_CACHE = {"Cache-Control": "no-cache"}


@app.get("/")
@app.get("/sign")
def sign():
    return FileResponse(STATIC / "sign.html", headers=NO_CACHE)


@app.get("/clock.js")
def clock_js():
    return FileResponse(STATIC / "clock.js", headers=NO_CACHE, media_type="text/javascript")


@app.get("/setup")
def setup_page():
    return FileResponse(STATIC / "setup.html", headers=NO_CACHE)


LAST_BOARD: Optional[dict] = None  # how the most recent board build went, for the status menu


@app.get("/api/arrivals")
async def arrivals():
    global LAST_BOARD
    try:
        b = await run_in_threadpool(board.board)
    except Exception as e:  # noqa: BLE001
        LAST_BOARD = {"at": int(time.time()), "failed": f"{e.__class__.__name__}: {e}"}
        raise HTTPException(502, f"Couldn't build the board: {e}") from e
    LAST_BOARD = {"at": int(time.time()), "errors": b.get("errors", [])}
    if b.get("configured"):
        b["version"] = running_version()
        b["setup_address"] = setup_address()
    return b


# ---- setup ------------------------------------------------------------------

def _lan_ip() -> Optional[str]:
    """This machine's address on the home network. Connecting a UDP socket sends nothing."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            ip = s.getsockname()[0]
            return None if ip.startswith("127.") else ip
    except OSError:
        return None


def setup_urls(request: Request) -> list[str]:
    port = request.url.port or int(os.environ.get("PORT", "8000"))
    suffix = "" if port == 80 else f":{port}"
    urls = []
    ip = _lan_ip()
    if ip:
        urls.append(f"http://{ip}{suffix}/setup")
    host = socket.gethostname()
    if host and host != "localhost":
        urls.append(f"http://{host}.local{suffix}/setup")
    if not urls:
        urls.append(f"{request.url.scheme}://{request.url.netloc}/setup")
    return urls


def public_config(cfg: dict) -> dict:
    """Settings as the setup page sees them: never hand the Bus Time key back out, since
    any phone on the same Wi-Fi can open the setup page. (The settings backup keeps it.)"""
    if cfg and "buses" in cfg:
        b = cfg["buses"] or {}
        cfg = {**cfg, "buses": {"has_key": bool(b.get("key")), "stops": b.get("stops", [])}}
    return cfg


@app.get("/api/setup-info")
def setup_info(request: Request):
    cfg = board.load_config()
    if cfg:
        stations = []
        for st in cfg["stations"]:
            full = board.expand_station(st)
            stations.append({**st, "name": full["name"], "routes": full["routes"]})
        cfg = public_config({**cfg, "stations": stations})
    routes = {r: {"bg": bg, "fg": fg} for r, (bg, fg) in board.ROUTE_COLORS.items()}
    return {"urls": setup_urls(request), "config": cfg, "routes": routes, "locked": board.settings_locked()}


@app.get("/api/setup-qr.svg")
def setup_qr(request: Request):
    import io

    import segno
    qr = segno.make(setup_urls(request)[0], error="m")
    buf = io.BytesIO()
    # A full SVG document (with xmlns), so browsers can show it in an <img>.
    qr.save(buf, kind="svg", scale=8, dark="#000000", light="#ffffff", border=2)
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


_ABBREV = [(r"\bSTREET\b", "St"), (r"\bAVENUE\b", "Av"), (r"\bPLACE\b", "Pl"), (r"\bROAD\b", "Rd"),
           (r"\bBOULEVARD\b", "Blvd"), (r"\bPARKWAY\b", "Pkwy"), (r"\bDRIVE\b", "Dr"), (r"\bLANE\b", "Ln")]


def short_label(name: str) -> str:
    """'200 BEDFORD AVENUE' -> '200 Bedford Av'"""
    for pat, rep in _ABBREV:
        name = re.sub(pat, rep, name, flags=re.I)
    return " ".join(w.lower() if any(c.isdigit() for c in w) else w[:1].upper() + w[1:].lower()
                    for w in name.split())


def geocode(q: str) -> list[dict]:
    r = httpx.get(GEOSEARCH, params={"text": q, "size": 5}, timeout=10,
                  headers={"User-Agent": "transit-sign/1.0"})
    r.raise_for_status()
    out = []
    for f in r.json().get("features", []):
        p, (lon, lat) = f["properties"], f["geometry"]["coordinates"]
        out.append({"label": p.get("label", ""), "short": short_label(p.get("name") or p.get("label", "")),
                    "lat": lat, "lon": lon})
    return out


@app.get("/api/geocode")
async def api_geocode(q: str):
    if not q.strip():
        return []
    try:
        return await run_in_threadpool(geocode, q)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Address search is unavailable right now ({e.__class__.__name__}).") from e


@app.get("/api/nearby")
def api_nearby(lat: float, lon: float):
    return board.nearby(lat, lon)


class StationIn(BaseModel):
    stop_id: str
    walk_min: Optional[int] = Field(default=None, ge=1, le=60)


class HomeIn(BaseModel):
    label: str = Field(min_length=1, max_length=40)
    lat: float
    lon: float


class BusStopIn(BaseModel):
    id: str = Field(pattern=r"^[0-9]{1,10}$")      # Bus Time stop code, e.g. "302287"
    name: str = Field(default="", max_length=80)
    direction: str = Field(default="", max_length=3)
    routes: list[str] = Field(default_factory=list, max_length=12)
    walk_min: Optional[int] = Field(default=None, ge=1, le=60)


class BusesIn(BaseModel):
    # key: None keeps the saved key (the page never gets it back); "" removes it.
    key: Optional[str] = Field(default=None, max_length=100)
    stops: list[BusStopIn] = Field(default_factory=list, max_length=6)


class ConfigIn(BaseModel):
    home: HomeIn
    stations: list[StationIn] = Field(min_length=1, max_length=8)
    # Headline line: None = automatic, "" = off, or a line like "L".
    headline: Optional[str] = Field(default=None, max_length=3)
    headline_dir: Optional[Literal["N", "S"]] = None  # one direction only; None = both
    citibike: bool = True
    style: Literal["led", "clear"] = "led"   # lettering: LED dots, or a solid typeface
    look: Literal["platform", "classic"] = "platform"   # platform-sign design, or the original one
    # What the screen shows: the board, the New York / San Francisco clock, or each for 15 s.
    # None: leave it as it is.
    screen: Optional[Literal["transit", "clock", "alternate"]] = None
    buses: Optional[BusesIn] = None          # None: leave the saved bus settings as they are


LOCKED_MESSAGE = ("This sign's settings are managed by its host (the SIGN_CONFIG_JSON setting), "
                  "so they can't be changed here.")
UPDATE_REQUEST = board.ROOT / ".update-request"  # watched by transit-sign-update.path on a Pi
UPDATE_STATUS = board.ROOT / ".update-status"    # written by pi/update.sh after each run


def setup_address() -> Optional[str]:
    """The sign's own address for the setup page, e.g. "192.168.1.23:8000/setup", shown small
    on the board so nobody has to look it up. Only on a Pi (where the Wi-Fi helper runs), not
    on a hosted copy, whose internal address would mean nothing to anyone."""
    if not WIFI_STATE.exists():
        return None
    ip = _lan_ip()
    return f"{ip}:{os.environ.get('PORT', '8000')}/setup" if ip else None


_RUNNING: Optional[dict] = None


def running_version() -> dict:
    """The version this app process started with (an update restarts the app), for the
    small tag on the board. Read once, so the board doesn't run git every 20 seconds."""
    global _RUNNING
    if _RUNNING is None:
        _RUNNING = version()
    return _RUNNING


def version() -> dict:
    """The installed version, from git: {"commit": "a3c7cc0", "date": "2026-11-28"}."""
    try:
        out = subprocess.run(["git", "-C", str(board.ROOT), "log", "-1", "--format=%h %cs %ct"],
                             capture_output=True, text=True, timeout=5, check=True).stdout.split()
        # date: in UTC, as git records it; time: seconds, so pages can show the local date
        return {"commit": out[0], "date": out[1], "time": int(out[2])}
    except (OSError, subprocess.SubprocessError, IndexError):
        return {"commit": None, "date": None, "time": None}


@app.get("/api/version")
def api_version():
    last = None
    try:
        last = dict(line.split("=", 1) for line in UPDATE_STATUS.read_text().splitlines() if "=" in line)
    except OSError:
        pass
    return {**version(), "update_pending": UPDATE_REQUEST.exists(), "last_update": last}


@app.post("/api/update")
def api_update():
    """Ask the Pi to fetch the latest version now. The Pi's update service picks this up
    within seconds, and restarts the sign only if there is something new."""
    try:
        UPDATE_REQUEST.write_text("requested from the setup page\n")
    except OSError as e:   # e.g. a read-only host, which deploys updates itself
        raise HTTPException(409, "This sign is updated by its host, not from here.") from e
    return {"ok": True}


@app.post("/api/config")
def api_save_config(body: ConfigIn):
    db = board.station_db()
    unknown = [s.stop_id for s in body.stations if s.stop_id not in db]
    if unknown:
        raise HTTPException(400, f"Unknown station: {', '.join(unknown)}")
    # Keep settings this page doesn't show (e.g. "alerts": false written by hand).
    old = board.load_config() or {}
    cfg = {k: v for k, v in old.items() if k not in ("home", "stations", "headline", "headline_dir", "citibike", "style", "look")}
    cfg["home"] = body.home.model_dump()
    cfg["stations"] = [{k: v for k, v in s.model_dump().items() if v is not None} for s in body.stations]
    if body.headline is not None:
        cfg["headline"] = body.headline
        if body.headline and body.headline_dir:
            cfg["headline_dir"] = body.headline_dir
    if not body.citibike:
        cfg["citibike"] = False
    if body.style == "clear":
        cfg["style"] = "clear"
    if body.look == "classic":
        cfg["look"] = "classic"
    if body.screen == "transit":
        cfg.pop("screen", None)
    elif body.screen:
        cfg["screen"] = body.screen
    if body.buses is not None:
        saved_key = (old.get("buses") or {}).get("key", "")
        key = saved_key if body.buses.key is None else body.buses.key.strip()
        stops = [s.model_dump(exclude_none=True) for s in body.buses.stops]
        if key or stops:
            cfg["buses"] = {"key": key, "stops": stops}
        else:
            cfg.pop("buses", None)
    try:
        board.save_config(cfg)
    except board.SettingsLocked as e:
        raise HTTPException(409, LOCKED_MESSAGE) from e
    return {"ok": True, "config": public_config(cfg)}


# ---- status and settings backup (the setup page's "More" menu) ---------------

@app.get("/api/status")
def api_status():
    return {**status.collect(LAST_BOARD), "version": version()}


@app.get("/api/config/export")
def api_export_config():
    cfg = board.load_config()
    if not cfg:
        raise HTTPException(404, "Nothing to back up yet: set up your stations first.")
    return JSONResponse(cfg, headers={
        "Content-Disposition": 'attachment; filename="transit-sign-settings.json"', **NO_CACHE})


class BackupIn(BaseModel):
    """A settings file from "Download settings". Unknown fields are dropped."""
    home: HomeIn
    stations: list[StationIn] = Field(min_length=1, max_length=8)
    headline: Optional[str] = Field(default=None, max_length=3)
    headline_dir: Optional[Literal["N", "S"]] = None
    citibike: Optional[bool] = None
    alerts: Optional[bool] = None
    weather: Optional[bool] = None
    style: Optional[Literal["led", "clear"]] = None
    look: Optional[Literal["platform", "classic"]] = None
    screen: Optional[Literal["transit", "clock", "alternate"]] = None
    terminals: Optional[dict[str, str]] = Field(default=None, max_length=200)
    buses: Optional[BusesIn] = None


@app.post("/api/config/import")
def api_import_config(body: BackupIn):
    db = board.station_db()
    unknown = [s.stop_id for s in body.stations if s.stop_id not in db]
    if unknown:
        raise HTTPException(400, f"This file has stations the sign doesn't know: {', '.join(unknown)}")
    cfg = body.model_dump(exclude_none=True)
    cfg["stations"] = [{k: v for k, v in st.items() if v is not None} for st in cfg["stations"]]
    if "buses" in cfg:
        cfg["buses"] = {"key": (body.buses.key or "").strip(), "stops": cfg["buses"].get("stops", [])}
    try:
        board.save_config(cfg)
    except board.SettingsLocked as e:
        raise HTTPException(409, LOCKED_MESSAGE) from e
    return {"ok": True, "config": public_config(cfg)}


# ---- Wi-Fi (on a Raspberry Pi, through pi/wifi.sh) ---------------------------
# pi/wifi.sh (run as root) writes these files; the app only reads them, and asks for a
# change by writing WIFI_REQUEST, which a systemd path unit hands to "wifi.sh apply".
WIFI_STATE = board.ROOT / ".wifi-state"
WIFI_NETWORKS = board.ROOT / ".wifi-networks"
WIFI_STATUS = board.ROOT / ".wifi-status"
WIFI_REQUEST = board.ROOT / ".wifi-request"
HOTSPOT_ADDRESS = "10.42.0.1"   # NetworkManager's address for the Pi on its own hotspot


def _read_json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def wifi_info() -> dict:
    st = _read_json(WIFI_STATE)
    if not st:
        return {"mode": "unsupported"}          # not a Pi with the Wi-Fi helper (e.g. Vercel)
    mode = st.get("mode", "unknown")
    if time.time() - st.get("at", 0) > 90:
        mode = "unknown"                        # the helper stopped reporting
    info = {"mode": mode, "network": st.get("network") or None, "detail": st.get("detail") or None,
            "internet": st.get("internet", "unknown"),
            "networks": _read_json(WIFI_NETWORKS) or [], "last": _read_json(WIFI_STATUS),
            "pending": WIFI_REQUEST.exists()}
    ip = _lan_ip() if mode == "online" else None
    if ip:                                      # for a phone on the same network as the sign
        info["page"] = f"http://{ip}:{os.environ.get('PORT', '8000')}/wifi"
    if mode == "hotspot":                       # shown on the sign's screen anyway
        info["hotspot"] = {"ssid": st.get("hotspot_ssid"), "password": st.get("hotspot_password"),
                           "page": f"http://{HOTSPOT_ADDRESS}:{os.environ.get('PORT', '8000')}/wifi"}
    return info


@app.get("/wifi")
def wifi_page():
    return FileResponse(STATIC / "wifi.html", headers=NO_CACHE)


@app.get("/api/wifi")
def api_wifi():
    return wifi_info()


class WifiIn(BaseModel):
    action: Literal["save", "connect"] = "save"
    ssid: str = Field(min_length=1, max_length=32)
    password: str = Field(default="", max_length=63)


@app.post("/api/wifi", status_code=202)
def api_wifi_request(body: WifiIn):
    if wifi_info()["mode"] == "unsupported":
        raise HTTPException(409, "Wi-Fi can only be set up on the sign itself.")
    if body.password and len(body.password) < 8:
        raise HTTPException(400, "Wi-Fi passwords are at least 8 characters.")
    tmp = WIFI_REQUEST.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # it holds a password
    with os.fdopen(fd, "w") as f:
        json.dump(body.model_dump(), f)
    tmp.replace(WIFI_REQUEST)
    return {"ok": True}


def _wifi_escape(s: str) -> str:
    return "".join("\\" + c if c in '\\;,:"' else c for c in s)


@app.get("/api/wifi-qr.svg")
def api_wifi_qr(kind: Literal["join", "page", "lan"] = "join"):
    """QR codes: on the hotspot screen, one joins the hotspot and one opens /wifi there;
    on the No internet screen, "lan" opens /wifi from a phone on the sign's own network."""
    import io

    import segno
    info = wifi_info()
    if kind == "lan":
        if not info.get("page"):
            raise HTTPException(404, "The sign isn't on a network.")
        text = info["page"]
    else:
        hs = info.get("hotspot")
        if not hs:
            raise HTTPException(404, "The setup hotspot isn't on.")
        text = (f"WIFI:T:WPA;S:{_wifi_escape(hs['ssid'])};P:{_wifi_escape(hs['password'])};;"
                if kind == "join" else hs["page"])
    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=8, dark="#000000", light="#ffffff", border=2)
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


# ---- buses (set up on the setup page; not on the board yet) ------------------

class BusSearchIn(BaseModel):
    lat: float
    lon: float
    key: Optional[str] = Field(default=None, max_length=100)   # a key typed but not saved yet


def _bus_key(typed: Optional[str] = None) -> str:
    key = (typed or "").strip() or ((board.load_config() or {}).get("buses") or {}).get("key", "")
    if not key:
        raise HTTPException(400, "Add your MTA Bus Time key first.")
    return key


@app.post("/api/buses/nearby")
async def api_buses_nearby(body: BusSearchIn):
    key = _bus_key(body.key)
    walk = lambda la, lo: board.walk_minutes(body.lat, body.lon, la, lo)  # noqa: E731
    try:
        return await run_in_threadpool(extras.bus_stops_near, body.lat, body.lon, key, walk)
    except ValueError as e:
        raise HTTPException(502, str(e)) from e


class BusKeyIn(BaseModel):
    key: str = Field(min_length=8, max_length=100)


@app.post("/api/buses/key")
async def api_save_bus_key(body: BusKeyIn):
    """Check a Bus Time key with the MTA, then save it right away. Answers with the stops
    near home, so the page can show both "it works" and what to pick next."""
    cfg = board.load_config()
    if not cfg:
        raise HTTPException(400, "Save your address and stations first (the Save button at the bottom), then add the key.")
    if board.settings_locked():
        raise HTTPException(409, LOCKED_MESSAGE)
    key = body.key.strip()
    h = cfg["home"]
    walk = lambda la, lo: board.walk_minutes(h["lat"], h["lon"], la, lo)  # noqa: E731
    try:
        stops = await run_in_threadpool(extras.bus_stops_near, h["lat"], h["lon"], key, walk)
    except ValueError as e:
        raise HTTPException(400, f"That key didn't work, so it wasn't saved. {e}") from e
    cfg["buses"] = {**(cfg.get("buses") or {"stops": []}), "key": key}
    try:
        board.save_config(cfg)
    except board.SettingsLocked as e:
        raise HTTPException(409, LOCKED_MESSAGE) from e
    return {"ok": True, "stops": stops}


@app.get("/api/buses")
async def api_buses():
    """Next buses at the saved stops, for the setup page's "Check next buses"."""
    b = (board.load_config() or {}).get("buses") or {}
    if not b.get("key") or not b.get("stops"):
        return {"configured": False}
    arrivals = await run_in_threadpool(extras.bus_arrivals, [s["id"] for s in b["stops"]], b["key"])
    out = []
    for s in b["stops"]:
        got = arrivals.get(s["id"], [])
        out.append({**s, "arrivals": got if isinstance(got, list) else [],
                    **({"error": got["error"]} if isinstance(got, dict) else {})})
    return {"configured": True, "stops": out}
