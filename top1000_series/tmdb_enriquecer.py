#!/usr/bin/env python3
"""Enriquece ranking_series.json/csv con tmdb_id usando la API de TMDb.

Adaptación de top1000/tmdb_enriquecer.py para series: búsqueda en /search/tv
y año de contraste = first_air_date. El tvdb_id NO se pide aquí (no viene en
los resultados de búsqueda); lo hace tmdb_tvdb.py después.

Mismo criterio de emparejamiento validado para películas: primer resultado de
la búsqueda COHERENTE CON EL AÑO del ranking (±1 por estrenos por país); si
ninguno cuadra, asigna el primero con aviso tmdb_aviso; sin resultados,
tmdb_estado="sin_resultado" y se lista en tmdb_revisar.csv.

Paso 0 (2026-12-09, ver CATEGORIAS_113.md):
- buscar() amplía la consulta en cascada: título completo → título sin el
  paréntesis final (títulos como 'X (Y)' a veces figuran en TMDb solo como
  'X'); en cada variante prueba año → sin año y con/con sin idioma. Con
  resultados SIN filtro de año SOLO se asigna si el nombre coincide
  exactamente con el del ranking y la fecha de estreno TMDb dista ≤2 años
  (evita asignar la serie madre a temporadas/arcos, p.ej. Spartacus, AHS).
- Las filas que siguen sin tmdb_id y cuyo título base (sin marcador de
  temporada ni paréntesis final) coincide con otra serie YA enriquecida del
  ranking (año a ±20) se MARCAN como temporadas duplicadas
  (descartada=true en el JSON), PERO solo tras verificar en TMDb que la fila
  NO tiene una entrada independiente (nombre exacto + año de la fila con
  id ≠ de la madre): si la tiene, es una serie distinta (p.ej. 'En terapia
  (En tratamiento)' 2008 = In Treatment de HBO, no la argentina 'En terapia'
  2012) y se conserva. Si la verificación falla, se conserva. La marca persiste
  en ranking_series.json: re-ejecutar el pipeline NO las re-procesa; el CSV del
  dataset las excluye. Registro en temporadas_descartadas.csv.

Credencial: token de lectura de la API (read access token, JWT), se lee de
top1000_series/.env o del .env de la raíz del proyecto:
    TMDB_READ_TOKEN=eyJ...(jwt)

Uso:
    .venv/bin/python top1000_series/tmdb_enriquecer.py            # enriquece las que faltan (reanudable)
    .venv/bin/python top1000_series/tmdb_enriquecer.py --repasar  # repite TODAS aunque ya tengan ID
"""
import argparse
import csv
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import httpx
from dotenv import load_dotenv

from comunes import escribir_salida

BASE = Path(__file__).resolve().parent        # código: .env, subprocess cwd
RAIZ = BASE.parent
DATOS = BASE.parent / "data" / BASE.name      # datos: <repo>/data/<dataset>
DATOS.mkdir(parents=True, exist_ok=True)
API = "https://api.themoviedb.org/3"
PAUSA = 1.0          # segundos entre peticiones (~1 req/s, muy por debajo del límite)
RITMO_TOPE = 12.0    # tope seguro de req/s a TMDb (su techo blando es ~40 req/s por IP)
REINTENTOS = 4


def cargar_token() -> str:
    for ruta in (BASE / ".env", RAIZ / ".env"):
        if ruta.exists():
            load_dotenv(ruta)
            token = os.environ.get("TMDB_READ_TOKEN", "").strip()
            if token:
                return token
    sys.exit("No encontré TMDB_READ_TOKEN en top1000_series/.env ni en el .env de la raíz. "
             "Crea el fichero con: TMDB_READ_TOKEN=tu_token_de_lectura")


