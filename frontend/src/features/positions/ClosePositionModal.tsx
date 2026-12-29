import { useEffect, useState } from 'react';
import { addMovement } from '../../api/client';
import type { AccountId, Currency } from '../../api/types';
import { DateTimeField } from '../../components/DateTimeField';
import { useToast } from '../../components/ToastContext';
import { CURRENCY_SUFFIX, money, localISODateTime } from '../../lib/format';
import { r2, parseDecimal } from '../../lib/math';

// Solo Apuestas -- las carteras de inversión basadas en holdings ya no
// aceptan "Cerrar posición" (ver InversionesBody.tsx).
export interface ClosePositionRequest {
  tipo: 'Apuestas';
  concepto: string;
  subconcepto?: string | null;
  monto: number;
}

interface Props {
  account: AccountId;
  currency?: Currency;
  reportCurrency?: Currency;
  request: ClosePositionRequest | null;
  onClose: () => void;
  onSaved: () => void;
}

export function ClosePositionModal({ account, request, currency = 'EUR', reportCurrency, onClose, onSaved }: Props) {
  const [total, setTotal] = useState('');
  const [fecha, setFecha] = useState(localISODateTime());
  const showToast = useToast();

  useEffect(() => {
    if (request) {
      setTotal('');
      setFecha(localISODateTime());
    }
  }, [request]);

  useEffect(() => {
    if (!request) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose();
    }
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [request, onClose]);

  if (!request) return null;

  async function handleSubmit() {
    if (!request) return;
    const totalNum = parseDecimal(total);
    if (!fecha) {
      showToast('Introduce una fecha de cierre', 'err');
      return;
    }
    if (Number.isNaN(totalNum) || totalNum < 0) {
      showToast('Introduce el importe recibido (0 si es pérdida total)', 'err');
      return;
    }
    const capital = request.monto || 0;
    const bal = r2(totalNum - capital);
    try {
      const body = await addMovement(account, {
        fecha, tipo: 'Apuestas_r', concepto: request.concepto, total: totalNum,
        subconcepto: request.subconcepto ?? null,
        ...(reportCurrency ? { currency: reportCurrency } : {}),
      });
      if (!body.ok) {
        showToast(body.error || 'Error al guardar', 'err');
        return;
      }
      onClose();
      showToast(`Apuesta cerrada · ${money(bal, currency)} · Saldo: ${money(body.saldo, currency)}`, 'ok');
      onSaved();
    } catch {
      showToast('Error de conexión', 'err');
    }
  }

  return (
    <div className="overlay on">
      <div className="modal">
        <h3>Cerrar apuesta</h3>
        <div className="position-close-summary">
          <div>
            <span>Concepto</span>
            <b>{request.subconcepto ? `${request.concepto} · ${request.subconcepto}` : request.concepto}</b>
          </div>
          <div>
            <span>Banca</span>
            <b>{money(request.monto, currency)}</b>
          </div>
        </div>
        <div className="fg">
          <label>Importe recibido ({reportCurrency ?? CURRENCY_SUFFIX[currency]})</label>
          <input
            type="text"
            inputMode="decimal"
            placeholder="0.00 — introduce 0 si es pérdida total"
            value={total}
            onChange={(e) => setTotal(e.target.value)}
          />
        </div>
        <div className="fg">
          <label>Fecha y hora de cierre</label>
          <DateTimeField className="date-input" value={fecha} onChange={setFecha} />
        </div>
        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary" onClick={handleSubmit}>
            Confirmar cierre
          </button>
        </div>
      </div>
    </div>
  );
}
