const base = (import.meta.env.VITE_API_URL || 'http://localhost:8000/api').replace(/\/$/, '');

export interface TrainingStep { key: string; label: string; state: 'pendiente' | 'en_curso' | 'hecho' | 'error'; message: string }
export interface TrainingJob {
  id: string; kind: 'dataset' | 'paquete'; filename: string; status: 'en_cola' | 'en_curso' | 'terminado' | 'error';
  progress: number; steps: TrainingStep[]; created_at: string; finished_at: string | null; error: string | null;
  activated: null | { at: string; active_version: string; count: number; year: number };
}
export interface Metrics { roc_auc: number | null; average_precision: number | null; brier: number; precision: number; recall: number; f1: number; accuracy: number; n: number; prevalence: number }
export interface Evaluation {
  metrics: Metrics; confusion: { tn: number; fp: number; fn: number; tp: number; threshold: number };
  curves: { roc: [number, number][]; pr: [number, number][] };
  calibration: { predicho: number; observado: number; n: number }[];
}
export interface TrainingResults {
  model_version: string; selected_model: string; model_labels: Record<string, string>;
  config: { target_year: number; last_complete_year: number; train_end: number; validation_year: number; test_years: number[]; threshold: number; horizon: number };
  splits: Record<string, { filas: number; anios: number[]; prevalencia: number }>;
  validation: ({ modelo: string } & Metrics)[];
  test: Record<string, Evaluation>;
  test_by_year: ({ modelo: string; year: number } & Metrics)[];
  coefficients: { variable: string; coeficiente: number }[];
  reproducibility?: { modelo: string; brier_app: number; brier_colab: number; roc_auc_app: number; roc_auc_colab: number }[];
  colab_selected?: string;
  source: 'dataset_original' | 'paquete_colab'; emission_source: string;
  exclusions: { source: string; reason: string; filas: number }[];
  predictions_summary: { n: number; mean: number; histogram: number[] };
  log: string[];
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try { response = await fetch(`${base}${path}`, init); }
  catch { throw new Error('No se pudo conectar con la API. Comprueba que esté iniciada.'); }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : `Error del servidor (${response.status}).`);
  }
  return response.json();
}

export const startTraining = (file: File, includeBoosting: boolean) =>
  call<TrainingJob>(`/training?filename=${encodeURIComponent(file.name)}&include_boosting=${includeBoosting}`,
    { method: 'POST', headers: { 'Content-Type': 'application/zip' }, body: file });
export const listTraining = () => call<TrainingJob[]>('/training');
export const getTraining = (id: string) => call<TrainingJob>(`/training/${id}`);
export const getTrainingResults = (id: string) => call<TrainingResults>(`/training/${id}/results`);
export const activateTraining = (id: string) => call<{ active_version: string; count: number; year: number }>(`/training/${id}/activate`, { method: 'POST' });
