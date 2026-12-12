#!/usr/bin/env python3
"""Descarga el top 100 del período actual de FilmAffinity (topgen, solo cine).

Fuente: https://www.filmaffinity.com/es/topgen.php
  movietype=movie|ex-tv  -> solo películas (ex-tv excluye series y conciertos)
  orderby=avg            -> ordenadas por nota media (descendente)
  ratingcount=1          -> mínimo 100 votos (índice 1 de [20,100,500,1000])
  fromyear/toyear        -> ventana de años del período (ver rango_anios)

Mecanismo (verificado en vivo): 1 GET a la URL para establecer cookies y traer
la página 1 (#top-movies), y POSTs a la misma URL con {from, paramGrid,
orderby, showHeader} para las páginas siguientes -- exactamente lo que hace el
botón "Ver más resultados" del navegador. El parámetro `paramGrid` es el filtro
de la página; aquí se CONSTRUYE de forma determinista a partir de los mismos
parámetros de la URL (la página lo incrusta con un nombre de clave variable,
así que no se extrae del HTML).

Ventana de años (NUNCA hardcodeada):
  - enero-mayo        -> (año-1, año): aún se valora lo último del año anterior.
  - junio-diciembre   -> (año, año): solo el año en curso.

Comportamiento (idéntico al de top1000, fuente VIVA):
- Fusión por fa_id no destructiva: el enriquecimiento TMDb existente se
  conserva película a película; las nuevas entran con tmdb_estado="pendiente".
- En descargas completas, las que salen del top se retiran (se avisa).
- Top 100: se descargan hasta 120 (4 páginas de 30) y se recorta a 100.
- Pausa de 6 s entre peticiones; reintentos con backoff (15/30/60 s).
- Guarda progreso tras cada página (interrumpible).
- Si detecta Cloudflare, PARA (código 2) sin perder lo guardado.

Uso:
    .venv/bin/python top100_current/descargar_todo.py             # top 100 completo
    .venv/bin/python top100_current/descargar_todo.py --forzar    # recarga sin confirmación
    .venv/bin/python top100_current/descargar_todo.py --desde 30  # parcial (manual)
"""
import argparse
import json
import sys
import time
import urllib.parse
from datetime import date
from pathlib import Path

import httpx

import extraer
from comunes import escribir_salida

BASE = Path(__file__).resolve().parent        # código: .env, subprocess cwd
DATOS = BASE.parent / "data" / BASE.name      # datos: <repo>/data/<dataset>
DATOS.mkdir(parents=True, exist_ok=True)
URL_BASE = "https://www.filmaffinity.com/es/topgen.php"
PAGE_SIZE = 30
LIMITE = 100        # solo el top 100 (la URL devuelve ~430; se recorta)
PAUSA = 6           # segundos entre peticiones
REINTENTOS = 3
BACKOFF = [15, 30, 60]

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:132.0) Gecko/20100101 Firefox/132.0"
HEADERS = {"User-Agent": UA, "Accept-Language": "es-ES,es;q=0.9"}
XHR_HEADERS = {**HEADERS, "X-Requested-With": "XMLHttpRequest"}


def rango_anios(hoy: date | None = None) -> tuple[int, int]:
    """Ventana de años del período actual, NUNCA hardcodeada.

    enero-mayo -> (año-1, año): aún se valora lo último del año anterior.
    junio-diciembre -> (año, año): solo el año en curso.
    Función pura y testeable (los meses frontera mayo/junio son los críticos).
    """
    hoy = hoy or date.today()
    return (hoy.year - 1, hoy.year) if hoy.month <= 5 else (hoy.year, hoy.year)


def construir_url(anios: tuple[int, int]) -> str:
    y1, y2 = anios
    params = {
        "movietype": "movie|ex-tv",
        "primaryCountries": "0",
        "fromyear": str(y1),
        "toyear": str(y2),
        "ratingcount": "1",
        "runtimemin": "0",
        "runtimemax": "4",
        "genres": "",
        "orderby": "avg",
        "chv": "0",
    }
    return URL_BASE + "?" + urllib.parse.urlencode(params)


def construir_paramgrid(anios: tuple[int, int]) -> str:
    """El filtro `paramGrid` que envía el botón "Ver más resultados".

    Se construye de forma determinista desde los mismos parámetros de la URL,
    con el mismo orden de claves que incrusta la página. primaryCountries=0 y
    genres vacío -> null. runtimeMin/Max y minRatingCount se replican tal cual
    (los mismos valores que devuelve la URL, sea cual sea su semántica).
    """
    y1, y2 = anios
    # separators compactos: el filtro va sin espacios, igual que lo incrusta la
    # página y lo que envía el navegador (un parser JSON lo tolera, pero así se
    # replica el byte a byte).
    return json.dumps({
        "primaryCountries": None,
        "genres": None,
        "fromYear": y1,
        "toYear": y2,
        "runtimeMin": 0,
        "runtimeMax": 4,
        "minRatingCount": 1,
        "movieFilterForm": "movie|ex-tv",
        "platforms": None,
        "orderby": "avg",
    }, separators=(",", ":"))


