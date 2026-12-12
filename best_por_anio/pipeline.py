#!/usr/bin/env python3
"""Punto de entrada único de best_por_anio: ejecuta las tres fases en orden.

    .venv/bin/python -u best_por_anio/pipeline.py     # desde la raíz del repo

Fases:
1) extraer_best.py     descarga las páginas nuevas y reconstruye las listas
2) tmdb_enriquecer.py  busca en TMDb solo las películas sin tmdb_id
3) tmdb_imdb.py        completa imdb_id solo donde falta

Es idempotente y reanudable: se ejecuta siempre igual, desde la primera vez
o para actualizar cuando FilmAffinity publique un año nuevo, sin tocar nada a
mano. Los años objetivo los calcula extraer_best.py (2010 hasta el año
anterior al actual). Si una fase se detiene (p. ej. desafío de Cloudflare,
código 2), el pipeline para y propaga el código: reejecútalo más tarde, el
progreso se conserva.
"""
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).parent
FASES = ("extraer_best.py", "tmdb_enriquecer.py", "tmdb_imdb.py")


def main() -> int:
    for fase in FASES:
        print(f"\n=== {fase} ===", flush=True)
        r = subprocess.run([sys.executable, "-u", str(AQUI / fase)], cwd=AQUI)
        if r.returncode != 0:
            if r.returncode == 2:
                print(f"\n{fase}: desafío de Cloudflare — parar. Reejecuta el "
                      f"pipeline más tarde; el progreso se conserva.",
                      file=sys.stderr)
            else:
                print(f"\n{fase}: terminó con código {r.returncode}.",
                      file=sys.stderr)
            return r.returncode
    print("\nPipeline completo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())