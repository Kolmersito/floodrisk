import gzip
import json
from functools import lru_cache
from fastapi import APIRouter, HTTPException, Path, Query, Request
from fastapi.responses import Response
from ..database import ROOT, fetch_all
from ..versions import active_version, reference_estimates, version_predictions

router = APIRouter()

# En el host gratuito (CPU muy limitada) leer y convertir ~2 MB de GeoJSON en cada visita tardaba
# demasiado y el mapa se quedaba en "Cargando estados…". Ahora el archivo se lee una sola vez y la
# respuesta ya convertida a JSON se guarda por (año, versión activa): si se activa otra versión,
# cambia la clave y se recalcula sola.


def _json(payload) -> tuple[bytes, bytes]:
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return raw, gzip.compress(raw, compresslevel=6)  # comprimido una vez, no en cada visita


def _send(request: Request, body: tuple[bytes, bytes]) -> Response:
    raw, packed = body
    if 'gzip' in request.headers.get('accept-encoding', ''):
        return Response(packed, media_type='application/json', headers={'Content-Encoding':'gzip','Vary':'Accept-Encoding'})
    return Response(raw, media_type='application/json')


@lru_cache(maxsize=1)
def load_states():
    path = ROOT/'data/geographic/states_2025.geojson'
    if not path.exists():
        raise HTTPException(503,'Límites estatales no preparados. Ejecuta api.scripts.prepare_geography.')
    return json.loads(path.read_text(encoding='utf-8'))


@lru_cache(maxsize=8)
def _states_body(target_year, version) -> tuple[bytes, bytes]:
    data = load_states()
    if target_year is None:
        return _json(data)
    # Resumen estatal = promedio simple de las probabilidades de sus condados (solo para colorear el mapa;
    # el modelo no estima probabilidades estatales).
    _, rows = version_predictions(target_year)
    states = {r['county_fips']:r['state_code'] for r in fetch_all('SELECT county_fips,state_code FROM counties')}
    by_state, by_state_ref = {}, {}
    for r in rows:
        code = states.get(r['county_fips'])
        if code:
            by_state.setdefault(code,[]).append(json.loads(r['payload'])['probability'])
    model_fips = {r['county_fips'] for r in rows}
    for r in reference_estimates(target_year):
        code = states.get(r['county_fips'])
        if code and r['county_fips'] not in model_fips:
            by_state_ref.setdefault(code,[]).append(json.loads(r['payload'])['probability'])
    features = []
    for feature in data['features']:
        code = feature['properties']['state_code']
        values = by_state.get(code,[])
        refs = by_state_ref.get(code,[])
        # Si el estado no tiene ningún condado con modelo (Alaska, Connecticut), se colorea con la
        # referencia histórica y se marca como tal; nunca se mezclan ambas en un mismo promedio.
        shown = values or refs
        features.append({**feature,'properties':{**feature['properties'],
            'probability_mean': round(sum(shown)/len(shown),4) if shown else None,
            'estimate_type': 'modelo' if values else ('referencia_historica' if refs else None),
            'n_with_prediction': len(values), 'n_with_reference': len(refs)}})
    return _json({**data,'features':features,
                  'metadata':{**data.get('metadata',{}),'target_year':target_year,'active_version':version}})


@router.get('/states')
def national_map(request: Request, target_year: int | None = Query(default=None,ge=2000,le=2100)):
    version = active_version(target_year) if target_year is not None else None
    return _send(request, _states_body(target_year, version))


@lru_cache(maxsize=1)
def load_geography():
    path = ROOT/'data/geographic/counties_2025.geojson'
    if not path.exists():
        raise HTTPException(503,'Geografía no preparada. Ejecuta api.scripts.prepare_geography.')
    return json.loads(path.read_text(encoding='utf-8'))


@lru_cache(maxsize=64)
def _state_map_body(state_code, target_year, version) -> tuple[bytes, bytes]:
    original = load_geography()
    features = [f for f in original['features'] if f['properties']['state_code'] == state_code]
    if not features:
        raise HTTPException(404,'No hay límites para ese estado')
    _, rows = version_predictions(target_year)
    predictions = {r['county_fips']:json.loads(r['payload']) for r in rows}
    references = {r['county_fips']:json.loads(r['payload']) for r in reference_estimates(target_year)
                  if r['county_fips'] not in predictions}
    geometry_ids = {f['id'] for f in features}
    prefix = features[0]['id'][:2]
    unplaced = sorted(f for f in predictions if f.startswith(prefix) and f not in geometry_ids)
    result = []
    for feature in features:
        prediction = predictions.get(feature['id']) or references.get(feature['id'])
        props = {**feature['properties'],'probability':prediction['probability'] if prediction else None,
                 'is_demo':prediction['is_demo'] if prediction else None,
                 'model_version':prediction['model_version'] if prediction else None,
                 'estimate_type':prediction.get('estimate_type','modelo') if prediction else None}
        result.append({**feature,'properties':props})
    return _json({'type':'FeatureCollection','features':result,'metadata':{
        'source':'U.S. Census Bureau','geometry_year':2025,'target_year':target_year,'active_version':version,
        'source_url':'https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html',
        'n_with_prediction':sum(f['properties']['estimate_type'] == 'modelo' for f in result),
        'n_with_reference':sum(f['properties']['estimate_type'] == 'referencia_historica' for f in result),
        'prediction_codes_without_geometry':unplaced}})


@router.get('/map/{state_code}')
def state_map(request: Request, state_code: str = Path(pattern=r'^[A-Z]{2}$'),
              target_year: int = Query(ge=2000,le=2100)):
    return _send(request, _state_map_body(state_code, target_year, active_version(target_year)))


def clear_caches():
    """Vacía las cachés (pruebas o tras cambiar los archivos de límites)."""
    for cached in (load_states, _states_body, load_geography, _state_map_body):
        cached.cache_clear()


def warm_up():
    """Precarga los límites al arrancar el servidor para que la primera visita no espere."""
    try:
        load_states()
        load_geography()
        for row in fetch_all('SELECT target_year,model_version FROM active_versions'):
            _states_body(row['target_year'], row['model_version'])
    except Exception:
        pass
