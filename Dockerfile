FROM python:3.12-slim

# rasterio (GDAL) necesita libexpat, que no viene en la imagen slim
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

# Hugging Face Spaces corre el contenedor con el usuario 1000
RUN useradd -m -u 1000 user
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY static ./static
COPY demo ./demo

USER user
ENV PORT=7860 \
    CACHE_DIR=/tmp/ficha-cache \
    MALLOC_ARENA_MAX=2
EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
