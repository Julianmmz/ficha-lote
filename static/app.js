/* Ficha satelital del lote — interfaz */
const $ = (s) => document.querySelector(s);
const fmt = (x, d = 1) => Number(x).toLocaleString("es-AR", { minimumFractionDigits: d, maximumFractionDigits: d });

const empty = { type: "FeatureCollection", features: [] };

// ---------- Acceso a datos: API real o demo precalculada (window.FICHA_DEMO) ----------
async function jsonOrThrow(r, msg) {
  const j = await r.json();
  if (!r.ok) throw new Error(j.detail || msg);
  return j;
}
const liveApi = {
  demo: false,
  parse: (fd) => fetch("api/parse", { method: "POST", body: fd }).then((r) => jsonOrThrow(r, "No se pudo leer el archivo")),
  demoFeature: (key) => fetch(`demo/${key}.geojson`).then((r) => r.json()),
  analyze: (geometry, name) =>
    fetch("api/analyze", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ geometry, name }) })
      .then((r) => jsonOrThrow(r, "Error en el análisis")),
  history: (rid) => fetch(`api/history/${rid}`, { method: "POST" }).then((r) => jsonOrThrow(r, "No se pudo calcular la historia productiva")),
  reportUrl: (rid) => `api/report/${rid}.pdf`,
};
const demoCache = {};
const demoData = (key) => (demoCache[key] ??= fetch(`data/${key}.json`).then((r) => r.json()));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const demoApi = {
  demo: true,
  parse: async () => { throw new Error("La demo solo incluye los lotes de ejemplo. Para subir tu lote, usá la app completa."); },
  demoFeature: async (key) => {
    const d = await demoData(key);
    return { type: "Feature", geometry: d.result.geometry, properties: { name: d.result.name } };
  },
  analyze: async () => {
    if (!state.demoKey) throw new Error("La demo solo incluye los lotes de ejemplo. Para analizar tu lote, usá la app completa.");
    const d = await demoData(state.demoKey);
    await wait(700);
    return { ...d.result, id: state.demoKey };
  },
  history: async (key) => { const d = await demoData(key); await wait(500); return d.history; },
  reportUrl: (key) => `data/${key}.pdf`,
};
const API = window.FICHA_DEMO ? demoApi : liveApi;

const state = { geometry: null, drawing: false, vertices: [], result: null };

// ---------- Mapa ----------
const map = new maplibregl.Map({
  container: "map",
  center: [-62.5, -29],
  zoom: 4.6,
  attributionControl: { compact: true },
  style: {
    version: 8,
    sources: {
      sat: {
        type: "raster",
        tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
        tileSize: 256,
        maxzoom: 18,
        attribution: "Imágenes © Esri, Maxar, Earthstar Geographics",
      },
      labels: {
        type: "raster",
        tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"],
        tileSize: 256,
        maxzoom: 18,
      },
      parcel: { type: "geojson", data: empty },
      loss: { type: "geojson", data: empty },
      draft: { type: "geojson", data: empty },
    },
    layers: [
      { id: "bg", type: "background", paint: { "background-color": "#20302a" } },
      { id: "sat", type: "raster", source: "sat" },
      { id: "labels", type: "raster", source: "labels" },
      { id: "loss-fill", type: "fill", source: "loss", paint: { "fill-color": "#dc2626", "fill-opacity": 0.55 } },
      { id: "parcel-fill", type: "fill", source: "parcel", paint: { "fill-color": "#facc15", "fill-opacity": 0.08 } },
      { id: "parcel-line", type: "line", source: "parcel", paint: { "line-color": "#facc15", "line-width": 2.5 } },
      { id: "draft-line", type: "line", source: "draft", paint: { "line-color": "#facc15", "line-width": 2, "line-dasharray": [2, 1] } },
      { id: "draft-pts", type: "circle", source: "draft", filter: ["==", "$type", "Point"], paint: { "circle-radius": 5, "circle-color": "#fff", "circle-stroke-color": "#facc15", "circle-stroke-width": 2 } },
    ],
  },
});
map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
map.doubleClickZoom.disable();

