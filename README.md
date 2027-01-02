# Al Toque

Descargador web y app Android de un solo botón para videos e imágenes públicas autorizadas de TikTok, Instagram, Facebook, X, Threads, Pinterest, Reddit, Vimeo y Bluesky. En el APK también funciona YouTube.

La complejidad vive en el motor. La interfaz sigue siendo una sola pantalla: **Descarga lo que quieres guardar.** En Android tocas el botón o usas **Compartir > Al Toque**.

## Stack

- Frontend: React 19, Vite, TypeScript, Tailwind CSS, PWA
- App Android: Capacitor 8, yt-dlp y ffmpeg dentro del teléfono, sin servidor
- Backend web: Python 3.12+, FastAPI, yt-dlp, ffmpeg
- Deploy web: Docker Compose + nginx, o frontend en Vercel y API en Render

## Requisitos

- Node.js 22+
- Python 3.12+
- ffmpeg y ffprobe en el PATH
- Docker (opcional)
- JDK 21 y Android SDK para compilar el APK (opcional)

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
npm run cap:sync
cd android
.\gradlew.bat testDebugUnitTest assembleDebug
```

Las pruebas automaticas usan fixtures y downloaders simulados. No certifican por si solas una red social real.

## Docker

```powershell
docker compose up --build
```

El sitio queda en `http://localhost:8088`. Detras de nginx o Render, activa `TRUST_PROXY=true`.

## APK Android

El APK es autonomo: la pantalla, yt-dlp y ffmpeg van dentro del telefono. No usa Vercel ni Render. Version actual: **1.2.1** (`versionCode` incremental).

### Descargar

