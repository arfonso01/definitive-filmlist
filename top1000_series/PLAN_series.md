# Plan: pipeline para el ranking de SERIES de FilmAffinity

Fuente: `https://www.filmaffinity.com/es/ranking.php?rn=ranking_fa_series`

Estado: **pendiente de aprobación**

## Idea

Replicar exactamente lo hecho para películas (`top1000/`) con las series, en una
carpeta hermana `top1000_series/`:

```
top1000_series/
├── PLAN_series.md        (este fichero, movido aquí al aprobar)
├── extraer_series.py     (parser adaptado, mismo patrón validado)
├── descargar_todo.py     (paginación POST + fusión por fa_id)
├── tmdb_enriquecer.py     (búsqueda /search/tv, criterio título+año ±1)
├── tmdb_imdb.py           (external_ids de /tv/{id})
└── ranking_series.json / .csv  (salidas, mismo esquema)
```

- **No se toca `top1000/`**: los scripts de películas siguen funcionando igual.
- Se **copian y adaptan** los scripts (no se refactoriza a librería compartida:
  más simple, menos riesgo, y los dos pipelines evolucionan por separado).
- El `.env` de la raíz (token TMDb) se reutiliza tal cual: ya lo buscan por
  ubicación, no por carpeta.

## Diferencias películas → series a confirmar en el sondeo

| Aspecto | Películas (validado) | Series (¿?) |
|---|---|---|
| Contenedor HTML | `ul#top-movies` | ¿mismo id o distinto? |
| `rankingId` del POST | `ranking_fa_movies` | ¿`ranking_fa_series`? |
| Nº de páginas | 34 (1000 ÷ 30) | ¿son también 1000? |
| Año | un año de estreno | ¿año de inicio, rango, temporada? |
| Director | `.mc-director` | ¿existe? (las series suelen tener creador, no director) |
| Nota/votos | `fa-avg-rat-box .avg/.count` | ¿están en la lista? |
| Clave de fusión | `fa_id` (`data-movie-id`) | ¿`data-movie-id` o id de serie distinto? |
| Búsqueda TMDb | `/search/movie` + `/movie/{id}` | `/search/tv` + `/tv/{id}` |
| Año TMDb | `release_date` | `first_air_date` (±1 igual) |
| imdb_id | `/movie/{id}` campo `imdb_id` | `/tv/{id}` campo `external_ids` o `imdb_id` |

---

## Tarea 1 — Sondeo (1–3 peticiones reales, requiere OK)

1. GET de la página del ranking de series: ¿estructura idéntica a películas?
   ¿`#top-movies`? ¿cuántas entradas anuncia?
2. 1 POST paginado (30) con el `rankingId` de series: confirmar parámetros,
   presencia de nota/votos, director/creador, formato del año y de la clave
   `fa_id` (o equivalente).
3. Si la estructura es la misma que películas, el parser se copia casi entero;
   si cambia algo (selectores, año, fusion), se ajusta antes de escribir nada más.
- Parada limpia si hay challenge de Cloudflare.

## Tarea 2 — Descarga completa

- `top1000_series/extraer_series.py` + `top1000_series/descargar_todo.py`: adaptaciones mínimas
  del patrón validado (pausas 6 s, reanudable, interrupción limpia, fusión por
  `fa_id` conservando campos TMDb, salida JSON+CSV con `comunes` propio de la
  carpeta).
- Salida: `ranking_series_completo.json/csv` (~4 min si son 1000).

## Tarea 3 — Enriquecimiento TMDb

- `top1000_series/tmdb_enriquecer.py`: búsqueda en `/search/tv`; mismo criterio validado
  de películas: primer resultado cuyo `first_air_date` cuadre con el año de FA
  (±1 por estrenos por país); si ninguno cuadra → asigna el primero **con**
  `tmdb_aviso`; sin resultados → `tmdb_estado: sin_resultado` + `tmdb_revisar.csv`.
  Título localizado al español; si falla, se reportan excepciones (mismo flujo
  manual de hoy, o `excepciones_conocidas.json` si se decide implementarlo).
- `top1000_series/tmdb_imdb.py`: `imdb_id` desde `/tv/{id}` (campo `external_ids` o
  equivalente; se confirma en pruebas con 2–3 ids reales).
- Cadencia 1 req/s, reanudables, backoff ante 429. (~20 + ~17 min si son 1000.)

## Tarea 4 — Validación

- Posiciones consecutivas, `fa_id` únicos y numéricos, `tmdb_id` únicos,
  `imdb_id` formato `tt…` y únicos; CSV/JSON sincronizados.
- Excepciones de emparejamiento → lista para revisión manual (como hoy).

## Tarea 5 — Documentación y commit

- `top1000_series/README.md` (espejo del de `top1000/`), criterios de este plan marcados,
  commit.

---

## Orden y tiempos (si son 1000 series)

1. Sondeo (T1) — 1–3 peticiones, ~1 min — **requiere tu OK**
2. Descarga (T2) — 34 peticiones, ~4 min — requiere tu OK
3. `tmdb_enriquecer` (T3) — ~20 min
4. `tmdb_imdb` (T3) — ~17 min
5. Validación + docs + commit (T4–T5)

**Total: ~45 min**, igual que películas.

## Criterios de aceptación

- [ ] Sondeo confirma estructura y parámetros del ranking de series.
- [ ] `ranking_series_completo.json/csv` con las ~1000 series y todos los campos
      FA (incluidos nota_media/num_votos si están en la lista).
- [ ] `tmdb_id` e `imdb_id` en el máximo posible, excepciones reportadas (no forzadas).
- [ ] Pipeline reejecutable y no destructivo (fusión por fa_id).
- [ ] `top1000/` intacto.
- [ ] README y commit.

## Preguntas abiertas para ti

*(Resueltas: carpeta `top1000_series/`; mismo criterio año ±1; sondeo autorizado;
`tvdb_id` en vez de `imdb_id`.)*