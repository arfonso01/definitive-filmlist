# best_por_anio — las tres listas globales de FilmAffinity (2010 hasta el año pasado)

Fusión de las páginas anuales «best» de FilmAffinity
(`https://www.filmaffinity.com/es/best_YYYY.php`, **desde 2010 hasta el año
anterior al actual**, detectado en cada ejecución) en tres listas globales de
películas. Cada película aparece **una sola vez por lista**,
ordenada por **número de apariciones** en las páginas de su categoría
(desempate: título alfabético normalizado).

| Lista | Origen en cada página | Cuenta como aparición |
|---|---|---|
| `listas_premios` | «Las películas más premiadas» | cada fila-premio (una película puede ganar varios premios y aparecer varias veces) |
| `listas_critica` | «Las mejores películas del año según famosos críticos mundiales» (tablas individuales por crítico) | cada vez que la incluye el top-10 de un crítico |
| `listas_taquilla` | «Las películas con mayor recaudación de AAAA» | cada año en que figura |

Se ignoran las secciones de **series de TV** y las de **nota media de usuarios**
(la clasificación es por palabras clave del `<h2>`, así que algún día bastaría
ajustar `clasificar_seccion()` para incluirlas).

## Particularidades del HTML de FilmAffinity

- Hay filas rotas: celdas después de un `</tr>`, y filas con **varias películas
  en una misma celda** separadas por `<br>` (p. ej. dos películas ganadoras del
  mismo premio). Por eso el parser no empareja `<tr>…</tr>`: toma la ventana
  entre el `</tr>` anterior y el siguiente y cuenta **cada aparición de un
  enlace `movie-link`** como una aparición con el contexto de su fila.
- La sección de críticos no es una lista: son 7-9 tablas individuales por crítico
  (con nombre, medio y enlace al artículo), algunas «por orden de preferencia»
  y otras «por orden alfabético». Las páginas no llevan el año de cada
  película: el año de referencia para TMDb es el de su **primera aparición** en
  la lista (el margen ±1 del emparejamiento cubre los casos plurianuales).
- Las páginas no llevan nota ni número de votos.

## Pipeline

**Punto de entrada único** — mismo comando siempre, desde la primera vez hasta
la actualización de cada año:

```bash
.venv/bin/python -u best_por_anio/pipeline.py    # desde la raíz del repo
```

Ejecuta las tres fases en orden, se detiene ante el primer error y propaga su
código de salida. Para depurar, las fases también se pueden ejecutar por
separado:

```bash
.venv/bin/python -u best_por_anio/extraer_best.py            # descarga (6 s/página) + parseo + agregado
.venv/bin/python -u best_por_anio/extraer_best.py --solo-parseo   # reparsea sin descargar
.venv/bin/python -u best_por_anio/tmdb_enriquecer.py         # 1 búsqueda por fa_id único, ~1 req/s
.venv/bin/python -u best_por_anio/tmdb_imdb.py               # imdb_id vía /movie/{id}/external_ids
```

- **Años**: `range(2010, año actual)` — nunca se toca la página del año en
curso (está estructuralmente incompleta: festivales sin cerrar). No hay ningún
rango fijo en el código.
- **404 = «todavía no publicada»**: aviso y se continúa con el siguiente año
(sin reintentos inútiles). Otros errores conservan el backoff de 3 reintentos.
- **Validación de integridad**: una página solo se acepta si parsea al menos 1
película en **cada una de las tres categorías**; las incompletas (andamios de
páginas nuevas) **no se cachean** y se reintentan solas en cuanto FilmAffinity
las termine.
- `.env` es el **único de la raíz del repo** (mismo `TMDB_READ_TOKEN`).
- `data/best_por_anio/paginas/best_YYYY.html`: HTML brutos cacheados (gitignorados; re-descargables).
  Una página ya descargada y válida no se vuelve a pedir: reanudar es gratis.
- **Ejecutar siempre es seguro**: el parseo conserva la asignación TMDb previa
  de cada `fa_id`; el enriquecedor solo busca las películas sin asignación
  definitiva (las `sin_resultado` de antes no se repiten); el de IMDb solo
  busca las que tienen `tmdb_id` sin `imdb_id`. Una pasada completa sobre un
  dataset ya al día no cambia ni un byte y tarda segundos.
- Enriquecimiento: cascada año+es-ES → año sin idioma → sin año, con variantes
  de título (con y sin el paréntesis final); emparejamiento por año ±1; si hay
  empate de año, desempate **blando** por país vía `/movie/{id}`
  (`origin_country`, como mucho 3 consultas); sin resultado → `tmdb_revisar.csv`
  (regenerado siempre del dataset final).
  La asignación se resuelve **una vez por `fa_id` único** y se propaga a todas
  las filas (las listas comparten películas).
- Salidas en `data/best_por_anio/`: `best_trabajo.json` (estado de trabajo) y, por categoría,
  `listas_<categoría>.json`/`.csv` (14 columnas fijas, vía `comunes.py`).
- Igual que en `top1000/` y `top1000_series/`: pausa de cortesía (6 s en FA,
  1 s en TMDb con backoff ante 429), parada limpia ante challenge de Cloudflare
  (código de salida 2), guardado frecuente (interrumpible/reanudable), nada se
  edita a mano.

## Estado (ejecución completa del 11-12)

- Parseo verificado contra conteo independiente: **292 premios / 691 crítica /
  287 taquilla** (1270 filas); **1109 `fa_id` únicos**; 0 filas sin país.
- TMDb: **1262/1270 filas con `tmdb_id`** (1101/1109 únicas; 891 exactas,
  371 aproximadas, 6 con aviso de año); las 8 sin resultado (0 candidatos,
  ni con ni sin año) están en `tmdb_revisar.csv`.
- `imdb_id`: **1256/1270 filas** (5 tmdb_id sin enlace a IMDb en TMDb).
- Integridad verificada: `fa_id` único por lista, orden por apariciones
  no creciente, coherencia de campos tmdb entre listas, CSV == JSON.