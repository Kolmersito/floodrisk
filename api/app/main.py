import os
import threading
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from .database import ROOT, initialize, fetch_all
from .routes import counties, history, history_complete, history_year, predictions, geography, training


@asynccontextmanager
async def lifespan(app):
    initialize()
    # Leer los GeoJSON en segundo plano: el servidor responde de inmediato y el mapa ya no espera esa lectura.
    threading.Thread(target=geography.warm_up, daemon=True).start()
    yield


app = FastAPI(title="FloodRisk API", version="0.1.0", lifespan=lifespan)
# Modo público (host): FLOODRISK_PUBLIC=1 bloquea subir/activar entrenamientos para que nadie cambie las predicciones.
PUBLIC_MODE = os.environ.get("FLOODRISK_PUBLIC", "").lower() in ("1", "true", "yes")
extra_origins = [o.strip() for o in os.environ.get("FLOODRISK_CORS_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", *extra_origins],
                   allow_origin_regex=r"http://(localhost|127\.0\.0\.1|192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}):517\d",
                   allow_methods=["GET", "POST"], allow_headers=["*"])
# Comprimir respuestas: el GeoJSON de estados pasa de ~2.2 MB a ~0.8 MB (clave en el host gratuito y en móvil).
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def block_training_writes(request: Request, call_next):
    if PUBLIC_MODE and request.method == "POST" and request.url.path.startswith("/api/training"):

        return JSONResponse({"detail": "En la versión pública el entrenamiento está desactivado para proteger las "
                             "predicciones. Ejecuta la app en tu PC para entrenar (ver README)."}, status_code=403)
    return await call_next(request)


for module in (counties, predictions, history_complete, history_year, history, geography, training):
    app.include_router(module.router, prefix="/api")


@app.get("/health")
def health():
    count = fetch_all("SELECT COUNT(*) AS n FROM predictions WHERE json_extract(payload, '$.is_demo') = 0")[0]["n"]
    return {"status": "ok", "model_status": "experimental_predictions_loaded" if count else "no_trained_predictions",
            "trained_prediction_count": count,
            "active_versions":fetch_all('SELECT target_year,model_version FROM active_versions ORDER BY target_year')}


# Interfaz compilada (web/dist) servida por la misma API: un solo servicio en el host, sin CORS.
WEB_DIST = ROOT / "web/dist"
if WEB_DIST.is_dir():
    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Ruta de API no encontrada")
        file = (WEB_DIST / path).resolve()
        if path and file.is_file() and WEB_DIST.resolve() in file.parents:
            return FileResponse(file)
        return FileResponse(WEB_DIST / "index.html")
