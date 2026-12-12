#!/usr/bin/env python3
"""Enriquece ranking_completo.json/csv con imdb_id y tmdb_id usando la API de TMDb.

Script aparte: no modifica extraer.py ni descargar_todo.py.

Credencial: token de lectura de la API (read access token, JWT), se lee de
top100_current/.env o del .env de la raíz del proyecto:
    TMDB_READ_TOKEN=eyJ...(jwt)
(obtener en https://www.themoviedb.org/settings/api → "API Read Access Token";
 requiere tener cuenta y aceptar las condiciones de uso de la API)

Uso:
    .venv/bin/python top100_current/tmdb_enriquecer.py            # enriquece las que faltan (reanudable)
    .venv/bin/python top100_current/tmdb_enriquecer.py --repasar  # repite TODAS aunque ya tengan ID

Comportamiento:
- 1 búsqueda GET /search/movie por película (título en español + año), ~1 req/s.
  Si da 0 resultados, reintentos progresivos: sin idioma y luego sin año.
- Emparejamiento: se toma el primer resultado de la búsqueda COHERENTE CON EL
  AÑO del ranking (±1); si el primero no cuadra de año se baja por la lista de
  relevancia (caso "El retorno del Jedi" → Star Wars 1977). El título puede
  variar respecto a FilmAffinity (criterio validado manualmente sobre 53 casos).
  Si ningún candidato cuadra de año, se asigna el primero con aviso tmdb_aviso.
- Guarda progreso tras cada película: es interrumpible y reanudable.
- Actualiza ranking_completo.json/csv añadiendo: tmdb_id, imdb_id,
  tmdb_name, tmdb_year, tmdb_estado (exacto | aproximado | sin_resultado | pendiente).
- Las que TMDb no devuelva se listan en tmdb_revisar.csv.
"""
import argparse
import csv
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

import httpx
from dotenv import load_dotenv
import os

from comunes import escribir_salida

BASE = Path(__file__).resolve().parent        # código: .env, subprocess cwd
RAIZ = BASE.parent
DATOS = BASE.parent / "data" / BASE.name      # datos: <repo>/data/<dataset>
DATOS.mkdir(parents=True, exist_ok=True)
API = "https://api.themoviedb.org/3"
PAUSA = 1.0          # segundos entre peticiones (~1 req/s, muy por debajo del límite)
RITMO_TOPE = 12.0    # tope seguro de req/s a TMDb (su techo blando es ~40 req/s por IP)
REINTENTOS = 4


def cargar_token() -> str:
    for ruta in (BASE / ".env", RAIZ / ".env"):
        if ruta.exists():
            load_dotenv(ruta)
            token = os.environ.get("TMDB_READ_TOKEN", "").strip()
            if token:
                return token
    sys.exit("No encontré TMDB_READ_TOKEN en top100_current/.env ni en el .env de la raíz. "
             "Crea el fichero con: TMDB_READ_TOKEN=tu_token_de_lectura")