def normalizar(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    t = t.lower()
    t = re.sub(r"\b(the|el|la|los|las|un|una|a|de|del)\b", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def variantes_query(titulo: str) -> list[str]:
    """Variantes de consulta, de más fiel a más amplia: el título completo y,
    si lleva paréntesis final, el título sin él ('En terapia (En tratamiento)'
    → 'En terapia'; 'Mussolini: … (Mussolini: Il figlio del secolo)' no se ve
    afectado: el paréntesis no es el único sustantivo)."""
    variantes = [titulo]
    sin_par = re.sub(r"\s*\([^)]*\)\s*$", "", titulo).strip()
    if sin_par and sin_par != titulo:
        variantes.append(sin_par)
    return variantes


def buscar(client: httpx.Client, titulo: str, anio: str) -> tuple[list[dict], bool]:
    """Busca series en TMDb ampliando la consulta en cascada: por cada variante
    de título (completa, sin paréntesis final) prueba año+es-ES → año sin
    idioma → sin año+es-ES → sin año sin idioma. Devuelve (resultados,
    con_filtro_de_anio)."""
    for query in variantes_query(titulo):
        for con_anio in (True, False):
            for idioma in ("es-ES", None):
                params = {"query": query, "include_adult": "false", "page": 1}
                if con_anio:
                    params["first_air_date_year"] = anio
                if idioma:
                    params["language"] = idioma
                r = client.get(f"{API}/search/tv", params=params)
                r.raise_for_status()
                resultados = r.json().get("results", [])
                if resultados:
                    return resultados, con_anio
                time.sleep(PAUSA)
    return [], False


def rescate_sin_anio(serie: dict, resultados: list[dict]) -> dict | None:
    """Con resultados SIN filtro de año, solo asigna si hay una entrada cuyo
    nombre coincide EXACTAMENTE con el del ranking y cuya fecha de estreno
    dista ≤2 años. Así se rescata p.ej. 'Fanny y Alexander' (1983 en FA,
    1984 en TMDb) sin asignar la serie madre a temporadas/arcos heterogéneos
    (Spartacus, American Horror Story, Kimetsu no Yaiba, …)."""
    anio_serie = int(serie["anio"]) if str(serie["anio"]).isdigit() else None
    for r in resultados:
        ty = (r.get("first_air_date") or "")[:4]
        if (normalizar(r.get("name", "")) == normalizar(serie["titulo"])
                and ty.isdigit() and anio_serie is not None
                and abs(int(ty) - anio_serie) <= 2):
            return r
    return None


# Marcador de temporada/entrega al final del título: 'Fargo II', 'Stranger Things 4',
# 'Mob Psycho 100 III' (100 no entra: 3 dígitos), 'Euphoria T1'.
RE_MARCADOR_TEMPORADA = re.compile(r"(?:\s+(?:[IVXivx]{1,4}|T\d{1,2}|\d{1,2}))$")


def titulo_base(titulo: str) -> str:
    """Título sin paréntesis final ni marcador de temporada:
    'Fargo II'→'Fargo'; 'En terapia (En tratamiento)'→'En terapia';
    'Jujutsu Kaisen 3: The Culling Game Part 1'→'Jujutsu Kaisen'.
    NO recorta 'Twin Peaks: The Return' (el prefijo no lleva marcador)."""
    t = re.sub(r"\s*\([^)]*\)\s*$", "", titulo).strip()
    prev = None
    while prev != t:
        prev = t
        t = RE_MARCADOR_TEMPORADA.sub("", t).strip()
    prefijo, _, _ = t.partition(":")
    if RE_MARCADOR_TEMPORADA.search(prefijo):
        t = RE_MARCADOR_TEMPORADA.sub("", prefijo).strip()
    return t


def entrada_independiente(client: httpx.Client, base: str, anio: int,
                          tmdb_id_madre: int) -> dict | None:
    """¿Existe en TMDb una serie con el nombre exacto de 'base' estrenada en
    'anio' que NO sea la serie madre? Si existe, la fila es una serie propia
    (no una temporada duplicada). Devuelve esa entrada o None; ante error de
    red lanza la excepción para que el llamante CONSERVE la fila."""
    params = {"query": base, "first_air_date_year": str(anio),
              "language": "es-ES", "include_adult": "false", "page": 1}
    r = client.get(f"{API}/search/tv", params=params)
    r.raise_for_status()
    time.sleep(PAUSA)
    for res in r.json().get("results", []):
        ty = (res.get("first_air_date") or "")[:4]
        if (normalizar(res.get("name", "")) == normalizar(base)
                and ty.isdigit() and abs(int(ty) - anio) <= 2
                and res["id"] != tmdb_id_madre):
            return res
    return None


def descartar_temporadas(peliculas: list[dict], token: str) -> tuple[list[dict], list[dict]]:
    """Marca con descartada=true las filas SIN tmdb_id que son temporadas/
    entregas de otra serie del ranking que sí tiene tmdb_id (ver
    CATEGORIAS_113.md, C1/C2). La marca persiste en ranking_series.json para
    no re-procesarlas en ejecuciones futuras; escribir_salida las excluye del
    CSV. Se exige que el nombre TMDb de la madre coincida con el título base,
    que el año diste ≤20 años (acota temporadas tardías pero excluye
    reinicios/remakes que el propio ranking lista aparte: Futurama (Hulu) 2023
    vs 1999, Montecristo 2024 vs 1998) y —lo principal— que la verificación en
    TMDb confirme que la fila NO tiene entrada independiente (si la tiene, se
    conserva: dos series distintas pueden colisionar en el título traducido,
    p.ej. 'En terapia').

    Solo son candidatas las filas cuyo título lleva un marcador de temporada al
    final: un título igual al de la serie madre sin sufijo es una entrada
    independiente (misma franquicia, año distinto — p. ej. «Barrio Sésamo» (1979)
    vs «Sesame Street» (1969)) y nunca se descarta.

    Devuelve (todas_las_filas, filas_descartadas)."""
    con_id: dict[str, dict] = {}
    for p in peliculas:
        if p.get("tmdb_id"):
            con_id.setdefault(normalizar(p["titulo"]), p)

    candidatos = []
    for p in peliculas:
        if p.get("tmdb_id") or p.get("descartada"):
            continue
        # Solo son candidatas las filas con marcador de temporada al final del
        # título (tras quitar el paréntesis final): sin marcador, un título igual
        # al de la serie madre es una entrada independiente y no se descarta.
        titulo = re.sub(r"\s*\([^)]*\)\s*$", "", p["titulo"]).strip()
        if not RE_MARCADOR_TEMPORADA.search(titulo):
            continue
        base = titulo_base(p["titulo"])
        madre = con_id.get(normalizar(base))
        anio = int(p["anio"]) if str(p["anio"]).isdigit() else None
        anio_madre = None
        if madre:
            ty = str(madre.get("tmdb_year") or madre.get("anio") or "")
            anio_madre = int(ty) if ty.isdigit() else None
        if (madre and madre["fa_id"] != p["fa_id"] and anio and anio_madre
                and abs(anio - anio_madre) <= 20
                and normalizar(madre.get("tmdb_name") or madre["titulo"]) == normalizar(base)):
            candidatos.append((p, base, madre))

    # los candidatos se resuelven con verificación TMDb
    descartadas = []
    with httpx.Client(headers={"Accept": "application/json",
                               "Authorization": f"Bearer {token}"}, timeout=20) as c:
        for p, base, madre in candidatos:
            anio = int(p["anio"])
            try:
                indep = entrada_independiente(c, base, anio, madre["tmdb_id"])
            except (httpx.HTTPError, ValueError) as e:
                print(f"  pos {p['posicion']}: verificación TMDb falló ({e}); CONSERVO la fila")
                p["_verificacion"] = f"verificación falló: {e}"
                continue
            if indep:
                p["_verificacion"] = (f"serie independiente en TMDb: {indep['name']} "
                                      f"({(indep.get('first_air_date') or '')[:4]}) id {indep['id']}")
            else:
                p["descartada"] = True
                p["descartada_motivo"] = "sin entrada independiente en TMDb"
                p["_descartada"] = {"base": base, "madre": madre}
                descartadas.append(p)
    return peliculas, descartadas


def mejor_coincidencia(serie: dict, resultados: list[dict]) -> tuple[dict | None, str | None]:
    """Primer resultado de TMDb COHERENTE CON EL AÑO del ranking (first_air_date
    ±1); si ninguno cuadra, el primero con aviso. Devuelve (serie, aviso)."""
    if not resultados:
        return None, None
    anio_serie = int(serie["anio"]) if serie["anio"].isdigit() else None

    def anio(r):
        ty = (r.get("first_air_date") or "")[:4]
        return int(ty) if ty.isdigit() else None

    aviso = None
    if anio_serie is not None:
        for r in resultados:
            ty = anio(r)
            if ty is not None and abs(ty - anio_serie) <= 1:
                return r, None
        ty = anio(resultados[0])
        if ty is not None and abs(ty - anio_serie) > 2:
            aviso = f"año TMDB {ty} vs ranking {anio_serie} (¿¿reinicio/remake?)"
    return resultados[0], aviso


def anotar_revisar(rev: dict, serie: dict, resultados: list) -> None:
    """Anota los candidatos de esta pasada en `rev` (dict por fa_id)."""
    rev[serie["fa_id"]] = {
        "n_resultados": len(resultados),
        "candidatos": " | ".join(f"{r.get('name')} ({r.get('first_air_date','')[:4]})"
                                 for r in resultados[:5]),
    }


def main() -> int:
    global PAUSA
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repasar", action="store_true",
                    help="repite también las series que ya tienen tmdb_id")
    ap.add_argument("--rederivadas", action="store_true",
                    help="limpia las marcas de descartada y re-procesa esas filas desde "
                         "cero (búsqueda + verificación); manual, el pipeline no lo usa")
    ap.add_argument("--ritmo", type=float, default=1.0, metavar="N",
                    help="peticiones a TMDb por segundo (defecto 1; tope seguro 12)")
    args = ap.parse_args()

    ritmo = args.ritmo
    if ritmo <= 0:
        ap.error("--ritmo debe ser mayor que 0")
    if ritmo > RITMO_TOPE:
        print(f"Aviso: --ritmo {ritmo:g} supera el tope seguro; ejecutando al "
              f"máximo seguro de {RITMO_TOPE:g} req/s.")
        ritmo = RITMO_TOPE
    PAUSA = 1.0 / ritmo

    ruta_datos = DATOS / "ranking_series.json"
    if not ruta_datos.exists():
        sys.exit("No existe ranking_series.json: ejecuta antes descargar_todo.py.")
    token = cargar_token()
    peliculas = json.loads(ruta_datos.read_text(encoding="utf-8"))

    if args.rederivadas:
        # Manual: quita las marcas de descartada y deja esas filas a pendiente
        # para re-procesarlas desde cero (búsqueda + verificación de entrada
        # independiente), de modo que los descartes se re-deriven con las reglas
        # vigentes. El pipeline nunca pasa esta bandera.
        limpiadas = 0
        for p in peliculas:
            if p.get("descartada"):
                p.pop("descartada", None)
                p.pop("descartada_motivo", None)
                p["tmdb_id"] = None
                p["tmdb_estado"] = "pendiente"
                limpiadas += 1
        print(f"--rederivadas: {limpiadas} marcas limpiadas; se re-procesarán desde cero.")
        escribir_salida(peliculas, DATOS)

    # sin_resultado es veredicto: NO se re-busca en cada ejecución (para
    # re-buscarlas a propósito está --repasar, que el pipeline no usa).
    # El estado "error" (fallo de red) SÍ sigue pendiente: es reintentable.
    pendientes = [p for p in peliculas
                  if not p.get("descartada")
                  and (args.repasar or (not p.get("tmdb_id")
                                        and p.get("tmdb_estado") != "sin_resultado"))]
    print(f"{len(peliculas)} series; {len(pendientes)} por enriquecer "
          f"(~{len(pendientes) * PAUSA / 60:.0f} min a {ritmo:g} req/s).")

    revisados = 0
    rev_nuevo: dict[int, dict] = {}  # candidatos de ESTA pasada, por fa_id

    try:
        with httpx.Client(headers={"Accept": "application/json",
                                   "Authorization": f"Bearer {token}"}, timeout=20) as c:
            for n, p in enumerate(pendientes, 1):
                ok = False
                for intento in range(REINTENTOS):
                    try:
                        resultados, con_anio = buscar(c, p["titulo"], p["anio"])
                        ok = True
                        break
                    except httpx.HTTPStatusError as e:
                        if e.response.status_code == 429 and intento < REINTENTOS - 1:
                            time.sleep(2 ** (intento + 2))  # backoff ante límite de ritmo
                            continue
                        if intento < REINTENTOS - 1:
                            time.sleep(3)
                            continue
                        raise
                if not ok:
                    con_anio = True
                    p["tmdb_estado"] = "error"
                    print(f"  [{n}/{len(pendientes)}] pos {p['posicion']}: ERROR de red, sigo")
                    continue

                if not con_anio:
                    # Paso 0: rescate conservador sin filtro de año
                    match = rescate_sin_anio(p, resultados)
                    aviso = None
                else:
                    match, aviso = mejor_coincidencia(p, resultados)
                if match:
                    p["tmdb_id"] = match["id"]
                    p["tmdb_name"] = match.get("name", "")
                    p["tmdb_year"] = (match.get("first_air_date") or "")[:4]
                    mismo_titulo = normalizar(p["titulo"]) == normalizar(match.get("name", ""))
                    p["tmdb_estado"] = "exacto" if (mismo_titulo and p["tmdb_year"] == p["anio"]) else "aproximado"
                    if aviso:
                        p["tmdb_aviso"] = aviso
                else:
                    p["tmdb_id"] = None
                    p["tmdb_estado"] = "sin_resultado"
                    revisados += 1
                    anotar_revisar(rev_nuevo, p, resultados)

                if n % 25 == 0 or n == len(pendientes):
                    escribir_salida(peliculas, DATOS)
                print(f"  [{n}/{len(pendientes)}] pos {p['posicion']} "
                      f"{p['titulo']!r}: {p['tmdb_estado']}"
                      + (f" tmdb={p['tmdb_id']}" if match else ""))
                time.sleep(PAUSA)
    except KeyboardInterrupt:
        print("\nInterrumpido; progreso guardado. Relanza para continuar.")
    finally:
        escribir_salida(peliculas, DATOS)

    # Paso 0 (C1/C2): marca las temporadas duplicadas ya verificadas en TMDb
    peliculas, descartadas = descartar_temporadas(peliculas, token)
    if descartadas or any("_verificacion" in p for p in peliculas):
        con_aud = open(DATOS / "temporadas_descartadas.csv", "w", encoding="utf-8", newline="")
        fil_aud = csv.writer(con_aud)
        fil_aud.writerow(["posicion", "titulo", "anio", "fa_id", "base",
                          "posicion_madre", "titulo_madre", "tmdb_id_madre", "decision"])
        for p in peliculas:
            if "_verificacion" in p:
                fil_aud.writerow([p["posicion"], p["titulo"], p["anio"], p["fa_id"],
                                  titulo_base(p["titulo"]), "", "", "", p.pop("_verificacion")])
        for p in descartadas:
            info = p.pop("_descartada")
            madre = info["madre"]
            fil_aud.writerow([p["posicion"], p["titulo"], p["anio"], p["fa_id"],
                              info["base"], madre["posicion"], madre["titulo"],
                              madre["tmdb_id"], "DESCARTADA: " + p["descartada_motivo"]])
        con_aud.close()
    escribir_salida(peliculas, DATOS)

    # tmdb_revisar.csv SIEMPRE se regenera desde el dataset final (tras el
    # dedupe): solo las filas activas (no descartadas) en sin_resultado. Los
    # candidatos del análisis previo se conservan por fa_id (los no
    # re-buscados no pierden historial; los re-buscados aportan datos
    # nuevos). Así el CSV nunca arrastra filas fantasma ni se queda obsoleto.
    rev_prev: dict[str, dict] = {}
    ruta_rev = DATOS / "tmdb_revisar.csv"
    if ruta_rev.exists():
        with open(ruta_rev, newline="", encoding="utf-8") as f:
            for fila in csv.DictReader(f):
                if fila.get("fa_id"):
                    rev_prev[fila["fa_id"]] = fila
    with open(ruta_rev, "w", newline="", encoding="utf-8") as f:
        fil = csv.writer(f)
        fil.writerow(["posicion", "titulo_ranking", "anio", "fa_id", "n_resultados", "candidatos"])
        for p in peliculas:
            if p.get("descartada") or p.get("tmdb_estado") != "sin_resultado":
                continue
            fa = str(p["fa_id"])
            nuevo = rev_nuevo.get(p["fa_id"], {})  # claves int
            prev = rev_prev.get(fa, {})            # claves str (del CSV)
            fil.writerow([p.get("posicion"), p.get("titulo", ""), p.get("anio", ""), fa,
                          nuevo.get("n_resultados", prev.get("n_resultados", "")),
                          nuevo.get("candidatos", prev.get("candidatos", ""))])
    print(f"Revisión manual: {ruta_rev}")

    activas = [p for p in peliculas if not p.get("descartada")]
    exactos = sum(1 for p in activas if p.get("tmdb_id"))
    sin_id = len(activas) - exactos
    avisos = sum(1 for p in activas if p.get("tmdb_aviso"))
    print(f"\nFIN: {len(activas)} series en el dataset ({exactos} con ID, {sin_id} sin resultado, "
          f"{avisos} con aviso de año)."
          + (f" Descartadas {len(descartadas)} temporadas duplicadas "
             f"(ver {DATOS / 'temporadas_descartadas.csv'})." if descartadas else "")
          + (f" Ver {DATOS / 'tmdb_revisar.csv'}" if revisados else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())