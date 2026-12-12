"""Fixtures y ayuda para probar los feeds RSS.

Desactiva el scrapeo automático **antes** de importar `app` para que el worker
en 2.º plano nunca arranque durante los tests, y monta un `DATA_DIR` temporal
con datos de ejemplo (sin tocar los datasets reales del repo).
"""

from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET

import pytest

# Debe ir ANTES de importar app: evita que el worker de scraping arranque en tests.
os.environ["SCRAPE_ENABLED"] = "false"

import app as app_module  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


# --- datos de ejemplo (espejan el esquema real de cada dataset) ------------

PELICULA_1 = {
    "posicion": 1,
    "titulo": "Wildwood: El bosque salvaje",
    "anio": "2026",
    "pais": "Estados Unidos",
    "pais_iso": "US",
    "directores": [{"nombre": "Travis Knight", "name_id": "385416641"}],
    "reparto": [],
    "nota_media": 8.0,
    "num_votos": 4014,
    "enlace": "https://www.filmaffinity.com/es/film119235.html",
    "fa_id": 119235,
    "poster_url": "https://pics.filmaffinity.com/wildwood-283743995-msmall.jpg",
    "tmdb_id": 791523,
    "imdb_id": "tt2056785",
    "tmdb_name": "Wildwood",
    "tmdb_year": "2026",
    "tmdb_estado": "exacto",
}

PELICULA_2_SIN_TMDB = {
    "posicion": 2,
    "titulo": "Película sin coincidencia",
    "anio": "2024",
    "pais": "España",
    "pais_iso": "ES",
    "directores": [{"nombre": "Persona", "name_id": "1"}],
    "reparto": [],
    "nota_media": 7.5,
    "num_votos": 100,
    "enlace": "https://www.filmaffinity.com/es/film999999.html",
    "fa_id": 999999,
    "poster_url": "https://pics.filmaffinity.com/ejemplo-msmall.jpg",
    # sin tmdb_id ni imdb_id (sin_resultado)
    "tmdb_name": None,
    "tmdb_year": None,
    "tmdb_estado": "sin_resultado",
}

SERIE_1 = {
    "posicion": 1,
    "titulo": "The Wire (Bajo escucha)",
    "anio": "2002",
    "pais": "Estados Unidos",
    "pais_iso": "US",
    "directores": [
        {"nombre": "David Simon", "name_id": "1"},
        {"nombre": "Joe Chappelle", "name_id": "2"},
    ],
    "reparto": [],
    "nota_media": 8.8,
    "num_votos": 51846,
    "enlace": "https://www.filmaffinity.com/es/film399474.html",
    "fa_id": 399474,
    "poster_url": "https://pics.filmaffinity.com/the_wire-680717276-msmall.jpg",
    "tmdb_id": 1438,
    "tvdb_id": 79126,
    "tmdb_name": "The Wire",
    "tmdb_year": "2002",
    "tmdb_estado": "aproximado",
}

BEST_1 = {
    "titulo": "Boyhood (Momentos de una vida)",
    "fa_id": 175667,
    "pais": "Estados Unidos",
    "pais_iso": "US",
    "n_aparaciones": None,
    "anios": "2014",
    "detalle": "Peter Travers (Rolling Stone, 2014); A. O. Scott (The New York Times, 2014)",
    "enlace": "https://www.filmaffinity.com/es/film175667.html",
    "tmdb_id": 85350,
    "imdb_id": "tt1065073",
    "tmdb_name": "Boyhood",
    "tmdb_year": "2014",
    "tmdb_estado": "aproximado",
    "posicion": 1,
}

BEST_2_MULTI_ANIO = {
    "titulo": "Película de varios años",
    "fa_id": 123456,
    "pais": "Reino Unido",
    "pais_iso": "GB",
    "n_aparaciones": None,
    "anios": "2013;2014",
    "detalle": "Figuera en el top de varios críticos.",
    "enlace": "https://www.filmaffinity.com/es/film123456.html",
    "tmdb_id": 111111,
    "imdb_id": "tt0000000",
    "tmdb_name": "Ejemplo",
    "tmdb_year": "2013",
    "tmdb_estado": "exacto",
    "posicion": 2,
}


@pytest.fixture(autouse=True)
def limpiar_cache():
    """La caché de feeds no debe compartirse entre tests."""
    app_module._CACHE.clear()
    yield
    app_module._CACHE.clear()


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """Monta un DATA_DIR temporal con los JSON de ejemplo y redirige app.DATA_DIR."""
    (tmp_path / "top1000").mkdir()
    (tmp_path / "top1000_series").mkdir()
    (tmp_path / "top100_current").mkdir()
    (tmp_path / "best_por_anio").mkdir()

    def escribir(ruta: str, datos: list) -> None:
        (tmp_path / ruta).write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")

    escribir("top1000/ranking_completo.json", [PELICULA_1, PELICULA_2_SIN_TMDB])
    escribir("top1000_series/ranking_series.json", [SERIE_1])
    escribir("top100_current/ranking_completo.json", [PELICULA_1])
    escribir("best_por_anio/listas_taquilla.json", [BEST_1])
    escribir("best_por_anio/listas_premios.json", [BEST_2_MULTI_ANIO])
    escribir("best_por_anio/listas_critica.json", [BEST_1, BEST_2_MULTI_ANIO])

    monkeypatch.setattr(app_module, "DATA_DIR", tmp_path)
    return tmp_path


@pytest.fixture
def client(data_dir):
    return TestClient(app_module.app)


def parse_feed(body: bytes) -> ET.Element:
    return ET.fromstring(body)


def items(root: ET.Element) -> list[ET.Element]:
    return root.findall("./channel/item")


def hijo(item: ET.Element, tag: str) -> ET.Element | None:
    return item.find(tag)


def texto(item: ET.Element, tag: str) -> str | None:
    el = item.find(tag)
    return el.text if el is not None else None
