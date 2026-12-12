#!/usr/bin/env python3
"""Descarga y parsea las páginas "best" por año de FilmAffinity (best_YYYY.php,
desde 2010 hasta el año anterior al actual) y construye las tres listas globales
del proyecto:

- listas_premios:  sección "<h2>Las películas más premiadas:</h2>" de cada año.
- listas_critica:  sección "Las mejores películas del año YYYY según famosos
  críticos mundiales", que contiene las tablas individuales de cada crítico.
- listas_taquilla: sección "Las películas con mayor recaudación de YYYY:".

Las secciones de series y las de "nota media de usuarios" se IGNORAN (la regla
es por palabras clave del <h2>, así que si someday importan, basta cambiar
clasificar_seccion()).

Cada película aparece UNA vez por lista; se ordena por número de apariciones
en las páginas de su categoría (desempate: título alfabético normalizado).
Los campos por película: n_apariciones, anios (años en que apareció), detalle
(un item por aparición: premio+curso, crítico+medio+año, o año+recaudación).

Fases:
1) descarga: cada best_YYYY.php se guarda en paginas/best_YYYY.html; si ya
   existe y es válida, no se vuelve a pedir (reanudar es gratis). Un 404
   significa «todavía no publicada»: se avisa y se sigue. Una página que no
   parsea películas en las tres categorías no se cachea (se re-bajará sola en
   cuanto FilmAffinity la termine). Pausa de 6 s entre peticiones y parada
   limpia si Cloudflare presenta desafío.
2) parseo: se re-parsean todas las páginas guardadas y se agrega en
   best_trabajo.json + listas_<categoría>.json/csv (vía comunes.py).

Uso:
    .venv/bin/python -u best_por_anio/extraer_best.py                 # descarga + parseo
    .venv/bin/python -u best_por_anio/extraer_best.py --solo-parseo   # sin descargar
"""
import json
import re
import sys
import time
from datetime import date
from pathlib import Path
from collections import Counter
from urllib.parse import unquote

import httpx

from comunes import CATEGORIAS, escribir_salida

BASE = Path(__file__).resolve().parent        # código
DATOS = BASE.parent / "data" / BASE.name      # datos: <repo>/data/<dataset>
DATOS.mkdir(parents=True, exist_ok=True)
PAGINAS = DATOS / "paginas"                   # caché de HTML descargado
PRIMERA = 2010                     # primer año con páginas "best" publicadas
PAUSA = 6                          # ≥5 s entre peticiones a FilmAffinity
REINTENTOS = 3
BACKOFF = [15, 30, 60]

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Accept-Language": "es-ES,es;q=0.9"}

RE_MOVIE = re.compile(
    r'class="movie-link" href="https://www\.filmaffinity\.com/es/film(\d+)\.html"'
    r'[^>]*title="([^"]*)"')
RE_POS = re.compile(r'<td class="pos">(\d+)</td>')
RE_FLAG = re.compile(
    r'<td class="flag">\s*<img[^>]+src="/imgs/countries2/([A-Z]{2})\.png"'
    r'[^>]*alt="([^"]*)"')
RE_CN = re.compile(r'<td class="cn">([^<]+)</td>')
RE_AWARD = re.compile(
    r'<a[^>]+href="[^"]*awards\.php\?award_id=([^&"]+)&year=(\d+)"[^>]*>([^<]+)</a>')
RE_GENRE = re.compile(r'<td class="genre">([^<]*)</td>')
RE_PROD = re.compile(r'<td class="prod">([^<]*)</td>')
RE_GROSS = re.compile(r'<td class="gross">([^<]*)</td>')
RE_NAME_LINK = re.compile(r'name\.php\?name-id=\d+"[^>]*title="([^"]*)"')


def clasificar_seccion(h2: str) -> str | None:
    """Devuelve la categoría de una sección según su <h2>, o None si se ignora."""
    t = h2.lower()
    if "premiadas" in t:
        return "premios"
    if "recaudación" in t or "recaudacion" in t:
        return "taquilla"
    if "críticos mundiales" in t and "series" not in t:
        return "critica"
    return None


