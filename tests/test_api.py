"""Flujo completo de la API con las fuentes de datos simuladas (sin red)."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main

DEMO = json.loads((Path(__file__).resolve().parent.parent / "demo" / "pergamino.geojson").read_text())


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(main.forest, "analyze", lambda g: {
        "status": "sin_bosque", "area_ha": 27.2, "forest2000_ha": 0, "forest2020_ha": 0, "forest2020_pct": 0,
        "loss_before_cutoff_ha": 0, "loss_after_cutoff_ha": 0, "loss_after_by_year": {"2021": 0},
        "loss_history": {"2001": 0}, "loss_geojson": {"type": "FeatureCollection", "features": []},
        "params": {"dataset": "test", "forest_threshold_pct": 10, "cutoff": "2020-12-31", "min_alert_ha": 0.5, "last_year": 2025},
    })
    monkeypatch.setattr(main.sentinel, "best_scene", lambda *a, **k: None)
    monkeypatch.setattr(main.soil, "soil", lambda g: {
        "om_pct": 3.4, "texture": "Franco", "cn_ratio": 10.7, "properties": {"soc": {"value": 19.9, "unit": "g/kg"},
        "phh2o": {"value": 6.2, "unit": ""}, "cec": {"value": 23, "unit": "cmol(+)/kg"}, "clay": {"value": 27, "unit": "%"},
        "silt": {"value": 58, "unit": "%"}, "sand": {"value": 15, "unit": "%"}},
        "by_depth": {}, "interpretation": {"om": "Media", "ph": "Ligeramente ácido", "cec": "Media"},
    })
    monkeypatch.setattr(main.ndvi, "history", lambda g: {
        "series": [{"date": "2024-02-10", "ndvi": 0.9, "p10": 0.85, "p90": 0.93, "clear_pct": 100},
                   {"date": "2024-10-10", "ndvi": 0.2, "p10": 0.18, "p90": 0.25, "clear_pct": 100}],
        "campaigns": [{"campaign": "2023/24", "label": "Soja de 1ra o maíz tardío (probable)", "peak_month": "feb",
                       "peak_ndvi": 0.9, "winter": False, "months": 12, "land_use_change": False}],
        "indicators": {"campaigns": 3, "peak_mean": 0.9, "green_cover_pct": 50, "double_crop_pct": 0, "peak_trend_per_year": 0.0},
        "zones": None,
    })
    return TestClient(main.app)


def test_flujo_completo(client):
    r = client.post("/api/analyze", json={"geometry": DEMO, "name": "Test"})
    assert r.status_code == 200
    rid = r.json()["id"]
    assert r.json()["soil"]["texture"] == "Franco"

    h = client.post(f"/api/history/{rid}")
    assert h.status_code == 200 and h.json()["score"]["applies"]

    pdf = client.get(f"/api/report/{rid}.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_geometria_invalida(client):
    r = client.post("/api/analyze", json={"geometry": {"type": "Point", "coordinates": [0, 0]}})
    assert r.status_code == 422


def test_reporte_inexistente(client):
    assert client.get("/api/report/noexiste.pdf").status_code == 404


def test_parse_kml(client):
    kml = '<kml><Placemark><Polygon><outerBoundaryIs><LinearRing><coordinates>-60.62,-33.88 -60.60,-33.88 -60.60,-33.90 -60.62,-33.90 -60.62,-33.88</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark></kml>'
    r = client.post("/api/parse", files={"file": ("lote.kml", kml, "application/vnd.google-earth.kml+xml")})
    assert r.status_code == 200 and r.json()["area_ha"] > 400