def normalizar(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    t = t.lower()
    t = re.sub(r"\b(the|el|la|los|las|un|una|a|de|del)\b", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def semejanza(a: str, b: str) -> float:
    """Semejanza simple por palabras (Jaccard sobre tokens)."""
    sa, sb = set(normalizar(a).split()), set(normalizar(b).split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def buscar(client: httpx.Client, titulo: str, anio: str) -> list[dict]:
    """Busca en TMDb con el año del ranking (filtro exacto de la API). Si hay 0
    resultados (TMDb puede fechar el estreno distinto, p. ej. miniseries),
    reintentos progresivos: primero sin idioma, luego sin año; el margen ±1
    se aplica siempre en mejor_coincidencia() en local."""
    params = {"query": titulo, "year": anio, "language": "es-ES",
              "include_adult": "false", "page": 1}
    r = client.get(f"{API}/search/movie", params=params)
    r.raise_for_status()
    resultados = r.json().get("results", [])
    if not resultados:  # rescate 1: quitar el idioma (título local sin traducir)
        params.pop("language")
        time.sleep(PAUSA)
        r = client.get(f"{API}/search/movie", params=params)
        r.raise_for_status()
        resultados = r.json().get("results", [])
    if not resultados:  # rescate 2: quitar el año (fecha de estreno distinta en TMDb)
        params.pop("year")
        time.sleep(PAUSA)
        r = client.get(f"{API}/search/movie", params=params)
        r.raise_for_status()
        resultados = r.json().get("results", [])
    return resultados


def mejor_coincidencia(peli: dict, resultados: list[dict]) -> tuple[dict | None, str | None]:
    """Primer resultado de TMDb COHERENTE CON EL AÑO del ranking; si el primero
    no cuadra de año, se baja por la lista en orden de relevancia (evita el caso
    "Retorno del Jedi" → Star Wars 1977). Si ninguno cuadra, se toma el primero
    con aviso. Devuelve (película, aviso)."""
    if not resultados:
        return None, None
    anio_peli = int(peli["anio"]) if peli["anio"].isdigit() else None

    def año(r):
        ty = (r.get("release_date") or "")[:4]
        return int(ty) if ty.isdigit() else None

    aviso = None
    if anio_peli is not None:
        # 1º candidato cuyo año coincida (o a lo sumo ±1, por estrenos por países)
        for r in resultados:
            ty = año(r)
            if ty is not None and abs(ty - anio_peli) <= 1:
                return r, None
        # ninguno cuadra: primer resultado con aviso
        ty = año(resultados[0])
        if ty is not None and abs(ty - anio_peli) > 2:
            aviso = f"año TMDB {ty} vs ranking {anio_peli} (¿remake?)"
    return resultados[0], aviso


def anotar_revisar(rev: dict, peli: dict, resultados: list) -> None:
    """Anota los candidatos de esta pasada en `rev` (dict por fa_id)."""
    rev[peli["fa_id"]] = {
        "n_resultados": len(resultados),
        "candidatos": " | ".join(f"{r.get('title')} ({r.get('release_date','')[:4]})"
                                 for r in resultados[:5]),
    }


def main() -> int:
    global PAUSA
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repasar", action="store_true",
                    help="repite también las películas que ya tienen tmdb_id")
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

    ruta_datos = DATOS / "ranking_completo.json"
    if not ruta_datos.exists():
        sys.exit("No existe ranking_completo.json: ejecuta antes descargar_todo.py.")
    token = cargar_token()
    peliculas = json.loads(ruta_datos.read_text(encoding="utf-8"))

    # sin_resultado es veredicto: NO se re-busca en cada ejecución (para
    # re-buscarlas a propósito está --repasar, que el pipeline no usa).
    # El estado "error" (fallo de red) SÍ sigue pendiente: es reintentable.
    pendientes = [p for p in peliculas
                  if args.repasar or (not p.get("tmdb_id")
                                      and p.get("tmdb_estado") != "sin_resultado")]
    print(f"{len(peliculas)} películas; {len(pendientes)} por enriquecer "
          f"(~{len(pendientes) * PAUSA / 60:.0f} min a {ritmo:g} req/s).")

    revisados = 0
    rev_nuevo: dict[int, dict] = {}  # candidatos de ESTA pasada, por fa_id

    try:
        with httpx.Client(headers={"Accept": "application/json",
                                   "Authorization": f"Bearer {token}"}, timeout=20) as c:
            for n, peli in enumerate(pendientes, 1):
                ok = False
                for intento in range(REINTENTOS):
                    try:
                        resultados = buscar(c, peli["titulo"], peli["anio"])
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
                    peli["tmdb_estado"] = "error"
                    print(f"  [{n}/{len(pendientes)}] pos {peli['posicion']}: ERROR de red, sigo")
                    continue

                match, aviso = mejor_coincidencia(peli, resultados)
                if match:
                    peli["tmdb_id"] = match["id"]
                    peli["imdb_id"] = match.get("imdb_id") or ""
                    peli["tmdb_name"] = match.get("title", "")
                    peli["tmdb_year"] = (match.get("release_date") or "")[:4]
                    mismo_titulo = normalizar(peli["titulo"]) == normalizar(match.get("title", ""))
                    peli["tmdb_estado"] = "exacto" if (mismo_titulo and peli["tmdb_year"] == peli["anio"]) else "aproximado"
                    if aviso:
                        peli["tmdb_aviso"] = aviso
                else:
                    peli["tmdb_id"] = None
                    peli["imdb_id"] = ""
                    peli["tmdb_estado"] = "sin_resultado"
                    revisados += 1
                    anotar_revisar(rev_nuevo, peli, resultados)

                if n % 25 == 0 or n == len(pendientes):
                    escribir_salida(peliculas, DATOS)
                print(f"  [{n}/{len(pendientes)}] pos {peli['posicion']} "
                      f"{peli['titulo']!r}: {peli['tmdb_estado']}"
                      + (f" tmdb={peli['tmdb_id']} imdb={peli['imdb_id']}" if match else ""))
                time.sleep(PAUSA)
    except KeyboardInterrupt:
        print("\nInterrumpido; progreso guardado. Relanza para continuar.")
    finally:
        escribir_salida(peliculas, DATOS)

    # tmdb_revisar.csv SIEMPRE se regenera desde el dataset final: solo las
    # películas que quedan en sin_resultado. Los candidatos del análisis previo
    # se conservan por fa_id (los no re-buscados no pierden historial; los
    # re-buscados aportan datos nuevos). Así el CSV nunca arrastra filas de
    # películas ya resueltas (filas fantasma) ni se queda obsoleto.
    rev_prev: dict[str, dict] = {}
    ruta_rev = DATOS / "tmdb_revisar.csv"
    if ruta_rev.exists():
        with open(ruta_rev, newline="", encoding="utf-8") as f:
            for fila in csv.DictReader(f):
                if fila.get("fa_id"):
                    rev_prev[fila["fa_id"]] = fila
    with open(ruta_rev, "w", newline="", encoding="utf-8") as f:
        fil = csv.writer(f)
        fil.writerow(["posicion", "titulo_ranking", "anio", "fa_id", "n_resultados", "candidatos"])
        for p in peliculas:
            if p.get("tmdb_estado") != "sin_resultado":
                continue
            fa = str(p["fa_id"])
            nuevo = rev_nuevo.get(p["fa_id"], {})  # claves int
            prev = rev_prev.get(fa, {})            # claves str (del CSV)
            fil.writerow([p.get("posicion"), p.get("titulo", ""), p.get("anio", ""), fa,
                          nuevo.get("n_resultados", prev.get("n_resultados", "")),
                          nuevo.get("candidatos", prev.get("candidatos", ""))])
    print(f"Revisión manual: {ruta_rev}")

    exactos = sum(1 for p in peliculas if p.get("tmdb_id"))
    sin_id = len(peliculas) - exactos
    avisos = sum(1 for p in peliculas if p.get("tmdb_aviso"))
    print(f"\nFIN: {exactos} películas con ID asignado; {sin_id} sin resultado en TMDb; "
          f"{avisos} con aviso de año (posible remake)."
          + (f" Ver {DATOS / 'tmdb_revisar.csv'}" if revisados else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())