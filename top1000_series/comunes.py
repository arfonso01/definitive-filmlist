#!/usr/bin/env python3
"""Escritura compartida del dataset de SERIES, para que descargar_todo.py,
tmdb_enriquecer.py y tmdb_tvdb.py escriban SIEMPRE el mismo formato.

- ranking_series.json: lista de series con indent=1, ensure_ascii=False.
  Contiene TODAS las filas sondeadas, incluidas las marcadas
  descartada=true (temporadas duplicadas verificadas en TMDb): el JSON es el
  estado de trabajo del pipeline y la marca evita re-procesarlas.
- ranking_series.csv: 17 columnas fijas (COLUMNAS); campos ausentes o None
  se escriben como celda vacía. SOLO las filas no descartadas: es el dataset
  público. Nota: en vez de imdb_id (películas) se usa tvdb_id, según lo acordado.
"""
import csv
import json
from pathlib import Path

COLUMNAS = ["posicion", "titulo", "anio", "pais", "pais_iso", "director",
            "reparto", "nota_media", "num_votos", "fa_id", "tmdb_id", "tvdb_id",
            "tmdb_name", "tmdb_year", "tmdb_estado", "enlace", "poster_url"]


def fila(p: dict) -> list:
    return [
        p["posicion"], p["titulo"], p["anio"], p["pais"], p["pais_iso"],
        "; ".join(d["nombre"] for d in p.get("directores", [])),
        "; ".join(a["nombre"] for a in p.get("reparto", [])),
        p.get("nota_media") if p.get("nota_media") is not None else "",
        p.get("num_votos") if p.get("num_votos") is not None else "",
        p.get("fa_id", ""),
        p.get("tmdb_id") if p.get("tmdb_id") is not None else "",
        p.get("tvdb_id") if p.get("tvdb_id") is not None else "",
        p.get("tmdb_name", "") or "",
        p.get("tmdb_year", "") or "",
        p.get("tmdb_estado", "pendiente"),
        p.get("enlace", ""), p.get("poster_url", ""),
    ]


def escribir_salida(peliculas: list[dict], carpeta: Path) -> None:
    """Guarda ranking_series.json (TODAS las filas, con su estado) y
    ranking_series.csv (solo las no descartadas: el dataset público)."""
    peliculas = sorted(peliculas, key=lambda p: p["posicion"])
    with open(carpeta / "ranking_series.json", "w", encoding="utf-8") as f:
        json.dump(peliculas, f, ensure_ascii=False, indent=1)
    with open(carpeta / "ranking_series.csv", "w", encoding="utf-8",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNAS)
        for p in peliculas:
            if not p.get("descartada"):
                w.writerow(fila(p))