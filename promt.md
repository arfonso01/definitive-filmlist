OBJETIVO
Hacer una prueba única y manual para saber qué datos se pueden extraer de la página de ranking de FilmAffinity:
https://www.filmaffinity.com/es/ranking.php?rn=ranking_fa_movies

No es para producción ni para integrarlo con otro sistema. Es un script de usar y tirar que ejecutaré yo una vez. No hace falta base de datos, planificador ni integración.

REGLAS (importantes)
- Haz como máximo 4 peticiones en total a filmaffinity.com. Espera al menos 5 segundos entre una y otra.
- No descargues imágenes ni más páginas de las necesarias.

PASOS
1. Crea una carpeta de trabajo "fa_prueba/" y un entorno virtual de Python. Instala solo lo necesario: httpx (o requests), beautifulsoup4, lxml. Instala Playwright únicamente si hace falta el paso de JavaScript.
2. Lee robots.txt y anota si se permite la ruta.
3. Descarga la página y guarda el HTML sin modificar en fa_prueba/ranking.html. Anota el código de respuesta, las cabeceras relevantes (content-type, content-encoding, cookies que se establecen) y si el HTML trae ya el listado o llega vacío y se rellena con JavaScript.
4. Analiza el HTML y averigua, comprobándolo ejecutando los selectores (no de memoria):
   - Cómo está estructurado el listado de películas y cuántas aparecen en esta primera carga.
   - Qué datos se pueden obtener de cada película y con qué selector CSS: posición en el ranking, título, año, país, dirección, reparto (si aparece), nota media, número de votos, enlace a la ficha, id numérico de FilmAffinity (por ejemplo, el que sale en la URL de la ficha), y cualquier otro dato útil.
   - Si hay datos estructurados en la página (JSON-LD, atributos data-*, scripts con JSON incrustado) que sean más fiables que el HTML visible.
   - Cómo funciona la paginación o la carga de más resultados (enlaces de página, botón "ver más", petición XHR, etc.). Solo describe el mecanismo: no lo uses para descargar más de lo que ya has bajado.
5. Escribe un script fa_prueba/extraer.py que lea ranking.html (no vuelva a pedir la web) y extraiga los datos a fa_prueba/muestra.json y fa_prueba/muestra.csv con las películas de esa primera carga.
6. Comprueba la calidad de los datos: que no haya campos vacíos sospechosos, que las notas se conviertan a número (con coma o punto decimal según corresponda) y que el id de FilmAffinity sea siempre numérico.

ENTREGABLES
- fa_prueba/ranking.html (HTML original)
- fa_prueba/extraer.py
- fa_prueba/muestra.json y fa_prueba/muestra.csv
- fa_prueba/informe.md con:
  a) Resultado de robots.txt y de la petición (código, bloqueos si los hubo, si necesitó JavaScript).
  b) Tabla con cada dato disponible, su selector CSS o ruta JSON y un ejemplo real.
  c) Cómo funciona la paginación.
  d) Datos que NO están disponibles en esta página.
  e) Problemas o rarezas detectadas (caracteres, formatos, campos opcionales).
  f) Un resumen de una frase: ¿es viable automatizar esto a pequeña escala y con qué stack mínimo?

Si algo te bloquea, termina y explícame qué ha pasado. No insistas ni busques rodeos.
