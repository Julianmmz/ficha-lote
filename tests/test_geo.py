import json

import pytest

from app.geo import GeometryError, area_ha, parse_geometry

SQUARE = [[-60.62, -33.88], [-60.60, -33.88], [-60.60, -33.90], [-60.62, -33.90], [-60.62, -33.88]]


def test_geojson_feature_collection():
    fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [SQUARE]}}]}
    g = parse_geometry(fc)
    assert g.geom_type == "Polygon"
    assert 400 < area_ha(g) < 420  # ~1,85 km × 2,22 km


def test_geojson_as_text():
    g = parse_geometry(json.dumps({"type": "Polygon", "coordinates": [SQUARE]}))
    assert g.is_valid


def test_kml_with_hole():
    outer = " ".join(f"{x},{y},0" for x, y in SQUARE)
    hole = "-60.615,-33.885 -60.605,-33.885 -60.605,-33.895 -60.615,-33.895 -60.615,-33.885"
    kml = f"""<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Placemark><Polygon>
    <outerBoundaryIs><LinearRing><coordinates>{outer}</coordinates></LinearRing></outerBoundaryIs>
    <innerBoundaryIs><LinearRing><coordinates>{hole}</coordinates></LinearRing></innerBoundaryIs>
    </Polygon></Placemark></kml>"""
    g = parse_geometry(kml, "lote.kml")
    assert len(g.interiors) == 1
    assert area_ha(g) < area_ha(parse_geometry({"type": "Polygon", "coordinates": [SQUARE]}))


@pytest.mark.parametrize(
    "payload,msg",
    [
        ({"type": "Point", "coordinates": [0, 0]}, "ningún polígono"),
        ({"type": "Polygon", "coordinates": [[[0, 0], [0.00001, 0], [0, 0.00001], [0, 0]]]}, "demasiado chico"),
        ({"type": "Polygon", "coordinates": [[[-62, -30], [-61, -30], [-61, -31], [-62, -31], [-62, -30]]]}, "máximo"),
        ("esto no es un archivo", "ni KML"),
    ],
)
def test_invalid_inputs(payload, msg):
    with pytest.raises(GeometryError, match=msg):
        parse_geometry(payload)


def test_self_intersecting_polygon_is_repaired():
    bowtie = [[-60.62, -33.88], [-60.60, -33.90], [-60.60, -33.88], [-60.62, -33.90], [-60.62, -33.88]]
    g = parse_geometry({"type": "Polygon", "coordinates": [bowtie]})
    assert g.is_valid and area_ha(g) > 0
