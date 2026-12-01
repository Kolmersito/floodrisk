"""Relleno de condados sin predicción del modelo con datos oficiales de NOAA.

Dos piezas, ambas SOLO para los condados que el dataset de entrenamiento no incluía:

1. Reasignación geográfica de Alaska y Connecticut. NOAA registra Alaska por zonas de
   pronóstico (sus números no son FIPS de borough) y Connecticut con los 8 condados
   históricos, mientras que el mapa usa los 9 regiones de planeación del Census 2025.
   Cada evento se ubica por sus coordenadas (punto dentro del polígono Census 2025) y,
   si no trae coordenadas, por la tabla manual ``ml/config/cruce_zonas_ak_ct.json``.

2. Referencia histórica: probabilidad de al menos un evento en el año objetivo
   estimada como frecuencia de años con evento (con suavizado de Laplace) en los años
   completos disponibles hasta el año base. NO es el modelo entrenado: no se mezcla con
   sus métricas y la interfaz la muestra marcada aparte.
"""
from __future__ import annotations

import math

REFERENCE_VERSION = "referencia-historica-noaa-v1"
REASSIGNED_STATES = ("02", "09")
FIRST_YEAR = 2005


# ---------------------------------------------------------------- geometría

def _rings(geometry):
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"]]
    if geometry["type"] == "MultiPolygon":
        return geometry["coordinates"]
    return []


def _inside_ring(x, y, ring):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


class CountyLocator:
    """Punto -> FIPS Census 2025 para un conjunto de estados (rayo par/impar, sin dependencias)."""

    def __init__(self, features, states=REASSIGNED_STATES, max_snap_degrees=0.25):
        self.max_snap = max_snap_degrees
        self.shapes = []
        for feature in features:
            fips = feature["properties"]["county_fips"]
            if fips[:2] not in states or not feature.get("geometry"):
                continue
            polygons = _rings(feature["geometry"])
            points = [p for poly in polygons for ring in poly for p in ring]
            if not points:
                continue
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            self.shapes.append((fips, polygons, (min(xs), min(ys), max(xs), max(ys)), points))

    @staticmethod
    def _norm_lon(lon):
        return lon - 360 if lon > 180 else lon

    def locate(self, lat, lon, state):
        """FIPS que contiene el punto; si cae justo fuera (costa simplificada), el más cercano a ≤0.25°."""
        lon = self._norm_lon(lon)
        candidates = [s for s in self.shapes if s[0][:2] == state]
        for fips, polygons, (x0, y0, x1, y1), _ in candidates:
            if not (x0 <= lon <= x1 and y0 <= lat <= y1):
                continue
            for poly in polygons:
                if _inside_ring(lon, lat, poly[0]) and not any(_inside_ring(lon, lat, hole) for hole in poly[1:]):
                    return fips, "coordenadas"
        best, best_d = None, None
        for fips, _, _, points in candidates:
            for px, py in points[::3]:
                d = (px - lon) ** 2 + (py - lat) ** 2
                if best_d is None or d < best_d:
                    best, best_d = fips, d
        if best is not None and math.sqrt(best_d) <= self.max_snap:
            return best, "coordenadas_cercano"
        return None, "fuera_de_poligonos"


def assign_event(row, locator, crosswalk, valid_fips):
    """Lista de FIPS Census 2025 para un evento NOAA de AK/CT y el método usado."""
    state = f"{int(row['STATE_FIPS']):02d}"
    lat, lon = row.get("BEGIN_LAT"), row.get("BEGIN_LON")
    try:
        lat, lon = float(lat), float(lon)
        has_coords = not (math.isnan(lat) or math.isnan(lon)) and lat != 0 and lon != 0
    except (TypeError, ValueError):
        has_coords = False
    if has_coords:
        fips, method = locator.locate(lat, lon, state)
        if fips:
            return [fips], method
    name = (row.get("CZ_NAME") or "").strip().upper()
    mapped = [f for f in crosswalk.get(state, {}).get(name, []) if f in valid_fips]
    if mapped:
        return mapped, "cruce_por_nombre"
    return [], "sin_asignar"


# ---------------------------------------------------------- referencia histórica

def historical_frequency(counts_by_year, first_year, last_year):
    """(años con evento, años observados, probabilidad suavizada).

    Un año sin fila NOAA cuenta como año sin evento: Storm Events es el registro oficial
    completo y la ausencia de reporte significa que no se reportó nada.
    """
    years = range(first_year, last_year + 1)
    k = sum(1 for y in years if (counts_by_year.get(y) or 0) > 0)
    n = len(years)
    return k, n, (k + 1) / (n + 2)


def auc(scores, labels):
    """ROC-AUC por rangos (empates promediados); None si hay una sola clase."""
    pairs = sorted(zip(scores, labels))
    pos = sum(labels)
    neg = len(labels) - pos
    if not pos or not neg:
        return None
    rank_sum, i = 0.0, 0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        avg = (i + j + 1) / 2
        rank_sum += avg * sum(l for _, l in pairs[i:j])
        i = j
    return (rank_sum - pos * (pos + 1) / 2) / (pos * neg)


def brier(scores, labels):
    return sum((s - l) ** 2 for s, l in zip(scores, labels)) / len(labels)


def reference_payload(fips, target_year, horizon, k, n, probability, first_year, base_year, source_version, generated_at):
    return {
        "county_fips": fips, "target_year": target_year, "probability": round(probability, 4),
        "data_cutoff": f"{base_year}-12-31", "generated_at": generated_at,
        "model_version": REFERENCE_VERSION, "is_demo": False, "factors": [], "is_experimental": True,
        "estimate_type": "referencia_historica",
        "event_definition": "NOAA Storm Events: Flood, Flash Flood, Coastal Flood, Lakeshore Flood, Heavy Rain, Storm Surge/Tide",
        "horizon_years": horizon, "input_snapshot_at": None,
        "reference": {"years_with_event": k, "years_observed": n, "first_year": first_year,
                      "last_year": base_year, "source_version": source_version,
                      "formula": "(años con evento + 1) / (años observados + 2)"},
        "limitations": [
            "No es el modelo entrenado: este condado no estaba en el dataset de entrenamiento.",
            f"Frecuencia de años con al menos un evento NOAA entre {first_year} y {base_year} ({k} de {n}), con suavizado.",
            "No considera tendencia, reclamaciones NFIP ni declaraciones FEMA.",
        ],
    }
