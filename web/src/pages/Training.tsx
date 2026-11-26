import { useEffect, useRef, useState } from 'react';
import { activateTraining, getTraining, getTrainingResults, listTraining, startTraining } from '../services/training';
import type { TrainingJob, TrainingResults } from '../services/training';
import { CalibrationChart, CoefficientBars, ConfusionMatrix, CurveChart } from '../components/TrainingCharts';

const VARIABLES: Record<string, string> = {
  storm_event_count: 'Eventos NOAA totales', flood_related_event_count: 'Eventos relacionados con inundación',
  storm_total_damage_usd: 'Daños NOAA (log USD)', storm_injuries: 'Heridos NOAA', storm_deaths: 'Muertes NOAA',
  nfip_claim_count: 'Reclamos NFIP', nfip_paid_loss_usd: 'Pérdida pagada NFIP (log USD)',
  high_severity_claim_count: 'Reclamos NFIP graves', nfip_negative_adjustment: 'Ajuste NFIP negativo',
  fema_declaration_count: 'Declaraciones FEMA', noaa_history_years: 'Años con registro NOAA (de 3)'
};
const LAGS = ['año base', 'año base −1', 'año base −2'];
export function variableLabel(name: string) {
  const missing = name.startsWith('missingindicator_');
  const raw = missing ? name.slice('missingindicator_'.length) : name;
  const match = raw.match(/^(.*)_lag(\d)$/);
  const text = match ? `${VARIABLES[match[1]] || match[1]} (${LAGS[Number(match[2])]})` : VARIABLES[raw] || raw;
  return missing ? `Sin dato: ${text}` : text;
}
const pct = (v: number | null | undefined, d = 1) => v == null ? '—' : `${(100 * v).toFixed(d)}%`;
const num = (v: number | null | undefined, d = 3) => v == null ? '—' : v.toFixed(d);
const ORDER = ['logistica', 'arboles_potenciados', 'referencia_constante'];

