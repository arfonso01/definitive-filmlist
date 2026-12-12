"""
Pipeline completo: descargar -> enriquecer TMDb -> tvdb_id, en un solo paso.

    .venv/bin/python top1000_series/pipeline.py     # desde la raíz del repo

Ejecuta los tres pasos en orden, con el venv único de la raíz:

  1. descargar_todo.py --forzar    recarga completa del ranking (GET + 33 POST
                                   de 30 en 30, con pausa de cortesía; ~4 min).
                                   La fusión por fa_id es no destructiva: el
                                   enriquecimiento se conserva serie a serie;
                                   las que salen del top 1000 se retiran (se
                                   avisa); las que entran llegan como
                                   "pendiente". --forzar se salta la confirmación
                                   interactiva porque la fusión está probada y el
                                   pipeline debe poder ejecutarse desatendido.
  2. tmdb_enriquecer.py            enriquece en TMDb las pendientes (~1 req/s).
                                   "sin_resultado" es veredicto: no se re-busca
                                   en cada ejecución (para re-buscarlas está
                                   --repasar, manual; el pipeline nunca lo usa).
  3. tmdb_tvdb.py                  rellena tvdb_id vía /tv/{id}/external_ids.

Interrumpible en cualquier momento (Ctrl-C): cada paso guarda su progreso y se
relanza. Bloqueo de Cloudflare (código 2): prueba más tarde; no se ha perdido
nada.

El ranking es una fuente viva: posiciones, notas y votos cambian entre
ejecuciones, y eso es esperable — el diff del dataset entre dos ejecuciones es
la actualización.
"""

import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent

FASES = (
    ["descargar_todo.py", "--forzar"],
    ["tmdb_enriquecer.py"],
    ["tmdb_tvdb.py"],
)


def main() -> int:
    for i, fase in enumerate(FASES, 1):
        print(f"\n=== FASE {i}/{len(FASES)}: {' '.join(fase)} ===", flush=True)
        r = subprocess.run([sys.executable, "-u", *fase], cwd=BASE)
        if r.returncode != 0:
            if r.returncode == 2:
                print("\nBLOQUEADO por Cloudflare: espera un rato y relanza "
                      "`python pipeline.py`; cada fase es reanudable.")
            else:
                print(f"\nLa fase {i} falló (código {r.returncode}). "
                      "Revisa el mensaje de arriba y relanza `python pipeline.py`.")
            return r.returncode
    print("\nPipeline completo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
