"""Puntaje del lote (0–100): índice comparativo de productividad, manejo, tendencia y suelo.

No es una tasación: resume en un número lo que muestran el NDVI y SoilGrids, con reglas simples y
visibles para que cualquiera pueda discutirlas. Cada componente se normaliza a 0–100.
"""
from __future__ import annotations

WEIGHTS = {"productividad": 35, "manejo": 25, "suelo": 25, "tendencia": 15}


def _lin(x: float, lo: float, hi: float) -> float:
    """0 en lo, 100 en hi, recortado."""
    return max(0.0, min(100.0, (x - lo) / (hi - lo) * 100))


def score(history: dict | None, soil: dict | None) -> dict:
    ind = (history or {}).get("indicators") or {}
    n = ind.get("campaigns") or 0
    if n < 2:
        reason = ("No se detectaron campañas agrícolas: el puntaje aplica solo a lotes en producción." if n == 0
                  else "Hay una sola campaña agrícola: hacen falta al menos dos para evaluar el lote.")
        return {"applies": False, "reason": reason}

    parts = {}
    # Productividad: NDVI pico de verano promedio (0,60 = pobre … 0,90 = excelente)
    parts["productividad"] = {
        "value": _lin(ind["peak_mean"], 0.60, 0.90),
        "detail": f"NDVI pico promedio {ind['peak_mean']:.2f}".replace(".", ","),
    }
    # Manejo: meses con cobertura verde (protege el suelo) y frecuencia de doble cultivo
    green, double = ind.get("green_cover_pct") or 0, ind.get("double_crop_pct") or 0
    parts["manejo"] = {
        "value": 0.7 * _lin(green, 30, 80) + 0.3 * double,
        "detail": f"{green:.0f} % de meses con cobertura verde, doble cultivo en {double:.0f} % de las campañas",
    }
    # Tendencia: cambio anual del pico (−0,02/año = 0 · estable = 50 · +0,02/año = 100)
    trend = ind.get("peak_trend_per_year")
    if trend is not None:
        parts["tendencia"] = {
            "value": _lin(trend, -0.02, 0.02),
            "detail": ("estable" if abs(trend) < 0.005 else ("mejora" if trend > 0 else "empeora"))
            + f" ({trend:+.3f} por año)".replace(".", ","),
        }
    # Suelo: materia orgánica, pH cercano a 6,5 y CIC
    if soil and not soil.get("error"):
        p = soil["properties"]
        sub = [_lin(soil["om_pct"], 1.0, 4.0)]
        if "phh2o" in p:
            sub.append(max(0.0, 100 - abs(p["phh2o"]["value"] - 6.5) * 50))  # ±2 unidades = 0
        if "cec" in p:
            sub.append(_lin(p["cec"]["value"], 8, 25))
        parts["suelo"] = {
            "value": sum(sub) / len(sub),
            "detail": f"MO {soil['om_pct']:.1f} %".replace(".", ",")
            + (f", pH {p['phh2o']['value']:.1f}".replace(".", ",") if "phh2o" in p else "")
            + (f", CIC {p['cec']['value']:.0f}" if "cec" in p else ""),
        }

    wsum = sum(WEIGHTS[k] for k in parts)
    total = sum(parts[k]["value"] * WEIGHTS[k] for k in parts) / wsum
    for k, v in parts.items():
        v["value"] = round(v["value"])
        v["weight"] = round(100 * WEIGHTS[k] / wsum)
    if total >= 75:
        label = "Muy bueno"
    elif total >= 60:
        label = "Bueno"
    elif total >= 45:
        label = "Regular"
    else:
        label = "Bajo"
    return {
        "applies": True,
        "total": round(total),
        "label": label,
        "parts": parts,
        "missing": [k for k in WEIGHTS if k not in parts],
    }
