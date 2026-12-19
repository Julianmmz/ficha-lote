"""Informe PDF del chequeo."""
from __future__ import annotations

import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.graphics.shapes import Drawing, Line, PolyLine, Polygon as RLPolygon, String
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

STATUS = {
    "ok": ("SIN PÉRDIDA DE BOSQUE DETECTADA DESDE 2021", colors.HexColor("#15803d")),
    "sin_bosque": ("SIN BOSQUE EN 2020 · RIESGO BAJO", colors.HexColor("#15803d")),
    "alerta": ("ALERTA · PÉRDIDA DE BOSQUE POSTERIOR AL 31/12/2020", colors.HexColor("#b91c1c")),
}


def _fmt(x: float, d: int = 1) -> str:
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def build_pdf(name: str, result: dict) -> bytes:
    f = result["forest"]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"Ficha satelital - {name}")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=18, alignment=0, spaceAfter=2)
    small = ParagraphStyle("s", parent=ss["Normal"], fontSize=8, textColor=colors.HexColor("#555555"), leading=10)
    body = ParagraphStyle("b", parent=ss["Normal"], fontSize=9.5, leading=13)
    h2 = ParagraphStyle("h2", parent=ss["Heading3"], fontSize=11, spaceBefore=8, spaceAfter=4)

    label, color = STATUS[f["status"]]
    c = result["centroid"]
    el = [
        Paragraph("Ficha satelital del lote", h1),
        Paragraph(f"{name} · centroide {c[1]:.5f}, {c[0]:.5f} · generado {datetime.now():%d/%m/%Y %H:%M}", small),
        Spacer(1, 6),
    ]
    banner = Table([[Paragraph(f"<font color='white'><b>{label}</b></font>", body)]], colWidths=[doc.width])
    banner.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), color), ("TOPPADDING", (0, 0), (-1, -1), 7),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    el += [banner, Spacer(1, 8)]

    rows = [
        ["Superficie del lote", f"{_fmt(f['area_ha'])} ha"],
        ["Bosque al 31/12/2020", f"{_fmt(f['forest2020_ha'])} ha ({_fmt(f['forest2020_pct'])} %)"],
        ["Pérdida de bosque 2001–2020", f"{_fmt(f['loss_before_cutoff_ha'])} ha"],
        [f"Pérdida de bosque 2021–{f['params']['last_year']}", f"{_fmt(f['loss_after_cutoff_ha'])} ha"],
    ]
    rows += [[f"   · {y}", f"{_fmt(v)} ha"] for y, v in f["loss_after_by_year"].items() if v > 0]
    t = Table(rows, colWidths=[doc.width * 0.6, doc.width * 0.4])
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9.5), ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#dddddd")),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    el += [Paragraph("Resultados", h2), t]

    imgs = result.get("images", {})
    if imgs.get("before") or imgs.get("after_overlay"):
        el.append(Paragraph("Imágenes Sentinel-2 (color real)", h2))
        w = (doc.width - 6 * mm) / 2
        cells, caps = [], []
        for key, title in (("before", "Antes del corte"), ("after_overlay", "Actual (pérdida post-2020 en rojo)")):
            im = imgs.get(key)
            if im:
                pil_w, pil_h = im["size"]
                cells.append(Image(io.BytesIO(im["_jpeg"]), width=w, height=w * pil_h / pil_w))
                caps.append(Paragraph(f"{title} · {im['date']} · nubes sobre el lote {_fmt(im['cloud_pct'])} %", small))
            else:
                cells.append(Paragraph("Sin imagen disponible", small))
                caps.append("")
        it = Table([cells, caps], colWidths=[w + 3 * mm, w + 3 * mm])
        it.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        el.append(it)

    sc = result.get("score")
    if sc and sc.get("applies"):
        names = {"productividad": "Productividad", "manejo": "Manejo y cobertura", "suelo": "Suelo", "tendencia": "Tendencia"}
        rows = [[Paragraph(f"<b>{sc['total']}/100 · {sc['label']}</b>", body), "", ""]]
        rows += [[names[k], f"{p['value']}/100 (peso {p['weight']} %)", Paragraph(p["detail"], small)] for k, p in sc["parts"].items()]
        t = Table(rows, colWidths=[doc.width * 0.25, doc.width * 0.25, doc.width * 0.5])
        t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("SPAN", (0, 0), (-1, 0)), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#dddddd")), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        el += [KeepTogether([Paragraph("Puntaje del lote", h2), t, Spacer(1, 3),
                             Paragraph("Índice comparativo con reglas simples sobre NDVI y SoilGrids; no es una tasación.", small)])]

    sd = result.get("soil")
    if sd and not sd.get("error"):
        el += _soil_section(sd, doc.width, h2, small)

    hist = result.get("history")
    if hist and hist.get("series"):
        el += _history_section(hist, doc.width, h2, body, small)

    p = f["params"]
    el += [
        Paragraph("Metodología", h2),
        Paragraph(
            f"Se usa el dataset {p['dataset']} (Universidad de Maryland, 30 m). Se considera bosque a los píxeles con "
            f"cobertura de copa ≥ {p['forest_threshold_pct']} % en el año 2000 que no registraron pérdida entre 2001 y 2020. "
            f"Se reporta la pérdida de cobertura arbórea ocurrida sobre ese bosque después de la fecha de corte del "
            f"Reglamento (UE) 2023/1115 ({p['cutoff']}). Se emite alerta cuando supera {_fmt(p['min_alert_ha'])} ha "
            f"(unidad mínima de bosque, FAO). Las imágenes de referencia son Sentinel-2 L2A (ESA/Copernicus), "
            f"seleccionadas por menor nubosidad sobre el lote. La historia productiva usa el NDVI mediano mensual "
            f"del lote (Sentinel-2, píxeles sin nubes según la banda SCL); el cultivo de cada campaña se infiere "
            f"por la forma de la curva y los ambientes comparan el pico de verano de cada sector con la mediana del lote. Las propiedades del "
            f"suelo son estimaciones de SoilGrids 2.0 (ISRIC, 250 m) promediadas de 0 a 30 cm; la materia orgánica "
            f"se calcula como carbono orgánico × 1,724.",
            body,
        ),
        Spacer(1, 6),
        Paragraph(
            "<b>Aviso:</b> este informe es un análisis indicativo basado en datos satelitales públicos y no constituye "
            "una certificación ni una declaración de debida diligencia. La pérdida de cobertura arbórea puede incluir "
            "incendios o tala de plantaciones, y en bosques secos (Chaco) el dataset puede omitir desmontes parciales. "
            "Para la EUDR se recomienda contrastar con el mapa de referencia JRC GFC2020, MapBiomas y la cartografía de "
            "Ordenamiento Territorial de Bosques Nativos (Ley 26.331).",
            small,
        ),
    ]
    doc.build(el)
    return buf.getvalue()


