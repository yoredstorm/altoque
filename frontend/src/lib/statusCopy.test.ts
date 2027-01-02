import { describe, expect, it } from "vitest";
import {
  clipboardFailureMessage,
  humanizeMessage,
  idleHint,
  labelForJobStatus,
  partialRecoveryMessage,
} from "./statusCopy";

describe("labelForJobStatus", () => {
  it("maps backend states to the visible download copy", () => {
    expect(labelForJobStatus("QUEUED", null)).toBe("En espera…");
    expect(labelForJobStatus("QUEUED", null, "En cola...", 3)).toBe("En espera · 3.º");
    expect(labelForJobStatus("ANALYZING", 4)).toBe("Detectando publicación…");
    expect(labelForJobStatus("DOWNLOADING", 68)).toBe("Descargando · 68%");
    expect(labelForJobStatus("DOWNLOADING", null)).toBe("Descargando…");
    expect(labelForJobStatus("PROCESSING", 92)).toBe("Preparando video…");
    expect(labelForJobStatus("PACKAGING", 96)).toBe("Preparando video…");
    expect(labelForJobStatus("DOWNLOADING", 8, "Detectando TikTok...")).toBe(
      "Detectando publicación…",
    );
  });

  it("does not invent a percentage when the backend has none", () => {
    expect(labelForJobStatus("DOWNLOADING", null)).not.toMatch(/%/);
  });

  it("keeps the engine and offline messages visible during native retries", () => {
    expect(labelForJobStatus("DOWNLOADING", null, "Actualizando motor…")).toBe(
      "Actualizando motor…",
    );
    expect(labelForJobStatus("DOWNLOADING", null, "Sin conexión. Se descargará al volver la señal…")).toBe(
      "Sin conexión. Se descargará al volver la señal…",
    );
  });
});

describe("partialRecoveryMessage", () => {
  it("shows recovered and total only when both numbers are real", () => {
    expect(partialRecoveryMessage(6, 8)).toBe("Se recuperaron 6 de 8 archivos");
  });

  it("falls back to a generic partial note when the total is unknown", () => {
    expect(partialRecoveryMessage(6, null)).toBe("Recuperación parcial del carrusel.");
    expect(partialRecoveryMessage(undefined, 8)).toBe("Recuperación parcial del carrusel.");
  });
});

describe("humanizeMessage", () => {
  it("restores accents on known backend messages", () => {
    expect(humanizeMessage("Esa red no esta soportada.")).toBe("Esa red no está soportada.");
    expect(humanizeMessage("Este contenido no es publico o requiere iniciar sesion.")).toBe(
      "Este contenido no es público o requiere iniciar sesión.",
    );
    expect(
      humanizeMessage("Este contenido no es publico o no esta disponible para cualquiera."),
    ).toBe("Este contenido no es público o no está disponible para cualquiera.");
    expect(
      humanizeMessage(
        "YouTube no dejo extraer este video en el telefono. Prueba de nuevo o usa otro enlace publico.",
      ),
    ).toBe("YouTube no dejó extraer este video en el teléfono. Prueba de nuevo o usa otro enlace público.");
  });
});

describe("device copy", () => {
  it("keeps clipboard instructions specific to the device", () => {
    expect(idleHint(false)).toMatch(/botón/);
    expect(idleHint(true)).toMatch(/Pegar y descargar/);
    expect(clipboardFailureMessage(false)).toMatch(/Ctrl\+V/);
    expect(clipboardFailureMessage(true)).not.toMatch(/Ctrl\+V/);
  });
});
