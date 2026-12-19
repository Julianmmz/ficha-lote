# Ficha satelital del lote

Chequeo satelital de **deforestación posterior al 31/12/2020** para lotes agrícolas, pensado para la trazabilidad de soja libre de deforestación que exige el **Reglamento (UE) 2023/1115 (EUDR)**.

Dibujás o subís el polígono del campo (KML o GeoJSON) y la app:

1. Lee 25 años de datos de cobertura de bosque (Hansen Global Forest Change, 30 m) solo para el área del lote.
2. Calcula el bosque que había al 31/12/2020 y cuánto se perdió después, año por año.
3. Busca la imagen Sentinel-2 más limpia de 2020 y la más reciente, midiendo las nubes **sobre el lote** (no en toda la escena).
4. Muestra un comparador antes/después, el mapa de pérdidas y genera un **informe PDF**.
5. Arma la **historia productiva** del lote: NDVI mensual desde 2019, el cultivo probable de cada campaña, si hubo cambio de uso del suelo (monte → agricultura) y un mapa de **ambientes** (zonas de productividad relativa).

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

El chequeo de bosque de un lote de ~1.700 ha tarda unos 5–10 segundos y la historia productiva unos 15 más (se cachea por mes).

## Correr localmente

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Abrí http://localhost:8000 y probá los ejemplos: Anta (Salta), con desmonte en 2024–2025 que el NDVI confirma como cambio de uso en la campaña 2025/26; El Impenetrable, con monte intacto; y un lote agrícola de Pergamino con soja y maíz.

Con Docker:

```bash
docker build -t ficha-lote . && docker run -p 8000:8000 ficha-lote
```

## API

- `POST /api/parse`: archivo KML/GeoJSON → geometría validada
- `POST /api/analyze` `{geometry, name}` → resultado, polígonos de pérdida e imágenes
- `POST /api/history/{id}` → serie NDVI, campañas, indicadores y ambientes
- `GET /api/report/{id}.pdf` → informe

## Limitaciones

Es un análisis **indicativo**, no una certificación. Hansen mide pérdida de cobertura arbórea (incluye incendios y tala de plantaciones) y en bosques secos del Chaco puede omitir desmontes parciales. Para la EUDR conviene contrastar con el mapa JRC GFC2020, MapBiomas y el Ordenamiento Territorial de Bosques Nativos (Ley 26.331).

El cultivo por campaña es una **inferencia** a partir de la curva NDVI: distingue bien fina/verano, temprano/tardío y monte/agricultura, pero no separa con certeza soja de maíz tardío. El NDVI no mide nutrientes del suelo.

## Próximos pasos

- Datos de suelo (SoilGrids, cartas de suelo INTA)
- Cruce con OTBN (zonas rojas/amarillas) y JRC GFC2020

## Datos

Hansen, M. C. et al. 2013, *High-Resolution Global Maps of 21st-Century Forest Cover Change*, Science 342. Datos de Sentinel-2: ESA/Copernicus vía AWS Open Data.
