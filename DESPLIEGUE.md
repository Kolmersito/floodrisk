# Publicar FloodRisk en internet (Render, gratis)

La app se publica como **un solo servicio**: la API (FastAPI) también entrega la interfaz ya compilada,
así que hay una sola dirección (por ejemplo `https://floodrisk.onrender.com`) que funciona en PC y celular.

## Qué se agregó al proyecto

| Archivo | Para qué |
|---|---|
| `Dockerfile` | Compila la interfaz (Node 22) y arranca la API (Python 3.12) con las dos bases de datos. |
| `.dockerignore` | Deja fuera `.venv`, `node_modules`, datos crudos, respaldos `.before-*.db`, presentación e informe. |
| `render.yaml` | Configuración de Render (plan gratis, Docker, chequeo en `/health`). |
| `.gitignore` | Ahora permite subir `storage/floodrisk.db` (14 MB), `storage/historial_detalle.db` (36 MB) y `data/geographic/` (8.5 MB). Ninguno pasa el límite de 100 MB de GitHub. |
| `api/app/main.py` | Sirve `web/dist` si existe; `FLOODRISK_PUBLIC=1` bloquea subir o activar entrenamientos (nadie puede cambiar las predicciones); `FLOODRISK_CORS_ORIGINS` opcional. En tu PC todo funciona igual que antes. |

No se tocó el modelo, las predicciones ni las métricas.

## Pasos (una sola vez)

1. **Subir los cambios a GitHub** (desde la carpeta del proyecto, en PowerShell):
   ```powershell
   git add -A
   git commit -m "Despliegue en Render: Dockerfile, datos y modo público"
   git push
   ```
2. Entrar a <https://render.com> → **Get Started** → **Sign in with GitHub** (no pide tarjeta para el plan gratis).
3. **New +** → **Web Service** → elegir el repositorio `floodrisk`. Render detecta el `Dockerfile`; en **Instance Type** elegir **Free** → **Deploy Web Service**. La primera construcción tarda 5–8 minutos.
   (Alternativa: **New +** → **Blueprint**, que lee `render.yaml`; si te pide tarjeta, usa la opción Web Service.)
4. Cuando diga **Live**, abrir la dirección `https://<nombre>.onrender.com`. Probar `/health`: debe decir `trained_prediction_count: 2866`.

Cada `git push` posterior vuelve a publicar automáticamente.

## Antes de presentar

- El plan gratis **se duerme tras 15 minutos sin visitas** y tarda ~1 minuto en despertar.
  Abre la página **5–10 minutos antes** de presentar y deja la pestaña abierta.
- Para mostrarlo en el celular: comparte la dirección o genera un QR con ella.
- En la versión pública, si alguien sube un ZIP en **Entrenamiento**, la página responde que entrenar está desactivado. Para la demo de entrenamiento usa la app local.

## Probarlo en tu PC como en el host (opcional, requiere Docker Desktop)

```powershell
docker build -t floodrisk .
docker run -p 8000:8000 floodrisk
```
Abrir <http://localhost:8000>.
