"""Detalle por condado y año para el historial (lo que se ve al hacer clic en una barra).

Solo para MOSTRAR en la web. No alimenta el modelo, no cambia `history`, `predictions`
ni las métricas.

Se guarda en un archivo SQLite APARTE y comprimido (storage/historial_detalle.db, ~20-30 MB)
para que la base principal siga pequeña y la app se pueda subir a un host. Todo queda local:
durante la presentación no hace falta internet.

Fuentes:
- NOAA NCEI Storm Events (archivos ya descargados en data/raw/oficial/): cada evento de
  inundación con fecha, tipo, daños, víctimas y narrativa original (en inglés).
- OpenFEMA Disaster Declarations Summaries: declaratorias con su nombre (p. ej. HURRICANE HARVEY).
"""
import csv
import io
import json
import os
import re
import sqlite3
import zlib
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from .database import ROOT

DEFAULT_PATH = "storage/historial_detalle.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- Un registro comprimido por condado con todos sus años: comprime mucho mejor que por año.
CREATE TABLE IF NOT EXISTS detalle (county_fips TEXT PRIMARY KEY, payload BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS anios (year INTEGER PRIMARY KEY, eventos INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS fema (
 disaster_number INTEGER NOT NULL, county_fips TEXT NOT NULL, year INTEGER NOT NULL,
 declaration_type TEXT, title TEXT, incident_type TEXT, declaration_date TEXT,
 incident_begin TEXT, incident_end TEXT, designated_area TEXT, programs TEXT,
 PRIMARY KEY (disaster_number, county_fips)
);
CREATE INDEX IF NOT EXISTS ix_fema_cy ON fema(county_fips, year);
"""

NARRATIVE_MAX = 1200
_UNITS = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}
_STORM = re.compile(r"\b(?:Hurricane|Tropical Storm|Tropical Depression|Post-Tropical Cyclone|"
                    r"Tropical Cyclone|[Rr]emnants of(?: Hurricane| Tropical Storm)?)\s+([A-Z][a-z]{2,})\b")
_LANDFALL = re.compile(r"\b([A-Z][a-z]{2,}) (?:made landfall|moved inland)")
_NOT_NAMES = {"The", "This", "Storm", "Depression", "Season", "Warning", "Watch", "Center", "Hurricane",
              "Tropical", "Remnants", "Southeast", "Northeast", "Southwest", "Northwest", "Texas", "Louisiana",
              "Florida", "Gulf", "Mexico", "Atlantic", "Pacific", "Rains", "Rain", "Its", "Which", "That"}


def detail_path():
    path = Path(os.environ.get("FLOODRISK_DETAIL_DB", DEFAULT_PATH))
    return path if path.is_absolute() else ROOT / path


def connect_detail(path=None, create=False):
    """Conexión al archivo de detalle, o None si aún no existe (la web sigue funcionando sin él)."""
    path = Path(path) if path else detail_path()
    if not create and not path.exists():
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    if create:
        connection.executescript(SCHEMA)
    return connection


def pack(data):
    return zlib.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)


def unpack(blob):
    return json.loads(zlib.decompress(blob).decode("utf-8"))


def parse_damage(text):
    """'10.00B' -> 1e10, '500.00K' -> 5e5, '' -> None (NOAA no estimó)."""
    text = (text or "").strip().upper()
    if not text:
        return None
    unit = _UNITS.get(text[-1])
    try:
        return float(text[:-1] or 1) * unit if unit else float(text)
    except ValueError:
        return None


def parse_noaa_datetime(text):
    """'26-AUG-17 21:45:00' -> '2017-08-26T21:45'."""
    try:
        return datetime.strptime((text or "").strip(), "%d-%b-%y %H:%M:%S").strftime("%Y-%m-%dT%H:%M")
    except ValueError:
        return None


def named_storm(*texts):
    for text in texts:
        for pattern in (_STORM, _LANDFALL):
            for name in pattern.findall(text or ""):
                if name not in _NOT_NAMES:
                    return name
    return None


def storm_label(name, *texts):
    """'Harvey' -> 'Hurricane Harvey' si el texto lo dice; si no, solo el nombre."""
    if not name:
        return None
    text = " ".join(t or "" for t in texts)
    match = re.search(rf"(Hurricane|Tropical Storm|Tropical Depression|Post-Tropical Cyclone) {name}\b", text)
    if match:
        return f"{match.group(1)} {name}"
    if re.search(rf"{name} made landfall as a (?:major |strong )?(?:category \w+ )?hurricane", text, re.I):
        return f"Hurricane {name}"
    return name


def _storm_name_lead(text):
    """Solo si la narrativa del episodio nombra la tormenta al inicio (es la causa, no una referencia)."""
    match = _STORM.search((text or "")[:200])
    return match.group(1) if match and match.group(1) not in _NOT_NAMES else None


def _int(value):
    try:
        return int(value or 0)
    except ValueError:
        return 0


def _short(text):
    text = (text or "").strip()
    return text if len(text) <= NARRATIVE_MAX else text[:NARRATIVE_MAX].rsplit(" ", 1)[0] + " […]"


def extract_noaa_details(text, year, flood_types, assign=None):
    """Devuelve {fips: {"eventos": [...], "episodios": {...}, "otros": {tipo: n}}} para un año.

    ``assign(row) -> [fips, ...]`` permite reubicar eventos (Alaska y Connecticut, ver gap_fill);
    sin él se usa el FIPS de NOAA tal cual (solo CZ_TYPE='C').
    """
    from .official_history import county_fips_from_noaa
    if assign is None:
        def assign(row):
            fips = county_fips_from_noaa(row)
            return [fips] if fips else []
    out = defaultdict(lambda: {"eventos": [], "episodios": {}, "otros": Counter()})
    seen = set()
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
        targets = assign(row)
        if not targets:
            continue
        event_type = (row.get("EVENT_TYPE") or "").strip()
        if event_type not in flood_types:
            for fips in targets:
                out[fips]["otros"][event_type] += 1
            continue
        episode_text = (row.get("EPISODE_NARRATIVE") or "").strip()
        event_text = (row.get("EVENT_NARRATIVE") or "").strip()
        episode_id = (row.get("EPISODE_ID") or "").strip() or None
        if episode_id and episode_text:
            for fips in targets:
                out[fips]["episodios"][episode_id] = _short(episode_text)
        cause = (row.get("FLOOD_CAUSE") or "").strip() or None
        # Conservador: las narrativas citan tormentas pasadas ("como Allison en 2001").
        storm = (named_storm(episode_text, event_text)
                 if "tropical" in (cause or "").lower() or event_type == "Storm Surge/Tide"
                 else _storm_name_lead(episode_text))
        storm = storm_label(storm, episode_text, event_text)
        event = {
            "event_id": event_id, "episode_id": episode_id, "event_type": event_type,
            "begin_at": parse_noaa_datetime(row.get("BEGIN_DATE_TIME")),
            "end_at": parse_noaa_datetime(row.get("END_DATE_TIME")),
            "damage_property_usd": parse_damage(row.get("DAMAGE_PROPERTY")),
            "damage_crops_usd": parse_damage(row.get("DAMAGE_CROPS")),
            "deaths": _int(row.get("DEATHS_DIRECT")) + _int(row.get("DEATHS_INDIRECT")),
            "injuries": _int(row.get("INJURIES_DIRECT")) + _int(row.get("INJURIES_INDIRECT")),
            "flood_cause": cause, "named_storm": storm,
            "place": (row.get("BEGIN_LOCATION") or "").strip().title() or None,
            "narrative": _short(event_text) or None,
        }
        for fips in targets:
            out[fips]["eventos"].append(dict(event))
    for item in out.values():
        item["eventos"].sort(key=lambda e: (e["begin_at"] or "", e["event_id"]))
        item["otros"] = dict(item["otros"].most_common())
    return dict(out)


def save_noaa(connection, by_county_year, year_totals):
    """by_county_year: {fips: {year: datos}}; year_totals: {year: eventos}."""
    with connection:
        connection.execute("DELETE FROM detalle")
        connection.execute("DELETE FROM anios")
        connection.executemany("INSERT INTO detalle VALUES (?,?)",
                               [(fips, pack({str(y): d for y, d in years.items()}))
                                for fips, years in by_county_year.items()])
        connection.executemany("INSERT INTO anios VALUES (?,?)", list(year_totals.items()))


def load_county_year(connection, county_fips, year):
    row = connection.execute("SELECT payload FROM detalle WHERE county_fips=?", (county_fips,)).fetchone()
    empty = {"eventos": [], "episodios": {}, "otros": {}}
    return unpack(row["payload"]).get(str(year), empty) if row else empty


def set_meta(connection, **values):
    with connection:
        connection.executemany("INSERT OR REPLACE INTO meta VALUES (?,?)",
                               [(k, json.dumps(v, ensure_ascii=False)) for k, v in values.items()])


def get_meta(connection):
    return {r["key"]: json.loads(r["value"]) for r in connection.execute("SELECT key, value FROM meta")}


def fema_declaration_rows(records):
    rows = {}
    for r in records:
        state, county = str(r.get("fipsStateCode") or ""), str(r.get("fipsCountyCode") or "")
        begin = str(r.get("incidentBeginDate") or "")
        if not (state.isdigit() and county.isdigit() and begin[:4].isdigit()) or int(county) == 0:
            continue
        fips = f"{int(state):02d}{int(county):03d}"
        programs = sorted({name for key, name in (("ihProgramDeclared", "Asistencia individual"),
                                                  ("iaProgramDeclared", "Asistencia individual"),
                                                  ("paProgramDeclared", "Asistencia pública"),
                                                  ("hmProgramDeclared", "Mitigación")) if r.get(key)})
        rows[(r.get("disasterNumber"), fips)] = {
            "disaster_number": r.get("disasterNumber"), "county_fips": fips, "year": int(begin[:4]),
            "declaration_type": r.get("declarationType"), "title": (r.get("declarationTitle") or "").strip(),
            "incident_type": r.get("incidentType"), "declaration_date": (r.get("declarationDate") or "")[:10] or None,
            "incident_begin": begin[:10], "incident_end": (r.get("incidentEndDate") or "")[:10] or None,
            "designated_area": r.get("designatedArea"), "programs": json.dumps(programs, ensure_ascii=False),
        }
    return list(rows.values())


def save_fema_declarations(connection, rows):
    with connection:
        connection.execute("DELETE FROM fema")
        connection.executemany(
            "INSERT OR REPLACE INTO fema VALUES (:disaster_number,:county_fips,:year,:declaration_type,:title,"
            ":incident_type,:declaration_date,:incident_begin,:incident_end,:designated_area,:programs)", rows)


def save_nfip(connection, version, nfip):
    """Reclamaciones NFIP (agregadas, pocas filas) en official_history de la base principal."""
    with connection:
        for (fips, year), (claims, paid) in nfip.items():
            updated = connection.execute(
                "UPDATE official_history SET nfip_claims=?, nfip_paid_usd=? WHERE source_version=? "
                "AND county_fips=? AND year=?", (claims, paid, version, fips, year)).rowcount
            if not updated:
                connection.execute("INSERT INTO official_history VALUES (?,?,?,NULL,NULL,NULL,?,?,?,NULL)",
                                   (version, fips, year, claims, paid, int(year >= datetime.now().year)))
