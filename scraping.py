"""Worker en 2.º plano que refresca los datasets lanzando los `pipeline.py`
existentes (no reimplementa el scrapeo).

Cada dataset tiene su intervalo (días) y hora concreta, editables por variable
de entorno con el formato `"<dias>@<HH:MM>"` (p. ej. `7@03:00`). El worker es
**serializado** (un pipeline a la vez, para respetar la pausa de FilmAffinity y
el ritmo de TMDb) y **recupera los runs perdidos**: al arrancar, si a un dataset
ya le tocaba y el servidor estuvo apagado, se lanza enseguida (catch-up).

El estado (último run por dataset) se persiste en `DATA_DIR/.scrape_state.json`
para que el catch-up funcione entre reinicios. Un fallo (captcha `exit 2`,
timeout, …) se registra y se reintenta más tarde; nunca tumba el servicio.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from datetime import datetime, time, timedelta
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent

# Carpeta del dataset -> variable de entorno con su "<dias>@<HH:MM>".
DATASETS = {
    "top1000": "SCRAPE_TOP1000",
    "top1000_series": "SCRAPE_TOP1000_SERIES",
    "top100_current": "SCRAPE_TOP_CURRENT",
    "best_por_anio": "SCRAPE_BEST_POR_ANIO",
}

_SCHEDULE_RE = re.compile(r"^(\d+)@(\d{1,2}):(\d{2})$")

INTERVALO_COMPROBACION = 60        # segundos entre vueltas del bucle
MIN_ENTRE_INTENTOS = 30 * 60       # separación mínima entre dos intentos del mismo dataset
_TIMEOUT_DEFECTO_MINUTOS = 180

_lock = threading.Lock()
_thread: threading.Thread | None = None
_stop = threading.Event()
_estado: dict[str, dict] = {}     # dataset -> {"ultimo_run", "ultimo_intento", "resultado"}
_en_curso: str | None = None      # dataset con un pipeline en marcha (o None)


def _data_dir() -> Path:
    """Carpeta de datos/estado (<repo>/data en local; /data en Docker)."""
    return Path(os.environ.get("DATA_DIR") or (RAIZ / "data"))


def habilitado() -> bool:
    """¿Está activado el scrapeo automático? (SCRAPE_ENABLED)"""
    return os.environ.get("SCRAPE_ENABLED", "").strip().lower() in (
        "true", "1", "yes", "si", "sí",
    )


def parse_schedule(texto: str | None) -> tuple[int, tuple[int, int]] | None:
    """`"<dias>@<HH:MM>"` -> (dias, (hora, minuto)); None si no es válido."""
    if not texto:
        return None
    m = _SCHEDULE_RE.match(texto.strip())
    if not m:
        return None
    dias, hora, minuto = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if dias < 1 or hora > 23 or minuto > 59:
        return None
    return dias, (hora, minuto)


def proxima_ejecucion(ultimo: datetime | None, dias: int, hora: tuple[int, int]) -> datetime:
    """Próxima ejecución: la primera `<HH:MM>` en un día igual o posterior a
    `ultimo + dias` días. Sin último run, la próxima `<HH:MM>` (hoy o mañana).
    """
    ahora = datetime.now()
    h, m = hora
    if ultimo is None:
        p = ahora.replace(hour=h, minute=m, second=0, microsecond=0)
        if p <= ahora:
            p += timedelta(days=1)
        return p
    dia_objetivo = ultimo.date() + timedelta(days=dias)
    p = datetime.combine(dia_objetivo, time(h, m))
    if p <= ultimo:  # no debería darse (el día objetivo es posterior), a salvo
        p += timedelta(days=1)
    return p


def _cargar_estado() -> dict:
    ruta = _data_dir() / ".scrape_state.json"
    if ruta.exists():
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
            if isinstance(datos, dict):
                return datos
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _guardar_estado() -> None:
    ruta = _data_dir() / ".scrape_state.json"
    try:
        ruta.write_text(
            json.dumps(_estado, indent=2, ensure_ascii=False, sort_keys=True),
            encoding="utf-8",
        )
    except OSError:
        pass


def _timeout_segundos() -> float:
    try:
        minutos = float(os.environ.get("SCRAPE_TIMEOUT_MINUTES", _TIMEOUT_DEFECTO_MINUTOS))
    except ValueError:
        minutos = _TIMEOUT_DEFECTO_MINUTOS
    return max(1.0, minutos) * 60


def _deberia_ejecutarse(dataset: str) -> bool:
    sched = parse_schedule(os.environ.get(DATASETS[dataset], ""))
    if sched is None:
        return False
    dias, hora = sched
    ahora = datetime.now()
    with _lock:
        est = dict(_estado.get(dataset, {}))
    ultimo_iso = est.get("ultimo_run")
    intento_iso = est.get("ultimo_intento")
    ultimo = datetime.fromisoformat(ultimo_iso) if ultimo_iso else None
    intento = datetime.fromisoformat(intento_iso) if intento_iso else None
    # Tras un intento reciente (sobre todo fallido), esperar antes de reintentar.
    if intento is not None and (ahora - intento).total_seconds() < MIN_ENTRE_INTENTOS:
        return False
    return ahora >= proxima_ejecucion(ultimo, dias, hora)


def _lanzar(dataset: str) -> None:
    """Lanza el `pipeline.py` del dataset (serializado) y registra el resultado.

    El pipeline vive en el repo (`<repo>/<dataset>/pipeline.py`), no en `data/`;
    los datos los escribe vía `DATOS` dentro de `<repo>/data/<dataset>/`.
    """
    global _en_curso
    _en_curso = dataset
    pipeline = RAIZ / dataset / "pipeline.py"
    if not pipeline.exists():
        # Falta el pipeline del dataset (p. ej. imagen sin ese código):
        # se registra y se reintenta en el próximo run, sin tumbar el servicio.
        with _lock:
            est = dict(_estado.get(dataset, {}))
            est["ultimo_intento"] = datetime.now().isoformat(timespec="seconds")
            est["resultado"] = "sin_pipeline"
            _estado[dataset] = est
            _guardar_estado()
        _en_curso = None
        return
    try:
        proc = subprocess.run(
            [sys.executable, str(pipeline)],
            cwd=str(RAIZ),
            timeout=_timeout_segundos(),
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            resultado = "ok"
        elif proc.returncode == 2:
            resultado = "captcha"  # FilmAffinity pidió captcha: se reintenta luego
        else:
            resultado = f"error_{proc.returncode}"
    except subprocess.TimeoutExpired:
        resultado = "timeout"
    except OSError as exc:
        resultado = f"error_{exc.__class__.__name__}"
    fin = datetime.now()
    with _lock:
        est = dict(_estado.get(dataset, {}))
        est["ultimo_intento"] = fin.isoformat(timespec="seconds")
        est["resultado"] = resultado
        if resultado == "ok":
            est["ultimo_run"] = fin.isoformat(timespec="seconds")
        _estado[dataset] = est
        _guardar_estado()
    _en_curso = None


def _bucle() -> None:
    while not _stop.is_set():
        for dataset in DATASETS:
            if _stop.is_set():
                break
            if _deberia_ejecutarse(dataset):
                _lanzar(dataset)
        _stop.wait(INTERVALO_COMPROBACION)


def iniciar() -> bool:
    """Arranca el worker si el scrapeo está habilitado. Devuelve si arrancó."""
    global _thread
    if _thread is not None and _thread.is_alive():
        return True
    if not habilitado():
        return False
    with _lock:
        _estado.update(_cargar_estado())
    _stop.clear()
    _thread = threading.Thread(target=_bucle, name="scraping", daemon=True)
    _thread.start()
    return True


def detener(timeout: float = 5.0) -> None:
    """Pide la parada del worker y espera a que termine."""
    global _thread
    _stop.set()
    if _thread is not None:
        _thread.join(timeout=timeout)
        _thread = None


def estado() -> dict:
    """Instantánea del estado para `/health` (funciona sin worker en marcha)."""
    with _lock:
        copia = {k: dict(v) for k, v in _estado.items()}
    datasets_info = {}
    for dataset, var in DATASETS.items():
        texto = os.environ.get(var, "").strip()
        sched = parse_schedule(texto)
        est = copia.get(dataset, {})
        proximo = None
        if sched is not None:
            dias, hora = sched
            ultimo_iso = est.get("ultimo_run")
            ultimo = datetime.fromisoformat(ultimo_iso) if ultimo_iso else None
            proximo = proxima_ejecucion(ultimo, dias, hora).isoformat(timespec="seconds")
        datasets_info[dataset] = {
            "schedule": texto or None,
            "ultimo_run": est.get("ultimo_run"),
            "ultimo_resultado": est.get("resultado"),
            "proximo": proximo,
        }
    worker_vivo = _thread is not None and _thread.is_alive()
    return {
        "scraping": "activado" if habilitado() else "desactivado",
        "worker": "en_marcha" if worker_vivo else "parado",
        "en_curso": _en_curso,
        "datasets": datasets_info,
    }


if __name__ == "__main__":
    # Permite probar el worker a mano:  python scraping.py
    load_dotenv(RAIZ / ".env")
    print(f"scraping habilitado: {habilitado()}")
    for dataset, var in DATASETS.items():
        print(f"  {dataset:16} {var}={os.environ.get(var, '')!r}")
    print(json.dumps(estado(), indent=2, ensure_ascii=False))
