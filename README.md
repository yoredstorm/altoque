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

El APK es autonomo: la pantalla, yt-dlp y ffmpeg van dentro del telefono. No usa Vercel ni Render. Version actual: **1.3.3** (`versionCode` incremental).

### Descargar

- **GitHub Releases:** [ultima version](https://github.com/yoredstorm/altoque/releases/latest). Descarga `al-toque-release.apk`; el release incluye `al-toque-release.apk.sha256`.
- **GitHub Actions:** cada push a `main` o ejecucion manual sube el artifact `al-toque-apk` (caduca a los 30 dias).
- Tras instalar, comparte una publicacion desde Instagram o TikTok con **Compartir > Al Toque**.

### Que incluye

- **Un solo boton:** lee el portapapeles y descarga; pulsacion larga abre las opciones de formato.
- **Poderes ocultos (pulsacion larga):** Original, Video 720p, Solo audio M4A, Solo fotos de carrusel, Portada JPG, GIF de los primeros 6 segundos y **Bomba de humo**. Los modos extra son exclusivos del APK.
- **Nucleo headless:** compartir una publicacion desde Instagram, TikTok u otra app ya **no abre la interfaz**: una actividad transparente captura el enlace, lo encola en el motor nativo y desaparece. El widget 1x1 y el azulejo de Configuracion rapida tambien descargan sin cargar la pantalla. La cola vive en Kotlin con persistencia en disco, sobrevive a cerrar la app o matar el proceso y se reanuda al volver a abrirla o al reiniciar el telefono (mejor esfuerzo segun las restricciones de Android). Las descargas cortadas usan `--continue` de yt-dlp para retomarse.
- **Live Updates (Android 16+):** en API 36+ la notificacion de progreso usa `NotificationCompat.ProgressStyle`, declara el permiso `POST_PROMOTED_NOTIFICATIONS` y solicita promocion con `setRequestPromotedOngoing(true)` cuando la isla flotante no esta activa (asi nunca se ven dos islas a la vez). Si la isla propia esta activa, el Live Update del sistema no se promueve y solo queda la isla de Al Toque; en Opciones hay un acceso directo a los ajustes de Live Updates. El progreso del sistema aparece en la barra de estado, pantalla de bloqueo y always-on.
- **Bomba de humo (modo efimero):** descarga hasta 24 MiB directo al visor, sin publicar en Galeria ni en Archivos. El archivo temporal se borra apenas se carga en memoria y desaparece al cerrar el visor. No lo registra en el historial de descargas.
- **Al Toque Relay 2.0 (QR bidireccional):** desde el visor (**Compartir por QR**) o desde Opciones (**Al Toque Remoto**) se abre una pagina local en la misma Wi-Fi. Desde la PC u otro telefono puedes descargar los archivos recientes del telefono o **pegar un enlace para que se descargue en el telefono**. Token aleatorio, caduca a los 5 minutos, sin nube.
- **Desenvolver enlaces:** resuelve automaticamente envoltorios y acortadores (`l.instagram.com/?u=`, `l.facebook.com/l.php?u=`, `t.co`, `bit.ly`, `tinyurl`, `fb.me`, etc.), siguiendo redirecciones (hasta 5 saltos) y normalizando el enlace final antes de descargar. Funciona al compartir, pegar y desde el Relay.
- **Cola y carruseles:** varios enlaces en espera y fotos individuales, sin ZIP.
- **Descargas en segundo plano:** mientras descarga se muestra una notificacion de progreso con un *foreground service*. Puedes cambiar de app o apagar la pantalla sin que se corte. Al terminar (o si falla) siempre se publica una notificacion en el canal **Resultados**, tengas o no activa la burbuja flotante; la de exito permite abrir Al Toque o compartir el archivo. El permiso de notificaciones se pide al abrir la app o al primer intento si aun no esta concedido (Android 13+).
- **Firma haptica:** la cola nativa dispara la vibracion distintiva de inicio (tres pulsos cortos y uno fuerte), los pulsos de avance, un exito corto y ligero ascendente (cuatro toques suaves) y un error largo y contundente (tres golpes fuertes y espaciados, mucho mas grave y duradero) para distinguirlos al instante. En Android usa `VibrationEffect` con amplitudes y evita repetir el mismo patron si llega duplicado; en la web usa `navigator.vibrate`.
- **Errores claros:** cuando falla una descarga, el mensaje distingue entre publicacion privada, inicio de sesion/cookies requeridos (con texto especial para Instagram), limite o bloqueo temporal, captcha/verificacion, restriccion de edad, bloqueo regional, audiencia restringida, contenido eliminado o no disponible, problema de formato/audio, incompatibilidad tras un cambio de la plataforma y fallo de conexion. El boton muestra "No se pudo descargar" y el motivo completo queda visible debajo.
- **Cola que espera la senal:** si no hay conexion al iniciar, el trabajo espera y arranca al volver la red. Si la conexion se cae a mitad de una descarga nativa, se reintenta automaticamente al recuperar senal (hasta 10 minutos de espera por intento).
- **Motor que se cura solo:** yt-dlp se actualiza en segundo plano una vez por semana y, si una extraccion falla por un cambio de la plataforma, la app actualiza el motor y reintenta una vez antes de rendirse.
- **Sin rastro:** antes de guardar, las fotos pierden EXIF/GPS/camara/fecha y los videos y audios se remuxean con `-map_metadata -1` sin recomprimir (mejor esfuerzo; si falla, se conserva el original).
- **Isla dinámica de progreso (overlay opcional):** desde Opciones puedes abrir el permiso de superposicion; con el activo, una isla centrada arriba (debajo de la barra de estado) se abre con animacion elastica desde una capsula pequena. Muestra el mensaje de la descarga, el porcentaje a la derecha y una **barra dinamica lineal que se llena** de forma animada (y con un segmento deslizante si aun no hay porcentaje). Al terminar hace un pulso, llena la barra en verde con check (o la pone roja con signo de error) durante unos segundos; un toque abre la app. Al ocultarse se contrae y se desvanece. Cuando esta isla esta activa no se muestra ademas el chip de Live Updates del sistema; sin permiso de isla, el Live Update/notificacion toma el relevo. Ya no se muestra el Toast antiguo de "Descargando en segundo plano".
- **Nombres humanos y sin duplicados:** los archivos se guardan como `@usuario - titulo [id].mp4` o `Instagram - shortcode - 01.jpg`, sin caracteres invalidos. Si ya existe el mismo nombre y tamano, no se duplica y se avisa.
- **Guardado por tipo:** fotos en `Pictures/Al Toque`, videos en `Movies/Al Toque`, audio en `Music/Al Toque` y el resto en `Downloads/Al Toque` (se publican con MediaStore en Android 10+). Aparecen en la galeria y en Archivos.
- **Vista previa ligera:** los videos generan una miniatura nativa. Solo los archivos de hasta 24 MiB se cargan en memoria para el visor; los mayores muestran su miniatura y no arriesgan la memoria del WebView. Los archivos temporales `job-*` se borran al terminar y al abrir la app.
- **Auto-actualizacion del APK:** como maximo una vez al dia consulta GitHub Releases; si hay una version mas nueva, muestra una notificacion para descargar el APK. No se repite para la misma version.
- **Limites:** 500 MB por descarga (24 MiB en modo efimero), 250 MB libres minimos, 10 minutos de timeout, 20 elementos por publicacion, cola nativa de hasta 12 trabajos. No se evaden DRM, logins ni contenido privado.
- **Validacion y normalizacion:** `PublicationUrl.kt` replica las reglas de publicacion concreta, hosts soportados, `https`, credenciales, puerto y limpieza de parametros de seguimiento; el frontend mantiene su propia validacion. El filtro `VIEW` solo acepta dominios soportados.
- **Mismo gesto en la PWA:** el manifest ya expone `share_target`, asi que la PWA instalada en Android aparece en el menu Compartir. En iPhone puedes crear un Atajo "Al Toque" que reciba URLs y abra `https://<tu-dominio>/?url=<url>`; el frontend detecta el parametro y descarga automaticamente.

### Compilar en local

Necesitas JDK 21, Android SDK (con `ANDROID_HOME` o `local.properties`) y un keystore de firma. `keystore.properties` y `*.jks` estan ignorados por git y nunca deben subirse.

```powershell
cd frontend
npm install
npm run build
npx cap sync android
cd android
.\gradlew.bat assembleRelease -PversionCode=1000 -PversionName=1.3.3
```

El APK firmado queda en `frontend/android/app/build/outputs/apk/release/app-release.apk`.

### Publicar con GitHub Actions

`.github/workflows/android-apk.yml` compila y firma el APK en cada push a `main`, en ejecuciones manuales y en tags `v*`. En tags crea automaticamente un GitHub Release con el APK y su SHA-256. El `versionCode` se calcula como `1000 + numero de ejecucion` y la version visible sale del tag (`v1.3.3` -> `1.3.3`), del input manual o de `1.3.3-dev.<run>`.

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
git tag -a v1.3.3 -m "Al Toque 1.3.3"
git push origin v1.3.3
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

- `NativeDownloadManager.kt`: cola nativa persistente (SharedPreferences JSON) con un solo trabajador, recuperacion tras cierre/reinicio, cancelacion, limpieza de temporales, propagacion de progreso a la UI y disparo de hapticas.
- `DownloadEngine.kt`: motor de descarga sin dependencia del WebView: yt-dlp, reintentos sin red, autoactualizacion, Instagram, GIF/portada/fotos, modo efimero, limpieza de metadatos, renombrado y publicacion.
- `CaptureActivity.kt`: actividad transparente para Compartir/Abrir y para pegar desde widget/azulejo; encola y termina sin abrir la interfaz. `BootReceiver.kt` reanuda la cola pendiente al reiniciar/actualizar.
- `AltoqueDownloaderPlugin.kt`: puente Capacitor delgado hacia la cola nativa, Relay, permisos y haptica de toque.
- `DownloadService.kt`: foreground service `dataSync` con Live Updates en Android 16+, notificacion de progreso, resultados/errores y accion de compartir.
- `RelayServer.kt`: servidor HTTP local efimero con token; sirve archivos y recibe enlaces desde la misma Wi-Fi.
- `OverlayBubble.kt`: capsula de progreso con anillo animado, porcentaje y estado de exito/error (requiere permiso de superposicion).
- `Haptics.kt`, `EngineMaintenance.kt` y `AppMaintenance.kt`: firma haptica, autoactualizacion de yt-dlp y aviso de nuevas releases.
- `LinkResolver.kt`, `LinkIntake.kt` y `PublicationUrl.kt`: desarrollo de enlaces envueltos/acortados, extraccion desde texto compartido y validacion/normalizacion de publicaciones.
- `AlToqueTileService.kt` y `AlToqueWidgetProvider.kt`: azulejo de Configuracion rapida y widget 1x1 que lanzan la captura headless.
- `MediaPublisher.java`: publica en MediaStore segun el tipo de archivo, evita duplicados identicos y devuelve el nombre final.
- `InstagramPublicMedia.kt`: respaldo para fotos y carruseles publicos de Instagram.
- `MainActivity.java`: pantalla principal de la PWA; al volver a primer plano reanuda trabajos pendientes.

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
