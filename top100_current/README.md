# top100_current — top 100 del período actual de FilmAffinity (solo cine)

Dataset de **las 100 mejores películas del período en curso** según FilmAffinity,
tomadas de la lista **topgen** (`https://www.filmaffinity.com/es/topgen.php`),
filtradas a **solo cine** (`movietype=movie|ex-tv`, excluye series y conciertos)
y ordenadas por **nota media** (`orderby=avg`, mínimo 100 votos). Enriquecidas con
`tmdb_id` e `imdb_id` vía la API de TMDb, igual que `top1000/`.

A diferencia de `top1000/` (ranking anual cerrado de las 1000), esta lista es el
**período vivo actual**: la ventana de años se calcula sola (ver abajo) y las
películas entran y salen a medida que cambia el período.

## Estado

Dataset completo (12-12): `ranking_completo.json`/`.csv` con **100 películas**,
posiciones 1–100 consecutivas, todas de **2026**, `fa_id` únicos. **99 con
`tmdb_id`** (82 coincidencia exacta, 17 aproximada, 1 `sin_resultado`) y **98 con
`imdb_id`**. Una película con aviso de posible remake (pos 32, ver Limitaciones).
`tmdb_revisar.csv` con 1 fila (la `sin_resultado`). Los tres ficheros se escriben en `data/top100_current/`.

## Pipeline: el mandamiento único

```bash
.venv/bin/python top100_current/pipeline.py    # desde la raíz del repo
```

Ejecuta las fases en orden, con el venv único de la raíz del repo:

1. `descargar_todo.py --forzar` — recarga completa del top (1 GET + 3 POST de 30
   en 30, 6 s de pausa; se descargan 120 y se recorta a 100). La fusión por `fa_id`
   es **no destructiva**: el enriquecimiento se conserva película a película; las
   que salen del top se retiran (se avisa); las que entran llegan como `pendiente`.
   `--forzar` se salta la confirmación interactiva porque la fusión está probada y
   el pipeline debe poder ejecutarse desatendido.
2. `tmdb_enriquecer.py` — enriquece en TMDb las pendientes (~1 req/s).
   `sin_resultado` es **veredicto**: no se re-busca en cada ejecución (para
   re-buscarlas a propósito está `--repasar`, manual; el pipeline nunca lo pasa).
   El estado `"error"` (fallo de red) sí se reintenta.
3. `tmdb_imdb.py` — rellena `imdb_id` vía `/movie/{id}/external_ids`.

Interrumpible en cualquier momento: cada fase guarda su progreso y se relanza.
Bloqueo de Cloudflare (código 2): prueba más tarde; no se ha perdido nada. El
ranking es una fuente viva: posiciones, notas y votos cambian entre ejecuciones,
y eso es esperable — el diff del dataset entre dos ejecuciones **es** la
actualización. Lo que nunca cambia son las asignaciones TMDb ya obtenidas
(fusión por `fa_id`). Verificado: dos ejecuciones seguidas conservan los 100
`fa_id`, los `tmdb_id`/`imdb_id` y las posiciones sin un solo cambio.

## Ventana de años (nunca hardcodeada)

El período lo fija `descargar_todo.rango_anios()`, una función pura y testeable:

- **enero–mayo** → `(año−1, año)`: aún se valora lo último del año anterior.
- **junio–diciembre** → `(año, año)`: solo el año en curso.

Esos dos años van a la URL (`fromyear`/`toyear`) **y** al `paramGrid` de los
POST. En el cambio de ventana (junio) las películas del año anterior que salen de
topgen se retiran solas con aviso; no hay columna `anio_ranking` que mantener.

## Cómo se rasca topgen (verificado en vivo)

- **1 GET** a la URL del período para establecer cookies (`FSID`/`FCD`) y traer la
  página 1 (`#top-movies`, posiciones 1–30).
- **POST** a la misma URL con `{from, paramGrid, orderby, showHeader}` para las
  páginas siguientes — exactamente lo que hace el botón «Ver más resultados» del
  navegador. Las posiciones de topgen son **absolutas** (la página `from=30` trae
  31–60), así que la validación compara contra el rango esperado a partir de
  `from`, no contra 1..N.
- El `paramGrid` (el filtro de la página) se **construye** de forma determinista
  desde los mismos parámetros de la URL; la página lo incrusta con un nombre de
  clave variable, así que no se extrae del HTML. Se replica byte a byte lo que
  envía el navegador (JSON compacto, mismo orden de claves).
- El HTML de topgen **comparte estructura** con `ranking.php`
  (`#top-movies > li > .fa-card .movie-card`), así que se reutiliza
  `extraer.parsear()`. Dos PARTICULARIDADES de topgen:
  - la posición se lee del número visible **`.fa-list-position`**, no del índice
    del `enumerate`: entre las películas hay `li` publicitarios/vacíos **sin
    tarjeta** que el enumerate contaría y descuadrarían la posición;
  - los `li` sin `.fa-card .movie-card` se **omitan**.
- Evidencia del sondeo: `sondeo_topgen.html` (30 películas, posiciones 1–30,
  0 avisos al parsearlo con `extraer.py`).

## Campos del dataset (`ranking_completo.json`)

