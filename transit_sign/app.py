"""`uvicorn transit_sign.app:app`, then open http://localhost:8000"""
from __future__ import annotations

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
from pydantic import BaseModel, Field

from . import board, status

STATIC = Path(__file__).resolve().parent / "static"
GEOSEARCH = "https://geosearch.planninglabs.nyc/v2/search"  # NYC's free address search, no key
app = FastAPI(title="Transit sign")
# Pages are always re-checked, so a phone never shows an old copy after an update.
NO_CACHE = {"Cache-Control": "no-cache"}


@app.get("/")
@app.get("/sign")
def sign():
    return FileResponse(STATIC / "sign.html", headers=NO_CACHE)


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


@app.get("/api/setup-info")
def setup_info(request: Request):
    cfg = board.load_config()
    if cfg:
        stations = []
        for st in cfg["stations"]:
            full = board.expand_station(st)
            stations.append({**st, "name": full["name"], "routes": full["routes"]})
        cfg = {**cfg, "stations": stations}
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


class ConfigIn(BaseModel):
    home: HomeIn
    stations: list[StationIn] = Field(min_length=1, max_length=8)
    # Headline line: None = automatic, "" = off, or a line like "L".
    headline: Optional[str] = Field(default=None, max_length=3)
    headline_dir: Optional[Literal["N", "S"]] = None  # one direction only; None = both
    citibike: bool = True
    style: Literal["led", "clear"] = "led"   # lettering: LED dots, or a solid typeface


LOCKED_MESSAGE = ("This sign's settings are managed by its host (the SIGN_CONFIG_JSON setting), "
                  "so they can't be changed here.")
UPDATE_REQUEST = board.ROOT / ".update-request"  # watched by transit-sign-update.path on a Pi
UPDATE_STATUS = board.ROOT / ".update-status"    # written by pi/update.sh after each run


def version() -> dict:
    """The installed version, from git: {"commit": "a3c7cc0", "date": "2026-11-28"}."""
    try:
        out = subprocess.run(["git", "-C", str(board.ROOT), "log", "-1", "--format=%h %cs"],
                             capture_output=True, text=True, timeout=5, check=True).stdout.split()
        return {"commit": out[0], "date": out[1]}
    except (OSError, subprocess.SubprocessError, IndexError):
        return {"commit": None, "date": None}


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
    cfg = {k: v for k, v in old.items() if k not in ("home", "stations", "headline", "headline_dir", "citibike", "style")}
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
    try:
        board.save_config(cfg)
    except board.SettingsLocked as e:
        raise HTTPException(409, LOCKED_MESSAGE) from e
    return {"ok": True, "config": cfg}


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
    terminals: Optional[dict[str, str]] = Field(default=None, max_length=200)


@app.post("/api/config/import")
def api_import_config(body: BackupIn):
    db = board.station_db()
    unknown = [s.stop_id for s in body.stations if s.stop_id not in db]
    if unknown:
        raise HTTPException(400, f"This file has stations the sign doesn't know: {', '.join(unknown)}")
    cfg = body.model_dump(exclude_none=True)
    cfg["stations"] = [{k: v for k, v in st.items() if v is not None} for st in cfg["stations"]]
    try:
        board.save_config(cfg)
    except board.SettingsLocked as e:
        raise HTTPException(409, LOCKED_MESSAGE) from e
    return {"ok": True, "config": cfg}
