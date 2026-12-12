# Definitive Film List — scraping del ranking de FilmAffinity + enriquecimiento TMDb

Dataset completo: **las 1000 películas del ranking de FilmAffinity**
(`https://www.filmaffinity.com/es/ranking.php?rn=ranking_fa_movies`) con metadatos
propios y enriquecidas con `tmdb_id` e `imdb_id` vía la API de TMDb.

Estado actual (dic. 2026): **1000/1000 con `tmdb_id` e `imdb_id`** (948 coincidencia
exacta, 52 aproximada, 5 con aviso de posible remake/diferencia de año).
El informe de la fase de exploración está en [`informe.md`](../data/top1000/informe.md).

---

## Estructura

El **código** vive en `top1000/` y los **datos** que produce, en `data/top1000/`.

### Código (`top1000/`)

| Fichero | Qué es |
|---|---|
| `pipeline.py` | **El mandamiento único**: `.venv/bin/python top1000/pipeline.py` (desde la raíz del repo) ejecuta las tres fases en orden, desatendido. Punto de entrada para cualquier actualización. |
| `extraer.py` | Parser del HTML de la lista (HTML local → `muestra.json`/`muestra.csv`). **Validado, no se modifica.** |
| `comunes.py` | Escritor compartido `escribir_salida()`: los tres scripts de pipeline escriben SIEMPRE el mismo JSON y el mismo CSV de 17 columnas. |
| `descargar_todo.py` | Descarga las 1000 películas de FA (1 GET + 33 POST) y **funde por `fa_id`** con `ranking_completo.json/csv`, conservando el enriquecimiento TMDb |
| `tmdb_enriquecer.py` | Enriquece con `tmdb_id`, `imdb_id` (cuando la búsqueda lo trae), nombre/año TMDb y estado. Solo las que faltan; reanudable. |
| `tmdb_imdb.py` | Segunda pasada: `imdb_id` vía `/movie/{id}/external_ids` para las que no lo trajeron. Solo las que faltan; reanudable. |
| `README.md` | Este fichero. |
| `../.env` | **El `.env` único vive en la raíz del repo**: `TMDB_READ_TOKEN=eyJ…` (**no versionar**; está en el `.gitignore`; la plantilla `.env.example` también está en la raíz). |

### Datos (`data/top1000/`)

| Fichero | Qué es |
|---|---|
| `ranking_completo.json` | Dataset principal (1 objeto por película, todos los campos). |
| `ranking_completo.csv` | Misma información en CSV (1001 líneas con cabecera). |
| `tmdb_revisar.csv` | Películas que TMDb no emparejó. **Se regenera siempre desde el dataset final** en cada pasada de `tmdb_enriquecer.py`: solo las `sin_resultado` actuales, conservando los candidatos previos por `fa_id`. Nunca arrastra filas de películas ya resueltas. |
| `informe.md` | Informe de la fase de exploración: robots.txt, selectores, paginación, rarezas. |
| `ranking.html`, `respuesta_post.html`, `peticiones.json`, `muestra.*` | Intermedios de la prueba/exploración (se ignoran; se regeneran). |

---

## Pipeline: el mandamiento único

Para actualizar el dataset — hoy, el mes que viene, cuando sea — **siempre el mismo
comando**:

```bash
.venv/bin/python top1000/pipeline.py    # desde la raíz del repo
```

Ejecuta las tres fases en orden (`descargar_todo.py --forzar` →
`tmdb_enriquecer.py` → `tmdb_imdb.py`), es interrumpible en cualquier punto
(cada fase guarda progreso y se relanza), y ante un bloqueo de Cloudflare para y
avisa sin perder nada (código 2).

**Por qué `--forzar`**: la recarga completa pregunta confirmación cuando hay
películas enriquecidas; el pipeline la salta porque la fusión por `fa_id` ya está
probada (conserva el enriquecimiento película a película, retira las que salen del
top avisando, y las nuevas llegan como `pendiente`) y el mandamiento único tiene
que poder ejecutarse desatendido.

**El ranking es una fuente viva**: posiciones, notas y votos cambian entre
ejecuciones, y las películas entran y salen. Eso no es un error: el diff del
dataset entre dos ejecuciones **es** la actualización. Lo que no cambia nunca son
las asignaciones TMDb ya obtenidas (fusión por `fa_id`).

---

## Pipeline reejecutable: cómo se ejecuta (en cualquier orden y cuantas veces quieras)

