#!/usr/bin/env sh
set -eu

echo "==> Ensuring PostGIS extension is enabled (if database is reachable)..."
python - <<'PY'
import os
import re
import sys

db_url = re.sub(r"\s+", "", os.getenv("DATABASE_URL", ""))
if db_url:
    try:
        import psycopg
        with psycopg.connect(db_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS postgis;")
        print("PostGIS extension verified via DATABASE_URL.")
    except Exception as exc:
        print(f"Warning: could not auto-enable PostGIS ({exc}); continuing to migrate...", file=sys.stderr)
PY

echo "==> Running database migrations..."
python manage.py migrate --noinput

if [ -z "${REDIS_URL:-}" ]; then
    echo "==> REDIS_URL not set; ensuring Django database cache table exists..."
    python manage.py createcachetable
fi

if [ "${SEED_DEMO_DATA:-0}" = "1" ]; then
    echo "==> Seeding demo data (SEED_DEMO_DATA=1)..."
    python manage.py seed_demo_data
fi

exec gunicorn config.wsgi:application \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers "${WEB_CONCURRENCY:-2}" \
    --timeout "${GUNICORN_TIMEOUT:-120}"
