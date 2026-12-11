#!/usr/bin/env python3
"""Escritura compartida del dataset BEST POR AÑO, para que extraer_best.py,
tmdb_enriquecer.py y tmdb_imdb.py escriban SIEMPRE el mismo formato.

Tres listas (una por categoría), cada película aparece UNA sola vez por lista,
ordenadas por número de apariciones (desempate: título alfabético):

- listas_premios:   películas premiadas en las páginas "más premiadas".
- listas_critica:   películas incluidas en los top-10 de críticos mundiales.
- listas_taquilla:  películas en las listas de mayor recaudación.

Ficheros:
- best_trabajo.json: estado de trabajo {"premios": [...], "critica": [...],
  "taquilla": [...]}; lo leen y reescriben los scripts de enriquecimiento.
- listas_<categoría>.json / .csv: salida pública, una por categoría.

Columnas fijas (COLUMNAS); campos ausentes o None se escriben como celda vacía.
"""
import csv
import json
from pathlib import Path

COLUMNAS = ["posicion", "titulo", "fa_id", "pais", "n_apariciones", "anios",
            "detalle", "enlace", "tmdb_id", "imdb_id", "tmdb_name", "tmdb_year",
            "tmdb_estado", "tmdb_aviso"]
CATEGORIAS = ("premios", "critica", "taquilla")


def fila(p: dict) -> list:
    return [
        p["posicion"], p["titulo"], p["fa_id"], p.get("pais", ""),
        p["n_apariciones"], p["anios"], p.get("detalle", ""), p.get("enlace", ""),
        p.get("tmdb_id") if p.get("tmdb_id") is not None else "",
        p.get("imdb_id") or "",
        p.get("tmdb_name", "") or "",
        p.get("tmdb_year", "") or "",
        p.get("tmdb_estado", "pendiente"),
        p.get("tmdb_aviso", "") or "",
    ]


def escribir_salida(listas: dict[str, list[dict]], carpeta: Path) -> None:
    """Guarda best_trabajo.json (todas las categorías, con su estado) y, por
    cada categoría, listas_<categoría>.json y listas_<categoría>.csv."""
    with open(carpeta / "best_trabajo.json", "w", encoding="utf-8") as f:
        json.dump(listas, f, ensure_ascii=False, indent=1)
    for cat in CATEGORIAS:
        filas = listas.get(cat, [])
        with open(carpeta / f"listas_{cat}.json", "w", encoding="utf-8") as f:
            json.dump(filas, f, ensure_ascii=False, indent=1)
        with open(carpeta / f"listas_{cat}.csv", "w", encoding="utf-8",
                  newline="") as f:
            w = csv.writer(f)
            w.writerow(COLUMNAS)
            for p in filas:
                w.writerow(fila(p))