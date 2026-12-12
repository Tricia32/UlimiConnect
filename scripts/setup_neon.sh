#!/usr/bin/env bash
# Reproducible Neon CLI setup script for Ulimi Connect (PostgreSQL 16 + PostGIS).
# Requires: npx (Node.js) and python3 with psycopg (available in backend/.venv).
set -euo pipefail

PROJECT_NAME="${NEON_PROJECT_NAME:-ulimi-connect}"
REGION_ID="${NEON_REGION_ID:-aws-eu-central-1}"
PG_VERSION="${NEON_PG_VERSION:-16}"
DB_NAME="${NEON_DB_NAME:-neondb}"
OUT_FILE="${NEON_ENV_OUT:-backend/.env.neon}"

echo "==> Checking Neon CLI authentication..."
npx --yes neonctl@latest me --output json >/dev/null

echo "==> Looking for existing Neon project '${PROJECT_NAME}'..."
PROJECT_ID="$(npx --yes neonctl@latest projects list --output json | python3 -c "
import json, sys
data = json.load(sys.stdin)
projects = data.get('projects', data) if isinstance(data, dict) else data
for p in projects:
    if p.get('name') == '${PROJECT_NAME}':
        print(p['id'])
        break
")"

if [ -z "${PROJECT_ID}" ]; then
  echo "==> Creating Neon project '${PROJECT_NAME}' (${REGION_ID}, PostgreSQL ${PG_VERSION})..."
  PROJECT_ID="$(npx --yes neonctl@latest projects create \
    --name "${PROJECT_NAME}" \
    --region-id "${REGION_ID}" \
    --pg-version "${PG_VERSION}" \
    --output json | python3 -c "import json, sys; d=json.load(sys.stdin); print((d.get('project') or d)['id'])")"
else
  echo "==> Found existing project: ${PROJECT_ID}"
fi

echo "==> Fetching pooled and direct connection strings..."
POOLED_URI="$(npx --yes neonctl@latest connection-string --project-id "${PROJECT_ID}" --database-name "${DB_NAME}" --pooled)"
DIRECT_URI="$(npx --yes neonctl@latest connection-string --project-id "${PROJECT_ID}" --database-name "${DB_NAME}")"

PYTHON_BIN="backend/.venv/bin/python"
if [ ! -x "${PYTHON_BIN}" ]; then
  PYTHON_BIN="python3"
fi

echo "==> Enabling PostGIS extension on '${DB_NAME}'..."
"${PYTHON_BIN}" - "${DIRECT_URI}" <<'PY'
import sys
import psycopg

uri = sys.argv[1]
with psycopg.connect(uri, autocommit=True) as conn:
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS postgis;")
        cur.execute("SELECT PostGIS_Full_Version();")
        version = cur.fetchone()[0]
        print("PostGIS ready:", version)
PY

umask 077
cat > "${OUT_FILE}" <<EOF
# Neon PostgreSQL + PostGIS credentials for Ulimi Connect (gitignored)
# Project: ${PROJECT_NAME} (${PROJECT_ID}) | Region: ${REGION_ID}

# Recommended for Render Web Service (DATABASE_URL env var):
DATABASE_URL=${POOLED_URI}

# Direct (unpooled) connection string (useful for psql / manual admin tasks):
DIRECT_DATABASE_URL=${DIRECT_URI}
EOF

echo "==> Saved credentials to ${OUT_FILE} (permissions 600, gitignored)."
