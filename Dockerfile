# Deployment image for the ASDT backend.
#
# Uses requirements-deploy.txt rather than requirements.txt: the full list pulls
# geopandas/rasterio/GDAL, which need system libraries this base image does not
# carry and which nothing in the import chain actually uses.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# libpq is needed by psycopg2 at runtime; curl is for the health check.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-deploy.txt .
RUN pip install --no-cache-dir -r requirements-deploy.txt

COPY . .

# Tables are created from the ORM at startup; there are no migrations.
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 8000
CMD ["/entrypoint.sh"]
