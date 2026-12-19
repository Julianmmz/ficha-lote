"""Configuración de GDAL para leer COGs remotos con pocas peticiones HTTP."""
import os

for k, v in {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",  # no listar el "directorio" remoto al abrir
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.vrt",
    "GDAL_INGESTED_BYTES_AT_OPEN": "32768",  # leer el encabezado en una sola petición
    "GDAL_HTTP_MULTIRANGE": "YES",
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
    "GDAL_HTTP_MAX_RETRY": "3",
    "GDAL_HTTP_RETRY_DELAY": "1",
    "VSI_CACHE": "TRUE",
    "VSI_CACHE_SIZE": "4000000",  # 4 MB por archivo remoto abierto
    "GDAL_CACHEMAX": "64",  # MB; por defecto GDAL toma el 5 % de la RAM de la máquina
}.items():
    os.environ.setdefault(k, v)
