# FloodRisk

Dashboard académico de riesgo anual por condado de Estados Unidos, hecho con React (web) y FastAPI (API). Las predicciones son experimentales: estiman la probabilidad de que en un condado se reporte al menos un evento relacionado con inundaciones durante el año.

La app tiene tres páginas: **Resumen general** (mapa y detalle por condado), **Entrenamiento** (subir un ZIP, entrenar y publicar resultados en el mapa) y **Metodología**.

Esta guía está pensada para copiar y pegar. Los bloques marcados como **Windows (PowerShell)** son la ruta principal; cada paso tiene también su versión para **macOS / Linux**.

---

## Contenido

1. [Requisitos previos](#1-requisitos-previos)
2. [Obtener el proyecto](#2-obtener-el-proyecto)
3. [Instalar la API (Python)](#3-instalar-la-api-python)
4. [Instalar la web (Node)](#4-instalar-la-web-node)
5. [Arrancar la app](#5-arrancar-la-app)
6. [Cargar predicciones (página Entrenamiento)](#6-cargar-predicciones)
7. [Dataset crudo vs. paquete del modelo](#7-dataset-crudo-vs-paquete-del-modelo)
8. [Dónde va cada archivo](#8-dónde-va-cada-archivo)
9. [Volver a abrir el proyecto](#9-volver-a-abrir-el-proyecto)
10. [Problemas comunes](#10-problemas-comunes)
11. [Extras: versión móvil, pruebas y entrenamiento por terminal](#11-extras)

---

## 1. Requisitos previos

| Programa | Versión | Descarga |
|---|---|---|
| Python | 3.11 a 3.14 (recomendado 3.13) | https://www.python.org/downloads/ |
| Node.js (incluye npm) | 22.12 o superior (vale cualquier LTS actual) | https://nodejs.org/ |
| Git (opcional si copias la carpeta) | cualquiera reciente | https://git-scm.com/downloads |

También necesitas internet la primera vez, para instalar dependencias y descargar los límites del mapa (Census de EE. UU.).

### Windows (PowerShell)

Abre **PowerShell** y pega (usa `winget`, que viene con Windows 10/11):

```powershell
winget install -e --id Python.Python.3.13
winget install -e --id OpenJS.NodeJS.LTS
winget install -e --id Git.Git
```

> Si instalas Python desde la web, marca la casilla **"Add python.exe to PATH"** en el instalador.

**Cierra PowerShell y ábrelo de nuevo** para que reconozca los programas. Comprueba:

```powershell
python --version
node --version
npm --version
git --version
```

Si `python` abre la Microsoft Store o no existe, usa `py` en su lugar (ver [Problemas comunes](#10-problemas-comunes)).

### macOS

Con [Homebrew](https://brew.sh/):

```bash
brew install python@3.13 node git
python3 --version && node --version && npm --version
```

### Linux (Ubuntu / Debian)

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git curl
# Node de apt suele ser viejo: instala la LTS con nvm
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash
source ~/.nvm/nvm.sh
nvm install --lts
python3 --version && node --version && npm --version
```

---

## 2. Obtener el proyecto

### Opción A: clonar con Git

```powershell
git clone https://github.com/Kolmersito/floodrisk.git
cd floodrisk
```

(Igual en macOS / Linux.)

Git **no** incluye datasets, modelos, la base SQLite ni los archivos del mapa; los generarás en los pasos siguientes.

### Opción B: copiar la carpeta (USB, ZIP, nube)

Copia la carpeta completa del proyecto **sin** estas dos carpetas, porque dependen del sistema y de la PC donde se crearon:

- `.venv/` (entorno de Python)
- `web/node_modules/` (dependencias de la web)

Si la carpeta copiada ya las trae, bórralas antes de instalar. Desde la raíz del proyecto:

```powershell
# Windows (PowerShell)
Remove-Item -Recurse -Force .venv, web\node_modules -ErrorAction SilentlyContinue
```

```bash
# macOS / Linux
rm -rf .venv web/node_modules
```

Ventaja de copiar la carpeta: si incluyes `storage/floodrisk.db` y `data/geographic/`, la otra PC tendrá el mapa y las predicciones listas sin volver a entrenar.

> **Todos los comandos siguientes se ejecutan desde la raíz del proyecto** (la carpeta que contiene `api`, `web`, `ml` y este README), salvo donde diga `cd web`.

---

## 3. Instalar la API (Python)

Crea el entorno virtual e instala todas las dependencias de Python (API, generación del mapa y entrenamiento) con un solo comando.

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r api/requirements.txt -r api/requirements-geography.txt -r ml/requirements.txt -r api/requirements-dev.txt
```

### macOS / Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r api/requirements.txt -r api/requirements-geography.txt -r ml/requirements.txt -r api/requirements-dev.txt
```

Qué instala cada archivo:

| Archivo | Para qué |
|---|---|
| `api/requirements.txt` | Servidor: FastAPI, Uvicorn, Pydantic |
| `api/requirements-geography.txt` | `pyshp`, solo para generar los archivos del mapa |
| `ml/requirements.txt` | Entrenamiento: pandas, scikit-learn, pyarrow, lightgbm |
| `api/requirements-dev.txt` | `httpx`, para correr las pruebas |

No hace falta "activar" el entorno: todos los comandos llaman directamente a `.venv\Scripts\python.exe` (Windows) o `.venv/bin/python` (macOS / Linux).

### Generar los archivos del mapa (una sola vez)

Descarga los límites oficiales de condados y estados y los guarda en `data/geographic/`. Tarda uno o dos minutos. Sáltalo si copiaste la carpeta con `data/geographic/` ya lleno.

```powershell
# Windows (PowerShell)
.\.venv\Scripts\python.exe -m api.scripts.prepare_geography
```

```bash
# macOS / Linux
.venv/bin/python -m api.scripts.prepare_geography
```

---

## 4. Instalar la web (Node)

### Windows (PowerShell)

```powershell
cd web
if (-not (Test-Path .env.local)) { Copy-Item .env.example .env.local }
npm ci
cd ..
```

### macOS / Linux

```bash
cd web
[ -f .env.local ] || cp .env.example .env.local
npm ci
cd ..
```

`npm ci` instala exactamente las versiones de `web/package-lock.json` (React 19, Vite 7, Leaflet, TypeScript). El archivo `.env.local` le dice a la web dónde está la API (`http://localhost:8000/api` por defecto).

---

## 5. Arrancar la app

Necesitas **dos terminales abiertas al mismo tiempo**, ambas en la raíz del proyecto.

**Terminal 1: API**

```powershell
# Windows (PowerShell)
.\.venv\Scripts\python.exe -m uvicorn api.app.main:app
```

```bash
# macOS / Linux
.venv/bin/python -m uvicorn api.app.main:app
```

Debe decir `Uvicorn running on http://127.0.0.1:8000`. Déjala abierta. Puedes comprobarla en http://localhost:8000/health o ver la documentación en http://localhost:8000/docs.

**Terminal 2: web**

```powershell
cd web
npm run dev
```

(Igual en macOS / Linux.)

Abre en el navegador la dirección que muestra Vite: **http://127.0.0.1:5173**.

Para detener cualquiera de las dos, pulsa `Ctrl + C` en su terminal.

La primera vez el mapa aparecerá sin predicciones ("Sin predicción disponible") hasta que cargues resultados en el paso 6.

---

## 6. Cargar predicciones

### Desde la web (recomendado)

1. Con la API y la web encendidas, entra a la página **Entrenamiento**.
2. En **Archivo ZIP** elige uno de estos (máximo 50 MB, ver diferencias en la [sección 7](#7-dataset-crudo-vs-paquete-del-modelo)):
   - el ZIP original del dataset, `Riesgo de inundaciones para seguros en USA.zip`, o
   - el paquete del modelo, `floodrisk_modelo_v2.zip`.
3. Pulsa **Entrenar** y espera a que terminen todos los pasos.
4. Revisa métricas, matriz de confusión y curvas ROC y precisión-recall.
5. Pulsa **Usar estos resultados en el mapa**. Antes de cambiar nada se hace una copia de seguridad de la base.
6. Vuelve a **Resumen general**: el mapa ya muestra las probabilidades.

Mantén una sola API abierta mientras entrenas. Los trabajos se guardan en `storage/training/`.

### Desde la terminal: importar un ZIP de resultados ya entrenados

Si tienes un ZIP con `predicciones.csv` y `metadatos.json` (por ejemplo el exportado por Colab), cámbiale la ruta de ejemplo y ejecútalo en una tercera terminal, desde la raíz:

```powershell
# Windows (PowerShell)
.\.venv\Scripts\python.exe -m api.scripts.import_colab --zip "C:\ruta\floodrisk_modelo_v2.zip" --dataset-zip "C:\ruta\Riesgo de inundaciones para seguros en USA.zip"
.\.venv\Scripts\python.exe -m api.scripts.activate_version --zip "C:\ruta\floodrisk_modelo_v2.zip"
```

```bash
# macOS / Linux
.venv/bin/python -m api.scripts.import_colab --zip "/ruta/floodrisk_modelo_v2.zip" --dataset-zip "/ruta/Riesgo de inundaciones para seguros en USA.zip"
.venv/bin/python -m api.scripts.activate_version --zip "/ruta/floodrisk_modelo_v2.zip"
```

`--dataset-zip` (el ZIP original) solo sirve para cargar el historial por condado; puedes quitarlo si solo quieres predicciones. Recarga la web al terminar.

### Completar el historial 2005 hasta hoy con fuentes oficiales

La gráfica "Historial de eventos relacionados" muestra cada año desde **2005**. Los años que trae el dataset del modelo salen en morado. Para los que faltan (por ejemplo 2021 a 2025 en algunos condados, y el año en curso) ejecuta este comando **una vez** con la API instalada; necesita internet y tarda varios minutos (descarga unos 25 archivos de NOAA de 5 a 60 MB cada uno, que quedan guardados en `data/raw/oficial/`):

```powershell
# Windows (PowerShell)
.\.venv\Scripts\python.exe -m api.scripts.fetch_official_history
```

```bash
# macOS / Linux
.venv/bin/python -m api.scripts.fetch_official_history
```

Qué hace:

- **NOAA NCEI Storm Events** (ncei.noaa.gov): cuenta por condado y año los eventos relacionados con inundaciones. El FIPS se arma igual que en el proyecto (estado de 2 dígitos + `CZ_FIPS` de 3, solo eventos de tipo condado). La definición de "evento relacionado" se elige sola comparando varias candidatas con los conteos que ya trae el dataset y quedándose con la que más coincide; el comando imprime esa comparación.
- **OpenFEMA Disaster Declarations Summaries**: número de declaraciones de desastre por inundación, huracán, tormenta, etc. por condado y año. Con `--nfip` agrega también las reclamaciones del seguro NFIP (tarda mucho más: más de un millón de filas).
- Guarda el resultado en SQLite como **versión aparte** (tablas `official_history` y `official_history_versions`). **No cambia** las predicciones 2027, la tabla `history` del entrenamiento ni las métricas del modelo: esos datos solo se muestran.
- Los años del dataset tienen prioridad; la consulta oficial solo rellena los que faltan (en verde). El año en curso sale rayado y marcado **parcial**, con la fecha hasta la que NOAA tiene datos. Si NOAA publicó el archivo completo de un año y el condado no tiene ningún evento, ese año sale como **0** (NOAA no reportó eventos). Solo queda **s/d** un año sin archivo NOAA consultado.

Opciones: `--desde 2005 --hasta 2026`, `--sin-fema`, `--nfip`, `--definicion amplia` (fijarla en vez de calibrar) y `--no-activar`. Vuelve a ejecutarlo cuando quieras actualizar el año en curso; NOAA publica cada mes con unos meses de retraso. Recarga la web al terminar.

### Detalle al tocar cada año del historial

Cada barra del historial se puede tocar (o clicar) y abre debajo qué pasó ese año en el condado: eventos de NOAA con fecha, daños, muertes y la narración original, la tormenta con nombre si la hubo (por ejemplo, huracán Harvey en Harris 2017), las declaratorias de desastre de FEMA con su nombre y, si se descargaron, las reclamaciones al seguro NFIP. En años sin inundaciones dice qué otros eventos de clima registró NOAA o que no registró ninguno.

Ese detalle vive en `storage/historial_detalle.db` (unos 30 MB, comprimido y aparte de la base principal). Se genera con:

```powershell
# Windows (PowerShell). NOAA sale de data/raw/oficial/ sin internet; FEMA sí necesita internet.
.\.venv\Scripts\python.exe -m api.scripts.build_history_details
```

Opciones: `--sin-internet` (solo NOAA), `--solo-fema` (actualizar solo las declaratorias) y `--nfip` (añade reclamaciones NFIP; tarda bastante). Una vez generado, la web funciona **sin internet**: todo se lee de los archivos de `storage/`. Para subir la app a un host, copia `storage/floodrisk.db` y `storage/historial_detalle.db` (ambos están en `.gitignore`, así que no se suben con git por sí solos).

---

## 7. Dataset crudo vs. paquete del modelo

| | Dataset crudo | Paquete del modelo |
|---|---|---|
| Archivo | `Riesgo de inundaciones para seguros en USA.zip` | `floodrisk_modelo_v2.zip` |
| Qué trae | Tres fuentes **por separado y sin procesar**: eventos de tormenta NOAA (`storm_events_county_year.csv`), reclamaciones del seguro NFIP (`nfip_claims_county_year.csv`) y declaraciones de desastre FEMA (`fema_declarations_county_year.csv`), más `data_dictionary.csv` | El resultado ya procesado: `tabla_entrenamiento.csv` (las tres fuentes limpias y unidas por condado y año), el modelo entrenado, `predicciones.csv`, métricas y `metadatos.json` |
| Qué hace la app con él | Limpia, une las fuentes, construye las variables, entrena, evalúa y genera las predicciones 2027 | Reentrena y evalúa con la tabla ya lista y compara con Colab; las predicciones 2027 del mapa son las que vienen en el paquete (la tabla llega hasta el año base 2023) |
| Cuándo usarlo | Para reproducir todo el proceso desde cero | Para tener el mapa funcionando rápido o revisar las métricas del modelo de Colab |

En resumen: el crudo es la materia prima; el paquete es el trabajo ya hecho.

---

## 8. Dónde va cada archivo

| Ruta | Contenido |
|---|---|
| `data/raw/` | Guarda aquí el ZIP original del dataset (opcional, para tenerlo a mano). |
| `data/geographic/` | Archivos del mapa generados en el paso 3. |
| `storage/floodrisk.db` | Base SQLite con predicciones e historial. Se crea sola al arrancar la API. |
| `storage/floodrisk.before-*.db` | Copias de seguridad automáticas antes de cada importación o activación. |
| `storage/training/` | Trabajos de entrenamiento lanzados desde la web. |
| `ml/artifacts/` | Resultados del entrenamiento por terminal. |

Ninguno de estos datos se sube a Git.

---

## 9. Volver a abrir el proyecto

Ya instalado, solo repite el [paso 5](#5-arrancar-la-app): API en una terminal y `npm run dev` dentro de `web` en otra.

---

## 10. Problemas comunes

**PowerShell dice que "la ejecución de scripts está deshabilitada" al usar `npm`.**
Permite scripts locales para tu usuario (solo una vez) y vuelve a intentar:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

Alternativa sin cambiar nada: escribe `npm.cmd` en lugar de `npm`.

**`python` no se reconoce o abre la Microsoft Store.**
Usa el lanzador `py` para crear el entorno; el resto de comandos no cambian porque usan `.\.venv\Scripts\python.exe`:

```powershell
py -3 -m venv .venv
```

Si tampoco existe, reinstala Python marcando **"Add python.exe to PATH"**, o desactiva los alias en *Configuración > Aplicaciones > Alias de ejecución de aplicaciones* (python.exe y python3.exe).

**Puerto ocupado (`address already in use` / `Port 5173 is in use`).**
Probablemente hay otra API o web abierta. Ciérrala con `Ctrl + C` o busca qué la usa:

```powershell
# Windows (PowerShell): muestra el proceso que usa el puerto 8000
Get-Process -Id (Get-NetTCPConnection -LocalPort 8000).OwningProcess
Stop-Process -Id (Get-NetTCPConnection -LocalPort 8000).OwningProcess
```

```bash
# macOS / Linux
lsof -i :8000
kill <PID>
```

O arranca la API en otro puerto, por ejemplo `--port 8001`, y cambia `VITE_API_URL=http://localhost:8001/api` en `web/.env.local` (reinicia Vite después). Si Vite usa otro puerto que no sea 517x, la API rechazará las peticiones (CORS).

**La web no arranca tras copiar la carpeta desde otro sistema (errores de `esbuild` o `rollup`).**
`node_modules` se copió desde otro sistema operativo. Bórralo y reinstala:

```powershell
# Windows (PowerShell)
cd web
Remove-Item -Recurse -Force node_modules
npm ci
```

```bash
# macOS / Linux
cd web && rm -rf node_modules && npm ci
```

**El entorno de Python falla tras copiar la carpeta (`No Python at ...` o `bad interpreter`).**
El `.venv` apunta a la PC original. Bórralo (`Remove-Item -Recurse -Force .venv` o `rm -rf .venv`) y repite el [paso 3](#3-instalar-la-api-python).

**La página Entrenamiento rechaza el ZIP o falla al leerlo ("File is not a zip file", "ZIP dañado").**
El archivo está incompleto: pasa a menudo con descargas cortadas o copias interrumpidas. Si la prueba de abajo falla, vuelve a descargarlo o a copiarlo desde el original. Compruébalo así:

```powershell
# Windows (PowerShell)
Get-Item "C:\ruta\archivo.zip" | Select-Object Name, Length
Expand-Archive "C:\ruta\archivo.zip" -DestinationPath "$env:TEMP\prueba-zip" -Force
```

```bash
# macOS / Linux
ls -lh /ruta/archivo.zip && unzip -t /ruta/archivo.zip
```

Recuerda también el límite de 50 MB.

**La web muestra error de conexión o el mapa queda vacío.**
Revisa que la API esté encendida (http://localhost:8000/health debe responder) y que `web/.env.local` exista con `VITE_API_URL=http://localhost:8000/api`. Si faltan los límites del mapa, ejecuta `prepare_geography` (paso 3).

**`prepare_geography` falla.**
Necesita internet para descargar de `www2.census.gov`. Reintenta más tarde o copia la carpeta `data/geographic/` desde otra PC donde ya funcione.

---

## 11. Extras

### Versión móvil

La web es adaptable: por debajo de 760 px cambia a barra superior compacta, filtros plegables, mapa a ancho completo y barra de navegación inferior (Resumen / Entrenar / Metodología). Incluye manifest para instalarla como aplicación desde el navegador del teléfono. En el escritorio basta con el modo dispositivo de las DevTools.

Para probarla en un teléfono en la misma red wifi:

1. Averigua la IP de la PC: `ipconfig` en Windows (dirección IPv4) o `ipconfig getifaddr en0` en macOS / `hostname -I` en Linux. Supongamos `192.168.1.50`.
2. En `web/.env.local` pon `VITE_API_URL=http://192.168.1.50:8000/api`.
3. Arranca la API escuchando en la red:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn api.app.main:app --host 0.0.0.0
   ```
4. Arranca la web en la red:
   ```powershell
   cd web
   npm run dev:mobile
   ```
5. Abre `http://192.168.1.50:5173` en el teléfono. Si no carga, permite Python y Node en el Firewall de Windows para redes privadas.

La API acepta peticiones desde localhost y desde redes privadas (192.168.x.x, 10.x.x.x, 172.16–31.x.x) en los puertos 517x.

### Entrenar desde la terminal

Mismo código que usa la página Entrenamiento:

```powershell
# Windows (PowerShell)
.\.venv\Scripts\python.exe -m ml.src.train --zip "C:\ruta\dataset-o-paquete.zip" --out ml\artifacts\entrenamiento
```

```bash
# macOS / Linux
.venv/bin/python -m ml.src.train --zip "/ruta/dataset-o-paquete.zip" --out ml/artifacts/entrenamiento
```

Añade `--sin-arboles` para omitir el modelo de árboles potenciados y terminar más rápido.

### Pruebas automáticas

```powershell
# Windows (PowerShell)
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

```bash
# macOS / Linux
.venv/bin/python -m unittest discover -s tests
```

### Compilar la web para producción

```powershell
cd web
npm run build
```

El resultado queda en `web/dist/`.
