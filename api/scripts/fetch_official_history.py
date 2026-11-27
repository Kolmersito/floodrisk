"""Descarga el historial oficial por condado (NOAA Storm Events + OpenFEMA) y lo guarda
como versión aparte en SQLite. No toca predicciones, la tabla `history` ni el entrenamiento.

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python -m api.scripts.fetch_official_history                 # 2005 hasta el año actual
    python -m api.scripts.fetch_official_history --desde 2005 --hasta 2026 --nfip
    python -m api.scripts.fetch_official_history --sin-fema --definicion amplia

Las descargas de NOAA se guardan en data/raw/oficial/ y se reutilizan si se repite el comando
(salvo el año en curso, que NOAA actualiza cada mes y siempre se vuelve a pedir).
"""
import argparse
import gzip
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from api.app.database import ROOT, connect, initialize
from api.app import official_history as oh

NOAA_DIR = "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
FEMA_DECL = "https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries"
FEMA_NFIP = "https://www.fema.gov/api/open/v2/FimaNfipClaims"
CACHE = ROOT / "data/raw/oficial"
HEADERS = {"User-Agent": "floodrisk-academic/1.0"}


def get(url, attempts=4, timeout=120):
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=timeout) as r:
                return r.read()
        except Exception as error:  # red inestable: reintento con espera creciente
            if attempt == attempts - 1:
                raise RuntimeError(f"No se pudo descargar {url}: {error}") from error
            time.sleep(2 ** attempt * 3)


def noaa_files():
    html = get(NOAA_DIR).decode("utf-8", "replace")
    latest = {}
    for name in set(re.findall(r"StormEvents_details-ftp_v1\.0_d(\d{4})_c(\d{8})\.csv\.gz", html)):
        year, created = int(name[0]), name[1]
        if year not in latest or created > latest[year]:
            latest[year] = created
    return {y: f"StormEvents_details-ftp_v1.0_d{y}_c{c}.csv.gz" for y, c in latest.items()}


def noaa_text(filename, current_year, year):
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / filename
    if not path.exists() or year >= current_year:
        for old in CACHE.glob(f"StormEvents_details-ftp_v1.0_d{year}_c*.csv.gz"):
            if old.name != filename:
                old.unlink()
        path.write_bytes(get(NOAA_DIR + filename, timeout=600))
    return gzip.decompress(path.read_bytes()).decode("latin-1")


def fema_pages(base, params, label):
    records, skip = [], 0
    while True:
        query = urllib.parse.urlencode({**params, "$top": 10000, "$skip": skip, "$format": "json"},
                                       quote_via=urllib.parse.quote, safe="$,'()")
        data = json.loads(get(f"{base}?{query}"))
        page = next((v for k, v in data.items() if isinstance(v, list)), [])
        records.extend(page)
        print(f"  {label}: {len(records):,} registros", flush=True)
        if len(page) < 10000:
            return records
        skip += 10000


def reference_counts(first_year, last_complete_year):
    connection = connect()
    try:
        rows = connection.execute("SELECT county_fips, year, event_count FROM history WHERE is_demo = 0 "
                                  "AND year BETWEEN ? AND ?", (first_year, last_complete_year)).fetchall()
        return {(r["county_fips"], r["year"]): r["event_count"] for r in rows}
    finally:
        connection.close()