def parsear_fragmento(html: str) -> list[dict]:
    """El POST devuelve un fragmento con <li> sueltos; se envolvemos en un
    <ul id="top-movies"> para reutilizar extraer.parsear(), que espera ese
    contenedor. (Verificado: el envoltorio también vale para topgen.)"""
    envoltorio = f'<ul id="top-movies">{html}</ul>'
    peliculas = extraer.parsear(envoltorio)
    if not peliculas:
        raise ValueError("el fragmento no contiene ninguna película")
    return peliculas


def validar_pagina(peliculas: list[dict], from_: int) -> list[str]:
    """Comprueba una página/bloque antes de fusionarla. Las posiciones de
    topgen son ABSOLUTAS (la página from=30 trae 31..60), así que se comparan
    contra el rango esperado a partir de from_, no contra 1..N."""
    problemas = []
    esperadas = list(range(from_ + 1, from_ + 1 + len(peliculas)))
    if [p["posicion"] for p in peliculas] != esperadas:
        problemas.append(f"from={from_}: posiciones inesperadas "
                         f"{[p['posicion'] for p in peliculas][:5]}…")
    for p in peliculas:
        if not p["titulo"]:
            problemas.append(f"pos {p['posicion']}: título vacío")
        if not extraer.RE_YEAR.match(p["anio"]):
            problemas.append(f"pos {p['posicion']}: año sospechoso {p['anio']!r}")
        if not (isinstance(p["fa_id"], int) and p["fa_id"] > 0):
            problemas.append(f"pos {p['posicion']}: fa_id no numérico")
        elif str(p["fa_id"]) != p["data_movie_id"]:
            problemas.append(f"pos {p['posicion']}: fa_id != data-movie-id")
    return problemas


