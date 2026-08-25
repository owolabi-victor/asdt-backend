# ASDT backend — deployment

FastAPI service for the Agentic Soil Digital Twin. Ingests sensor readings from
field nodes and stores them in Postgres.

## What runs

- `POST /sync/upload` — coordinator uploads readings (auth token is a **query
  parameter**, not a header)
- `GET /health` — health check used by the platform
- Tables are created from the ORM on startup; there are no migrations

## Deploying

Database is Neon (free tier, no expiry). The service is Render (free tier).
`DATABASE_URL` is set from Neon's connection string; `SECRET_KEY` is generated
by Render.

Build uses `Dockerfile.deploy` and `requirements-deploy.txt` — the full
`requirements.txt` pulls geopandas/rasterio/GDAL, which nothing in the import
chain uses and which will not build on the slim base image.
