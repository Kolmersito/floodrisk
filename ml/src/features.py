"""Reglas temporales y construcción de variables (trasladado del cuaderno 03).

Cada etiqueta corresponde al año objetivo; las entradas son exactamente el año base
(objetivo - desfase) y los dos anteriores. Una fila faltante NO se sustituye por la
última disponible ni por cero: queda como NaN y la imputación se ajusta solo con
el conjunto de entrenamiento dentro del pipeline (sin fuga de información).
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from .prepare_data import VALUE_COLS

N_LAGS = 3


def validate_cutoff(target_year: int, data_cutoff: str) -> None:
    if date.fromisoformat(data_cutoff) >= date(target_year, 1, 1):
        raise ValueError("El corte debe ser anterior al inicio del año objetivo")


def validate_availability(data_cutoff: str, available_at: str) -> None:
    if date.fromisoformat(available_at) > date.fromisoformat(data_cutoff):
        raise ValueError("El registro todavía no estaba disponible en la fecha de corte")


def make_features(requests: pd.DataFrame, history: pd.DataFrame, horizon: int) -> pd.DataFrame:
    out = requests[["county_fips", "target_year"]].copy()
    out["base_year"] = out.target_year - horizon
    out["state_fips"] = out.county_fips.str[:2].astype(str)
    for lag in range(N_LAGS):
        lookup = history[["county_fips", "year"] + VALUE_COLS].rename(
            columns={"year": f"source_year_{lag}", **{c: f"{c}_lag{lag}" for c in VALUE_COLS}})
        out[f"lookup_year_{lag}"] = out.base_year - lag
        out = out.merge(lookup, how="left", left_on=["county_fips", f"lookup_year_{lag}"],
                        right_on=["county_fips", f"source_year_{lag}"], validate="many_to_one")
        observed = out[f"source_year_{lag}"].notna()
        # Garantías anti-fuga: ninguna entrada es posterior al año base ni del año objetivo.
        assert (out.loc[observed, f"source_year_{lag}"] <= out.loc[observed, "base_year"]).all()
        assert (out.loc[observed, f"source_year_{lag}"] < out.loc[observed, "target_year"]).all()
        out = out.drop(columns=[f"lookup_year_{lag}", f"source_year_{lag}"])
    out["noaa_history_years"] = sum(out[f"storm_event_count_lag{k}"].notna().astype(int) for k in range(N_LAGS))
    for c in [c for c in out if "_usd_lag" in c]:
        out[c] = np.log1p(out[c].where(out[c] >= 0))
    return out


def build_dataset(storms: pd.DataFrame, history: pd.DataFrame, first_target_year: int,
                  last_complete_year: int, horizon: int):
    """Ejemplos supervisados: etiqueta y = flood_related_event_count > 0 en el año objetivo.

    Solo condados-año con fila NOAA (no se crean negativos artificiales) y con fila NOAA
    en el año base (población de emisión definida).
    """
    labels = storms.loc[storms.year.between(first_target_year, last_complete_year),
                        ["county_fips", "year", "flood_related_event_count"]].rename(columns={"year": "target_year"})
    labels["y"] = (labels.flood_related_event_count > 0).astype(int)
    dataset = make_features(labels, history, horizon).merge(
        labels[["county_fips", "target_year", "y"]], on=["county_fips", "target_year"], validate="one_to_one")
    before = len(dataset)
    dataset = dataset.loc[dataset.storm_event_count_lag0.notna()].reset_index(drop=True)
    feature_cols = [c for c in dataset if "_lag" in c] + ["noaa_history_years", "state_fips"]
    assert "y" not in feature_cols and "target_year" not in feature_cols
    assert dataset.base_year.max() <= last_complete_year
    return dataset, feature_cols, before - len(dataset)


def split_by_year(dataset: pd.DataFrame, train_end: int, validation_year: int, test_years: list[int]):
    train = dataset.loc[dataset.target_year <= train_end].copy()
    validation = dataset.loc[dataset.target_year == validation_year].copy()
    test = dataset.loc[dataset.target_year.isin(test_years)].copy()
    for name, part in [("entrenamiento", train), ("validación", validation), ("prueba", test)]:
        if len(part) == 0 or part.y.nunique() != 2:
            raise ValueError(f"Partición insuficiente ({name}): se necesitan filas con ambas clases")
    assert train.target_year.max() < validation.target_year.min() < test.target_year.min()
    return train, validation, test
