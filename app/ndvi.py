"""Historia productiva del lote: serie mensual de NDVI (Sentinel-2), rotación probable y ambientes.

Por cada mes se elige la escena con menos nubes *sobre el lote* (banda SCL), se calcula el NDVI
de los píxeles limpios y se guarda, por campaña (julio-junio), el NDVI máximo de cada píxel para
armar el mapa de ambientes (zonas de productividad relativa).
"""
from __future__ import annotations

import base64
import io
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.warp import transform as warp_transform
from rasterio.warp import transform_geom
from rasterio.windows import Window, from_bounds
from shapely.geometry import mapping, shape

from .sentinel import BAD_SCL, BUCKET, _list_scenes, _scene_date
import mgrs

START = date(2019, 1, 1)
MAX_CLOUD = 0.25  # si ningún candidato del mes baja de esto, el mes queda vacío
MAX_PX = 500  # lado máximo de la grilla de análisis (se usan overviews si el lote es grande)
POOL = ThreadPoolExecutor(max_workers=24)

# Colores de ambientes: secuencial de un solo tono (baja → alta productividad)
ZONE_COLORS = {1: (199, 233, 192), 2: (116, 196, 118), 3: (35, 139, 69)}
ZONE_NAMES = {1: "Baja", 2: "Media", 3: "Alta"}


class _Grid:
    """Grilla común (UTM del tile) para que todos los meses se alineen píxel a píxel."""

    def __init__(self, sample_prefix: str, geom_ll):
        with rasterio.open(f"/vsicurl/{BUCKET}/{sample_prefix}/B04.tif") as src:
            self.crs = src.crs
            g = shape(transform_geom("EPSG:4326", src.crs, mapping(geom_ll)))
            win = from_bounds(*g.bounds, src.transform)
            win = Window(int(win.col_off), int(win.row_off), int(np.ceil(win.width)) + 1, int(np.ceil(win.height)) + 1)
            self.window = win
            self.transform10 = src.window_transform(win)
        scale = min(1.0, MAX_PX / max(win.width, win.height))
        self.shape = (max(2, int(win.height * scale)), max(2, int(win.width * scale)))
        sx, sy = win.width / self.shape[1], win.height / self.shape[0]
        self.transform = self.transform10 * rasterio.Affine.scale(sx, sy)
        self.mask = geometry_mask([mapping(g)], self.shape, self.transform, invert=True)
        self.geom_utm = g

    def read(self, prefix: str, band: str, resampling=Resampling.average) -> np.ndarray:
        url = f"/vsicurl/{BUCKET}/{prefix}/{band}.tif"
        with rasterio.open(url) as src:
            f = src.width / 10980  # 1 para 10 m, 0,5 para 20 m (SCL)
            w = Window(self.window.col_off * f, self.window.row_off * f, self.window.width * f, self.window.height * f)
            return src.read(1, window=w, out_shape=self.shape, boundless=True, fill_value=0, resampling=resampling)

    def corners_lonlat(self):
        h, w = self.shape
        xs, ys = [], []
        for c, r in ((0, 0), (w, 0), (w, h), (0, h)):
            x, y = self.transform * (c, r)
            xs.append(x)
            ys.append(y)
        lon, lat = warp_transform(self.crs, "EPSG:4326", xs, ys)
        return [[round(a, 6), round(b, 6)] for a, b in zip(lon, lat)]


