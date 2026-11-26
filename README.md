FloodRisk
Dashboard académico de riesgo anual por condado de Estados Unidos, con React y FastAPI. Las predicciones son experimentales y estiman eventos relacionados con inundaciones.
Requisitos
- Git, Python 3.11 o superior y Node.js 22.12 o superior (con npm).
- Internet para instalar dependencias y descargar los límites del mapa.
- El ZIP original del dataset para entrenar, o un ZIP de resultados ya entrenados para importar.
Los comandos siguientes son para Windows PowerShell.

1. Descargar el repositorio
git clone https://github.com/Kolmersito/floodrisk.git
cd floodrisk


2. Preparar y ejecutar la API
Desde la raíz del proyecto:
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r api/requirements.txt -r api/requirements-geography.txt -r ml/requirements.txt
.\.venv\Scripts\python.exe -m api.scripts.prepare_geography
.\.venv\Scripts\python.exe -m uvicorn api.app.main:app
Deja esta terminal abierta. Documentación de la API: http://localhost:8000/docs.


3. Ejecutar la web
En otra terminal, desde la raíz del proyecto:

cd web
Copy-Item .env.example .env.local
npm ci
npm run dev
Abre la dirección que indique Vite, normalmente http://localhost:5173.


5. Cargar predicciones
Git no incluye datasets, modelos entrenados ni bases SQLite. Elige una opción:

Entrenar desde la web: abre Entrenamiento y sube uno de estos ZIP (máximo 50 MB):
- El ZIP original del dataset ("Riesgo de inundaciones para seguros en USA"): la app limpia, une, construye variables, entrena, evalúa y genera las predicciones 2027.
- El paquete exportado por Colab (floodrisk_modelo_v2.zip, con tabla_entrenamiento.csv): la app reentrena y evalúa los modelos con esa tabla y compara con Colab; las predicciones 2027 del mapa son las del paquete.
Espera a que terminen los pasos, revisa métricas, matriz de confusión y curvas ROC y precisión-recall, y pulsa Usar estos resultados en el mapa (se respalda la base antes). Mantén una sola instancia de la API abierta durante el proceso. Los trabajos se guardan en storage/training/.

Entrenar desde la terminal (mismo código):
.\.venv\Scripts\python.exe -m ml.src.train --zip "C:\ruta\dataset-o-paquete.zip" --out ml\artifacts\entrenamiento

Importar resultados existentes: desde la raíz, en otra terminal, sustituye las rutas de ejemplo:

.\.venv\Scripts\python.exe -m api.scripts.import_colab --zip "C:\ruta\resultados.zip" --dataset-zip "C:\ruta\dataset-original.zip"
.\.venv\Scripts\python.exe -m api.scripts.activate_version --zip "C:\ruta\resultados.zip"


El ZIP de resultados debe incluir predicciones.csv y metadatos.json. El ZIP original permite cargar el historial; puedes omitir --dataset-zip si solo necesitas predicciones. Actualiza la web al terminar. Los condados sin resultados mostrarán Sin predicción disponible.
Versión móvil
La web es adaptable: por debajo de 760 px cambia a una barra superior compacta, filtros plegables, mapa a ancho completo y una barra de navegación inferior fija (Resumen / Entrenar / Metodología). También incluye manifest para instalarla como aplicación desde el navegador del teléfono.

Para verla en el navegador del escritorio basta con activar el modo dispositivo de las DevTools. Para probarla en un teléfono de la misma red:

1. Sirve la web a la red local:
   cd web
   npm run dev:mobile
2. Inicia la API escuchando en la red (desde la raíz del proyecto):
   .\.venv\Scripts\python.exe -m uvicorn api.app.main:app --host 0.0.0.0
3. En web/.env.local apunta la API a la IP del PC, por ejemplo VITE_API_URL=http://192.168.1.50:8000/api, y reinicia Vite.
4. Averigua la IP con ipconfig y abre http://192.168.1.50:5173 en el teléfono.

La API acepta peticiones desde localhost y desde rangos privados (192.168.x.x, 10.x.x.x y 172.16–31.x.x) en el puerto 517x.

Volver a abrir el proyecto
Solo necesitas iniciar la API (último comando del paso 2) y ejecutar npm run dev dentro de web. La base se guarda en storage/floodrisk.db por defecto.
Si cambias el puerto de la API, ajusta VITE_API_URL en web/.env.local y reinicia Vite. En Linux/macOS usa python3 para crear el entorno, .venv/bin/python en lugar de .\.venv\Scripts\python.exe y cp .env.example .env.local para copiar la configuración.
