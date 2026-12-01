"""Prepara el detalle por año que se ve al hacer clic en una barra del historial.

Uso (desde la carpeta raíz del proyecto, con el venv activo):
    python -m api.scripts.build_history_details              # NOAA (sin internet) + FEMA (con internet)
    python -m api.scripts.build_history_details --sin-internet
    python -m api.scripts.build_history_details --solo-fema   # solo actualizar declaratorias FEMA
    python -m api.scripts.build_history_details --nfip        # además reclamaciones NFIP (lento)

NOAA se lee de los archivos ya descargados en data/raw/oficial/ (los deja
`fetch_official_history`), así que esa parte no necesita internet. FEMA y NFIP sí.
El resultado es storage/historial_detalle.db (comprimido, ~20-30 MB): súbelo junto con
storage/floodrisk.db al host. No toca el modelo, la tabla `history`, las predicciones ni las métricas.
"""
import argparse
import gzip
import json
import os
import shutil
import sys
from datetime import datetime, timezone

from api.app.database import connect, initialize
from api.app import official_events as oe
from api.app import official_history as oh

FEMA_SELECT = ("disasterNumber,declarationType,declarationTitle,incidentType,declarationDate,incidentBeginDate,"
               "incidentEndDate,fipsStateCode,fipsCountyCode,designatedArea,ihProgramDeclared,iaProgramDeclared,"
               "paProgramDeclared,hmProgramDeclared")


def reassigner():
    """Misma reubicación de Alaska y Connecticut que api.scripts.fill_missing_counties."""
    from api.app import gap_fill as gf
    from api.scripts.fill_missing_counties import CROSSWALK_PATH, GEO_PATH
    geo = json.loads(GEO_PATH.read_text(encoding="utf-8"))
    valid = {f["properties"]["county_fips"] for f in geo["features"]}
    crosswalk = json.loads(CROSSWALK_PATH.read_text(encoding="utf-8"))["zonas"]
    locator = gf.CountyLocator(geo["features"])

    def assign(row):
        state = (row.get("STATE_FIPS") or "").strip().zfill(2)
        if state in gf.REASSIGNED_STATES:
            if (row.get("CZ_TYPE") or "").strip().upper() == "M":
                return []
            return gf.assign_event(row, locator, crosswalk, valid)[0]
        fips = oh.county_fips_from_noaa(row)
        return [fips] if fips else []
    return assign


def build_noaa(detail, payload):
    from api.scripts.fetch_official_history import CACHE
    flood_types = set(payload.get("tipos_evento_noaa") or oh.DEFINITIONS[payload.get("definicion") or "lluvia"])
    files = (payload.get("fuentes") or [{}])[0].get("archivos") or {}
    by_county_year, year_totals = {}, {}
    assign = reassigner() if payload.get("reasignacion_ak_ct") else None
    for year in sorted(int(y) for y in files):
        path = CACHE / files[str(year)]
        if not path.exists():
            candidates = sorted(CACHE.glob(f"StormEvents_details-ftp_v1.0_d{year}_c*.csv.gz"))
            if not candidates:
                print(f"  {year}: falta el archivo NOAA en {CACHE} (ejecuta fetch_official_history)")
                continue
            path = candidates[-1]
        by_county = oe.extract_noaa_details(gzip.decompress(path.read_bytes()).decode("latin-1"), year, flood_types, assign)
        for fips, data in by_county.items():
            by_county_year.setdefault(fips, {})[year] = data
        year_totals[year] = sum(len(d["eventos"]) for d in by_county.values())
        print(f"  {year}: {year_totals[year]:,} eventos de inundación", flush=True)
    oe.save_noaa(detail, by_county_year, year_totals)
    return sum(year_totals.values())


def build_fema(detail, payload, nfip, main):
    from api.scripts.fetch_official_history import FEMA_DECL, FEMA_NFIP, fema_pages
    print("OpenFEMA declaratorias con nombre…", flush=True)
    types = " or ".join(f"incidentType eq '{t}'" for t in oh.FEMA_INCIDENT_TYPES)
    records = fema_pages(FEMA_DECL, {"$select": FEMA_SELECT, "$filter":
                                     f"incidentBeginDate ge '{payload.get('desde', 2005)}-01-01T00:00:00.000Z'"
                                     f" and ({types})"}, "declaratorias")
    rows = oe.fema_declaration_rows(records)
    oe.save_fema_declarations(detail, rows)
    oe.set_meta(detail, fema_consultado=datetime.now(timezone.utc).isoformat())
    print(f"  {len(rows):,} declaratorias por condado guardadas")
    if nfip:
        print("OpenFEMA NFIP (puede tardar varios minutos)…", flush=True)
        claims = fema_pages(FEMA_NFIP, {
            "$select": "countyCode,yearOfLoss,amountPaidOnBuildingClaim,amountPaidOnContentsClaim",
            "$filter": f"yearOfLoss ge {payload.get('desde', 2005)}"}, "reclamaciones")
        oe.save_nfip(main, payload["source_version"], oh.aggregate_nfip(claims))
        print("  NFIP guardado en la base principal (agregado por condado y año)")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sin-internet", action="store_true", help="Solo NOAA desde los archivos locales")
    parser.add_argument("--solo-fema", action="store_true", help="No rehacer NOAA; solo FEMA (y NFIP si se pide)")
    parser.add_argument("--nfip", action="store_true", help="Añadir reclamaciones NFIP (OpenFEMA, >1 millón de filas)")
    parser.add_argument("--conservar-fema", action="store_true",
                        help="Rehacer solo NOAA y conservar el detalle FEMA ya guardado (sin internet)")
    args = parser.parse_args(argv)
    if args.conservar_fema:
        args.sin_internet = True
    initialize()
    main_db = connect()
    try:
        oh.ensure_schema(main_db)
        active = oh.active_official_version(main_db)
        if not active:
            print("No hay historial oficial activo. Ejecuta antes: python -m api.scripts.fetch_official_history")
            return 1
        payload = json.loads(active["payload"])
        final = oe.detail_path()
        # Se construye en un archivo temporal y se reemplaza al final: la API nunca ve un archivo a medias.
        temp = final.with_suffix(".tmp.db")
        if temp.exists():
            temp.unlink()
        if (args.solo_fema or args.conservar_fema) and final.exists():
            shutil.copyfile(final, temp)
        detail = oe.connect_detail(temp, create=True)
        try:
            print(f"Versión oficial activa: {active['source_version']}")
            if not args.solo_fema:
                print("NOAA Storm Events (archivos locales, sin internet)…", flush=True)
                total = build_noaa(detail, payload)
                oe.set_meta(detail, source_version=active["source_version"], definicion=payload.get("definicion"),
                            tipos_evento_noaa=payload.get("tipos_evento_noaa"),
                            datos_noaa_hasta=payload.get("datos_noaa_hasta"), eventos=total,
                            generado=datetime.now(timezone.utc).isoformat())
                print(f"  Total: {total:,} eventos")
            if not args.sin_internet:
                try:
                    build_fema(detail, payload, args.nfip, main_db)
                except RuntimeError as error:
                    print(f"Aviso: no se pudo consultar FEMA ({error}). El detalle NOAA sí quedó guardado.")
            detail.execute("VACUUM")
        finally:
            detail.close()
        os.replace(temp, final)
        print(f"Listo: {final} ({final.stat().st_size / 1e6:.1f} MB). Recarga la web y toca una barra del historial.")
        return 0
    finally:
        main_db.close()


if __name__ == "__main__":
    sys.exit(main())
