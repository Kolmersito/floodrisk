import { riskLevelFor } from '../data/riskActions';

interface Props { probability: number; probabilityText: string; year: number; isDemo?: boolean; isReference?: boolean }

// Bloque informativo junto a la predicción: qué significa el nivel y qué hacer.
export function RiskActions({ probability, probabilityText, year, isDemo, isReference }: Props) {
  const level = riskLevelFor(probability);
  return <section className={`panel risk-actions risk-${level.id}`} aria-labelledby="risk-actions-title">
    <div className="risk-head">
      <h2 id="risk-actions-title">Qué hacer según tu riesgo</h2>
      <span className="risk-pill">Nivel {level.label.toLowerCase()} · {probabilityText}</span>
    </div>
    <p className="risk-meaning">{isReference ? level.meaning.replace('El modelo estima', 'Según la historia de NOAA hay') : level.meaning}</p>
    <p className="risk-caveat">Es una probabilidad estimada para {year}, no una certeza ni un pronóstico del tiempo: puede haber eventos con nivel bajo y años sin eventos con nivel alto.{isDemo && ' Valor de demostración.'}{isReference && ' En este condado el nivel sale de la frecuencia histórica de NOAA, no del modelo.'}</p>
    <ol className="risk-list">{level.actions.map(action => <li key={action.text}><span>{action.text}</span><a href={action.source.url} target="_blank" rel="noopener noreferrer">Fuente: {action.source.label}</a></li>)}</ol>
    <p className="risk-foot">Ante una emergencia, sigue siempre las indicaciones de las autoridades locales y del Servicio Meteorológico Nacional (NWS).</p>
  </section>;
}
