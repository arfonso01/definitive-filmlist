#!/usr/bin/env python3
"""Extrae las películas del ranking de FilmAffinity desde data/top1000/ranking.html.

No hace ninguna petición de red: lee el HTML guardado localmente.
Genera data/top1000/muestra.json y data/top1000/muestra.csv.
"""
import csv
import json
import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup

BASE = Path(__file__).resolve().parent        # código
DATOS = BASE.parent / "data" / BASE.name      # datos: <repo>/data/<dataset>
DATOS.mkdir(parents=True, exist_ok=True)
HTML = DATOS / "ranking.html"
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
    html = HTML.read_text(encoding="utf-8")
    peliculas = parsear(html)

    with open(DATOS / "muestra.json", "w", encoding="utf-8") as f:
        json.dump(peliculas, f, ensure_ascii=False, indent=2)

    with open(DATOS / "muestra.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["posicion", "titulo", "anio", "pais", "pais_iso", "director",
                    "reparto", "nota_media", "num_votos", "fa_id", "enlace", "poster_url"])
        for p in peliculas:
            w.writerow([
                p["posicion"], p["titulo"], p["anio"], p["pais"], p["pais_iso"],
                "; ".join(d["nombre"] for d in p["directores"]),
                "; ".join(a["nombre"] for a in p["reparto"]),
                p["nota_media"] if p["nota_media"] is not None else "",
                p["num_votos"] if p["num_votos"] is not None else "",
                p["fa_id"], p["enlace"], p["poster_url"],
            ])

    problemas = validar(peliculas)
    print(f"Extraídas {len(peliculas)} películas.")
    if problemas:
        print(f"{len(problemas)} avisos de calidad:")
        for pr in problemas:
            print(" -", pr)
    else:
        print("Validación OK: sin campos sospechosos, ids numéricos y únicos, posiciones 1..N.")
    return 0 if not problemas else 1


if __name__ == "__main__":
    sys.exit(main())