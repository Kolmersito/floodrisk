"""Rellena los condados que el dataset de entrenamiento no incluía, con datos oficiales de NOAA.

Uso (después de ``python -m api.scripts.fetch_official_history``, que deja los CSV de NOAA en
``data/raw/oficial``)::

    python -m api.scripts.fill_missing_counties

Qué hace:
1. Crea una nueva versión del historial oficial en la que Alaska y Connecticut se reasignan a los
   boroughs y regiones del Census 2025 (por coordenadas del evento o, si no hay, por la tabla
   ``ml/config/cruce_zonas_ak_ct.json``). El resto de estados queda igual. La activa.
2. Calcula la "referencia histórica" (frecuencia de años con evento) para cada condado del mapa
   sin predicción del modelo y la guarda en ``historical_reference``.
3. Mide qué tan bien funciona esa referencia en años ya observados y lo guarda junto a ella.

No toca ``predictions``, ``history`` ni las métricas del modelo. Hace copia de la base antes.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from api.app import gap_fill as gf
from api.app import official_history as oh
from api.app.database import ROOT, connect, initialize

RAW_DIR = ROOT / "data/raw/oficial"
GEO_PATH = ROOT / "data/geographic/counties_2025.geojson"
CROSSWALK_PATH = ROOT / "ml/config/cruce_zonas_ak_ct.json"


def noaa_files(directory: Path):
    found = {}
    for path in sorted(directory.glob("StormEvents_details-ftp_v1.0_d*_c*.csv.gz")):
        year = int(path.name.split("_v1.0_d")[1][:4])
        found[year] = path  # el último (más reciente) gana
    return found


def reassign(files, first_year, last_year, definition_types, locator, crosswalk, valid_fips):
    totals, floods = defaultdict(int), defaultdict(int)
    stats = defaultdict(int)
    for year in range(first_year, last_year + 1):
        if year not in files:
            continue
        seen = set()
        with gzip.open(files[year], "rt", encoding="utf-8", errors="replace", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("STATE_FIPS", "").strip() not in ("2", "02", "9", "09"):
                    continue
                if row["EVENT_ID"] in seen or int(row.get("YEAR") or year) != year:
                    continue
                seen.add(row["EVENT_ID"])
                if (row.get("CZ_TYPE") or "").strip().upper() == "M":
                    continue  # marinos: fuera de tierra
                targets, method = gf.assign_event(row, locator, crosswalk, valid_fips)
                is_flood = (row.get("EVENT_TYPE") or "").strip() in definition_types
                if is_flood:
                    stats[f"{row['STATE_FIPS'].zfill(2)}:{method}"] += 1
                for fips in targets:
                    totals[(fips, year)] += 1
                    if is_flood:
                        floods[(fips, year)] += 1
    return totals, floods, dict(sorted(stats.items()))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--carpeta", type=Path, default=RAW_DIR, help="Carpeta con los CSV.gz de NOAA Storm Events")
    parser.add_argument("--no-activar", action="store_true")
    args = parser.parse_args(argv)
    initialize()
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%d-%H%M%S")

    connection = connect()
    db_file = Path(connection.execute("PRAGMA database_list").fetchone()["file"])
    connection.close()
    backup = db_file.with_name(f"{db_file.stem}.before-relleno-{stamp}.db")
    shutil.copy2(db_file, backup)
    print(f"Copia de seguridad: {backup.name}")

    connection = connect()
    active = oh.active_official_version(connection)
    if not active:
        print("No hay historial oficial activo. Ejecuta antes: python -m api.scripts.fetch_official_history")
        return 1
    base_payload = json.loads(active["payload"])
    base_version = base_payload.get("base_version") or active["source_version"]
    definition = base_payload["definicion"]
    types = oh.DEFINITIONS[definition]
    old_rows = [dict(r) for r in connection.execute(
        "SELECT county_fips,year,noaa_event_count,noaa_storm_event_count,fema_declarations,nfip_claims,"
        "nfip_paid_usd,is_partial,data_through FROM official_history WHERE source_version=?",
        (active["source_version"],))]
    first_year, last_year = min(r["year"] for r in old_rows), max(r["year"] for r in old_rows)

    geo = json.loads(GEO_PATH.read_text(encoding="utf-8"))
    valid_fips = {f["properties"]["county_fips"] for f in geo["features"]}
    crosswalk = json.loads(CROSSWALK_PATH.read_text(encoding="utf-8"))["zonas"]
    locator = gf.CountyLocator(geo["features"])
    files = noaa_files(args.carpeta)
    missing = [y for y in range(first_year, last_year + 1) if y not in files]
    if missing:
        print(f"Faltan archivos NOAA en {args.carpeta} para: {missing}")
        return 1

    # 1) Historial oficial con AK y CT reasignados ------------------------------------------
    print("Reasignando eventos NOAA de Alaska y Connecticut…", flush=True)
    totals, floods, stats = reassign(files, first_year, last_year, types, locator, crosswalk, valid_fips)
    fema_queried = any("FEMA" in s.get("nombre", "") and "Declarations" in s.get("nombre", "")
                       for s in base_payload.get("fuentes", []))
    kept = [r for r in old_rows if r["county_fips"][:2] not in gf.REASSIGNED_STATES]
    old_by_key = {(r["county_fips"], r["year"]): r for r in old_rows}
    year_info = {}
    for r in old_rows:
        year_info.setdefault(r["year"], (r["is_partial"], r["data_through"]))
    new_rows = []
    for (fips, year), total in sorted(totals.items()):
        previous = old_by_key.get((fips, year)) if fips.startswith("02") else None
        partial, through = year_info.get(year, (int(year >= now.year), None))
        new_rows.append({"county_fips": fips, "year": year, "noaa_event_count": floods.get((fips, year), 0),
                         "noaa_storm_event_count": total,
                         "fema_declarations": (previous or {}).get("fema_declarations",
                                                                     0 if fema_queried and fips.startswith("02") else None),
                         "nfip_claims": None, "nfip_paid_usd": None, "is_partial": partial, "data_through": through})
    # FEMA usa FIPS reales de borough en Alaska: conservar declaraciones de años sin evento NOAA.
    have = {(r["county_fips"], r["year"]) for r in new_rows}
    for r in old_rows:
        key = (r["county_fips"], r["year"])
        if r["county_fips"].startswith("02") and r["county_fips"] in valid_fips and key not in have and r["fema_declarations"]:
            new_rows.append({**r, "noaa_event_count": None, "noaa_storm_event_count": None})
    rows = kept + new_rows
    version = f"{base_version}-geo2025"
    payload = {**base_payload, "source_version": version, "base_version": base_version,
               "retrieved_at": now.isoformat(),
               "manejo_fips": base_payload.get("manejo_fips", "") + " Alaska y Connecticut: reasignados a Census 2025 "
                              "por coordenadas del evento o, sin coordenadas, por ml/config/cruce_zonas_ak_ct.json.",
               "reasignacion_ak_ct": {"eventos_por_metodo": stats, "cruce": "ml/config/cruce_zonas_ak_ct.json",
                                      "filas_ak_ct_antes": len(old_rows) - len(kept), "filas_ak_ct_despues": len(new_rows)}}
    oh.save_version(rows, payload, activate=not args.no_activar, connection=connection)
    print(f"  Historial oficial {version}: {len(rows):,} filas condado-año ({'activa' if not args.no_activar else 'sin activar'})")
    for key, value in stats.items():
        print(f"    eventos de inundación {key}: {value}")

    # 2) Referencia histórica para condados sin predicción del modelo -------------------------
    counts = defaultdict(dict)
    for r in rows:
        if r["noaa_event_count"] is not None:
            counts[r["county_fips"]][r["year"]] = r["noaa_event_count"]
    complete_last = max(y for y, (partial, _) in year_info.items() if not partial)
    reference_rows, summary = [], {}
    targets = connection.execute("SELECT target_year, model_version FROM active_versions").fetchall()
    model_fips_by_year = {}
    for target in targets:
        model_rows = connection.execute("SELECT county_fips,payload FROM predictions WHERE target_year=? AND model_version=?",
                                        (target["target_year"], target["model_version"])).fetchall()
        model_fips = {r["county_fips"] for r in model_rows}
        model_fips_by_year[target["target_year"]] = model_fips
        horizon = next((json.loads(r["payload"]).get("horizon_years") for r in model_rows), None) or 2
        base_year = min(target["target_year"] - horizon, complete_last)
        gaps = sorted(valid_fips - model_fips)
        for fips in gaps:
            k, n, p = gf.historical_frequency(counts.get(fips, {}), gf.FIRST_YEAR, base_year)
            reference_rows.append((fips, target["target_year"], gf.REFERENCE_VERSION, json.dumps(
                gf.reference_payload(fips, target["target_year"], horizon, k, n, p, gf.FIRST_YEAR, base_year,
                                     version, now.isoformat().replace("+00:00", "Z")), ensure_ascii=False)))
        summary[str(target["target_year"])] = {"condados": len(gaps), "anio_base": base_year, "horizonte": horizon}

    # 3) Validación retrospectiva de la referencia (años ya observados) -----------------------
    validation = []
    horizon = 2
    for target_year in range(gf.FIRST_YEAR + 10, complete_last + 1):
        base_year = target_year - horizon
        for group, fips_set in (("condados_con_modelo", next(iter(model_fips_by_year.values()), set())),
                                ("condados_sin_modelo", valid_fips - next(iter(model_fips_by_year.values()), set()))):
            scores, labels = [], []
            for fips in sorted(fips_set):
                scores.append(gf.historical_frequency(counts.get(fips, {}), gf.FIRST_YEAR, base_year)[2])
                labels.append(int((counts.get(fips, {}).get(target_year) or 0) > 0))
            rate = sum(labels) / len(labels)
            validation.append({"anio_objetivo": target_year, "grupo": group, "n": len(labels),
                               "tasa_eventos": round(rate, 4),
                               "roc_auc": round(gf.auc(scores, labels), 4) if gf.auc(scores, labels) is not None else None,
                               "brier": round(gf.brier(scores, labels), 4),
                               "brier_tasa_constante": round(gf.brier([rate] * len(labels), labels), 4)})
    method_payload = {"method_version": gf.REFERENCE_VERSION, "fuente": version,
                      "formula": "(años con evento + 1) / (años observados + 2)", "desde": gf.FIRST_YEAR,
                      "objetivos": summary, "validacion": validation,
                      "nota": "No es el modelo entrenado. Solo para condados del mapa sin predicción del modelo."}
    with connection:
        connection.execute("DELETE FROM historical_reference WHERE method_version=?", (gf.REFERENCE_VERSION,))
        connection.executemany("INSERT INTO historical_reference VALUES (?,?,?,?)", reference_rows)
        connection.execute("INSERT OR REPLACE INTO historical_reference_versions VALUES (?,?,?)",
                           (gf.REFERENCE_VERSION, now.isoformat(), json.dumps(method_payload, ensure_ascii=False)))
    connection.close()
    print(f"Referencia histórica: {len(reference_rows)} condados-año guardados ({summary})")
    print("Validación retrospectiva (horizonte 2 años):")
    for v in validation:
        if v["anio_objetivo"] >= complete_last - 2:
            print(f"  {v['anio_objetivo']} {v['grupo']:20s} n={v['n']:5d} AUC={v['roc_auc']} Brier={v['brier']}"
                  f" (constante {v['brier_tasa_constante']})")
    print("Para el detalle por año de los condados reasignados: python -m api.scripts.build_history_details")
    return 0


if __name__ == "__main__":
    sys.exit(main())
