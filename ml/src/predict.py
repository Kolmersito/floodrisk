"""Predicción con un modelo entrenado por ``ml.src.train``.

Solo abre ``modelo.joblib`` generados por esta misma aplicación: joblib puede
ejecutar código al cargarse. Requiere las versiones registradas en metadatos.json.

Uso:
    python -m ml.src.predict --modelo ml/artifacts/entrenamiento/modelo.joblib \
        --zip data/raw/dataset.zip --out predicciones.csv
"""
from __future__ import annotations

import argparse
from pathlib import Path

import joblib
import pandas as pd

from .features import make_features, validate_cutoff
from .prepare_data import prepare_data


def load_model(path: Path) -> dict:
    bundle = joblib.load(path)
    if not isinstance(bundle, dict) or "model" not in bundle:
        raise ValueError("El archivo no es un modelo generado por FloodRisk")
    return bundle


def predict(model_path: Path, zip_path: Path, target_year: int = 2027) -> pd.DataFrame:
    """Predice para cada condado con fila NOAA en el año base. Sin fila base no hay predicción (no se asume 0)."""
    bundle = load_model(model_path)
    horizon = bundle["horizon"]
    base_year = target_year - horizon
    validate_cutoff(target_year, f"{base_year}-12-31")
    _, data = prepare_data(zip_path, last_complete_year=base_year)
    eligible = data.storms.loc[data.storms.year == base_year, ["county_fips"]].drop_duplicates()
    future = make_features(eligible.assign(target_year=target_year), data.history, horizon)
    out = future[["county_fips", "target_year", "base_year"]].copy()
    out["probability"] = bundle["model"].predict_proba(future[bundle["feature_columns"]])[:, 1]
    out["model_version"] = bundle["model_version"]
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--modelo", type=Path, required=True)
    parser.add_argument("--zip", type=Path, required=True)
    parser.add_argument("--anio", type=int, default=2027)
    parser.add_argument("--out", type=Path, default=Path("predicciones.csv"))
    args = parser.parse_args()
    result = predict(args.modelo, args.zip, args.anio)
    result.to_csv(args.out, index=False)
    print(f"{len(result)} predicciones guardadas en {args.out}")
