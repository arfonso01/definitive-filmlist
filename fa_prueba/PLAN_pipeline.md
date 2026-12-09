# Plan: pipeline reejecutable (descargar_todo → tmdb_enriquecer → tmdb_imdb)

Estado: **implementado y probado** (fusición por fa_id verificada offline; los dos
scripts TMDb salen con 0 peticiones sobre el dataset actual; guard de fichero
ausente OK; CSV de 15 columnas unificado vía `comunes.py`). Pendiente solo la
prueba en vivo contra FilmAffinity cuando el usuario lo autorice.

## Objetivo

Poder ejecutar cada script del pipeline **cuando quiera y en cualquier momento**,
sin perder trabajo previo:

| Comando | Efecto esperado |
|---|---|
| `descargar_todo.py` | Refresca los datos de FilmAffinity **conservando** el enriquecimiento TMDb/IMDb |
| `tmdb_enriquecer.py` | Busca en TMDb **solo** las películas sin `tmdb_id` |
| `tmdb_imdb.py` | Rellena `imdb_id` **solo** donde falta |

Hoy `descargar_todo.py` **destruye** el enriquecimiento: sobrescribe las entradas
desde el HTML recién bajado (sin campos TMDb) y escribe un CSV de 10 columnas que
pisa al de 15 columnas de los scripts TMDb. Ese es el problema a arreglar.

---

## Tarea 1 — Módulo compartido `comunes.py`

**Por qué**: los tres scripts tienen cada uno su propia `escribir()` con
columnas distintas (10 en descargar_todo, 15 en los TMDb) → se pisan entre sí.

**Qué**: nuevo fichero `fa_prueba/comunes.py` con:

```python
COLUMNAS = ["posicion", "titulo", "anio", "pais", "pais_iso", "director",
            "reparto", "fa_id", "tmdb_id", "imdb_id", "tmdb_name",
            "tmdb_year", "tmdb_estado", "enlace", "poster_url"]

def escribir_salida(peliculas: list[dict], carpeta: Path) -> None:
    # escribe ranking_completo.json (indent=1, ensure_ascii=False)
    # y ranking_completo.csv con las 15 COLUMNAS siempre
```

Los tres scripts pasan a importar `escribir_salida` y borran sus versiones locales.
Campos ausentes → vacíos (`tmdb_id: null` → celda vacía en CSV, como hoy).

**No tocar**: `extraer.py` (parser validado).

---

## Tarea 2 — `descargar_todo.py`: fusión por `fa_id`

**Clave de fusión**: `fa_id` (estable), **no** la posición (el ranking se reordena).

Cambios:

1. **Cargar el estado previo** de `ranking_completo.json` e indexarlo por `fa_id`.
   Eliminar la fusión con `muestra.json` (el progreso vive ya en
   `ranking_completo.json`; `muestra.json` queda como resto histórico).
2. **Al fusionar cada película scrapeada**:
   - `fa_id` ya existente → refrescar **solo campos de FA** (`posicion`, `titulo`,
     `anio`, `pais`, `pais_iso`, `directores`, `reparto`, `enlace`, `poster_url`,
     `data_movie_id`) y **conservar** `tmdb_id`, `imdb_id`, `tmdb_name`,
     `tmdb_year`, `tmdb_estado`, `tmdb_aviso`.
   - `fa_id` nuevo → entrada completa con `tmdb_id: null`, `imdb_id: ""`,
     `tmdb_estado: "pendiente"` → la recogerá `tmdb_enriquecer.py`.
3. **Películas que salen del top 1000**: desaparecen del dataset (es un snapshot
   del ranking actual). Contarlas y anunciarlas en el resumen final
   ("N películas salidas del ranking").
4. **`--desde` pasa a 0 por defecto**: bajar las 34 páginas enteras es lo seguro
   si el ranking ha cambiado. Se mantiene la opción para descargas parciales.
5. **Protección anti-desastre**: si al empezar hay películas enriquecidas y el
   usuario pasa `--desde 0` (recarga completa), imprimir cuántas hay y pedir
   confirmación (`s/N`), saltable con `--forzar`. Con `--desde N` no pregunta.