def _months(start: date, end: date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def _dedupe(prefixes):
    """Una escena por fecha (el bucket a veces tiene reprocesamientos _0_ y _1_)."""
    by_date = {}
    for p in sorted(prefixes):
        by_date[_scene_date(p)] = p
    return [by_date[d] for d in sorted(by_date)]


def _spread(items, k):
    if len(items) <= k:
        return items
    idx = np.linspace(0, len(items) - 1, k).round().astype(int)
    return [items[i] for i in dict.fromkeys(idx)]


def _boa_offset(prefix: str) -> int:
    """Desde el processing baseline 04.00 (2022) la ESA suma 1000 a la reflectancia. En este bucket
    suele venir ya corregido (earthsearch:boa_offset_applied = True); solo se resta si no lo está."""
    name = prefix.rsplit("/", 1)[-1]
    try:
        with urllib.request.urlopen(f"{BUCKET}/{prefix}/{name}.json", timeout=20) as r:
            props = json.load(r)["properties"]
    except Exception:
        return 0
    if props.get("earthsearch:boa_offset_applied", True):
        return 0
    baseline = float(props.get("s2:processing_baseline", "0") or 0)
    return 1000 if baseline >= 4.0 else 0


def _bad_fraction(grid: _Grid, prefix: str) -> float:
    try:
        scl = grid.read(prefix, "SCL", Resampling.nearest)
    except Exception:
        return 1.0
    return float(np.isin(scl[grid.mask], BAD_SCL).mean())


def _month_ndvi(grid: _Grid, candidates: list[str]):
    """Prueba candidatos en tandas de 3 hasta encontrar uno limpio sobre el lote."""
    best = None
    for i in range(0, len(candidates), 3):
        batch = candidates[i : i + 3]
        fracs = list(POOL.map(lambda p: (p, _bad_fraction(grid, p)), batch))
        for p, f in fracs:
            if best is None or f < best[1]:
                best = (p, f)
        if best[1] <= 0.05:
            break
    if best is None or best[1] > MAX_CLOUD:
        return None
    p = best[0]
    f_red = POOL.submit(grid.read, p, "B04")
    f_nir = POOL.submit(grid.read, p, "B08")
    f_scl = POOL.submit(grid.read, p, "SCL", Resampling.nearest)
    f_off = POOL.submit(_boa_offset, p)
    red, nir, scl, off = f_red.result(), f_nir.result(), f_scl.result(), f_off.result()
    raw_ok = (red > off) & (nir > off)  # descarta bordes de pasada (0 = sin dato)
    red = red.astype(np.float32) - off
    nir = nir.astype(np.float32) - off
    ok = grid.mask & ~np.isin(scl, BAD_SCL) & raw_ok
    ndvi = np.full(grid.shape, np.nan, dtype=np.float32)
    ndvi[ok] = np.clip((nir[ok] - red[ok]) / (nir[ok] + red[ok]), -1, 1)
    vals = ndvi[ok]
    if vals.size < 5:
        return None
    return {
        "date": _scene_date(p).isoformat(),
        "ndvi": round(float(np.median(vals)), 3),
        "p10": round(float(np.percentile(vals, 10)), 3),
        "p90": round(float(np.percentile(vals, 90)), 3),
        "clear_pct": round(100 * (1 - best[1]), 1),
        # solo los meses de verano se usan para los ambientes: el resto no se guarda (ahorra memoria)
        "_raster": ndvi if _scene_date(p).month in (12, 1, 2, 3, 4) else None,
    }


# ---------------------------------------------------------------- interpretación

def _campaign_of(d: date) -> str:
    y = d.year if d.month >= 7 else d.year - 1
    return f"{y}/{str(y + 1)[-2:]}"


def _classify(curve: dict[int, float]) -> dict:
    """Heurística de cultivo para una campaña. curve: índice de mes (0 = julio ... 11 = junio) → NDVI."""
    get = lambda idxs: [curve[i] for i in idxs if i in curve]
    winter = get([1, 2, 3, 4])  # ago-nov
    summer = get([5, 6, 7, 8, 9])  # dic-abr
    allv = list(curve.values())
    out = {"winter": False, "label": "Sin datos suficientes", "peak_month": None, "peak_ndvi": None}
    if len(allv) < 7 or not summer:
        return out
    low_months = sum(v < 0.3 for v in allv)
    # un cultivo anual deja el suelo descubierto en algún momento (barbecho, siembra, cosecha):
    # en la Pampa el NDVI baja a ~0,2; un monte chaqueño en sequía no baja de ~0,33
    out["permanent"] = False
    if min(allv) >= 0.3:
        out["permanent"] = True
        out["label"] = "Vegetación permanente (monte o pastura)"
        out["peak_ndvi"] = round(max(allv), 2)
        return out
    w_peak = max(winter) if winter else 0
    # fina: pico invernal claro y caída posterior (cosecha en nov-dic)
    after_w = get([4, 5])
    out["winter"] = w_peak >= 0.55 and (not after_w or min(after_w) < w_peak - 0.2)
    s_idx = max((i for i in (5, 6, 7, 8, 9) if i in curve), key=lambda i: curve[i])
    s_peak = curve[s_idx]
    out["peak_month"] = ["jul", "ago", "sep", "oct", "nov", "dic", "ene", "feb", "mar", "abr", "may", "jun"][s_idx]
    out["peak_ndvi"] = round(s_peak, 2)
    if s_peak < 0.55:
        out["label"] = "Fina sola / sin cultivo de verano claro" if out["winter"] else "Sin cultivo de verano claro"
    elif s_idx in (5, 6):
        out["label"] = "Maíz temprano (probable)"
    elif out["winter"]:
        out["label"] = "Fina + cultivo de 2da (probable trigo/soja 2da)"
    elif s_idx == 7:
        out["label"] = "Soja de 1ra o maíz tardío (probable)"
    else:
        out["label"] = "Cultivo de verano tardío (probable soja/maíz tardío)"
    out["bare_months"] = low_months
    return out


def _zones(grid: _Grid, peaks: list[np.ndarray]):
    """Ambientes: promedio del NDVI pico relativo (píxel / mediana del lote) a lo largo de las campañas."""
    rel = []
    for pk in peaks:
        v = pk[grid.mask & np.isfinite(pk)]
        if v.size < 10 or np.median(v) < 0.4:
            continue
        rel.append(pk / np.median(v))
    if len(rel) < 2:
        return None
    with np.errstate(all="ignore"), __import__("warnings").catch_warnings():
        __import__("warnings").simplefilter("ignore", RuntimeWarning)
        idx = np.nanmean(np.stack(rel), axis=0)
    valid = grid.mask & np.isfinite(idx)
    zone = np.zeros(grid.shape, np.uint8)
    zone[valid & (idx < 0.93)] = 1
    zone[valid & (idx >= 0.93) & (idx <= 1.07)] = 2
    zone[valid & (idx > 1.07)] = 3
    total = valid.sum()
    pct = {ZONE_NAMES[z]: round(100 * float((zone == z).sum()) / total, 1) for z in (1, 2, 3)}

    rgba = np.zeros((*grid.shape, 4), np.uint8)
    for z, col in ZONE_COLORS.items():
        rgba[zone == z] = (*col, 200)
    im = Image.fromarray(rgba, "RGBA")
    if max(im.size) < 400:  # agrandar sin suavizar para que no se vea borroso en el mapa
        k = int(np.ceil(400 / max(im.size)))
        im = im.resize((im.width * k, im.height * k), Image.NEAREST)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return {
        "image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
        "coordinates": grid.corners_lonlat(),
        "pct": pct,
        "campaigns_used": len(rel),
        "cv_pct": round(100 * float(np.nanstd(idx[valid])), 1),
    }


def history(geom_ll, end: date | None = None) -> dict:
    end = end or date.today()
    c = geom_ll.centroid
    tile = mgrs.MGRS().toMGRS(c.y, c.x, MGRSPrecision=0)
    months = list(_months(START, end))
    listings = list(POOL.map(lambda ym: _list_scenes(tile, *ym), months))
    sample = next((p for lst in reversed(listings) for p in lst), None)
    if sample is None:
        raise RuntimeError("No hay imágenes Sentinel-2 para esta zona")
    grid = _Grid(sample, geom_ll)

    jobs = [(ym, _spread(_dedupe(lst), 9)) for ym, lst in zip(months, listings) if lst]
    series, peaks_by_campaign = [], {}
    # meses en paralelo (cada uno usa POOL por dentro); cada resultado se procesa apenas llega
    # para no acumular en memoria las grillas de todos los meses
    with ThreadPoolExecutor(max_workers=6) as ex:
        for fut in as_completed([ex.submit(_month_ndvi, grid, cands) for _, cands in jobs]):
            r = fut.result()
            if not r:
                continue
            raster = r.pop("_raster")
            series.append(r)
            if raster is not None:  # pico de verano por píxel
                camp = _campaign_of(date.fromisoformat(r["date"]))
                prev = peaks_by_campaign.get(camp)
                peaks_by_campaign[camp] = raster if prev is None else np.fmax(prev, raster)
    series.sort(key=lambda s: s["date"])

    # campañas
    campaigns = {}
    for s in series:
        d = date.fromisoformat(s["date"])
        idx = (d.month - 7) % 12
        campaigns.setdefault(_campaign_of(d), {})[idx] = s["ndvi"]
    camp_list = []
    for name in sorted(campaigns):
        info = _classify(campaigns[name])
        info["campaign"] = name
        info["months"] = len(campaigns[name])
        info["land_use_change"] = False
        camp_list.append(info)
    # cambio de uso: de vegetación permanente a agricultura anual
    known = [c for c in camp_list if c["label"] != "Sin datos suficientes"]
    for prev, cur in zip(known, known[1:]):
        if prev.get("permanent") and not cur.get("permanent") and cur["peak_ndvi"] is not None:
            cur["land_use_change"] = True

    # indicadores
    full = [c for c in camp_list if c["months"] >= 9 and c["peak_ndvi"] is not None and not c.get("permanent")]
    peaks = [c["peak_ndvi"] for c in full]
    trend = None
    if len(peaks) >= 3:
        trend = round(float(np.polyfit(np.arange(len(peaks)), peaks, 1)[0]), 3)
    # cobertura verde: solo meses de campañas agrícolas (en monte siempre sería ~100 %)
    ag = {c["campaign"] for c in full}
    green = [s["ndvi"] >= 0.4 for s in series if _campaign_of(date.fromisoformat(s["date"])) in ag]
    indicators = {
        "peak_mean": round(float(np.mean(peaks)), 2) if peaks else None,
        "peak_trend_per_year": trend,
        "green_cover_pct": round(100 * sum(green) / len(green), 0) if green else None,
        "double_crop_pct": round(100 * sum(c["winter"] for c in full) / len(full), 0) if full else None,
        "campaigns": len(full),
        "permanent_campaigns": sum(1 for c in camp_list if c.get("permanent") and c["months"] >= 9),
        "land_use_change": next((c["campaign"] for c in camp_list if c["land_use_change"]), None),
    }

    return {
        "tile": tile,
        "series": series,
        "campaigns": camp_list,
        "indicators": indicators,
        # ambientes: solo campañas agrícolas (en monte o pastura el "pico" no mide productividad)
        "zones": _zones(grid, [peaks_by_campaign[c["campaign"]] for c in camp_list
                               if c["campaign"] in peaks_by_campaign and c["label"] != "Sin datos suficientes"
                               and not c.get("permanent")]),
        "grid_px": list(grid.shape),
    }
