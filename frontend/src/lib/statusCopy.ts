export function labelForJobStatus(
  status: string | undefined,
  percent: number | null,
  fallback = "Descargando…",
  queuePosition?: number | null,
): string {
  if (
    fallback.startsWith("Detectando") ||
    fallback.startsWith("Reintentando") ||
    fallback.startsWith("Actualizando motor") ||
    fallback.startsWith("Sin conexión")
  ) {
    if (fallback.startsWith("Reintentando")) return "Reintentando…";
    if (fallback.startsWith("Actualizando motor")) return "Actualizando motor…";
    if (fallback.startsWith("Sin conexión")) return fallback;
    return "Detectando publicación…";
  }

  switch (status) {
    case "QUEUED":
      return queuePosition && queuePosition > 0 ? `En espera · ${queuePosition}.º` : "En espera…";
    case "ANALYZING":
      return "Detectando publicación…";
    case "DOWNLOADING":
      return percent != null ? `Descargando · ${Math.round(percent)}%` : "Descargando…";
    case "PROCESSING":
    case "PACKAGING":
      return "Preparando video…";
    case "READY":
      return "Archivo listo";
    case "FAILED":
      return "No pudimos descargar este enlace";
    case "CANCELLED":
      return "Descarga cancelada";
    default:
      return fallback;
  }
}

export function clipboardFailureMessage(isMobile: boolean): string {
  if (isMobile) {
    return "No pude leer el portapapeles. Copia el enlace e inténtalo de nuevo, o compártelo con Al Toque.";
  }
  return "No pude leer el portapapeles. Copia el enlace y pégalo con Ctrl+V.";
}

export function idleHint(isMobile: boolean): string {
  return isMobile
    ? "Copia el enlace de un reel, video o foto y toca Pegar y descargar."
    : "Copia el enlace de un reel, video o foto y toca el botón.";
}

const API_COPY: Record<string, string> = {
  "Esa red no esta soportada.": "Esa red no está soportada.",
  "YouTube no esta disponible por el momento.": "YouTube no está disponible por el momento.",
  "Pega un enlace valido.": "Pega un enlace válido.",
  "El enlace no es valido.": "El enlace no es válido.",
  "Pega el enlace de una publicacion concreta.": "Pega el enlace de una publicación concreta.",
  "La descarga se cancelo.": "Descarga cancelada",
  "La descarga tardo demasiado.": "La descarga tardó demasiado.",
  "El archivo supera el tamano maximo permitido.": "El archivo supera el tamaño máximo permitido.",
  "El video supera la duracion maxima permitida.": "El video supera la duración máxima permitida.",
  "Este contenido no es publico o requiere iniciar sesion.": "Este contenido no es público o requiere iniciar sesión.",
  "Este contenido no es publico o no esta disponible para cualquiera.":
    "Este contenido no es público o no está disponible para cualquiera.",
  "YouTube no dejo extraer este video en el telefono. Prueba de nuevo o usa otro enlace publico.":
    "YouTube no dejó extraer este video en el teléfono. Prueba de nuevo o usa otro enlace público.",
  "La descarga expiro.": "La descarga expiró.",
  "El archivo ya no esta disponible.": "El archivo ya no está disponible.",
  "El extractor no esta disponible.": "El extractor no está disponible.",
  "Se perdio el seguimiento de la descarga.": "Se perdió el seguimiento de la descarga.",
  "No se pudo descargar este enlace.": "No pudimos descargar este enlace.",
  "No se pudo obtener el video o la imagen. Puede ser privado o haber caducado.":
    "No se pudo obtener el video o la imagen. Puede ser privado o haber caducado.",
  "No pude obtener las fotos de esta publicacion.":
    "No pude obtener las fotos de esta publicación.",
};

export function humanizeMessage(message: string): string {
  return API_COPY[message] ?? message;
}

export function partialRecoveryMessage(
  recovered: number | null | undefined,
  total: number | null | undefined,
): string {
  if (
    typeof recovered === "number" &&
    typeof total === "number" &&
    total > 0 &&
    recovered >= 0 &&
    recovered < total
  ) {
    return `Se recuperaron ${recovered} de ${total} archivos`;
  }
  return "Recuperación parcial del carrusel.";
}
