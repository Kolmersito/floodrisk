export interface County { county_fips: string; name: string; state: string; state_code: string; name_verified?: boolean; geometry_available?: boolean }
export interface Prediction {
  county_fips: string; target_year: number; probability: number;
  data_cutoff: string; generated_at: string; model_version: string;
  is_demo: boolean; factors: string[];
  is_experimental?: boolean; event_definition?: string; horizon_years?: number;
  input_snapshot_at?: string | null; limitations?: string[];
  /** "referencia_historica": frecuencia NOAA para condados que el dataset de entrenamiento no incluía. */
  estimate_type?: 'modelo' | 'referencia_historica';
  reference?: { years_with_event: number; years_observed: number; first_year: number; last_year: number; source_version: string; formula: string } | null;
}
export interface HistoryEntry { county_fips: string; year: number; event_count: number; is_demo: boolean }
export interface HistoryPoint {
  year: number; event_count: number | null; source?: 'dataset' | 'noaa_oficial' | 'cuarentena' | null;
  is_partial?: boolean; data_through?: string | null; official_event_count?: number | null;
  fema_declarations?: number | null; nfip_claims?: number | null; nfip_paid_usd?: number | null; is_demo?: boolean;
  sin_eventos_noaa?: boolean;
}
export interface OfficialSource {
  source_version: string; retrieved_at: string; definicion?: string; tipos_evento_noaa?: string[];
  datos_noaa_hasta?: Record<string, string | null>; fuentes: string[];
}
export interface CompleteHistory { county_fips: string; desde: number; hasta: number; entries: HistoryPoint[]; dataset_last_year: number | null; official: OfficialSource | null }
export interface Dataset { counties: County[]; predictions: Prediction[]; history: HistoryEntry[] }

// Detalle de un año del historial (al tocar una barra). Solo visualización.
export interface YearEvent {
  event_id: string; episode_id: string | null; event_type: string; begin_at: string | null; end_at: string | null;
  damage_property_usd: number | null; damage_crops_usd: number | null; deaths: number; injuries: number;
  flood_cause: string | null; named_storm: string | null; place: string | null; narrative: string | null;
}
export interface FemaDeclaration {
  disaster_number: number; county_fips: string; year: number; declaration_type: string | null; title: string | null;
  incident_type: string | null; declaration_date: string | null; incident_begin: string | null; incident_end: string | null;
  designated_area: string | null; programs: string[];
}
export interface YearDetail {
  county_fips: string; year: number; county: { name: string; state: string; state_code: string } | null; bar: HistoryPoint;
  resumen: {
    eventos_inundacion: number; danos_propiedad_usd: number | null; danos_cultivos_usd: number | null; muertes: number; heridos: number;
    tipos: Record<string, number>; meses: number[]; tormentas_con_nombre: string[]; declaratorias_fema: number;
    evento_mayor: { event_id: string; begin_at: string | null; event_type: string; damage_property_usd: number | null; deaths: number; named_storm: string | null } | null;
  };
  eventos: YearEvent[]; eventos_omitidos: number; episodios: Record<string, string>; otros_eventos: Record<string, number>;
  fema: FemaDeclaration[]; nfip: { reclamaciones: number; pagado_usd: number | null } | null;
  disponible: { detalle_noaa: boolean; fema: boolean }; fuente_version: string | null;
}
