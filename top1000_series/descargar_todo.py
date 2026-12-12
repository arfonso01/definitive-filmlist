#!/usr/bin/env python3
"""Descarga el ranking completo de SERIES de FilmAffinity (top 1000).

Adaptación de top1000/descargar_todo.py: mismo mecanismo (GET inicial para
cookies + POSTs de 30 en 30 con rankingId=ranking_fa_series), pero sobre el
ranking de series y con tvdb_id en vez de imdb_id.

Uso:
    .venv/bin/python top1000_series/descargar_todo.py                 # ranking completo (34 peticiones)
    .venv/bin/python top1000_series/descargar_todo.py --desde 120    # parcial, desde la posición 121
    .venv/bin/python top1000_series/descargar_todo.py --hasta 200    # solo hasta la posición 200
    .venv/bin/python top1000_series/descargar_todo.py --forzar       # recarga completa sin pregunta

Comportamiento:
- Fusión por fa_id (clave estable; la posición puede cambiar): las series que
  ya existían CONSERVAN su enriquecimiento TMDb (tmdb_id, tvdb_id, tmdb_name,
  tmdb_year, tmdb_estado, tmdb_aviso) y la marca descartada (temporadas
  duplicadas ya verificadas, que tmdb_enriquecer.py no re-procesa); las nuevas
  entran con tmdb_estado="pendiente". En descargas completas, las que salen del top 1000
  se eliminan (el dataset es un snapshot del ranking actual).
- Pausa de 6 s entre peticiones; reintentos con backoff (15/30/60 s) ante error.
- Guarda progreso tras cada página en ranking_series.json/csv (interrumpible).
- Si detecta un challenge de Cloudflare o varios fallos seguidos, PARA y avisa.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import httpx

import extraer_series  # reutiliza parsear() y las regex validadas en el sondeo
from comunes import escribir_salida

BASE = Path(__file__).resolve().parent        # código: .env, subprocess cwd
DATOS = BASE.parent / "data" / BASE.name      # datos: <repo>/data/<dataset>
DATOS.mkdir(parents=True, exist_ok=True)
RANKING_ID = "ranking_fa_series"
PAGE_SIZE = 30
LIMITE = 1000
PAUSA = 6          # segundos entre peticiones
REINTENTOS = 3
BACKOFF = [15, 30, 60]

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:132.0) Gecko/20100101 Firefox/132.0"
HEADERS = {
    "User-Agent": UA,
    "Accept-Language": "es-ES,es;q=0.9",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": "https://www.filmaffinity.com/es/ranking.php?rn=ranking_fa_series",
}


def parsear_fragmento(html: str) -> list[dict]:
    """El POST devuelve un fragmento con <li>; lo envolvemos para reutilizar
    parsear(), que espera la estructura #top-movies > li."""
    envoltorio = f'<ul id="top-movies">{html}</ul>'
    peliculas = extraer_series.parsear(envoltorio)
    if not peliculas:
        raise ValueError("el fragmento no contiene ninguna serie")
    return peliculas


def validar_pagina(peliculas: list[dict], from_: int) -> list[str]:
    problemas = []
    esperadas = list(range(from_ + 1, from_ + 1 + len(peliculas)))
    if [p["posicion"] for p in peliculas] != esperadas:
        problemas.append(f"from={from_}: posiciones inesperadas")
    for p in peliculas:
        if not p["titulo"]:
            problemas.append(f"pos {p['posicion']}: título vacío")
        if not extraer_series.RE_YEAR.match(p["anio"]):
            problemas.append(f"pos {p['posicion']}: año sospechoso {p['anio']!r}")
        if not (isinstance(p["fa_id"], int) and p["fa_id"] > 0):
            problemas.append(f"pos {p['posicion']}: fa_id no numérico")
        elif str(p["fa_id"]) != p["data_movie_id"]:
            problemas.append(f"pos {p['posicion']}: fa_id != data-movie-id")
    return problemas


