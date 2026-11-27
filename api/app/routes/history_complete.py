"""Historial completo por condado para mostrar en la web (no para el modelo).

Combina, año por año desde `desde`:
1. la tabla `history` del dataset de entrenamiento (filas no demo), y
2. la versión activa de `official_history` (NOAA/FEMA) para los años que el dataset no cubre.
Los años sin registro en ninguna fuente se devuelven con event_count = null, nunca con 0.
"""
import json
from fastapi import APIRouter, Path, Query
from ..database import connect
from ..official_history import active_official_version
from ..versions import active_version, version_policy

router = APIRouter()


@router.get("/history/{county_fips}/completo")
def complete_history(county_fips: str = Path(pattern=r"^\d{5}$"),
                     desde: int = Query(default=2005, ge=1950, le=2100),
                     target_year: int | None = Query(default=None, ge=2000, le=2100)):
    connection = connect()
    try:
        dataset = {r["year"]: r["event_count"] for r in connection.execute(
            "SELECT year, event_count FROM history WHERE county_fips=? AND is_demo=0 AND year>=?",
            (county_fips, desde))}
        global_last = connection.execute("SELECT MAX(year) FROM history WHERE is_demo=0").fetchone()[0]
        county_known = connection.execute("SELECT 1 FROM counties WHERE county_fips=?", (county_fips,)).fetchone() is not None
        version = active_official_version(connection)
        official = {}
        if version:
            official = {r["year"]: dict(r) for r in connection.execute(
                "SELECT * FROM official_history WHERE source_version=? AND county_fips=? AND year>=?",
                (version["source_version"], county_fips, desde))}
    finally:
        connection.close()

    model_version = active_version(target_year) if target_year else None
    policy = version_policy(model_version) if model_version else None
    quarantine = set()
    if policy:
        if county_fips not in policy["allowed_fips"]:
            dataset, official, county_known = {}, {}, False
        quarantine = {r["year"] for r in policy["quarantine_county_year"] if r["county_fips"] == county_fips}

    meta = json.loads(version["payload"]) if version else None
    # Años con archivo NOAA completo consultado: si el condado no aparece, NOAA no reportó eventos (0 real).
    noaa_years = {int(y) for y in (meta or {}).get("anios_noaa", [])} if county_known else set()
    last = max([*dataset, *official, global_last or desde - 1, desde - 1])
    if meta:
        last = max(last, int(meta.get("hasta", last)))
    entries = []
    for year in range(desde, last + 1):
        o = official.get(year, {})
        if year in quarantine:
            source, count = "cuarentena", None
        elif year in dataset:
            source, count = "dataset", dataset[year]
        elif o.get("noaa_event_count") is not None:
            source, count = "noaa_oficial", o["noaa_event_count"]
        elif year in noaa_years:
            source, count = "noaa_oficial", 0
        else:
            source, count = None, None
        entries.append({
            "year": year, "event_count": count, "source": source,
            "official_event_count": None if year in quarantine else o.get("noaa_event_count"),
            "sin_eventos_noaa": source == "noaa_oficial" and o.get("noaa_event_count") is None,
            "is_partial": bool(meta) and year >= int(meta["retrieved_at"][:4]) and source != "dataset",
            "data_through": o.get("data_through") or ((meta or {}).get("datos_noaa_hasta") or {}).get(str(year)),
            "fema_declarations": o.get("fema_declarations"),
            "nfip_claims": o.get("nfip_claims"), "nfip_paid_usd": o.get("nfip_paid_usd"),
        })
    return {
        "county_fips": county_fips, "desde": desde, "hasta": last, "entries": entries,
        "dataset_last_year": max(dataset) if dataset else None,
        "official": None if not meta else {
            "source_version": meta["source_version"], "retrieved_at": meta["retrieved_at"],
            "definicion": meta.get("definicion"), "tipos_evento_noaa": meta.get("tipos_evento_noaa"),
            "datos_noaa_hasta": meta.get("datos_noaa_hasta"), "fuentes": [f["nombre"] for f in meta.get("fuentes", [])],
            "calibracion": (meta.get("calibracion") or {}).get(meta.get("definicion")),
        },
    }