map.on("click", "loss-fill", (e) => {
    if (state.drawing) return;
    const p = e.features[0].properties;
    new maplibregl.Popup({ closeButton: false })
      .setLngLat(e.lngLat)
      .setHTML(`<b>Pérdida de bosque ${p.year}</b><br>${fmt(p.ha)} ha en el lote`)
      .addTo(map);
  });
  map.on("mouseenter", "loss-fill", () => !state.drawing && (map.getCanvas().style.cursor = "pointer"));
map.on("mouseleave", "loss-fill", () => !state.drawing && (map.getCanvas().style.cursor = ""));

function bboxOf(geom) {
  const b = [180, 90, -180, -90];
  const walk = (c) => (typeof c[0] === "number" ? (b[0] = Math.min(b[0], c[0]), b[1] = Math.min(b[1], c[1]), b[2] = Math.max(b[2], c[0]), b[3] = Math.max(b[3], c[1])) : c.forEach(walk));
  walk(geom.coordinates);
  return [[b[0], b[1]], [b[2], b[3]]];
}

// ---------- Área aproximada en el navegador (la exacta la calcula el servidor) ----------
function ringArea(ring) {
  const R = 6371008.8, rad = Math.PI / 180;
  let s = 0;
  for (let i = 0; i < ring.length - 1; i++) {
    const [x1, y1] = ring[i], [x2, y2] = ring[i + 1];
    s += (x2 - x1) * rad * (2 + Math.sin(y1 * rad) + Math.sin(y2 * rad));
  }
  return Math.abs((s * R * R) / 2);
}
function areaHa(geom) {
  const polys = geom.type === "Polygon" ? [geom.coordinates] : geom.coordinates;
  return polys.reduce((a, p) => a + ringArea(p[0]) - p.slice(1).reduce((h, r) => h + ringArea(r), 0), 0) / 1e4;
}

// ---------- Selección del lote ----------
function setParcel(geometry, name) {
  state.geometry = geometry;
  map.getSource("parcel").setData({ type: "Feature", geometry, properties: {} });
  map.getSource("loss").setData(empty);
  map.fitBounds(bboxOf(geometry), { padding: 60, duration: 900, maxZoom: 15 });
  $("#parcel").hidden = false;
  $("#parcel-area").textContent = `Superficie aproximada: ${fmt(areaHa(geometry))} ha`;
  if (name) $("#name").value = name;
  showError(null);
}

function showError(msg) {
  $("#error").hidden = !msg;
  $("#error").textContent = msg || "";
}

// Dibujo
function updateDraft() {
  const v = state.vertices;
  const feats = v.map((c) => ({ type: "Feature", geometry: { type: "Point", coordinates: c } }));
  if (v.length > 1) feats.push({ type: "Feature", geometry: { type: "LineString", coordinates: v.length > 2 ? [...v, v[0]] : v } });
  map.getSource("draft").setData({ type: "FeatureCollection", features: feats });
}
function startDraw() {
  resetResults();
  state.demoKey = null;
  state.drawing = true;
  state.vertices = [];
  $("#btn-draw").classList.add("active");
  $("#draw-hint").hidden = false;
  map.getCanvas().style.cursor = "crosshair";
  updateDraft();
}
function stopDraw() {
  state.drawing = false;
  $("#btn-draw").classList.remove("active");
  $("#draw-hint").hidden = true;
  map.getCanvas().style.cursor = "";
  map.getSource("draft").setData(empty);
}
function finishDraw() {
  if (state.vertices.length < 3) return showError("Marcá al menos 3 vértices");
  const ring = [...state.vertices, state.vertices[0]];
  stopDraw();
  setParcel({ type: "Polygon", coordinates: [ring] });
}
map.on("click", (e) => {
  if (!state.drawing) return;
  state.vertices.push([e.lngLat.lng, e.lngLat.lat]);
  updateDraft();
});
map.on("dblclick", (e) => {
  if (!state.drawing) return;
  e.preventDefault();
  finishDraw();
});
$("#btn-draw").onclick = () => (state.drawing ? stopDraw() : startDraw());
$("#btn-finish").onclick = finishDraw;
$("#btn-cancel").onclick = stopDraw;
document.addEventListener("keydown", (e) => {
  if (!state.drawing) return;
  if (e.key === "Escape") stopDraw();
  if (e.key === "Enter") finishDraw();
});

