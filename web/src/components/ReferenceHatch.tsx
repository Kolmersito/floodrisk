// Rayado para los condados con "referencia histórica" (frecuencia NOAA), que no salen del modelo.
// Mismo color por nivel que el modelo, pero con franjas blancas para que nunca se confundan.
const BANDS = ['#dccbf7', '#a882e6', '#7444c9', '#3b1578'];

export function bandIndex(p: number): number {
  return p < 0.25 ? 0 : p < 0.5 ? 1 : p < 0.75 ? 2 : 3;
}

export function hatchFill(p: number): string {
  return `url(#ref-hatch-${bandIndex(p)})`;
}

export function hatchBackground(p: number): string {
  const color = BANDS[bandIndex(p)];
  return `repeating-linear-gradient(45deg, ${color} 0 4px, #ffffff 4px 6px)`;
}

/** Definiciones SVG compartidas (un solo juego por página basta: url(#id) funciona entre SVG). */
export function HatchDefs() {
  return <svg width="0" height="0" style={{ position: 'absolute' }} aria-hidden="true" focusable="false">
    <defs>
      {BANDS.map((color, index) => <pattern key={color} id={`ref-hatch-${index}`} width="6" height="6"
        patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <rect width="6" height="6" fill={color} />
        <rect width="2" height="6" fill="#ffffff" fillOpacity="0.85" />
      </pattern>)}
    </defs>
  </svg>;
}
