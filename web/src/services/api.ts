import { demo } from '../mocks';
import type { County, Prediction, HistoryPoint, OfficialSource, CompleteHistory, YearDetail } from '../types';
import type { FeatureCollection, Geometry } from 'geojson';
import type { StateCollection } from '../components/NationalMap';

export async function getStates(year?: number): Promise<StateCollection> {
  return request<StateCollection>(year ? `/states?target_year=${year}` : '/states');
}

export interface MapProperties {
  county_fips: string; name: string; state_code: string; probability: number | null;
  is_demo: boolean | null; model_version: string | null;
  estimate_type?: 'modelo' | 'referencia_historica' | null;
}
export type MapCollection = FeatureCollection<Geometry, MapProperties> & {
  metadata: { n_with_prediction: number; n_with_reference?: number; prediction_codes_without_geometry: string[]; geometry_year: number; active_version?: string }
};
export async function getMap(state: string, year: number): Promise<MapCollection> {
  const data = await request<MapCollection>(`/map/${state}?target_year=${year}`);
  if (usesMocks) {
    for (const feature of data.features) {
      const prediction = demo.predictions.find(p => p.county_fips === feature.properties.county_fips && p.target_year === year);
      feature.properties.probability = prediction?.probability ?? null;
      feature.properties.is_demo = prediction?.is_demo ?? null;
    }
    data.metadata.n_with_prediction = data.features.filter(f => f.properties.probability !== null).length;
    data.metadata.prediction_codes_without_geometry = [];
  }
  return data;
}

export const usesMocks = import.meta.env.VITE_DATA_MODE === 'mock';
const base = (import.meta.env.VITE_API_URL || 'http://localhost:8000/api').replace(/\/$/, '');
async function request<T>(path: string): Promise<T> {
  const response = await fetch(`${base}${path}`);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : `Error del servidor (${response.status}).`);
  }
  return response.json();
}
export async function getCatalog(): Promise<{ counties: County[]; years: number[] }> {
  if (usesMocks) return { counties: demo.counties, years: [...new Set(demo.predictions.map(p => p.target_year))] };
  const [counties, years] = await Promise.all([request<County[]>('/counties'), request<number[]>('/years')]);
  return { counties, years };
}
export const HISTORY_FROM = 2005;
export async function getResult(fips: string, year: number): Promise<{ prediction: Prediction; history: HistoryPoint[]; official: OfficialSource | null }> {
  if (usesMocks) {
    const prediction = demo.predictions.find(p => p.county_fips === fips && p.target_year === year);
    if (!prediction) throw new Error('No hay resultados para esta selección.');
    return { prediction, history: demo.history.filter(h => h.county_fips === fips && h.year < year), official: null };
  }
  const prediction = await request<Prediction>(`/predictions/${fips}?target_year=${year}`);
  if (!prediction.is_demo) {
    // Historial completo desde 2005: dataset del modelo + consulta oficial NOAA/FEMA (solo visualización).
    try {
      const complete = await request<CompleteHistory>(`/history/${fips}/completo?desde=${HISTORY_FROM}&target_year=${year}`);
      return { prediction, history: complete.entries, official: complete.official };
    } catch {
      // API iniciada antes de esta versión (sin la ruta /completo): usar el historial anterior.
    }
  }
  const history = await request<HistoryPoint[]>(`/history/${fips}?through_year=${Number(prediction.data_cutoff.slice(0, 4))}&is_demo=${prediction.is_demo}&target_year=${year}&model_version=${encodeURIComponent(prediction.model_version)}`);
  return { prediction, history, official: null };
}

// Detalle de un año (al tocar una barra del historial). Se guarda en memoria para no repetir la consulta.
const yearDetailCache = new Map<string, Promise<YearDetail>>();
export function getYearDetail(fips: string, year: number, targetYear?: number): Promise<YearDetail> {
  if (usesMocks) return Promise.reject(new Error('El detalle por año no está disponible con datos ilustrativos.'));
  const key = `${fips}-${year}-${targetYear ?? ''}`;
  if (!yearDetailCache.has(key)) {
    const request_ = request<YearDetail>(`/history/${fips}/anio/${year}${targetYear ? `?target_year=${targetYear}` : ''}`);
    request_.catch(() => yearDetailCache.delete(key));
    yearDetailCache.set(key, request_);
  }
  return yearDetailCache.get(key)!;
}
