#!/usr/bin/env python3
"""Pipeline de actualización del top 100 del período (topgen, solo cine).

    .venv/bin/python top100_current/pipeline.py     # desde la raíz del repo

Ejecuta las tres fases en orden, con el venv único de la raíz:

  1. descargar_todo.py --forzar  Recarga COMPLETA del top (GET + 3 POST de
     30 en 30, 6 s de pausa; se descargan 120 y se recorta a 100). La fusión
     por fa_id es no destructiva: el enriquecimiento existente se conserva
     película a película; las que salen del top se retiran (se avisa); las que
     entran llegan como "pendiente". --forzar se salta la confirmación
     interactiva: la fusión ya está probada y el pipeline tiene que poder
     ejecutarse desatendido, a cualquier hora.
  2. tmdb_enriquecer.py          Enriquece en TMDb las películas pendientes.
     sin_resultado es veredicto y no se re-busca (para eso está --repasar,
     manual; el pipeline nunca lo usa).
  3. tmdb_imdb.py                Rellena imdb_id en las que tienen tmdb_id.

Interrumpible en cualquier momento: cada fase guarda su progreso y se relanza.
Bloqueo de Cloudflare (código 2): prueba más tarde; no se pierde nada.
El ranking es una fuente VIVA: posiciones, notas y votos cambian entre
ejecuciones, y eso es esperable — el diff del dataset es la actualización.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent

FASES = (
    ["descargar_todo.py", "--forzar"],
    ["tmdb_enriquecer.py"],
    ["tmdb_imdb.py"],
)


def main() -> int:
    for fase in FASES:
        print(f"\n=== {' '.join(fase)} ===", flush=True)
        r = subprocess.run([sys.executable, "-u", *fase], cwd=BASE)
        if r.returncode != 0:
            if r.returncode == 2:
                print(f"\n{fase[0]}: bloqueo de Cloudflare. Prueba más tarde; "
                      f"no se ha perdido nada.")
            else:
                print(f"\n{fase[0]} ha terminado con código {r.returncode}; "
                      f"pipeline detenido.")
            return r.returncode
    print("\nPipeline completo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())