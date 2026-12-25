import { useEffect, useId, useState } from 'react';
import { editMovement } from '../../api/client';
import type { AccountId, AccountKind, Currency, Movement } from '../../api/types';
import { displayTipoForMovement, tipoHint, TIPOS_POR_KIND } from '../../domain/tipos';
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
  const typeId = useId();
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

  if (idx == null || !row || row.Tipo === 'Saldo Inicial' || row.holdingManaged) return null;

  const transferLinked = row.transferLinked || row._linkedTransfer;
  const unlinkedTransfer = row.Tipo === 'Transferencia' && !transferLinked;
  const allowedTypes = transferLinked || (unlinkedTransfer && kind !== 'CASH')
    ? [row.Tipo]
    : unlinkedTransfer
      ? [row.Tipo, 'Gasto']
      : TIPOS_POR_KIND[kind].filter((type) => type !== 'Transferencia');

  const denomination = movementCurrency ?? currency;
  const suggestionsData = reportCurrency ? data.filter((m) => m.Moneda === movementCurrency) : data;

  async function handleSubmit() {
    if (!row || idx == null) return;
    const trimmedConcepto = concepto.trim();
    const trimmedSubconcepto = subconcepto.trim() || null;
    if (!trimmedConcepto) {
      showToast('Introduce un concepto', 'err');
      return;
    }
    const totalNum = transferLinked ? row.Total : parseDecimal(total);
    if (!transferLinked && !isValidMovementAmount(totalNum, tipo)) {
      showToast('Introduce un importe válido (0 = pérdida total en cobro de apuesta)', 'err');
      return;
    }
    if (!fecha) {
      showToast('Introduce una fecha', 'err');
      return;
    }
    try {
      const body = await editMovement(account, {
        idx,
        tipo,
        ...(!transferLinked && concepto !== row.Concepto && { concepto: trimmedConcepto }),
        ...(subconcepto !== (row.Subconcepto ?? '') && { subconcepto: trimmedSubconcepto }),
        ...(totalNum !== row.Total && { total: totalNum }),
        ...(fecha !== localDateTimeInputValue(row.Fecha) && { fecha }),
        ...(!transferLinked && movementCurrency && movementCurrency !== row.Moneda && { currency: movementCurrency }),
      }, row._etag);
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
        <p className="mov-type-hint" aria-live="polite">
          {transferLinked
            ? 'La fecha y el detalle se aplican a las dos patas.'
            : unlinkedTransfer && kind === 'CASH'
              ? 'Se presenta como Gasto. Puedes reclasificarla a Gasto.'
              : tipoHint(tipo, kind)}
        </p>
        <div className="fg">
          <label>Fecha y hora</label>
          <DateTimeField className="date-input" value={fecha} onChange={setFecha} />
        </div>
        <div className="fg">
          <label htmlFor={typeId}>Tipo</label>
          <select id={typeId} value={tipo} disabled={allowedTypes.length === 1} onChange={(e) => setTipo(e.target.value)}>
            {allowedTypes.map((t) => (
              <option key={t} value={t}>
                {t === 'Transferencia' && unlinkedTransfer && kind === 'CASH'
                  ? 'Transferencia'
                  : displayTipoForMovement({ Tipo: t, transferLinked, _linkedTransfer: row._linkedTransfer }, kind)}
              </option>
            ))}
          </select>
        </div>
        <div className="fg">
          <label>Concepto</label>
          {transferLinked ? <input value={concepto} readOnly /> : (
            <ConceptAutocomplete
              value={concepto}
              onChange={setConcepto}
              suggestions={(q) => rankConcepts(candidatesForTipo(suggestionsData, tipo, idx, kind), q)}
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
            suggestions={(q) => rankConcepts(candidatesForSubconcept(suggestionsData, concepto, idx, tipo, kind), q)}
            placeholder="Busca un subconcepto…"
          />
        </div>
        {reportCurrency && !transferLinked && (
          <div className="fg">
            <label htmlFor="edit-movement-currency">Divisa</label>
            <select id="edit-movement-currency" value={movementCurrency}
              onChange={(e) => setMovementCurrency(e.target.value as Currency)}>
              <option value="EUR">EUR</option>
              <option value="USD">USD</option>
            </select>
            <span className="hint">Cambiar la divisa corrige la moneda del apunte y conserva el número tal cual, sin conversión. Para convertir el importe, usa Cambiar divisa.</span>
          </div>
        )}
        <div className="fg">
          <label>Total ({denomination})</label>
          <input type="text" inputMode="decimal" placeholder="0.00" value={total} readOnly={transferLinked} onChange={(e) => setTotal(e.target.value)} />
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
