#!/usr/bin/env python3
"""Enriquece las tres listas de best_por_anio con tmdb_id/imdb_id vía la API de
TMDb, UNA búsqueda por fa_id único (las películas repetidas entre listas o
años heredan la asignación).

Credencial: token de lectura (read access token, JWT) en best_por_anio/.env
(symlink a top1000/.env) o en el .env de la raíz:
    TMDB_READ_TOKEN=eyJ...

Criterio de búsqueda (las páginas best no dan el año de cada película; el año
de referencia es el de su PRIMERA aparición en la lista, y el margen ±1 de
mejor_coincidencia cubre los casos de películas que aparecen en varios años):
1. variantes de título: el título tal cual de FilmAffinity ("Titulo (Original)")
   y, si no, el título sin el paréntesis final.
2. por variante, cascada: año + es-ES -> año sin idioma -> sin año.
3. emparejamiento: primer resultado coherente con el año de referencia (±1);
   si hay varios candidatos de año, se consulta /movie/{id} (como mucho 3) y se
   prefiere el que incluya el país de FilmAffinity en origin_country (desempate
   blando: el país de FA es el de producción y TMDb puede etiquetarlo distinto).
   Si ningún candidato cuadra de año, se toma el primero con tmdb_aviso (>2 años).

Guarda progreso tras cada película: interrumpible y reanudable. Las sin
resultado se listan en tmdb_revisar.csv.

Uso:
    .venv/bin/python -u best_por_anio/tmdb_enriquecer.py            # solo las que faltan
    .venv/bin/python -u best_por_anio/tmdb_enriquecer.py --repasar  # repite todas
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

from comunes import CATEGORIAS, escribir_salida

BASE = Path(__file__).resolve().parent        # código: .env, subprocess cwd
RAIZ = BASE.parent
DATOS = BASE.parent / "data" / BASE.name      # datos: <repo>/data/<dataset>
DATOS.mkdir(parents=True, exist_ok=True)
API = "https://api.themoviedb.org/3"
PAUSA = 1.0          # ~1 req/s, muy por debajo del límite de TMDb
RITMO_TOPE = 12.0    # tope seguro de req/s a TMDb (su techo blando es ~40 req/s por IP)
REINTENTOS = 4
DETALLE_EN_EMPATE = 3  # como mucho 3 /movie/{id} cuando hay empate de año


def cargar_token() -> str:
    for ruta in (BASE / ".env", RAIZ / ".env"):
        if ruta.exists():
            load_dotenv(ruta)
            token = os.environ.get("TMDB_READ_TOKEN", "").strip()
            if token:
                return token
    sys.exit("No encontré TMDB_READ_TOKEN en best_por_anio/.env ni en el .env "
             "de la raíz.")


def normalizar(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    t = t.lower()
    t = re.sub(r"\b(the|el|la|los|las|un|una|a|de|del)\b", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def variantes_query(titulo: str) -> list[str]:
    """Variantes de búsqueda: el título tal cual y, si trae paréntesis final,
    también sin él ("Título (Original)" -> "Título")."""
    out = [titulo.strip()]
    sin = re.sub(r"\s*\([^()]*\)\s*$", "", titulo).strip()
    if sin and sin != titulo.strip():
        out.append(sin)
    return out


def buscar(client: httpx.Client, titulo: str, anio: str) -> list[dict]:
    """Cascada: año+es-ES -> año sin idioma -> sin año (mismo criterio que
    top1000/tmdb_enriquecer.py). Con anio vacío se empieza ya sin año."""
    params = {"query": titulo, "include_adult": "false", "page": 1}
    if anio:
        params["year"] = anio
        params["language"] = "es-ES"
    r = client.get(f"{API}/search/movie", params=params)
    r.raise_for_status()
    resultados = r.json().get("results", [])
    if not resultados and params.get("language"):  # rescate 1: quitar el idioma
        params.pop("language")
        time.sleep(PAUSA)
        r = client.get(f"{API}/search/movie", params=params)
        r.raise_for_status()
        resultados = r.json().get("results", [])
    if not resultados and params.get("year"):  # rescate 2: quitar el año
        params.pop("year")
        time.sleep(PAUSA)
        r = client.get(f"{API}/search/movie", params=params)
        r.raise_for_status()
        resultados = r.json().get("results", [])
    return resultados


def buscar_con_variantes(client: httpx.Client, titulo: str, anio: str) -> list[dict]:
    for variante in variantes_query(titulo):
        resultados = buscar(client, variante, anio)
        if resultados:
            return resultados
    return []


def año_de(r: dict) -> int | None:
    ty = (r.get("release_date") or "")[:4]
    return int(ty) if ty.isdigit() else None


def mejor_coincidencia(client: httpx.Client, anio_ref: int, iso: str,
                       resultados: list[dict]) -> tuple[dict | None, str | None]:
    """Primer resultado coherente con el año de referencia (±1). Si hay varios
    de año, desempate blando por país de FilmAffinity vía /movie/{id}."""
    if not resultados:
        return None, None
    aviso = None
    if anio_ref is not None:
        cand = [r for r in resultados
                if (lambda ty: ty is not None and abs(ty - anio_ref) <= 1)(año_de(r))]
        if cand:
            if len(cand) > 1 and iso:
                for r in cand[:DETALLE_EN_EMPATE]:
                    time.sleep(PAUSA)
                    try:
                        det = client.get(f"{API}/movie/{r['id']}")
                        det.raise_for_status()
                    except httpx.HTTPError:
                        continue
                    if iso in (det.json().get("origin_country") or []):
                        return r, None
            return cand[0], None
        # ninguno cuadra de año: primer resultado con aviso
        ty = año_de(resultados[0])
        if ty is not None and abs(ty - anio_ref) > 2:
            aviso = f"año TMDB {ty} vs primera aparición {anio_ref} (¿remake?)"
    return resultados[0], aviso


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

    ruta = DATOS / "best_trabajo.json"
    if not ruta.exists():
        sys.exit("No existe best_trabajo.json: ejecuta antes extraer_best.py.")
    listas: dict[str, list[dict]] = json.loads(ruta.read_text(encoding="utf-8"))
    token = cargar_token()

    # una fila representante por fa_id único; el resto heredan la asignación
    por_id: dict[int, list[dict]] = {}
    for cat in CATEGORIAS:
        for p in listas[cat]:
            por_id.setdefault(p["fa_id"], []).append(p)

    def anio_ref(fa_id: int) -> int | None:
        anios = [int(a) for p in por_id[fa_id]
                 for a in p["anios"].split(";") if a.isdigit()]
        return min(anios) if anios else None

    # pendientes = las que aún no tienen asignación definitiva: sin tmdb_id y
    # cuyo estado no sea un veredicto final (sin_resultado). Las ya resueltas no
    # se vuelven a buscar.
    pendientes = [fid for fid, filas in por_id.items()
                  if args.repasar
                  or any(not p.get("tmdb_id") and p.get("tmdb_estado") != "sin_resultado"
                         for p in filas)]
    print(f"{len(por_id)} películas únicas; {len(pendientes)} por enriquecer "
          f"(~{len(pendientes) * PAUSA / 60:.0f} min a {ritmo:g} req/s).")
    if not pendientes:
        return 0

    revisados = 0
    # candidatos de esta pasada, para el tmdb_revisar.csv que se regenera al final
    rev_nuevo: dict[int, tuple[int, str]] = {}
    ruta_rev = DATOS / "tmdb_revisar.csv"
    rev_prev: dict[int, dict] = {}
    if ruta_rev.exists():
        with open(ruta_rev, newline="", encoding="utf-8") as f:
            rev_prev = {int(r["fa_id"]): r for r in csv.DictReader(f)}

    def escribir_revisar() -> None:
        """tmdb_revisar.csv siempre se regenera del dataset final: una fila por
        fa_id sin resultado, conservando los candidatos del análisis previo los
        que no se hayan vuelto a buscar en esta pasada."""
        with open(ruta_rev, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["fa_id", "titulo", "anio_ref", "listas",
                        "n_resultados", "candidatos"])
            for fa_id, filas in por_id.items():
                if filas[0].get("tmdb_estado") != "sin_resultado":
                    continue
                cats = ",".join(sorted({cat for cat in CATEGORIAS
                                        if any(p["fa_id"] == fa_id for p in listas[cat])}))
                if fa_id in rev_nuevo:
                    n_res, cands = rev_nuevo[fa_id]
                elif fa_id in rev_prev:
                    n_res = rev_prev[fa_id]["n_resultados"]
                    cands = rev_prev[fa_id]["candidatos"]
                else:
                    n_res, cands = "", ""
                w.writerow([fa_id, filas[0]["titulo"], anio_ref(fa_id) or "", cats,
                            n_res, cands])

    try:
        with httpx.Client(headers={"Accept": "application/json",
                                   "Authorization": f"Bearer {token}"}, timeout=20) as c:
            for n, fa_id in enumerate(pendientes, 1):
                filas = por_id[fa_id]
                rep = filas[0]
                anio = anio_ref(fa_id)
                iso = next((p.get("pais_iso") for p in filas if p.get("pais_iso")), "")
                ok = False
                for intento in range(REINTENTOS):
                    try:
                        resultados = buscar_con_variantes(
                            c, rep["titulo"], str(anio) if anio else "")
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
                    for p in filas:
                        p["tmdb_estado"] = "error"
                    print(f"  [{n}/{len(pendientes)}] fa {fa_id}: ERROR de red, sigo")
                    continue

                match, aviso = mejor_coincidencia(c, anio, iso, resultados)
                if match:
                    ty = año_de(match)
                    mismo_titulo = normalizar(rep["titulo"]) == normalizar(match.get("title", ""))
                    exacto = bool(mismo_titulo and ty is not None and anio is not None
                                  and ty == anio)
                    for p in filas:
                        p["tmdb_id"] = match["id"]
                        p["imdb_id"] = match.get("imdb_id") or ""
                        p["tmdb_name"] = match.get("title", "")
                        p["tmdb_year"] = (match.get("release_date") or "")[:4] or None
                        p["tmdb_estado"] = "exacto" if exacto else "aproximado"
                        p["tmdb_aviso"] = aviso
                else:
                    for p in filas:
                        p["tmdb_id"] = None
                        p["imdb_id"] = ""
                        p["tmdb_estado"] = "sin_resultado"
                        p["tmdb_aviso"] = None
                    revisados += 1
                    rev_nuevo[fa_id] = (
                        len(resultados),
                        " | ".join(f"{r.get('title')} ({r.get('release_date','')[:4]})"
                                   for r in resultados[:5]))

                if n % 25 == 0 or n == len(pendientes):
                    escribir_salida(listas, DATOS)
                estado = filas[0].get("tmdb_estado")
                print(f"  [{n}/{len(pendientes)}] fa {fa_id} {rep['titulo']!r}: {estado}"
                      + (f" tmdb={filas[0]['tmdb_id']}" if match else ""))
                time.sleep(PAUSA)
    except KeyboardInterrupt:
        print("\nInterrumpido; progreso guardado. Relanza para continuar.")
    finally:
        escribir_salida(listas, DATOS)
        escribir_revisar()

    con_id = sum(1 for filas in por_id.values() if filas[0].get("tmdb_id"))
    avisos = sum(1 for filas in por_id.values() if filas[0].get("tmdb_aviso"))
    print(f"\nFIN: {con_id}/{len(por_id)} películas únicas con ID; {len(por_id) - con_id} "
          f"sin resultado en TMDb; {avisos} con aviso de año."
          + (f" Ver {DATOS / 'tmdb_revisar.csv'}" if revisados else ""))
    for cat in CATEGORIAS:
        sin = sum(1 for p in listas[cat] if not p.get("tmdb_id"))
        print(f"  listas_{cat}: {len(listas[cat])} filas, {sin} sin tmdb_id")
    return 0


if __name__ == "__main__":
    sys.exit(main())