// Archivo
$("#file").onchange = async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  resetResults();
  const fd = new FormData();
  fd.append("file", f);
  try {
    const j = await API.parse(fd);
    state.demoKey = null;
    setParcel(j.geometry, f.name.replace(/\.(kml|geojson|json)$/i, ""));
  } catch (err) {
    showError(err.message);
  }
  e.target.value = "";
};

// Ejemplos
document.querySelectorAll("[data-demo]").forEach((b) => {
  b.onclick = async () => {
    stopDraw();
    resetResults();
    const f = await API.demoFeature(b.dataset.demo);
    setParcel(f.geometry, f.properties.name);
    state.demoKey = b.dataset.demo;
  };
});

// ---------- Análisis ----------
const loadingMsgs = [
  "Leyendo 25 años de datos de cobertura de bosque",
  "Buscando la imagen Sentinel-2 más limpia de 2020",
  "Buscando la imagen más reciente sin nubes sobre el lote",
  "Armando la comparación antes / después",
];
let loadingTimer;

$("#btn-analyze").onclick = async () => {
  if (!state.geometry) return;
  showError(null);
  $("#step-input").hidden = true;
  $("#loading").hidden = false;
  let i = 0;
  $("#loading-msg").textContent = loadingMsgs[0];
  loadingTimer = setInterval(() => ($("#loading-msg").textContent = loadingMsgs[++i % loadingMsgs.length]), 3500);
  try {
    const j = await API.analyze(state.geometry, $("#name").value.trim() || null);
    state.result = j;
    renderResults(j);
  } catch (err) {
    $("#step-input").hidden = false;
    showError(err.message);
  } finally {
    clearInterval(loadingTimer);
    $("#loading").hidden = true;
  }
};

function renderResults(res) {
  const f = res.forest;
  const last = f.params.last_year;
  const v = $("#verdict");
  if (f.status === "alerta") {
    v.className = "verdict bad";
    v.innerHTML = `<span class="icon">⚠️</span><div><b>Alerta: pérdida de bosque posterior a 2020</b><p>Se detectaron <b style="display:inline">${fmt(f.loss_after_cutoff_ha)} ha</b> de bosque perdido entre 2021 y ${last} (${fmt((100 * f.loss_after_cutoff_ha) / f.area_ha)} % del lote). La soja de este lote no podría declararse libre de deforestación para la UE sin una verificación adicional.</p></div>`;
  } else if (f.status === "sin_bosque") {
    v.className = "verdict ok";
    v.innerHTML = `<span class="icon">✅</span><div><b>Sin bosque en 2020 · riesgo bajo</b><p>El lote no tenía cobertura boscosa significativa a la fecha de corte de la EUDR (31/12/2020), por lo que no puede haber deforestación posterior.</p></div>`;
  } else {
    v.className = "verdict ok";
    v.innerHTML = `<span class="icon">✅</span><div><b>Sin pérdida de bosque detectada desde 2021</b><p>El lote tenía ${fmt(f.forest2020_ha)} ha de bosque al 31/12/2020 y no se detectó pérdida significativa hasta ${last}${f.loss_after_cutoff_ha > 0 ? ` (solo ${fmt(f.loss_after_cutoff_ha, 2)} ha, por debajo del umbral de 0,5 ha)` : ""}.</p></div>`;
  }

  $("#s-area").innerHTML = `${fmt(f.area_ha, 0)} <small>ha</small>`;
  $("#s-forest").innerHTML = `${fmt(f.forest2020_ha, 0)} <small>ha · ${fmt(f.forest2020_pct, 0)} %</small>`;
  $("#s-loss").innerHTML = `${fmt(f.loss_after_cutoff_ha, f.loss_after_cutoff_ha < 10 ? 1 : 0)} <small>ha</small>`;

  renderChart(f.loss_history);

  // Antes / después
  const im = res.images || {};
  const hasCompare = im.before && im.after;
  $("#compare-card").hidden = !hasCompare;
  if (hasCompare) {
    $("#img-before").src = im.before.image;
    setAfterImage();
    $("#lbl-before").textContent = im.before.date;
    $("#lbl-after").textContent = im.after.date;
    $("#compare-caption").textContent = `Sentinel-2, color real. Deslizá para comparar ${im.before.date.slice(0, 4)} con ${im.after.date}. Contorno amarillo: el lote.`;
    setCompare(50);
  }

  map.getSource("loss").setData(f.loss_geojson);
  $("#legend").hidden = false;
  updateLegend();

  renderSoil(res.soil);
  $("#btn-pdf").href = API.reportUrl(res.id);
  loadHistory(res.id);
  $("#results").hidden = false;
  $("#panel").scrollTop = 0;
}

