#!/usr/bin/env python3
"""Enriquece ranking_series.json/csv con tmdb_id usando la API de TMDb.

Adaptación de top1000/tmdb_enriquecer.py para series: búsqueda en /search/tv
y año de contraste = first_air_date. El tvdb_id NO se pide aquí (no viene en
los resultados de búsqueda); lo hace tmdb_tvdb.py después.

Mismo criterio de emparejamiento validado para películas: primer resultado de
la búsqueda COHERENTE CON EL AÑO del ranking (±1 por estrenos por país); si
ninguno cuadra, asigna el primero con aviso tmdb_aviso; sin resultados,
tmdb_estado="sin_resultado" y se lista en tmdb_revisar.csv.

Credencial: token de lectura de la API (read access token, JWT), se lee de
top1000_series/.env o del .env de la raíz del proyecto:
    TMDB_READ_TOKEN=eyJ...(jwt)

Uso:
    .venv/bin/python tmdb_enriquecer.py            # enriquece las que faltan (reanudable)
    .venv/bin/python tmdb_enriquecer.py --repasar  # repite TODAS aunque ya tengan ID
"""
import argparse
import csv
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import httpx
from dotenv import load_dotenv

from comunes import escribir_salida

BASE = Path(__file__).parent
RAIZ = BASE.parent
API = "https://api.themoviedb.org/3"
PAUSA = 1.0          # segundos entre peticiones (~1 req/s, muy por debajo del límite)
REINTENTOS = 4


def cargar_token() -> str:
    for ruta in (BASE / ".env", RAIZ / ".env"):
        if ruta.exists():
            load_dotenv(ruta)
            token = os.environ.get("TMDB_READ_TOKEN", "").strip()
            if token:
                return token
    sys.exit("No encontré TMDB_READ_TOKEN en top1000_series/.env ni en el .env de la raíz. "
             "Crea el fichero con: TMDB_READ_TOKEN=tu_token_de_lectura")


def normalizar(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    t = t.lower()
    t = re.sub(r"\b(the|el|la|los|las|un|una|a|de|del)\b", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def buscar(client: httpx.Client, titulo: str, anio: str) -> list[dict]:
    """Busca series en TMDb; si no hay resultados con el título en español,
    reintenta sin filtro de idioma (el título local puede no estar traducido)."""
    params = {"query": titulo, "first_air_date_year": anio, "language": "es-ES",
              "include_adult": "false", "page": 1}
    r = client.get(f"{API}/search/tv", params=params)
    r.raise_for_status()
    resultados = r.json().get("results", [])
    if not resultados:
        params.pop("language")
        time.sleep(PAUSA)
        r = client.get(f"{API}/search/tv", params=params)
        r.raise_for_status()
        resultados = r.json().get("results", [])
    return resultados


def mejor_coincidencia(serie: dict, resultados: list[dict]) -> tuple[dict | None, str | None]:
    """Primer resultado de TMDb COHERENTE CON EL AÑO del ranking (first_air_date
    ±1); si ninguno cuadra, el primero con aviso. Devuelve (serie, aviso)."""
    if not resultados:
        return None, None
    anio_serie = int(serie["anio"]) if serie["anio"].isdigit() else None

    def anio(r):
        ty = (r.get("first_air_date") or "")[:4]
        return int(ty) if ty.isdigit() else None

    aviso = None
    if anio_serie is not None:
        for r in resultados:
            ty = anio(r)
            if ty is not None and abs(ty - anio_serie) <= 1:
                return r, None
        ty = anio(resultados[0])
        if ty is not None and abs(ty - anio_serie) > 2:
            aviso = f"año TMDB {ty} vs ranking {anio_serie} (¿¿reinicio/remake?)"
    return resultados[0], aviso


def marcar_revisar(fil, serie, resultados):
    fil.writerow([serie["posicion"], serie["titulo"], serie["anio"], serie["fa_id"],
                  len(resultados),
                  " | ".join(f"{r.get('name')} ({r.get('first_air_date','')[:4]})"
                             for r in resultados[:5])])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repasar", action="store_true",
                    help="repite también las series que ya tienen tmdb_id")
    args = ap.parse_args()

    ruta_datos = BASE / "ranking_series.json"
    if not ruta_datos.exists():
        sys.exit("No existe ranking_series.json: ejecuta antes descargar_todo.py.")
    token = cargar_token()
    peliculas = json.loads(ruta_datos.read_text(encoding="utf-8"))

    pendientes = [p for p in peliculas if args.repasar or not p.get("tmdb_id")]
    print(f"{len(peliculas)} series; {len(pendientes)} por enriquecer "
          f"(~{len(pendientes) * PAUSA / 60:.0f} min a {PAUSA} req/s).")
    if not pendientes:
        return 0

    revisados = 0
    con_rev = open(BASE / "tmdb_revisar.csv", "w", encoding="utf-8", newline="")
    fil = csv.writer(con_rev)
    fil.writerow(["posicion", "titulo_ranking", "anio", "fa_id", "n_resultados", "candidatos"])

    try:
        with httpx.Client(headers={"Accept": "application/json",
                                   "Authorization": f"Bearer {token}"}, timeout=20) as c:
            for n, p in enumerate(pendientes, 1):
                ok = False
                for intento in range(REINTENTOS):
                    try:
                        resultados = buscar(c, p["titulo"], p["anio"])
                        ok = True
                        break
                    except httpx.HTTPStatusError as e:
                        if e.response.status_code == 429 and intento < REINTENTOS - 1:
                            time.sleep(2 ** (intento + 2))  # backoff ante límite de ritmo
                            continue
                        if intento < REINTENTOS - 1:
                            time.sleep(3)
                            continue
                        raise
                if not ok:
                    p["tmdb_estado"] = "error"
                    print(f"  [{n}/{len(pendientes)}] pos {p['posicion']}: ERROR de red, sigo")
                    continue

                match, aviso = mejor_coincidencia(p, resultados)
                if match:
                    p["tmdb_id"] = match["id"]
                    p["tmdb_name"] = match.get("name", "")
                    p["tmdb_year"] = (match.get("first_air_date") or "")[:4]
                    mismo_titulo = normalizar(p["titulo"]) == normalizar(match.get("name", ""))
                    p["tmdb_estado"] = "exacto" if (mismo_titulo and p["tmdb_year"] == p["anio"]) else "aproximado"
                    if aviso:
                        p["tmdb_aviso"] = aviso
                else:
                    p["tmdb_id"] = None
                    p["tmdb_estado"] = "sin_resultado"
                    revisados += 1
                    marcar_revisar(fil, p, resultados)

                if n % 25 == 0 or n == len(pendientes):
                    escribir_salida(peliculas, BASE)
                print(f"  [{n}/{len(pendientes)}] pos {p['posicion']} "
                      f"{p['titulo']!r}: {p['tmdb_estado']}"
                      + (f" tmdb={p['tmdb_id']}" if match else ""))
                time.sleep(PAUSA)
    except KeyboardInterrupt:
        print("\nInterrumpido; progreso guardado. Relanza para continuar.")
    finally:
        escribir_salida(peliculas, BASE)
        con_rev.close()

    exactos = sum(1 for p in peliculas if p.get("tmdb_id"))
    sin_id = len(peliculas) - exactos
    avisos = sum(1 for p in peliculas if p.get("tmdb_aviso"))
    print(f"\nFIN: {exactos} series con ID asignado; {sin_id} sin resultado en TMDb; "
          f"{avisos} con aviso de año."
          + (f" Ver {BASE / 'tmdb_revisar.csv'}" if revisados else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())