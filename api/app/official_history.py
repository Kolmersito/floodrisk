"""Historial oficial complementario (NOAA Storm Events + OpenFEMA).

Solo se usa para MOSTRAR el historial por condado. No alimenta la predicción,
no modifica la tabla `history` (la del dataset de entrenamiento) ni `predictions`.
Cada descarga queda guardada como una versión aparte en `official_history`.
"""
import csv
import io
import json
from collections import defaultdict
from datetime import datetime, timezone

from .database import connect

SCHEMA = """
CREATE TABLE IF NOT EXISTS official_history_versions (
 source_version TEXT PRIMARY KEY, retrieved_at TEXT NOT NULL, payload TEXT NOT NULL,
 is_active INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS official_history (
 source_version TEXT NOT NULL REFERENCES official_history_versions(source_version),
 county_fips TEXT NOT NULL, year INTEGER NOT NULL,
 noaa_event_count INTEGER CHECK(noaa_event_count IS NULL OR noaa_event_count >= 0),
 noaa_storm_event_count INTEGER,
 fema_declarations INTEGER, nfip_claims INTEGER, nfip_paid_usd REAL,
 is_partial INTEGER NOT NULL, data_through TEXT,
 PRIMARY KEY (source_version, county_fips, year)
);
"""

# Definiciones candidatas de "evento relacionado con inundaciones" (EVENT_TYPE de NOAA).
# El diccionario del dataset original no está en el repositorio, así que el comando
# elige la que mejor reproduce los conteos ya guardados en `history` (calibración).
BASE = {"Flood", "Flash Flood"}
COSTERA = BASE | {"Coastal Flood", "Lakeshore Flood"}
LLUVIA = COSTERA | {"Heavy Rain", "Storm Surge/Tide"}
AMPLIA = LLUVIA | {"Hurricane", "Hurricane (Typhoon)", "Tropical Storm", "Tropical Depression",
                   "Debris Flow", "Seiche"}
DEFINITIONS = {"base": BASE, "costera": COSTERA, "lluvia": LLUVIA, "amplia": AMPLIA}

FEMA_INCIDENT_TYPES = ["Flood", "Hurricane", "Severe Storm", "Coastal Storm", "Tropical Storm",
                       "Typhoon", "Mud/Landslide", "Dam/Levee Break"]


def ensure_schema(connection):
    connection.executescript(SCHEMA)


def county_fips_from_noaa(row):
    """FIPS de condado igual que en el proyecto: estado (2) + condado (3), solo CZ_TYPE='C'.

    Los eventos por zona (Z) o marinos (M) no tienen condado; no se reasignan.
    """
    if (row.get("CZ_TYPE") or "").strip().upper() != "C":
        return None
    try:
        state, county = int(row["STATE_FIPS"]), int(row["CZ_FIPS"])
    except (KeyError, TypeError, ValueError):
        return None
    if state <= 0 or county <= 0 or county >= 1000:
        return None
    return f"{state:02d}{county:03d}"


def aggregate_noaa_all_definitions(text, year):
    """Un solo recorrido del CSV para todas las definiciones candidatas."""
    by_def = {name: defaultdict(int) for name in DEFINITIONS}
    totals = defaultdict(int)
    seen, last = set(), None
    for row in csv.DictReader(io.StringIO(text)):
        event_id = row.get("EVENT_ID")
        if event_id in seen:
            continue
        seen.add(event_id)
        try:
            if int(row.get("YEAR") or year) != year:
                continue
        except ValueError:
            continue
        fips = county_fips_from_noaa(row)
        if fips is None:
            continue
        totals[fips] += 1
        event_type = (row.get("EVENT_TYPE") or "").strip()
        for name, types in DEFINITIONS.items():
            if event_type in types:
                by_def[name][fips] += 1
        ym, day = row.get("BEGIN_YEARMONTH", ""), row.get("BEGIN_DAY", "")
        if len(ym) == 6 and day.isdigit():
            stamp = f"{ym[:4]}-{ym[4:]}-{int(day):02d}"
            last = stamp if last is None or stamp > last else last
    return {"totals": dict(totals), "by_def": {k: dict(v) for k, v in by_def.items()}, "data_through": last}


def calibrate(noaa_by_year, reference):
    """Compara cada definición con los conteos del dataset (reference: {(fips, year): count}).

    Solo cuenta pares condado-año presentes en ambos lados. Devuelve métricas por definición.
    """
    results = {}
    for name in DEFINITIONS:
        compared = exact = 0
        abs_error = 0
        for year, data in noaa_by_year.items():
            totals, counts = data["totals"], data["by_def"][name]
            for fips in totals:
                key = (fips, year)
                if key not in reference:
                    continue
                value = counts.get(fips, 0)
                compared += 1
                exact += int(value == reference[key])
                abs_error += abs(value - reference[key])
        results[name] = {"pares_comparados": compared,
                         "coincidencia_exacta": round(exact / compared, 4) if compared else None,
                         "error_absoluto_medio": round(abs_error / compared, 3) if compared else None}
    return results


