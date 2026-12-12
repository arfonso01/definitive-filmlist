"""Backend RSS de definitive-filmlist.

Sirve los cuatro datasets como feeds RSS 2.0 construidos **a mano** con
`xml.etree` (sin `feedgen`). Además, mediante `scraping.py`, gestiona el
refresco automático de los datasets lanzando sus `pipeline.py` existentes.

Los feeds se sirven en el **orden del dataset** y los campos del `<item>` se
unifican lo más posible: los que no aplican se omiten (p. ej. `best_por_anio`
no lleva cartelo ni votos, y las series llevan `tvdb_id` en vez de `imdb_id`).
"""

from __future__ import annotations

import json
import os
import threading
import time
import xml.etree.ElementTree as ET
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

import scraping

RAIZ = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or (RAIZ / "data"))
# El .env vive en la raíz del repo (junto a app.py), no en data/.
load_dotenv(RAIZ / ".env")

ENLACE_CANAL = "https://www.filmaffinity.com"
TTL_DEFECTO_MINUTOS = 20
FAVICON = RAIZ / "favicon.ico"

# Configuración data-driven de los feeds. `kind` decide qué campos del <item>
# se emiten: movie/series llevan score+votes; best lleva year (sin cartelo).
FEEDS = {
    "top-1000": {
        "ruta": "/feed/top-1000",
        "fichero": "top1000/ranking_completo.json",
        "kind": "movie",
        "titulo": "FilmAffinity — Top 1000 películas",
        "descripcion": "Las 1000 películas mejor valoradas de la historia según el "
                       "ranking de FilmAffinity, enriquecidas con TMDb e IMDb.",
    },
    "top-1000-series": {
        "ruta": "/feed/top-1000-series",
        "fichero": "top1000_series/ranking_series.json",
        "kind": "series",
        "titulo": "FilmAffinity — Top 1000 series",
        "descripcion": "Las 1000 series mejor valoradas según el ranking de "
                       "FilmAffinity, enriquecidas con TMDb y TVDb.",
    },
    "top-current": {
        "ruta": "/feed/top-current",
        "fichero": "top100_current/ranking_completo.json",
        "kind": "movie",
        "titulo": "FilmAffinity — Top 100 del momento",
        "descripcion": "Las 100 películas mejor valoradas del período en curso según "
                       "FilmAffinity (solo cine), enriquecidas con TMDb e IMDb.",
    },
    "box-office": {
        "ruta": "/feed/since-2010/box-office",
        "fichero": "best_por_anio/listas_taquilla.json",
        "kind": "best",
        "titulo": "FilmAffinity — Mayor recaudación desde 2010",
        "descripcion": "Las películas con mayor recaudación de cada año según "
                       "FilmAffinity, desde 2010.",
    },
    "award-winners": {
        "ruta": "/feed/since-2010/award-winners",
        "fichero": "best_por_anio/listas_premios.json",
        "kind": "best",
        "titulo": "FilmAffinity — Más premiadas desde 2010",
        "descripcion": "Las películas más premiadas de cada año según FilmAffinity, "
                       "desde 2010.",
    },
    "critics-picks": {
        "ruta": "/feed/since-2010/critics-picks",
        "fichero": "best_por_anio/listas_critica.json",
        "kind": "best",
        "titulo": "FilmAffinity — Elección de la crítica desde 2010",
        "descripcion": "Las mejores películas de cada año según famosos críticos "
                       "mundiales, desde 2010.",
    },
}

_CACHE: dict[str, tuple[float, bytes, float]] = {}  # nombre -> (mtime, rss, monotonic)
_CACHE_LOCK = threading.Lock()


def _ttl_segundos() -> float:
    try:
        return float(os.environ.get("FEED_CACHE_TTL_MINUTES", TTL_DEFECTO_MINUTOS)) * 60
    except ValueError:
        return TTL_DEFECTO_MINUTOS * 60


