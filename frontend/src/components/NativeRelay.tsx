import { useEffect, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { AltoqueDownloader } from "../plugins/altoqueDownloader";

export default function NativeRelay({ close }: { close: () => void }) {
  const [link, setLink] = useState("");
  const [seconds, setSeconds] = useState(0);
  const [remaining, setRemaining] = useState(0);
  const [status, setStatus] = useState("Generando…");
  useEffect(() => {
    let cancelled = false;
    void AltoqueDownloader.startRelay()
      .then((result) => {
        if (cancelled) {
          void AltoqueDownloader.stopRelay().catch(() => undefined);
          return;
        }
        setLink(result.url);
        setSeconds(result.seconds);
        setRemaining(result.seconds);
        setStatus("Misma Wi-Fi");
      })
      .catch((error) => {
        if (!cancelled) setStatus(error instanceof Error ? error.message : "QR no disponible");
      });
    return () => {
      cancelled = true;
      void AltoqueDownloader.stopRelay().catch(() => undefined);
    };
  }, []);
  useEffect(() => {
    if (!link || seconds <= 0) return;
    const end = Date.now() + seconds * 1000;
    const tick = () => setRemaining(Math.max(0, Math.ceil((end - Date.now()) / 1000)));
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [link, seconds]);
  return (
    <div className="transfer relay-panel">
      {link && remaining > 0 ? (
        <div className="transfer-print">
          <QRCodeSVG
            value={link}
            marginSize={4}
            size={172}
            bgColor="#f3efe6"
            fgColor="#1c1612"
            title="Escanea para descargar o enviar un enlace"
          />
          <small>
            {status} · caduca en {remaining} s
          </small>
        </div>
      ) : (
        <small role="status">{link ? "QR caducado" : status}</small>
      )}
      {!link && status !== "Generando…" && (
        <button className="text-btn" onClick={close}>
          Cerrar
        </button>
      )}
      {link && (
        <button className="text-btn" onClick={close}>
          Cerrar QR
        </button>
      )}
    </div>
  );
}