function setAfterImage() {
  const im = state.result?.images || {};
  const overlay = $("#toggle-overlay").checked && im.after_overlay;
  $("#img-after").src = (overlay ? im.after_overlay : im.after).image;
}
$("#toggle-overlay").onchange = setAfterImage;

function setCompare(pct) {
  $("#compare-top").style.clipPath = `inset(0 ${100 - pct}% 0 0)`;
  $("#compare-handle").style.left = `${pct}%`;
}
$("#compare-range").oninput = (e) => setCompare(+e.target.value);

// ---------- Gráfico: pérdida por año (2001–último), gris antes del corte, rojo después ----------
function renderChart(hist) {
  const years = Object.keys(hist).map(Number);
  const vals = years.map((y) => hist[y]);
  if (vals.every((v) => v === 0)) {
    $("#chart").innerHTML = `<p class="muted small" style="margin:8px 0 0">No se registró pérdida de bosque dentro del lote entre ${years[0]} y ${years[years.length - 1]}.</p>`;
    $("#chart-table").innerHTML = "";
    return;
  }
  const max = Math.max(...vals, 1);
  const W = 360, H = 150, L = 34, B = 18, T = 14, R = 4;
  const bw = (W - L - R) / years.length;
  const y = (v) => T + (H - T - B) * (1 - v / niceMax(max));
  const top = niceMax(max);
  const ticks = [0, top / 2, top];
  const cutX = L + bw * years.indexOf(2021);
  let s = `<svg viewBox="0 0 ${W} ${H}" aria-label="Pérdida de bosque por año en hectáreas">`;
  ticks.forEach((t) => (s += `<line class="grid" x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}"/><text class="axis" x="${L - 5}" y="${y(t) + 3}" text-anchor="end">${fmt(t, top < 10 ? 1 : 0)}</text>`));
  years.forEach((yr, i) => {
    const v = hist[yr], x = L + i * bw + 1, w = Math.max(bw - 2, 1), h = H - B - y(v);
    if (v > 0) {
      const r = Math.min(4, w / 2, h);
      s += `<path class="${yr > 2020 ? "bar-post" : "bar-pre"}" d="M${x},${H - B} V${y(v) + r} Q${x},${y(v)} ${x + r},${y(v)} H${x + w - r} Q${x + w},${y(v)} ${x + w},${y(v) + r} V${H - B} Z"/>`;
    }
    s += `<rect class="hit" data-i="${i}" x="${L + i * bw}" y="${T}" width="${bw}" height="${H - T - B}"/>`;
    if (yr % 5 === 0 || yr === years[0]) s += `<text class="axis" x="${x + w / 2}" y="${H - 5}" text-anchor="middle">${yr}</text>`;
  });
  s += `<line class="cut" x1="${cutX}" x2="${cutX}" y1="${T - 6}" y2="${H - B}"/><text class="cut-lbl" x="${cutX + 4}" y="${T - 1}">corte EUDR</text>`;
  s += `<line x1="${L}" x2="${W - R}" y1="${H - B}" y2="${H - B}" stroke="#9aa39d"/></svg><div class="tip" hidden></div>`;
  s += `<div class="chart-legend"><span><i style="background:#b7bfb9"></i>2001–2020</span><span><i style="background:#dc2626"></i>Después del corte</span></div>`;
  const el = $("#chart");
  el.innerHTML = s;
  const tip = el.querySelector(".tip");
  el.querySelectorAll(".hit").forEach((r) => {
    r.addEventListener("mouseenter", () => {
      const i = +r.dataset.i;
      const svg = el.querySelector("svg").getBoundingClientRect();
      const k = svg.width / W;
      tip.hidden = false;
      tip.textContent = `${years[i]}: ${fmt(vals[i])} ha`;
      tip.style.left = `${(L + (i + 0.5) * bw) * k}px`;
      tip.style.top = `${y(vals[i]) * k}px`;
    });
    r.addEventListener("mouseleave", () => (tip.hidden = true));
  });
  $("#chart-table").innerHTML = `<tr><th>Año</th><th>Pérdida (ha)</th></tr>` + years.map((yr) => `<tr><td>${yr}</td><td>${fmt(hist[yr])}</td></tr>`).join("");
}
function niceMax(v) {
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}

