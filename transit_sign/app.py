"""`uvicorn transit_sign.app:app`, then open http://localhost:8000"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from . import board

STATIC = Path(__file__).resolve().parent / "static"
app = FastAPI(title="Transit sign")


@app.get("/")
@app.get("/sign")
def sign():
    return FileResponse(STATIC / "sign.html")


@app.get("/api/arrivals")
async def arrivals():
    try:
        return await run_in_threadpool(board.board)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Couldn't build the board: {e}") from e