def secciones(html: str) -> list[tuple[str, str]]:
    """(texto del h2, contenido) de cada sección <h2>…siguiente h2."""
    partes = re.split(r"<h2[^>]*>", html)
    out = []
    for parte in partes[1:]:
        h2, resto = parte.split("</h2>", 1)
        contenido = resto.split("<h2")[0]
        out.append((re.sub(r"<[^>]+>", "", h2).strip(), contenido))
    return out


def orden_de(texto: str) -> str:
    t = texto.lower()
    if "preferencia" in t:
        return "preferencia"
    if "alfabet" in t:
        return "alfabetico"
    if "no particular order" in t:
        return "sin_orden"
    return ""


def contexto_fila(texto: str, m: re.Match) -> dict:
    """Contexto de la película dentro de su fila. El HTML de FilmAffinity tiene
    filas rotas (celdas después de un </tr>, varias películas en una misma celda
    separadas por <br>), así que en vez de emparejar <tr>…</tr> se toma la
    ventana entre el </tr> anterior y el siguiente: antes del enlace van
    pos/país, después van premio/género/productora/recaudación."""
    ini = texto.rfind("</tr>", 0, m.start())
    ini = 0 if ini < 0 else ini + len("</tr>")
    fin = texto.find("</tr>", m.end())
    fin = len(texto) if fin < 0 else fin
    vent = texto[ini:fin]
    antes = vent[: m.start() - ini]
    despues = vent[m.end() - ini:]
    pos = RE_POS.findall(antes)
    flags = RE_FLAG.findall(antes)
    cns = RE_CN.findall(antes) or RE_CN.findall(despues)
    return {
        "pos": int(pos[-1]) if pos else None,
        "pais": cns[-1] if cns else (flags[-1][1] if flags else ""),
        "pais_iso": flags[-1][0] if flags else "",
        "awards": RE_AWARD.findall(vent),
        "genero": (RE_GENRE.findall(vent) or [""])[0].strip(),
        "productora": (RE_PROD.findall(vent) or [""])[0].strip(),
        "recaudacion": (RE_GROSS.findall(vent) or [""])[0].strip(),
    }


def parsear_anio(anio: int, html: str) -> list[dict]:
    """Ocurrencias de películas en las secciones de interés de una página.
    Cada aparición de un enlace movie-link dentro de una fila es UNA
    ocurrencia (las filas con varias películas, p. ej. dos películas ganadoras
    del mismo premio, cuentan cada una por su cuenta)."""
    ocurrencias = []
    for h2, contenido in secciones(html):
        cat = clasificar_seccion(h2)
        if not cat:
            continue
        if cat == "critica":
            # una card por crítico: cabecera (nombre, medio, orden) + tabla
            bloques = contenido.split('<div class="fa-content-card')[1:]
            if not bloques:
                print(f"  AVISO: crítica {anio} sin bloques de crítico", file=sys.stderr)
            for bloque in bloques:
                cabecera, _, resto = bloque.partition("<table")
                nombres = RE_NAME_LINK.findall(cabecera)
                critico = nombres[0] if nombres else ""
                medio = nombres[1] if len(nombres) > 1 else ""
                for m in RE_MOVIE.finditer(resto):
                    ctx = contexto_fila(resto, m)
                    ocurrencias.append({
                        "anio": anio, "fa_id": int(m.group(1)),
                        "titulo": m.group(2),
                        "pos": ctx["pos"], "orden": orden_de(cabecera),
                        "critico": critico, "medio": medio,
                        "pais": ctx["pais"], "pais_iso": ctx["pais_iso"],
                    })
        else:
            for m in RE_MOVIE.finditer(contenido):
                ctx = contexto_fila(contenido, m)
                occ = {
                    "anio": anio, "fa_id": int(m.group(1)),
                    "titulo": m.group(2),
                    "pos": ctx["pos"],
                    "pais": ctx["pais"], "pais_iso": ctx["pais_iso"],
                }
                if cat == "premios":
                    occ["premio"] = "; ".join(f"{t} ({a})" for _, a, t in ctx["awards"])
                else:  # taquilla
                    occ["genero"] = ctx["genero"]
                    occ["productora"] = ctx["productora"]
                    occ["recaudacion"] = ctx["recaudacion"]
                ocurrencias.append(occ)
    return ocurrencias


