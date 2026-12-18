"""Informe PDF del chequeo."""
from __future__ import annotations

import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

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

    p = f["params"]
    el += [
        Paragraph("Metodología", h2),
        Paragraph(
            f"Se usa el dataset {p['dataset']} (Universidad de Maryland, 30 m). Se considera bosque a los píxeles con "
            f"cobertura de copa ≥ {p['forest_threshold_pct']} % en el año 2000 que no registraron pérdida entre 2001 y 2020. "
            f"Se reporta la pérdida de cobertura arbórea ocurrida sobre ese bosque después de la fecha de corte del "
            f"Reglamento (UE) 2023/1115 ({p['cutoff']}). Se emite alerta cuando supera {_fmt(p['min_alert_ha'])} ha "
            f"(unidad mínima de bosque, FAO). Las imágenes de referencia son Sentinel-2 L2A (ESA/Copernicus), "
            f"seleccionadas por menor nubosidad sobre el lote.",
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
