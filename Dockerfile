# FloodRisk: un solo servicio (API FastAPI + interfaz React compilada) para el host público.
# 1) Compilar la interfaz
FROM node:22-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
# Los datos de demostración se importan desde ../../../data/demo
COPY data/demo/ /src/data/demo/
# La interfaz llama a la API en el mismo dominio
ENV VITE_DATA_MODE=api VITE_API_URL=/api
RUN npm run build

# 2) Servidor
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    FLOODRISK_DB=storage/floodrisk.db \
    FLOODRISK_DETAIL_DB=storage/historial_detalle.db \
    FLOODRISK_PUBLIC=1
COPY api/requirements.txt api/requirements.txt
RUN pip install --no-cache-dir -r api/requirements.txt
COPY api/ api/
COPY ml/__init__.py ml/__init__.py
COPY data/geographic/ data/geographic/
COPY storage/floodrisk.db storage/historial_detalle.db storage/
COPY --from=web /src/web/dist web/dist
# Render/Railway/Fly asignan el puerto en $PORT
CMD ["sh", "-c", "uvicorn api.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
