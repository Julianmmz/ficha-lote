# Ficha satelital del lote

Chequeo satelital de **deforestación posterior al 31/12/2020** para lotes agrícolas, pensado para la trazabilidad de soja libre de deforestación que exige el **Reglamento (UE) 2023/1115 (EUDR)**.

Dibujás o subís el polígono del campo (KML o GeoJSON) y la app:

1. Lee 25 años de datos de cobertura de bosque (Hansen Global Forest Change, 30 m) solo para el área del lote.
2. Calcula el bosque que había al 31/12/2020 y cuánto se perdió después, año por año.
3. Busca la imagen Sentinel-2 más limpia de 2020 y la más reciente, midiendo las nubes **sobre el lote** (no en toda la escena).
4. Muestra un comparador antes/después, el mapa de pérdidas y genera un **informe PDF**.

![demo](docs/screenshot.png)

## Cómo funciona

| Paso | Detalle |
|---|---|
| Bosque | Píxeles con cobertura de copa ≥ 10 % en 2000 (definición FAO/EUDR) sin pérdida entre 2001 y 2020 |
| Pérdida post-corte | `lossyear` ≥ 2021 sobre ese bosque, con área geodésica real por píxel |
| Alerta | Pérdida ≥ 0,5 ha (unidad mínima de bosque FAO) |
| Imágenes | Sentinel-2 L2A COG en AWS (`sentinel-cogs`), selección por banda SCL recortada al lote |
| Lectura | Solo se descargan los bytes del recorte (HTTP range requests sobre GeoTIFF/COG), sin bajar tiles enteros |

Un análisis de ~1.700 ha tarda unos 5–10 segundos.

## Correr localmente

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Abrí http://localhost:8000 y probá los ejemplos (Anta en Salta con desmonte 2024–2025, El Impenetrable con monte intacto, y Pergamino, que es agrícola).

Con Docker:

```bash
docker build -t ficha-lote . && docker run -p 8000:8000 ficha-lote
```

## API

- `POST /api/parse`: archivo KML/GeoJSON → geometría validada
- `POST /api/analyze` `{geometry, name}` → resultado, polígonos de pérdida e imágenes
- `GET /api/report/{id}.pdf` → informe

## Limitaciones

Es un análisis **indicativo**, no una certificación. Hansen mide pérdida de cobertura arbórea (incluye incendios y tala de plantaciones) y en bosques secos del Chaco puede omitir desmontes parciales. Para la EUDR conviene contrastar con el mapa JRC GFC2020, MapBiomas y el Ordenamiento Territorial de Bosques Nativos (Ley 26.331).

## Próximos pasos

- Historia productiva del lote (NDVI 2017–hoy) y detección de rotación de cultivos
- Datos de suelo (SoilGrids, cartas de suelo INTA)
- Cruce con OTBN (zonas rojas/amarillas) y JRC GFC2020

## Datos

Hansen, M. C. et al. 2013, *High-Resolution Global Maps of 21st-Century Forest Cover Change*, Science 342. Datos de Sentinel-2: ESA/Copernicus vía AWS Open Data.