def choose_definition(calibration, fallback="amplia"):
    usable = {k: v for k, v in calibration.items() if v["pares_comparados"]}
    if not usable:
        return fallback
    return max(usable, key=lambda k: (usable[k]["coincidencia_exacta"], -usable[k]["error_absoluto_medio"]))


def aggregate_fema_declarations(records):
    """Declaraciones de desastre distintas por condado y año de inicio del incidente."""
    found = defaultdict(set)
    for r in records:
        state, county = str(r.get("fipsStateCode") or ""), str(r.get("fipsCountyCode") or "")
        begin = str(r.get("incidentBeginDate") or "")
        if not (state.isdigit() and county.isdigit() and len(begin) >= 4 and begin[:4].isdigit()):
            continue
        if int(county) == 0:  # declaración estatal, sin condado
            continue
        found[(f"{int(state):02d}{int(county):03d}", int(begin[:4]))].add(r.get("disasterNumber"))
    return {k: len(v) for k, v in found.items()}


def aggregate_nfip(records):
    out = defaultdict(lambda: [0, 0.0])
    for r in records:
        code, year = str(r.get("countyCode") or ""), r.get("yearOfLoss")
        if not code.isdigit() or year in (None, ""):
            continue
        key = (code.zfill(5), int(year))
        out[key][0] += 1
        out[key][1] += float(r.get("amountPaidOnBuildingClaim") or 0) + float(r.get("amountPaidOnContentsClaim") or 0)
    return {k: (v[0], round(v[1], 2)) for k, v in out.items()}


def build_rows(noaa_by_year, definition, fema, nfip, current_year, first_year, last_year):
    """Une fuentes por condado-año. Nunca crea filas (ni ceros) sin registro en alguna fuente."""
    rows = {}

    def row(fips, year):
        return rows.setdefault((fips, year), {"county_fips": fips, "year": year, "noaa_event_count": None,
                                              "noaa_storm_event_count": None, "fema_declarations": None,
                                              "nfip_claims": None, "nfip_paid_usd": None,
                                              "is_partial": int(year >= current_year),
                                              "data_through": None})

    for year, data in noaa_by_year.items():
        counts = data["by_def"][definition]
        for fips, total in data["totals"].items():
            r = row(fips, year)
            r["noaa_event_count"] = counts.get(fips, 0)  # el condado tuvo eventos NOAA ese año
            r["noaa_storm_event_count"] = total
            r["data_through"] = data["data_through"]
    if fema is not None:
        for (fips, year), n in fema.items():
            if first_year <= year <= last_year:
                row(fips, year)["fema_declarations"] = n
        # Si se consultó FEMA, la ausencia de declaración en un condado con fila es un 0 real.
        for r in rows.values():
            if r["fema_declarations"] is None:
                r["fema_declarations"] = 0
    if nfip is not None:
        for (fips, year), (claims, paid) in nfip.items():
            if first_year <= year <= last_year:
                r = row(fips, year)
                r["nfip_claims"], r["nfip_paid_usd"] = claims, paid
    return list(rows.values())


def save_version(rows, payload, activate=True, connection=None):
    own = connection is None
    connection = connection or connect()
    retrieved_at = payload.get("retrieved_at") or datetime.now(timezone.utc).isoformat()
    version = payload.get("source_version") or "oficial-" + retrieved_at[:19].replace(":", "").replace("-", "")
    payload = {**payload, "source_version": version, "retrieved_at": retrieved_at}
    try:
        with connection:
            ensure_schema(connection)
            connection.execute("INSERT OR REPLACE INTO official_history_versions VALUES (?,?,?,0)",
                               (version, retrieved_at, json.dumps(payload, ensure_ascii=False)))
            connection.execute("DELETE FROM official_history WHERE source_version=?", (version,))
            connection.executemany(
                "INSERT INTO official_history VALUES (:v,:county_fips,:year,:noaa_event_count,:noaa_storm_event_count,"
                ":fema_declarations,:nfip_claims,:nfip_paid_usd,:is_partial,:data_through)",
                [{**r, "v": version} for r in rows])
            if activate:
                connection.execute("UPDATE official_history_versions SET is_active = (source_version = ?)", (version,))
    finally:
        if own:
            connection.close()
    return version


def active_official_version(connection):
    ensure_schema(connection)
    row = connection.execute("SELECT * FROM official_history_versions WHERE is_active=1 "
                             "ORDER BY retrieved_at DESC LIMIT 1").fetchone()
    return dict(row) if row else None
