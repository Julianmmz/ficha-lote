"""Propiedades del suelo (0–30 cm) desde SoilGrids 2.0 (ISRIC), 250 m.

SoilGrids publica cada capa como un VRT global de ~6 MB. Para no bajarlo en cada consulta, se usa
un índice compacto de los tiles que cubren Argentina (app/soilgrids_index_ar.json) y se leen solo los
tiles que tocan el lote, cada uno con su propia georreferencia.

Son estimaciones de un modelo (Quantile Random Forest sobre perfiles y covariables), no análisis de
laboratorio: sirven para caracterizar y comparar, no para fertilizar.
"""
from __future__ import annotations

import json
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.transform import Affine
from rasterio.warp import transform_geom
from rasterio.windows import Window, from_bounds
from shapely.geometry import mapping, shape

BASE = "https://files.isric.org/soilgrids/latest/data"
DEPTHS = [("0-5cm", 5), ("5-15cm", 10), ("15-30cm", 15)]
# variable: (factor para pasar a la unidad mostrada, unidad)
VARS = {
    "soc": (0.1, "g/kg"),  # carbono orgánico (dg/kg)
    "phh2o": (0.1, ""),  # pH en agua (pH × 10)
    "clay": (0.1, "%"),  # g/kg → %
    "sand": (0.1, "%"),
    "silt": (0.1, "%"),
    "nitrogen": (0.01, "g/kg"),  # cg/kg
    "cec": (0.1, "cmol(+)/kg"),  # mmol(c)/kg
}
_INDEX = json.loads((Path(__file__).parent / "soilgrids_index_ar.json").read_text())
_POOL = ThreadPoolExecutor(max_workers=12)


def _candidate_tiles(var: str, geom_igh) -> list[str]:
    """Tiles de una variable que tocan el lote. Cada variable tiene su propia grilla de tiles."""
    idx = _INDEX["vars"][var]
    T = Affine(*idx["transform"])
    minx, miny, maxx, maxy = geom_igh.bounds
    c0, r0 = ~T * (minx, maxy)
    c1, r1 = ~T * (maxx, miny)
    m = 2
    return [
        name
        for name, (x, y, w, h) in idx["tiles"].items()
        if x - m < c1 and x + w + m > c0 and y - m < r1 and y + h + m > r0
    ]


def _read(var: str, depth: str, geom_igh) -> np.ndarray:
    """Valores (sin convertir) de los píxeles del lote para una capa y profundidad."""
    vals = []
    tiles = _candidate_tiles(var, geom_igh)
    for t in tiles:
        url = f"/vsicurl/{BASE}/{var}/{var}_{depth}_mean/{t}.tif"
        try:
            with rasterio.open(url) as src:
                b = src.bounds
                gx0, gy0, gx1, gy1 = geom_igh.bounds
                if gx1 < b.left or gx0 > b.right or gy1 < b.bottom or gy0 > b.top:
                    continue
                fw = from_bounds(gx0, gy0, gx1, gy1, src.transform)
                c0, r0 = int(np.floor(fw.col_off)), int(np.floor(fw.row_off))
                win = Window(c0, r0, int(np.ceil(fw.col_off + fw.width)) - c0 + 1, int(np.ceil(fw.row_off + fw.height)) - r0 + 1)
                with warnings.catch_warnings():  # lectura parcialmente fuera del tile: aviso inofensivo
                    warnings.simplefilter("ignore", rasterio.errors.NotGeoreferencedWarning)
                    arr = src.read(1, window=win, boundless=True, fill_value=src.nodata)
                tr = src.window_transform(win)
                inside = geometry_mask([mapping(geom_igh)], arr.shape, tr, invert=True, all_touched=True)
                if not inside.any():  # lote más chico que un píxel: tomar el del centroide
                    c = geom_igh.centroid
                    col, row = ~tr * (c.x, c.y)
                    r, k = int(row), int(col)
                    if 0 <= r < arr.shape[0] and 0 <= k < arr.shape[1]:
                        inside[r, k] = True
                v = arr[inside]
                vals.append(v[v != src.nodata])
        except rasterio.errors.RasterioIOError:
            continue  # tile inexistente para esta capa (p. ej. agua)
    return np.concatenate(vals) if vals else np.array([])


