import { useEffect, useRef, useState } from 'react';
import { QUIZ } from '../data/quiz';

export function Learn() {
  const [index, setIndex] = useState(0);
  const [picked, setPicked] = useState<number | null>(null);
  const [score, setScore] = useState(0);
  const [done, setDone] = useState(false);
  const backRef = useRef<HTMLDivElement>(null);
  const frontRef = useRef<HTMLHeadingElement>(null);
  const first = useRef(true);

  const q = QUIZ[index];
  const flipped = picked !== null;
  const correct = picked === q.answer;

  // Mueve el foco a la cara visible para lectores de pantalla y teclado.
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    if (flipped) backRef.current?.focus();
    else frontRef.current?.focus();
  }, [flipped, index]);

  const choose = (option: number) => {
    if (flipped) return;
    setPicked(option);
    if (option === q.answer) setScore(s => s + 1);
  };
  const next = () => {
    if (index + 1 >= QUIZ.length) { setDone(true); return; }
    setPicked(null);
    setIndex(i => i + 1);
  };
  const restart = () => { setIndex(0); setPicked(null); setScore(0); setDone(false); };

  return <section className="learn">
    <div className="panel learn-intro">
      <h2>Aprende sobre inundaciones</h2>
      <p>Responde {QUIZ.length} preguntas rápidas. Al elegir, la tarjeta se voltea con el dato y su fuente oficial para que puedas comprobarlo.</p>
    </div>

    {done ? <div className="panel learn-result" role="status">
      <span className="learn-score">{score}<small>/{QUIZ.length}</small></span>
      <h2>{score === QUIZ.length ? '¡Perfecto!' : score >= QUIZ.length * 0.6 ? '¡Bien hecho!' : 'Cada dato cuenta'}</h2>
      <p>Lo más importante: si ves una calle inundada, da la vuelta. Consulta los avisos del Servicio Meteorológico Nacional y las guías de Ready.gov y FEMA.</p>
      <button type="button" className="primary" onClick={restart}>Volver a intentarlo</button>
    </div> : <>
      <div className="learn-progress" aria-label={`Pregunta ${index + 1} de ${QUIZ.length}`}>
        {QUIZ.map((item, i) => <span key={item.id} className={i < index ? 'past' : i === index ? 'current' : ''} />)}
        <small>{index + 1} / {QUIZ.length}</small>
      </div>

      <div className={`flip-card${flipped ? ' flipped' : ''}`}>
        <div className="flip-inner">
          <div className="flip-face flip-front" aria-hidden={flipped} inert={flipped || undefined}>
            <span className="learn-kicker">Pregunta {index + 1}</span>
            <h3 ref={frontRef} tabIndex={-1}>{q.question}</h3>
            <div className="learn-options">
              {q.options.map((option, i) => <button key={option} type="button" onClick={() => choose(i)}>
                <span className="learn-letter" aria-hidden="true">{String.fromCharCode(65 + i)}</span>{option}
              </button>)}
            </div>
          </div>

          <div className={`flip-face flip-back ${correct ? 'is-correct' : 'is-wrong'}`} aria-hidden={!flipped} inert={!flipped || undefined} ref={backRef} tabIndex={-1} role="region" aria-live="polite" aria-label="Respuesta">
            {flipped && <>
              <span className="learn-verdict">{correct ? '✓ ¡Correcto!' : '✗ No exactamente'}</span>
              {!correct && <p className="learn-answer">Respuesta correcta: <strong>{q.options[q.answer]}</strong></p>}
              <p className="learn-fact">{q.fact}</p>
              <p className="learn-source">Fuente: <a href={q.source.url} target="_blank" rel="noopener noreferrer">{q.source.label}</a></p>
              <button type="button" className="primary" onClick={next}>{index + 1 >= QUIZ.length ? 'Ver resultado' : 'Siguiente pregunta'}</button>
            </>}
          </div>
        </div>
      </div>
    </>}
  </section>;
}
