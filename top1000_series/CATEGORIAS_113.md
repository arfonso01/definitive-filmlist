# Las 113 series sin_resultado — censadas y categorizadas

Censo real contra `/search/tv` (con año, y sin año si 0 resultados, es-ES → VO).
113/113 censadas. Categorías y **decisiones del usuario (2026-12-09)**:

| Cat. | Nº | Qué son | Decisión |
|---|---|---|---|
| C1 Temporadas/arcos cuya serie madre SÍ está en el ranking | 28 | Fargo II-V, Stranger Things 2-5, Mandalorian 2-3, El marginal 2/3/5, Jujutsu Kaisen 2-3, Mob Psycho II-III, White Lotus 2, True Detective III, Samurai Jack II, American Crime 2, American Vandal II, TEoFW 2, One-Punch Man 2, Cyberpunk Edgerunners 2, Clannad: After Story, Bleach: TYBW, Dr. Stone: Stone Wars | **ELIMINAR + csv de auditoría** |
| C2 Duplicados literales | 3 | Barrio Sésamo 913 (dup 650), Alfred Hitchcock presenta 131 (dup 300), En terapia 254 (mismo que 481) | **ELIMINAR + auditoría** — *revisado tras verificación TMDb: ver «Resultados»; solo Barrio Sésamo era duplicado real* |
| C3 Derivadas, NO temporadas | 7 | TWD: The Game, BSG: The Resistance, Made in Abyss (película), One Piece: Rumbo a la Grand Line, Los Médici: El Magnífico, Futurama (Hulu), Twin Peaks: The Return | **NO eliminar: se queda solo con datos de FilmAffinity** |
| C4 Los encuentra el rescate sin año | 21 | Fanny y Alexander, Cha cha cha, Vientos de agua, El detective Endeavour, Los gozos, The New Pope, Mussolini, El declive de Patrick Leary, Bosch, Montecristo 2024, Planeta imaginario, El tiempo entre costuras, La joven Liga, La rebelión, Mr Bates, Smiling Friends, 'Allo 'Allo!, The Chosen, The Booth, Life Is Strange, Venga Juan | **Asignar** (Paso 0) |
| C5 Títulos de FA inbuscables | 16 | Code Geass Lelouch, Yû Yû Hakusho, Kare Kano, Last Exile, Los Conchords, N.H.K., Mushoku Tensei, Cormoran Strike, 24: Vive otro día, Riget II, Ana de las Tejas Verdes II, Lost/Perdidos: Las piezas perdidas, El regreso de Sherlock Holmes, Wolf Hall, Lonesome Dove, Érase una vez... la vida | **NO tocar: solo datos de FilmAffinity** |
| C6 Clásicos con versiones modernas en TMDb | 5 | Los tres chiflados, Looney Tunes, La Pantera Rosa, El correcaminos, Tom y Jerry | **NO tocar** |
| C7 Series madre fuera del ranking | 28 | Kimetsu no Yaiba (3), JoJo (5), Euphoria (2), The Last of Us, Spartacus (3), Torchwood (2), LDR (2), Forbrydelsen (2), Code Geass R2, GitS SAC, Hajime no Ippo, InuYasha, Noragami, 7 pecados, Clone Wars, AHS: Asylum | **NO tocar** |
| C8 No están en TMDb / no emitidas | 5 | Guardianes de la noche: Tren infinito TV, Pantomima Full, No olvidados, Manhunt: The Night Stalker, La Tierra según Philomena Cunk | **NO tocar** |

Se implementa TODO dentro de `tmdb_enriquecer.py` (Paso 0 de búsqueda + dedupe de
temporadas), sin scripts nuevos y sin edición manual de datos. Las filas que no se
eliminan ni se asignan quedan como están: solo datos de FilmAffinity, `tmdb_id` null.

## Resultados de la ejecución (2026-12-09)

Dataset final: **975 filas, 908 con `tmdb_id`, 67 sin** (antes: 1000/887/113).

- **25 filas ELIMINADAS** (`temporadas_descartadas.csv`): todas verificadas en TMDb —
  sin entrada independiente para su título base y año. Incluido Barrio Sésamo 913
  (verificación: TMDb no tiene *Barrio Sésamo* de 1979). El dedupe lleva doble red:
  guarda de año ±20 + verificación TMDb de entrada independiente (nombre exacto +
  año de la fila, id ≠ madre → se conserva).
- **21 filas ASIGNADAS**: las 16 previstas por rescate sin año, más 5 rescatadas por
  la variante de búsqueda sin paréntesis final:
  - 254 *En terapia (En tratamiento)* → **14069** (*In Treatment*, HBO 2008). NO es
    duplicado de 481: 481 es la argentina *En Terapia* 2012 (TMDb 56430). La
    categorización C2 inicial era un error; la verificación TMDb lo corrigió.
  - 131 *Alfred Hitchcock presenta (La hora de Alfred Hitchcock)* → **5273** (serie
    ORIGINAL de 1955, 7 temporadas). NO es duplicado de 300: 300 es el remake de
    1985 (TMDb 2751). FA lista ambas producciones por separado; ambas asignaciones
    son correctas. Error de categorización C2 inicial, corregido por la regla general.
  - 638 *Yû Yû Hakusho*, 676 *Last Exile*, 952 *Kare Kano*: paréntesis eliminado.
- **67 filas SIN asignar** (`tmdb_revisar.csv`, exactamente las del dataset final):
  C3/C5/C6/C7/C8 tal cual se decidió, más 5 de C4 sin asignación segura: 258 *El
  detective Endeavour*, 391 *Mussolini*, 491 *The Booth*, 195 *Life Is Strange*,
  751 *Venga Juan*. También siguen aquí 4 de C1 que la guarda ±20 o la verificación
  protegieron: 131 Alfred (resuelto arriba), 667 *American Vandal II* (S1 fuera del
  ranking), 38 *Clannad: After Story*, 65 *Bleach: TYBW*, 652 *Dr. Stone: Stone Wars*.

Reglas implementadas (generales, sin casos específicos):
1. `buscar()`: cascada título completo → título sin paréntesis final; en cada
   variante año → sin año, con/con sin idioma. Asignación solo con nombre exacto y
   año ±1 (con filtro) o ≤2 (sin filtro).
2. Dedupe: título base + guarda ±20 años + verificación TMDb de entrada
   independiente. Verificación fallida → se conserva.
3. `tmdb_revisar.csv` se genera siempre del dataset final (tras el dedupe).