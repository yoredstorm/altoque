# Al Toque

Descargador web de un solo boton para videos e imagenes publicas de TikTok, Instagram, Facebook, X y Threads.

## Stack

- Frontend: React 19, Vite, TypeScript, Tailwind CSS
- Backend: Python 3.12+, FastAPI, yt-dlp, ffmpeg
- Deploy: Docker Compose + nginx, o frontend en Vercel y API en Render

## Requisitos

- Node.js 22+
- Python 3.12+
- ffmpeg en el PATH
- Docker (opcional, para el sitio publico)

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

Abre `http://localhost:5173`. Copia un enlace publico, toca **Pegar y descargar**.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest backend
cd frontend
npm test
```

## Docker

```powershell
docker compose up --build
```

El sitio queda en `http://localhost:8088`. Pon HTTPS delante con tu proxy o VPS.

## Vercel + Render

1. Sube el repo a GitHub.
2. En Render crea un Web Service Docker con root `backend`, health check `/api/health` y `CORS_ORIGINS` igual a la URL de Vercel.
3. En Vercel importa el repo con root `frontend`, build `npm run build`, output `dist` y `VITE_API_URL` igual a la URL de Render, sin barra final.

En local deja `VITE_API_URL` vacio para que Vite y nginx sigan usando `/api`.

## Limites

- Solo enlaces `https` de las redes soportadas
- Solo contenido publico
- Tope de 150 MB y rate limit por IP
- Los archivos temporales se borran al terminar cada descarga
- En algunos Windows, TikTok puede fallar por TLS local; Docker suele resolverlo
- Los carruseles de fotos de Instagram bajan la imagen principal si la red no expone el resto sin login
