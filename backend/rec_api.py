"""/api/rec — datalogger (süre sınırsız kayıt) ve /hw — donanım dosyaları."""
import threading
from typing import List, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend.lab.api import get_engine
from backend.lab.recorder import Recorder

router = APIRouter(prefix="/api/rec", tags=["datalogger"])
_REC: Optional[Recorder] = None
_LOCK = threading.Lock()


def get_recorder() -> Recorder:
    global _REC
    with _LOCK:
        if _REC is None or _REC.engine is not get_engine():
            if _REC is not None and _REC.active:
                return _REC
            _REC = Recorder(get_engine())
        return _REC


class StartReq(BaseModel):
    name: str = ""
    channels: Optional[List[str]] = None
    interval_s: float = Field(0.0, ge=0, le=3600)


@router.post("/start")
def start(req: StartReq):
    try:
        return get_recorder().start(req.name, req.channels, req.interval_s)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/stop")
def stop():
    try:
        return {"success": True, "recording": get_recorder().stop()}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/status")
def status():
    return get_recorder().status()


@router.get("/list")
def list_recordings():
    return {"recordings": Recorder.list()}


@router.get("/{rid}/trend")
def trend(rid: str, max_points: int = 1500):
    try:
        return Recorder.trend(rid, max_points)
    except FileNotFoundError:
        raise HTTPException(404, "Kayıt bulunamadı.")


@router.get("/{rid}/zip")
def download(rid: str):
    try:
        data = Recorder.zip_bytes(rid)
    except FileNotFoundError:
        raise HTTPException(404, "Kayıt bulunamadı.")
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="gok_kayit_{rid}.zip"'})


@router.delete("/{rid}")
def delete(rid: str):
    if get_recorder().active and get_recorder().active["meta"]["id"] == rid:
        raise HTTPException(400, "Süren kayıt silinemez; önce durdurun.")
    try:
        Recorder.delete(rid)
    except FileNotFoundError:
        raise HTTPException(404, "Kayıt bulunamadı.")
    return {"success": True}
