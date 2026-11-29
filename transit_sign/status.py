"""What the setup page's status menu shows: how fresh each data source is, how the last
updates went, and the device's health, plus a plain-words list of anything wrong."""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Optional

from . import board, extras, feed

PROC = Path("/proc")
SYS = Path("/sys")

# Each source: (name, how to find it in a cache, older than this many seconds = stale)
SOURCES = [
    ("Train times", "trains", 120),
    ("Service alerts", "alerts", 600),
    ("Weather", "weather", 1800),
    ("Citi Bike", "citibike", 900),
]


def _read(path: Path) -> Optional[str]:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def read_status_file(path: Path) -> Optional[dict]:
    text = _read(path)
    if not text:
        return None
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def _last_success(kind: str) -> Optional[float]:
    """When this source last downloaded successfully (the caches keep only successes)."""
    if kind == "trains":
        times = [t for t, _, _ in feed._cache.values()]
        return min(times) if times else None        # the stalest train feed counts
    if kind == "alerts":
        hit = extras._cache.get("alerts")
        return hit[0] if hit else None
    if kind == "weather":
        times = [t for k, (t, _) in extras._cache.items() if k.startswith("weather:")]
        return max(times) if times else None
    if kind == "citibike":
        hit = extras._cache.get("citibike-status")
        return hit[0] if hit else None
    return None


def device(root: Path = board.ROOT) -> dict:
    out: dict = {"model": (_read(PROC / "device-tree" / "model") or "").rstrip("\x00") or None}
    up = _read(PROC / "uptime")
    out["uptime_s"] = int(float(up.split()[0])) if up else None
    temp = _read(SYS / "class" / "thermal" / "thermal_zone0" / "temp")
    out["temp_c"] = round(int(temp) / 1000, 1) if temp and temp.lstrip("-").isdigit() else None
    try:
        du = shutil.disk_usage(root)
        out["disk_free_gb"], out["disk_total_gb"] = round(du.free / 1e9, 1), round(du.total / 1e9, 1)
    except OSError:
        out["disk_free_gb"] = out["disk_total_gb"] = None
    mem = _read(PROC / "meminfo")
    avail = next((line.split()[1] for line in (mem or "").splitlines() if line.startswith("MemAvailable:")), None)
    out["mem_free_mb"] = int(avail) // 1024 if avail else None
    return out


def collect(last_board: Optional[dict], root: Path = board.ROOT, now: Optional[float] = None) -> dict:
    now = now or time.time()
    cfg = board.load_config() or {}
    problems: list[str] = []

    sources = []
    for name, kind, stale_after in SOURCES:
        if kind != "trains" and cfg.get(kind) is False:
            sources.append({"name": name, "state": "off", "age_s": None})
            continue
        t = _last_success(kind)
        age = int(now - t) if t else None
        state = "never" if age is None else ("stale" if age > stale_after else "ok")
        sources.append({"name": name, "state": state, "age_s": age})
        if state == "stale":
            problems.append(f"{name} haven't updated for {age // 60} minutes." if name.endswith("s")
                            else f"{name} hasn't updated for {age // 60} minutes.")

    if last_board and last_board.get("errors"):
        problems.append("Some train feeds failed last time: " + ", ".join(last_board["errors"]) + ".")
    if last_board and last_board.get("failed"):
        problems.append(f"The board couldn't be built: {last_board['failed']}")

    sign_update = read_status_file(root / ".update-status")
    if sign_update and sign_update.get("result") in ("rolled_back", "skipped"):
        problems.append(sign_update.get("message", "The last sign update didn't work."))
    os_update = read_status_file(root / ".os-update-status")
    if os_update and os_update.get("result") == "failed":
        problems.append(os_update.get("message", "The last system update failed."))

    dev = device(root)
    if dev["disk_free_gb"] is not None and dev["disk_free_gb"] < 1:
        problems.append(f"The SD card is nearly full ({dev['disk_free_gb']} GB free).")
    if dev["temp_c"] is not None and dev["temp_c"] >= 75:
        problems.append(f"The Pi is running hot ({dev['temp_c']} °C); it slows down above 80 °C.")
    if dev["mem_free_mb"] is not None and dev["mem_free_mb"] < 80:
        problems.append(f"Memory is nearly full ({dev['mem_free_mb']} MB free).")

    return {
        "configured": bool(cfg),
        "sources": sources,
        "last_board": last_board,
        "sign_update": sign_update,
        "os_update": os_update,
        "device": dev,
        "problems": problems,
    }
