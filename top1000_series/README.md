# top1000_series — ranking de series de FilmAffinity

Pipeline equivalente al de `top1000/` (películas), adaptado a
`https://www.filmaffinity.com/es/ranking.php?rn=ranking_fa_series`.
Decisión acordada: **`tvdb_id` en vez de `imdb_id`**.

## Estado

Scripts escritos y verificados offline/sondeo (09-12). Pendiente: descarga
completa (la lanza el usuario). Ver `PLAN_series.md`.

## Pipeline

```bash
cd top1000_series
.venv/bin/python descargar_todo.py      # 34 peticiones a FA, ~4 min (interrumpible)
.venv/bin/python tmdb_enriquecer.py     # /search/tv, ~1 req/s, reanudable
.venv/bin/python tmdb_tvdb.py           # tvdb_id vía /tv/{id}/external, reanudable
```

- `.env` es un **enlace simbólico** a `top1000/.env` (mismo `TMDB_READ_TOKEN`).
- Salidas: `ranking_series.json` y `ranking_series.csv` (17 columnas;
  `tvdb_id` en vez de `imdb_id`), escritas siempre por `comunes.escribir_salida`.
- Igual que en películas: fusión por `fa_id` (la recarga conserva el
  enriquecimiento TMDb), pausas de cortesía (6 s en FA, 1 s en TMDb), parada
  limpia ante challenge, reanudable.

## Sondeo (09-12)

- Estructura HTML **idéntica** a películas: `#top-movies > li`, mismas tarjetas,
  nota/votos en `div.fa-avg-rat-box .avg/.count`, año = año de inicio (4 dígitos),
  "directores" = creadores/showrunners. Evidencia: `sondeo_series.html`,
  `sondeo_series_post.html`, `sondeo_peticiones_series.json`.
- Anuncia 1000 series (con +500 votos) → 34 peticiones de descarga.
- TMDb: `/search/tv` con `first_air_date_year`; criterio de año ±1 validado en
  pruebas con Breaking Bad (id 1396) y Los Simpson (id 456).

## Diferencias con `top1000/`

| | películas | series |
|---|---|---|
| `rankingId` | `ranking_fa_movies` | `ranking_fa_series` |
| búsqueda TMDb | `/search/movie` + `release_date` | `/search/tv` + `first_air_date` |
| segunda pasada | `imdb_id` (`/movie/{id}`) | `tvdb_id` (`/tv/{id}/external`) |
| salidas | `ranking_completo.*` | `ranking_series.*` |