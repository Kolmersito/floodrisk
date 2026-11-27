import { useEffect, useRef, useState } from 'react';
import { getYearDetail } from '../services/api';
import type { YearDetail as Detail, YearEvent } from '../types';

// Tipos de evento NOAA en español (los que no estén aquí se muestran tal cual).
const TYPE_ES: Record<string, [string, string]> = {
  'Flash Flood': ['inundación repentina', 'inundaciones repentinas'],
  'Flood': ['inundación', 'inundaciones'],
  'Coastal Flood': ['inundación costera', 'inundaciones costeras'],
  'Lakeshore Flood': ['inundación en ribera de lago', 'inundaciones en ribera de lago'],
  'Heavy Rain': ['lluvia intensa', 'lluvias intensas'],
  'Storm Surge/Tide': ['marejada ciclónica', 'marejadas ciclónicas'],
  'Thunderstorm Wind': ['viento de tormenta eléctrica', 'vientos de tormenta eléctrica'],
  'Hail': ['granizada', 'granizadas'],
  'Tornado': ['tornado', 'tornados'],
  'Funnel Cloud': ['nube embudo', 'nubes embudo'],
  'Lightning': ['rayo con daños', 'rayos con daños'],
  'High Wind': ['viento fuerte', 'vientos fuertes'],
  'Strong Wind': ['viento fuerte', 'vientos fuertes'],
  'Hurricane': ['huracán', 'huracanes'],
  'Hurricane (Typhoon)': ['huracán', 'huracanes'],
  'Tropical Storm': ['tormenta tropical', 'tormentas tropicales'],
  'Tropical Depression': ['depresión tropical', 'depresiones tropicales'],
  'Drought': ['sequía', 'sequías'],
  'Heat': ['ola de calor', 'olas de calor'],
  'Excessive Heat': ['calor extremo', 'episodios de calor extremo'],
  'Wildfire': ['incendio forestal', 'incendios forestales'],
  'Winter Storm': ['tormenta invernal', 'tormentas invernales'],
  'Winter Weather': ['clima invernal', 'episodios de clima invernal'],
  'Heavy Snow': ['nevada intensa', 'nevadas intensas'],
  'Blizzard': ['ventisca', 'ventiscas'],
  'Ice Storm': ['tormenta de hielo', 'tormentas de hielo'],
  'Frost/Freeze': ['helada', 'heladas'],
  'Cold/Wind Chill': ['frío', 'episodios de frío'],
  'Extreme Cold/Wind Chill': ['frío extremo', 'episodios de frío extremo'],
  'Dense Fog': ['niebla densa', 'nieblas densas'],
  'Dust Storm': ['tormenta de polvo', 'tormentas de polvo'],
  'Debris Flow': ['flujo de escombros', 'flujos de escombros'],
  'Rip Current': ['corriente de resaca', 'corrientes de resaca'],
  'Waterspout': ['tromba marina', 'trombas marinas'],
};
const MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
const INCIDENT_ES: Record<string, string> = {
  Hurricane: 'Huracán', Flood: 'Inundación', 'Severe Storm': 'Tormenta severa', 'Coastal Storm': 'Tormenta costera',
  'Tropical Storm': 'Tormenta tropical', Typhoon: 'Tifón', 'Mud/Landslide': 'Deslave', 'Dam/Levee Break': 'Rotura de presa o dique',
};

// DR = desastre mayor; EM = emergencia (p. ej. apoyo o recibir evacuados); FM = incendio.
const DECL_ES: Record<string, string> = { DR: 'Desastre mayor', EM: 'Emergencia', FM: 'Incendio' };
const typeName = (type: string, n = 1) => TYPE_ES[type]?.[n === 1 ? 0 : 1] ?? type;
const countList = (counts: Record<string, number>) =>
  Object.entries(counts).map(([type, n]) => `${n} ${typeName(type, n)}`).join(', ');
export function usd(value: number | null | undefined) {
  if (value === null || value === undefined) return '—';
  if (value >= 1e9) return `US$${(value / 1e9).toLocaleString('es', { maximumFractionDigits: 1 })} mil millones`;
  if (value >= 1e6) return `US$${(value / 1e6).toLocaleString('es', { maximumFractionDigits: 1 })} millones`;
  if (value >= 1e3) return `US$${Math.round(value / 1e3).toLocaleString('es')} mil`;
  return `US$${Math.round(value).toLocaleString('es')}`;
}
const day = (iso: string | null) => {
  if (!iso) return 'Fecha no indicada';
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
};
const dateEs = (iso: string | null) => (iso ? new Date(iso.slice(0, 10) + 'T00:00:00').toLocaleDateString('es') : '—');

