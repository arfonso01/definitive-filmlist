"""Pruebas de los feeds RSS (estructura, campos por tipo, orden, errores)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

import scraping
from conftest import items, parse_feed, texto


FEEDS_RUTA = {
    "top-1000": "/feed/top-1000",
    "top-1000-series": "/feed/top-1000-series",
    "top-current": "/feed/top-current",
    "box-office": "/feed/since-2010/box-office",
    "award-winners": "/feed/since-2010/award-winners",
    "critics-picks": "/feed/since-2010/critics-picks",
}


# --- canal ------------------------------------------------------------------

@pytest.mark.parametrize("nombre,ruta", list(FEEDS_RUTA.items()))
def test_canal_raiz(client, nombre, ruta):
    resp = client.get(ruta)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/rss+xml")
    root = parse_feed(resp.content)
    assert root.tag == "rss"
    assert root.get("version") == "2.0"
    canal = root.find("channel")
    for tag in ("title", "description", "link", "language", "lastBuildDate"):
        assert canal.find(tag) is not None, f"falta <{tag}>"
    assert canal.find("language").text == "es"


def test_rss_content_type_incluye_charset(client):
    """El Content-Type del RSS declara charset=utf-8. Sin él, los clientes que se guían
    por la cabecera HTTP (y no por la declaración XML) decodifican el UTF-8 como Latin-1
    y las tildes salen «Ã³» en vez de «ó»."""
    resp = client.get("/feed/top-1000")
    ctype = resp.headers["content-type"].lower()
    assert "application/rss+xml" in ctype
    assert "charset=utf-8" in ctype


# --- película (movie) ------------------------------------------------------

def test_item_pelicula(client):
    root = parse_feed(client.get("/feed/top-1000").content)
    its = items(root)
    assert len(its) == 2
    it = its[0]
    assert texto(it, "title") == "Wildwood: El bosque salvaje (2026)"
    assert texto(it, "link") == "https://www.filmaffinity.com/es/film119235.html"
    guid = it.find("guid")
    assert guid.text == "fa-119235"
    assert guid.get("isPermaLink") == "false"
    assert texto(it, "tmdb_id") == "791523"
    assert texto(it, "imdb_id") == "tt2056785"
    assert it.find("tvdb_id") is None
    assert texto(it, "position") == "1"
    assert texto(it, "score") == "8.0"
    assert texto(it, "votes") == "4014"
    assert texto(it, "country") == "US"
    assert it.find("year") is None
    enc = it.find("enclosure")
    assert enc is not None
    assert enc.get("url") == "https://pics.filmaffinity.com/wildwood-283743995-msmall.jpg"
    assert enc.get("type") == "image/jpeg"
    # descripción en español con director y país
    desc = texto(it, "description")
    assert "Dirección: Travis Knight." in desc
    assert "País: Estados Unidos." in desc


def test_item_pelicula_sin_tmdb_omite_ids(client):
    root = parse_feed(client.get("/feed/top-1000").content)
    it = items(root)[1]
    assert it.find("tmdb_id") is None
    assert it.find("imdb_id") is None
    # pero sigue teniendo cartelo, posición y país
    assert it.find("enclosure") is not None
    assert texto(it, "position") == "2"
    assert texto(it, "country") == "ES"


def test_orden_del_dataset_se_conserva(client):
    root = parse_feed(client.get("/feed/top-1000").content)
    posiciones = [texto(it, "position") for it in items(root)]
    assert posiciones == ["1", "2"]
    titulos = [texto(it, "title") for it in items(root)]
    assert titulos[0].startswith("Wildwood")
    assert titulos[1].startswith("Película sin coincidencia")


# --- serie -----------------------------------------------------------------

def test_item_serie_lleva_tvdb(client):
    root = parse_feed(client.get("/feed/top-1000-series").content)
    it = items(root)[0]
    assert texto(it, "title") == "The Wire (Bajo escucha) (2002)"
    assert texto(it, "tvdb_id") == "79126"
    assert it.find("imdb_id") is None
    assert texto(it, "tmdb_id") == "1438"
    assert texto(it, "score") == "8.8"
    assert texto(it, "votes") == "51846"
    assert texto(it, "country") == "US"


# --- best_por_anio ---------------------------------------------------------

def test_item_best_sin_cartelo_ni_votos(client):
    root = parse_feed(client.get("/feed/since-2010/box-office").content)
    it = items(root)[0]
    # el título NO lleva el año añadido
    assert texto(it, "title") == "Boyhood (Momentos de una vida)"
    assert it.find("enclosure") is None
    assert it.find("score") is None
    assert it.find("votes") is None
    assert texto(it, "imdb_id") == "tt1065073"  # best sí lleva imdb_id
    assert texto(it, "year") == "2014"
    assert texto(it, "position") == "1"
    assert texto(it, "country") == "US"
    desc = texto(it, "description")
    assert "Año(s): 2014." in desc
    assert "Peter Travers" in desc


def test_item_best_anio_multiplo(client):
    root = parse_feed(client.get("/feed/since-2010/award-winners").content)
    it = items(root)[0]
    assert texto(it, "year") == "2013;2014"
    assert texto(it, "country") == "GB"


def test_critics_picks_orden(client):
    root = parse_feed(client.get("/feed/since-2010/critics-picks").content)
    assert [texto(it, "position") for it in items(root)] == ["1", "2"]


# --- errores y endpoints auxiliares ---------------------------------------

def test_feed_desconocido_da_404(client):
    assert client.get("/feed/no-existe").status_code == 404
    assert client.get("/feed/since-2010/no-existe").status_code == 404


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "scraping" in body
    assert body["scraping"]["scraping"] == "desactivado"


def test_index_lista_los_feeds(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    for ruta in FEEDS_RUTA.values():
        assert ruta in resp.text
    # El índice enlaza el favicon para que aparezca en la pestaña del navegador.
    assert 'href="/favicon.ico"' in resp.text


# --- atajos, 404 informativo y favicon --------------------------------------

@pytest.mark.parametrize("ruta", ["/feed", "/feeds", "/feed/since-2010"])
def test_atajos_redirigen_al_indice(client, ruta):
    # Quien acierta a medias (/feed, /feeds, /feed/since-2010) cae en el índice.
    resp = client.get(ruta, follow_redirects=False)
    assert resp.status_code in (301, 302, 303, 307, 308)
    assert resp.headers["location"] == "/"


def test_feed_desconocido_lista_lo_disponible(client):
    # El 404 no es mudo: enumera los feeds existentes para orientar a quien se equivoca.
    detalle = client.get("/feed/no-existe").json()["detail"]
    assert "/feed/top-1000" in detalle
    assert "/feed/since-2010/critics-picks" in detalle


def test_favicon_se_sirve(client):
    resp = client.get("/favicon.ico")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/x-icon")
    # Cabecera de un fichero ICO válido: reserved=0, type=1 (icono).
    assert resp.content[:4] == b"\x00\x00\x01\x00"


# --- caché -------------------------------------------------------------------

def test_cache_sirve_copia_y_mtime_invalida(client, data_dir):
    import json
    import time
    import app as app_module

    # Primera petición: construye y cachea.
    r1 = client.get("/feed/top-current")
    assert app_module._CACHE.get("top-current") is not None

    # Segunda petición sin cambios: se sirve la copia en caché (mismo contenido).
    r2 = client.get("/feed/top-current")
    assert r1.content == r2.content

    # Modifico el fichero (nuevo mtime + contenido) -> debe reconstruirse.
    time.sleep(0.01)
    ruta = data_dir / "top100_current" / "ranking_completo.json"
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos[0]["titulo"] = "Título nuevo"
    ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    import os
    os.utime(ruta, (time.time() + 5, time.time() + 5))

    r3 = client.get("/feed/top-current")
    assert "Título nuevo" in r3.text


# --- schedule / catch-up de scraping --------------------------------------

def test_parse_schedule_valido():
    assert scraping.parse_schedule("7@03:00") == (7, (3, 0))
    assert scraping.parse_schedule("1@05:00") == (1, (5, 0))
    assert scraping.parse_schedule(" 30@02:15 ") == (30, (2, 15))


@pytest.mark.parametrize("texto", ["", None, "7", "7@25:00", "0@03:00", "7@03:70", "@03:00"])
def test_parse_schedule_invalido(texto):
    assert scraping.parse_schedule(texto) is None


def test_proxima_ejecucion_semanal():
    ultimo = datetime(2026, 12, 1, 3, 0)
    assert scraping.proxima_ejecucion(ultimo, 7, (3, 0)) == datetime(2026, 12, 8, 3, 0)


def test_proxima_ejecucion_catchup_vencida():
    # Último run hace 10 días con intervalo 7 -> la próxima ya venció (catch-up).
    ultimo = datetime.now() - timedelta(days=10)
    assert scraping.proxima_ejecucion(ultimo, 7, (3, 0)) <= datetime.now()


def test_proxima_ejecucion_diaria_no_salta_dia():
    # Tras un catch-up a las 14:00, el siguiente run diario es mañana 05:00.
    ultimo = datetime(2026, 12, 10, 14, 0)
    assert scraping.proxima_ejecucion(ultimo, 1, (5, 0)) == datetime(2026, 12, 11, 5, 0)


def test_proxima_ejecucion_sin_ultimo_es_hoy_o_manana():
    p = scraping.proxima_ejecucion(None, 1, (23, 59))
    assert p >= datetime.now()
    assert (p.date() - datetime.now().date()) in (timedelta(0), timedelta(1))


def test_lanzar_pipeline_ok(data_dir, monkeypatch):
    # El pipeline se busca en el directorio de CÓDIGO (scraping.RAIZ), no en DATA_DIR.
    # Se apunta RAIZ al tmp y se escribe allí un stub que termina en 0: el worker lo
    # registra como "ok" y fija ultimo_run. Se usa un stub (no el pipeline real del
    # repo) para no lanzar scraping en los tests.
    monkeypatch.setattr(scraping, "RAIZ", data_dir)
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    (data_dir / "top1000" / "pipeline.py").write_text("import sys; sys.exit(0)")
    scraping._estado.clear()
    scraping._lanzar("top1000")
    estado = scraping.estado()["datasets"]["top1000"]
    assert estado["ultimo_resultado"] == "ok"
    assert estado["ultimo_run"] is not None


def test_lanzar_sin_pipeline_no_rompe(data_dir, monkeypatch):
    # El pipeline se busca en scraping.RAIZ (código). Se apunta al tmp, donde el
    # fixture creó la carpeta top100_current pero NO escribió pipeline.py dentro:
    # se registra "sin_pipeline" sin lanzar nada ni tumbar el servicio.
    monkeypatch.setattr(scraping, "RAIZ", data_dir)
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    scraping._estado.clear()
    scraping._lanzar("top100_current")
    estado = scraping.estado()["datasets"]["top100_current"]
    assert estado["ultimo_resultado"] == "sin_pipeline"
    assert estado["ultimo_run"] is None