def construir_descripcion(kind: str, it: dict) -> str:
    """Descripción en español, adaptada al tipo de dataset."""
    partes: list[str] = []
    directores = it.get("directores") or []
    nombres = [d.get("nombre") for d in directores if d.get("nombre")]
    if nombres:
        partes.append("Dirección: " + ", ".join(nombres) + ".")
    if kind == "best":
        anios = it.get("anios")
        if anios:
            partes.append(f"Año(s): {anios}.")
        detalle = it.get("detalle")
        if detalle:
            partes.append(str(detalle).strip())
    else:
        pais = it.get("pais")
        if pais:
            partes.append(f"País: {pais}.")
        tmdb_name = it.get("tmdb_name")
        if tmdb_name:
            partes.append(f"Título TMDb: {tmdb_name}.")
        tmdb_estado = it.get("tmdb_estado")
        if tmdb_estado:
            partes.append(f"Coincidencia TMDb: {tmdb_estado}.")
    return " ".join(partes)


def agregar_item(canal: ET.Element, kind: str, it: dict) -> None:
    item = ET.SubElement(canal, "item")

    titulo = it.get("titulo") or ""
    if kind in ("movie", "series"):
        anio = it.get("anio")
        titulo_completo = f"{titulo} ({anio})" if anio else titulo
    else:
        titulo_completo = titulo  # en best no se añade el año al título

    ET.SubElement(item, "title").text = titulo_completo

    enlace = it.get("enlace")
    if enlace:
        ET.SubElement(item, "link").text = enlace

    fa_id = it.get("fa_id")
    if fa_id:
        ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = f"fa-{fa_id}"

    descripcion = construir_descripcion(kind, it)
    if descripcion:
        ET.SubElement(item, "description").text = descripcion

    poster = it.get("poster_url")
    if poster:
        ET.SubElement(item, "enclosure", {"url": poster, "type": "image/jpeg"})

    tmdb_id = it.get("tmdb_id")
    if tmdb_id:
        ET.SubElement(item, "tmdb_id").text = str(tmdb_id)

    if kind == "series":
        tvdb_id = it.get("tvdb_id")
        if tvdb_id:
            ET.SubElement(item, "tvdb_id").text = str(tvdb_id)
    else:
        imdb_id = it.get("imdb_id")
        if imdb_id:
            ET.SubElement(item, "imdb_id").text = imdb_id

    posicion = it.get("posicion")
    if posicion is not None:
        ET.SubElement(item, "position").text = str(posicion)

    if kind in ("movie", "series"):
        nota = it.get("nota_media")
        if nota is not None:
            ET.SubElement(item, "score").text = f"{float(nota):.1f}"
        votos = it.get("num_votos")
        if votos is not None:
            ET.SubElement(item, "votes").text = str(votos)
    else:
        anios = it.get("anios")
        if anios:
            ET.SubElement(item, "year").text = str(anios)

    pais_iso = it.get("pais_iso")
    if pais_iso:
        ET.SubElement(item, "country").text = pais_iso


def construir_rss(conf: dict, items: list, mtime: float) -> bytes:
    raiz = ET.Element("rss", {"version": "2.0"})
    canal = ET.SubElement(raiz, "channel")
    ET.SubElement(canal, "title").text = conf["titulo"]
    ET.SubElement(canal, "description").text = conf["descripcion"]
    ET.SubElement(canal, "link").text = ENLACE_CANAL
    ET.SubElement(canal, "language").text = "es"
    ET.SubElement(
        canal, "lastBuildDate"
    ).text = format_datetime(datetime.fromtimestamp(mtime, tz=timezone.utc), usegmt=True)
    for it in items:
        agregar_item(canal, conf["kind"], it)
    return ET.tostring(raiz, encoding="utf-8", xml_declaration=True)