// ---------- Reinicio ----------
function resetResults() {
  $("#results").hidden = true;
  $("#legend").hidden = true;
  $("#step-input").hidden = false;
  state.result = null;
  if (map.getSource("loss")) map.getSource("loss").setData(empty);
  removeZones();
}
$("#btn-new").onclick = () => {
  resetResults();
  state.geometry = null;
  $("#parcel").hidden = true;
  $("#name").value = "";
  map.getSource("parcel").setData(empty);
};


// ---------- Historia productiva (NDVI) ----------
const ZONE_FILL = { Baja: "#c7e9c0", Media: "#74c476", Alta: "#238b45" };
const ZONE_INK = { Baja: "#1c2420", Media: "#1c2420", Alta: "#ffffff" };
const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
let historyReq = 0;

async function loadHistory(rid) {
  const my = ++historyReq;
  $("#history-loading").hidden = false;
  $("#score-loading").hidden = false;
  $("#score-body").hidden = true;
  $("#history-body").hidden = true;
  $("#history-error").hidden = true;
  try {
    const h = await API.history(rid);
    if (my !== historyReq) return; // llegó tarde: ya se pidió otro lote
    renderHistory(h);
    renderScore(h.score);
  } catch (err) {
    if (my !== historyReq) return;
    $("#history-error").hidden = false;
    $("#history-error").textContent = err.message;
    renderScore({ applies: false, reason: "No se pudo calcular: falta la historia productiva." });
  } finally {
    if (my === historyReq) $("#history-loading").hidden = true;
  }
}

function renderHistory(h) {
  $("#history-body").hidden = false;
  renderNdviChart(h.series);

  const ind = h.indicators;
  const trend = ind.peak_trend_per_year;
  const stat = (k, v, note = "") => `<div class="stat"><span class="k">${k}</span><span class="v">${v}</span>${note ? `<span class="k">${note}</span>` : ""}</div>`;
  let cards = "";
  if (ind.campaigns > 0) {
    cards += stat("NDVI pico promedio", fmt(ind.peak_mean, 2), `${ind.campaigns} ${ind.campaigns === 1 ? "campaña agrícola" : "campañas agrícolas"}`);
    cards += stat("Tendencia del pico", trend == null ? "—" : `${trend > 0 ? "+" : ""}${fmt(trend, 3)}<small> /año</small>`, trend == null ? "faltan campañas" : Math.abs(trend) < 0.01 ? "estable" : trend > 0 ? "mejora" : "baja");
    cards += stat("Doble cultivo", `${fmt(ind.double_crop_pct, 0)} <small>%</small>`, "campañas con fina + verano");
  } else {
    cards += stat("Campañas agrícolas", "0", "sin agricultura detectada");
  }
  cards += stat("Cobertura verde", `${fmt(ind.green_cover_pct, 0)} <small>%</small>`, "meses con NDVI ≥ 0,4");
  $("#hist-stats").innerHTML = cards;

  $("#campaigns").innerHTML = h.campaigns
    .filter((c) => c.label !== "Sin datos suficientes")
    .map((c) => `<li class="${c.permanent ? "perm" : ""}"><span class="c-name">${c.campaign}</span><span>${c.label}${c.land_use_change ? '<span class="chg">cambio de uso</span>' : ""}</span><span class="c-peak">${c.peak_month ? `pico ${c.peak_month} · ` : ""}${c.peak_ndvi != null ? fmt(c.peak_ndvi, 2) : ""}</span></li>`)
    .join("");

  const z = h.zones;
  $("#zones-block").hidden = !z;
  if (z) {
    $("#zones-caption").textContent = `Productividad relativa de cada sector respecto de la mediana del lote, promediando el pico de verano de ${z.campaigns_used} campañas. ${z.cv_pct < 5 ? "El lote es muy parejo." : ""}`;
    $("#zone-bar").innerHTML = ["Baja", "Media", "Alta"]
      .filter((k) => z.pct[k] > 0)
      .map((k) => `<div style="flex:${z.pct[k]};background:${ZONE_FILL[k]};color:${ZONE_INK[k]}" title="${k}: ${fmt(z.pct[k])} %">${z.pct[k] >= 12 ? `${k} ${fmt(z.pct[k], 0)} %` : ""}</div>`)
      .join("");
    showZones(z);
  }
}

