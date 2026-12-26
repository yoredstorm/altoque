import { useEffect, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { apiUrl } from "../lib/api";
import type { JobHandle } from "../lib/download";

export function Transfer({ job }: { job: JobHandle }) {
  const [ttl, setTtl] = useState(60);
  const [link, setLink] = useState("");
  const [status, setStatus] = useState("");
  const endpoint = apiUrl(`/api/jobs/${job.id}/transfer`);
  useEffect(() => {
    if (!link) return;
    const timer = window.setTimeout(() => {
      setLink("");
      setStatus("QR caducado");
    }, ttl * 1000);
    return () => {
      window.clearTimeout(timer);
      void fetch(endpoint, {
        method: "POST",
        keepalive: true,
        body: new URLSearchParams({ token: job.token, revoke: "true" }),
      }).catch(() => {});
    };
  }, [link, endpoint, job.token, ttl]);
  async function issue() {
    setStatus("Generando…");
    try {
      const res = await fetch(endpoint, {
        method: "POST",
        body: new URLSearchParams({ token: job.token }),
      });
      if (!res.ok) throw Error();
      const { key, seconds } = await res.json();
      setTtl(seconds);
      setLink(location.origin + location.pathname + "#recibir=" + job.id + "." + key);
      setStatus("Un solo uso · " + seconds + " s");
    } catch {
      setStatus("QR no disponible");
    }
  }
  if (!link)
    return (
      <button className="text-btn" disabled={!!status} onClick={issue}>
        {status || "Pasar al celular"}
      </button>
    );
  return (
    <div className="transfer">
      <div className="transfer-print">
        <QRCodeSVG
          value={link}
          marginSize={4}
          size={172}
          bgColor="#f3efe6"
          fgColor="#1c1612"
          title="Escanea para recibir el archivo"
        />
        <small>{status}</small>
      </div>
      <button
        className="text-btn"
        onClick={() => {
          setStatus("");
          setLink("");
        }}
      >
        Cerrar y revocar
      </button>
    </div>
  );
}

export function Receiver({ id, secret }: { id: string; secret: string }) {
  return (
    <form method="post" action={apiUrl(`/api/jobs/${id}/receive`)} className="transfer">
      <input type="hidden" name="key" value={secret} />
      <button className="action-btn">Recibir archivo</button>
      <a className="text-btn" href="/">
        Volver a Al Toque
      </a>
    </form>
  );
}