export function Training({ onActivated }: { onActivated: () => void }) {
  const [file, setFile] = useState<File>();
  const [boosting, setBoosting] = useState(true);
  const [job, setJob] = useState<TrainingJob>();
  const [results, setResults] = useState<TrainingResults>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [cmModel, setCmModel] = useState('');
  const timer = useRef<number | undefined>(undefined);

  const follow = (id: string) => {
    window.clearTimeout(timer.current);
    getTraining(id).then(state => {
      setJob(state);
      if (state.status === 'terminado') getTrainingResults(id).then(r => { setResults(r); setCmModel(r.selected_model); }).catch(e => setError(e.message));
      else if (state.status !== 'error') timer.current = window.setTimeout(() => follow(id), 1000);
    }).catch(e => setError(e.message));
  };
  useEffect(() => {
    listTraining().then(jobs => { const last = jobs[0]; if (last) follow(last.id); }).catch(() => undefined);
    return () => window.clearTimeout(timer.current);
  }, []);

  const submit = async () => {
    if (!file) return;
    setError(''); setResults(undefined); setBusy(true);
    try { const created = await startTraining(file, boosting); setJob(created); follow(created.id); }
    catch (e) { setError(e instanceof Error ? e.message : 'No se pudo iniciar el entrenamiento.'); }
    finally { setBusy(false); }
  };
  const activate = async () => {
    if (!job) return;
    setBusy(true); setError('');
    try { await activateTraining(job.id); follow(job.id); onActivated(); }
    catch (e) { setError(e instanceof Error ? e.message : 'No se pudo activar.'); }
    finally { setBusy(false); }
  };
  const running = job && (job.status === 'en_cola' || job.status === 'en_curso');

  return <div className="training">
    <section className="panel">
      <h2>Entrenar el modelo</h2>
      <p>Sube el ZIP original <em>Riesgo de inundaciones para seguros en USA</em> (NOAA, NFIP y FEMA por condado y año) o el paquete exportado desde Colab que incluye <code>tabla_entrenamiento.csv</code>. Máximo 50 MB. El archivo se copia; el original no se modifica.</p>
      <div className="upload-row">
        <label className="file-input">Archivo ZIP<input type="file" accept=".zip,application/zip" disabled={busy || !!running} onChange={e => setFile(e.target.files?.[0])} /></label>
        <label className="check"><input type="checkbox" checked={boosting} disabled={busy || !!running} onChange={e => setBoosting(e.target.checked)} />Comparar también con árboles potenciados</label>
        <button className="primary" disabled={!file || busy || !!running} onClick={submit}>{running ? 'Entrenando…' : 'Entrenar'}</button>
      </div>
      <small>Partición temporal: entrenamiento con años objetivo 2005–2022, validación 2023 (elige el modelo por Brier), prueba 2024–2025 y emisión 2027 con datos hasta 2025.</small>
    </section>
    {error && <div className="panel error" role="alert">{error}</div>}
    {job && <section className="panel">
      <h2>Avance {job.kind === 'paquete' ? '· paquete de Colab' : '· dataset original'}</h2>
      <div className="progress" role="progressbar" aria-valuenow={Math.round(job.progress * 100)} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${job.progress * 100}%` }} /></div>
      <ol className="steps">{job.steps.map(s => <li key={s.key} className={`step-${s.state}`}><span className="step-dot" aria-hidden="true" /><div><strong>{s.label}</strong>{s.message && <small>{s.message}</small>}</div></li>)}</ol>
      {job.status === 'error' && <p className="error-text">Error: {job.error}</p>}
      <small>{job.filename} · iniciado {new Date(job.created_at).toLocaleString('es')}</small>
    </section>}
    {results && job?.status === 'terminado' && <Results results={results} job={job} cmModel={cmModel} setCmModel={setCmModel} activate={activate} busy={busy} />}
  </div>;
}

function Results({ results, job, cmModel, setCmModel, activate, busy }: {
  results: TrainingResults; job: TrainingJob; cmModel: string; setCmModel: (m: string) => void; activate: () => void; busy: boolean;
}) {
  const label = (m: string) => results.model_labels[m] || m;
  const models = ORDER.filter(m => results.test[m]);
  const selected = results.selected_model;
  const sel = results.test[selected].metrics;
  const base = results.test.referencia_constante?.metrics;
  const cm = results.test[selected].confusion;
  const prevalence = sel.prevalence;
  const testYears = results.config.test_years.join('–');
  return <>
    <section className="panel">
      <h2>Resultado</h2>
      <div className="metrics">
        <article className="metric"><span>Modelo seleccionado (validación {results.config.validation_year})</span><strong>{label(selected)}</strong><small>Versión {results.model_version}</small></article>
        <article className="metric"><span>ROC-AUC en prueba {testYears}</span><strong>{num(sel.roc_auc)}</strong><small>Referencia constante: {num(base?.roc_auc)}</small></article>
        <article className="metric"><span>F1 en prueba (umbral {results.config.threshold})</span><strong>{num(sel.f1)}</strong><small>Precisión {pct(sel.precision)} · Recall {pct(sel.recall)}</small></article>
      </div>
      <p><strong>Cómo leerlo:</strong> en {testYears}, con umbral {results.config.threshold}, el modelo marcó como “con evento” a {(cm.tp + cm.fp).toLocaleString('es')} condados-año; acertó en {pct(sel.precision, 0)} de ellos (precisión) y detectó {pct(sel.recall, 0)} de los que realmente tuvieron al menos un evento (recall). Dejó pasar {cm.fn.toLocaleString('es')} casos (falsos negativos) y dio {cm.fp.toLocaleString('es')} falsas alarmas. La prevalencia es {pct(prevalence, 0)}, así que un clasificador que siempre diga “sí” tendría recall 100% y precisión {pct(prevalence, 0)}: por eso se comparan ROC-AUC, precisión promedio y Brier contra la referencia constante, no solo F1.</p>
      {sel.brier < (base?.brier ?? 1)
        ? <p>El modelo mejora a la referencia constante en Brier ({num(sel.brier)} frente a {num(base?.brier)}; menor es mejor) y en ROC-AUC, lo que indica valor predictivo moderado sobre los registros observados.</p>
        : <p>El modelo no mejora a la referencia constante en Brier: no se ha demostrado valor predictivo.</p>}
      {results.source === 'paquete_colab' && <p className="note">Entrenado en la app a partir de la tabla procesada del paquete de Colab. Esa tabla llega hasta el año base 2023, así que no alcanza para construir las variables de 2025: las predicciones 2027 del mapa son las del paquete ({results.predictions_summary.n.toLocaleString('es')} condados). Para que la app también genere la emisión 2027, sube el ZIP original completo.</p>}
      <div className="actions">
        {job.activated
          ? <p className="ok-text">Activo en el mapa: {job.activated.active_version} · {job.activated.count.toLocaleString('es')} predicciones para {job.activated.year}.</p>
          : <button className="primary" disabled={busy} onClick={activate}>Usar estos resultados en el mapa</button>}
        <small>Se crea un respaldo de la base antes de importar.</small>
      </div>
    </section>

    <section className="panel">
      <h2>Precisión, recall y F1 por modelo · prueba {testYears}</h2>
      <div className="table-wrap"><table className="data-table">
        <thead><tr><th>Modelo</th><th>Precisión</th><th>Recall</th><th>F1</th><th>Exactitud</th><th>ROC-AUC</th><th>Precisión promedio</th><th>Brier ↓</th></tr></thead>
        <tbody>{models.map(m => { const r = results.test[m].metrics; return <tr key={m} className={m === selected ? 'selected' : ''}>
          <td>{label(m)}{m === selected && ' ★'}</td><td>{pct(r.precision)}</td><td>{pct(r.recall)}</td><td>{num(r.f1)}</td><td>{pct(r.accuracy)}</td><td>{num(r.roc_auc)}</td><td>{num(r.average_precision)}</td><td>{num(r.brier)}</td></tr>; })}</tbody>
      </table></div>
      <small>★ elegido solo con validación {results.config.validation_year} (menor Brier). La prueba se consulta después y no cambia la elección. {results.test[models[0]].metrics.n.toLocaleString('es')} condados-año en prueba.</small>
      <h3>Selección en validación {results.config.validation_year}</h3>
      <div className="table-wrap"><table className="data-table">
        <thead><tr><th>Modelo</th><th>Brier ↓</th><th>ROC-AUC</th><th>Precisión promedio</th><th>F1</th></tr></thead>
        <tbody>{results.validation.map(r => <tr key={r.modelo} className={r.modelo === selected ? 'selected' : ''}><td>{label(r.modelo)}</td><td>{num(r.brier)}</td><td>{num(r.roc_auc)}</td><td>{num(r.average_precision)}</td><td>{num(r.f1)}</td></tr>)}</tbody>
      </table></div>
      {results.reproducibility && results.reproducibility.length > 0 && <>
        <h3>Reproducibilidad frente a Colab</h3>
        <div className="table-wrap"><table className="data-table">
          <thead><tr><th>Modelo</th><th>Brier app</th><th>Brier Colab</th><th>ROC-AUC app</th><th>ROC-AUC Colab</th></tr></thead>
          <tbody>{results.reproducibility.map(r => <tr key={r.modelo}><td>{label(r.modelo)}</td><td>{num(r.brier_app, 4)}</td><td>{num(r.brier_colab, 4)}</td><td>{num(r.roc_auc_app, 4)}</td><td>{num(r.roc_auc_colab, 4)}</td></tr>)}</tbody>
        </table></div>
        <small>Colab eligió {label(results.colab_selected || '')}. Diferencias pequeñas se deben a versiones de librerías.</small>
      </>}
    </section>

    <section className="panel">
      <h2>Matriz de confusión</h2>
      <label className="inline-select">Modelo<select value={cmModel} onChange={e => setCmModel(e.target.value)}>{models.map(m => <option key={m} value={m}>{label(m)}</option>)}</select></label>
      <ConfusionMatrix evaluation={results.test[cmModel] || results.test[selected]} label={label(cmModel)} />
      <small>Un falso negativo es un condado-año con evento que el modelo no marcó; un falso positivo, una falsa alarma. En un uso de seguros o protección civil los falsos negativos suelen ser más costosos, y el umbral 0.5 no está ajustado a ese costo.</small>
    </section>

    <section className="panel">
      <h2>Curvas ROC y precisión-recall · prueba {testYears}</h2>
      <div className="chart-grid">
        <CurveChart title="Curva ROC" xLabel="Tasa de falsos positivos" yLabel="Tasa de verdaderos positivos (recall)"
          series={models.map(m => ({ key: m, label: `${label(m)} · AUC ${num(results.test[m].metrics.roc_auc)}`, points: results.test[m].curves.roc, dashed: m === 'referencia_constante' }))}
          reference={[[0, 0], [1, 1]]} referenceLabel="Azar" />
        <CurveChart title="Curva precisión-recall" xLabel="Recall" yLabel="Precisión"
          series={models.filter(m => m !== 'referencia_constante').map(m => ({ key: m, label: `${label(m)} · AP ${num(results.test[m].metrics.average_precision)}`, points: results.test[m].curves.pr }))}
          reference={[[0, prevalence], [1, prevalence]]} referenceLabel={`Prevalencia (${pct(prevalence, 0)})`} />
      </div>
      <small>La ROC muestra cómo cambian aciertos y falsas alarmas al mover el umbral; la diagonal es azar. La curva precisión-recall es más informativa cuando importa la clase positiva; la línea horizontal es la precisión de marcar todo como positivo.</small>
    </section>

    <section className="panel">
      <h2>Interpretación del modelo</h2>
      <div className="chart-grid">
        <div>
          <h3>Coeficientes de la regresión logística</h3>
          <CoefficientBars rows={results.coefficients} labelFor={variableLabel} />
          <small>Coeficientes con variables estandarizadas (12 de mayor magnitud; se omiten los indicadores de estado). Positivo: se asocia con mayor probabilidad de al menos un evento. Son asociaciones, no causas.</small>
        </div>
        <CalibrationChart evaluation={results.test[selected]} label={label(selected)} model={selected} />
      </div>
      <small>Calibración: si los puntos siguen la diagonal, un 70% predicho ocurre cerca del 70% de las veces. Mostrarla no significa que el modelo se haya calibrado.</small>
    </section>

    <section className="panel">
      <h2>Datos utilizados</h2>
      <div className="table-wrap"><table className="data-table">
        <thead><tr><th>Partición</th><th>Filas</th><th>Años objetivo</th><th>Prevalencia</th></tr></thead>
        <tbody>{Object.entries(results.splits).map(([name, s]) => <tr key={name}><td>{name}</td><td>{s.filas.toLocaleString('es')}</td><td>{s.anios[0]}–{s.anios[s.anios.length - 1]}</td><td>{pct(s.prevalencia)}</td></tr>)}</tbody>
      </table></div>
      {results.exclusions.length > 0 && <small>Exclusiones por política geográfica: {results.exclusions.map(e => `${e.source} ${e.reason.replace(/_/g, ' ')}: ${e.filas.toLocaleString('es')}`).join(' · ')}.</small>}
      <details><summary>Registro del proceso</summary><ol className="log">{results.log.map((l, i) => <li key={i}>{l}</li>)}</ol></details>
    </section>
  </>;
}
