# Plan: nota media y número de votos — REVISADO tras el sondeo

Estado: **aprobado y completado** (09-12)

## Resultado del sondeo (09-12, 2 peticiones: 1 GET + 1 POST)

- Vista póster (`chv=1`, POST): trae solo `fa_id`, posición, título, póster y nota
  (`.fa-avg-rat-box .avg`). **Sin votos, sin año/país/director/reparto. Descartada.**
- Vista lista (`chv=0`, la que ya usamos): **sí contiene nota y votos** en cada
  tarjeta, en `div.fa-avg-rat-box`:
  - `div.avg` → nota media (`"8,3"`, coma decimal);
  - `div.count` → nº de votos (`"114.696"`, punto de miles + icono `<i>` dentro).
  Verificado en las 30 tarjetas de `respuesta_post.html`.

**Por tanto: cero peticiones adicionales.** `nota_media`/`num_votos` están a `null`
solo porque `extraer.parsear()` nunca los capturó.

Nota accesoria: el GET inicial del sondeo devolvió 404 (antes devolvía 200), pero
fijó cookies `FSID`/`FCD` y el POST funcionó con normalidad (HTTP 200, sin challenge).

---

## Tarea 1 — Ampliar el parseo

- En `extraer.py`, función `parsear()`: añadir la extracción por tarjeta de
  `nota_media` (float, coma → punto) y `num_votos` (int, quitar puntos de miles y
  el texto del icono). Si falta la caja de valoración → `None` (no forzar).
- ⚠️ Requiere tocar `extraer.py`, que hasta ahora no se había modificado. Es un
  cambio aditivo mínimo; el validador de no-regresión es el diff de la Tarea 3.

## Tarea 2 — Recarga completa

- `descargar_todo.py` tal cual (34 peticiones, ~4 min): la fusión por `fa_id` ya
  conserva `tmdb_id`, `imdb_id`, `tmdb_name`, `tmdb_year`, `tmdb_estado`,
  `tmdb_aviso` de las películas existentes; las nuevas entran `pendiente`.
- No hace falta script nuevo ni paso adicional en el pipeline: la descarga queda
  completa en un solo mando.

## Tarea 3 — Validación

1. Copia previa del dataset para diff.
2. Tras la recarga:
   - 1000/1000 con `nota_media` ∈ [0, 10] y `num_votos` entero > 0;
   - diff contra la copia: **solo** cambian `nota_media` y `num_votos`
     (y lo que FA haya movido en el ranking entre horas);
   - `tmdb_id`/`imdb_id` intactos en el 100% de las películas que siguen en el top;
   - CSV de 15 columnas verificado.

## Tarea 4 — Documentación y commit

- `README.md`: los campos `nota_media`/`num_votos` dejan de figurar como limitación
  conocida; añadir los selectores `.avg`/`.count` al diccionario de HTML.
- Borrar `sondeo_chv1.html`/`sondeo_peticiones.json` (restos del sondeo) o dejarlos
  como evidencia; decidir con el usuario.
- Commit.

---

## Criterios de aceptación

- [x] `nota_media` y `num_votos` rellenos en las 1000 películas.
- [x] Ninguna petición a FA más allá de la recarga normal (34).
- [x] Diff verificado: campos TMDb/IMDb intactos.
- [x] `descargar_todo.py` reejecutable sin cambios adicionales.
- [x] README actualizado y commit hecho.

## Nota final

El CSV pasó de 15 a **17 columnas** (se añadieron `nota_media` y `num_votos` a
`comunes.COLUMNAS`), regenerado desde el JSON sin peticiones.