6. Se conserva todo lo ya validado: pausas de 6 s, reintentos con backoff
   (15/30/60 s), guardado tras cada página, detección de challenge de Cloudflare
   con parada limpia, validación de página y validación global.

---

## Tarea 3 — `tmdb_enriquecer.py` y `tmdb_imdb.py`: protecciones menores

1. Si `ranking_completo.json` **no existe** → mensaje claro
   ("Ejecuta antes descargar_todo.py") y `sys.exit(1)`, sin traceback.
2. Usar `comunes.escribir_salida` (Tarea 1).
3. **No cambiar** el criterio de emparejamiento (`mejor_coincidencia`, año ±1
   bajando por relevancia) ni las pausas (1 req/s) ni el guardado cada 25.
4. Documentar en el docstring: reanudable, solo toca las que faltan,
   `--repasar` sobrescribe asignaciones manuales.

---

## Tarea 4 — Documentación

- **README.md**: sustituir la sección de pipeline por el flujo reejecutable:
  qué conserva y qué regenera cada comando, comportamiento ante películas
  nuevas / salidas del ranking, y la advertencia de `--repasar`.
- Añadir entrada sobre `comunes.py` en la tabla de estructura.
- Dejar constancia de que las **6 excepciones manuales** (pos 586, 728, 761, 844,
  929, 979) sobreviven a las recargas gracias a la fusión por `fa_id`, y que
  `--repasar` las volvería a perder.

---

## Tarea 5 — Pruebas

Sin peticiones reales a FilmAffinity salvo que el usuario lo autorice:

1. **Fusión por fa_id (offline)**: a partir del `ranking_completo.json` actual,
   simular un lote scrapeado con campos FA alterados (posiciones movidas, un
   título nuevo, un fa_id inventado) y verificar que:
   - las existentes conservan `tmdb_id`/`imdb_id`;
   - la nueva entra como `pendiente`;
   - el CSV sale con las 15 columnas.
2. **Reanudabilidad**: `tmdb_enriquecer.py` y `tmdb_imdb.py` sobre el dataset
   actual → 0 pendientes, 0 peticiones, salida inmediata.
3. **CSV**: comprobación de que los 15 encabezados son idénticos tras escribir
   con los tres scripts.
4. Si el usuario autoriza 1–2 peticiones reales a FA: una recarga real de una
   página para confirmar la fusión en vivo.
5. Validación final del dataset: 1000 posiciones consecutivas, `fa_id` únicos,
   `tmdb_id`/`imdb_id` únicos y bien formados (snippet del README).

---

## Orden de implementación

1. `comunes.py` (Tarea 1)
2. `descargar_todo.py` (Tarea 2)
3. `tmdb_enriquecer.py`, `tmdb_imdb.py` (Tarea 3)
4. Pruebas offline (Tarea 5)
5. README (Tarea 4)

## Criterios de aceptación

- [x] Ejecutar `descargar_todo.py` sobre el dataset actual **no pierde** ningún
      `tmdb_id` ni `imdb_id` (verificado en prueba offline con fusión simulada).
- [x] Película nueva → entra `pendiente` y la enriquece `tmdb_enriquecer.py`
      (verificado en la misma prueba offline).
- [x] `tmdb_enriquecer.py` y `tmdb_imdb.py` sin pendientes → 0 peticiones
      (ejecutados de verdad: "0 por enriquecer" / "0 películas… sin imdb_id").
- [x] Los tres scripts escriben el mismo CSV de 15 columnas (`comunes.py`).
- [x] Sin `ranking_completo.json` → error claro, no traceback (probado en carpeta
      temporal).
- [x] `extraer.py` intacto.
- [x] README actualizado.
- [x] Prueba en vivo contra FilmAffinity: recarga real de una página (pos 961–990,
      2 peticiones) — los 30 fa_id ya existían, conservaron tmdb_id/imdb_id, el
      resto del dataset quedó byte a byte idéntico y el CSV salió con 15 columnas.