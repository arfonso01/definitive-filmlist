#!/usr/bin/env bash
# Lanza el backend RSS con Docker. Lee la configuración del .env de la raíz.
set -euo pipefail
cd "$(dirname "$0")"

IMAGE=definitive-filmlist-backend

# Si no existe .env, se crea desde la plantilla: edítalo (TMDB_READ_TOKEN) y relanza.
if [ ! -f .env ]; then
    cp .env.example .env
    echo "[run-docker] Creado .env desde .env.example — edítalo (TMDB_READ_TOKEN) y vuelve a lanzar."
fi

# Puerto definido en el .env (por defecto 8738).
PORT="$(grep -E '^PORT=' .env | tail -1 | cut -d= -f2- || true)"
PORT="${PORT:-8738}"

mkdir -p data

docker build -t "$IMAGE" .
docker run --rm --env-file .env --env DATA_DIR=/data \
    --user "$(id -u):$(id -g)" \
    --publish "${PORT}:${PORT}" \
    --volume ./data:/data \
    "$IMAGE"
