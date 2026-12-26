# Al Toque

Descargador web de un solo boton para videos e imagenes publicas autorizadas de TikTok, Instagram, Facebook, X, Threads, Pinterest, Reddit, Vimeo y Bluesky.

La complejidad vive en el motor. La interfaz sigue siendo una sola pantalla: **Un toque. El reel queda tuyo.**

## Stack

- Frontend: React 19, Vite, TypeScript, Tailwind CSS, Three.js, PWA
- Backend: Python 3.12+, FastAPI, yt-dlp, ffmpeg
- Deploy: Docker Compose + nginx, o frontend en Vercel y API en Render

## Requisitos

- Node.js 22+
- Python 3.12+
- ffmpeg y ffprobe en el PATH
- Docker (opcional)

## Correr en local

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

En otra terminal:

```powershell
cd frontend
npm install
npm run dev
```

Abre `http://localhost:5173`. Copia un enlace publico y toca **Pegar y descargar**. Durante la descarga, el mismo boton cancela.

Si el navegador no deja leer el portapapeles, copia el enlace y pegalo con Ctrl+V. No hay campo de texto permanente.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest backend
cd frontend
npm test
npm run lint
npm run build
```

Las pruebas automaticas usan fixtures y downloaders simulados. No certifican por si solas una red social real.

## Docker

```powershell
docker compose up --build
```

El sitio queda en `http://localhost:8088`. Detras de nginx o Render, activa `TRUST_PROXY=true`.

## Vercel + Render

1. Sube el repo a GitHub.
2. En Render crea un Web Service Docker con root `backend`, health check `/api/health` y `CORS_ORIGINS` igual a la URL de Vercel.
3. En Vercel importa el repo con root `frontend`, build `npm run build`, output `dist` y `VITE_API_URL` igual a la URL de Render, sin barra final.

En local deja `VITE_API_URL` vacio para que Vite y nginx sigan usando `/api`.

## Motor de trabajos

Cada descarga crea un trabajo con token, idempotencia y estados `QUEUED`, `ANALYZING`, `DOWNLOADING`, `PROCESSING`, `PACKAGING`, `READY`, `FAILED`, `CANCELLED` y `EXPIRED`.

El frontend sigue el progreso por SSE, se reconecta al mismo trabajo y solo usa `/api/download` si no pudo crear el trabajo. Los carruseles se descargan como archivos individuales (`files` en el job), no como ZIP.

Cada descarga corre en un subproceso aislado con limite de memoria y se mata por grupo al cancelar o vencer el timeout. La conversion a MP4 usa ffmpeg en modo de bajo consumo (1 hilo, 1080p) para caber en los 512 MB de Render.

Esta version esta pensada para **una sola instancia**. Los trabajos viven en memoria. Varias instancias necesitarian un almacen compartido; no se agrego Redis porque no hace falta para el despliegue actual.

## Limites

- Solo enlaces `https` de publicaciones concretas en las redes soportadas
- Solo contenido publico
- YouTube queda fuera de alcance temporalmente (bloqueo de IP de datacenter); sus enlaces se rechazan con un mensaje claro
- Tope configurable de 150 MB, duracion, cola y concurrencia
- Los archivos temporales se limpian al expirar el trabajo o al reiniciar
- No se evaden DRM, logins, contenidos privados ni restricciones de las plataformas

## Observabilidad

`GET /api/metrics` responde solo si `METRICS_TOKEN` esta definido y se envia `X-Metrics-Token`.

Los logs salen por stderr con fecha, nivel, modulo y contexto (`job=<id>`, plataforma, codigo de error, detalle de yt-dlp y pico de RSS del worker). Con `LOG_LEVEL=DEBUG` se agrega el detalle interno de yt-dlp. YouTube no forma parte del alcance actual.

Para revisar extractores con enlaces propios o autorizados:

```powershell
$env:ALTOQUE_SAMPLE_URLS="https://..."
.\.venv\Scripts\python.exe backend\scripts\check_extractors.py
```

Ver `docs/PRODUCTION.md` para la matriz de certificacion, riesgos residuales y mantenimiento.
