"""Lectura y validación de polígonos (GeoJSON o KML)."""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET

from pyproj import Geod
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
from shapely.validation import make_valid

GEOD = Geod(ellps="WGS84")
MAX_HA = 20_000  # límite para mantener el análisis rápido


class GeometryError(ValueError):
    pass


def _polygons_from_geojson(obj: dict) -> list:
    t = obj.get("type")
    if t == "FeatureCollection":
        return [g for f in obj.get("features", []) for g in _polygons_from_geojson(f)]
    if t == "Feature":
        return _polygons_from_geojson(obj.get("geometry") or {})
    if t in ("Polygon", "MultiPolygon"):
        return [shape(obj)]
    if t == "GeometryCollection":
        return [g for geom in obj.get("geometries", []) for g in _polygons_from_geojson(geom)]
    return []


def _polygons_from_kml(text: str) -> list:
    try:
        root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except ET.ParseError as e:
        raise GeometryError(f"KML inválido: {e}") from e
    polys = []
    for el in root.iter():
        if el.tag.split("}")[-1] != "Polygon":
            continue
        rings = {"outer": [], "inner": []}
        for child in el.iter():
            tag = child.tag.split("}")[-1]
            if tag in ("outerBoundaryIs", "innerBoundaryIs"):
                for c in child.iter():
                    if c.tag.split("}")[-1] == "coordinates" and c.text:
                        pts = []
                        for tok in c.text.split():
                            parts = tok.split(",")
                            if len(parts) >= 2:
                                pts.append((float(parts[0]), float(parts[1])))
                        rings["outer" if tag.startswith("outer") else "inner"].append(pts)
        if rings["outer"]:
            polys.append(Polygon(rings["outer"][0], rings["inner"]))
    return polys


def parse_geometry(payload: str | dict, filename: str | None = None):
    """Devuelve un Polygon/MultiPolygon válido en WGS84."""
    if isinstance(payload, dict):
        polys = _polygons_from_geojson(payload)
    else:
        text = payload.strip()
        if (filename or "").lower().endswith(".kml") or text.startswith("<"):
            polys = _polygons_from_kml(text)
        else:
            try:
                polys = _polygons_from_geojson(json.loads(text))
            except json.JSONDecodeError as e:
                raise GeometryError("El archivo no es GeoJSON ni KML válido") from e
    if not polys:
        raise GeometryError("No se encontró ningún polígono en el archivo")

    geom = make_valid(unary_union(polys))
    if geom.geom_type == "GeometryCollection":
        geom = unary_union([g for g in geom.geoms if g.geom_type in ("Polygon", "MultiPolygon")])
    if not isinstance(geom, (Polygon, MultiPolygon)) or geom.is_empty:
        raise GeometryError("La geometría no es un polígono válido")

    minx, miny, maxx, maxy = geom.bounds
    if not (-180 <= minx <= 180 and -90 <= miny <= 90 and -180 <= maxx <= 180 and -90 <= maxy <= 90):
        raise GeometryError("Las coordenadas deben estar en grados (WGS84, lon/lat)")

    ha = area_ha(geom)
    if ha < 0.5:
        raise GeometryError("El lote es demasiado chico (mínimo 0,5 ha)")
    if ha > MAX_HA:
        raise GeometryError(f"El lote tiene {ha:,.0f} ha; el máximo es {MAX_HA:,} ha")
    return geom


def area_ha(geom) -> float:
    # pyproj suma los anillos con signo: el borde va antihorario y los agujeros horario
    polys = [geom] if geom.geom_type == "Polygon" else list(geom.geoms)
    return sum(GEOD.geometry_area_perimeter(orient(p, sign=1.0))[0] for p in polys) / 10_000


def to_geojson(geom) -> dict:
    return mapping(geom)
