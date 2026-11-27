import { useState } from 'react';
import type { HistoryPoint, OfficialSource } from '../types';
import { YearDetail } from './YearDetail';

const SOURCE_LABEL: Record<string, string> = {
  dataset: 'Dataset del modelo',
  noaa_oficial: 'NOAA (consulta oficial)',
  cuarentena: 'Excluido (FIPS en revisión)',
};
const fmt = (n: number | null | undefined) => (n === null || n === undefined ? '—' : n.toLocaleString('es'));

export function HistoryChart({ entries, official, fips, targetYear, countyName = '' }: {
  entries: HistoryPoint[]; official?: OfficialSource | null; fips?: string; targetYear?: number; countyName?: string;
}) {
  const [selected, setSelected] = useState<number | null>(null);
  if (!entries.length) return <p>No hay historial disponible.</p>;
  const clickable = Boolean(fips);
  const max = Math.max(1, ...entries.map(e => e.event_count ?? 0));
  const hasOfficial = entries.some(e => e.source === 'noaa_oficial');
  const hasPartial = entries.some(e => e.is_partial);
  const hasGap = entries.some(e => e.event_count === null);
  const hasFema = entries.some(e => e.fema_declarations !== undefined && e.fema_declarations !== null);
  const hasNfip = entries.some(e => e.nfip_claims !== undefined && e.nfip_claims !== null);
  const partialThrough = entries.find(e => e.is_partial && e.data_through)?.data_through;
  const toggle = (year: number) => setSelected(current => (current === year ? null : year));
  return <>
    <div className="chart history-chart" style={{ overflowX: 'auto' }} role={clickable ? 'group' : 'list'} aria-label="Eventos reportados por año">
      {entries.map(entry => {
        const gap = entry.event_count === null;
        const label = gap ? `${entry.year}: sin dato` : `${entry.year}: ${entry.event_count} eventos${entry.is_partial ? ' (año parcial)' : ''}${entry.source ? `, ${SOURCE_LABEL[entry.source] ?? entry.source}` : ''}`;
        const content = <>
          <span>{gap ? 's/d' : entry.event_count}</span>
          <div className="bar-track">{gap ? <div className="bar bar-gap" /> : <div className={`bar src-${entry.source ?? 'dataset'}${entry.is_partial ? ' bar-partial' : ''}`} style={{ height: `${(entry.event_count ?? 0) / max * 100}%` }} />}</div>
          <small>{entry.year}{entry.is_partial && <em className="partial-tag">parcial</em>}</small>
        </>;
        const className = `bar-column${entry.is_partial ? ' partial' : ''}`;
        return clickable
          ? <button type="button" key={entry.year} className={`${className} bar-button${selected === entry.year ? ' selected' : ''}`} style={{ minWidth: 36 }}
              aria-pressed={selected === entry.year} aria-label={`${label}. Ver qué pasó ese año`} title={`${label} · toca para ver el detalle`} onClick={() => toggle(entry.year)}>{content}</button>
          : <div className={className} style={{ minWidth: 36 }} role="listitem" key={entry.year} aria-label={label} title={label}>{content}</div>;
      })}
    </div>
    {entries.every(e => e.event_count === 0) && <p className="notice" role="note">En {entries.length} años, NOAA no reportó ningún evento relacionado con inundaciones en este condado.</p>}
    {clickable && selected === null && <p className="tap-hint">Toca o haz clic en un año para ver qué pasó.</p>}
    {clickable && selected !== null && <YearDetail fips={fips!} year={selected} targetYear={targetYear} countyName={countyName} onClose={() => setSelected(null)} />}
    <ul className="history-legend">
      <li><span className="swatch src-dataset" />Dataset del modelo (NOAA, el que usa la predicción)</li>
      {hasOfficial && <li><span className="swatch src-noaa_oficial" />NOAA consulta oficial (solo se muestra, no entra al modelo)</li>}
      {hasPartial && <li><span className="swatch src-noaa_oficial bar-partial" />Año parcial{partialThrough ? `: datos hasta ${new Date(partialThrough + 'T00:00:00').toLocaleDateString('es')}` : ''}</li>}
      {hasGap && <li><span className="swatch bar-gap" />s/d: sin registro en ninguna fuente (no significa cero)</li>}
    </ul>
    {official && <p className="history-source">Consulta oficial del {new Date(official.retrieved_at).toLocaleDateString('es')}: {official.fuentes.join(', ')}. Un 0 verde significa que NOAA no reportó eventos ese año.</p>}
    <details className="history-table"><summary>Ver tabla por año</summary><div className="table-wrap"><table className="data-table">
      <thead><tr><th>Año</th><th>Eventos</th><th>Fuente</th>{hasFema && <th>Declaraciones FEMA</th>}{hasNfip && <th>Reclamaciones NFIP</th>}</tr></thead>
      <tbody>{entries.map(e => <tr key={e.year}><td>{e.year}{e.is_partial ? ' (parcial)' : ''}</td><td>{e.event_count === null ? 's/d' : fmt(e.event_count)}</td><td>{e.source ? (e.sin_eventos_noaa ? 'NOAA: sin eventos reportados' : SOURCE_LABEL[e.source] ?? e.source) : 'Sin registro'}</td>{hasFema && <td>{fmt(e.fema_declarations)}</td>}{hasNfip && <td>{fmt(e.nfip_claims)}</td>}</tr>)}</tbody>
    </table></div></details>
  </>;
}
