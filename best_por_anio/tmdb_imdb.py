#!/usr/bin/env python3
"""Segunda pasada de best_por_anio: obtiene imdb_id vía /movie/{tmdb_id}/external_ids
para las filas que lo tienen en tmdb_id pero no en imdb_id.

Una petición por tmdb_id único (las películas repetidas entre listas heredan
el resultado). Reanudable: salta las que ya tienen imdb_id. Guarda tras cada 25.

Uso: .venv/bin/python -u best_por_anio/tmdb_imdb.py
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

from comunes import CATEGORIAS, escribir_salida

BASE = Path(__file__).resolve().parent        # código: .env, subprocess cwd
RAIZ = BASE.parent
DATOS = BASE.parent / "data" / BASE.name      # datos: <repo>/data/<dataset>
DATOS.mkdir(parents=True, exist_ok=True)
API = "https://api.themoviedb.org/3"
PAUSA = 1.0
RITMO_TOPE = 12.0    # tope seguro de req/s a TMDb (su techo blando es ~40 req/s por IP)
REINTENTOS = 4


def cargar_token() -> str:
    for ruta in (BASE / ".env", RAIZ / ".env"):
        if ruta.exists():
            load_dotenv(ruta)
            token = os.environ.get("TMDB_READ_TOKEN", "").strip()
            if token:
                return token
    sys.exit("Falta TMDB_READ_TOKEN en .env")


def main():
    global PAUSA
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ritmo", type=float, default=1.0, metavar="N",
                    help="peticiones a TMDb por segundo (defecto 1; tope seguro 12)")
    args = ap.parse_args()

    ritmo = args.ritmo
    if ritmo <= 0:
        ap.error("--ritmo debe ser mayor que 0")
    if ritmo > RITMO_TOPE:
        print(f"Aviso: --ritmo {ritmo:g} supera el tope seguro; ejecutando al "
              f"máximo seguro de {RITMO_TOPE:g} req/s.")
        ritmo = RITMO_TOPE
    PAUSA = 1.0 / ritmo

    ruta = DATOS / "best_trabajo.json"
    if not ruta.exists():
        sys.exit("No existe best_trabajo.json: ejecuta antes extraer_best.py.")
    listas: dict[str, list[dict]] = json.loads(ruta.read_text(encoding="utf-8"))
    token = cargar_token()

    todas = [p for cat in CATEGORIAS for p in listas[cat]]
    # una petición por tmdb_id único
    por_tmdb: dict[int, list[dict]] = {}
    for p in todas:
        if p.get("tmdb_id") and not p.get("imdb_id"):
            por_tmdb.setdefault(p["tmdb_id"], []).append(p)
    pendientes = sorted(por_tmdb)
    print(f"{len(pendientes)} tmdb_id únicos sin imdb_id (~{len(pendientes) * PAUSA / 60:.0f} min).")
    if not pendientes:
        return 0

    sin_imdb = 0
    with httpx.Client(headers={"Accept": "application/json",
                               "Authorization": f"Bearer {token}"}, timeout=20) as c:
        for n, tmdb_id in enumerate(pendientes, 1):
            imdb = None
            for intento in range(REINTENTOS):
                try:
                    r = c.get(f"{API}/movie/{tmdb_id}/external_ids")
                    if r.status_code == 429 and intento < REINTENTOS - 1:
                        time.sleep(2 ** (intento + 2))
                        continue
                    r.raise_for_status()
                    imdb = r.json().get("imdb_id") or ""
                    break
                except Exception:
                    if intento == REINTENTOS - 1:
                        print(f"  [{n}/{len(pendientes)}] tmdb {tmdb_id}: ERROR, sigo")
                    else:
                        time.sleep(3)
            if imdb is None:
                continue
            for p in por_tmdb[tmdb_id]:
                p["imdb_id"] = imdb
            if not imdb:
                sin_imdb += 1
            if n % 25 == 0 or n == len(pendientes):
                escribir_salida(listas, DATOS)
            time.sleep(PAUSA)

    escribir_salida(listas, DATOS)
    con = sum(1 for p in todas if p.get("imdb_id"))
    print(f"FIN: {con} filas con imdb_id; {sin_imdb} tmdb_id sin imdb en TMDb.")
    return 0


if __name__ == "__main__":
    sys.exit(main())