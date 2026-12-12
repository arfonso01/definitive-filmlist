#!/usr/bin/env bash
# Arranque del backend RSS: inicializa el volumen editable /data y lanza uvicorn.
#
#   - El volumen /data contiene los datasets (editables) y la configuración (.env).
#   - En el PRIMER arranque se siembran desde /origen (los originales de la imagen).
#   - En arranques posteriores NO se toca lo que el usuario haya editado.
#   - El token de TMDb se inyecta por entorno / secreto (TMDB_READ_TOKEN); nunca
#     queda horneado en la imagen.
set -e

DATA_DIR="${DATA_DIR:-/data}"
PORT="${PORT:-8738}"
ORIGEN="/origen"

mkdir -p "$DATA_DIR"

# Datasets: solo si el volumen todavía no los tiene (preserva ediciones del usuario).
if [ ! -d "$DATA_DIR/top1000" ]; then
    echo "[entrypoint] Volumen vacío: copiando datasets a $DATA_DIR…"
    for d in top1000 top1000_series top100_current best_por_anio; do
        cp -a "$ORIGEN/$d" "$DATA_DIR/$d"
    done
fi

# Configuración editable: la plantilla como .env solo si aún no existe.
if [ ! -f "$DATA_DIR/.env" ]; then
    cp "$ORIGEN/.env.example" "$DATA_DIR/.env"
fi

echo "[entrypoint] Backend RSS en 0.0.0.0:$PORT (DATA_DIR=$DATA_DIR)…"
exec uvicorn app:app --host 0.0.0.0 --port "$PORT"