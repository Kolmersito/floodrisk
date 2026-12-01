import { useEffect, useState } from 'react';
import { MetricCard } from './components/MetricCard';
import { HistoryChart } from './components/HistoryChart';
import { CountyMap } from './components/CountyMap';
import { RiskActions } from './components/RiskActions';
import { Methodology } from './pages/Methodology';
import { Training } from './pages/Training';
import { Learn } from './pages/Learn';
import { getCatalog, getResult, usesMocks } from './services/api';
import type { County, HistoryPoint, OfficialSource, Prediction } from './types';

const ICONS = {
  resumen: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><rect x="3.5" y="3.5" width="7" height="7" rx="1.6" /><rect x="13.5" y="3.5" width="7" height="7" rx="1.6" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.6" /><rect x="13.5" y="13.5" width="7" height="7" rx="1.6" /></svg>,
  entrenamiento: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M4 19.5h16" /><path d="M6.5 16V11M11 16V7M15.5 16v-6M20 16V4.5" /></svg>,
  panel: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><rect x="3.5" y="4.5" width="17" height="15" rx="2.5" /><path d="M9.5 4.5v15" /><path d="M15.5 10l-2 2 2 2" /></svg>,
  menu: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true" focusable="false"><path d="M4 7h16M4 12h16M4 17h16" /></svg>,
  close: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true" focusable="false"><path d="M6 6l12 12M18 6L6 18" /></svg>,
  sun: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="4" /><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" /></svg>,
  moon: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z" /></svg>,
  aprende: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M12 3.5c-3.3 0-6 2.5-6 5.7 0 2.1 1.1 3.5 2.3 4.6.8.7 1.2 1.5 1.2 2.4v.8h5v-.8c0-.9.4-1.7 1.2-2.4 1.2-1.1 2.3-2.5 2.3-4.6 0-3.2-2.7-5.7-6-5.7z" /><path d="M9.8 20.5h4.4" /></svg>,
  metodologia: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M6.5 3.5h8l3.5 3.5v13.5H6.5z" /><path d="M14.5 3.5V7H18" /><path d="M9 12h6M9 15.5h6" /></svg>
};

const NAV = [
  { key: 'Resumen general', short: 'Resumen', icon: ICONS.resumen },
  { key: 'Entrenamiento', short: 'Entrenar', icon: ICONS.entrenamiento },
  { key: 'Aprende', short: 'Aprende', icon: ICONS.aprende },
  { key: 'Metodología', short: 'Metodología', icon: ICONS.metodologia }
];

