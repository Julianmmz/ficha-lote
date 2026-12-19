"""Arma el sitio estático (landing + demo) en _site/ para GitHub Pages, Vercel o Netlify.

    python scripts/build_site.py [--app-url https://ficha-lote.onrender.com] [--repo-url https://github.com/...]

La demo es la misma interfaz de static/ en modo demo: lee site/data/*.json
(generados con scripts/precompute_demos.py) en lugar de llamar a la API.
"""
import argparse
import base64
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMOS = ["salta", "impenetrable", "pergamino"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "_site"))
    ap.add_argument("--app-url", default=os.environ.get("APP_URL", ""))
    ap.add_argument("--repo-url", default=os.environ.get("REPO_URL", ""))
    a = ap.parse_args()
    out = Path(a.out)
    shutil.rmtree(out, ignore_errors=True)

    # Demo = app estática + resultados precalculados
    shutil.copytree(ROOT / "static", out / "demo")
    shutil.copytree(ROOT / "site" / "data", out / "demo" / "data")
    cfg = {"appUrl": a.app_url or None}
    (out / "demo" / "config.js").write_text(f"window.FICHA_DEMO = {json.dumps(cfg)};\n")

    # Landing
    html = (ROOT / "site" / "index.html").read_text()
    html = html.replace("REPO_URL_PLACEHOLDER", a.repo_url or "#")
    if a.app_url:
        html = html.replace("APP_URL_PLACEHOLDER", a.app_url)
    else:  # sin app desplegada, el botón lleva a la demo
        html = html.replace('href="APP_URL_PLACEHOLDER" data-app>Analizar mi lote', 'href="demo/">Abrir la demo')
    if not a.repo_url:
        html = html.replace('\n        <a class="btn btn-ghost" href="#">Ver el código</a>', "")
    (out / "index.html").write_text(html)
    for f in ["landing.css", "landing.js"]:
        shutil.copy(ROOT / "site" / f, out / f)

    # Imágenes del hero y de las tarjetas, extraídas de los resultados
    (out / "img").mkdir()
    for key in DEMOS:
        imgs = json.loads((ROOT / "site" / "data" / f"{key}.json").read_text())["result"]["images"]
        pairs = {"antes": imgs.get("before"), "despues": imgs.get("after_overlay") or imgs.get("after")}
        for label, im in pairs.items():
            if im and im.get("image"):
                (out / "img" / f"{key}-{label}.jpg").write_bytes(base64.b64decode(im["image"].split(",", 1)[1]))
    (out / ".nojekyll").write_text("")
    print(f"sitio en {out}")


if __name__ == "__main__":
    main()