def es_challenge(response: httpx.Response) -> bool:
    texto = response.text[:3000].lower()
    return (response.status_code in (403, 503)
            or "just a moment" in texto
            or "cf-mitigated" in response.headers)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--desde", type=int, default=0,
                    help="posición desde la que descargar (por defecto 0: todo)")
    ap.add_argument("--hasta", type=int, default=LIMITE,
                    help=f"última posición a descargar (por defecto {LIMITE})")
    ap.add_argument("--forzar", action="store_true",
                    help="no pedir confirmación en una recarga completa con datos enriquecidos")
    args = ap.parse_args()

    anios = rango_anios()
    url = construir_url(anios)
    paramgrid = construir_paramgrid(anios)
    hasta = min(args.hasta, LIMITE)
    from_ = (args.desde // PAGE_SIZE) * PAGE_SIZE  # alinear a múltiplo de 30

    print(f"Período {anios[0]}–{anios[1]} · top {hasta} "
          f"(pausa {PAUSA} s entre peticiones).")

    # Estado previo indexado por fa_id (clave estable; la posición puede cambiar)
    previas: dict[int, dict] = {}
    rc = DATOS / "ranking_completo.json"
    if rc.exists():
        for p in json.loads(rc.read_text(encoding="utf-8")):
            previas[p["fa_id"]] = p
    enriquecidas = sum(1 for p in previas.values() if p.get("tmdb_id"))
    if previas:
        print(f"Dataset previo: {len(previas)} películas "
              f"({enriquecidas} con tmdb_id); se conservará su enriquecimiento al fusionar.")

    descarga_completa = from_ == 0 and args.hasta >= LIMITE
    if enriquecidas and descarga_completa and not args.forzar:
        resp = input("Recarga completa: ¿continuar? [s/N] ").strip().lower()
        if resp not in ("s", "si", "sí", "y", "yes"):
            print("Cancelado; no se ha modificado nada.")
            return 0

    ids_bajados: set[int] = set()
    ids_previos = set(previas.keys())  # dataset previo, para el informe de altas/bajas
    prev_info = {fid: (p["posicion"], p["titulo"]) for fid, p in previas.items()}

    with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=30) as c:
        # GET inicial: cookies FSID/FCD. Trae además la página 1 (#top-movies).
        r = c.get(url)
        if r.status_code != 200 or es_challenge(r):
            print(f"BLOQUEADO en la GET inicial (HTTP {r.status_code}). Termino sin insistir.")
            return 2
        print(f"GET inicial OK (cookies: {', '.join(r.cookies.keys())}).")

        for from_ in range(from_, hasta, PAGE_SIZE):
            # La página 1 (from=0) viene del GET; el resto por POST.
            if from_ == 0:
                peliculas = extraer.parsear(r.text)
                avisos_pagina = validar_pagina(peliculas, 0)
                if avisos_pagina:
                    print(f"Página inicial inválida: {avisos_pagina[0]}. Termino.")
                    return 1
            else:
                time.sleep(PAUSA)
                hdr = {**XHR_HEADERS, "Referer": url}
                data = {"from": str(from_), "paramGrid": paramgrid,
                        "orderby": "avg", "showHeader": "0"}
                peliculas, ok = [], False
                for intento in range(REINTENTOS):
                    try:
                        r = c.post(url, data=data, headers=hdr)
                        if es_challenge(r):
                            print(f"BLOQUEADO por Cloudflare en from={from_} "
                                  f"(HTTP {r.status_code}). Termino sin insistir.")
                            escribir_salida(list(previas.values()), DATOS)
                            return 2
                        if r.status_code != 200:
                            raise RuntimeError(f"HTTP {r.status_code}")
                        peliculas = parsear_fragmento(r.text)
                        avisos_pagina = validar_pagina(peliculas, from_)
                        if avisos_pagina:
                            raise RuntimeError(f"página inválida: {avisos_pagina[0]}")
                        ok = True
                        break
                    except Exception as e:
                        print(f"  from={from_}: intento {intento + 1} falló ({e})")
                        if intento < REINTENTOS - 1:
                            time.sleep(BACKOFF[intento])
                if not ok:
                    print(f"ABANDONO tras {REINTENTOS} intentos en from={from_}. "
                          f"Progreso guardado; relanza el script para continuar.")
                    break

            for p in peliculas:
                ids_bajados.add(p["fa_id"])
                vieja = previas.get(p["fa_id"])
                if vieja:
                    for campo in ("tmdb_id", "imdb_id", "tmdb_name", "tmdb_year",
                                  "tmdb_estado", "tmdb_aviso"):
                        if campo in vieja:
                            p[campo] = vieja[campo]
                else:
                    p.update({"tmdb_id": None, "imdb_id": "",
                              "tmdb_estado": "pendiente"})
                previas[p["fa_id"]] = p
            todas = sorted(previas.values(), key=lambda p: p["posicion"])
            escribir_salida(todas, DATOS)
            print(f"  from={from_}: {len(peliculas)} películas "
                  f"(pos {peliculas[0]['posicion']}-{peliculas[-1]['posicion']}) "
                  f"-> total {len(todas)}")

    # En descargas completas, las que ya no están en lo descargado se retiran.
    if descarga_completa:
        for fid in [fid for fid in previas if fid not in ids_bajados]:
            del previas[fid]

    # Recorte al top LIMITE (se descargan hasta 120; quedan las 100 mejores).
    previas = {fid: p for fid, p in previas.items() if p["posicion"] <= LIMITE}
    todas = sorted(previas.values(), key=lambda p: p["posicion"])
    escribir_salida(todas, DATOS)

    # Informe de altas/bajas respecto al dataset previo.
    ids_actuales = set(previas.keys())
    salidas = ids_previos - ids_actuales
    entradas = ids_actuales - ids_previos

    # Validación global.
    ids = [p["fa_id"] for p in todas]
    problemas = []
    if len(ids) != len(set(ids)):
        problemas.append(f"{len(ids) - len(set(ids))} fa_id duplicados")
    faltan = set(range(1, hasta + 1)) - {p["posicion"] for p in todas}
    if faltan:
        problemas.append(f"faltan {len(faltan)} posiciones (ej. {sorted(faltan)[:10]})")

    print()
    print(f"FIN: {len(todas)} películas en ranking_completo.json/csv (top {hasta}).")
    if salidas:
        muestra = ", ".join(
            f"pos {prev_info[fid][0]} {prev_info[fid][1]!r}"
            for fid in sorted(salidas, key=lambda f: prev_info[f][0])[:5])
        print(f"{len(salidas)} películas han salido del top y se han retirado: "
              f"{muestra}{' …' if len(salidas) > 5 else ''}")
    if entradas:
        print(f"{len(entradas)} películas nuevas entran con tmdb_estado=pendiente.")
    if problemas:
        print("PROBLEMAS GLOBALES:")
        for pr in problemas:
            print(" -", pr)
        return 1
    print("Validación global OK: posiciones consecutivas y fa_id únicos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())