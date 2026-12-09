# Informe: prueba de scraping del ranking de FilmAffinity

> Informe de la fase de **exploración** (3 peticiones). El pipeline completo y el
> estado final del dataset (1000/1000 enriquecidas) están en [`README.md`](README.md).

Fecha: 2026-06-04 · URL probada: `https://www.filmaffinity.com/es/ranking.php?rn=ranking_fa_movies`
Peticiones totales a filmaffinity.com: **3** (robots.txt, la página del ranking, `/js/rankings.1749627892.js`), con ≥5 s entre ellas.

## a) robots.txt y resultado de la petición

- `https://www.filmaffinity.com/es/robots.txt` → **HTTP 404**, cuerpo: `Page not found`.
  No hay robots.txt, es decir, **no hay reglas explícitas de exclusión** (ni Disallow).
  Como no hay archivo, no hay tampoco autorización explícita; la interpretación habitual es
  "sin restricciones técnicas", aunque conviene respetar el sentido común de No Crawl amable.
- Petición a la página del ranking → **HTTP 200 OK**, 136.150 bytes.
  - `content-type: text/html; charset=utf-8`
  - `content-encoding: gzip`
  - Cookies establecidas: `FSID` y `FCD` (ambas `HttpOnly`, `Secure`, SameSite=Lax, expiran 2029).
  - Servidor: Cloudflare (`cf-ray: …-MAD`). **No hubo challenge ni bloqueo**: con un User-Agent
    normal de Firefox bastó; no hizo falta JavaScript para obtener el HTML, ni Playwright.
- El listado **sí viene ya en el HTML servido** (no se rellena con JS). En la primera carga
  aparecen **30 películas** (de un total anunciado de 1000).

## b) Datos disponibles y selectores

Contenedor: `ul#top-movies.fa-list-group`, con un `<li>` por película (30 en esta carga).
Cada `<li>` lleva un `.position` con el número de ranking y una tarjeta `.fa-card .movie-card`
con atributo `data-movie-id`.

| Dato | Selector CSS / ruta | Ejemplo real |
|---|---|---|
| Posición en el ranking | `#top-movies > li .position` (texto) | `1` |
| Título | `.fa-card .mc-title > a` (texto) | `El padrino` |
| Año | `.fa-card .mc-year` (texto) | `1972` |
| País (nombre en español) | `.fa-card img.nflag` atributo `alt` | `Estados Unidos` |
| País (ISO) | `.fa-card img.nflag` atributo `src` → `/imgs/countries2/US.png` | `US` |
| Dirección | `.fa-card .mc-director .credits a` (texto; 1..n directores, con `name-id` en el href) | `Francis Ford Coppola` |
| Reparto | `.fa-card .mc-cast .credits a` (solo los 3 primeros, texto + `name-id`) | `Marlon Brando`, `Al Pacino`, `James Caan` |
| Nota media | `li .fa-avg-rat-box .avg` (texto, coma decimal; **fuera** de `.movie-card`) | `9,0` |
| Nº de votos | `li .fa-avg-rat-box .count` (texto, punto de miles + icono `<i>`) | `179.203` |
| Enlace a la ficha | `.fa-card .mc-title a` atributo `href` | `https://www.filmaffinity.com/es/film809297.html` |
| Id numérico FilmAffinity | atributo `data-movie-id` de `.movie-card`, o regex `/film(\d+)\.html` sobre el href | `809297` |
| Póster | `img.lazyload` atributo `data-srcset` (1ª URL del listado) | `https://pics.filmaffinity.com/the_godfather-488102675-msmall.jpg` |

Datos estructurados: **no hay JSON-LD ni JSON incrustado** con los datos de las películas.
Los únicos datos estructurados son los atributos `data-movie-id` (id de película, fiable y
coincidente con el de la URL en las 30 tarjetas) y los `name-id` de las personas en los href.

## c) Paginación / carga de más resultados

No hay enlaces de página tipo `?page=2`. Hay un botón *"show more"*:

```html
<div class="btn ... show-more" data-limit="1000" data-page="1" data-page-size="30"
     data-ranking-id="ranking_fa_movies">
```

El JS `/js/rankings.1749627892.js` hace, al pulsarlo, una **petición XHR POST** a
`ranking.php` (vía `pageUrl('ranking.php')`, es decir `/es/ranking.php`) con parámetros de
formulario: `from = page * pageSize` (0, 30, 60…), `count = 30`, `rankingId`, `chv`
(0 = lista, 1 = pósters). La respuesta es HTML que se añade a `#top-movies`; el botón avanza
`data-page` y desaparece al llegar a `data-limit="1000"`. O sea: 33 páginas × 30 = 1000 películas,
todas recuperables por POST sin navegador, reutilizando cookies `FSID`/`FCD`.
**No he ejecutado ninguna de estas peticiones** (límite de 4 peticiones).

## d) Datos que NO están en esta página

- **Nota media** y **número de votos** de cada película (aunque el ranking se basa en ellas).
- Duración, géneros, sinopsis, fecha de estreno, idioma, premios, etc.
- Reparto completo: solo se muestran **3 actores** por película.
- Títulos originales: no aparecen (solo el título localizado en español).
- En la vista de lista no hay imagen en `<img src>` (lazy-load), pero sí la URL real en `data-srcset`.

## e) Problemas y rarezas

- `robots.txt` da 404 en vez de 200 con archivo vacío; el sitio está detrás de Cloudflare
  (esta vez sin challenge, pero podría aparecer uno más adelante; el JS embebido menciona
  `captchaType: CLOUDFARE_INVISIBLE`).
- Los títulos vienen localizados al español ("El padrino", "Doce hombres sin piedad").
- El `alt` de las banderas puede llevar espacios finales (`"El padrino "`… en el alt del poster
  también: `"El padrino "`). Hay que hacer `strip()`.
- El reparto termina en `"..."` (texto suelto fuera de los `<a>`), señal de que hay más actores.
- La clase `movie-card-0` es idéntica en todas las tarjetas (no sirve como índice); la posición
  real está en el `.position` del `<li>`.
- Un mismo director puede aparecer con varios `name-id` según la ficha; aquí no ocurrió en las 30.
- Las notas de FilmAffinity usan formato español con coma decimal (ej. `8,2`); al convertir a
  número hay que sustituir `,` por `.` — aunque en esta página no hay notas que convertir.
- `fa_id` extraído de la URL coincide en el 100% de los casos con `data-movie-id` (validado).

## f) Resumen

**Es viable automatizarlo a pequeña escala**: basta `httpx` (o `requests`) + `beautifulsoup4` +
`lxml`, una primera página GET y luego POSTs a `ranking.php` cada ~5-10 s reutilizando cookies
(33 peticiones para las 1000 películas), sin navegador ni JavaScript; la limitación principal es
que nota y votos no están en el listado y habría que pedirlos ficha por ficha.