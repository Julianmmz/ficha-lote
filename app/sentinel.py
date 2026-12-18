"""Imágenes Sentinel-2 L2A (color real) desde el bucket público sentinel-cogs en AWS.

Se elige, dentro de una ventana de fechas, la escena con menos nubes *sobre el lote*
(usando la banda SCL de clasificación de escena), no la de menos nubes en todo el tile.
"""
from __future__ import annotations

import base64
import io
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import mgrs
import numpy as np
import rasterio
from PIL import Image, ImageDraw
from rasterio.enums import Resampling
from rasterio.warp import transform_geom
from rasterio.windows import from_bounds
from shapely.geometry import mapping, shape

BUCKET = "https://sentinel-cogs.s3.us-west-2.amazonaws.com"
PREFIX = "sentinel-s2-l2a-cogs"
BAD_SCL = [0, 1, 3, 8, 9, 10]  # sin dato, saturado, sombra de nube, nubes, cirros
MAX_SIDE = 900


def _list_scenes(tile: str, year: int, month: int) -> list[str]:
    zone, band, sq = re.match(r"(\d+)([A-Z])([A-Z]{2})", tile).groups()
    url = f"{BUCKET}/?list-type=2&delimiter=/&prefix={PREFIX}/{int(zone)}/{band}/{sq}/{year}/{month}/"
    with urllib.request.urlopen(url, timeout=20) as r:
        xml = r.read().decode()
    return re.findall(r"<Prefix>([^<]+_L2A)/</Prefix>", xml)


def _months(start: date, end: date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def _scene_date(prefix: str) -> date:
    d = re.search(r"_(\d{8})_", prefix).group(1)
    return date(int(d[:4]), int(d[4:6]), int(d[6:]))


def _cloud_over_parcel(prefix: str, geom_ll) -> float:
    url = f"/vsicurl/{BUCKET}/{prefix}/SCL.tif"
    with rasterio.open(url) as src:
        g = shape(transform_geom("EPSG:4326", src.crs, mapping(geom_ll)))
        win = from_bounds(*g.bounds, src.transform).round_offsets().round_lengths()
        scl = src.read(1, window=win, boundless=True, fill_value=0)
    if scl.size == 0:
        return 1.0
    return float(np.isin(scl, BAD_SCL).mean())


def best_scene(geom_ll, start: date, end: date, max_checks: int = 8) -> dict | None:
    c = geom_ll.centroid
    tile = mgrs.MGRS().toMGRS(c.y, c.x, MGRSPrecision=0)
    months = list(_months(start, end))
    with ThreadPoolExecutor(max_workers=4) as ex:
        prefixes = [p for lst in ex.map(lambda ym: _list_scenes(tile, *ym), months) for p in lst]
    prefixes = [p for p in prefixes if start <= _scene_date(p) <= end]
    if not prefixes:
        return None

    def tile_cloud(p):
        name = p.rsplit("/", 1)[-1]
        try:
            with urllib.request.urlopen(f"{BUCKET}/{p}/{name}.json", timeout=20) as r:
                props = json.load(r)["properties"]
            return p, props.get("eo:cloud_cover", 100) + props.get("s2:nodata_pixel_percentage", 0) / 2
        except Exception:
            return p, 999

    with ThreadPoolExecutor(max_workers=6) as ex:
        ranked = sorted(ex.map(tile_cloud, prefixes), key=lambda x: (x[1], -_scene_date(x[0]).toordinal()))

    candidates = [p for p, _ in ranked[:max_checks]]
    with ThreadPoolExecutor(max_workers=4) as ex:
        checked = list(ex.map(lambda p: (p, _cloud_over_parcel(p, geom_ll)), candidates))
    clear = [x for x in checked if x[1] <= 0.02]
    if clear:  # entre las limpias, la más reciente
        p, cloud = max(clear, key=lambda x: _scene_date(x[0]))
    else:
        p, cloud = min(checked, key=lambda x: x[1])
    return {"prefix": p, "date": _scene_date(p).isoformat(), "cloud_pct": round(cloud * 100, 1), "tile": tile}


def render(scene: dict, geom_ll, overlay_geojson: dict | None = None) -> dict:
    """PNG en color real recortado al lote, con el contorno y (opcional) las pérdidas en rojo."""
    url = f"/vsicurl/{BUCKET}/{scene['prefix']}/TCI.tif"
    with rasterio.open(url) as src:
        g = shape(transform_geom("EPSG:4326", src.crs, mapping(geom_ll)))
        minx, miny, maxx, maxy = g.bounds
        pad = max(maxx - minx, maxy - miny) * 0.12 + 60
        minx, miny, maxx, maxy = minx - pad, miny - pad, maxx + pad, maxy + pad
        win = from_bounds(minx, miny, maxx, maxy, src.transform)
        scale = min(1.0, MAX_SIDE / max(win.width, win.height))
        out_w, out_h = max(1, int(win.width * scale)), max(1, int(win.height * scale))
        rgb = src.read(
            [1, 2, 3], window=win, out_shape=(3, out_h, out_w), boundless=True, fill_value=0,
            resampling=Resampling.bilinear,
        )
        crs = src.crs

    # realce suave para que no se vea lavado
    img = np.moveaxis(rgb, 0, -1).astype(np.float32)
    valid = img.sum(-1) > 0
    if valid.any():
        lo, hi = np.percentile(img[valid], [1, 99])
        img = np.clip((img - lo) / max(hi - lo, 1) * 255, 0, 255)
    im = Image.fromarray(img.astype(np.uint8)).convert("RGBA")

    def to_px(x, y):
        return ((x - minx) / (maxx - minx) * out_w, (maxy - y) / (maxy - miny) * out_h)

    def rings(geom):
        polys = [geom] if geom.geom_type == "Polygon" else list(getattr(geom, "geoms", []))
        for p in polys:
            if p.geom_type != "Polygon":
                continue
            yield [to_px(x, y) for x, y in p.exterior.coords], [[to_px(x, y) for x, y in r.coords] for r in p.interiors]

    if overlay_geojson and overlay_geojson.get("features"):
        layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        for f in overlay_geojson["features"]:
            fg = shape(transform_geom("EPSG:4326", crs, f["geometry"]))
            for ext, holes in rings(fg):
                if len(ext) > 2:
                    d.polygon(ext, fill=(239, 68, 68, 120), outline=(239, 68, 68, 230))
                for h in holes:
                    if len(h) > 2:
                        d.polygon(h, fill=(0, 0, 0, 0))
        im = Image.alpha_composite(im, layer)

    d = ImageDraw.Draw(im)
    lw = max(2, out_w // 300)
    for ext, _ in rings(g):
        d.line(ext + [ext[0]], fill=(250, 204, 21, 255), width=lw, joint="curve")

    buf = io.BytesIO()
    im.convert("RGB").save(buf, format="JPEG", quality=85)
    return {
        "date": scene["date"],
        "cloud_pct": scene["cloud_pct"],
        "tile": scene["tile"],
        "size": im.size,
        "image": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(),
        "_jpeg": buf.getvalue(),
    }