function showZones(z) {
  removeZones();
  map.addSource("zones", { type: "image", url: z.image, coordinates: z.coordinates });
  map.addLayer({ id: "zones", type: "raster", source: "zones", paint: { "raster-opacity": 0.85, "raster-resampling": "nearest" } }, "loss-fill");
  map.setLayoutProperty("zones", "visibility", $("#toggle-zones").checked ? "visible" : "none");
  updateLegend();
}
function removeZones() {
  if (map.getLayer("zones")) map.removeLayer("zones");
  if (map.getSource("zones")) map.removeSource("zones");
}
$("#toggle-zones").onchange = (e) => {
  if (map.getLayer("zones")) map.setLayoutProperty("zones", "visibility", e.target.checked ? "visible" : "none");
  updateLegend();
};
function updateLegend() {
  const last = state.result?.forest?.params?.last_year;
  const hasLoss = (state.result?.forest?.loss_geojson?.features || []).length > 0;
  let html = `<b>Referencias</b><div><i style="border:2px solid #facc15"></i>Lote</div>` + (hasLoss ? `<div><i style="background:#dc2626;opacity:.8"></i>Pérdida de bosque 2021–${last}</div>` : "");
  if (map.getLayer("zones") && $("#toggle-zones").checked) {
    html += `<div style="margin-top:8px"><b>Ambientes</b></div>` + ["Alta", "Media", "Baja"].map((k) => `<div><i style="background:${ZONE_FILL[k]}"></i>${k}</div>`).join("");
  }
  $("#legend").innerHTML = html;
}

function renderNdviChart(series) {
  const pts = series.map((s) => ({ ...s, t: new Date(s.date + "T12:00:00").getTime() }));
  const W = 360, H = 170, L = 28, R = 6, T = 16, B = 18;
  const t0 = new Date(pts[0].date.slice(0, 4) + "-01-01").getTime();
  const t1 = new Date(new Date().getFullYear() + 1 + "-01-01").getTime();
  const x = (t) => L + ((t - t0) / (t1 - t0)) * (W - L - R);
  const y = (v) => T + (1 - Math.max(0, Math.min(1, v))) * (H - T - B);
  let s = `<svg viewBox="0 0 ${W} ${H}" aria-label="NDVI mensual del lote">`;
  [0, 0.5, 1].forEach((v) => (s += `<line class="grid" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text class="axis" x="${L - 4}" y="${y(v) + 3}" text-anchor="end">${fmt(v, 1)}</text>`));
  for (let yr = new Date(t0).getFullYear(); yr <= new Date(t1).getFullYear() - 1; yr++) {
    const cx = x(new Date(`${yr}-07-01`).getTime());
    if (cx > L && cx < W - R) s += `<line class="camp" x1="${cx}" x2="${cx}" y1="${T}" y2="${H - B}"/>`;
    const lx = x(new Date(`${yr}-01-01`).getTime());
    s += `<text class="axis" x="${lx + 2}" y="${H - 5}">${yr}</text>`;
  }
  // segmentos continuos: se corta la línea si faltan más de 2 meses (nubes)
  const segs = [];
  pts.forEach((p, i) => {
    if (i === 0 || p.t - pts[i - 1].t > 1000 * 86400 * 70) segs.push([]);
    segs[segs.length - 1].push(p);
  });
  segs.forEach((g) => {
    if (g.length > 1) {
      s += `<path class="band" d="M${g.map((p) => `${x(p.t)},${y(p.p90)}`).join("L")}L${g.slice().reverse().map((p) => `${x(p.t)},${y(p.p10)}`).join("L")}Z"/>`;
      s += `<path class="line" d="M${g.map((p) => `${x(p.t)},${y(p.ndvi)}`).join("L")}"/>`;
    } else {
      s += `<circle class="dot" r="2.5" cx="${x(g[0].t)}" cy="${y(g[0].ndvi)}"/>`;
    }
  });
  s += `<line class="xhair" y1="${T}" y2="${H - B}" visibility="hidden"/><circle class="dot hover-dot" r="4" visibility="hidden"/>`;
  s += `<rect class="hit" x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}"/></svg><div class="tip" hidden></div>`;
  const el = $("#ndvi-chart");
  el.innerHTML = s;
  const svg = el.querySelector("svg"), tip = el.querySelector(".tip"), xh = el.querySelector(".xhair"), hd = el.querySelector(".hover-dot");
  el.querySelector(".hit").addEventListener("mousemove", (e) => {
    const box = svg.getBoundingClientRect(), k = box.width / W;
    const mx = (e.clientX - box.left) / k;
    let best = pts[0];
    for (const p of pts) if (Math.abs(x(p.t) - mx) < Math.abs(x(best.t) - mx)) best = p;
    const px = x(best.t), py = y(best.ndvi);
    xh.setAttribute("x1", px); xh.setAttribute("x2", px); xh.setAttribute("visibility", "visible");
    hd.setAttribute("cx", px); hd.setAttribute("cy", py); hd.setAttribute("visibility", "visible");
    const d = new Date(best.date + "T12:00:00");
    tip.hidden = false;
    tip.textContent = `${MONTHS[d.getMonth()]} ${d.getFullYear()}: NDVI ${fmt(best.ndvi, 2)}`;
    tip.style.left = `${Math.min(Math.max(px * k, 60), box.width - 60)}px`;
    tip.style.top = `${py * k}px`;
  });
  el.querySelector(".hit").addEventListener("mouseleave", () => {
    tip.hidden = true; xh.setAttribute("visibility", "hidden"); hd.setAttribute("visibility", "hidden");
  });
  $("#ndvi-table").innerHTML = `<tr><th>Fecha</th><th>NDVI</th><th>Rango lote (p10–p90)</th></tr>` + pts.map((p) => `<tr><td>${p.date}</td><td>${fmt(p.ndvi, 2)}</td><td>${fmt(p.p10, 2)}–${fmt(p.p90, 2)}</td></tr>`).join("");
}