- **GitHub Releases:** [ultima version](https://github.com/yoredstorm/altoque/releases/latest). Descarga `al-toque-release.apk`; el release incluye `al-toque-release.apk.sha256`.
- **GitHub Actions:** cada push a `main` o ejecucion manual sube el artifact `al-toque-apk` (caduca a los 30 dias).
- Tras instalar, comparte una publicacion desde Instagram o TikTok con **Compartir > Al Toque**.

### Que incluye

- **Un solo boton:** lee el portapapeles y descarga; pulsacion larga abre las opciones de formato.
- **Poderes ocultos (pulsacion larga):** Original, Video 720p, Solo audio M4A, Solo fotos de carrusel, Portada JPG y GIF de los primeros 6 segundos. Las tres ultimas son exclusivas del APK.
- **Modo fantasma:** al compartir desde Instagram, TikTok u otra app, Al Toque captura el enlace, vuelve automaticamente a la app anterior y descarga en segundo plano. Un aviso breve confirma que sigue trabajando. Si el enlace no es valido, la app se queda abierta para explicar el error.
- **El boton sale de la app:** agrega el **widget 1x1** de Al Toque a la pantalla de inicio o el **azulejo de Configuracion rapida**; al tocarlo lee el portapapeles, descarga y vuelve solo.
- **Cola y carruseles:** varios enlaces en espera y fotos individuales, sin ZIP.
- **Descargas en segundo plano:** mientras descarga se muestra una notificacion de progreso con un *foreground service*. Puedes cambiar de app o apagar la pantalla sin que se corte. Al terminar (o si falla) siempre se publica una notificacion en el canal **Resultados**, tengas o no activa la burbuja flotante; la de exito permite abrir Al Toque o compartir el archivo. El permiso de notificaciones se pide al abrir la app o al primer intento si aun no esta concedido (Android 13+).
- **Firma haptica:** cada descarga arranca con una vibracion distintiva de tres pulsos cortos y uno fuerte; los avances marcan pulsos secos, el exito termina con un remate ascendente y el error con una vibracion grave doble. En Android usa `VibrationEffect` con amplitudes; en la web usa el mismo patron con `navigator.vibrate`.
- **Cola que espera la senal:** si no hay conexion al iniciar, el trabajo espera y arranca al volver la red. Si la conexion se cae a mitad de una descarga nativa, se reintenta automaticamente al recuperar senal (hasta 10 minutos de espera por intento).
- **Motor que se cura solo:** yt-dlp se actualiza en segundo plano una vez por semana y, si una extraccion falla por un cambio de la plataforma, la app actualiza el motor y reintenta una vez antes de rendirse.
- **Al Toque Relay (QR local):** en el visor toca **Compartir por QR**; otra persona en la misma Wi-Fi escanea el codigo y descarga el archivo directo desde tu telefono, sin nube. El enlace usa un token aleatorio y caduca a los 5 minutos.
- **Sin rastro:** antes de guardar, las fotos pierden EXIF/GPS/camara/fecha y los videos y audios se remuxean con `-map_metadata -1` sin recomprimir (mejor esfuerzo; si falla, se conserva el original).
- **Burbuja flotante opcional:** desde Opciones puedes abrir el permiso de superposicion; con el activo, una capsula con el estilo de Al Toque muestra un anillo de progreso con porcentaje, el mensaje de la descarga y la pista "Toca para cancelar". Al terminar cambia a verde con check (o rojo con error) durante unos segundos y un toque abre la app. Sin permiso de burbuja, las notificaciones de resultado y error siguen avisando igual.
- **Nombres humanos y sin duplicados:** los archivos se guardan como `@usuario - titulo [id].mp4` o `Instagram - shortcode - 01.jpg`, sin caracteres invalidos. Si ya existe el mismo nombre y tamano, no se duplica y se avisa.
- **Guardado por tipo:** fotos en `Pictures/Al Toque`, videos en `Movies/Al Toque`, audio en `Music/Al Toque` y el resto en `Downloads/Al Toque` (se publican con MediaStore en Android 10+). Aparecen en la galeria y en Archivos.
- **Vista previa ligera:** los videos generan una miniatura nativa. Solo los archivos de hasta 24 MiB se cargan en memoria para el visor; los mayores muestran su miniatura y no arriesgan la memoria del WebView. Los archivos temporales `job-*` se borran al terminar y al abrir la app.
- **Auto-actualizacion del APK:** como maximo una vez al dia consulta GitHub Releases; si hay una version mas nueva, muestra una notificacion para descargar el APK. No se repite para la misma version.
- **Limites:** 500 MB por descarga, 250 MB libres minimos, 10 minutos de timeout, 20 elementos por publicacion. No se evaden DRM, logins ni contenido privado.
- **Validacion doble:** el frontend valida el enlace y el plugin nativo vuelve a comprobar `https`, hosts soportados, credenciales y puerto. El filtro `VIEW` solo acepta dominios soportados.
- **Mismo gesto en la PWA:** el manifest ya expone `share_target`, asi que la PWA instalada en Android aparece en el menu Compartir. En iPhone puedes crear un Atajo "Al Toque" que reciba URLs y abra `https://<tu-dominio>/?url=<url>`; el frontend detecta el parametro y descarga automaticamente.

### Compilar en local

Necesitas JDK 21, Android SDK (con `ANDROID_HOME` o `local.properties`) y un keystore de firma. `keystore.properties` y `*.jks` estan ignorados por git y nunca deben subirse.

```powershell
cd frontend
npm install
npm run build
npx cap sync android
cd android
.\gradlew.bat assembleRelease -PversionCode=1000 -PversionName=1.2.1
```

El APK firmado queda en `frontend/android/app/build/outputs/apk/release/app-release.apk`.

### Publicar con GitHub Actions

`.github/workflows/android-apk.yml` compila y firma el APK en cada push a `main`, en ejecuciones manuales y en tags `v*`. En tags crea automaticamente un GitHub Release con el APK y su SHA-256. El `versionCode` se calcula como `1000 + numero de ejecucion` y la version visible sale del tag (`v1.2.1` -> `1.2.1`), del input manual o de `1.2.1-dev.<run>`.

Configura estos secrets en el repo:

- `ANDROID_KEYSTORE_BASE64`: contenido de `release.jks` en base64
- `ANDROID_KEYSTORE_PASSWORD`
- `ANDROID_KEY_ALIAS`
- `ANDROID_KEY_PASSWORD`

Usa siempre el **mismo keystore** para poder actualizar la app encima. Para generar uno nuevo:

```powershell
keytool -genkeypair -v -keystore frontend/android/app/release.jks -alias altoque -keyalg RSA -keysize 4096 -validity 10000
[Convert]::ToBase64String([IO.File]::ReadAllBytes("frontend/android/app/release.jks")) | gh secret set ANDROID_KEYSTORE_BASE64
```

Luego crea un release:

```powershell
git tag -a v1.2.1 -m "Al Toque 1.2.1"
git push origin v1.2.1
```

`ci.yml` ademas ejecuta tests, lint, build web, tests unitarios Kotlin y `assembleDebug` en cada push/PR.

## Vercel + Render

1. Sube el repo a GitHub.
2. En Render crea un Web Service Docker con root `backend`, health check `/api/health` y `CORS_ORIGINS` igual a la URL de Vercel.
3. En Vercel importa el repo con root `frontend`, build `npm run build`, output `dist` y `VITE_API_URL` igual a la URL de Render, sin barra final.

En local deja `VITE_API_URL` vacio para que Vite y nginx sigan usando `/api`.

## Motor de trabajos web

Cada descarga crea un trabajo con token, idempotencia y estados `QUEUED`, `ANALYZING`, `DOWNLOADING`, `PROCESSING`, `PACKAGING`, `READY`, `FAILED`, `CANCELLED` y `EXPIRED`.

El frontend sigue el progreso por SSE, se reconecta al mismo trabajo y solo usa `/api/download` si no pudo crear el trabajo. Los carruseles se descargan como archivos individuales (`files` en el job), no como ZIP.

Cada descarga corre en un subproceso aislado con limite de memoria y se mata por grupo al cancelar o vencer el timeout. La conversion a MP4 usa ffmpeg en modo de bajo consumo (1 hilo, 1080p) para caber en los 512 MB de Render.

Esta version esta pensada para **una sola instancia**. Los trabajos viven en memoria. Varias instancias necesitarian un almacen compartido; no se agrego Redis porque no hace falta para el despliegue actual.

## Motor local Android

- `AltoqueDownloaderPlugin.kt`: valida la URL, evita descargas concurrentes, ejecuta yt-dlp en un hilo con timeout, reintenta sin red, se autoactualiza, aplica modos especiales (GIF, portada, solo fotos), quita metadatos, renombra, publica archivos y coordina la notificacion.
- `DownloadService.kt`: foreground service `dataSync` con notificacion de progreso, notificacion final con acciones de abrir/compartir y burbuja flotante opcional.
- `RelayServer.kt`: servidor HTTP local efimero con token para compartir por QR en la misma Wi-Fi.
- `OverlayBubble.kt`: capsula de progreso sobre otras apps (requiere permiso de superposicion).
- `UpdateChecker.kt`: comparacion de versiones para el aviso de nueva release.
- `AlToqueTileService.kt` y `AlToqueWidgetProvider.kt`: azulejo de Configuracion rapida y widget 1x1.
- `MediaPublisher.java`: publica en MediaStore segun el tipo de archivo, evita duplicados identicos y devuelve el nombre final.
- `InstagramPublicMedia.kt`: respaldo para fotos y carruseles publicos de Instagram.
- `PublicationUrl.kt`: validacion de `https`, host permitido, puerto y credenciales.
- `MainActivity.java`: captura Compartir/Abrir con enlace y la accion "pegar" del widget/azulejo; oculta la tarea tras iniciar una descarga automatica.

## Limites web

- Solo enlaces `https` de publicaciones concretas en las redes soportadas
- Solo contenido publico
- YouTube queda fuera de alcance en la web (bloqueo de IP de datacenter); sus enlaces se rechazan con un mensaje claro. En el APK si esta disponible
- Tope configurable de 150 MB, duracion, cola y concurrencia
- Los archivos temporales se limpian al expirar el trabajo o al reiniciar
- No se evaden DRM, logins, contenidos privados ni restricciones de las plataformas

## Observabilidad

`GET /api/metrics` responde solo si `METRICS_TOKEN` esta definido y se envia `X-Metrics-Token`.

Los logs salen por stderr con fecha, nivel, modulo y contexto (`job=<id>`, plataforma, codigo de error, detalle de yt-dlp y pico de RSS del worker). Con `LOG_LEVEL=DEBUG` se agrega el detalle interno de yt-dlp. YouTube no forma parte del alcance web actual.

Para revisar extractores con enlaces propios o autorizados:

```powershell
$env:ALTOQUE_SAMPLE_URLS="https://..."
.\.venv\Scripts\python.exe backend\scripts\check_extractors.py
```

Ver `docs/PRODUCTION.md` para la matriz de certificacion, riesgos residuales y mantenimiento.

### Vista previa multimedia

- Toca las imagenes sobre el boton despues de una descarga para abrir el visor. Las tarjetas laterales permiten abrir las fotos correspondientes; el visor tambien admite flechas, deslizamiento, zoom y seleccion.
- Los archivos pequeños disponibles en memoria se pueden reproducir, guardar o compartir si el navegador admite compartir archivos. Los grandes (mas de 8 MiB en la web, mas de 24 MiB en el APK) no se cargan enteros: el visor conserva la informacion y, cuando se puede generar, una miniatura JPEG.
- Las miniaturas web se generan localmente con FFmpeg, bajo el mismo limite de concurrencia del servidor (hasta cuatro miniaturas por trabajo, maximo cinco segundos y 48 KiB por miniatura). Las del APK se generan en el telefono con `MediaMetadataRetriever` o `BitmapFactory`. Se solicitan con `POST /api/jobs?preview=true` en la web; su fallo no cancela la descarga.
- El visor muestra la ultima descarga durante 90 segundos. Si se mantiene abierto, la vista local puede durar un maximo de cinco minutos desde que termino la descarga. El QR no amplia su caducidad. El contenido no se conserva en un historial permanente.
- Si el servidor identifica fotos faltantes, el visor señala sus posiciones y permite recuperar unicamente esas fotos. Toca la ilustracion mientras se procesa una descarga para ver el estado de la cola.
