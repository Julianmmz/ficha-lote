import math

import numpy as np
from shapely.geometry import box

from app import forest
from app.geo import area_ha


def test_tile_name():
    assert forest._tile_name(-20, -70) == "20S_070W"
    assert forest._tile_name(0, 0) == "00N_000E"
    assert forest._tile_name(10, 30) == "10N_030E"


def test_pixel_areas_match_geodesic_area():
    rows = round(1 / forest.RES)
    cols = round(1 / forest.RES)
    total = forest._row_area_ha(-30.0, rows).sum() * cols
    assert math.isclose(total, area_ha(box(-61, -31, -60, -30)), rel_tol=2e-3)


def fake_layers(monkeypatch, treecover_value, lossyear_fn):
    def fake_read(layer, col0, row0, width, height):
        if layer == "treecover2000":
            return np.full((height, width), treecover_value, np.uint8)
        a = np.zeros((height, width), np.uint8)
        lossyear_fn(a)
        return a

    monkeypatch.setattr(forest, "_read_layer", fake_read)


LOTE = box(-63.07, -25.19, -63.06, -25.18)  # ~110 ha


def test_bosque_sin_perdida(monkeypatch):
    fake_layers(monkeypatch, 80, lambda a: None)
    r = forest.analyze(LOTE)
    assert r["status"] == "ok" and r["loss_after_cutoff_ha"] == 0
    assert math.isclose(r["forest2020_ha"], r["area_ha"], rel_tol=1e-6)


def test_desmonte_2023_dispara_alerta(monkeypatch):
    def loss(a):
        a[: a.shape[0] // 2, :] = 23  # mitad norte desmontada en 2023

    fake_layers(monkeypatch, 80, loss)
    r = forest.analyze(LOTE)
    assert r["status"] == "alerta"
    assert r["loss_after_by_year"]["2023"] > 0.4 * r["area_ha"]
    assert r["loss_geojson"]["features"][0]["properties"]["year"] == 2023


def test_desmonte_anterior_al_corte_no_alerta(monkeypatch):
    def loss(a):
        a[:, :] = 15  # todo desmontado en 2015

    fake_layers(monkeypatch, 80, loss)
    r = forest.analyze(LOTE)
    assert r["status"] == "sin_bosque" and r["loss_before_cutoff_ha"] > 0


def test_campo_agricola_sin_bosque(monkeypatch):
    fake_layers(monkeypatch, 0, lambda a: None)
    assert forest.analyze(LOTE)["status"] == "sin_bosque"