export default function App() {
  const [page, setPage] = useState('Resumen general');
  const [counties, setCounties] = useState<County[]>([]);
  const [years, setYears] = useState<number[]>([]);
  const [fips, setFips] = useState('');
  const [year, setYear] = useState(2027);
  const [prediction, setPrediction] = useState<Prediction>();
  const [history, setHistory] = useState<HistoryPoint[]>([]);
  const [official, setOfficial] = useState<OfficialSource | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [catalogVersion, setCatalogVersion] = useState(0);
  const [collapsed, setCollapsed] = useState(() => { try { return localStorage.getItem('floodrisk.sidebar') === 'collapsed'; } catch { return false; } });
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [theme, setTheme] = useState<'light' | 'dark'>(() => document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light');
  useEffect(() => {
    const root = document.documentElement;
    root.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#140a28' : '#ffffff');
  }, [theme]);
  const toggleTheme = () => {
    const root = document.documentElement;
    root.classList.add('theme-switching');
    window.setTimeout(() => root.classList.remove('theme-switching'), 300);
    setTheme(value => { const next = value === 'dark' ? 'light' : 'dark'; try { localStorage.setItem('floodrisk.theme', next); } catch { /* sin almacenamiento */ } return next; });
  };
  const themeLabel = theme === 'dark' ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro';
  const toggleCollapsed = () => setCollapsed(value => { const next = !value; try { localStorage.setItem('floodrisk.sidebar', next ? 'collapsed' : 'expanded'); } catch { /* sin almacenamiento */ } return next; });
  const goTo = (key: string) => { setPage(key); setDrawerOpen(false); setFiltersOpen(false); };
  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setDrawerOpen(false); };
    const onResize = () => { if (window.innerWidth > 760) setDrawerOpen(false); };
    window.addEventListener('keydown', onKey); window.addEventListener('resize', onResize);
    return () => { window.removeEventListener('keydown', onKey); window.removeEventListener('resize', onResize); };
  }, [drawerOpen]);
  useEffect(() => { window.scrollTo(0, 0); }, [page]);
  useEffect(() => {
    let active = true;
    getCatalog().then(c => { if (active) { setCounties(c.counties); setYears(c.years); setFips(c.counties.find(item => item.county_fips === '48201')?.county_fips || c.counties[0]?.county_fips || ''); setYear(c.years.length ? Math.max(...c.years) : 2027); if (!c.counties.length || !c.years.length) { setError('No hay resultados cargados. Ve a Entrenamiento para subir el ZIP del dataset.'); setLoading(false); } } })
      .catch(() => { if (active) { setError('No se pudo consultar la API. Comprueba que esté iniciada.'); setLoading(false); } });
    return () => { active = false; };
  }, [catalogVersion]);
  useEffect(() => {
    if (!fips) return;
    let active = true;
    setLoading(true); setError(''); setPrediction(undefined); setHistory([]); setOfficial(null);
    getResult(fips, year).then(r => { if (active) { setPrediction(r.prediction); setHistory(r.history); setOfficial(r.official); } })
      .catch(e => { if (active) setError(e instanceof Error ? e.message : 'No se pudieron cargar los resultados.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [fips, year, catalogVersion]);
  const county = counties.find(c => c.county_fips === fips);
  const state = county?.state_code || '';
  const probability = prediction ? new Intl.NumberFormat('es', { style: 'percent', maximumFractionDigits: 0 }).format(prediction.probability) : '—';
  const isDemo = usesMocks || prediction?.is_demo || history.some(h => h.is_demo);
  // Condados que el dataset de entrenamiento no incluía: frecuencia histórica NOAA, no el modelo.
  const reference = prediction?.estimate_type === 'referencia_historica' ? prediction.reference ?? null : null;
  const isReference = prediction?.estimate_type === 'referencia_historica';
  return <div className={`shell${collapsed ? ' sidebar-collapsed' : ''}${drawerOpen ? ' drawer-open' : ''}`}><aside id="sidebar"><div className="aside-top"><div className="brand"><span className="brand-full">FloodRisk<small>ANÁLISIS DE INUNDACIONES</small></span><span className="brand-mini" aria-hidden="true">FR</span></div><button type="button" className="sidebar-toggle" aria-controls="sidebar-nav" aria-expanded={!collapsed} aria-label={collapsed ? 'Expandir menú' : 'Contraer menú'} title={collapsed ? 'Expandir menú' : 'Contraer menú'} onClick={toggleCollapsed}>{ICONS.panel}</button><button type="button" className="theme-toggle theme-toggle-top" aria-label={themeLabel} title={themeLabel} aria-pressed={theme === 'dark'} onClick={toggleTheme}>{theme === 'dark' ? ICONS.sun : ICONS.moon}</button><button type="button" className="menu-toggle" aria-controls="sidebar-nav" aria-expanded={drawerOpen} aria-label={drawerOpen ? 'Cerrar menú' : 'Abrir menú'} onClick={() => setDrawerOpen(open => !open)}>{drawerOpen ? ICONS.close : ICONS.menu}</button></div><nav id="sidebar-nav" aria-label="Navegación principal">{NAV.map(item => <button key={item.key} type="button" title={collapsed ? item.key : undefined} aria-current={page === item.key ? 'page' : undefined} className={page === item.key ? 'active' : ''} onClick={() => goTo(item.key)}>{item.icon}<span className="nav-label">{item.key}</span></button>)}</nav><button type="button" className="theme-toggle theme-toggle-nav" aria-label={themeLabel} title={collapsed ? themeLabel : undefined} aria-pressed={theme === 'dark'} onClick={toggleTheme}>{theme === 'dark' ? ICONS.sun : ICONS.moon}<span className="nav-label">{theme === 'dark' ? 'Modo claro' : 'Modo oscuro'}</span></button><small className="aside-foot">PROTOTIPO ACADÉMICO<br />Resultados experimentales</small></aside>
    {drawerOpen && <button type="button" className="drawer-backdrop" aria-label="Cerrar menú" tabIndex={-1} onClick={() => setDrawerOpen(false)} />}
    <main><header><div><h1>Estimación de eventos relacionados con inundaciones</h1><p>Consulta la estimación anual y los antecedentes de un condado</p></div><span className="badge">{isDemo ? 'DATOS ILUSTRATIVOS' : isReference ? 'REFERENCIA HISTÓRICA NOAA' : prediction ? 'MODELO EXPERIMENTAL' : 'SIN RESULTADO CARGADO'}</span></header>
    {page === 'Entrenamiento' ? <Training onActivated={() => setCatalogVersion(v => v + 1)} /> : page === 'Metodología' ? <Methodology /> : page === 'Aprende' ? <Learn /> : <>
      <button type="button" className="filters-toggle" aria-expanded={filtersOpen} aria-controls="county-filters" onClick={() => setFiltersOpen(open => !open)}><span className="filters-toggle-label">Filtros</span><span className="filters-toggle-value">{year} · {county ? `${county.name}, ${county.state_code}` : 'Sin selección'}</span><span className="filters-chevron" aria-hidden="true" /></button>
      <div id="county-filters" className={`filters${filtersOpen ? ' open' : ''}`}><label>Año objetivo<select value={year} disabled={!years.length} onChange={e => { setYear(Number(e.target.value)); setFiltersOpen(false); }}>{years.map(y => <option key={y}>{y}</option>)}</select></label><label>Estado<select value={state} disabled={!counties.length} onChange={e => setFips(counties.find(c => c.state_code === e.target.value)!.county_fips)}>{[...new Map(counties.map(c => [c.state_code, c.state])).entries()].map(([code, name]) => <option key={code} value={code}>{name}</option>)}</select></label><label className="county-filter">Condado<select value={fips} disabled={!counties.length} onChange={e => { setFips(e.target.value); setFiltersOpen(false); }}>{counties.filter(c => c.state_code === state).map(c => <option key={c.county_fips} value={c.county_fips}>{c.name} · FIPS {c.county_fips}</option>)}</select></label></div>
      {error && <div className="panel error" role="alert">{error}</div>}
      {loading && <p role="status">Cargando resultados…</p>}
      {county && county.name_verified === false && !usesMocks && <div className="panel map-warning" role="status">Este código no coincide con los catálogos de condados de 2020/2025. Su predicción se conserva para revisión, pero no representa una ubicación validada.</div>}
      {state && <CountyMap key={catalogVersion} state={state} year={year} fips={fips} onSelect={setFips} onStateSelect={code => { const match = counties.find(c => c.state_code === code && c.geometry_available); if (match) setFips(match.county_fips); }} />}
      {prediction && county && <>
        {page === 'Resumen general' && <><div className="metrics"><MetricCard label={isReference ? 'Referencia histórica de al menos un evento' : 'Probabilidad de al menos un evento'} value={probability} note={prediction.is_demo ? 'Valor ficticio · demostración' : reference ? `${reference.years_with_event} de ${reference.years_observed} años con evento (${reference.first_year}–${reference.last_year}) · no es el modelo` : undefined} /><MetricCard label="Condado seleccionado" value={`${county.name}, ${county.state_code}`} /><MetricCard label="Periodo de la estimación" value={`Ene–dic ${year}`} /></div>
        <p className={`notice${isReference ? ' reference-notice' : ''}`} role="note">{prediction.is_demo ? 'Datos de demostración, sin modelo entrenado.' : isReference ? `Este condado no estaba en el dataset con el que se entrenó el modelo, así que el modelo no lo estima. El valor mostrado es una referencia histórica: la proporción de años${reference ? ` ${reference.first_year}–${reference.last_year}` : ''} en que NOAA registró al menos un evento relacionado con inundaciones. En el mapa aparece rayado.` : 'Estimación experimental: no es un pronóstico meteorológico.'}</p>
        <RiskActions probability={prediction.probability} probabilityText={probability} year={year} isDemo={prediction.is_demo} isReference={isReference} />
        {prediction.factors.length > 0 && <section className="panel"><h2>Sobre la estimación</h2><p>{prediction.is_demo ? 'Ejemplos ficticios de factores.' : 'Factores asociados, no causas.'}</p><ol>{prediction.factors.map(factor => <li key={factor}>{factor}</li>)}</ol></section>}</>}
        <section className="panel"><h2>Historial de eventos relacionados · {county.name}</h2><p>{history.some(h => h.is_demo) ? 'Valores ficticios para desarrollar la interfaz.' : `Eventos NOAA relacionados con inundaciones por año, ${history[0]?.year ?? ''}–${history[history.length - 1]?.year ?? ''}. Toca una barra para ver qué pasó ese año.`}</p>{!prediction.is_demo && !official && <p className="notice" role="note">Para completar los años que faltan y {new Date().getFullYear()} (parcial) con NOAA y FEMA, ejecuta una vez <code>python -m api.scripts.fetch_official_history</code> y recarga la página.</p>}<HistoryChart key={fips} entries={history} official={official} fips={prediction.is_demo ? undefined : fips} targetYear={year} countyName={county.name} /></section>
        <details className="panel more-details"><summary>Más detalles de la estimación</summary><dl>
          <dt>Qué cuenta como evento</dt><dd>Al menos un evento NOAA relacionado con inundaciones en el año: inundaciones, lluvia fuerte, huracanes y marejadas. Es una etiqueta amplia, no solo inundaciones.</dd>
          <dt>Datos</dt><dd>Hasta {prediction.data_cutoff.slice(0, 4)} (corte {prediction.data_cutoff}), con un desfase de {prediction.horizon_years ?? '—'} años respecto al año estimado. Cobertura limitada a los registros NOAA disponibles.</dd>
          {reference ? <><dt>Método</dt><dd>Referencia histórica NOAA, no el modelo entrenado: {reference.formula} = ({reference.years_with_event} + 1) / ({reference.years_observed} + 2). Fuente: NOAA Storm Events, versión {reference.source_version}. Alaska y Connecticut se ubican con las coordenadas de cada evento porque NOAA los registra por zonas y condados antiguos.</dd></> :
          <><dt>Modelo</dt><dd>Versión {prediction.model_version} · generado el {new Date(prediction.generated_at).toLocaleString('es')}{prediction.input_snapshot_at && ` · instantánea de fuentes del ${new Date(prediction.input_snapshot_at).toLocaleDateString('es')}`}{isDemo && ' · demostración, sin modelo entrenado'}</dd></>}
          {!prediction.factors.length && <><dt>Explicación</dt><dd>Este archivo no incluye explicaciones individuales; no se atribuyen factores ni causas a este resultado.</dd></>}
          <dt>Condado</dt><dd>{county.name}, {county.state} · FIPS {county.county_fips}</dd>
        </dl><p>Cómo se entrena y evalúa: <button type="button" className="link-button" onClick={() => goTo('Metodología')}>ver Metodología</button>.</p></details>
      </>}
    </>}
    </main>
    <nav className="mobile-tabbar" aria-label="Navegación móvil">{NAV.map(item => <button key={item.key} type="button" aria-current={page === item.key ? 'page' : undefined} className={page === item.key ? 'active' : ''} onClick={() => goTo(item.key)}>{item.icon}<span>{item.short}</span></button>)}</nav>
    </div>;
}