def texture_class(clay: float, sand: float, silt: float) -> str:
    """Clase textural USDA, en español."""
    if silt + 1.5 * clay < 15:
        return "Arenoso"
    if silt + 1.5 * clay < 30:
        return "Arenoso franco"
    if (7 <= clay < 20 and sand > 52 and silt + 2 * clay >= 30) or (clay < 7 and silt < 50 and silt + 2 * clay >= 30):
        return "Franco arenoso"
    if 7 <= clay < 27 and 28 <= silt < 50 and sand <= 52:
        return "Franco"
    if (silt >= 50 and 12 <= clay < 27) or (50 <= silt < 80 and clay < 12):
        return "Franco limoso"
    if silt >= 80 and clay < 12:
        return "Limoso"
    if 20 <= clay < 35 and silt < 28 and sand > 45:
        return "Franco arcillo arenoso"
    if 27 <= clay < 40 and 20 < sand <= 45:
        return "Franco arcilloso"
    if 27 <= clay < 40 and sand <= 20:
        return "Franco arcillo limoso"
    if clay >= 35 and sand > 45:
        return "Arcillo arenoso"
    if clay >= 40 and silt >= 40:
        return "Arcillo limoso"
    return "Arcilloso"


def _level(value, cuts, labels):
    for c, lab in zip(cuts, labels):
        if value < c:
            return lab
    return labels[-1]


def soil(geom_ll) -> dict:
    geom_igh = shape(transform_geom("EPSG:4326", _INDEX["crs"], mapping(geom_ll)))
    if not _candidate_tiles("soc", geom_igh):
        raise RuntimeError("Los datos de suelo están disponibles solo para lotes en Argentina")

    jobs = {(v, d): _POOL.submit(_read, v, d, geom_igh) for v in VARS for d, _ in DEPTHS}
    props, by_depth = {}, {}
    for v, (factor, unit) in VARS.items():
        acc, wsum, layers = 0.0, 0, {}
        for d, w in DEPTHS:
            arr = jobs[(v, d)].result()
            if arr.size:
                m = float(arr.mean()) * factor
                layers[d] = round(m, 2)
                acc += m * w
                wsum += w
        if wsum:
            props[v] = {"value": round(acc / wsum, 2), "unit": unit}
            by_depth[v] = layers
    if "soc" not in props:
        raise RuntimeError("SoilGrids no tiene datos para este lote (¿agua o zona urbana?)")

    soc = props["soc"]["value"]
    om = soc * 1.724 / 10  # materia orgánica (%) por el factor de Van Bemmelen
    ph = props.get("phh2o", {}).get("value")
    clay, sand, silt = (props.get(k, {}).get("value") for k in ("clay", "sand", "silt"))
    total = (clay or 0) + (sand or 0) + (silt or 0)
    texture = texture_class(clay * 100 / total, sand * 100 / total, silt * 100 / total) if total else None
    cn = soc / props["nitrogen"]["value"] if props.get("nitrogen", {}).get("value") else None

    interp = {
        "om": _level(om, [2, 3.5], ["Baja", "Media", "Alta"]),
        "ph": None if ph is None else _level(ph, [5.5, 6.5, 7.5, 8.5], ["Ácido", "Ligeramente ácido", "Neutro", "Alcalino", "Fuertemente alcalino"]),
        "cec": None if "cec" not in props else _level(props["cec"]["value"], [10, 25], ["Baja", "Media", "Alta"]),
    }
    return {
        "depth": "0–30 cm (promedio ponderado)",
        "properties": props,
        "by_depth": by_depth,
        "om_pct": round(om, 2),
        "cn_ratio": round(cn, 1) if cn else None,
        "texture": texture,
        "interpretation": interp,
        "source": "SoilGrids 2.0 (ISRIC), 250 m",
    }
