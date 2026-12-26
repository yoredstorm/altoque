type InstallSheetProps = {
  ios: boolean;
  onInstall: () => void;
  onDismiss: () => void;
};

export default function InstallSheet({ ios, onInstall, onDismiss }: InstallSheetProps) {
  return (
    <div className="install-overlay" role="presentation" onClick={onDismiss}>
      <div
        className="install-sheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="install-title"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="install-handle" aria-hidden="true" />
        <h2 id="install-title" className="install-title">
          Agregar a inicio
        </h2>
        {ios ? (
          <ol className="install-steps">
            <li>Toca Compartir en Safari.</li>
            <li>Elige Agregar a inicio.</li>
          </ol>
        ) : (
          <p className="install-copy">Deja Al Toque en tu pantalla para abrirlo como app.</p>
        )}
        <div className="install-actions">
          {ios ? null : (
            <button type="button" className="install-primary" onClick={onInstall}>
              Instalar
            </button>
          )}
          <button type="button" className="install-secondary" onClick={onDismiss}>
            Ahora no
          </button>
        </div>
      </div>
    </div>
  );
}
