import { useEffect, useState } from 'react';
import { editMovement } from '../../api/client';
import type { AccountId, AccountKind, Currency, Movement } from '../../api/types';
import { TIPOS_POR_KIND, displayTipo } from '../../domain/tipos';
import { isValidMovementAmount, parseDecimal } from '../../lib/math';
import { localDateTimeInputValue, money } from '../../lib/format';
import { useToast } from '../../components/ToastContext';
import { candidatesForSubconcept, candidatesForTipo, rankConcepts } from './autocomplete';
import { ConceptAutocomplete } from './ConceptAutocomplete';
import { DateTimeField } from '../../components/DateTimeField';

interface Props {
  row: Movement | null;
  account: AccountId;
  kind: AccountKind;
  currency: string;
  reportCurrency?: Currency;
  data: Movement[];
  onClose: () => void;
  onSaved: () => void;
}

export function EditMovementModal({ row, account, kind, currency, reportCurrency, data, onClose, onSaved }: Props) {
  const idx = row?._idx ?? null;
  const [movementCurrency, setMovementCurrency] = useState<Currency | undefined>(reportCurrency);
  const [tipo, setTipo] = useState('');
  const [concepto, setConcepto] = useState('');
  const [subconcepto, setSubconcepto] = useState('');
  const [total, setTotal] = useState('');
  const [fecha, setFecha] = useState('');
  const showToast = useToast();

  useEffect(() => {
    if (row) {
      setTipo(row.Tipo);
      setConcepto(row.Concepto);
      setSubconcepto(row.Subconcepto ?? '');
      setTotal(String(row.Total));
      setMovementCurrency(row.Moneda ?? reportCurrency);
      setFecha(localDateTimeInputValue(row.Fecha));
    }
  }, [row, reportCurrency]);

  useEffect(() => {
    if (idx == null) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose();
    }
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [idx, onClose]);

  if (idx == null || !row) return null;

  const denomination = movementCurrency ?? currency;
  const suggestionsData = reportCurrency ? data.filter((m) => m.Moneda === movementCurrency) : data;

  async function handleSubmit() {
    if (idx == null || !row) return;
    const trimmedConcepto = concepto.trim();
    if (!trimmedConcepto) {
      showToast('Introduce un concepto', 'err');
      return;
    }
    const totalNum = row.transferLinked ? row.Total : parseDecimal(total);
    if (!row.transferLinked && !isValidMovementAmount(totalNum, tipo)) {
      showToast('Introduce un importe válido (0 = pérdida total en cobro de apuesta)', 'err');
      return;
    }
    if (!fecha) {
      showToast('Introduce una fecha', 'err');
      return;
    }
    try {
      const body = await editMovement(account, {
        idx, tipo, concepto: trimmedConcepto, total: totalNum,
        ...(fecha !== localDateTimeInputValue(row.Fecha) ? { fecha } : {}),
        ...(movementCurrency ? { currency: movementCurrency } : {}),
        subconcepto: subconcepto.trim() || null,
      }, row?._etag);
      if (!body.ok) {
        showToast(body.error || 'Error al editar', 'err');
        return;
      }
      onClose();
      showToast(`Actualizado · Saldo: ${money(body.saldo, denomination)}`, 'ok');
      onSaved();
    } catch {
      showToast('Error de conexión', 'err');
    }
  }

  return (
    <div className="overlay on">
      <div className="modal">
        <h3>Editar movimiento</h3>
        {row.transferLinked && <p className="hint">La fecha y el detalle se aplican a las dos patas.</p>}
        <div className="fg">
          <label>Fecha y hora</label>
          <DateTimeField className="date-input" value={fecha} onChange={setFecha} />
        </div>
        <div className="fg">
          <label>Tipo</label>
          <select value={tipo} disabled={row.transferLinked} onChange={(e) => setTipo(e.target.value)}>
            {TIPOS_POR_KIND[kind].map((t) => (
              <option key={t} value={t}>
                {displayTipo(t)}
              </option>
            ))}
          </select>
        </div>
        <div className="fg">
          <label>Concepto</label>
          {row.transferLinked ? <input value={concepto} readOnly /> : (
            <ConceptAutocomplete
              value={concepto}
              onChange={setConcepto}
              suggestions={(q) => rankConcepts(candidatesForTipo(suggestionsData, tipo, idx), q)}
              placeholder="Descripción"
              onEnterWithMeta={handleSubmit}
            />
          )}
        </div>
        <div className="fg">
          <label>Subconcepto (opcional)</label>
          <ConceptAutocomplete
            value={subconcepto}
            onChange={setSubconcepto}
            suggestions={(q) => rankConcepts(candidatesForSubconcept(suggestionsData, concepto, idx, tipo), q)}
            placeholder="Busca un subconcepto…"
          />
        </div>
        {reportCurrency && !row.transferLinked && (
          <div className="fg">
            <label htmlFor="edit-movement-currency">Divisa</label>
            <select id="edit-movement-currency" value={movementCurrency}
              onChange={(e) => setMovementCurrency(e.target.value as Currency)}>
              <option value="EUR">EUR</option>
              <option value="USD">USD</option>
            </select>
            {movementCurrency !== row.Moneda && <span className="hint">El importe se registra en la divisa elegida sin conversión.</span>}
          </div>
        )}
        <div className="fg">
          <label>Total ({denomination})</label>
          <input type="text" inputMode="decimal" placeholder="0.00" value={total} readOnly={row.transferLinked} onChange={(e) => setTotal(e.target.value)} />
        </div>
        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary" onClick={handleSubmit}>
            Guardar cambios
          </button>
        </div>
      </div>
    </div>
  );
}
