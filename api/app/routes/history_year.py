"""Detalle de un año del historial de un condado (lo que se ve al tocar una barra).

Solo lectura de archivos locales: funciona sin internet. No alimenta el modelo.
"""
import json
import re
from collections import Counter

from fastapi import APIRouter, HTTPException, Path, Query

from ..database import connect
from ..official_events import connect_detail, get_meta, load_county_year
from .history_complete import complete_history

router = APIRouter()
# "HURRICANE KATRINA EVACUATION" -> Hurricane Katrina ("TROPICAL STORMS MARCO AND LAURA" no aplica)
_FEMA_STORM = re.compile(r"^(HURRICANE|TROPICAL STORM|TROPICAL DEPRESSION) ([A-Z]{3,})\b")
MAX_EVENTS = 150


@router.get("/history/{county_fips}/anio/{year}")
def history_year(county_fips: str = Path(pattern=r"^\d{5}$"), year: int = Path(ge=1950, le=2100),
                 target_year: int | None = Query(default=None, ge=2000, le=2100)):
    bar = next((e for e in complete_history(county_fips, desde=year, target_year=target_year)["entries"]
                if e["year"] == year), None)
    if bar is None:
        raise HTTPException(404, "Año fuera del historial disponible.")
    connection = connect()
    try:
        county = connection.execute("SELECT name, state, state_code FROM counties WHERE county_fips=?",
                                    (county_fips,)).fetchone()
    finally:
        connection.close()

    excluded = bar["source"] == "cuarentena"
    detail = connect_detail()
    data, fema, meta, years_loaded = {"eventos": [], "episodios": {}, "otros": {}}, [], {}, set()
    if detail is not None:
        try:
            meta = get_meta(detail)
            years_loaded = {r[0] for r in detail.execute("SELECT year FROM anios")}
            if not excluded:
                data = load_county_year(detail, county_fips, year)
                fema = [{**dict(r), "programs": json.loads(r["programs"] or "[]")} for r in detail.execute(
                    "SELECT * FROM fema WHERE county_fips=? AND year=? ORDER BY incident_begin, disaster_number",
                    (county_fips, year))]
        finally:
            detail.close()

    events = data["eventos"]
    damages = [e["damage_property_usd"] for e in events if e["damage_property_usd"] is not None]
    crops = [e["damage_crops_usd"] for e in events if e["damage_crops_usd"] is not None]
    # Tormentas con nombre: por nombre, quedándose con la etiqueta más completa ("Hurricane Harvey").
    labels, weight = {}, Counter()
    fema_storms = [m.group(1).title() + " " + m.group(2).title() for m in
                   (_FEMA_STORM.match((f["title"] or "").upper()) for f in fema) if m]
    for label in [e["named_storm"] for e in events if e["named_storm"]] + fema_storms:
        name = label.split()[-1]
        weight[name] += 1
        if len(label) > len(labels.get(name, "")):
            labels[name] = label
    storms = [labels[n] for n, _ in weight.most_common()]
    biggest = max(events, key=lambda e: (e["damage_property_usd"] or 0, e["deaths"] or 0), default=None)
    if biggest and not (biggest["damage_property_usd"] or biggest["deaths"]):
        biggest = None
    shown = events[:MAX_EVENTS]
    episode_ids = {e["episode_id"] for e in shown if e["episode_id"]}
    return {
        "county_fips": county_fips, "year": year,
        "county": dict(county) if county else None,
        "bar": bar,
        "resumen": {
            "eventos_inundacion": len(events),
            "danos_propiedad_usd": sum(damages) if damages else None,
            "danos_cultivos_usd": sum(crops) if crops else None,
            "muertes": sum(e["deaths"] or 0 for e in events),
            "heridos": sum(e["injuries"] or 0 for e in events),
            "tipos": dict(Counter(e["event_type"] for e in events).most_common()),
            "meses": sorted({int(e["begin_at"][5:7]) for e in events if e["begin_at"]}),
            "tormentas_con_nombre": storms,
            "evento_mayor": None if biggest is None else {
                k: biggest[k] for k in ("event_id", "begin_at", "event_type", "damage_property_usd", "deaths",
                                        "named_storm")},
            "declaratorias_fema": len(fema),
        },
        "eventos": shown, "eventos_omitidos": len(events) - len(shown),
        "episodios": {k: v for k, v in data["episodios"].items() if k in episode_ids},
        "otros_eventos": data["otros"],
        "fema": fema,
        "nfip": None if bar.get("nfip_claims") is None else {"reclamaciones": bar["nfip_claims"],
                                                             "pagado_usd": bar["nfip_paid_usd"]},
        "disponible": {"detalle_noaa": year in years_loaded, "fema": bool(meta.get("fema_consultado"))},
        "fuente_version": meta.get("source_version"),
    }
