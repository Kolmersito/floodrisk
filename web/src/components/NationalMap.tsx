import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import type { FeatureCollection, Geometry, Position } from 'geojson';
import { getStates } from '../services/api';
import { probabilityColor } from './CountyMap';
import { HatchDefs, hatchBackground, hatchFill } from './ReferenceHatch';

export interface StateProperties { state_code: string; name: string; probability_mean?: number | null; n_with_prediction?: number; n_with_reference?: number; estimate_type?: 'modelo' | 'referencia_historica' | null }
export type StateCollection = FeatureCollection<Geometry, StateProperties>;

// Insets cartográficos explícitos: los datos originales no se modifican.
function insetCoordinates(value: unknown, code: string): unknown {
  if (!Array.isArray(value)) return value;
  if (typeof value[0] === 'number') {
    let [lon, lat] = value as Position;
    if (code === 'AK') { if (lon > 0) lon -= 360; return [-125+(lon+190)*0.25, 24+(lat-52)*0.25]; }
    if (code === 'HI') return [-108+(lon+161), 24+(lat-18)];
    return value;
  }
  return value.map(item => insetCoordinates(item,code));
}

const pct = new Intl.NumberFormat('es',{style:'percent',maximumFractionDigits:0});

export function NationalMap({ selectedState, year, onSelect }: {selectedState: string; year?: number; onSelect: (state: string) => void}) {
  const element = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const group = useRef<L.GeoJSON | null>(null);
  const select = useRef(onSelect); select.current = onSelect;
  const [data,setData] = useState<StateCollection>();
  const [error,setError] = useState('');
  const [slow,setSlow] = useState(false);
  const [attempt,setAttempt] = useState(0);
  useEffect(() => {
    // En el host gratuito el servidor puede tardar en responder: avisar si tarda y reintentar una vez sola.
    let active = true;
    setError(''); setSlow(false);
    const timer = window.setTimeout(() => { if (active) setSlow(true); }, 8000);
    const load = (retries: number): Promise<void> => getStates(year)
      .then(result => { if (active) setData(result); })
      .catch(() => {
        if (!active) return;
        if (retries > 0) return new Promise<void>(done => window.setTimeout(done, 3000)).then(() => active ? load(retries - 1) : undefined);
        setError('No se pudieron cargar los límites estatales. El servidor puede estar despertando: reintenta en unos segundos.');
      });
    load(1).finally(() => window.clearTimeout(timer));
    return () => { active = false; window.clearTimeout(timer); };
  }, [year, attempt]);
  useEffect(() => {
    if (!element.current) return;
    const instance = L.map(element.current,{scrollWheelZoom:false}).setView([38,-97],3);
    instance.attributionControl.addAttribution('Estados: U.S. Census Bureau · 2025');
    map.current = instance;
    const observer = new ResizeObserver(() => {
      instance.invalidateSize();
      if (group.current?.getBounds().isValid()) instance.fitBounds(group.current.getBounds(),{padding:[14,14]});
    });
    observer.observe(element.current);
    return () => { observer.disconnect(); instance.remove(); map.current = null; group.current = null; };
  }, []);
  useEffect(() => {
    if (!data || !map.current) return;
    group.current?.remove();
    const display = structuredClone(data);
    for (const feature of display.features) {
      if ('coordinates' in feature.geometry)
        feature.geometry.coordinates = insetCoordinates(feature.geometry.coordinates,feature.properties.state_code) as typeof feature.geometry.coordinates;
    }
    const layer = L.geoJSON(display,{
      style: feature => {
        const selected = feature?.properties.state_code === selectedState;
        return {fillColor:probabilityColor(feature?.properties.probability_mean ?? null),fillOpacity:0.92,
          color:selected ? '#e68100' : '#ffffff',weight:selected ? 3 : 1.2};
      },
      onEachFeature: (feature,polygon) => {
        const props = feature.properties as StateProperties;
        const isReference = props.estimate_type === 'referencia_historica' && props.probability_mean != null;
        const text = `${props.name} · ${props.state_code} · ${props.probability_mean == null ? 'sin datos suficientes' : isReference ? `referencia histórica NOAA ${pct.format(props.probability_mean)} (${props.n_with_reference} condados, no es el modelo)` : `promedio de condados ${pct.format(props.probability_mean)} (${props.n_with_prediction} condados${props.n_with_reference ? ` + ${props.n_with_reference} con referencia histórica` : ''})`} · Ver condados`;
        const tooltip = document.createElement('span'); tooltip.textContent = text;
        polygon.bindTooltip(tooltip,{sticky:true});
        polygon.on('click',() => select.current(props.state_code));
        polygon.on('add',() => {
          const node = (polygon as L.Path).getElement(); if (!node) return;
          if (isReference) (node as SVGElement).style.fill = hatchFill(props.probability_mean as number);
          node.setAttribute('role','button'); node.setAttribute('tabindex','0'); node.setAttribute('aria-label',text);
          node.addEventListener('keydown',event => {
            if (['Enter',' '].includes((event as KeyboardEvent).key)) { event.preventDefault(); select.current(props.state_code); }
          });
        });
      }
    }).addTo(map.current);
    group.current = layer;
    map.current.fitBounds(layer.getBounds(),{padding:[14,14]});
  },[data,selectedState]);
  return <section className="panel geographic-panel">
    <div className="map-heading"><div><h2>Estados Unidos · Explora por estado</h2><p>Haz clic en un estado para ver sus condados y las predicciones.</p></div><span className="badge">PAÍS → ESTADO → CONDADO</span></div>
    {!data && !error && <p role="status">{slow ? 'Cargando estados… el servidor gratuito tarda un poco al despertar, espera unos segundos.' : 'Cargando estados…'}</p>}
    {error && <p role="alert">{error} <button type="button" className="retry-button" onClick={() => setAttempt(n => n + 1)}>Reintentar</button></p>}
    {data && year && !data.features.some(f => 'probability_mean' in f.properties) && <p className="notice" role="note">La API en ejecución es anterior a este cambio y no envía los porcentajes por estado. Reiníciala (Ctrl+C y vuelve a lanzar uvicorn) y recarga la página.</p>}
    <div ref={element} className="county-map national-map" aria-label="Mapa de Estados Unidos dividido por estados" />
    <div className="map-legend" aria-label="Leyenda: promedio de probabilidad de los condados">
      {[[0.1,'0–<25 %'],[0.3,'25–<50 %'],[0.6,'50–<75 %'],[0.9,'75–100 %']].map(([p,label]) => <span key={String(label)}><i style={{background:probabilityColor(p as number | null)}} />{label}</span>)}
      <span><i style={{background:hatchBackground(0.6)}} />Rayado: solo referencia histórica NOAA</span>
      <span><i style={{background:probabilityColor(null)}} />Sin datos suficientes</span>
      <span><i className="selected-swatch" />Estado seleccionado</span>
    </div>
    <HatchDefs />
    <small className="map-source">Color = promedio simple de la probabilidad de los condados de cada estado{year ? ` para ${year}` : ''}. Es un resumen para orientarse: el modelo estima por condado, no por estado. Alaska y Connecticut no estaban en el dataset de entrenamiento y se muestran con la referencia histórica de NOAA. Límites: U.S. Census Bureau, 2025.</small>
  </section>;
}
