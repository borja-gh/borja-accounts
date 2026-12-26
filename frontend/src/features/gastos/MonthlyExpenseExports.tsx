import { useEffect, useId, useState } from 'react';
import { exportExpenseMonth, fetchExpenseExports, saveExpenseExportFolder } from '../../api/client';
import type { ExpenseExportStatus } from '../../api/types';
import { monthLabel } from '../filters/monthLabel';
import './monthly-expense-exports.css';

export function MonthlyExpenseExports({ account }: { account: string }) {
  const titleId = useId();
  const folderId = useId();
  const [status, setStatus] = useState<ExpenseExportStatus | null>(null);
  const [folderDraft, setFolderDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState('');
  const folder = folderDraft ?? status?.folder ?? '';

  useEffect(() => {
    if (busy) return;
    let activeRequest: AbortController | undefined;
    let timer: number;
    async function reload() {
      activeRequest?.abort();
      const request = new AbortController();
      activeRequest = request;
      try {
        const data = await fetchExpenseExports(account, request.signal);
        if (!request.signal.aborted) {
          setStatus(data);
          setLoadError('');
        }
      } catch {
        if (!request.signal.aborted) setLoadError('No se pudo cargar el estado de las exportaciones');
      }
    }

    function scheduleMidnight() {
      const midnight = new Date();
      midnight.setHours(24, 0, 0, 0);
      timer = window.setTimeout(() => {
        void reload();
        scheduleMidnight();
      }, midnight.getTime() - Date.now());
    }

    void reload();
    window.addEventListener('focus', reload);
    scheduleMidnight();
    return () => {
      activeRequest?.abort();
      window.removeEventListener('focus', reload);
      window.clearTimeout(timer);
    };
  }, [account, busy]);

  async function update(action: () => Promise<ExpenseExportStatus>) {
    setBusy(true);
    setError('');
    try {
      setStatus(await action());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'No se pudo completar la exportación');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="chart-card full expense-exports" aria-labelledby={titleId}>
      <h3 className="chart-label" id={titleId}>Extracto mensual</h3>
      {status && (
        <>
          <form onSubmit={(event) => {
            event.preventDefault();
            void update(async () => {
              const next = await saveExpenseExportFolder(account, folder);
              setFolderDraft(null);
              return next;
            });
          }}>
            <label htmlFor={folderId}>Carpeta local de destino</label>
            <div className="expense-exports-folder">
              <input
                id={folderId}
                value={folder}
                placeholder="/ruta/absoluta/a/una/carpeta"
                onChange={(event) => setFolderDraft(event.target.value)}
                disabled={busy}
                required
              />
              <button type="submit" className="btn btn-ghost btn-compact" disabled={busy || !folder.trim() || folder === status.folder}>
                Guardar carpeta
              </button>
            </div>
          </form>
          {status.folder && (
            <>
              <p className="expense-exports-status" aria-live="polite">
                {status.pending.length
                  ? `${status.pending.length} ${status.pending.length === 1 ? 'mes pendiente' : 'meses pendientes'}`
                  : 'Todos los meses cerrados están exportados.'}
              </p>
              {status.pending.length > 0 && (
                <ul className="expense-exports-list" aria-label="Meses pendientes">
                  {status.pending.map((month) => (
                    <li key={month}>
                      <span>{monthLabel(month)}</span>
                      <button
                        type="button"
                        className="btn btn-primary btn-compact"
                        aria-label={`Exportar PDF y CSV de ${monthLabel(month)}`}
                        disabled={busy}
                        onClick={() => void update(() => exportExpenseMonth(account, month))}
                      >
                        Exportar PDF y CSV
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <details>
                <summary>Historial de exportaciones ({status.history.length})</summary>
                {status.history.length > 0 && (
                  <ul className="expense-exports-list">
                    {status.history.map((item) => (
                      <li key={`${item.month}-v${item.version}`}>
                        <span>{monthLabel(item.month)} · v{item.version}</span>
                        <code>{item.path}</code>
                        {item.csvPath
                          ? <code>{item.csvPath}</code>
                          : <span>CSV no generado (historial previo)</span>}
                        <button
                          type="button"
                          className="btn btn-ghost btn-compact"
                          aria-label={`Regenerar PDF y CSV de ${monthLabel(item.month)} versión ${item.version}`}
                          disabled={busy}
                          onClick={() => void update(() => exportExpenseMonth(account, item.month, true))}
                        >
                          Regenerar
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </details>
            </>
          )}
        </>
      )}
      {!status && !loadError && <p role="status">Cargando exportaciones…</p>}
      {(error || loadError) && <p className="budget-error" role="alert">{error || loadError}</p>}
    </section>
  );
}
