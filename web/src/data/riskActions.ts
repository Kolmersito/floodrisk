// Bloque "Qué hacer según tu riesgo". Textos fijos, sin API ni modelo.
// Cada acción se verificó contra la página oficial indicada en `source` (29 de noviembre de 2026).
// Los niveles usan los mismos cortes que la leyenda del mapa (25 %, 50 %, 75 %).

export interface RiskSource { label: string; url: string }
export interface RiskAction { text: string; source: RiskSource }
export interface RiskLevel {
  id: 'bajo' | 'moderado' | 'alto' | 'muy-alto';
  label: string;
  min: number; // probabilidad mínima (incluida)
  meaning: string;
  actions: RiskAction[];
}

const READY_FLOODS: RiskSource = { label: 'Ready.gov · Floods', url: 'https://www.ready.gov/floods' };
const READY_KIT: RiskSource = { label: 'Ready.gov · Build a Kit', url: 'https://www.ready.gov/kit' };
const FEMA_MSC: RiskSource = { label: 'FEMA · Flood Map Service Center', url: 'https://msc.fema.gov/portal/home' };
const FLOODSMART: RiskSource = { label: 'FEMA · FloodSmart (NFIP)', url: 'https://www.floodsmart.gov/' };
const NWS_WATCH: RiskSource = { label: 'NOAA · NWS, Flood Watch vs. Flood Warning', url: 'https://www.weather.gov/safety/flood-watch-warning' };
const NWS_TADD: RiskSource = { label: 'NOAA · NWS, “Turn Around Don’t Drown”', url: 'https://www.weather.gov/safety/flood-turn-around-dont-drown' };

const MAPA: RiskAction = { text: 'Consulta el mapa oficial de zonas inundables de FEMA para conocer el tipo de riesgo de tu zona.', source: FEMA_MSC };
const ALERTAS: RiskAction = { text: 'Inscríbete en el sistema de alertas de tu comunidad; la radio NOAA Weather Radio también emite avisos.', source: READY_FLOODS };
const NO_CRUZAR: RiskAction = { text: 'Nunca camines ni manejes por calles inundadas: 30 cm de agua corriendo arrastran a la mayoría de los autos.', source: NWS_TADD };
const VIGILANCIA: RiskAction = { text: 'Aprende la diferencia: “Flood Watch” (vigilancia) significa que es posible; “Flood Warning” (aviso), que ya ocurre o es inminente.', source: NWS_WATCH };
const SEGURO: RiskAction = { text: 'Revisa tu seguro: la mayoría de las pólizas de vivienda no cubren inundaciones. Infórmate sobre el seguro del NFIP.', source: FLOODSMART };
const SEGURO_30: RiskAction = { text: 'Si contratas seguro contra inundación, hazlo con tiempo: suele tardar hasta 30 días en entrar en vigor.', source: READY_FLOODS };
const KIT: RiskAction = { text: 'Arma un kit de emergencia con agua (un galón por persona al día, para varios días) y comida no perecedera.', source: READY_KIT };
const PLAN: RiskAction = { text: 'Haz un plan para tu hogar (incluidas mascotas) y practica las rutas de evacuación.', source: READY_FLOODS };
const DOCUMENTOS: RiskAction = { text: 'Guarda tus documentos importantes en un recipiente impermeable y haz copias digitales protegidas.', source: READY_FLOODS };
const EVACUAR: RiskAction = { text: 'Si las autoridades ordenan evacuar, hazlo de inmediato.', source: READY_FLOODS };

export const RISK_LEVELS: RiskLevel[] = [
  { id: 'bajo', label: 'Bajo', min: 0,
    meaning: 'El modelo estima menos de 1 posibilidad en 4 de al menos un evento en el año. Bajo no significa cero: una sola tormenta basta.',
    actions: [MAPA, ALERTAS, NO_CRUZAR] },
  { id: 'moderado', label: 'Moderado', min: 0.25,
    meaning: 'Hay una posibilidad real de al menos un evento en el año. Vale la pena prepararse sin alarmarse.',
    actions: [ALERTAS, SEGURO, KIT, VIGILANCIA] },
  { id: 'alto', label: 'Alto', min: 0.5,
    meaning: 'Es más probable que ocurra al menos un evento a que no ocurra. Conviene tener la preparación lista antes de la temporada de lluvias.',
    actions: [PLAN, SEGURO_30, DOCUMENTOS, VIGILANCIA] },
  { id: 'muy-alto', label: 'Muy alto', min: 0.75,
    meaning: 'El modelo estima 3 posibilidades en 4 o más de al menos un evento en el año. Aun así no es certeza, y un evento no siempre significa daños en tu casa.',
    actions: [PLAN, SEGURO_30, EVACUAR, NO_CRUZAR] }
];

export function riskLevelFor(probability: number): RiskLevel {
  return [...RISK_LEVELS].reverse().find(level => probability >= level.min) ?? RISK_LEVELS[0];
}