| Campo | Origen | Notas |
|---|---|---|
| `posicion` | FA | 1–100, consecutivos y únicos |
| `titulo`, `anio`, `pais`, `pais_iso` | FA | título localizado al español; las 100 son del año del período |
| `directores`, `reparto` | FA | listas `[{nombre, name_id}]`; reparto = los 3 primeros |
| `nota_media`, `num_votos` | FA | desde `div.fa-avg-rat-box .avg` / `.count` del `li` |
| `enlace`, `fa_id` | FA | `fa_id` = `data-movie-id` (coincide con la URL) |
| `poster_url` | FA | primer URL de `data-srcset` (lazy-load); no se descargan imágenes |
| `tmdb_id` | TMDb | numérico y único |
| `imdb_id` | TMDb | formato `tt…`, único |
| `tmdb_name`, `tmdb_year` | TMDb | nombre y año de la entrada TMDb asignada |
| `tmdb_estado` | script | `exacto` \| `aproximado` \| `sin_resultado` \| `pendiente` |
| `tmdb_aviso` | script | presente solo si el año TMDb no cuadra (posible remake); **solo en el JSON**, no es una de las 17 columnas del CSV |

CSV: mismas 17 columnas (`comunes.COLUMNAS`), escritas **siempre por el mismo
código** (`comunes.escribir_salida`; directores/reparto unidos con `; `).

## Validación (estado actual, todas OK)

- 100 películas, posiciones 1–100 consecutivas, `fa_id` únicos.
- Todas del año del período (2026 en la ejecución actual).
- `tmdb_id`: 99, numéricos y únicos. `imdb_id`: 98, todos `tt\d{7,8}` y únicos.
- CSV sincronizado con JSON.

Para revalidar tras cualquier cambio:

```bash
.venv/bin/python - <<'EOF'
import json, re
d = json.load(open('data/top100_current/ranking_completo.json'))
assert len(d) == 100, len(d)
assert [p["posicion"] for p in d] == list(range(1, 101))
assert len({p["fa_id"] for p in d}) == 100
tmdb = [p["tmdb_id"] for p in d if p["tmdb_id"]]
assert len(tmdb) == len(set(tmdb))
imdb = [p["imdb_id"] for p in d if p["imdb_id"]]
assert all(re.fullmatch(r"tt\d{7,8}", i) for i in imdb) and len(imdb) == len(set(imdb))
print(f"OK: {len(d)} películas, {len(tmdb)} tmdb, {len(imdb)} imdb, ids únicos")
EOF
```

## Credenciales y cortesía

- **FilmAffinity**: sin API. 6 s entre peticiones; 4 peticiones por recarga
  completa (GET + 3 POST). No se descargan imágenes. El sitio está detrás de
  Cloudflare y **no tiene robots.txt**: ante un challenge o 403, parar y no
  insistir (el script sale con código 2 sin perder lo guardado).
- **TMDb**: 1 req/s en ambos scripts; backoff exponencial ante 429. El token es
  de **lectura** (JWT) — no es una API key — y nunca se escribe en el chat ni en
  el repositorio.
- `.env` es el **único de la raíz del repo** (mismo `TMDB_READ_TOKEN`);
  está en el `.gitignore`, así que en un clon nuevo hay que recrearlo en la raíz
  con `TMDB_READ_TOKEN=eyJ…`.

## Limitaciones conocidas

1. **La cascada de búsqueda** (heredada de `top1000/`): la búsqueda TMDb para en
   el primer paso que devuelve resultados y la elección final es solo por año
   (±1), sin comparar títulos. Si TMDb fecha una película distinto del ranking, la
   fila puede asignarse a otra. Caso en el dataset actual: pos 32 *Mujer
   desconocida* (2026) → entrada TMDb de 2004, delatada por `tmdb_aviso`
   («año TMDB 2004 vs ranking 2026 (¿remake?)»). Decisión acordada en `top1000/`:
   no se cambia la cascada; los casos así se delatan y se revisan a mano.
2. **`sin_resultado` es veredicto**: la pos 88 *Buscando a Emily* (2026) no
   aparece en TMDb; queda en `tmdb_revisar.csv` para revisión manual (con
   `--repasar` se re-buscaría a propósito).
3. **Top 100 por diseño**: la URL devuelve ~430 resultados; se descargan hasta 120
   (4 páginas) y se recorta a 100. Si se quisiera más, subir `LIMITE` en
   `descargar_todo.py` (las páginas se piden solas hasta cubrirlo).
4. **`--ritmo N` disponible** (compartido con `top1000/` y el resto de datasets):
   req/s para backfills puntuales; por defecto 1 req/s, con tope seguro de 12
   (`RITMO_TOPE`) que avisa y recorta en vez de fallar.

## Diferencias con `top1000/`

| | top1000 | top100_current |
|---|---|---|
| fuente | `ranking.php` (`ranking_fa_movies`) | `topgen.php` (período vivo) |
| filtro | ranking anual cerrado | `movie\|ex-tv`, nota media, mínimo 100 votos |
| tamaño | 1000 | 100 (`LIMITE`) |
| ventana de años | la del ranking | `rango_anios()`: ene–may → año−1..año; jun–dic → año |
| paginación | 33 POST (`rankingId`, `count`) | 3 POST (`from`, `paramGrid` construido) |
| posición | índice del listado | `.fa-list-position` (li publicitarios sin tarjeta) |
| búsqueda TMDb | `/search/movie` | igual (películas) |
| segunda pasada | `imdb_id` (`/movie/{id}`) | igual (películas) |