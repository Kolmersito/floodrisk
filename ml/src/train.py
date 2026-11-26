"""Entrenamiento reproducible de FloodRisk (lógica del cuaderno 03, experimental-v2-geo).

Flujo: lectura del ZIP original -> limpieza -> política geográfica -> unión ->
variables con desfase -> partición por años -> modelos -> selección por Brier en
validación -> evaluación en prueba -> reentrenamiento -> emisión del año objetivo
-> paquete de resultados compatible con ``api.scripts.import_colab`` y
``api.scripts.activate_version``.

Uso desde la terminal (raíz del proyecto):
    python -m ml.src.train --zip "data/raw/dataset.zip" --out ml/artifacts/mi_entrenamiento
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import io
import json
from pathlib import Path
from typing import Callable
import zipfile

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .evaluate import evaluate, metrics
from .features import build_dataset, make_features, split_by_year, validate_cutoff
from .prepare_data import clean, coverage_by_year, load_geo_policy, read_zip, restrict_geography

SEED = 42
MODEL_LABELS = {"referencia_constante": "Referencia constante", "logistica": "Regresión logística",
                "arboles_potenciados": "Árboles potenciados (HistGradientBoosting)"}
STEPS = [
    ("lectura", "Lectura y verificación del ZIP"),
    ("limpieza", "Limpieza de NOAA, NFIP y FEMA"),
    ("geografia", "Política geográfica v2 y unión de fuentes"),
    ("variables", "Construcción de variables con desfase"),
    ("particion", "Partición por años"),
    ("entrenamiento", "Entrenamiento y selección en validación"),
    ("prueba", "Evaluación en prueba (2024–2025)"),
    ("emision", "Reentrenamiento y predicción del año objetivo"),
    ("guardado", "Guardado del paquete de resultados"),
]


@dataclass
class TrainConfig:
    target_year: int = 2027
    last_complete_year: int = 2025
    first_target_year: int = 2005
    train_end: int = 2022
    validation_year: int = 2023
    test_years: list[int] = field(default_factory=lambda: [2024, 2025])
    threshold: float = 0.5
    include_boosting: bool = True
    model_version: str | None = None

    @property
    def horizon(self) -> int:
        return self.target_year - self.last_complete_year

    def check(self):
        assert self.horizon >= 1, "El año objetivo debe ser posterior al último año completo"
        assert self.train_end < self.validation_year < min(self.test_years)
        assert max(self.test_years) <= self.last_complete_year


def preprocessing(numeric_cols):
    return ColumnTransformer([
        ("numeric", Pipeline([("impute", SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)),
                              ("scale", StandardScaler())]), numeric_cols),
        ("state", OneHotEncoder(handle_unknown="ignore", sparse_output=False), ["state_fips"]),
    ], sparse_threshold=0)


def model_templates(numeric_cols, include_boosting=True):
    templates = {
        "referencia_constante": DummyClassifier(strategy="prior"),
        "logistica": Pipeline([("prepare", preprocessing(numeric_cols)),
                               ("model", LogisticRegression(max_iter=1500, random_state=SEED))]),
    }
    if include_boosting:
        templates["arboles_potenciados"] = Pipeline([("prepare", preprocessing(numeric_cols)), (
            "model", HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=15, min_samples_leaf=40,
                                                    l2_regularization=2, early_stopping=False, random_state=SEED))])
    return templates


def logistic_coefficients(pipeline, top=12):
    """Coeficientes estandarizados de la logística: asociación, no causalidad."""
    names = pipeline.named_steps["prepare"].get_feature_names_out()
    coefs = pipeline.named_steps["model"].coef_[0]
    rows = [{"variable": n.split("__", 1)[1], "coeficiente": float(c)}
            for n, c in zip(names, coefs) if n.startswith("numeric__")]
    rows.sort(key=lambda r: abs(r["coeficiente"]), reverse=True)
    return rows[:top]


def fit_models(train, validation, test, feature_cols, config: TrainConfig) -> dict:
    """Entrena con años <= train_end, selecciona por Brier en validación y evalúa todos en prueba.

    La prueba nunca interviene en la selección: solo se consulta después.
    """
    numeric_cols = [c for c in feature_cols if c != "state_fips"]
    templates = model_templates(numeric_cols, config.include_boosting)
    fitted, validation_rows = {}, []
    for name, template in templates.items():
        model = clone(template).fit(train[feature_cols], train.y)
        fitted[name] = model
        p = model.predict_proba(validation[feature_cols])[:, 1]
        validation_rows.append({"modelo": name, **metrics(validation.y, p, config.threshold)})
    validation_rows.sort(key=lambda r: r["brier"])
    selected = validation_rows[0]["modelo"]
    test_eval, test_rows, test_predictions = {}, [], None
    for name, model in fitted.items():
        p = model.predict_proba(test[feature_cols])[:, 1]
        test_eval[name] = evaluate(test.y, p, config.threshold)
        if name == selected:
            test_predictions = test[["county_fips", "target_year", "base_year", "y"]].assign(probability=p)
        for year, idx in test.groupby("target_year").groups.items():
            part = test.loc[idx]
            test_rows.append({"modelo": name, "year": int(year),
                              **metrics(part.y, model.predict_proba(part[feature_cols])[:, 1], config.threshold)})
    return {"templates": templates, "fitted": fitted, "validation_rows": validation_rows, "selected": selected,
            "test_eval": test_eval, "test_rows": test_rows, "test_predictions": test_predictions}


def run_training(zip_path: Path, output_dir: Path, config: TrainConfig | None = None,
                 progress: Callable[[str, str, float], None] | None = None) -> dict:
    config = config or TrainConfig()
    config.check()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc)
    version = config.model_version or "app-v2-geo-" + started.strftime("%Y%m%d-%H%M%S")
    log: list[str] = []

    def step(index, message):
        key, label = STEPS[index]
        log.append(f"{label}: {message}")
        if progress:
            progress(key, message, (index + 1) / len(STEPS))

    def mark(index):
        if progress:
            progress(STEPS[index][0], "en curso", index / len(STEPS))

    mark(0)
    raw = read_zip(zip_path)
    step(0, f"{sum(len(t) for t in raw.tables.values()):,} filas leídas; instantánea {raw.manifest.get('generated_at_utc', 'sin fecha')}")

    mark(1)
    data = clean(raw, config.last_complete_year)
    step(1, "; ".join(f"{q['tabla']}: {q['excluidas_geografia']} filas fuera de alcance" for q in data.quality))

    mark(2)
    policy = load_geo_policy()
    data = restrict_geography(data, policy, config.last_complete_year)
    step(2, f"{len(data.exclusions):,} filas excluidas por política geográfica; historia integrada de {len(data.history):,} filas")

    mark(3)
    dataset, feature_cols, without_base = build_dataset(data.storms, data.history, config.first_target_year,
                                                        config.last_complete_year, config.horizon)
    step(3, f"{len(dataset):,} ejemplos; {without_base:,} descartados por no tener fila NOAA en el año base; {len(feature_cols)} variables")

    mark(4)
    train, validation, test = split_by_year(dataset, config.train_end, config.validation_year, config.test_years)
    splits = {name: {"filas": int(len(part)), "anios": [int(y) for y in sorted(part.target_year.unique())],
                     "prevalencia": float(part.y.mean())}
              for name, part in [("entrenamiento", train), ("validacion", validation), ("prueba", test)]}
    step(4, f"entrenamiento {len(train):,}, validación {len(validation):,}, prueba {len(test):,}")

    mark(5)
    stage = fit_models(train, validation, test, feature_cols, config)
    selected = stage["selected"]
    step(5, f"seleccionado por Brier en {config.validation_year}: {MODEL_LABELS[selected]}")
    mark(6)
    sel = stage["test_eval"][selected]["metrics"]
    step(6, f"{MODEL_LABELS[selected]}: ROC-AUC {sel['roc_auc']:.3f}, Brier {sel['brier']:.3f}, F1 {sel['f1']:.3f}")

    mark(7)
    final_model = clone(stage["templates"][selected]).fit(dataset[feature_cols], dataset.y)
    eligible = data.storms.loc[data.storms.year == config.last_complete_year, ["county_fips"]].drop_duplicates()
    future = make_features(eligible.assign(target_year=config.target_year), data.history, config.horizon)
    assert future.storm_event_count_lag0.notna().all()
    cutoff = f"{config.last_complete_year}-12-31"
    validate_cutoff(config.target_year, cutoff)
    predictions = future[["county_fips", "target_year", "base_year", "noaa_history_years"]].copy()
    predictions["probability"] = final_model.predict_proba(future[feature_cols])[:, 1]
    predictions["state_fips"] = future.state_fips
    predictions["data_cutoff"] = cutoff
    predictions["model_version"] = version
    predictions["event_definition"] = "NOAA flood_related_event_count > 0 (definicion amplia)"
    predictions["is_demo"] = False
    predictions["is_experimental"] = True
    assert predictions.probability.between(0, 1).all()
    assert not predictions.duplicated(["county_fips", "target_year"]).any()
    if predictions.empty:
        raise ValueError(f"No hay condados con registro NOAA en {config.last_complete_year} para emitir predicciones")
    step(7, f"{len(predictions):,} predicciones para {config.target_year} con datos hasta {config.last_complete_year}")

    mark(8)
    limitations = [
        "Filtro Census 2025 y cuarentena de 48 pares de Georgia en 2025; no es auditoria integral de toda la serie.",
        "Evaluacion retrospectiva en anos ya observados; no prueba independiente nueva.",
        "Etiqueta amplia: incluye eventos relacionados, no solo inundaciones.",
        "Población condicionada a filas NOAA en año base y objetivo durante evaluación.",
        "No es probabilidad validada para todos los condados ni todos los eventos reales.",
        "Sin validación completa de catálogo FIPS ni instantáneas de publicación histórica.",
        "Probabilidades sin calibración adicional; 2026 parcial excluido.",
        "Modelo final reentrenado: métricas de prueba pertenecen a la versión previa al reentrenamiento.",
    ]
    metadata = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "model_name": selected, "model_version": version, "target_year": config.target_year,
        "last_feature_year": config.last_complete_year, "horizon_years": config.horizon,
        "label_training_end": int(dataset.target_year.max()), "feature_columns": feature_cols,
        "validation_year": config.validation_year, "test_years": config.test_years,
        "selection_metric": "validation_brier", "threshold": config.threshold,
        "source_zip_sha256": raw.zip_sha256, "source_generated_at": raw.manifest.get("generated_at_utc"),
        "versions": {"pandas": pd.__version__, "numpy": np.__version__, "sklearn": sklearn.__version__,
                     "joblib": joblib.__version__},
        "n_predictions": int(len(predictions)), "random_seed": SEED,
        "geographic_policy": policy["version"],
        "evaluation_status": "retrospective_reused_test_not_new_holdout",
        "trained_in": "floodrisk_app",
        "limitations": limitations,
    }
    results = {
        "model_version": version, "selected_model": selected, "model_labels": MODEL_LABELS,
        "config": {**asdict(config), "horizon": config.horizon},
        "splits": splits, "quality": data.quality,
        "exclusions": data.exclusions.groupby(["source", "reason"]).size().rename("filas").reset_index().to_dict("records"),
        "coverage": coverage_by_year(data.storms),
        "validation": stage["validation_rows"],
        "test": stage["test_eval"],
        "test_by_year": stage["test_rows"],
        "coefficients": logistic_coefficients(stage["fitted"]["logistica"]),
        "source": "dataset_original", "emission_source": "modelo_entrenado_en_la_app",
        "predictions_summary": {
            "n": int(len(predictions)), "mean": float(predictions.probability.mean()),
            "histogram": np.histogram(predictions.probability, bins=10, range=(0, 1))[0].astype(int).tolist(),
        },
        "log": log, "metadata": metadata,
    }
    predictions.to_csv(output_dir / "predicciones.csv", index=False)
    stage["test_predictions"].to_csv(output_dir / "predicciones_prueba.csv", index=False)
    pd.DataFrame(stage["validation_rows"]).to_csv(output_dir / "metricas_validacion.csv", index=False)
    pd.DataFrame(stage["test_rows"]).to_csv(output_dir / "metricas_prueba.csv", index=False)
    data.exclusions.to_csv(output_dir / "exclusiones_geograficas.csv", index=False)
    joblib.dump({"model": final_model, "feature_columns": feature_cols, "horizon": config.horizon,
                 "model_version": version}, output_dir / "modelo.joblib")
    (output_dir / "metadatos.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    (output_dir / "politica_geografica.json").write_text(json.dumps(policy, ensure_ascii=False, indent=2), encoding="utf-8")
    (output_dir / "resultados.json").write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
    package = output_dir / "resultados.zip"
    with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(output_dir.iterdir()):
            if p.is_file() and p.name not in {"resultados.zip", "dataset.zip", "estado.json", "entrada.zip"}:
                z.write(p, arcname=p.name)
    step(8, f"paquete guardado en {package.name}")
    results["log"] = log
    (output_dir / "resultados.json").write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
    return results


PACKAGE_STEPS = [
    ("lectura", "Lectura del paquete de Colab"),
    ("limpieza", "Validación de la tabla procesada (sin fuga temporal)"),
    ("particion", "Partición por años"),
    ("entrenamiento", "Entrenamiento y selección en validación"),
    ("prueba", "Evaluación en prueba (2024–2025)"),
    ("reproducibilidad", "Comparación con las métricas de Colab"),
    ("emision", "Reentrenamiento final y predicciones del paquete"),
    ("guardado", "Guardado del paquete de resultados"),
]
PACKAGE_REQUIRED = ["tabla_entrenamiento.csv", "metadatos.json", "predicciones.csv", "politica_geografica.json"]


def _members(zip_path: Path) -> dict[str, zipfile.ZipInfo]:
    with zipfile.ZipFile(zip_path) as z:
        return {Path(i.filename).name: i for i in z.infolist()
                if not i.is_dir() and "__MACOSX" not in i.filename}


def detect_input(zip_path: Path) -> str:
    """'dataset' si es el ZIP original; 'paquete' si es el export de Colab con la tabla procesada."""
    try:
        names = _members(zip_path)
    except zipfile.BadZipFile as exc:
        raise ValueError("El archivo no es un ZIP válido o está incompleto. Vuelve a descargarlo o comprimirlo.") from exc
    if "storm_events_county_year.csv" in names:
        return "dataset"
    if all(n in names for n in PACKAGE_REQUIRED):
        return "paquete"
    raise ValueError("No reconozco el ZIP: debe ser el dataset original (storm_events_county_year.csv, ...) "
                     "o el paquete de Colab (tabla_entrenamiento.csv, metadatos.json, predicciones.csv, politica_geografica.json).")


def steps_for(kind: str):
    return PACKAGE_STEPS if kind == "paquete" else STEPS


def run_training_from_package(zip_path: Path, output_dir: Path, config: TrainConfig | None = None,
                              progress: Callable[[str, str, float], None] | None = None) -> dict:
    """Reentrena y evalúa en la app a partir de la tabla ya procesada en Colab.

    La tabla contiene variables hasta el año base 2023 (etiquetas hasta 2025), así que
    sirve para entrenar y evaluar, pero no para construir las variables de 2025 que
    necesita la emisión 2027. Por eso las predicciones del mapa son las del paquete
    (mismo flujo y misma tabla en Colab) y se copian sin modificar.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    log: list[str] = []

    def mark(i):
        if progress:
            progress(PACKAGE_STEPS[i][0], "en curso", i / len(PACKAGE_STEPS))

    def step(i, message):
        log.append(f"{PACKAGE_STEPS[i][1]}: {message}")
        if progress:
            progress(PACKAGE_STEPS[i][0], message, (i + 1) / len(PACKAGE_STEPS))

    mark(0)
    names = _members(zip_path)
    with zipfile.ZipFile(zip_path) as z:
        def read(name):
            info = names[name]
            if info.file_size > 100_000_000:
                raise ValueError(f"{name} supera 100 MB")
            return z.read(info)
        files = {n: read(n) for n in names if n != "modelo.joblib"}  # nunca se deserializa el modelo subido
    metadata = json.loads(files["metadatos.json"])
    policy = json.loads(files["politica_geografica.json"])
    dataset = pd.read_csv(io.BytesIO(files["tabla_entrenamiento.csv"]), dtype={"county_fips": str, "state_fips": str})
    predictions = pd.read_csv(io.BytesIO(files["predicciones.csv"]), dtype={"county_fips": str, "state_fips": str})
    step(0, f"versión {metadata['model_version']}; tabla de {len(dataset):,} filas; {len(predictions):,} predicciones")

    mark(1)
    config = config or TrainConfig()
    config.target_year = int(metadata["target_year"])
    config.last_complete_year = int(metadata["last_feature_year"])
    config.validation_year = int(metadata["validation_year"])
    config.train_end = config.validation_year - 1
    config.test_years = [int(y) for y in metadata["test_years"]]
    config.threshold = float(metadata.get("threshold", 0.5))
    config.check()
    feature_cols = list(metadata["feature_columns"])
    missing = [c for c in feature_cols + ["county_fips", "target_year", "base_year", "y"] if c not in dataset]
    if missing:
        raise ValueError(f"Faltan columnas en tabla_entrenamiento.csv: {missing}")
    dataset["state_fips"] = dataset.state_fips.str.zfill(2)
    if not dataset.y.isin([0, 1]).all():
        raise ValueError("La etiqueta y debe ser 0 o 1")
    if not (dataset.target_year - dataset.base_year == config.horizon).all():
        raise ValueError("El desfase año objetivo - año base no coincide con los metadatos")
    if dataset.target_year.max() > config.last_complete_year:
        raise ValueError("La tabla contiene etiquetas posteriores al último año completo")
    if dataset.duplicated(["county_fips", "target_year"]).any():
        raise ValueError("Hay condados-año repetidos en la tabla")
    if not dataset.county_fips.isin(set(policy["allowed_fips"])).all():
        raise ValueError("La tabla contiene condados fuera de la política geográfica")
    step(1, f"{len(feature_cols)} variables; desfase {config.horizon} años; años objetivo "
            f"{int(dataset.target_year.min())}–{int(dataset.target_year.max())}; política {policy['version']}")

    mark(2)
    train, validation, test = split_by_year(dataset, config.train_end, config.validation_year, config.test_years)
    splits = {name: {"filas": int(len(part)), "anios": [int(y) for y in sorted(part.target_year.unique())],
                     "prevalencia": float(part.y.mean())}
              for name, part in [("entrenamiento", train), ("validacion", validation), ("prueba", test)]}
    step(2, f"entrenamiento {len(train):,}, validación {len(validation):,}, prueba {len(test):,}")

    mark(3)
    stage = fit_models(train, validation, test, feature_cols, config)
    selected = stage["selected"]
    step(3, f"seleccionado por Brier en {config.validation_year}: {MODEL_LABELS[selected]}")
    mark(4)
    sel = stage["test_eval"][selected]["metrics"]
    step(4, f"{MODEL_LABELS[selected]}: ROC-AUC {sel['roc_auc']:.3f}, Brier {sel['brier']:.3f}, F1 {sel['f1']:.3f}")

    mark(5)
    reproducibility = []
    if "metricas_validacion.csv" in files:
        colab = pd.read_csv(io.BytesIO(files["metricas_validacion.csv"])).set_index("modelo")
        for row in stage["validation_rows"]:
            if row["modelo"] in colab.index:
                c = colab.loc[row["modelo"]]
                reproducibility.append({"modelo": row["modelo"], "brier_app": row["brier"], "brier_colab": float(c.brier),
                                        "roc_auc_app": row["roc_auc"], "roc_auc_colab": float(c.roc_auc)})
    same_choice = metadata.get("model_name") == selected
    max_diff = max((abs(r["brier_app"] - r["brier_colab"]) for r in reproducibility), default=None)
    step(5, (f"diferencia máxima de Brier {max_diff:.4f}; " if max_diff is not None else "sin métricas de Colab; ")
            + ("misma elección de modelo que Colab" if same_choice else f"Colab eligió {metadata.get('model_name')}"))

    mark(6)
    final_model = clone(stage["templates"][selected]).fit(dataset[feature_cols], dataset.y)
    step(6, f"modelo final reentrenado con etiquetas hasta {int(dataset.target_year.max())}; "
            f"mapa con las {len(predictions):,} predicciones {config.target_year} del paquete")

    mark(7)
    for name in ["predicciones.csv", "metadatos.json", "politica_geografica.json", "exclusiones_geograficas.csv"]:
        if name in files:
            (output_dir / name).write_bytes(files[name])  # copia exacta: activación compatible con import_colab
    stage["test_predictions"].to_csv(output_dir / "predicciones_prueba.csv", index=False)
    pd.DataFrame(stage["validation_rows"]).to_csv(output_dir / "metricas_validacion_app.csv", index=False)
    pd.DataFrame(stage["test_rows"]).to_csv(output_dir / "metricas_prueba_app.csv", index=False)
    joblib.dump({"model": final_model, "feature_columns": feature_cols, "horizon": config.horizon,
                 "model_version": metadata["model_version"] + "-app"}, output_dir / "modelo.joblib")
    exclusions = []
    if "exclusiones_geograficas.csv" in files:
        ex = pd.read_csv(io.BytesIO(files["exclusiones_geograficas.csv"]), dtype={"county_fips": str})
        exclusions = ex.groupby(["source", "reason"]).size().rename("filas").reset_index().to_dict("records")
    cov = dataset.groupby("target_year").y.agg(["size", "sum"])
    results = {
        "model_version": metadata["model_version"], "selected_model": selected, "model_labels": MODEL_LABELS,
        "config": {**asdict(config), "horizon": config.horizon}, "splits": splits, "quality": [],
        "exclusions": exclusions,
        "coverage": [{"year": int(y), "filas": int(r["size"]), "positivos": int(r["sum"]),
                      "proporcion_positiva": float(r["sum"] / r["size"])} for y, r in cov.iterrows()],
        "validation": stage["validation_rows"], "test": stage["test_eval"], "test_by_year": stage["test_rows"],
        "coefficients": logistic_coefficients(stage["fitted"]["logistica"]),
        "reproducibility": reproducibility, "colab_selected": metadata.get("model_name"),
        "source": "paquete_colab", "emission_source": "paquete_colab",
        "predictions_summary": {
            "n": int(len(predictions)), "mean": float(predictions.probability.mean()),
            "histogram": np.histogram(predictions.probability, bins=10, range=(0, 1))[0].astype(int).tolist()},
        "log": log, "metadata": metadata,
    }
    step(7, "paquete guardado en resultados.zip")
    results["log"] = log
    (output_dir / "resultados.json").write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
    with zipfile.ZipFile(output_dir / "resultados.zip", "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(output_dir.iterdir()):
            if p.is_file() and p.name not in {"resultados.zip", "dataset.zip", "estado.json", "entrada.zip"}:
                z.write(p, arcname=p.name)
    return results


def run(zip_path: Path, output_dir: Path, config: TrainConfig | None = None, progress=None) -> dict:
    kind = detect_input(zip_path)
    fn = run_training_from_package if kind == "paquete" else run_training
    return fn(Path(zip_path), Path(output_dir), config, progress)


def train(zip_path, output_dir, **kwargs):
    return run(Path(zip_path), Path(output_dir), TrainConfig(**kwargs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--zip", type=Path, required=True,
                        help="ZIP original de datasets o paquete de Colab con tabla_entrenamiento.csv (no se modifica)")
    parser.add_argument("--out", type=Path, default=Path("ml/artifacts/entrenamiento"))
    parser.add_argument("--sin-arboles", action="store_true", help="Omitir HistGradientBoosting")
    args = parser.parse_args()
    out = run(args.zip, args.out, TrainConfig(include_boosting=not args.sin_arboles),
                       lambda k, m, p: print(f"[{p:4.0%}] {k}: {m}"))
    print(json.dumps({"model_version": out["model_version"], "selected": out["selected_model"],
                      "test": out["test"][out["selected_model"]]["metrics"]}, ensure_ascii=False, indent=2))