Los tres scripts que `pipeline.py` encadena se lanzan con el venv único de la
raíz del repo (y sus rutas van prefijadas con `top1000/`). Cada uno es **reejecutable sin perder trabajo**: los dos de
TMDb solo tocan las películas que les faltan, y el de FilmAffinity funde por `fa_id`
conservando los IDs ya obtenidos.

```
.venv/bin/python top1000/descargar_todo.py     # refresca FA, conserva IDs TMDb/IMDb (~4 min, 34 peticiones)
.venv/bin/python top1000/tmdb_enriquecer.py    # solo busca en TMDb las nuevas/sin id
.venv/bin/python top1000/tmdb_imdb.py          # solo rellena imdb_id donde falta
```

Cualquiera puede lanzarse en cualquier momento; si no hay nada que hacer, termina
al instante sin peticiones.

### 1. `descargar_todo.py` — refrescar FilmAffinity (sin destructurar)

- 1 GET a la página del ranking + **33 POST** a `https://www.filmaffinity.com/es/ranking.php`
  (mismos parámetros del botón "show more": `from=30·n`, `count=30`,
  `rankingId=ranking_fa_movies`, `chv=0`), reutilizando un `httpx.Client` (cookies
  `FSID`/`FCD`). **Pausa de 6 s entre peticiones.**
- Importa `extraer.parsear()` y envuelve cada fragmento en
  `<ul id="top-movies">…</ul>` para reutilizar el parser validado.
- **Fusión por `fa_id`** (clave estable; la posición puede cambiar si el ranking se
  reordena):
  - película ya existente → se refrescan los campos de FA (posición, título, póster…)
    y **se conservan** `tmdb_id`, `imdb_id`, `tmdb_name`, `tmdb_year`, `tmdb_estado`
    y `tmdb_aviso` → las 6 excepciones manuales sobreviven a las recargas;
  - película **nueva** → entra con `tmdb_estado: "pendiente"` y la recoge
    `tmdb_enriquecer.py` en la siguiente pasada;
  - película que **sale del top 1000** → se elimina (el dataset es un snapshot del
    ranking actual); se avisa de cuántas y cuáles en el resumen final.
- Si hay películas enriquecidas y pides una recarga completa, **pregunta
  confirmación** antes de empezar (`--forzar` para saltarla). Con `--desde N`
  (parcial) no pregunta.
- Guardado tras cada página (interrumpible), reintentos con backoff, parada limpia
  ante challenge de Cloudflare.
- ⚠️ El sitio está detrás de Cloudflare. En la ejecución real no hubo challenge, pero
  puede aparecer. El sitio **no tiene robots.txt** (404). Si se bloquea, parar y no insistir.

### 2. `tmdb_enriquecer.py` — búsqueda en TMDb (solo las que faltan)

- Credencial: `TMDB_READ_TOKEN` (read access token JWT, cabecera
  `Authorization: Bearer …`), se lee del `.env` de la raíz del repo
  (ver `.env.example`).
- Por cada película **sin `tmdb_id` y sin `tmdb_estado: sin_resultado`**: 1
  `GET /search/movie` con `query` = título
  español de FA + `year` + `language=es-ES`; si da 0 resultados, reintentos
  progresivos: **sin idioma** y luego **sin año** (TMDb puede fechar el estreno
  distinto; el margen ±1 se aplica en local). **~1 req/s** (`PAUSA = 1.0`),
  reintentos con backoff ante 429.
- Criterio de emparejamiento (`mejor_coincidencia`, validado manualmente sobre 53
  casos dudosos + arreglos posteriores):
  1. Se recorren los resultados **en orden de relevancia de TMDb** y se toma el
     **primero cuyo año cuadre con el del ranking (±1**, por estrenos por países).
     Esto evita el caso real del pos 279: la búsqueda del *Retorno del Jedi* (1983)
     devuelve primero *Star Wars* (1977), que se descarta por año.
  2. El título puede diferir del de FilmAffinity (criterio acordado); el estado queda
     como `exacto` solo si el título normalizado coincide **y** el año también,
     si no `aproximado`.
  3. Si **ningún** candidato cuadra de año, se asigna el primero **con aviso**
     `tmdb_aviso` (diferencia > 2 años → posible remake).
  4. Si TMDb no devuelve nada: `tmdb_id: null`, `tmdb_estado: sin_resultado`, y se
     anota en `tmdb_revisar.csv` (con los 5 primeros candidatos) para revisión manual.
  **`sin_resultado` es veredicto**: no se re-busca en ejecuciones posteriores (para
  re-buscarlas a propósito está `--repasar`; el pipeline nunca lo usa). El estado
  `"error"` (fallo de red) sí es reintentable: sigue contando como pendiente.