def main(argv=None):
    now = datetime.now(timezone.utc)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--desde", type=int, default=2005)
    parser.add_argument("--hasta", type=int, default=now.year)
    parser.add_argument("--definicion", choices=["auto", *oh.DEFINITIONS], default="auto",
                        help="auto = la que mejor reproduce los conteos del dataset (recomendado)")
    parser.add_argument("--sin-fema", action="store_true", help="No consultar declaraciones de desastre FEMA")
    parser.add_argument("--nfip", action="store_true", help="Incluir reclamaciones NFIP (lento: >1 millón de filas)")
    parser.add_argument("--no-activar", action="store_true", help="Guardar sin activar la versión")
    args = parser.parse_args(argv)
    if not 1950 <= args.desde <= args.hasta <= now.year:
        parser.error("Rango de años inválido")
    initialize()

    print("NOAA Storm Events: buscando archivos…", flush=True)
    files = noaa_files()
    noaa, used, missing = {}, {}, []
    for year in range(args.desde, args.hasta + 1):
        if year not in files:
            missing.append(year)
            print(f"  {year}: NOAA aún no publica archivo (queda sin dato, no se rellena con ceros)")
            continue
        print(f"  {year}: {files[year]}", flush=True)
        noaa[year] = oh.aggregate_noaa_all_definitions(noaa_text(files[year], now.year, year), year)
        used[year] = files[year]

    reference = reference_counts(args.desde, now.year - 1)
    calibration = oh.calibrate({y: d for y, d in noaa.items() if y < now.year}, reference)
    definition = oh.choose_definition(calibration) if args.definicion == "auto" else args.definicion
    print("Calibración contra el dataset de entrenamiento (pares condado-año comunes):")
    for name, stats in calibration.items():
        mark = "  <- elegida" if name == definition else ""
        print(f"  {name:8s} coincidencia {stats['coincidencia_exacta']}  error medio {stats['error_absoluto_medio']}"
              f"  pares {stats['pares_comparados']:,}{mark}")

    fema = nfip = None
    sources = [{"nombre": "NOAA NCEI Storm Events Database", "url": NOAA_DIR, "archivos": used}]
    if not args.sin_fema:
        print("OpenFEMA Disaster Declarations Summaries…", flush=True)
        types = " or ".join(f"incidentType eq '{t}'" for t in oh.FEMA_INCIDENT_TYPES)
        records = fema_pages(FEMA_DECL, {
            "$select": "disasterNumber,fipsStateCode,fipsCountyCode,incidentType,incidentBeginDate",
            "$filter": f"incidentBeginDate ge '{args.desde}-01-01T00:00:00.000Z' and ({types})"}, "declaraciones")
        fema = oh.aggregate_fema_declarations(records)
        sources.append({"nombre": "OpenFEMA Disaster Declarations Summaries v2", "url": FEMA_DECL,
                        "tipos_incidente": oh.FEMA_INCIDENT_TYPES})
    if args.nfip:
        print("OpenFEMA FIMA NFIP Redacted Claims (puede tardar)…", flush=True)
        records = fema_pages(FEMA_NFIP, {
            "$select": "countyCode,yearOfLoss,amountPaidOnBuildingClaim,amountPaidOnContentsClaim",
            "$filter": f"yearOfLoss ge {args.desde}"}, "reclamaciones")
        nfip = oh.aggregate_nfip(records)
        sources.append({"nombre": "OpenFEMA FIMA NFIP Redacted Claims v2", "url": FEMA_NFIP})

    rows = oh.build_rows(noaa, definition, fema, nfip, now.year, args.desde, args.hasta)
    payload = {"retrieved_at": now.isoformat(), "desde": args.desde, "hasta": args.hasta,
               "anios_noaa": sorted(used), "anios_sin_archivo_noaa": missing,
               "definicion": definition, "tipos_evento_noaa": sorted(oh.DEFINITIONS[definition]),
               "calibracion": calibration, "fuentes": sources,
               "datos_noaa_hasta": {str(y): d["data_through"] for y, d in noaa.items()},
               "manejo_fips": "Estado (2 dígitos) + CZ_FIPS (3) solo para CZ_TYPE='C'; eventos por zona sin condado no se asignan.",
               "uso": "Solo visualización del historial; no alimenta predicciones ni entrenamiento."}
    version = oh.save_version(rows, payload, activate=not args.no_activar)
    print(f"Listo: versión {version} con {len(rows):,} filas condado-año"
          f"{'' if args.no_activar else ' (activa)'}. Recarga la web para verla.")
    print("Para el detalle al hacer clic en cada año: python -m api.scripts.build_history_details")
    return 0


if __name__ == "__main__":
    sys.exit(main())
