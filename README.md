# definitive-filmlist

Rankings de [FilmAffinity](https://www.filmaffinity.com) enriquecidos con datos de [TMDb](https://www.themoviedb.org), servidos como **feeds RSS**. El repo tiene dos piezas:

1. **Cuatro datasets reproducibles** — los scripts de scrapeo y enriquecimiento viven en cada carpeta `<dataset>/`, y sus datos (JSON/CSV) en `data/<dataset>/`.
2. **Un backend FastAPI** (`app.py` + `scraping.py`) que los sirve y los actualiza solo.

## Los datasets

| Carpeta | Contenido |
|---|---|
| `top1000/` | Top 1000 películas (histórico) |
| `top1000_series/` | Top 1000 series |
| `top100_current/` | Top 100 películas del período actual |
| `best_por_anio/` | Mejor película de cada año (crítica, premios y taquilla) |

El **código** (scripts, `README.md` y `pipeline.py` reproducible) vive en cada carpeta `<dataset>/`; los **datos** en `data/<dataset>/`. De los datos, los finales (los que sirve el backend) se versionan; los intermedios, la caché y `.scrape_state.json` se ignoran. Cada carpeta trae su propio `README.md` con el detalle de su pipeline.

## Desplegar

El backend se arranca de dos maneras; las dos leen su configuración del `.env` de la raíz (plantilla `.env.example`, ver *Configuración*).

### Con Docker

La vía más sencilla: no necesitas Python ni entorno virtual. **Tres vías, las tres leen el `.env`:**

```bash
./run-docker.sh        # Docker: build + run
docker compose up -d   # compose (-d = 2.º plano; docker compose down para pararlo)
./run-podman.sh        # Podman: build + run
```

La imagen **no hornea los datasets ni el token**: en el primer arranque los datasets se copian a `./data` (junto al Dockerfile, montada en `/data`); en los siguientes no se tocan (conserva lo editado). Editar un JSON de `./data` se refleja en el feed en la siguiente petición (caché por mtime, sin reiniciar). **Dentro del contenedor no hay `.env`**: la configuración va por variables de entorno.

Los lanzadores montan `./data:/data`, inyectan el `.env` (`--env-file`) y fijan el usuario dueño con `--user "$(id -u):$(id -g)"` (imprescindible: si no, los datasets se siembran como root y no puedes editarlos). Compose no puede calcular tu uid:gid, así que usa `1000:1000` por defecto; si tu usuario no lo es, `UID=$(id -u) GID=$(id -g) docker compose up -d`. El token de TMDb se inyecta por entorno y nunca se hornea; el puerto se ajusta con `PORT`.

### En local

Solo hace falta la primera vez. Requiere Python 3.

```bash
python3 -m venv .venv            # entorno virtual único, en la raíz
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env             # y edita .env con tu token de TMDb
```

Y arrancas el servidor con:

```bash
.venv/bin/python -m uvicorn app:app --host 0.0.0.0 --port 8738
```

## Usar los feeds

### Feeds RSS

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

Con `SCRAPE_ENABLED=true`, `scraping.py` (worker en 2.º plano) lanza el `pipeline.py` de cada dataset según su horario. Cada dataset tiene su propio horario `"<dias>@<HH:MM>"`; si se pierde un run, se repone al arrancar (catch-up). Si falta, está vacío o es inválido, ese dataset **no** se scrapea.

```bash
SCRAPE_ENABLED=true
SCRAPE_TOP1000=7@03:00        # cada 7 días a las 03:00
SCRAPE_TOP_CURRENT=1@05:00    # diario a las 05:00
```

El estado (último run, resultado, próxima ejecución) se consulta en `/health`.

## Actualizar los datasets a mano

Desde la **raíz del repo**, con el entorno montado:

```bash
.venv/bin/python <carpeta>/pipeline.py
```

Cada `pipeline.py` hace en orden: descargar de FilmAffinity → enriquecer con TMDb → completar ids. Es reanudable y se detiene con elegancia si FilmAffinity pide un captcha (no se pierde nada).

## Configuración

Todo se configura con variables de entorno en el `.env` de la raíz (plantilla `.env.example`). El `.env` **no se versiona** (está en `.gitignore`). Tu token de lectura se consigue en [TMDb → Ajustes → API](https://www.themoviedb.org/settings/api).

| Variable | Defecto | Qué hace |
|---|---|---|
| `TMDB_READ_TOKEN` | — | Token de lectura de TMDb (JWT) para enriquecer los datasets. |
| `PORT` | `8738` | Puerto en el que escucha uvicorn. |
| `FEED_CACHE_TTL_MINUTES` | `20` | Minutos que se reutiliza un feed ya construido antes de reconstruirlo. |
| `SCRAPE_ENABLED` | desactivado¹ | Habilita el scrapeo automático en 2.º plano. |
| `SCRAPE_TOP1000` | — | Horario (`"<dias>@<HH:MM>"`) del top 1000 películas. |
| `SCRAPE_TOP1000_SERIES` | — | Horario del top 1000 series. |
| `SCRAPE_TOP_CURRENT` | — | Horario del top 100 del período actual. |
| `SCRAPE_BEST_POR_ANIO` | — | Horario de *best_por_anio*. |
| `SCRAPE_TIMEOUT_MINUTES` | `180` | Minutos máximos que se da a un pipeline antes de marcarlo como timeout. |

¹ La plantilla `.env.example` trae `SCRAPE_ENABLED=true` para que los datasets se mantengan frescos; el código, sin esa variable, lo deja desactivado.

## Desarrollo

```bash
.venv/bin/python -m pytest -q
```

## Acceso puntual sin exponer el feed

Si el backend corre en un servidor y lo dejas escuchando solo en su `localhost` (lo habitual: `-p 127.0.0.1:8738:8738`), no hace falta exponerlo 24/7 para consultarlo. Abre un túnel SSH desde tu equipo:

```bash
ssh -N -L 8738:127.0.0.1:8738 usuario@servidor
```

Mientras el túnel sigue abierto, el backend responde en `http://localhost:8738` desde tu equipo: ábrelo en el navegador o conéctalo a tu lector de feeds (por ejemplo, `http://localhost:8738/feed/top-1000`).

Para cerrarlo, `Ctrl+C` (si lo lanzaste en primer plano) o:

```bash
pkill -f "8738:127.0.0.1:8738"
```