def _ndvi_drawing(series, width, height=120):
    from datetime import date
    d = Drawing(width, height)
    L, B, T, R = 24, 14, 6, 4
    dates = [date.fromisoformat(x["date"]) for x in series]
    t0 = date(dates[0].year, 1, 1).toordinal()
    t1 = date(dates[-1].year + 1, 1, 1).toordinal()
    X = lambda dt: L + (dt.toordinal() - t0) / (t1 - t0) * (width - L - R)
    Y = lambda v: B + max(0, min(1, v)) * (height - B - T)
    grey = colors.HexColor("#dddddd")
    for v in (0, 0.5, 1):
        d.add(Line(L, Y(v), width - R, Y(v), strokeColor=grey, strokeWidth=0.5))
        d.add(String(L - 3, Y(v) - 2.5, f"{v:.1f}".replace(".", ","), fontSize=6.5, fillColor=colors.HexColor("#666666"), textAnchor="end"))
    for yr in range(dates[0].year, dates[-1].year + 1):
        d.add(String(X(date(yr, 1, 1)) + 2, 2, str(yr), fontSize=6.5, fillColor=colors.HexColor("#666666")))
    brand = colors.HexColor("#2f6b3f")
    segs, cur = [], []
    for dt, x in zip(dates, series):
        if cur and (dt - cur[-1][0]).days > 70:
            segs.append(cur)
            cur = []
        cur.append((dt, x))
    segs.append(cur)
    for g in segs:
        if len(g) < 2:
            continue
        band = [c for dt, x in g for c in (X(dt), Y(x["p90"]))] + [c for dt, x in reversed(g) for c in (X(dt), Y(x["p10"]))]
        d.add(RLPolygon(band, fillColor=colors.Color(0.18, 0.42, 0.25, alpha=0.15), strokeColor=None))
        d.add(PolyLine([c for dt, x in g for c in (X(dt), Y(x["ndvi"]))], strokeColor=brand, strokeWidth=1.3))
    return d