// ---------- Suelo ----------
const TEXTURE = [
  { k: "clay", name: "Arcilla", fill: "#7a4a2e", ink: "#ffffff" },
  { k: "silt", name: "Limo", fill: "#c49a63", ink: "#1c2420" },
  { k: "sand", name: "Arena", fill: "#eadcb8", ink: "#1c2420" },
];
const SOIL_ROWS = [
  ["soc", "Carbono orgánico", 1], ["nitrogen", "Nitrógeno total", 2], ["phh2o", "pH (agua)", 1],
  ["cec", "CIC", 1], ["clay", "Arcilla", 0], ["silt", "Limo", 0], ["sand", "Arena", 0],
];

function renderSoil(soil) {
  const card = $("#soil-card");
  card.hidden = !soil;
  if (!soil) return;
  const err = !!soil.error;
  $("#soil-error").hidden = !err;
  $("#soil-error").textContent = err ? `Sin datos de suelo: ${soil.error}` : "";
  ["#texture-bar", "#soil-stats"].forEach((id) => ($(id).hidden = err));
  card.querySelector(".soil-head").hidden = err;
  card.querySelector("details").hidden = err;
  if (err) return;

  const p = soil.properties, it = soil.interpretation;
  $("#soil-texture").textContent = soil.texture || "—";
  const tot = TEXTURE.reduce((a, t) => a + (p[t.k]?.value || 0), 0);
  $("#texture-bar").setAttribute("aria-label", TEXTURE.map((t) => `${t.name} ${fmt(p[t.k]?.value || 0, 0)} %`).join(", "));
  $("#texture-bar").innerHTML = TEXTURE.map((t) => {
    const pct = (100 * (p[t.k]?.value || 0)) / tot;
    return `<div style="flex:${pct};background:${t.fill};color:${t.ink}" title="${t.name}: ${fmt(pct, 0)} %">${pct >= 22 ? `${t.name} ${fmt(pct, 0)} %` : pct >= 9 ? `${fmt(pct, 0)} %` : ""}</div>`;
  }).join("");

  const lvl = (x) => (x ? `<span class="lvl">${x}</span>` : "");
  const stat = (k, v, note) => `<div class="stat"><span class="k">${k}</span><span class="v">${v}</span><span class="k">${note}</span></div>`;
  $("#soil-stats").innerHTML =
    stat("Materia orgánica", `${fmt(soil.om_pct, 1)} <small>%</small>${lvl(it.om)}`, `carbono ${fmt(p.soc.value, 1)} g/kg × 1,724`) +
    (p.phh2o ? stat("pH", `${fmt(p.phh2o.value, 1)}${lvl(it.ph)}`, "en agua") : "") +
    (p.cec ? stat("CIC", `${fmt(p.cec.value, 0)} <small>cmol/kg</small>${lvl(it.cec)}`, "capacidad de retener nutrientes") : "") +
    (soil.cn_ratio ? stat("Relación C/N", fmt(soil.cn_ratio, 1), soil.cn_ratio < 12 ? "mineraliza bien" : "materia orgánica más estable") : "");

  const depths = ["0-5cm", "5-15cm", "15-30cm"];
  $("#soil-table").innerHTML =
    `<tr><th>Propiedad</th>${depths.map((d) => `<th>${d.replace("cm", " cm")}</th>`).join("")}</tr>` +
    SOIL_ROWS.filter(([k]) => soil.by_depth[k])
      .map(([k, name, dec]) => `<tr><td>${name}${p[k].unit ? ` (${p[k].unit})` : ""}</td>${depths.map((d) => `<td>${soil.by_depth[k][d] != null ? fmt(soil.by_depth[k][d], dec) : "—"}</td>`).join("")}</tr>`)
      .join("");
}


