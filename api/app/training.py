"""Trabajos de entrenamiento en segundo plano (un hilo por trabajo, uno a la vez).

Cada trabajo vive en storage/training/<id>/:
  entrada.zip      copia del ZIP subido (el original del usuario no se toca)
  estado.json      avance por pasos, leído por la web cada segundo
  resultados.json  métricas, curvas y coeficientes para la página Entrenamiento
  resultados.zip   paquete compatible con import_colab / activate_version
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import threading
import traceback
import uuid

from .database import ROOT

TRAINING_DIR = ROOT / "storage/training"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
_lock = threading.Lock()
_running: dict[str, threading.Thread] = {}


def _now():
    return datetime.now(timezone.utc).isoformat()


def job_dir(job_id: str) -> Path:
    if not job_id.isalnum():
        raise ValueError("Identificador inválido")
    return TRAINING_DIR / job_id


def read_state(job_id: str) -> dict | None:
    path = job_dir(job_id) / "estado.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _write_state(job_id: str, state: dict):
    path = job_dir(job_id) / "estado.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def list_jobs(limit: int = 10) -> list[dict]:
    if not TRAINING_DIR.exists():
        return []
    states = [s for s in (read_state(p.name) for p in TRAINING_DIR.iterdir() if p.is_dir()) if s]
    return sorted(states, key=lambda s: s["created_at"], reverse=True)[:limit]


def is_busy() -> bool:
    return any(t.is_alive() for t in _running.values())


def create_job(payload_path: Path, filename: str, include_boosting: bool = True) -> dict:
    from ml.src.train import detect_input, steps_for  # import diferido: pandas/sklearn pesan
    kind = detect_input(payload_path)  # ValueError -> 400 antes de crear nada
    with _lock:
        if is_busy():
            raise RuntimeError("Ya hay un entrenamiento en curso. Espera a que termine.")
        job_id = datetime.now().strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:6]
        directory = job_dir(job_id)
        directory.mkdir(parents=True)
        shutil.move(str(payload_path), directory / "entrada.zip")
        state = {"id": job_id, "kind": kind, "filename": filename, "status": "en_cola", "progress": 0.0,
                 "steps": [{"key": k, "label": label, "state": "pendiente", "message": ""} for k, label in steps_for(kind)],
                 "created_at": _now(), "finished_at": None, "error": None, "activated": None,
                 "include_boosting": include_boosting}
        _write_state(job_id, state)
        thread = threading.Thread(target=_run, args=(job_id,), daemon=True, name=f"training-{job_id}")
        _running[job_id] = thread
        thread.start()
    return state


def _run(job_id: str):
    from ml.src.train import TrainConfig, run
    state = read_state(job_id)
    state["status"] = "en_curso"
    _write_state(job_id, state)

    def progress(key, message, fraction):
        for s in state["steps"]:
            if s["key"] == key:
                s["state"] = "en_curso" if message == "en curso" else "hecho"
                s["message"] = "" if message == "en curso" else message
        state["progress"] = round(fraction, 3)
        _write_state(job_id, state)

    directory = job_dir(job_id)
    try:
        run(directory / "entrada.zip", directory, TrainConfig(include_boosting=state["include_boosting"]), progress)
        state.update(status="terminado", progress=1.0, finished_at=_now())
    except Exception as exc:  # se informa a la web; el detalle queda en error.log
        (directory / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        for s in state["steps"]:
            if s["state"] == "en_curso":
                s["state"] = "error"
        state.update(status="error", error=str(exc) or exc.__class__.__name__, finished_at=_now())
    _write_state(job_id, state)


def results(job_id: str) -> dict | None:
    path = job_dir(job_id) / "resultados.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def activate_job(job_id: str) -> dict:
    """Importa el paquete a SQLite (con respaldo previo) y lo deja activo en el mapa."""
    from api.scripts.activate_version import activate
    from api.scripts.import_colab import import_colab
    state = read_state(job_id)
    if not state or state["status"] != "terminado":
        raise RuntimeError("El entrenamiento no ha terminado correctamente")
    directory = job_dir(job_id)
    package = directory / "resultados.zip"
    dataset = directory / "entrada.zip" if state["kind"] == "dataset" else None
    imported = import_colab(package, dataset)
    activated = activate(package)
    state["activated"] = {"at": _now(), **activated, "history": imported["history"]}
    _write_state(job_id, state)
    return state["activated"]
