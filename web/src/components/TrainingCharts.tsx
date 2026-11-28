import type { Evaluation } from '../services/training';

export const MODEL_COLORS: Record<string, string> = {
  logistica: '#7c3aed', arboles_potenciados: '#d9822b', referencia_constante: '#8a9bb0'
};
const W = 360, H = 300, P = { l: 46, r: 14, t: 14, b: 42 };
const sx = (v: number) => P.l + v * (W - P.l - P.r);
const sy = (v: number) => H - P.b - v * (H - P.t - P.b);
const path = (points: [number, number][]) => points.map(([x, y], i) => `${i ? 'L' : 'M'}${sx(x).toFixed(1)},${sy(y).toFixed(1)}`).join('');

interface Series { key: string; label: string; points: [number, number][]; dashed?: boolean }

export function CurveChart({ title, xLabel, yLabel, series, reference, referenceLabel }: {
  title: string; xLabel: string; yLabel: string; series: Series[];
  reference?: [number, number][]; referenceLabel?: string;
}) {
  const ticks = [0, .25, .5, .75, 1];
  return <figure className="curve-chart">
    <figcaption>{title}</figcaption>
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title}>
      {ticks.map(t => <g key={t}>
        <line x1={sx(0)} x2={sx(1)} y1={sy(t)} y2={sy(t)} className="grid" />
        <line y1={sy(0)} y2={sy(1)} x1={sx(t)} x2={sx(t)} className="grid" />
        <text x={P.l - 8} y={sy(t) + 4} textAnchor="end">{t}</text>
        <text x={sx(t)} y={H - P.b + 16} textAnchor="middle">{t}</text>
      </g>)}
      {reference && <path d={path(reference)} className="reference" />}
      {series.map(s => <path key={s.key} d={path(s.points)} fill="none" stroke={MODEL_COLORS[s.key] || '#2b2240'}
        strokeWidth={2.2} strokeDasharray={s.dashed ? '5 4' : undefined} />)}
      <text x={(sx(0) + sx(1)) / 2} y={H - 6} textAnchor="middle" className="axis-label">{xLabel}</text>
      <text transform={`translate(12 ${(sy(0) + sy(1)) / 2}) rotate(-90)`} textAnchor="middle" className="axis-label">{yLabel}</text>
    </svg>
    <ul className="legend">
      {series.map(s => <li key={s.key}><span style={{ background: MODEL_COLORS[s.key] }} />{s.label}</li>)}
      {reference && <li><span className="legend-reference" />{referenceLabel}</li>}
    </ul>
  </figure>;
}

export function ConfusionMatrix({ evaluation, label }: { evaluation: Evaluation; label: string }) {
  const { tn, fp, fn, tp, threshold } = evaluation.confusion;
  const total = tn + fp + fn + tp;
  const max = Math.max(tn, fp, fn, tp, 1);
  const cell = (value: number, name: string, good: boolean) =>
    <td className={good ? 'cm-good' : 'cm-bad'} style={{ ['--alpha' as string]: (0.15 + 0.75 * value / max).toFixed(2) }}>
      <strong>{value.toLocaleString('es')}</strong><small>{name} · {(100 * value / total).toFixed(1)}%</small></td>;
  return <figure className="confusion">
    <figcaption>Matriz de confusión · {label} · umbral {threshold}</figcaption>
    <table>
      <thead><tr><th /><th>Predicho: sin evento</th><th>Predicho: con evento</th></tr></thead>
      <tbody>
        <tr><th>Real: sin evento</th>{cell(tn, 'Verdaderos negativos', true)}{cell(fp, 'Falsos positivos', false)}</tr>
        <tr><th>Real: con evento</th>{cell(fn, 'Falsos negativos', false)}{cell(tp, 'Verdaderos positivos', true)}</tr>
      </tbody>
    </table>
  </figure>;
}

export function CoefficientBars({ rows, labelFor }: { rows: { variable: string; coeficiente: number }[]; labelFor: (v: string) => string }) {
  const max = Math.max(...rows.map(r => Math.abs(r.coeficiente)), 1e-9);
  return <div className="coef-list" role="list">
    {rows.map(r => <div className="coef-row" role="listitem" key={r.variable}>
      <span className="coef-name" title={r.variable}>{labelFor(r.variable)}</span>
      <span className="coef-track">
        <span className={`coef-bar ${r.coeficiente >= 0 ? 'pos' : 'neg'}`}
          style={{ width: `${50 * Math.abs(r.coeficiente) / max}%`, [r.coeficiente >= 0 ? 'left' : 'right']: '50%' }} />
      </span>
      <span className="coef-value">{r.coeficiente >= 0 ? '+' : ''}{r.coeficiente.toFixed(3)}</span>
    </div>)}
  </div>;
}

export function CalibrationChart({ evaluation, label, model }: { evaluation: Evaluation; label: string; model: string }) {
  const points = evaluation.calibration.map(c => [c.predicho, c.observado] as [number, number]);
  return <CurveChart title={`Calibración observada · ${label}`} xLabel="Probabilidad media predicha" yLabel="Frecuencia observada"
    series={[{ key: model, label, points }]} reference={[[0, 0], [1, 1]]} referenceLabel="Calibración perfecta" />;
}
