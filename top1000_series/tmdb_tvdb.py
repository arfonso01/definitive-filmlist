#!/usr/bin/env python3
"""Segunda pasada: obtiene tvdb_id vía /tv/{tmdb_id}/external_ids.
(TMDb jubiló /tv/{id}/external, ahora da 404; /external_ids es el sucesor.)

La búsqueda de TMDb no incluye tvdb_id, así que se pide serie a serie.
Reanudable: salta las que ya tienen tvdb_id. Lee TMDB_READ_TOKEN de .env.

Uso: .venv/bin/python top1000_series/tmdb_tvdb.py
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

from comunes import escribir_salida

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

    ruta_datos = DATOS / "ranking_series.json"
    if not ruta_datos.exists():
        sys.exit("No existe ranking_series.json: ejecuta antes descargar_todo.py.")
    token = cargar_token()
    peliculas = json.loads(ruta_datos.read_text(encoding="utf-8"))
    pendientes = [p for p in peliculas
                  if not p.get("descartada")
                  and p.get("tmdb_id") and p.get("tvdb_id") is None]
    print(f"{len(pendientes)} series con tmdb_id sin tvdb_id "
          f"(~{len(pendientes) * PAUSA / 60:.0f} min).")
    if not pendientes:
        return 0

    sin_tvdb = 0
    with httpx.Client(headers={"Accept": "application/json",
                               "Authorization": f"Bearer {token}"}, timeout=20) as c:
        for n, p in enumerate(pendientes, 1):
            for intento in range(REINTENTOS):
                try:
                    r = c.get(f"{API}/tv/{p['tmdb_id']}/external_ids")
                    if r.status_code == 429 and intento < REINTENTOS - 1:
                        time.sleep(2 ** (intento + 2))
                        continue
                    r.raise_for_status()
                    p["tvdb_id"] = r.json().get("tvdb_id")
                    if p["tvdb_id"] is None:
                        sin_tvdb += 1
                    break
                except Exception:
                    if intento == REINTENTOS - 1:
                        print(f"  [{n}/{len(pendientes)}] pos {p['posicion']}: ERROR, sigo")
                    else:
                        time.sleep(3)
            if n % 25 == 0 or n == len(pendientes):
                escribir_salida(peliculas, DATOS)
            time.sleep(PAUSA)

    escribir_salida(peliculas, DATOS)
    con = sum(1 for p in peliculas if p.get("tvdb_id") is not None)
    print(f"FIN: {con} series con tvdb_id; {sin_tvdb} sin tvdb en TMDb.")
    return 0


if __name__ == "__main__":
    sys.exit(main())