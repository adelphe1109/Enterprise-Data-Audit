FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Dépendances système minimales (psycopg[binary] n'en a pas besoin, mais openpyxl/pandas ok sans libs)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
RUN pip install --upgrade pip && pip install -e ".[dev]"

# Préinstalle les extensions DuckDB (postgres_scanner) au build.
# Si le réseau n'est pas disponible au build, retirer cette ligne : l'extension
# sera installée à l'usage au premier snapshot (via INSTALL dans le code).
RUN python -c "import duckdb; c = duckdb.connect(); c.execute('INSTALL postgres_scanner'); c.close()"

COPY . .

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]