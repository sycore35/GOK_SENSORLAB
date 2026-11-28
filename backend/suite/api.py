"""/api/suite/* — katalog, modül ayrıntısı, araç çalıştırma, doğrulama."""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Body

from backend.suite import signals, live_defaults
from backend.suite.contract import Ctx
from backend.suite.registry import get_registry

router = APIRouter(prefix="/api/suite", tags=["suite"])


@router.get("/catalog")
def catalog():
    return get_registry().catalog()


@router.get("/sources")
def sources():
    ctx = Ctx(registry=get_registry())
    live = [{"value": f"live:{c['id']}", "label": f"Canlı · {c['name']} ({c.get('display_unit', '')})"}
            for c in ctx.live_channels() if c.get("active", True)]
    gen = [{"value": f"gen:{k}", "label": f"Sanal · {v}"} for k, v in signals.KINDS.items()]
    return {"live": live, "generated": gen}


@router.get("/modules/{slug}")
def module(slug: str):
    reg = get_registry()
    if slug not in reg.mods:
        raise HTTPException(404, f"Bilinmeyen modül: {slug}")
    d = reg.module_detail(slug)
    d["tools"] = live_defaults.apply(slug, d["tools"], Ctx(registry=reg).live_channels())
    return d


@router.post("/modules/{slug}/run/{tool}")
def run(slug: str, tool: str, params: Dict[str, Any] = Body(default={})):
    reg = get_registry()
    try:
        return reg.run(slug, tool, params, Ctx(registry=reg))
    except KeyError as e:
        raise HTTPException(404, str(e.args[0]) if e.args else str(e))
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))


@router.get("/verify")
def verify(run_tools: bool = False):
    return get_registry().verify(run_tools=run_tools)
