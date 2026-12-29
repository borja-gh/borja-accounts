import { useEffect, useState } from 'react';
import { updatePortfolioHolding } from '../../api/client';
import type { AccountId, UpdatePortfolioHoldingRequest } from '../../api/types';
import { DateTimeField } from '../../components/DateTimeField';
import { useToast } from '../../components/ToastContext';
import { localISODateTime } from '../../lib/format';
import { parseDecimal } from '../../lib/math';

interface Props {
  account: AccountId;
  currency: string;
  holding: {
    id: number;
    ticker: string;
    closePrice: number | null;
    saleCommission: number;
    currentPrice?: number | null;
    closedAt?: string | null;
  };
  onClose: () => void;
  onSaved: () => void;
}

export function HoldingSaleModal({ account, currency, holding, onClose, onSaved }: Props) {
  const closed = holding.closePrice !== null;
  const initialCommission = holding.saleCommission ?? 0;
  const initialDate = holding.closedAt ?? (closed ? '' : localISODateTime());
  const [price, setPrice] = useState(String(holding.closePrice ?? holding.currentPrice ?? ''));
  const [commission, setCommission] = useState(String(initialCommission));
  const [date, setDate] = useState(initialDate);
  const [submitting, setSubmitting] = useState(false);
  const showToast = useToast();

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') onClose();
    }
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  async function submit() {
    const closePrice = parseDecimal(price);
    const saleCommission = parseDecimal(commission.trim() || '0');
    if (!Number.isFinite(closePrice) || closePrice < 0 || !Number.isFinite(saleCommission) || saleCommission < 0) {
      showToast('Introduce un precio y una comisión de venta válidos', 'err');
      return;
    }
    if ((!closed || date !== initialDate) && !date.split('T')[0]) {
      showToast('Introduce la fecha de venta', 'err');
      return;
    }
    const body: UpdatePortfolioHoldingRequest = {};
    if (closePrice !== holding.closePrice) body.closePrice = closePrice;
    if (saleCommission !== initialCommission) body.saleCommission = saleCommission;
    if (!closed || date !== initialDate) body.fecha = date;
    if (Object.keys(body).length === 0) {
      onClose();
      return;
    }
    setSubmitting(true);
    try {
      const result = await updatePortfolioHolding(account, holding.id, body);
      if (!result.ok) {
        showToast(result.error || 'Error al guardar la venta', 'err');
        return;
      }
      showToast(closed ? 'Venta actualizada' : 'Venta registrada', 'ok');
      onClose();
      onSaved();
    } catch {
      showToast('Error de conexión', 'err');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="overlay on">
      <div className="modal">
        <h3>{`${closed ? 'Editar venta' : 'Vender lote'} ${holding.ticker} #${holding.id}`}</h3>
        <div className="fg">
          <label htmlFor="holding-sale-price">{`Precio de venta bruto (${currency})`}</label>
          <input id="holding-sale-price" type="text" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} />
        </div>
        <div className="fg">
          <label htmlFor="holding-sale-commission">{`Comisión de venta (${currency})`}</label>
          <input id="holding-sale-commission" type="text" inputMode="decimal" value={commission} onChange={(e) => setCommission(e.target.value)} />
        </div>
        <div className="fg">
          <label>Fecha y hora de venta</label>
          <DateTimeField value={date} onChange={setDate} />
        </div>
        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onClose}>Cancelar</button>
          <button className="btn btn-primary" onClick={submit} disabled={submitting}>
            {closed ? 'Guardar venta' : 'Registrar venta'}
          </button>
        </div>
      </div>
    </div>
  );
}
