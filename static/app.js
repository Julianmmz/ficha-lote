/* Ficha satelital del lote — interfaz */
const $ = (s) => document.querySelector(s);
const fmt = (x, d = 1) => Number(x).toLocaleString("es-AR", { minimumFractionDigits: d, maximumFractionDigits: d });

const empty = { type: "FeatureCollection", features: [] };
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
    const r = await fetch("/api/parse", { method: "POST", body: fd });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || "No se pudo leer el archivo");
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
    const f = await (await fetch(`/demo/${b.dataset.demo}.geojson`)).json();
    setParcel(f.geometry, f.properties.name);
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
    const r = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ geometry: state.geometry, name: $("#name").value.trim() || null }),
    });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || "Error en el análisis");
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
  $("#legend").innerHTML = `<b>Referencias</b><div><i style="border:2px solid #facc15"></i>Lote</div><div><i style="background:#dc2626;opacity:.8"></i>Pérdida de bosque 2021–${last}</div>`;

  $("#btn-pdf").href = `/api/report/${res.id}.pdf`;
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
  const max = Math.max(...vals, 1);
  const W = 360, H = 150, L = 34, B = 18, T = 14, R = 4;
  const bw = (W - L - R) / years.length;
  const y = (v) => T + (H - T - B) * (1 - v / niceMax(max));
  const top = niceMax(max);
  const ticks = [0, top / 2, top];
  const cutX = L + bw * years.indexOf(2021);
  let s = `<svg viewBox="0 0 ${W} ${H}" aria-label="Pérdida de bosque por año en hectáreas">`;
  ticks.forEach((t) => (s += `<line class="grid" x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}"/><text class="axis" x="${L - 5}" y="${y(t) + 3}" text-anchor="end">${fmt(t, 0)}</text>`));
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
}
$("#btn-new").onclick = () => {
  resetResults();
  state.geometry = null;
  $("#parcel").hidden = true;
  $("#name").value = "";
  map.getSource("parcel").setData(empty);
};