def normalizar(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unquote(t).lower())


def agregar(ocurrencias: list[dict]) -> dict[str, list[dict]]:
    """Agrega una película por categoría (una fila) ordenada por apariciones."""
    listas = {c: {} for c in CATEGORIAS}
    for oc in ocurrencias:
        por_id = listas[clasificar_de_oc(oc)]
        e = por_id.setdefault(oc["fa_id"], {
            "fa_id": oc["fa_id"], "titulo": oc["titulo"], "n": 0, "anios": set(),
            "paises": Counter(), "isoes": Counter(), "items": [],
        })
        e["n"] += 1
        e["anios"].add(oc["anio"])
        if oc.get("pais"):
            e["paises"][oc["pais"]] += 1
        if oc.get("pais_iso"):
            e["isoes"][oc["pais_iso"]] += 1
        cat = clasificar_de_oc(oc)
        if cat == "premios":
            e["items"].append(oc.get("premio") or f"premiada ({oc['anio']})")
        elif cat == "critica":
            e["items"].append(f"{oc['critico']} ({oc['medio']}, {oc['anio']})"
                              if oc["critico"] else f"crítica ({oc['anio']})")
        else:
            g = oc.get("recaudacion")
            e["items"].append(f"{oc['anio']}: {g}" if g else str(oc["anio"]))
    out = {}
    for cat, por_id in listas.items():
        filas = []
        for e in por_id.values():
            iso = e["isoes"].most_common(1)[0][0] if e["isoes"] else ""
            pais = e["paises"].most_common(1)[0][0] if e["paises"] else ""
            filas.append({
                "titulo": e["titulo"], "fa_id": e["fa_id"], "pais": pais,
                "pais_iso": iso, "n_apariciones": e["n"],
                "anios": ";".join(str(a) for a in sorted(e["anios"])),
                "detalle": "; ".join(dict.fromkeys(e["items"])),  # sin duplicados
                "enlace": f"https://www.filmaffinity.com/es/film{e['fa_id']}.html",
                "tmdb_id": None, "imdb_id": None, "tmdb_name": None,
                "tmdb_year": None, "tmdb_estado": "pendiente", "tmdb_aviso": None,
            })
        filas.sort(key=lambda p: (-p["n_apariciones"], normalizar(p["titulo"])))
        for i, p in enumerate(filas, 1):
            p["posicion"] = i
        out[cat] = filas
    return out


def clasificar_de_oc(oc: dict) -> str:
    return ("premios" if "premio" in oc else
            "critica" if "critico" in oc else "taquilla")


def anios_objetivo(hoy: date | None = None) -> range:
    """Años a escanear: desde PRIMERA hasta el año anterior al actual.

    El año en curso nunca se apunta: su página está estructuralmente incompleta
    (año sin terminar, festivales sin cerrar). `hoy` es inyectable para pruebas.
    """
    hoy = hoy or date.today()
    return range(PRIMERA, hoy.year)


def pagina_valida(anio: int, html: str) -> bool:
    """Una página solo se acepta si parsea ≥1 película en CADA una de las tres
    categorías: toda página completa de un año terminado tiene las tres secciones
    pobladas; un andamio de año aún no publicado no. Evita cachear páginas vacías
    y obliga a re-bajarlas cuando FilmAffinity las termine."""
    categorias = {clasificar_de_oc(oc) for oc in parsear_anio(anio, html)}
    return all(cats in categorias for cats in CATEGORIAS)


