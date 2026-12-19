"""Curvas sintéticas por campaña: índice 0 = julio … 11 = junio."""
from app.ndvi import _campaign_of, _classify
from datetime import date


def curve(values):
    return dict(enumerate(values))


#            jul  ago  sep  oct  nov  dic  ene  feb  mar  abr  may  jun
SOJA_1RA = [0.2, 0.2, 0.2, 0.2, 0.2, 0.35, 0.7, 0.9, 0.7, 0.3, 0.2, 0.2]
MAIZ_TEMP = [0.2, 0.2, 0.2, 0.3, 0.5, 0.85, 0.9, 0.6, 0.4, 0.3, 0.2, 0.2]
TRIGO_2DA = [0.3, 0.5, 0.75, 0.8, 0.5, 0.25, 0.5, 0.8, 0.85, 0.5, 0.25, 0.2]
MONTE = [0.55, 0.45, 0.4, 0.45, 0.6, 0.7, 0.75, 0.75, 0.72, 0.7, 0.65, 0.6]


def test_soja_de_primera():
    c = _classify(curve(SOJA_1RA))
    assert c["label"].startswith("Soja de 1ra") and not c["winter"] and c["peak_month"] == "feb"


def test_maiz_temprano():
    assert _classify(curve(MAIZ_TEMP))["label"].startswith("Maíz temprano")


def test_trigo_soja_segunda():
    c = _classify(curve(TRIGO_2DA))
    assert c["winter"] and "2da" in c["label"]


def test_monte_es_vegetacion_permanente():
    c = _classify(curve(MONTE))
    assert c["permanent"] and "permanente" in c["label"]


def test_pocos_datos():
    assert _classify(curve(SOJA_1RA[:5]))["label"] == "Sin datos suficientes"


def test_campaign_of():
    assert _campaign_of(date(2024, 7, 1)) == "2024/25"
    assert _campaign_of(date(2025, 6, 30)) == "2024/25"
