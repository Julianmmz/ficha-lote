"""Chequeo de pérdida de bosque con Hansen Global Forest Change (UMD / Google).

Datos: https://storage.googleapis.com/earthenginepartners-hansen/  (30 m, 2001-2025)
- treecover2000: % de cobertura arbórea en el año 2000
- lossyear: año de pérdida (1 = 2001 ... 25 = 2025), 0 = sin pérdida
"""
from __future__ import annotations

import math
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import rasterio
from rasterio.features import geometry_mask, shapes
from rasterio.transform import Affine
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

HANSEN_VERSION = os.environ.get("HANSEN_VERSION", "GFC-2025-v1.13")
HANSEN_URL = "https://storage.googleapis.com/earthenginepartners-hansen/{v}/Hansen_{v}_{layer}_{tile}.tif"
LAST_YEAR = 2000 + int(HANSEN_VERSION.split("-")[1][-2:])
RES = 0.00025  # grados (~27,8 m en el ecuador)
CUTOFF_CODE = 20  # pérdidas con código > 20 ocurrieron después del 31/12/2020 (fecha de corte EUDR)
FOREST_THRESHOLD = int(os.environ.get("FOREST_THRESHOLD", 10))  # % de copa (definición FAO / EUDR)
MIN_ALERT_HA = 0.5  # unidad mínima de bosque según la FAO
EARTH_R = 6_371_007.2  # radio auténtico (m)

os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("GDAL_HTTP_MULTIRANGE", "YES")
os.environ.setdefault("GDAL_HTTP_MERGE_CONSECUTIVE_RANGES", "YES")
os.environ.setdefault("VSI_CACHE", "TRUE")


def _tile_name(lat_top: int, lon_left: int) -> str:
    ns = f"{abs(lat_top):02d}{'N' if lat_top >= 0 else 'S'}"
    ew = f"{abs(lon_left):03d}{'E' if lon_left >= 0 else 'W'}"
    return f"{ns}_{ew}"


def _read_layer(layer: str, col0: int, row0: int, width: int, height: int) -> np.ndarray:
    """Lee un recorte en la grilla global de Hansen (origen -180, 80) cruzando tiles si hace falta."""
    out = np.zeros((height, width), dtype=np.uint8)
    lon_min = -180 + col0 * RES
    lat_max = 80 - row0 * RES
    lon_max = lon_min + width * RES
    lat_min = lat_max - height * RES
    jobs = []
    for lat_top in range(math.ceil(lat_max / 10) * 10, math.ceil(lat_min / 10) * 10 - 1, -10):
        for lon_left in range(math.floor(lon_min / 10) * 10, math.floor(lon_max / 10) * 10 + 1, 10):
            # índices de este tile en la grilla global
            t_col0 = round((lon_left + 180) / RES)
            t_row0 = round((80 - lat_top) / RES)
            c0, c1 = max(col0, t_col0), min(col0 + width, t_col0 + 40000)
            r0, r1 = max(row0, t_row0), min(row0 + height, t_row0 + 40000)
            if c0 < c1 and r0 < r1:
                jobs.append((lat_top, lon_left, t_col0, t_row0, c0, c1, r0, r1))

    def fetch(job):
        lat_top, lon_left, t_col0, t_row0, c0, c1, r0, r1 = job
        url = HANSEN_URL.format(v=HANSEN_VERSION, layer=layer, tile=_tile_name(lat_top, lon_left))
        win = rasterio.windows.Window(c0 - t_col0, r0 - t_row0, c1 - c0, r1 - r0)
        with rasterio.open(f"/vsicurl/{url}") as src:
            return job, src.read(1, window=win)

    with ThreadPoolExecutor(max_workers=4) as ex:
        for (_, _, _, _, c0, c1, r0, r1), data in ex.map(fetch, jobs):
            out[r0 - row0 : r1 - row0, c0 - col0 : c1 - col0] = data
    return out


