"""Precalcula los lotes de ejemplo para la demo estática (site/data/*.json y *.pdf).

Uso: levantar la app (uvicorn app.main:app --port 8000) y correr
    python scripts/precompute_demos.py [--base http://localhost:8000]
"""
import argparse
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "site" / "data"
DEMOS = ["salta", "impenetrable", "pergamino"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("demos", nargs="*", default=DEMOS)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=a.base, timeout=600) as c:
        for key in a.demos:
            f = json.loads((ROOT / "demo" / f"{key}.geojson").read_text())
            res = c.post("/api/analyze", json={"geometry": f["geometry"], "name": f["properties"]["name"]})
            res.raise_for_status()
            result = res.json()
            hist = c.post(f"/api/history/{result['id']}")
            hist.raise_for_status()
            pdf = c.get(f"/api/report/{result['id']}.pdf")
            pdf.raise_for_status()
            (OUT / f"{key}.json").write_text(json.dumps({"result": result, "history": hist.json()}, ensure_ascii=False, separators=(",", ":")))
            (OUT / f"{key}.pdf").write_bytes(pdf.content)
            print(f"{key}: {result['forest']['status'] if 'forest' in result else ''} json={(OUT / f'{key}.json').stat().st_size // 1024} KB pdf={len(pdf.content) // 1024} KB")


if __name__ == "__main__":
    main()
