// Preguntas del miniquiz "Aprende". Datos fijos, sin API.
// Cada dato se verificó contra la página oficial indicada en `source` (noviembre de 2026).
// Las conversiones a centímetros son aproximadas y propias; las fuentes usan pulgadas y pies.

export interface QuizSource {
  label: string;
  url: string;
}

export interface QuizQuestion {
  id: string;
  question: string;
  options: string[];
  answer: number; // índice de la opción correcta
  fact: string;   // dato que aparece al voltear la tarjeta
  source: QuizSource;
}

const NWS_TADD: QuizSource = { label: 'NOAA · National Weather Service, “Turn Around Don’t Drown”', url: 'https://www.weather.gov/safety/flood-turn-around-dont-drown' };
const NWS_WATCH: QuizSource = { label: 'NOAA · National Weather Service, Flood Watch vs. Flood Warning', url: 'https://www.weather.gov/safety/flood-watch-warning' };
const READY: QuizSource = { label: 'Ready.gov · Floods', url: 'https://www.ready.gov/floods' };
const FLOODSMART: QuizSource = { label: 'FEMA · FloodSmart (NFIP)', url: 'https://www.floodsmart.gov/' };
const FLOODSMART_BUY: QuizSource = { label: 'FEMA · FloodSmart, Buy a Policy', url: 'https://www.floodsmart.gov/get-insured/buy-a-policy' };

export const QUIZ: QuizQuestion[] = [
  {
    id: 'derribar',
    question: '¿Cuánta agua en movimiento basta para derribar a una persona adulta?',
    options: ['6 pulgadas (≈ 15 cm)', '2 pies (≈ 60 cm)', '1 metro', 'Solo si llega a la cintura'],
    answer: 0,
    fact: 'Bastan 6 pulgadas (unos 15 cm) de agua de inundación que corre rápido para tumbar a un adulto. Por eso nunca se debe caminar por una calle inundada.',
    source: NWS_TADD
  },
  {
    id: 'autos',
    question: '¿Cuánta agua corriendo puede llevarse la mayoría de los autos?',
    options: ['3 pies (≈ 90 cm)', '12 pulgadas (≈ 30 cm)', '4 pies (≈ 1.2 m)', 'Ninguna: un auto pesa demasiado'],
    answer: 1,
    fact: 'Solo 12 pulgadas (unos 30 cm) de agua corriendo arrastran a la mayoría de los autos, y 2 pies (unos 60 cm) pueden llevarse SUV y camionetas.',
    source: NWS_TADD
  },
  {
    id: 'ahogamientos',
    question: '¿Dónde ocurren más de la mitad de los ahogamientos relacionados con inundaciones?',
    options: ['En casa, en el sótano', 'Nadando en ríos crecidos', 'Dentro de un vehículo que entra al agua', 'En la playa durante tormentas'],
    answer: 2,
    fact: 'Según los CDC, citados por el Servicio Meteorológico Nacional, más de la mitad de los ahogamientos por inundación ocurren cuando se conduce un vehículo hacia agua peligrosa. Lema oficial: “Turn Around, Don’t Drown” (da la vuelta, no te ahogues).',
    source: NWS_TADD
  },
  {
    id: 'aviso',
    question: 'Si el Servicio Meteorológico emite una “Flood Warning” (advertencia de inundación), significa que…',
    options: ['Las condiciones son favorables para que haya inundación', 'La inundación es inminente o ya está ocurriendo', 'Hubo una inundación la semana pasada', 'Es solo un simulacro'],
    answer: 1,
    fact: 'Una Flood Warning se emite cuando la inundación es inminente o ya ocurre. Una Flood Watch (vigilancia) indica que las condiciones son favorables: es posible, pero no seguro.',
    source: NWS_WATCH
  },
  {
    id: 'seguro-hogar',
    question: '¿El seguro de vivienda común cubre daños por inundación?',
    options: ['Sí, siempre', 'Solo en Florida', 'En la mayoría de los casos, no', 'Sí, si la casa es nueva'],
    answer: 2,
    fact: 'La mayoría de los seguros de vivienda no cubren daños por inundación. Para eso existe un seguro aparte, como el del Programa Nacional de Seguros contra Inundaciones (NFIP) de FEMA.',
    source: FLOODSMART
  },
  {
    id: 'espera',
    question: 'Si compras hoy una póliza del NFIP, ¿cuándo empieza normalmente a protegerte?',
    options: ['De inmediato', 'A las 24 horas', 'A los 30 días', 'Al año siguiente'],
    answer: 2,
    fact: 'Las pólizas tardan 30 días en entrar en vigor, con algunas excepciones (por ejemplo, al comprarla junto con una hipoteca). Hay que contratarla antes de que llegue la tormenta.',
    source: FLOODSMART_BUY
  },
  {
    id: 'fuera-zona',
    question: '¿Qué parte de los reclamos al NFIP viene de zonas que NO son de alto riesgo?',
    options: ['Prácticamente ninguno', 'Casi un tercio', 'Exactamente la mitad', 'Más del 90 %'],
    answer: 1,
    fact: 'Casi un tercio de los reclamos al seguro del NFIP provienen de fuera de las zonas de alto riesgo. Vivir lejos de una zona marcada no significa estar a salvo.',
    source: FLOODSMART
  },
  {
    id: 'comun',
    question: '¿Cuál es el desastre más común en Estados Unidos?',
    options: ['Los tornados', 'Los incendios forestales', 'Las inundaciones', 'Los terremotos'],
    answer: 2,
    fact: 'Las inundaciones son el desastre más común en Estados Unidos. Ante una, no camines, nades ni conduzcas por el agua, y aléjate de puentes sobre corrientes rápidas.',
    source: READY
  }
];
