FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TIAMAT_DB_PATH=/app/data/serving.duckdb \
    TIAMAT_DUCKDB_MAX_MEMORY=256MB \
    TIAMAT_DUCKDB_THREADS=1

# Install slim serving-only dependencies (no xgboost/sklearn/pandas).
COPY pyproject.toml ./
COPY tiamat ./tiamat
RUN pip install --no-cache-dir .

# Bake serving.duckdb into the image so wake-ups don't re-download it.
ARG SNAPSHOT_URL
RUN test -n "$SNAPSHOT_URL" \
    && mkdir -p /app/data \
    && python -c "import sys, urllib.request, duckdb; dst='/app/data/serving.duckdb'; urllib.request.urlretrieve(sys.argv[1], dst); c=duckdb.connect(dst, read_only=True); n=c.execute('SELECT COUNT(*) FROM fact_forecasts').fetchone()[0]; c.close(); assert n > 0; print('Verified serving.duckdb:', n)" "$SNAPSHOT_URL"

CMD ["sh", "-c", "exec uvicorn tiamat.api:app --host 0.0.0.0 --port ${PORT:-8000}"]