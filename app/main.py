"""API de la Ficha satelital del lote."""
from __future__ import annotations

import logging
import os
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import hashlib
import json

from . import forest, ndvi, sentinel, soil
from .score import score as lot_score
from .geo import GeometryError, area_ha, parse_geometry, to_geojson
from .report import build_pdf

log = logging.getLogger("ficha")
ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="Ficha satelital del lote", version="0.1.0")
_cache: OrderedDict[str, dict] = OrderedDict()
_pool = ThreadPoolExecutor(max_workers=8)


class AnalyzeIn(BaseModel):
    geometry: dict
    name: str | None = None


def _remember(key: str, value: dict):
    _cache[key] = value
    while len(_cache) > 50:
        _cache.popitem(last=False)


def _image(geom, start: date, end: date, overlay=None, fallback_days: int = 0):
    try:
        scene = sentinel.best_scene(geom, start, end)
        if scene is None and fallback_days:
            scene = sentinel.best_scene(geom, start - timedelta(days=fallback_days), end)
        if scene is None:
            return None
        out = {"plain": sentinel.render(scene, geom)}
        if overlay is not None:
            out["overlay"] = sentinel.render(scene, geom, overlay)
        return out
    except Exception:  # las imágenes son un complemento: si fallan, el chequeo sigue
        log.exception("No se pudo obtener la imagen Sentinel-2")
        return None


def _soil(geom):
    try:
        return soil.soil(geom)
    except Exception as e:  # el suelo es un complemento: si falla, el resto sigue
        log.warning("Sin datos de suelo: %s", e)
        return {"error": str(e)}


@app.post("/api/parse")
async def parse(file: UploadFile = File(...)):
    raw = await file.read()
    if len(raw) > 5_000_000:
        raise HTTPException(413, "Archivo demasiado grande (máx. 5 MB)")
    try:
        geom = parse_geometry(raw.decode("utf-8", errors="replace"), file.filename)
    except GeometryError as e:
        raise HTTPException(422, str(e))
    return {"geometry": to_geojson(geom), "area_ha": round(area_ha(geom), 2)}


@app.post("/api/analyze")
def analyze(body: AnalyzeIn):
    try:
        geom = parse_geometry(body.geometry)
    except GeometryError as e:
        raise HTTPException(422, str(e))

    today = date.today()
    f_before = _pool.submit(_image, geom, date(2020, 9, 1), date(2020, 12, 31))
    f_soil = _pool.submit(_soil, geom)
    try:
        fr = forest.analyze(geom)
    except Exception as e:
        log.exception("Falló el análisis de bosque")
        raise HTTPException(502, f"No se pudieron leer los datos de bosque: {e}")
    after = _image(geom, today - timedelta(days=120), today, overlay=fr["loss_geojson"], fallback_days=240)
    before = f_before.result()
    soil_data = f_soil.result()

    images = {}
    if before:
        images["before"] = before["plain"]
    if after:
        images["after"] = after["plain"]
        images["after_overlay"] = after["overlay"]

    rid = uuid.uuid4().hex[:12]
    c = geom.centroid
    result = {
        "id": rid,
        "name": (body.name or "Lote sin nombre")[:80],
        "centroid": [round(c.x, 6), round(c.y, 6)],
        "geometry": to_geojson(geom),
        "forest": fr,
        "images": images,
        "soil": soil_data,
    }
    _remember(rid, result)
    public = {**result, "images": {k: {kk: vv for kk, vv in v.items() if kk != "_jpeg"} for k, v in images.items()}}
    return JSONResponse(public)


CACHE_DIR = Path(os.environ.get("CACHE_DIR", ROOT / ".cache"))


@app.post("/api/history/{rid}")
def history(rid: str):
    """Historia productiva (NDVI mensual desde 2019). Se pide aparte porque tarda ~15 s."""
    result = _cache.get(rid)
    if not result:
        raise HTTPException(404, "El análisis expiró; volvé a ejecutarlo")
    key = hashlib.sha1((json.dumps(result["geometry"], sort_keys=True) + date.today().strftime("%Y-%m")).encode()).hexdigest()
    path = CACHE_DIR / f"history-{key}.json"
    if path.exists():
        hist = json.loads(path.read_text())
    else:
        try:
            hist = ndvi.history(parse_geometry(result["geometry"]))
        except Exception as e:
            log.exception("Falló la historia productiva")
            raise HTTPException(502, f"No se pudo calcular la historia productiva: {e}")
        CACHE_DIR.mkdir(exist_ok=True)
        path.write_text(json.dumps(hist, default=float))
    result["history"] = hist
    result["score"] = lot_score(hist, result.get("soil"))
    return JSONResponse(json.loads(json.dumps({**hist, "score": result["score"]}, default=float)))


@app.get("/api/report/{rid}.pdf")
def report(rid: str):
    result = _cache.get(rid)
    if not result:
        raise HTTPException(404, "El análisis expiró; volvé a ejecutarlo")
    pdf = build_pdf(result["name"], result)
    fname = "ficha-" + "".join(ch if ch.isalnum() else "-" for ch in result["name"].lower()).strip("-") + ".pdf"
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.get("/api/health")
def health():
    return {"ok": True, "hansen": forest.HANSEN_VERSION}


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/demo", StaticFiles(directory=ROOT / "demo"), name="demo")
app.mount("/", StaticFiles(directory=ROOT / "static"), name="static")
