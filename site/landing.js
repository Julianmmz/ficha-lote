// Comparador antes/después del hero
const ba = document.getElementById("ba");
const range = ba.querySelector("input");
const overlay = ba.querySelector(".ba-top");
const set = () => (overlay.style.clipPath = `inset(0 0 0 ${range.value}%)`);
range.addEventListener("input", set);
set();

const fmt = (n, d = 0) => Number(n).toLocaleString("es-AR", { maximumFractionDigits: d, minimumFractionDigits: d });

// Tarjetas de ejemplo a partir de los resultados precalculados
const EXAMPLES = [
  { key: "salta", title: "Desmonte después de 2020", place: "Anta, Salta" },
  { key: "impenetrable", title: "Monte nativo en pie", place: "El Impenetrable, Chaco" },
  { key: "pergamino", title: "Lote agrícola en producción", place: "Pergamino, Buenos Aires" },
];
const verdict = { alerta: ["bad", "Alerta EUDR"], ok: ["ok", "Sin deforestación post-2020"], sin_bosque: ["ok", "Sin bosque en 2020"] };

(async () => {
  const box = document.getElementById("examples");
  for (const ex of EXAMPLES) {
    let d;
    try { d = await (await fetch(`demo/data/${ex.key}.json`)).json(); } catch { continue; }
    const f = d.result.forest, h = d.history, sc = h.score || {};
    if (ex.key === "salta") {
      document.getElementById("cap-loss").textContent = fmt(f.loss_after_cutoff_ha);
      document.getElementById("tag-before").textContent = d.result.images.before.date.slice(0, 7);
      document.getElementById("tag-after").textContent = d.result.images.after.date.slice(0, 7);
    }
    const [cls, label] = verdict[f.status] || ["ok", f.status];
    const lines = [
      `<li><span>Superficie</span><b>${fmt(f.area_ha)} ha</b></li>`,
      `<li><span>Bosque en 2020</span><b>${fmt(f.forest2020_pct)} %</b></li>`,
      `<li><span>Pérdida post-2020</span><b>${fmt(f.loss_after_cutoff_ha, f.loss_after_cutoff_ha < 10 ? 1 : 0)} ha</b></li>`,
      `<li><span>Puntaje del lote</span><b>${sc.applies ? `${sc.total}/100 · ${sc.label}` : "no aplica"}</b></li>`,
    ];
    if (d.result.soil && d.result.soil.texture_class) lines.push(`<li><span>Suelo</span><b>${d.result.soil.texture_class}</b></li>`);
    const img = `img/${ex.key}-despues.jpg`;
    box.insertAdjacentHTML("beforeend", `
      <a class="example" href="demo/?lote=${ex.key}">
        <img src="${img}" alt="${ex.place}" loading="lazy" />
        <div class="ex-body">
          <span class="pill pill-${cls}">${label}</span>
          <h3>${ex.title}</h3>
          <p class="place">${ex.place}</p>
          <ul>${lines.join("")}</ul>
          <span class="more">Ver ficha completa →</span>
        </div>
      </a>`);
  }
})();