interface Group { id: string; events: YearEvent[]; storm: string | null; narrative?: string }
function groupByEpisode(events: YearEvent[], episodes: Record<string, string>): Group[] {
  const groups = new Map<string, Group>();
  for (const event of events) {
    const id = event.episode_id ?? `ev-${event.event_id}`;
    const group = groups.get(id) ?? { id, events: [], storm: null, narrative: event.episode_id ? episodes[event.episode_id] : undefined };
    group.events.push(event);
    group.storm = group.storm ?? event.named_storm;
    groups.set(id, group);
  }
  // Primero lo más grave (muertes y daños); a igualdad, en orden de fecha.
  const severity = (g: Group) => [g.events.reduce((n, e) => n + (e.deaths ?? 0), 0), g.events.reduce((n, e) => n + (e.damage_property_usd ?? 0), 0)];
  return [...groups.values()].sort((a, b) => { const [da, ma] = severity(a), [db, mb] = severity(b); return db - da || mb - ma; });
}

function Episode({ group }: { group: Group }) {
  const first = group.events[0];
  const last = group.events[group.events.length - 1];
  const damage = group.events.reduce((sum, e) => sum + (e.damage_property_usd ?? 0), 0);
  const deaths = group.events.reduce((sum, e) => sum + (e.deaths ?? 0), 0);
  const types: Record<string, number> = {};
  for (const e of group.events) types[e.event_type] = (types[e.event_type] ?? 0) + 1;
  const sameDay = first.begin_at?.slice(0, 10) === last.begin_at?.slice(0, 10);
  return <li className="episode">
    <div className="episode-head">
      <strong>{group.storm ? capitalize(stormEs(group.storm)) : capitalize(countList(types))}</strong>
      <span>{sameDay ? day(first.begin_at) : `${day(first.begin_at)} – ${day(last.begin_at)}`}</span>
    </div>
    <p className="episode-facts">
      {group.storm && <>{capitalize(countList(types))} · </>}
      {damage > 0 ? `Daños ${usd(damage)}` : 'Sin daños estimados'}
      {deaths > 0 && ` · ${deaths} ${deaths === 1 ? 'muerte' : 'muertes'}`}
    </p>
    <details>
      <summary>Leer el reporte de NOAA (en inglés)</summary>
      {group.narrative && <p className="narrative">{group.narrative}</p>}
      <ul className="event-list">{group.events.map(e => <li key={e.event_id}>
        <span className="event-meta">{day(e.begin_at)} · {typeName(e.event_type)}{e.place ? ` · ${e.place}` : ''}{e.damage_property_usd ? ` · ${usd(e.damage_property_usd)}` : ''}{e.deaths ? ` · ${e.deaths} ${e.deaths === 1 ? 'muerte' : 'muertes'}` : ''}</span>
        {e.narrative && <span className="narrative">{e.narrative}</span>}
      </li>)}</ul>
    </details>
  </li>;
}
// "Hurricane Harvey" -> "huracán Harvey"
const STORM_ES: [string, string][] = [['Post-Tropical Cyclone', 'ciclón postropical'], ['Tropical Depression', 'depresión tropical'], ['Tropical Storm', 'tormenta tropical'], ['Hurricane', 'huracán']];
function stormEs(label: string) {
  for (const [en, es] of STORM_ES) if (label.startsWith(en + ' ')) return `${es} ${label.slice(en.length + 1)}`;
  return `tormenta ${label}`;
}
const capitalize = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

