#!/usr/bin/env python3
"""Parser del ranking de SERIES de FilmAffinity (adaptación de top1000/extraer.py).

El sondeo del 09-12 confirmó que la vista de lista de series (chv=0) tiene la
MISMA estructura que la de películas: ul#top-movies > li, tarjetas .movie-card,
bandera .nflag, directores .mc-director (creadores/showrunners), nota y votos
en div.fa-avg-rat-box (.avg / .count) fuera de .movie-card.

No hace ninguna petición de red; lo usa descargar_todo.py.
"""
import re

from bs4 import BeautifulSoup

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

        # Posición: div.position del li (número visible en el ranking)
        pos_el = li.select_one(".position")
        posicion = int(pos_el.get_text(strip=True)) if pos_el and pos_el.get_text(strip=True).isdigit() else i

        # Enlace y id numérico de FilmAffinity
        enlace = card.select_one(".mc-title a")
        href = enlace["href"] if enlace else ""
        m = RE_FILM_ID.search(href) or RE_FILM_ID.search(card.select_one("a")["href"] if card.select_one("a") else "")
        fa_id = int(m.group(1)) if m else None

        # Título
        titulo = txt(enlace) if enlace else ""

        # Año (año de inicio de la serie, 4 dígitos en el 100% del sondeo)
        year_el = card.select_one(".mc-year")
        anio = txt(year_el)

        # País: bandera (alt = nombre en español, src = código ISO)
        flag = card.select_one("img.nflag")
        pais = flag.get("alt", "").strip() if flag else ""
        iso = ""
        if flag:
            mf = re.search(r"/countries2/([A-Z]{2})\.png", flag.get("src", ""))
            iso = mf.group(1) if mf else ""

        # Dirección (en series son creadores/showrunners; puede haber varios)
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
        # fuera de .movie-card (verificado en el sondeo de series)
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