def build_feed(nombre: str) -> bytes:
    """Devuelve el RSS del feed, con caché por mtime + TTL.

    Si el fichero no cambió y la entrada sigue fresca, se sirve la copia en
    caché. Si algo falla al reconstruir, se sirve la última buena copia (nunca
    un 500) cuando exista.
    """
    conf = FEEDS[nombre]
    ruta = DATA_DIR / conf["fichero"]
    ttl = _ttl_segundos()
    ahora = time.monotonic()

    with _CACHE_LOCK:
        entrada = _CACHE.get(nombre)
    if entrada is not None:
        mtime_cache, rss_cache, construido = entrada
        try:
            mtime_actual = ruta.stat().st_mtime
        except OSError:
            mtime_actual = None
        if mtime_actual == mtime_cache and (ahora - construido) < ttl:
            return rss_cache

    try:
        mtime = ruta.stat().st_mtime
        items = json.loads(ruta.read_text(encoding="utf-8"))
        rss = construir_rss(conf, items, mtime)
    except Exception:
        with _CACHE_LOCK:
            entrada = _CACHE.get(nombre)
        if entrada is not None:
            return entrada[1]  # última buena copia conocida
        raise

    with _CACHE_LOCK:
        _CACHE[nombre] = (mtime, rss, ahora)
    return rss


@asynccontextmanager
async def lifespan(_app: FastAPI):
    scraping.iniciar()
    yield
    scraping.detener()


app = FastAPI(title="definitive-filmlist RSS", lifespan=lifespan)


def _feed(nombre: str) -> Response:
    if nombre not in FEEDS:
        disponibles = ", ".join(conf["ruta"] for conf in FEEDS.values())
        raise HTTPException(
            status_code=404,
            detail=f"Feed «{nombre}» desconocido. Feeds disponibles: {disponibles}.",
        )
    # charset explícito: sin él, los clientes que se guían por la cabecera HTTP (y no por la
    # declaración XML) decodifican el UTF-8 como Latin-1 y las tildes salen «Ã³» en vez de «ó».
    return Response(content=build_feed(nombre), media_type="application/rss+xml; charset=utf-8")


# Atajos amables: quien acierta a medias cae en el índice en vez de un 404.
# Deben registrarse ANTES de /feed/{nombre}: Starlette resuelve el orden de las
# rutas por inscripción, así que la estática /feed/since-2010 debe ganar a la
# paramétrica /feed/{nombre} (que también casaría con «since-2010»).
@app.get("/feed", include_in_schema=False)
@app.get("/feeds", include_in_schema=False)
@app.get("/feed/since-2010", include_in_schema=False)
def _redirigir_a_indice() -> RedirectResponse:
    return RedirectResponse(url="/")


@app.get("/feed/{nombre}")
def feed(nombre: str) -> Response:
    return _feed(nombre)


@app.get("/feed/since-2010/{nombre}")
def feed_desde_2010(nombre: str) -> Response:
    return _feed(nombre)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "scraping": scraping.estado()}


# Favicon (tira de película, basado en Bootstrap Icons, MIT). Se sirve desde la
# raíz para que los navegadores lo encuentren en /favicon.ico sin configuración.
@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    if not FAVICON.exists():
        raise HTTPException(status_code=404, detail="favicon.ico no encontrado")
    return FileResponse(FAVICON, media_type="image/x-icon")


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    filas = "\n".join(
        f'      <li><a href="{conf["ruta"]}">{conf["titulo"]}</a> '
        f'<code>{conf["fichero"]}</code></li>'
        for conf in FEEDS.values()
    )
    return f"""<!doctype html>
<html lang="es">
  <head>
    <meta charset="utf-8">
    <link rel="icon" type="image/x-icon" href="/favicon.ico">
    <title>definitive-filmlist — feeds RSS</title>
  </head>
  <body>
    <h1>definitive-filmlist — feeds RSS</h1>
    <ul>
{filas}
    </ul>
    <p><a href="/health">/health</a> — estado del scrapeo automático.</p>
  </body>
</html>
"""
