#!/usr/bin/env python3
"""Extrae las películas del ranking topgen de FilmAffinity (top 100 del período).

Parser de las tarjetas topgen (#top-movies > li > .fa-card .movie-card). Lo
importa descargar_todo.py para parsear la página inicial (GET) y los fragmentos
de paginación (POST, que se envuelven en un <ul id="top-movies">). La posición
se lee del número visible .fa-list-position: los li publicitarios intercalados
no llevan tarjeta y se omiten, de modo que el enumerate no sirve para numerar.
"""
import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup

BASE = Path(__file__).resolve().parent        # código
DATOS = BASE.parent / "data" / BASE.name      # datos: <repo>/data/<dataset>
DATOS.mkdir(parents=True, exist_ok=True)
RE_FILM_ID = re.compile(r"/film(\d+)\.html")
RE_YEAR = re.compile(r"^\d{4}$")


def txt(el):
    return " ".join(el.get_text(strip=True).split()) if el else ""


def parsear(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    peliculas = []
    for i, li in enumerate(soup.select("#top-movies > li"), start=1):
        card = li.select_one(".fa-card .movie-card")
        if card is None:
            continue

        # Posición: número visible .fa-list-position del li. Los li
        # publicitarios intercalados no llevan tarjeta (se omiten más abajo),
        # así que el enumerate `i` contaría los vacíos y descuadraría la
        # posición; por eso se numera con el rango visible, no con `i`.
        pos_el = next((e for e in li.select(".fa-list-position")
                       if e.get_text(strip=True).isdigit()), None)
        posicion = int(pos_el.get_text(strip=True)) if pos_el else i

        # Enlace y id numérico de FilmAffinity
        enlace = card.select_one(".mc-title a")
        href = enlace["href"] if enlace else ""
        m = RE_FILM_ID.search(href) or RE_FILM_ID.search(card.select_one("a")["href"] if card.select_one("a") else "")
        fa_id = int(m.group(1)) if m else None

        # Título
        titulo = txt(enlace) if enlace else ""

        # Año
        year_el = card.select_one(".mc-year")
        anio = txt(year_el)

        # País: bandera (alt = nombre en español, src = código ISO)
        flag = card.select_one("img.nflag")
        pais = flag.get("alt", "").strip() if flag else ""
        iso = ""
        if flag:
            mf = re.search(r"/countries2/([A-Z]{2})\.png", flag.get("src", ""))
            iso = mf.group(1) if mf else ""

        # Dirección (puede haber varios directores)
        directores = [
            {"nombre": txt(a), "name_id": (re.search(r"name-id=(\d+)", a["href"]).group(1) if "name-id=" in a.get("href", "") else None)}
            for a in card.select(".mc-director .credits a")
        ]

        # Reparto (los 3 primeros que muestra la tarjeta)
        reparto = [
            {"nombre": txt(a), "name_id": (re.search(r"name-id=(\d+)", a["href"]).group(1) if "name-id=" in a.get("href", "") else None)}
            for a in card.select(".mc-cast .credits a")
        ]

        # Póster (lazy-load: la URL real está en data-srcset)
        poster = ""
        img = card.select_one("img.lazyload")
        if img and img.get("data-srcset"):
            poster = img["data-srcset"].split(",")[0].split(" ")[0]

        # data-movie-id del propio elemento
        data_movie_id = card.get("data-movie-id")

        # Nota media y nº de votos: caja .fa-avg-rat-box dentro del li,
        # fuera de .movie-card (verificado en las 30 tarjetas de chv=0)
        nota_el = li.select_one(".fa-avg-rat-box .avg")
        nota_media = None
        if nota_el:
            t = nota_el.get_text(strip=True).replace(",", ".")
            if re.match(r"^\d+(\.\d+)?$", t):
                nota_media = float(t)
        votos_el = li.select_one(".fa-avg-rat-box .count")
        num_votos = None
        if votos_el:
            digitos = re.sub(r"[^0-9]", "", votos_el.get_text())
            if digitos:
                num_votos = int(digitos)

        peliculas.append({
            "posicion": posicion,
            "titulo": titulo,
            "anio": anio,
            "pais": pais,
            "pais_iso": iso,
            "directores": directores,
            "reparto": reparto,
            "nota_media": nota_media,
            "num_votos": num_votos,
            "enlace": href,
            "fa_id": fa_id,
            "poster_url": poster,
            "data_movie_id": data_movie_id,
        })
    return peliculas


def validar(peliculas: list[dict]) -> list[str]:
    problemas = []
    for p in peliculas:
        pos = p["posicion"]
        if not p["titulo"]:
            problemas.append(f"pos {pos}: título vacío")
        if not RE_YEAR.match(p["anio"]):
            problemas.append(f"pos {pos}: año sospechoso {p['anio']!r}")
        if not p["pais"]:
            problemas.append(f"pos {pos}: país vacío")
        if not p["directores"]:
            problemas.append(f"pos {pos}: sin director")
        if not p["reparto"]:
            problemas.append(f"pos {pos}: sin reparto")
        if not (isinstance(p["fa_id"], int) and p["fa_id"] > 0):
            problemas.append(f"pos {pos}: fa_id no numérico {p['fa_id']!r}")
        if str(p["fa_id"]) != p["data_movie_id"]:
            problemas.append(f"pos {pos}: fa_id ({p['fa_id']}) != data-movie-id ({p['data_movie_id']})")
        if not p["poster_url"].startswith("https://pics.filmaffinity.com/"):
            problemas.append(f"pos {pos}: poster_url sospechoso")
    # ids únicos y posiciones 1..N
    ids = [p["fa_id"] for p in peliculas]
    if len(ids) != len(set(ids)):
        problemas.append("hay fa_id duplicados")
    if [p["posicion"] for p in peliculas] != list(range(1, len(peliculas) + 1)):
        problemas.append("las posiciones no son 1..N consecutivas")
    return problemas


def main():
    """Prueba rápida del parser sobre una página topgen guardada (opcional)."""
    ruta = DATOS / "sondeo_topgen.html"
    if not ruta.exists():
        sys.exit("No hay sondeo_topgen.html; ejecuta descargar_todo.py para descargar.")
    peliculas = parsear(ruta.read_text(encoding="utf-8"))
    problemas = validar(peliculas)
    print(f"Extraídas {len(peliculas)} películas; {len(problemas)} avisos.")
    for pr in problemas:
        print(" -", pr)
    return 0 if not problemas else 1


if __name__ == "__main__":
    sys.exit(main())