// ---------- Puntaje del lote ----------
const PART_NAMES = { productividad: "Productividad", manejo: "Manejo y cobertura", suelo: "Suelo", tendencia: "Tendencia" };

function renderScore(sc) {
  $("#score-loading").hidden = true;
  const body = $("#score-body");
  body.hidden = false;
  if (!sc || !sc.applies) {
    body.innerHTML = `<p class="muted small" style="margin:6px 0 0">${sc?.reason || "No disponible."}</p>`;
    return;
  }
  const alert = state.result?.forest?.status === "alerta";
  body.innerHTML =
    (alert ? `<div class="score-warn">⚠️ Este lote tiene desmonte posterior a 2020: aunque produzca bien, no podría venderse a la UE como libre de deforestación.</div>` : "") +
    `<div class="score-top"><span class="score-num">${sc.total}<small> /100</small></span><span class="score-lbl">${sc.label}</span></div>` +
    `<div class="score-parts">` +
    Object.entries(sc.parts)
      .map(([k, p]) => `<div><div class="sp-head"><b>${PART_NAMES[k]}</b><span>${p.value} <span class="muted">· peso ${p.weight} %</span></span></div><div class="sp-bar" role="img" aria-label="${PART_NAMES[k]} ${p.value} de 100"><div style="width:${p.value}%"></div></div><div class="sp-detail">${p.detail}</div></div>`)
      .join("") +
    `</div><p class="muted small" style="margin:10px 0 0">Índice comparativo calculado con reglas simples sobre NDVI y SoilGrids${sc.missing.length ? ` (sin ${sc.missing.map((m) => PART_NAMES[m].toLowerCase()).join(", ")})` : ""}. No es una tasación.</p>`;
}


// ---------- Modo demo ----------
if (API.demo) {
  document.body.classList.add("demo-mode");
  const cfg = window.FICHA_DEMO || {};
  const note = document.createElement("div");
  note.className = "demo-note";
  note.innerHTML = `<b>Demo con resultados reales precalculados.</b> Elegí uno de los tres lotes de ejemplo.` +
    (cfg.appUrl ? ` Para dibujar o subir tu propio lote, <a href="${cfg.appUrl}" target="_blank" rel="noopener">abrí la app completa</a>.` : "");
  $("#step-input h2").after(note);
  const key = new URLSearchParams(location.search).get("lote");
  const chip = key && document.querySelector(`[data-demo="${CSS.escape(key)}"]`);
  if (chip) {
    const open = async () => {
      await chip.onclick();
      $("#btn-analyze").click();
    };
    // las fuentes del mapa existen recién cuando se procesa el estilo
    if (map.getSource("parcel")) open();
    else map.once("styledata", open);
  }
}