def _row_area_ha(lat_top: float, height: int) -> np.ndarray:
    """Área real (ha) de un píxel en cada fila, según la latitud."""
    lats = lat_top - np.arange(height + 1) * RES
    s = np.sin(np.radians(lats))
    return (EARTH_R**2 * math.radians(RES) * (s[:-1] - s[1:])) / 10_000


def analyze(geom) -> dict:
    minx, miny, maxx, maxy = geom.bounds
    pad = 2 * RES
    col0 = math.floor((minx - pad + 180) / RES)
    row0 = math.floor((80 - (maxy + pad)) / RES)
    col1 = math.ceil((maxx + pad + 180) / RES)
    row1 = math.ceil((80 - (miny - pad)) / RES)
    width, height = col1 - col0, row1 - row0
    lon0, lat0 = -180 + col0 * RES, 80 - row0 * RES
    transform = Affine(RES, 0, lon0, 0, -RES, lat0)

    with ThreadPoolExecutor(max_workers=2) as ex:
        f_tc = ex.submit(_read_layer, "treecover2000", col0, row0, width, height)
        f_ly = ex.submit(_read_layer, "lossyear", col0, row0, width, height)
        treecover, lossyear = f_tc.result(), f_ly.result()

    inside = geometry_mask([mapping(geom)], (height, width), transform, invert=True, all_touched=False)
    px_ha = np.broadcast_to(_row_area_ha(lat0, height)[:, None], (height, width))

    forest2000 = inside & (treecover >= FOREST_THRESHOLD)
    lost_before = forest2000 & (lossyear >= 1) & (lossyear <= CUTOFF_CODE)
    forest2020 = forest2000 & ~lost_before
    lost_after = forest2020 & (lossyear > CUTOFF_CODE)

    def ha(mask):
        return float(px_ha[mask].sum())

    loss_by_year = {
        str(2000 + c): round(ha(lost_after & (lossyear == c)), 2) for c in range(CUTOFF_CODE + 1, LAST_YEAR - 2000 + 1)
    }
    loss_hist = {str(2000 + c): round(ha(forest2000 & (lossyear == c)), 2) for c in range(1, LAST_YEAR - 2000 + 1)}

    # Polígonos de pérdida post-2020, agrupados por año
    features = []
    if lost_after.any():
        by_year: dict[int, list] = {}
        codes = np.where(lost_after, lossyear, 0).astype(np.uint8)
        for g, v in shapes(codes, mask=codes > 0, transform=transform, connectivity=8):
            by_year.setdefault(int(v), []).append(shape(g))
        for code, polys in sorted(by_year.items()):
            merged = unary_union(polys).simplify(RES / 4, preserve_topology=True)
            features.append(
                {
                    "type": "Feature",
                    "properties": {"year": 2000 + code, "ha": loss_by_year[str(2000 + code)]},
                    "geometry": mapping(merged),
                }
            )

    total_ha = ha(inside)
    f2020 = ha(forest2020)
    after = ha(lost_after)
    if after >= MIN_ALERT_HA:
        status = "alerta"
    elif f2020 < MIN_ALERT_HA:
        status = "sin_bosque"
    else:
        status = "ok"

    return {
        "status": status,
        "area_ha": round(total_ha, 2),
        "forest2000_ha": round(ha(forest2000), 2),
        "forest2020_ha": round(f2020, 2),
        "forest2020_pct": round(100 * f2020 / total_ha, 1) if total_ha else 0,
        "loss_before_cutoff_ha": round(ha(lost_before), 2),
        "loss_after_cutoff_ha": round(after, 2),
        "loss_after_by_year": loss_by_year,
        "loss_history": loss_hist,
        "loss_geojson": {"type": "FeatureCollection", "features": features},
        "params": {
            "dataset": f"Hansen/UMD/Google {HANSEN_VERSION}",
            "forest_threshold_pct": FOREST_THRESHOLD,
            "cutoff": "2020-12-31",
            "min_alert_ha": MIN_ALERT_HA,
            "last_year": LAST_YEAR,
        },
    }
