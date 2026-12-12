# definitive-filmlist

Rankings de [FilmAffinity](https://www.filmaffinity.com) enriquecidos con datos de [TMDb](https://www.themoviedb.org). Cuatro datasets, cada uno en su carpeta con su `README.md` y su `pipeline.py` reproducible.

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

## Actualizar un dataset

Desde la **raíz del repo**, con el entorno montado:

```bash
.venv/bin/python <carpeta>/pipeline.py
```

Cada `pipeline.py` hace en orden: descargar de FilmAffinity → enriquecer con TMDb → completar ids. Es reanudable y se detiene con elegancia si FilmAffinity pide un captcha (no se pierde nada).