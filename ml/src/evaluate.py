"""Métricas de evaluación: discriminación, error probabilístico y métricas binarias.

ROC-AUC y average precision: más alto es mejor. Brier: más bajo es mejor.
Precisión, recall y F1 dependen del umbral (0.5 por defecto; no es un umbral de
protección civil).
"""
from __future__ import annotations

import numpy as np
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix, f1_score,
                             precision_recall_curve, precision_score, recall_score, roc_auc_score, roc_curve)


def metrics(y, p, threshold: float = 0.5) -> dict:
    y = np.asarray(y)
    p = np.asarray(p, dtype=float)
    binary = p >= threshold
    two = len(np.unique(y)) == 2
    return {
        "roc_auc": float(roc_auc_score(y, p)) if two else None,
        "average_precision": float(average_precision_score(y, p)) if two else None,
        "brier": float(brier_score_loss(y, p)),
        "precision": float(precision_score(y, binary, zero_division=0)),
        "recall": float(recall_score(y, binary, zero_division=0)),
        "f1": float(f1_score(y, binary, zero_division=0)),
        "accuracy": float((binary == y.astype(bool)).mean()),
        "n": int(len(y)),
        "prevalence": float(y.mean()),
    }


def _thin(xs, ys, max_points=120):
    """Reduce la curva a ~max_points para enviarla a la web sin perder la forma."""
    xs, ys = np.asarray(xs), np.asarray(ys)
    if len(xs) > max_points:
        idx = np.unique(np.linspace(0, len(xs) - 1, max_points).round().astype(int))
        xs, ys = xs[idx], ys[idx]
    return [[round(float(a), 4), round(float(b), 4)] for a, b in zip(xs, ys)]


def curves(y, p) -> dict:
    fpr, tpr, _ = roc_curve(y, p)
    precision, recall, _ = precision_recall_curve(y, p)
    order = np.argsort(recall)
    return {"roc": _thin(fpr, tpr), "pr": _thin(recall[order], precision[order])}


def confusion(y, p, threshold: float = 0.5) -> dict:
    tn, fp, fn, tp = confusion_matrix(y, np.asarray(p) >= threshold, labels=[0, 1]).ravel()
    return {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp), "threshold": threshold}


def calibration(y, p, bins: int = 10) -> list[dict]:
    """Frecuencia observada vs. probabilidad media por decil. Mostrarla no implica calibrar."""
    y, p = np.asarray(y), np.asarray(p)
    edges = np.unique(np.quantile(p, np.linspace(0, 1, bins + 1)))
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (p >= lo) & ((p <= hi) if hi == edges[-1] else (p < hi))
        if mask.any():
            out.append({"predicho": float(p[mask].mean()), "observado": float(y[mask].mean()), "n": int(mask.sum())})
    return out


def evaluate(y, p, threshold: float = 0.5) -> dict:
    return {"metrics": metrics(y, p, threshold), "confusion": confusion(y, p, threshold),
            "curves": curves(y, p), "calibration": calibration(y, p)}
