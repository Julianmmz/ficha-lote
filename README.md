# Ficha satelital del lote

![tests](https://github.com/Julianmmz/ficha-lote/actions/workflows/ci.yml/badge.svg)

**[Ver la demo →](https://julianmmz.github.io/ficha-lote/)** (resultados reales precalculados de tres lotes de ejemplo)

Chequeo satelital de **deforestación posterior al 31/12/2020** para lotes agrícolas, pensado para la trazabilidad de soja libre de deforestación que exige el **Reglamento (UE) 2023/1115 (EUDR)**.

Dibujás o subís el polígono del campo (KML o GeoJSON) y la app:

1. Lee 25 años de datos de cobertura de bosque (Hansen Global Forest Change, 30 m) solo para el área del lote.
2. Calcula el bosque que había al 31/12/2020 y cuánto se perdió después, año por año.
3. Busca la imagen Sentinel-2 más limpia de 2020 y la más reciente, midiendo las nubes **sobre el lote** (no en toda la escena).
4. Muestra un comparador antes/después, el mapa de pérdidas y genera un **informe PDF**.
5. Estima las **propiedades del suelo** (0–30 cm): textura, materia orgánica, pH, CIC y relación C/N.
6. Calcula un **puntaje del lote** (0–100) que combina productividad, manejo, tendencia y suelo, con el desglose visible.
7. Arma la **historia productiva** del lote: NDVI mensual desde 2019, el cultivo probable de cada campaña, si hubo cambio de uso del suelo (monte → agricultura) y un mapa de **ambientes** (zonas de productividad relativa).

![demo](docs/screenshot.png)

## Cómo funciona

| Paso | Detalle |
|---|---|
| Bosque | Píxeles con cobertura de copa ≥ 10 % en 2000 (definición FAO/EUDR) sin pérdida entre 2001 y 2020 |
| Pérdida post-corte | `lossyear` ≥ 2021 sobre ese bosque, con área geodésica real por píxel |
| Alerta | Pérdida ≥ 0,5 ha (unidad mínima de bosque FAO) |
| Imágenes | Sentinel-2 L2A COG en AWS (`sentinel-cogs`), selección por banda SCL recortada al lote |
| Lectura | Solo se descargan los bytes del recorte (HTTP range requests sobre GeoTIFF/COG), sin bajar tiles enteros |

| NDVI mensual | Por mes, la escena con menos nubes sobre el lote (SCL), NDVI mediano y rango p10–p90; ~90 escenas en ~15 s |
| Cultivo por campaña | Heurística sobre la curva julio–junio: mes del pico de verano, pico invernal (fina) y mínimo anual. Si el NDVI nunca baja de 0,3 se trata de vegetación permanente (monte o pastura) |
| Ambientes | NDVI pico de verano por píxel ÷ mediana del lote, promediado en las campañas agrícolas: baja (< 0,93), media o alta (> 1,07) |

| Suelo | SoilGrids 2.0 (ISRIC, 250 m), promedio ponderado 0–5, 5–15 y 15–30 cm. Un índice propio de tiles para Argentina (`app/soilgrids_index_ar.json`) evita bajar el VRT global de 6 MB por capa: ~2 s por lote |

| Puntaje | Productividad (NDVI pico 0,60→0, 0,90→100), manejo (cobertura verde y doble cultivo), tendencia del pico y suelo (MO, pH, CIC). Pesos 35/25/15/25; exige 2+ campañas agrícolas. Es un índice comparativo, no una tasación |

El chequeo de bosque de un lote de ~1.700 ha tarda unos 5–10 segundos y la historia productiva unos 15 más (se cachea por mes).

## Correr localmente

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Abrí http://localhost:8000 y probá los ejemplos: Anta (Salta), con desmonte en 2024–2025 que el NDVI confirma como cambio de uso en la campaña 2025/26; El Impenetrable, con monte intacto; y un lote agrícola de Pergamino con soja y maíz.

Con Docker:

```bash
docker build -t ficha-lote . && docker run -p 8000:7860 ficha-lote
```

## Publicación en Render

El archivo `render.yaml` define el servicio (Docker, plan gratuito). Para publicarlo: en [Render](https://render.com), **New → Blueprint**, elegí este repositorio y **Apply**. Después, cada push a `main` se vuelve a publicar solo.

En el plan gratuito el servicio se duerme tras 15 minutos sin visitas y la primera consulta tarda en despertarlo. La app usa menos de 300 MB de RAM aun con lotes de 18.000 ha (probado con el contenedor limitado a 512 MB): GDAL tiene la cache acotada y `MALLOC_ARENA_MAX=2` evita que la memoria crezca entre pedidos.

## Sitio y demo estática (GitHub Pages)

`site/` tiene la página de presentación; la demo es la misma interfaz de `static/` en modo demo (`window.FICHA_DEMO`), que en lugar de llamar a la API lee los resultados de `site/data/`. No necesita servidor.

```bash
# 1. regenerar los resultados de los lotes de ejemplo (con la app corriendo en :8000)
python scripts/precompute_demos.py
# 2. armar el sitio en _site/
python scripts/build_site.py --app-url https://tu-app.onrender.com
```

El workflow `pages.yml` lo publica en cada push a `main` (Settings → Pages → Source: **GitHub Actions**). Si definís la variable del repo `APP_URL` con la URL de Render, la landing y la demo enlazan a la app completa. `_site/` también se puede subir tal cual a Vercel o Netlify.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Los tests no usan la red: las fuentes de datos se simulan con datos sintéticos (desmonte de un año dado, curvas NDVI de soja, maíz, trigo/soja de 2da y monte). Corren en GitHub Actions en cada push.

## API

- `POST /api/parse`: archivo KML/GeoJSON → geometría validada
- `POST /api/analyze` `{geometry, name}` → resultado, polígonos de pérdida e imágenes
- `POST /api/history/{id}` → serie NDVI, campañas, indicadores y ambientes
- `GET /api/report/{id}.pdf` → informe

## Limitaciones

Es un análisis **indicativo**, no una certificación. Hansen mide pérdida de cobertura arbórea (incluye incendios y tala de plantaciones) y en bosques secos del Chaco puede omitir desmontes parciales. Para la EUDR conviene contrastar con el mapa JRC GFC2020, MapBiomas y el Ordenamiento Territorial de Bosques Nativos (Ley 26.331).

El cultivo por campaña es una **inferencia** a partir de la curva NDVI: distingue bien fina/verano, temprano/tardío y monte/agricultura, pero no separa con certeza soja de maíz tardío. El NDVI no mide nutrientes del suelo, y los datos de SoilGrids son estimaciones de un modelo global a 250 m: sirven para caracterizar el lote, no para decidir una fertilización (para eso hace falta un análisis de laboratorio).

## Próximos pasos

- Cartas de suelo e índice de productividad del INTA
- Cruce con OTBN (zonas rojas/amarillas) y JRC GFC2020

## Datos

Poggio, L. et al. 2021, *SoilGrids 2.0*, SOIL 7. Hansen, M. C. et al. 2013, *High-Resolution Global Maps of 21st-Century Forest Cover Change*, Science 342. Datos de Sentinel-2: ESA/Copernicus vía AWS Open Data.
