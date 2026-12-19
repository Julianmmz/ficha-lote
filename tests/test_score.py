from app.score import score

HIST = {"indicators": {"campaigns": 5, "peak_mean": 0.9, "green_cover_pct": 80, "double_crop_pct": 100, "peak_trend_per_year": 0.02}}
SOIL = {"om_pct": 4.0, "properties": {"phh2o": {"value": 6.5}, "cec": {"value": 25}}}


def test_lote_ideal_da_100():
    s = score(HIST, SOIL)
    assert s["applies"] and s["total"] == 100 and s["label"] == "Muy bueno"
    assert sum(p["weight"] for p in s["parts"].values()) == 100


def test_sin_campanas_no_aplica():
    assert not score({"indicators": {"campaigns": 0}}, SOIL)["applies"]
    assert not score({"indicators": {"campaigns": 1}}, SOIL)["applies"]
    assert not score(None, None)["applies"]


def test_sin_suelo_redistribuye_pesos():
    s = score(HIST, {"error": "fuera de cobertura"})
    assert "suelo" in s["missing"]
    assert sum(p["weight"] for p in s["parts"].values()) in (99, 100, 101)


def test_valores_recortados_entre_0_y_100():
    bad = {"indicators": {"campaigns": 3, "peak_mean": 0.3, "green_cover_pct": 0, "double_crop_pct": 0, "peak_trend_per_year": -0.5}}
    s = score(bad, {"om_pct": 0.1, "properties": {"phh2o": {"value": 10}, "cec": {"value": 1}}})
    assert s["total"] == 0 and all(p["value"] == 0 for p in s["parts"].values())
