#!/usr/bin/env python3
"""Escritura compartida del dataset, para que descargar_todo.py,
tmdb_enriquecer.py y tmdb_imdb.py escriban SIEMPRE el mismo formato.

- ranking_completo.json: lista de películas con indent=1, ensure_ascii=False.
- ranking_completo.csv: 17 columnas fijas (COLUMNAS); campos ausentes o None
  se escriben como celda vacía.
"""
import csv
import json
from pathlib import Path

COLUMNAS = ["posicion", "titulo", "anio", "pais", "pais_iso", "director",
            "reparto", "nota_media", "num_votos", "fa_id", "tmdb_id", "imdb_id",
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
        p.get("imdb_id", "") or "",
        p.get("tmdb_name", "") or "",
        p.get("tmdb_year", "") or "",
        p.get("tmdb_estado", "pendiente"),
        p.get("enlace", ""), p.get("poster_url", ""),
    ]


def escribir_salida(peliculas: list[dict], carpeta: Path) -> None:
    """Guarda ranking_completo.json y ranking_completo.csv en `carpeta`."""
    peliculas = sorted(peliculas, key=lambda p: p["posicion"])
    with open(carpeta / "ranking_completo.json", "w", encoding="utf-8") as f:
        json.dump(peliculas, f, ensure_ascii=False, indent=1)
    with open(carpeta / "ranking_completo.csv", "w", encoding="utf-8",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(COLUMNAS)
        for p in peliculas:
            w.writerow(fila(p))