def descargar(client: httpx.Client, anios: range) -> dict[int, str]:
    """Baja las páginas que faltan a paginas/ y devuelve {anio: html} de todas las
    existentes y válidas.

    - 404 = «todavía no publicada»: aviso y se continúa con el siguiente año
      (sin reintentos inútiles; se reintentará en la próxima ejecución).
    - Desafío de Cloudflare (403/503/"just a moment"): parada limpia con exit 2.
    - Otros errores: reintentos con backoff (comportamiento habitual).
    - Una página que no pasa pagina_valida() NO se cachea.
    """
    PAGINAS.mkdir(exist_ok=True)
    htmls: dict[int, str] = {}
    existentes = sum(1 for a in anios if (PAGINAS / f"best_{a}.html").exists())
    print(f"Páginas ya descargadas: {existentes}/{len(list(anios))}")
    for i, anio in enumerate(anios):
        ruta = PAGINAS / f"best_{anio}.html"
        if ruta.exists():
            html = ruta.read_text(encoding="utf-8")
            if pagina_valida(anio, html):
                htmls[anio] = html
            else:
                print(f"  best_{anio}: caché incompleta; se borra y se re-baja")
                ruta.unlink()
            continue
        url = f"https://www.filmaffinity.com/es/best_{anio}.php"
        for intento in range(1, REINTENTOS + 1):
            if i or intento > 1:
                time.sleep(PAUSA)
            r = client.get(url)
            if r.status_code == 404:
                print(f"  best_{anio}: todavía no publicada (404); "
                      f"se reintentará en la próxima ejecución")
                break
            if r.status_code == 200 and "movie-link" in r.text:
                if pagina_valida(anio, r.text):
                    ruta.write_text(r.text, encoding="utf-8")
                    print(f"  best_{anio}: {len(r.text):>7} chars")
                    htmls[anio] = r.text
                else:
                    print(f"  best_{anio}: incompleta (sin películas en alguna "
                          f"categoría); no se cachea")
                break
            if r.status_code in (403, 503) or "just a moment" in r.text.lower():
                print(f"  best_{anio}: DESAFÍO de Cloudflare — parar. "
                      f"Reanudar más tarde (lo descargado se conserva).",
                      file=sys.stderr)
                sys.exit(2)
            print(f"  best_{anio}: intento {intento} -> HTTP {r.status_code}")
        else:
            print(f"  AVISO: best_{anio} no descargada tras {REINTENTOS} intentos",
                  file=sys.stderr)
    return htmls


def main() -> None:
    solo_parseo = "--solo-parseo" in sys.argv
    anios = anios_objetivo()
    if solo_parseo:
        htmls: dict[int, str] = {}
        for a in anios:
            f = PAGINAS / f"best_{a}.html"
            if not f.exists():
                continue
            html = f.read_text(encoding="utf-8")
            if pagina_valida(a, html):
                htmls[a] = html
            else:
                print(f"  best_{a}: página cacheada incompleta; se omite "
                      f"(ejecútala sin --solo-parseo para re-bajarla)")
    else:
        htmls = descargar(httpx.Client(headers=HEADERS), anios)
    if not htmls:
        print("Ninguna página utilizable todavía: no hay nada que parsear. "
              "Se reintentará en la próxima ejecución.")
        return
    ocurrencias = []
    for anio in sorted(htmls):
        oc = parsear_anio(anio, htmls[anio])
        print(f"  {anio}: {len(oc)} ocurrencias")
        ocurrencias += oc
    listas = agregar(ocurrencias)

    # el parseo reconstruye las filas desde cero: conserva la asignación TMDb
    # previa de cada fa_id (tmdb_id, imdb_id, nombre, año, estado y aviso) para
    # no repetir búsquedas ni perder el enriquecimiento ya hecho
    previo = DATOS / "best_trabajo.json"
    if previo.exists():
        viejo = {p["fa_id"]: p
                 for filas_previas in json.loads(previo.read_text(encoding="utf-8")).values()
                 for p in filas_previas}
        for filas in listas.values():
            for p in filas:
                if p["fa_id"] in viejo:
                    for k in ("tmdb_id", "imdb_id", "tmdb_name", "tmdb_year",
                              "tmdb_estado", "tmdb_aviso"):
                        p[k] = viejo[p["fa_id"]].get(k)

    escribir_salida(listas, DATOS)
    print("\nListas construidas:")
    for cat in CATEGORIAS:
        ids = {p["fa_id"] for p in listas[cat]}
        print(f"  listas_{cat}: {len(listas[cat])} películas "
              f"({len(ids)} fa_id únicos)")
    todos = {p["fa_id"] for filas in listas.values() for p in filas}
    print(f"  total únicos: {len(todos)} películas")


if __name__ == "__main__":
    main()