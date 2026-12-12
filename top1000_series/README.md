# top1000_series — ranking de series de FilmAffinity

Pipeline equivalente al de `top1000/` (películas), adaptado a
`https://www.filmaffinity.com/es/ranking.php?rn=ranking_fa_series`.
Decisión acordada: **`tvdb_id` en vez de `imdb_id`**.

## Estado

Dataset completo (11-12): `ranking_series.json` con 1000 filas (976 activas +
24 temporadas duplicadas marcadas `descartada`); `ranking_series.csv` con 976
filas (las descartadas se excluyen: es el dataset público); 908 con `tmdb_id`,
896 con `tvdb_id`, 68 `sin_resultado`.

## Pipeline: el mandamiento único

```bash
.venv/bin/python top1000_series/pipeline.py    # desde la raíz del repo
```

Ejecuta las tres fases en orden, con el venv único de la raíz del repo:

1. `descargar_todo.py --forzar` — recarga completa del ranking (GET + 33 POST
   de 30 en 30, 6 s de pausa; ~4 min). La fusión por `fa_id` es no destructiva:
   el enriquecimiento se conserva serie a serie; las que salen del top 1000 se
   retiran (se avisa); las que entran llegan como `pendiente`. `--forzar` se
   salta la confirmación interactiva porque la fusión está probada y el
   pipeline debe poder ejecutarse desatendido.
2. `tmdb_enriquecer.py` — enriquece en TMDb las pendientes (~1 req/s).
   `sin_resultado` es **veredicto**: no se re-busca en cada ejecución (para
   re-buscarlas a propósito está `--repasar`; y `--rederivadas` re-deriva los
   descartes desde cero — ambas manuales, el pipeline nunca las pasa). El
   estado `"error"` (fallo de red) sí se reintenta.
3. `tmdb_tvdb.py` — rellena `tvdb_id` vía `/tv/{id}/external_ids`.

Interrumpible en cualquier momento: cada fase guarda su progreso y se relanza.
Bloqueo de Cloudflare (código 2): prueba más tarde; no se ha perdido nada. El
ranking es una fuente viva: posiciones, notas y votos cambian entre ejecuciones,
y eso es esperable — el diff del dataset entre dos ejecuciones **es** la
actualización.

### `descartada`: temporadas duplicadas

FilmAffinity lista temporadas como entradas independientes (*Fargo II*,
*Stranger Things 4*…), pero TMDb trata cada serie como una sola entrada.
Cuando una fila no tiene entrada independiente en TMDb y su título base es la
de otra serie ya enriquecida del ranking (verificado petición a petición contra
TMDb; ver `CATEGORIAS_113.md`), se marca `descartada: true`.

- `ranking_series.json` conserva **todas** las filas (es el estado de trabajo
  del pipeline; la marca evita re-procesarlas).
- `ranking_series.csv` excluye las marcadas: es el dataset público.
- La marca persiste en el JSON y no se re-procesa; solo se re-deriva cuando una
  fila entra sin marca (p. ej. una recarga completa la trae de nuevo). Las
  decisiones quedan registradas en `temporadas_descartadas.csv`.
- Solo son candidatas al descarte las filas cuyo título lleva un marcador de
  temporada al final; un título igual al de la serie madre sin sufijo es una
  entrada independiente y nunca se descarta («Barrio Sésamo» (1979) vs
  «Sesame Street» (1969)). Para re-derivar los descartes con las reglas
  vigentes: `tmdb_enriquecer.py --rederivadas` (manual).

### Limitación conocida: la cascada para en «hay resultados»

La búsqueda de TMDb (título + año del ranking + idioma) para en el primer paso
que devuelve resultados, y la elección final es solo por año (±1), sin comparar
títulos. Si TMDb fecha una serie distinto del ranking y su título trae un token
genérico que arrastra ajenas de ese año, la fila puede asignarse a otra serie.
Caso único conocido: pos 428 *ZeroZeroZero* → tmdb 103377 (*Zoids Wild Zero*,
2019) en vez de 92137 (2020); se delata por `tmdb_name` y `tmdb_estado =
'aproximado'`. Decisión acordada (11-12): no se cambia la cascada — es un caso
muy aislado (1 en 908); el rescate por título exacto (±2) solo se activa sin
filtro de año.

- `.env` es el **único de la raíz del repo** (mismo `TMDB_READ_TOKEN`).
- Salidas en `data/top1000_series/`: `ranking_series.json` y `ranking_series.csv` (17 columnas;
  `tvdb_id` en vez de `imdb_id`), escritas siempre por `comunes.escribir_salida`.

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
| segunda pasada | `imdb_id` (`/movie/{id}`) | `tvdb_id` (`/tv/{id}/external_ids`) |
| salidas | `ranking_completo.*` | `ranking_series.*` |