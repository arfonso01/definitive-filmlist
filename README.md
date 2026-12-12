# definitive-filmlist

Rankings de [FilmAffinity](https://www.filmaffinity.com) enriquecidos con datos de [TMDb](https://www.themoviedb.org). Cuatro datasets: el código (scripts, `README.md` y `pipeline.py` reproducible) vive en cada carpeta `<dataset>/`, y los datos (JSON/CSV) en `data/<dataset>/`.

## Montar el entorno

Solo hace falta la primera vez. Requiere Python 3.

```bash
python3 -m venv .venv            # entorno virtual único, en la raíz
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env             # y edita .env con tu token de TMDb
```

El `.env` (con el token) **no se versiona**: está en el `.gitignore`. Tu token de lectura se consigue en [TMDb → Ajustes → API](https://www.themoviedb.org/settings/api).

## Datasets

| Carpeta | Contenido |
|---|---|
| `top1000/` | Top 1000 películas (histórico) |
| `top1000_series/` | Top 1000 series |
| `top100_current/` | Top 100 películas del período actual |
| `best_por_anio/` | Mejor película de cada año (crítica, premios y taquilla) |

Los datos de cada dataset están en `data/<dataset>/`: los finales (los que sirve el backend) se versionan; los intermedios, la caché y `.scrape_state.json` se ignoran.

## Actualizar un dataset

Desde la **raíz del repo**, con el entorno montado:

```bash
.venv/bin/python <carpeta>/pipeline.py
```

Cada `pipeline.py` hace en orden: descargar de FilmAffinity → enriquecer con TMDb → completar ids. Es reanudable y se detiene con elegancia si FilmAffinity pide un captcha (no se pierde nada).

## Backend RSS

En la raíz del repo, `app.py` (FastAPI) sirve los cuatro datasets como feeds RSS y `scraping.py` (worker en 2.º plano) los actualiza solos lanzando el `pipeline.py` de cada dataset. Todo se configura por variables de entorno (ver `.env.example`).

### Ejecutar en local

```bash
.venv/bin/python -m uvicorn app:app --host 0.0.0.0 --port 8738
```

### Feeds

| Feed | Dataset |
|---|---|
| `/feed/top-1000` | Top 1000 películas |
| `/feed/top-1000-series` | Top 1000 series |
| `/feed/top-current` | Top 100 del período actual |
| `/feed/since-2010/box-office` | Mejor película de cada año · taquilla |
| `/feed/since-2010/award-winners` | Mejor película de cada año · premios |
| `/feed/since-2010/critics-picks` | Mejor película de cada año · crítica |

Además `/` (índice) y `/health` (estado del worker). Un feed desconocido devuelve 404.

### Scraping automático

Cada dataset tiene su propio horario `"<dias>@<HH:MM>"`; si se pierde un run, se repone al arrancar (catch-up). Si falta, está vacío o es inválido, ese dataset **no** se scrapea.

```bash
SCRAPE_ENABLED=true
SCRAPE_TOP1000=7@03:00        # cada 7 días a las 03:00
SCRAPE_TOP_CURRENT=1@05:00    # diario a las 05:00
```

El estado (último run, resultado, próxima ejecución) se consulta en `/health`.

### Docker

La imagen **no hornea los datasets ni el token**: en el primer arranque los datasets se copian a `./data` (junto al Dockerfile, montada en `/data`); en los siguientes no se tocan (conserva lo editado). Editar un JSON de `./data` se refleja en el feed en la siguiente petición (caché por mtime, sin reiniciar). La configuración va por variables de entorno del `.env` de la raíz (plantilla `.env.example`): `TMDB_READ_TOKEN` (token de TMDb), `PORT` (puerto, defecto `8738`) y `SCRAPE_ENABLED` + los horarios `SCRAPE_*` (ver *Scraping automático*). **Dentro del contenedor no hay `.env`.**

**Tres vías, las tres leen el `.env`:**

```bash
./run-docker.sh        # Docker: build + run
docker compose up -d   # compose (-d = 2.º plano; docker compose down para pararlo)
./run-podman.sh        # Podman: build + run
```

Los lanzadores montan `./data:/data`, inyectan el `.env` (`--env-file`) y fijan el usuario dueño con `--user "$(id -u):$(id -g)"` (imprescindible: si no, los datasets se siembran como root y no puedes editarlos). Compose no puede calcular tu uid:gid, así que usa `1000:1000` por defecto; si tu usuario no lo es, `UID=$(id -u) GID=$(id -g) docker compose up -d`. El token de TMDb se inyecta por entorno y nunca se hornea; el puerto se ajusta con `PORT`.

### Tests

```bash
.venv/bin/python -m pytest -q
```
