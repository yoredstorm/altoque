# Certificacion de produccion — Al Toque

Fecha de esta revision: 2026-12-26.
Commit de partida de la auditoria: `d1559499e77f5d486191d1ada4cfec25830c68e9`.

Este documento separa lo implementado, lo probado con fixtures, lo verificado contra redes reales y lo pendiente.

## 1. Resumen de auditoria

La version auditada ya tenia una pantalla unica, jobs, SSE, yt-dlp, fallback de imagenes y guardas de URL. Los huecos confirmados eran:

- El callback de progreso no publicaba eventos SSE.
- El frontend caia a `/api/download` aunque el job siguiera vivo.
- Los eventos del job no pedian token.
- `wait_for` + `to_thread` no cancelaba el trabajo de fondo.
- Un fallo de DNS se convertia en autorizacion implicita.
- Las imagenes se leian enteras en memoria.
- El ZIP usaba deflate sobre medios ya comprimidos.
- El frontend convertia siempre la respuesta en Blob.
- No habia CI, expiracion de jobs ni limpieza al reiniciar.

## 2. Matriz de brechas

| Hallazgo | Cambio | Prueba |
| --- | --- | --- |
| SSE no publicaba progreso | Historial de eventos, publicacion forzada por etapa, heartbeat | `test_job_emits_intermediate_events_before_ready` |
| Fallback duplicaba descargas | El fallback solo ocurre si no se creo el job | Tests de frontend del flujo `/api/jobs` |
| Eventos sin token | Token obligatorio y comparacion segura | `test_job_events_reject_invalid_token` |
| Sin idempotencia | `request_id` / `Idempotency-Key` | `test_idempotent_job_reuse` |
| Sin cancelacion | `/cancel` y boton central | `test_cancel_job` |
| DNS fail-open | DNS obligatorio en produccion | `test_ssrf_blocks_loopback_resolution` |
| Perfiles y tracking | Adaptadores + normalizacion | `test_rejects_profile_urls`, `test_strips_tracking_params` |
| Imagenes en memoria | Descarga por bloques | Cubierto por el codigo; sin fixture HTTP local todavia |
| Blob obligatorio | URL directa si el archivo supera 8 MB | Implementado; no ejercido en CI con un archivo grande real |
| Sin CI | GitHub Actions | Workflow `.github/workflows/ci.yml` |

## 3. Arquitectura

1. El usuario pega, comparte o arrastra un enlace.
2. El frontend crea `POST /api/jobs` con `request_id`.
3. El backend valida URL, publicacion, DNS publico y cupos.
4. Cada descarga corre en un subproceso worker aislado (`app.worker`): yt-dlp, ffmpeg y el fallback de imagenes viven ahi, no en el proceso de la API.
5. El selector prefiere MP4 H.264/AAC de un solo archivo. Si hace falta convertir, ffmpeg usa un perfil de bajo consumo (1 hilo de decoder y encoder, sin lookahead, 1080p maximo) y el worker se limita por RSS.
6. El worker se mata completo al cancelar o vencer el timeout; la API no acumula hilos huerfanos ni memoria de yt-dlp.
7. SSE entrega etapas reales, incluida la conversion. Si no hay tamano total, el porcentaje puede ir vacio.
8. El archivo se entrega con token. Los archivos grandes no se cargan enteros en memoria del navegador.

Limitacion: una sola instancia. El almacen de jobs es memoria local.

## 4. Compatibilidad

La presencia del dominio no certifica la plataforma.

| Plataforma | Video/Reel/Short | Imagen | Carrusel | Estado |
| --- | --- | --- | --- | --- |
| TikTok | yt-dlp | parcial | parcial | dominio aceptado; descarga real no revalidada en esta sesion |
| Instagram | yt-dlp | pagina publica | pagina publica | igual |
| Facebook | yt-dlp | limitado | no certificado | igual |
| X | yt-dlp | yt-dlp | n/a | igual |
| Threads | yt-dlp | pagina publica | pagina publica | igual |
| YouTube Shorts | yt-dlp | n/a | n/a | solo `/shorts/` |
| Pinterest | yt-dlp | yt-dlp | n/a | igual |
| Reddit | yt-dlp | yt-dlp | n/a | igual |
| Vimeo | yt-dlp | n/a | n/a | igual |
| Bluesky | yt-dlp | yt-dlp | n/a | igual |

