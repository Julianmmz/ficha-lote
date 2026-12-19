import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_build_site(tmp_path):
    out = tmp_path / "site"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_site.py"), "--out", str(out), "--app-url", "https://app.example"], check=True)
    assert "window.FICHA_DEMO" in (out / "demo" / "config.js").read_text()
    assert '"appUrl": "https://app.example"' in (out / "demo" / "config.js").read_text()
    html = (out / "index.html").read_text()
    assert "PLACEHOLDER" not in html and "https://app.example" in html
    for key in ["salta", "impenetrable", "pergamino"]:
        d = json.loads((out / "demo" / "data" / f"{key}.json").read_text())
        assert {"result", "history"} <= d.keys() and d["result"]["geometry"]
        assert (out / "demo" / "data" / f"{key}.pdf").stat().st_size > 1000
        assert (out / "img" / f"{key}-despues.jpg").exists()
    # la demo usa rutas relativas (sirve desde un subdirectorio)
    assert 'src="/' not in (out / "demo" / "index.html").read_text()