export function YearDetail({ fips, year, targetYear, countyName, onClose }: {
  fips: string; year: number; targetYear?: number; countyName: string; onClose: () => void;
}) {
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState('');
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    let active = true;
    setDetail(null); setError('');
    getYearDetail(fips, year, targetYear).then(d => { if (active) setDetail(d); })
      .catch(e => { if (active) setError(e instanceof Error ? e.message : 'No se pudo cargar el detalle.'); });
    return () => { active = false; };
  }, [fips, year, targetYear]);
  useEffect(() => { ref.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }, [year]);

  const s = detail?.resumen;
  const bar = detail?.bar;
  const partial = bar?.is_partial;
  const groups = detail ? groupByEpisode(detail.eventos, detail.episodios) : [];
  const big = s?.evento_mayor ?? null;
  const otherStorms = (s?.tormentas_con_nombre ?? []).filter(n => n !== big?.named_storm);
  return <section ref={ref} className="year-detail" aria-live="polite" aria-label={`Qué pasó en ${year}`}>
    <div className="year-detail-head">
      <h3>{year} en {countyName}{partial && <em className="partial-tag-inline">año en curso</em>}</h3>
      <button type="button" className="close-detail" onClick={onClose} aria-label="Cerrar detalle">×</button>
    </div>
    {error && <p className="error-text">{error}</p>}
    {!detail && !error && <p role="status">Cargando lo que pasó en {year}…</p>}
    {detail && s && bar && <>
      {bar.source === 'cuarentena' ? <p>Este año está excluido del historial porque el código del condado está en revisión.</p>
        : bar.event_count === null ? <p className="lead">No hay datos de {year} para este condado en ninguna fuente.</p>
        : !detail.disponible.detalle_noaa ? <p className="lead">{bar.event_count} {bar.event_count === 1 ? 'evento registrado' : 'eventos registrados'} en {year}.</p>
        : s.eventos_inundacion === 0 && (bar.event_count ?? 0) === 0 ? <>
          <p className="lead">NOAA no reportó inundaciones en {countyName} en {year}{partial && bar.data_through ? ` (hasta el ${dateEs(bar.data_through)})` : ''}.</p>
          <p>{Object.keys(detail.otros_eventos).length
            ? <>Lo que sí registró ese año: {countList(detail.otros_eventos)}.</>
            : <>Tampoco registró otros eventos de clima severo a nivel de condado. Que no haya reportes no garantiza que no haya llovido; solo que nada llegó a causar un evento registrado.</>}</p>
        </> : <>
          <p className="lead">{s.eventos_inundacion} {s.eventos_inundacion === 1 ? 'evento relacionado con inundaciones' : 'eventos relacionados con inundaciones'}{s.meses.length > 0 && ` en ${s.meses.map(m => MONTHS[m - 1]).join(', ')}`}{partial && bar.data_through ? `, con datos hasta el ${dateEs(bar.data_through)}` : ''}.
            {big && <> Lo más grave: <strong>{big.named_storm ? stormEs(big.named_storm) : typeName(big.event_type)}</strong>, el {day(big.begin_at)}{big.damage_property_usd ? `, con ${usd(big.damage_property_usd)} en daños` : ''}{big.deaths ? ` y ${big.deaths} ${big.deaths === 1 ? 'muerte' : 'muertes'}` : ''}.</>}
            {otherStorms.length > 0 && <> {big?.named_storm ? 'También pasaron' : 'Tormentas con nombre'}: {otherStorms.map(stormEs).join(', ')}.</>}</p>
          <div className="detail-stats">
            <div><span>Eventos</span><strong>{s.eventos_inundacion}</strong></div>
            <div><span>Daños a propiedades</span><strong>{s.danos_propiedad_usd ? usd(s.danos_propiedad_usd) : 'Sin estimar'}</strong></div>
            <div><span>Muertes</span><strong>{s.muertes}</strong></div>
            <div><span>Heridos</span><strong>{s.heridos}</strong></div>
          </div>
          {bar.source === 'dataset' && bar.event_count !== s.eventos_inundacion && detail.disponible.detalle_noaa &&
            <p className="small-note">El dataset del modelo contó {bar.event_count} para este año y la consulta actual de NOAA lista {s.eventos_inundacion}. NOAA corrige sus registros con el tiempo.</p>}
        </>}

      {detail.fema.length > 0 && <div className="detail-block">
        <h4>Declaratorias de desastre (FEMA)</h4>
        <ul className="fema-list">{detail.fema.map(f => <li key={f.disaster_number}>
          <strong>{f.title}</strong>
          <span>{INCIDENT_ES[f.incident_type ?? ''] ?? f.incident_type} · {DECL_ES[f.declaration_type ?? ''] ?? 'Declaratoria'} {f.declaration_type}-{f.disaster_number} · {dateEs(f.declaration_date)}</span>
          {f.programs.length > 0 && <span>Ayuda aprobada: {f.programs.join(', ').toLowerCase()}</span>}
        </li>)}</ul>
      </div>}
      {detail.fema.length === 0 && detail.disponible.fema && bar.event_count !== null &&
        <p className="small-note">No hubo declaratoria de desastre de FEMA por inundaciones o tormentas en este condado en {year}.</p>}
      {detail.nfip && <p className="small-note">Seguro de inundación (NFIP): {detail.nfip.reclamaciones.toLocaleString('es')} reclamaciones, {usd(detail.nfip.pagado_usd)} pagados.</p>}

      {groups.length > 0 && <div className="detail-block">
        <h4>Qué pasó (lo más grave primero)</h4>
        <ul className="episode-list">{groups.map(g => <Episode key={g.id} group={g} />)}</ul>
        {detail.eventos_omitidos > 0 && <p className="small-note">Y {detail.eventos_omitidos} eventos más que no se muestran.</p>}
        {s.eventos_inundacion > 0 && Object.keys(detail.otros_eventos).length > 0 &&
          <p className="small-note">Otros eventos de clima ese año: {countList(detail.otros_eventos)}.</p>}
      </div>}
      {!detail.disponible.detalle_noaa && bar.event_count !== null && bar.source !== 'cuarentena' &&
        <p className="notice" role="note">El detalle de este año aún no está preparado. Ejecuta <code>python -m api.scripts.build_history_details</code> y recarga.</p>}
      <p className="detail-source">Fuentes: NOAA NCEI Storm Events{detail.disponible.fema ? ' y OpenFEMA' : ''}. Solo se muestra; no cambia la predicción.</p>
    </>}
  </section>;
}