Dailymotion, Tumblr, Twitch Clips, Snapchat Spotlight y Kwai no se agregaron.

## 5. Resultados ejecutados en esta sesion

- `pytest backend -q`: 44 passed
- `npm test` en frontend: 19 passed
- `npm run lint`: sin errores
- `npm run build`: correcto, con aviso de tamano del chunk Three.js ya diferido

No se ejecutaron descargas reales contra redes sociales en esta sesion. Esas pruebas siguen siendo manuales y deben usar solo contenido propio o autorizado.

## 6. Monitoreo y mantenimiento

- Revisar `/api/health` y, con token, `/api/metrics` (incluye `apiRssMb`, `workerLastRssMb` y `workerPeakRssMb`).
- Los logs de la API incluyen `job=<id>`, plataforma, codigo, mensaje, detalle encadenado del error de yt-dlp/worker y pico de RSS. Subir `LOG_LEVEL=DEBUG` solo para diagnosticar un caso puntual.
- YouTube depende de `deno==2.9.10` y `yt-dlp-ejs==0.9.0` en `requirements.txt`; sin ellos yt-dlp omite formatos y puede fallar la descarga. Si el primer intento devuelve `Video unavailable`/`403`, el downloader reintenta con IPv4 y luego con clientes alternativos (`web_embedded`, `tv_simply`, `android_vr`, `mweb`); los intentos quedan en el log como `youtube.attempt_failed` / `youtube.fallback_ok`.
- Si YouTube responde `HTTP 429` (rate limit por IP), el downloader salta directo a `web_embedded` con `player_skip=webpage` (evita la pagina que devolvio 429), registra `youtube.rate_limited`, y si tambien falla devuelve `PLATFORM_BLOCKED` sin reintentos adicionales.
- Si el error final es `PLATFORM_BLOCKED`, la IP de Render sigue limitada o bloqueada por la plataforma (captcha, verificacion o rate-limit); conviene esperar unos minutos, probar otra IP/salida (proxy) o cookies, porque el video si puede estar disponible desde una IP residencial.
- Programar `backend/scripts/check_extractors.py` con `ALTOQUE_SAMPLE_URLS` autorizadas.
- Actualizar `yt-dlp` en un entorno de prueba, correr pytest y una muestra autorizada, y conservar la version anterior para rollback.
- Rotar `METRICS_TOKEN` si se expone.

## 7. Riesgos residuales

- Si se cancela o vence un trabajo, el worker y sus subprocesos se matan por grupo; el timeout de red puede demorar hasta el siguiente sondeo (150 ms).
- En el plan gratis de Render (0.1 CPU), convertir un video largo puede superar `TRANSCODE_TIMEOUT_SECONDS`; en ese caso se entrega el archivo original sin convertir.
- Instagram y Threads pueden devolver carruseles parciales si la red no expone todos los elementos sin login.
- El almacen en memoria se pierde al reiniciar; los temporales se borran al arrancar.
- Vercel no ejecuta el backend: la API sigue en Render u otro host con ffmpeg.
- No hay certificacion automatica de cada tipo de publicacion en redes reales.

## 8. Checklist

- [x] Una sola pantalla, logo, paleta y boton central
- [x] Jobs con token, estados, expiracion e idempotencia
- [x] SSE con token, heartbeat e historial
- [x] Cancelacion desde el boton
- [x] Limites configurables
- [x] Guardas SSRF fail-closed
- [x] Service Worker limitado al shell
- [x] CI de tests, lint y build
- [ ] Revalidar cada plataforma con muestras autorizadas antes de anunciar certificacion real
- [ ] Probar archivos grandes en moviles reales
