import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request

from .. import training

router = APIRouter()


@router.post("/training")
async def start_training(request: Request, filename: str = Query("dataset.zip", max_length=200),
                         include_boosting: bool = True):
    """Recibe el ZIP como cuerpo binario (application/zip), máximo 50 MB, y entrena en segundo plano."""
    if training.is_busy():
        raise HTTPException(409, "Ya hay un entrenamiento en curso. Espera a que termine.")
    training.TRAINING_DIR.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(delete=False, dir=training.TRAINING_DIR, suffix=".upload")
    size = 0
    try:
        with tmp:
            async for chunk in request.stream():
                size += len(chunk)
                if size > training.MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "El ZIP supera el máximo de 50 MB.")
                tmp.write(chunk)
        if size == 0:
            raise HTTPException(400, "No se recibió ningún archivo.")
        return training.create_job(Path(tmp.name), filename, include_boosting)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
    finally:
        Path(tmp.name).unlink(missing_ok=True)


@router.get("/training")
def list_training():
    return training.list_jobs()


def _state(job_id):
    try:
        state = training.read_state(job_id)
    except ValueError:
        state = None
    if not state:
        raise HTTPException(404, "Entrenamiento no encontrado")
    return state


@router.get("/training/{job_id}")
def training_status(job_id: str):
    return _state(job_id)


@router.get("/training/{job_id}/results")
def training_results(job_id: str):
    _state(job_id)
    data = training.results(job_id)
    if data is None:
        raise HTTPException(404, "Todavía no hay resultados")
    return data


@router.post("/training/{job_id}/activate")
def training_activate(job_id: str):
    _state(job_id)
    try:
        return training.activate_job(job_id)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(409, str(exc))
