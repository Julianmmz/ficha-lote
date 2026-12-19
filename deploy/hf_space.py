"""Sube la app a un Space de Hugging Face (SDK Docker). Lo usa el workflow de GitHub Actions."""
import os
import shutil
import tempfile
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parent.parent
FILES = ["Dockerfile", "requirements.txt", "app", "static", "demo"]

SPACE_README = """---
title: Ficha satelital del lote
emoji: 🛰️
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
short_description: Chequeo de deforestación EUDR, NDVI y suelo por lote
---

# Ficha satelital del lote

Chequeo satelital de deforestación posterior a 2020 (EUDR), historia productiva (NDVI) y suelo para lotes agrícolas.

Código fuente: https://github.com/{repo}
"""


def main():
    api = HfApi(token=os.environ["HF_TOKEN"])
    space = os.environ.get("HF_SPACE") or f"{api.whoami()['name']}/ficha-lote"
    api.create_repo(space, repo_type="space", space_sdk="docker", exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        for f in FILES:
            src = ROOT / f
            if src.is_dir():
                shutil.copytree(src, out / f, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            else:
                shutil.copy2(src, out / f)
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        (out / "README.md").write_text(SPACE_README.format(repo=repo), encoding="utf-8")
        api.upload_folder(
            folder_path=out,
            repo_id=space,
            repo_type="space",
            commit_message=f"Deploy {os.environ.get('GITHUB_SHA', '')[:7]}",
            delete_patterns=["*"],  # el Space queda igual a lo que se sube
        )
    print(f"Publicado en https://huggingface.co/spaces/{space}")


if __name__ == "__main__":
    main()