- Si `ranking_completo.json` no existe → error claro ("ejecuta antes
descargar_todo.py"), sin traceback.
- **Reanudable/interrumpible**: guarda progreso cada 25 películas (también en
  `finally` ante Ctrl+C); al relanzar continúa por las que faltan.
- `--repasar`: repite **todas** aunque ya tengan `tmdb_id` (~1000 peticiones, ~17 min)
  y **sobrescribe las asignaciones manuales** (ver "Excepciones manuales" abajo).
- **Si hoy se ejecuta sin `--repasar`, no hace ninguna petición** (las 1000 ya tienen
  `tmdb_id`) y sale de inmediato.

### 3. `tmdb_imdb.py` — IMDb IDs (solo donde faltan)

- La búsqueda de TMDb no incluye `imdb_id` de forma fiable, así que para cada película
  con `tmdb_id` y **sin** `imdb_id`: 1 `GET /movie/{id}/external_ids`. ~1 req/s,
  mismo esquema de reintentos y guardado cada 25.
- También reanudable: **hoy no haría ninguna petición** (las 1000 ya tienen `imdb_id`).
- Si `ranking_completo.json` no existe → mismo error claro que el anterior.
- Si TMDb no tiene película enlazada a IMDb, `imdb_id` queda vacío y se cuenta al final.

---

## Campos del dataset (`ranking_completo.json`)

| Campo | Origen | Notas |
|---|---|---|
| `posicion` | FA | 1–1000, consecutivos y únicos |
| `titulo`, `anio`, `pais`, `pais_iso` | FA | título localizado al español; `pais_iso` desde el `src` de la bandera |
| `directores`, `reparto` | FA | listas `[{nombre, name_id}]`; reparto = solo los 3 primeros (FA no da más en el listado); 31 películas sin reparto |
| `nota_media`, `num_votos` | FA | nota (coma decimal → float) y nº de votos desde `div.fa-avg-rat-box .avg` / `.count` del `li`; rellenos en las 1000 (recarga del 09-12) |
| `enlace`, `fa_id` | FA | `fa_id` = `data-movie-id` (coincide con la URL en el 100%) |
| `poster_url` | FA | primer URL de `data-srcset` (lazy-load); no se descargan imágenes |
| `tmdb_id` | TMDb | numérico y **único** en las 1000 |
| `imdb_id` | TMDb | formato `tt…`, **único** en las 1000 |
| `tmdb_name`, `tmdb_year` | TMDb | nombre y año de la entrada TMDb asignada |
| `tmdb_estado` | script | `exacto` (948) \| `aproximado` (52) \| `sin_resultado` \| `pendiente` |
| `tmdb_aviso` | manual/script | presente solo en 5 películas (ver abajo) |

CSV: mismas 17 columnas, escritas **siempre por el mismo código**
(`comunes.escribir_salida`, columnas en el orden de arriba; directores/reparto
unidos con `; `). Antes, `descargar_todo.py` escribía un CSV de 10 columnas que
pisaba al de 15; ya no.

---

## Excepciones manuales (resueltas a mano, NO reproducibles por los scripts)

Estas 6 películas fallan en la búsqueda automática porque el título español de
FilmAffinity no existe (o no devuelve nada) en TMDb. Se resolvieron una a una
variando el título (original/inglés), verificando la identidad por director y
reparto vía `/movie/{id}/credits`, y parcheando JSON+CSV directamente:

| Pos | FilmAffinity | Asignada | Cómo se identifica |
|---|---|---|---|
| 586 | *It's Such a Beautiful Day (Película)* 2012 | tmdb 489412 / `tt2396224` | Don Hertzfeldt; FA añade "(Película)" al título |
| 728 | *La venganza de Manon* 1986 | tmdb 4481 / `tt0091480` | *Manon des sources*; TMDb acredita mal la dirección a Claude Berri (aviso en `tmdb_aviso`) |
| 761 | *Siempre hay un mañana* 1955 | tmdb 37637 / `tt0049843` | *There's Always Tomorrow* (Sirk); TMDb fecha 1956 (aviso) |
| 844 | *El tonto* 2014 | tmdb 285700 / `tt3560686` | *Дурак* / *The Fool* (Bykov); se halla buscando en cirílico |
| 929 | *El extranjero loco* 1997 | tmdb 5071 / `tt0122082` | *Gadjo Dilo*; TMDb fecha 1998 (aviso) |
| 979 | *Las increíbles aventuras de Wallace y Gromit* 2001 | tmdb 925535 / `tt28380163` | Compilación de 3 cortos de Nick Park; no aparece buscando en español ni en inglés (requiere el título exacto en inglés) |

Otras dos correcciones manuales previas:

- **Pos 279** (*El retorno del Jedi*): ahora el script lo acierta solo gracias al
  criterio de año (ya no es una excepción persistente).
- **Pos 332** (*Octubre*, Eisenstein 1928): tmdb 697 / `tt0018217`, verificada vía
  `/movie/697/credits`.
- **Pos 16** (*Kill Bill: The Whole Bloody Affair*): conserva `tmdb_aviso` — la
  entrada 2011 de TMDb fue revisada y aceptada por el usuario.

⚠️ **Consecuencia**: las 6 sobreviven a las recargas de `descargar_todo.py` (la
fusión por `fa_id` conserva los IDs), pero **`tmdb_enriquecer.py --repasar` las
perdería** (volverían a `null`) y cambiaría alguna asignación menor (p. ej. la
pos 16 pasaría a *Kill Bill: Vol. 1* 2003 por el criterio de año ±1). Para
"refrescar" sin perder nada: **no usar `--repasar`** sobre este dataset.

---

## Validación (estado actual, todas OK)

- 1000 películas, posiciones 1–1000 consecutivas, `fa_id` únicos.
- 0huecos en título/año/país/director/póster; 31 sin reparto (limitación de FA).
- `tmdb_id`: 1000, todos numéricos y únicos.
- `imdb_id`: 1000, todos `tt\d{7,8}` y únicos.
- CSV sincronizado con JSON.

Para revalidar tras cualquier cambio:

```bash
.venv/bin/python - <<'EOF'
import json, re
d = json.load(open('data/top1000/ranking_completo.json'))
assert len(d) == 1000
assert [p["posicion"] for p in d] == list(range(1, 1001))
assert len({p["fa_id"] for p in d}) == 1000
assert all(p["tmdb_id"] for p in d), [p["posicion"] for p in d if not p["tmdb_id"]]
assert len({p["tmdb_id"] for p in d}) == 1000
assert all(re.fullmatch(r"tt\d{7,8}", p["imdb_id"]) for p in d)
assert len({p["imdb_id"] for p in d}) == 1000
print("OK: 1000/1000, ids únicos y bien formados")
EOF
```

---

## Credenciales y cortesía

- **FilmAffinity**: sin API. 6 s entre peticiones en `descargar_todo.py`; en la
  exploración se respetó el límite de 4 peticiones. No se descargan imágenes.
  Cloudflare puede bloquear en cualquier momento: ante un challenge o 403, parar.
- **TMDb**: 1 req/s en ambos scripts, muy por debajo de los límites; backoff
  exponencial ante 429. El token es de **lectura** (JWT) — no es una API key — y
  nunca se escribe en el chat ni en el repositorio (`.env` está en el `.gitignore`
  de la raíz; hay `.env.example` de plantilla).

## Limitaciones conocidas y mejoras pendientes

1. ~~`nota_media` y `num_votos` no están en el listado~~ **Resuelto (09-12)**:
   sí venían en cada tarjeta de `chv=0` (`div.fa-avg-rat-box .avg` y `.count`);
   `extraer.parsear()` ahora los captura y la recarga completa los rellenó en las
   1000 películas sin peticiones extra.
2. Las excepciones manuales de arriba no están automatizadas, y **no se va a
   implementar una whitelist** (decisión: las reglas tienen que ser generales y
   durables; nada de parches por caso). Consecuencia conocida: si una de esas 6
   películas sale del top 1000 y luego vuelve, entra como `pendiente`, la búsqueda
   automática la dejará en `sin_resultado`, y habrá que resolverla a mano otra vez.
3. La búsqueda usa solo el título español de FA; una mejora sería reintenta con el
   título original/inglés cuando la búsqueda en español falle (hubiera resuelto 5 de
   las 6 excepciones de hoy).
4. El criterio de año ±1 puede desplazar asignaciones ya validadas a mano (pos 16);
   si se quiere estabilidad total, congelar el dataset actual y tratar los scripts
   solo para listas nuevas.
5. **`--ritmo N` ya disponible** (req/s): para acelerar backfills puntuales sin
   tocar el ritmo por defecto de 1 req/s. Tope seguro de 12 req/s (`RITMO_TOPE`);
   si se pide más, avisa y recorta al máximo en vez de fallar (el techo blando de
   TMDb es ~40 req/s por IP, y ante un 429 actúa el backoff exponencial).