def es_challenge(response: httpx.Response) -> bool:
    texto = response.text[:3000].lower()
    return response.status_code in (403, 503) or "just a moment" in texto or "cf-mitigated" in response.headers


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--desde", type=int, default=0,
                    help="posición desde la que descargar (por defecto 0: todo)")
    ap.add_argument("--hasta", type=int, default=LIMITE,
                    help=f"última posición a descargar (por defecto {LIMITE})")
    ap.add_argument("--forzar", action="store_true",
                    help="no pedir confirmación en una recarga completa con datos enriquecidos")
    args = ap.parse_args()

    from_ = (args.desde // PAGE_SIZE) * PAGE_SIZE  # alinear a múltiplo de 30
    total_peticiones = 1 + len(range(from_, min(args.hasta, LIMITE), PAGE_SIZE))
    print(f"Descargando posiciones {from_ + 1}–{min(args.hasta, LIMITE)} "
          f"({total_peticiones} peticiones estimadas, pausa {PAUSA} s entre ellas).")

    # Estado previo indexado por fa_id (clave estable; la posición puede cambiar)
    previas: dict[int, dict] = {}
    rc = DATOS / "ranking_series.json"
    if rc.exists():
        for p in json.loads(rc.read_text(encoding="utf-8")):
            previas[p["fa_id"]] = p
    enriquecidas = sum(1 for p in previas.values() if p.get("tmdb_id"))
    if previas:
        print(f"Dataset previo: {len(previas)} series "
              f"({enriquecidas} con tmdb_id); se conservará su enriquecimiento "
              f"al fusionar por fa_id.")

    descarga_completa = from_ == 0 and args.hasta >= LIMITE
    if enriquecidas and descarga_completa and not args.forzar:
        resp = input("Recarga completa: ¿continuar? [s/N] ").strip().lower()
        if resp not in ("s", "si", "sí", "y", "yes"):
            print("Cancelado; no se ha modificado nada.")
            return 0

    ids_bajados: set[int] = set()

    with httpx.Client(headers=HEADERS, follow_redirects=True, timeout=30) as c:
        # GET inicial para establecer cookies FSID/FCD
        r = c.get(f"https://www.filmaffinity.com/es/ranking.php?rn={RANKING_ID}")
        if r.status_code != 200 or es_challenge(r):
            print(f"BLOQUEADO en la GET inicial (HTTP {r.status_code}). Termino sin insistir.")
            return 2
        print(f"GET inicial OK (cookies: {', '.join(r.cookies.keys())}).")

        for from_ in range(from_, min(args.hasta, LIMITE), PAGE_SIZE):
            time.sleep(PAUSA)
            data = {"from": str(from_), "count": str(PAGE_SIZE),
                    "rankingId": RANKING_ID, "chv": "0"}
            peliculas, ok = [], False
            for intento in range(REINTENTOS):
                try:
                    r = c.post("https://www.filmaffinity.com/es/ranking.php", data=data)
                    if es_challenge(r):
                        print(f"BLOQUEADO por Cloudflare en from={from_} "
                              f"(HTTP {r.status_code}). Termino sin insistir.")
                        escribir_salida(list(previas.values()), DATOS)
                        return 2
                    if r.status_code != 200:
                        raise RuntimeError(f"HTTP {r.status_code}")
                    peliculas = parsear_fragmento(r.text)
                    # Un fragmento inválido (posiciones no consecutivas, fa_id
                    # raros…) NO se fuse: cuenta como intento fallido y se
                    # reintenta; si persiste, se aborta limpiamente sin escribir
                    # datos malos (el progreso ya guardado se conserva).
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
                    # refrescar solo campos de FA; conservar el enriquecimiento
                    # y la marca de descartada (temporada duplicada verificada)
                    for campo in ("tmdb_id", "tvdb_id", "tmdb_name", "tmdb_year",
                                  "tmdb_estado", "tmdb_aviso",
                                  "descartada", "descartada_motivo"):
                        if campo in vieja:
                            p[campo] = vieja[campo]
                else:
                    p.update({"tmdb_id": None, "tvdb_id": None,
                              "tmdb_estado": "pendiente"})
                previas[p["fa_id"]] = p
            todas = sorted(previas.values(), key=lambda p: p["posicion"])
            escribir_salida(todas, DATOS)
            print(f"  from={from_}: {len(peliculas)} series "
                  f"(pos {peliculas[0]['posicion']}–{peliculas[-1]['posicion']}) "
                  f"→ total {len(todas)}")

    # En descargas completas, las series que salen del top 1000 se eliminan
    salidas = []
    if descarga_completa:
        for fid in [fid for fid in previas if fid not in ids_bajados]:
            salidas.append(previas.pop(fid))

    todas = sorted(previas.values(), key=lambda p: p["posicion"])
    escribir_salida(todas, DATOS)

    # Validación global
    ids = [p["fa_id"] for p in todas]
    problemas = []
    if len(ids) != len(set(ids)):
        problemas.append(f"{len(ids) - len(set(ids))} fa_id duplicados")
    faltan = set(range(1, min(args.hasta, LIMITE) + 1)) - {p["posicion"] for p in todas}
    if faltan:
        problemas.append(f"faltan {len(faltan)} posiciones (ej. {sorted(faltan)[:10]})")

    print()
    print(f"FIN: {len(todas)} series en ranking_series.json/csv.")
    if salidas:
        print(f"{len(salidas)} series han salido del ranking y se han eliminado: "
              + ", ".join(f"pos {p['posicion']} {p['titulo']!r}" for p in salidas[:5])
              + (" …" if len(salidas) > 5 else ""))
    if problemas:
        print("PROBLEMAS GLOBALES:")
        for pr in problemas:
            print(" -", pr)
        return 1
    print("Validación global OK: posiciones consecutivas y ids numéricos únicos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())