def _history_section(hist, width, h2, body, small):
    ind = hist["indicators"]
    out = [Paragraph("Historia productiva (NDVI Sentinel-2)", h2), _ndvi_drawing(hist["series"], width),
           Paragraph("NDVI mediano mensual del lote; la franja muestra el rango p10–p90 dentro del lote.", small), Spacer(1, 6)]
    rows = [["Campaña", "Cultivo estimado", "Pico"]]
    for c in hist["campaigns"]:
        if c["label"] == "Sin datos suficientes":
            continue
        label = c["label"] + ("  [cambio de uso]" if c.get("land_use_change") else "")
        peak = (f"{c['peak_month']} · " if c.get("peak_month") else "") + (_fmt(c["peak_ndvi"], 2) if c.get("peak_ndvi") is not None else "")
        rows.append([c["campaign"], label, peak])
    t = Table(rows, colWidths=[width * 0.14, width * 0.66, width * 0.2])
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8.5), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#dddddd")), ("ALIGN", (2, 0), (2, -1), "RIGHT"),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 3)]))
    out.append(t)
    facts = []
    if ind.get("campaigns"):
        facts.append(f"NDVI pico promedio {_fmt(ind['peak_mean'], 2)} en {ind['campaigns']} campaña{'s' if ind['campaigns'] != 1 else ''} agrícola{'s' if ind['campaigns'] != 1 else ''}")
        if ind.get("peak_trend_per_year") is not None:
            facts.append(f"tendencia {_fmt(ind['peak_trend_per_year'], 3)} por año")
        facts.append(f"doble cultivo en el {_fmt(ind['double_crop_pct'], 0)} % de las campañas")
    if ind.get("green_cover_pct") is not None:
        facts.append(f"cobertura verde (NDVI ≥ 0,4) el {_fmt(ind['green_cover_pct'], 0)} % de los meses")
    if ind.get("land_use_change"):
        facts.append(f"<b>cambio de uso de vegetación permanente a agricultura en {ind['land_use_change']}</b>")
    z = hist.get("zones")
    if z:
        facts.append("ambientes: " + ", ".join(f"{k.lower()} {_fmt(v, 0)} %" for k, v in z["pct"].items()))
    out += [Spacer(1, 4), Paragraph("Indicadores: " + "; ".join(facts) + ".", body)]
    return [KeepTogether(out[:3]), *out[3:]]


def _soil_section(sd, width, h2, small):
    p, it = sd["properties"], sd["interpretation"]
    rows = [["Textura", sd.get("texture") or "—"],
            ["Materia orgánica", f"{_fmt(sd['om_pct'], 1)} %  ({it['om'].lower()})"]]
    if "phh2o" in p:
        rows.append(["pH (agua)", f"{_fmt(p['phh2o']['value'], 1)}  ({it['ph'].lower()})"])
    if "cec" in p:
        rows.append(["CIC", f"{_fmt(p['cec']['value'], 0)} cmol(+)/kg  ({it['cec'].lower()})"])
    rows.append(["Arcilla / limo / arena", " / ".join(f"{_fmt(p[k]['value'], 0)} %" for k in ("clay", "silt", "sand") if k in p)])
    if sd.get("cn_ratio"):
        rows.append(["Relación C/N", _fmt(sd["cn_ratio"], 1)])
    t = Table(rows, colWidths=[width * 0.4, width * 0.6])
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9.5), ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#dddddd")),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return [KeepTogether([Paragraph("Suelo (0–30 cm)", h2), t, Spacer(1, 3),
            Paragraph("Estimaciones de SoilGrids 2.0 (ISRIC, 250 m), un modelo global: no reemplazan un análisis de suelo "
                      "de laboratorio para decidir fertilización.", small)])]
